"""
Wallet Service
Business logic for seller wallet operations - deposit, withdraw, balance management
"""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal
from typing import Dict, Optional
import logging
import shortuuid

from flask import current_app

from helpers.extensions.database import db
from helpers.custom.payment_service import PaymentService
from helpers.custom.sms_service import SMSService
from models.operations import (
    Wallet, WalletTransaction, WalletTransactionType, WalletTransactionStatus
)
from models.store import Store, Account

logger = logging.getLogger(__name__)


class WalletService:
    """Handles all wallet operations for seller earnings"""
    
    @staticmethod
    def get_or_create_wallet(store: Store) -> Wallet:
        """Get existing wallet or create new one for store"""
        wallet = Wallet.query.filter_by(storeID=store.id).first()
        
        if not wallet:
            wallet = Wallet(
                storeID=store.id,
                balance=Decimal('0.00'),
                pendingBalance=Decimal('0.00'),
                totalEarnings=Decimal('0.00'),
                totalWithdrawn=Decimal('0.00'),
                totalCommission=Decimal('0.00')
            )
            db.session.add(wallet)
            db.session.commit()
            logger.info(f"Created wallet for store {store.id}")
        
        return wallet
    
    @staticmethod
    def get_balance(store: Store) -> Dict:
        """Get wallet balance summary"""
        wallet = WalletService.get_or_create_wallet(store)
        
        return {
            "balance": float(wallet.balance),
            "pendingBalance": float(wallet.pendingBalance),
            "totalAvailable": float(wallet.balance),
            "totalEarnings": float(wallet.totalEarnings),
            "totalWithdrawn": float(wallet.totalWithdrawn),
            "minWithdrawal": float(wallet.minWithdrawal),
            "isFrozen": wallet.isFrozen,
            "frozenReason": wallet.frozenReason
        }
    
    @staticmethod
    def credit_wallet(
        store: Store,
        amount: Decimal,
        description: str,
        reference_type: str = None,
        reference_id: str = None,
        commission: Decimal = Decimal('0')
    ) -> WalletTransaction:
        """
        Credit seller wallet (e.g., when escrow releases)
        
        Args:
            store: Store object
            amount: Amount to credit (after commission deduction)
            description: Transaction description
            reference_type: Type of reference (order, escrow, adjustment)
            reference_id: ID of the reference
            commission: Platform commission amount (for tracking)
            
        Returns:
            WalletTransaction object
        """
        wallet = WalletService.get_or_create_wallet(store)
        
        # Update balances
        wallet.balance += amount
        wallet.totalEarnings += amount
        wallet.totalCommission += commission
        wallet.lastCreditAt = datetime.utcnow()
        
        # Create transaction record
        tx = WalletTransaction(
            walletID=wallet.id,
            type=WalletTransactionType.CREDIT,
            status=WalletTransactionStatus.COMPLETED,
            amount=amount,
            balanceAfter=wallet.balance,
            referenceType=reference_type,
            referenceID=reference_id,
            description=description,
            completedAt=datetime.utcnow()
        )
        db.session.add(tx)
        db.session.commit()
        
        logger.info(f"Credited GHS {amount} to wallet {wallet.id}, new balance: {wallet.balance}")
        
        return tx
    
    @staticmethod
    def get_pending_balance(store: Store):
        """This function gets the pending balance of the store if store wallet does not exist it creates one"""
        wallet = WalletService.get_or_create_wallet(store)
        pendingBal = wallet.pendingBalance
        return pendingBal if bool(pendingBal) else Decimal(0)
        
    
    @staticmethod
    def add_pending_balance(store: Store, amount: Decimal) -> None:
        """Add to pending balance (when order is paid but not yet released)"""
        wallet = WalletService.get_or_create_wallet(store)
        wallet.pendingBalance += amount
        db.session.commit()
    
    @staticmethod
    def release_pending_to_balance(
        store: Store,
        amount: Decimal,
        order_id: str,
        order_number: str,
        commission: Decimal
    ) -> WalletTransaction:
        """
        Move amount from pending to available balance (escrow release)
        
        Args:
            store: Store object
            amount: Net amount to credit (after commission)
            order_id: Order ID
            order_number: Order number for description
            commission: Commission deducted
            
        Returns:
            WalletTransaction
        """
        wallet = WalletService.get_or_create_wallet(store)
        
        # Move from pending to available
        wallet.pendingBalance -= (amount + commission)  # Remove gross amount from pending
        
        # Credit net amount
        tx = WalletService.credit_wallet(
            store=store,
            amount=amount,
            description=f"Earnings from order #{order_number}",
            reference_type="order",
            reference_id=order_id,
            commission=commission
        )
        
        return tx
    
    @staticmethod
    def withdraw(
        store: Store,
        amount: Decimal,
        account_id: str = None
    ) -> Dict:
        """
        Withdraw funds from wallet to MoMo or Bank
        
        Args:
            store: Store object
            amount: Amount to withdraw
            account_id: Specific account ID (optional, uses default)
            
        Returns:
            Dict with withdrawal result
        """
        wallet = WalletService.get_or_create_wallet(store)
        
        # Check if withdrawal is allowed
        check = wallet.can_withdraw(amount)
        if not check["allowed"]:
            return {
                "success": False,
                "error": check["reason"]
            }
        
        # Get payout account
        if account_id:
            account = Account.query.filter_by(id=account_id, storeID=store.id).first()
        else:
            account = Account.query.filter_by(storeID=store.id, isDefault=True).first()
        
        if not account:
            return {
                "success": False,
                "error": "No payout account configured. Add a MoMo or bank account first."
            }
        
        if not account.recipientCode:
            return {
                "success": False,
                "error": "Payout account not verified. Please re-add the account."
            }
        
        # Generate withdrawal reference
        reference = f"WD-{store.storeSlug[:8]}-{shortuuid.uuid()[:8]}".upper()
        
        # Create pending withdrawal transaction
        tx = WalletTransaction(
            walletID=wallet.id,
            type=WalletTransactionType.DEBIT,
            status=WalletTransactionStatus.PENDING,
            amount=amount,
            balanceAfter=wallet.balance - amount,
            accountID=account.id,
            transferReference=reference,
            description=f"Withdrawal to {account.type.value.replace('_', ' ')} ({account.provider})"
        )
        db.session.add(tx)
        
        # Deduct from wallet immediately (optimistic)
        wallet.balance -= amount
        db.session.commit()
        
        # Initiate transfer via Paystack
        transfer_result = PaymentService.initiate_transfer(
            amount=float(amount),
            recipient_code=account.recipientCode,
            reference=reference,
            reason=f"Campuzon Withdrawal - {store.storeName}"
        )
        
        if transfer_result.get("success"):
            tx.transferCode = transfer_result.get("transfer_code")
            tx.status = WalletTransactionStatus.COMPLETED
            tx.completedAt = datetime.utcnow()
            
            wallet.totalWithdrawn += amount
            wallet.lastWithdrawalAt = datetime.utcnow()
            
            db.session.commit()
            
            # Send SMS notification
            try:
                SMSService.send_payout_initiated(
                    phone=store.phoneNumber,
                    amount=float(amount),
                    account_type=account.type.value.replace('_', ' '),
                    last_four=account.number[-4:]
                )
            except Exception as e:
                logger.error(f"Failed to send withdrawal SMS: {e}")
            
            logger.info(f"Withdrawal successful: {reference}, GHS {amount}")
            
            return {
                "success": True,
                "message": f"GHS {amount:.2f} sent to your {account.type.value.replace('_', ' ')}",
                "transactionId": str(tx.id),
                "reference": reference,
                "amount": float(amount),
                "newBalance": float(wallet.balance),
                "account": {
                    "type": account.type.value,
                    "provider": account.provider,
                    "lastFour": account.number[-4:]
                }
            }
        else:
            # Reverse the deduction
            wallet.balance += amount
            tx.status = WalletTransactionStatus.FAILED
            tx.note = transfer_result.get("message", "Transfer failed")
            db.session.commit()
            
            logger.error(f"Withdrawal failed: {reference}, reason: {tx.note}")
            
            return {
                "success": False,
                "error": transfer_result.get("message", "Withdrawal failed. Please try again.")
            }
    
    @staticmethod
    def get_transactions(
        store: Store,
        page: int = 1,
        per_page: int = 20,
        tx_type: str = None
    ) -> Dict:
        """
        Get wallet transaction history
        
        Args:
            store: Store object
            page: Page number
            per_page: Items per page
            tx_type: Filter by type (credit, debit)
            
        Returns:
            Dict with transactions and pagination
        """
        wallet = WalletService.get_or_create_wallet(store)
        
        query = WalletTransaction.query.filter_by(walletID=wallet.id)
        
        if tx_type:
            if tx_type.lower() == 'credit':
                query = query.filter_by(type=WalletTransactionType.CREDIT)
            elif tx_type.lower() == 'debit':
                query = query.filter_by(type=WalletTransactionType.DEBIT)
        
        query = query.order_by(WalletTransaction.dateCreated.desc())
        
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        return {
            "transactions": [tx.to_dict() for tx in pagination.items],
            "pagination": {
                "page": page,
                "perPage": per_page,
                "total": pagination.total,
                "pages": pagination.pages,
                "hasNext": pagination.has_next,
                "hasPrev": pagination.has_prev
            }
        }
    
    @staticmethod
    def freeze_wallet(wallet: Wallet, reason: str) -> None:
        """Admin: Freeze a wallet (fraud prevention)"""
        wallet.isFrozen = True
        wallet.frozenReason = reason
        db.session.commit()
        logger.warning(f"Wallet {wallet.id} frozen: {reason}")
    
    @staticmethod
    def unfreeze_wallet(wallet: Wallet) -> None:
        """Admin: Unfreeze a wallet"""
        wallet.isFrozen = False
        wallet.frozenReason = None
        db.session.commit()
        logger.info(f"Wallet {wallet.id} unfrozen")
