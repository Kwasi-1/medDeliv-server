"""
Payout Processing Functions
Business logic for seller payouts and earnings
"""
from __future__ import annotations
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional
import logging

from flask import current_app
from sqlalchemy import func

from helpers.extensions.database import db
from models.operations import (
    Order, OrderStatus, Escrow, EscrowStatus,
    Transaction, TransactionType, TransactionStatus
)
from models.store import Store, Account, AccountType

logger = logging.getLogger(__name__)


class PayoutProcessor:
    """Handles seller payout operations"""
    
    @staticmethod
    def get_earnings_summary(store: Store, period: str = "all") -> Dict:
        """
        Get earnings summary for a store
        
        Args:
            store: Store object
            period: 'today', 'week', 'month', 'year', 'all'
            
        Returns:
            Dict with earnings breakdown
        """
        now = datetime.utcnow()
        
        # Determine date filter
        if period == "today":
            start_date = now.replace(hour=0, minute=0, second=0, microsecond=0)
        elif period == "week":
            start_date = now - timedelta(days=7)
        elif period == "month":
            start_date = now - timedelta(days=30)
        elif period == "year":
            start_date = now - timedelta(days=365)
        else:
            start_date = None
        
        # Base query for completed orders
        base_query = Order.query.filter(
            Order.storeID == store.id,
            Order.status == OrderStatus.COMPLETED
        )
        
        if start_date:
            base_query = base_query.filter(Order.completedAt >= start_date)
        
        # Total sales (subtotal - what buyer pays minus platform fee)
        total_sales = db.session.query(func.sum(Order.subtotal)).filter(
            Order.storeID == store.id,
            Order.status == OrderStatus.COMPLETED
        )
        if start_date:
            total_sales = total_sales.filter(Order.completedAt >= start_date)
        total_sales = total_sales.scalar() or Decimal('0')
        
        # Total commission paid
        commission_query = db.session.query(func.sum(Escrow.sellerCommission)).join(
            Order, Order.id == Escrow.orderID
        ).filter(
            Order.storeID == store.id,
            Escrow.status == EscrowStatus.RELEASED
        )
        if start_date:
            commission_query = commission_query.filter(Escrow.releasedAt >= start_date)
        total_commission = commission_query.scalar() or Decimal('0')
        
        # Net earnings (what seller actually receives)
        net_earnings = total_sales - total_commission
        
        # Pending earnings (in escrow)
        pending_query = db.session.query(
            func.sum(Order.subtotal),
            func.sum(Escrow.sellerCommission)
        ).join(
            Escrow, Escrow.orderID == Order.id
        ).filter(
            Order.storeID == store.id,
            Escrow.status == EscrowStatus.HOLDING
        )
        pending_result = pending_query.first()
        pending_sales = pending_result[0] if pending_result and pending_result[0] is not None else Decimal('0')
        pending_commission = pending_result[1] if pending_result and pending_result[1] is not None else Decimal('0')
        pending_earnings = pending_sales - pending_commission
        
        # Paid out
        paid_out = db.session.query(func.sum(Transaction.amount)).filter(
            Transaction.type == TransactionType.PAYOUT,
            Transaction.status == TransactionStatus.SUCCESS
        ).join(
            Order, Order.id == Transaction.orderID
        ).filter(
            Order.storeID == store.id
        )
        if start_date:
            paid_out = paid_out.filter(Transaction.dateCompleted >= start_date)
        paid_out = paid_out.scalar() or Decimal('0')
        
        return {
            "period": period,
            "totalSales": total_sales,
            "totalCommission": total_commission,
            "commissionRate": "5%",
            "netEarnings": net_earnings,
            "pendingEarnings": pending_earnings,
            "paidOut": paid_out,
            "availableForPayout": (net_earnings - paid_out)
        }
    
    @staticmethod
    def get_payout_history(
        store: Store,
        page: int = 1,
        per_page: int = 20
    ) -> Dict:
        """
        Get payout transaction history
        
        Args:
            store: Store object
            page: Page number
            per_page: Items per page
            
        Returns:
            Dict with payout history
        """
        query = Transaction.query.filter(
            Transaction.type == TransactionType.PAYOUT
        ).join(
            Order, Order.id == Transaction.orderID
        ).filter(
            Order.storeID == store.id
        ).order_by(Transaction.dateCreated.desc())
        
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        payouts = []
        for tx in pagination.items:
            payouts.append({
                "id": str(tx.id),
                "orderNumber": tx.order.orderNumber,
                "amount": float(tx.amount),
                "status": tx.status.value,
                "reference": tx.paystackReference,
                "createdAt": tx.createdAt.isoformat() if tx.createdAt else None,
                "completedAt": tx.completedAt.isoformat() if tx.completedAt else None
            })
        
        return {
            "payouts": payouts,
            "total": pagination.total,
            "pages": pagination.pages,
            "currentPage": page
        }
    
    @staticmethod
    def get_escrow_status(store: Store) -> Dict:
        """
        Get current escrow status for all store orders
        
        Returns:
            Dict with escrow summary
        """
        # Active escrows
        active_escrows = db.session.query(
            Escrow
        ).join(
            Order, Order.id == Escrow.orderID
        ).filter(
            Order.storeID == store.id,
            Escrow.status == EscrowStatus.HOLDING
        ).all()
        
        total_held = sum(
            e.amount - e.sellerCommission - e.buyerFee
            for e in active_escrows
        )
        
        # Upcoming releases (next 24 hours)
        next_24h = datetime.utcnow() + timedelta(hours=24)
        upcoming = [
            e for e in active_escrows
            if e.holdUntil.isoformat() <= next_24h
        ]
        
        upcoming_amount = sum(
            e.amount - e.sellerCommission - e.buyerFee
            for e in upcoming
        )
        
        return {
            "activeEscrows": len(active_escrows),
            "totalHeld": total_held,
            "upcomingReleases": len(upcoming),
            "upcomingAmount": upcoming_amount,
            "escrows": [
                {
                    "id": str(e.id),
                    "orderNumber": e.order.orderNumber,
                    "amount": e.amount,
                    "sellerAmount": (e.amount - e.sellerCommission - e.buyerFee),
                    "releaseDate": e.holdUntil.isoformat(),
                    "hoursRemaining": max(0, (e.holdUntil - datetime.utcnow()).total_seconds() / 3600)
                }
                for e in active_escrows[:10]
            ]
        }
    
    @staticmethod
    def setup_payout_details(
        store: Store,
        account_name: str,
        account_number: str,
        bank_code: str,
        account_type: str = "bank"
    ) -> Dict:
        """
        Setup payout details for a store by creating/updating an Account
        
        Args:
            store: Store object
            account_name: Bank account holder name
            account_number: Bank account number
            bank_code: Bank code or MoMo provider
            account_type: 'bank' or 'mobile_money'
            
        Returns:
            Dict with setup result
        """
        from functions.custom.payment_processing import PaymentProcessor
        
        # Create Paystack transfer recipient
        result = PaymentProcessor.create_transfer_recipient(
            name=account_name,
            account_number=account_number,
            bank_code=bank_code
        )
        
        if result["success"]:
            # Check if account already exists
            existing_account = Account.query.filter_by(
                storeID=store.id,
                number=account_number,
                provider=bank_code
            ).first()
            
            if existing_account:
                # Update existing account
                existing_account.recipientCode = result["recipientCode"]
                existing_account.name = account_name
                existing_account.isVerified = True
                account = existing_account
            else:
                # Create new account
                acc_type = AccountType.MOBILE_MONEY if account_type == "mobile_money" else AccountType.BANK
                account = Account(**{
                    "storeID":store.id,
                    "name":account_name,
                    "number":account_number,
                    "provider":bank_code,
                    "type":acc_type,
                    "recipientCode":result["recipientCode"],
                    "isDefault":True,
                    "isVerified":True
                })
                
                # Set other accounts as non-default
                Account.query.filter(
                    Account.storeID == store.id,
                    Account.id != account.id
                ).update({"isDefault": False})
                
                db.session.add(account)
            
            db.session.commit()
            
            logger.info(f"Payout details setup for store {store.id}")
            
            return {
                "success": True,
                "message": "Payout details configured successfully",
                "accountDetails": {
                    "id": str(account.id),
                    "name": account_name,
                    "accountLast4": account_number[-4:],
                    "bank": result.get("details", {}).get("bank_name", bank_code),
                    "isDefault": account.isDefault
                }
            }
        else:
            return {
                "success": False,
                "error": result.get("error", "Failed to setup payout details")
            }
    
    @staticmethod
    def request_manual_payout(store: Store, amount: Decimal, account_id: str = '') -> Dict:
        """
        Request manual payout (for stores without auto-payout)
        
        Args:
            store: Store object
            amount: Specific amount (optional, defaults to all available)
            account_id: Specific account to pay to (optional, defaults to default account)
            
        Returns:
            Dict with request status
        """
        from helpers.custom.payment_service import PaymentService
        import shortuuid
        
        # Get payout account
        if account_id:
            payout_account = Account.query.filter_by(
                id=account_id,
                storeID=store.id
            ).first()
        else:
            # Use default account
            payout_account = Account.query.filter_by(
                storeID=store.id,
                isDefault=True
            ).first()
        
        if not payout_account:
            return {
                "success": False,
                "error": "No payout account configured. Please add a MoMo or bank account."
            }
        
        if not payout_account.recipientCode:
            return {
                "success": False,
                "error": "Payout account not properly verified. Please re-add the account."
            }
        
        # Calculate available balance
        summary = PayoutProcessor.get_earnings_summary(store)
        available = Decimal(str(summary["availableForPayout"]))
        
        if not amount:
            amount = available
        
        # Minimum payout amount (e.g., 1 GHS)
        min_payout = Decimal('1.00')
        if amount < min_payout:
            return {
                "success": False,
                "error": f"Minimum payout amount is GHS {min_payout}"
            }
        
        if amount > available:
            return {
                "success": False,
                "error": f"Requested amount exceeds available balance (GHS {available:.2f})"
            }
        
        # Generate unique payout reference
        payout_reference = f"PAYOUT-{store.storeSlug[:10]}-{shortuuid.uuid()[:8]}".upper()
        
        # Initiate transfer via Paystack
        transfer_result = PaymentService.initiate_transfer(
            amount=float(amount),
            recipient_code=payout_account.recipientCode,
            reference=payout_reference,
            reason=f"Campuzon Payout - {store.storeName}"
        )
        
        if not transfer_result.get('success'):
            logger.error(f"Payout transfer failed for store {store.id}: {transfer_result}")
            return {
                "success": False,
                "error": transfer_result.get('message', 'Payout transfer failed')
            }
        
        # Create payout transaction record
        payout_tx = Transaction(**{
          "transactionType":TransactionType.PAYOUT,
            "amount":amount,
            "status":TransactionStatus.PENDING,
            "paystackReference":payout_reference,
            "metadata":{
                "storeID": str(store.id),
                "accountID": str(payout_account.id),
                "accountType": payout_account.type.value,
                "provider": payout_account.provider,
                "transferCode": transfer_result.get('transfer_code'),
                "requestedAt": datetime.utcnow().isoformat(),
                "type": "manual_request"
            }  
        })
        db.session.add(payout_tx)
        db.session.commit()
        
        logger.info(f"Payout initiated for store {store.id}: GHS {amount} to {payout_account.type.value}")
        
        return {
            "success": True,
            "message": f"Payout of GHS {amount:.2f} initiated to your {payout_account.type.value.replace('_', ' ')}",
            "amount": float(amount),
            "transactionID": str(payout_tx.id),
            "reference": payout_reference,
            "account": {
                "type": payout_account.type.value,
                "provider": payout_account.provider,
                "lastFour": payout_account.number[-4:]
            }
        }
    
    @staticmethod
    def get_banks() -> List[Dict]:
        """Get list of supported banks"""
        from functions.custom.payment_processing import PaymentProcessor
        
        result = PaymentProcessor.get_banks()
        
        if result["success"]:
            return result["banks"]
        return []
