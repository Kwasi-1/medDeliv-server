"""
Escrow Management Functions
Business logic for 12-hour escrow protection system
"""
from __future__ import annotations
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, Optional, List
import logging

from flask import current_app

from helpers.extensions.database import db
from models.operations import (
    Order, OrderStatus, Escrow, EscrowStatus, 
    Transaction, TransactionType, TransactionStatus,
    PlatformRevenue, RevenueType, Dispute, DisputeStatus
)
from models.store import Store

logger = logging.getLogger(__name__)


class EscrowManager:
    """Handles escrow operations for buyer protection"""
    
    ESCROW_DURATION_HOURS = 12
    BUYER_FEE_PERCENT = Decimal('5.0')
    SELLER_COMMISSION_PERCENT = Decimal('5.0')
    
    @staticmethod
    def create_escrow(order: Order) -> Escrow:
        """
        Create escrow for a paid order
        
        Args:
            order: Paid order object
            
        Returns:
            Escrow object
        """
        release_time = datetime.utcnow() + timedelta(hours=EscrowManager.ESCROW_DURATION_HOURS)
        seller_commission = (order.subtotal * EscrowManager.SELLER_COMMISSION_PERCENT) / Decimal('100')
        seller_amount = order.subtotal - seller_commission
        
        escrow = Escrow(**{
            "orderID": order.id,
            "storeID": order.storeID,
            "amount": order.totalAmount,
            "status": EscrowStatus.HOLDING,
            "holdUntil": release_time,
            "buyerFee": order.serviceFee,  # Already calculated buyer fee
            "sellerCommission": seller_commission,
            "platformFee": order.serviceFee + seller_commission,
            "sellerAmount": seller_amount
        })
        
        db.session.add(escrow)
        
        logger.info(f"Escrow created for order {order.orderNumber}, release at {release_time}")
        
        return escrow
    
    @staticmethod
    def can_release_escrow(escrow: Escrow) -> Dict:
        """
        Check if escrow can be released
        
        Args:
            escrow: Escrow object
            
        Returns:
            Dict with canRelease status and reason
        """
        order = escrow.order
        
        # Check if there's an active dispute
        active_dispute = Dispute.query.filter_by(
            orderID=order.id
        ).filter(
            Dispute.status.in_([DisputeStatus.OPEN, DisputeStatus.UNDER_REVIEW])
        ).first()
        
        if active_dispute:
            return {
                "canRelease": False,
                "reason": "Active dispute exists on this order"
            }
        
        # Check if order is completed or time has passed
        if order.status == OrderStatus.COMPLETED:
            return {
                "canRelease": True,
                "reason": "Buyer confirmed delivery"
            }
        
        if bool(datetime.utcnow() >= escrow.holdUntil):
            return {
                "canRelease": True,
                "reason": "12-hour escrow period has passed"
            }
        
        return {
            "canRelease": False,
            "reason": f"Escrow releases at {escrow.holdUntil.isoformat()}" if escrow.holdUntil is not None else "Escrow hold time not set",
            "timeRemaining": str(escrow.holdUntil - datetime.utcnow()) if escrow.holdUntil is not None else None
        }
    
    @staticmethod
    def release_escrow(escrow: Escrow, released_by: str = "system") -> Dict:
        """
        Release escrow funds to seller's WALLET (not direct payout).
        Seller can withdraw from wallet anytime.
        
        Args:
            escrow: Escrow to release
            released_by: 'system', 'buyer', or 'admin'
            
        Returns:
            Dict with wallet credit details
        """
        from helpers.custom.wallet_service import WalletService
        
        order = escrow.order
        store = order.store
        
        # Check if can release
        check = EscrowManager.can_release_escrow(escrow)
        if not check["canRelease"]:
            raise ValueError(check["reason"])
        
        # Calculate seller payout
        # Seller gets: subtotal - seller commission
        seller_payout = order.subtotal - escrow.sellerCommission
        
        # Record platform revenue
        # Platform gets: buyer fee + seller commission
        total_revenue = escrow.buyerFee + escrow.sellerCommission
        platform_revenue = PlatformRevenue(**{
            "type": RevenueType.SELLER_COMMISSION,
            "amount": total_revenue,
            "orderID": order.id,
            "storeID": store.id,
            "description": f"Platform fees for order {order.orderNumber}"
        })
        db.session.add(platform_revenue)
        
        # Credit seller's WALLET instead of direct payout
        wallet_tx = WalletService.release_pending_to_balance(
            store=store,
            amount=seller_payout,
            order_id=str(order.id),
            order_number=order.orderNumber,
            commission=escrow.sellerCommission  # type: ignore[arg-type]
        )
        
        # Update escrow status
        escrow.status = EscrowStatus.RELEASED  # type: ignore[assignment]
        escrow.releasedAt = datetime.utcnow()  # type: ignore[assignment]
        
        # Update order if not already completed
        if order.status != OrderStatus.COMPLETED:
            order.status = OrderStatus.COMPLETED
            order.completedAt = datetime.utcnow()
        
        db.session.commit()
        
        # Multi-channel notification (email + SMS + push) to seller
        try:
            from helpers.custom.notification_service import NotificationService
            from models.users import User
            seller_user = User.query.get(store.ownerID)
            NotificationService.notify_funds_released(
                seller_phone=store.phoneNumber or "",
                seller_email=store.email or "",
                amount=float(seller_payout),
                order_id=order.orderNumber,
                seller_user=seller_user
            )
        except Exception as e:
            logger.error(f"Failed to send escrow release notification: {e}")
        
        logger.info(f"Escrow released to wallet for order {order.orderNumber}, amount: {seller_payout}")
        
        return {
            "success": True,
            "sellerPayout": float(seller_payout),
            "platformRevenue": float(str(total_revenue)),
            "releasedAt": escrow.releasedAt.isoformat() if escrow.releasedAt is not None else None,
            "creditedToWallet": True,
            "walletTransactionId": str(wallet_tx.id)
        }
    
    @staticmethod
    def process_refund(escrow: Escrow, refund_amount: Optional[Decimal] = None, reason: Optional[str] = None) -> Dict:
        """
        Process refund to buyer
        
        Args:
            escrow: Escrow to refund
            refund_amount: Amount to refund (default: full amount)
            reason: Refund reason
            
        Returns:
            Dict with refund details
        """
        from helpers.custom.utils import generate_transaction_reference
        import json
        
        order = escrow.order
        
        if bool(escrow.status != EscrowStatus.HOLDING):
            raise ValueError("Escrow is not in HOLDING status")
        
        # Default to full refund
        if refund_amount is None:
            refund_amount = escrow.amount  # type: ignore[assignment]
        
        # Create refund transaction
        refund_transaction = Transaction(**{
            "reference": generate_transaction_reference(),
            "orderID": order.id,
            "userID": order.userID,
            "type": TransactionType.REFUND,
            "amount": refund_amount,
            "fee": Decimal('0'),
            "netAmount": refund_amount,
            "status": TransactionStatus.PENDING,
            "description": reason,
            "transactionData": json.dumps({
                "buyerID": str(order.userID),
                "reason": reason,
                "originalPayment": float(str(escrow.amount))
            })
        })
        db.session.add(refund_transaction)
        
        # Update escrow
        escrow.status = EscrowStatus.REFUNDED  # type: ignore[assignment]
        
        # Update order
        order.status = OrderStatus.REFUNDED  # type: ignore[assignment]
        
        # Restore product stock
        for item in order.items:
            item.product.stock += item.quantity
        
        logger.info(f"Refund processed for order {order.orderNumber}, amount: {refund_amount}")
        
        return {
            "success": True,
            "refundAmount": float(str(refund_amount)),
            "transactionID": str(refund_transaction.id)
        }
    
    @staticmethod
    def extend_escrow(escrow: Escrow, hours: int, reason: str) -> Escrow:
        """
        Extend escrow hold period (used during disputes)
        
        Args:
            escrow: Escrow to extend
            hours: Additional hours to hold
            reason: Extension reason
            
        Returns:
            Updated Escrow
        """
        if bool(escrow.status != EscrowStatus.HOLDING):
            raise ValueError("Can only extend HOLDING escrow")
        
        escrow.holdUntil = escrow.holdUntil + timedelta(hours=hours)  # type: ignore[assignment]
        
        logger.info(f"Escrow extended for order {escrow.order.orderNumber} by {hours} hours. Reason: {reason}")
        
        return escrow
    
    @staticmethod
    def get_pending_releases() -> List[Escrow]:
        """Get escrows ready for automatic release"""
        return Escrow.query.filter(
            Escrow.status == EscrowStatus.HOLDING,
            Escrow.holdUntil <= datetime.utcnow()
        ).all()
    
    @staticmethod
    def process_automatic_releases() -> Dict:
        """
        Process all escrows ready for automatic release
        Called by scheduled job
        
        Returns:
            Dict with processing results
        """
        pending = EscrowManager.get_pending_releases()
        results = {
            "processed": 0,
            "failed": 0,
            "errors": []
        }
        
        for escrow in pending:
            try:
                # Check for active disputes
                check = EscrowManager.can_release_escrow(escrow)
                if check["canRelease"]:
                    EscrowManager.release_escrow(escrow, released_by="system")
                    results["processed"] += 1
            except Exception as e:
                logger.error(f"Auto-release failed for escrow {escrow.id}: {str(e)}")
                results["failed"] += 1
                results["errors"].append({
                    "escrowID": str(escrow.id),
                    "orderNumber": escrow.order.orderNumber,
                    "error": str(e)
                })
        
        db.session.commit()
        
        logger.info(f"Auto-release processed: {results['processed']} success, {results['failed']} failed")
        
        return results
    
    @staticmethod
    def get_escrow_summary(escrow: Escrow) -> Dict:
        """Get escrow details summary"""
        order = escrow.order
        
        return {
            "id": str(escrow.id),
            "orderNumber": order.orderNumber,
            "status": escrow.status.value if escrow.status is not None else None,
            "amount": float(str(escrow.amount)) if escrow.amount is not None else 0.0,
            "buyerFee": float(str(escrow.buyerFee)) if escrow.buyerFee is not None else 0.0,
            "sellerCommission": float(str(escrow.sellerCommission)) if escrow.sellerCommission is not None else 0.0,
            "holdUntil": escrow.holdUntil.isoformat() if escrow.holdUntil is not None else None,
            "isReleaseReady": bool(datetime.utcnow() >= escrow.holdUntil) if escrow.holdUntil is not None else False,
            "releasedAt": escrow.releasedAt.isoformat() if escrow.releasedAt is not None else None,
            "sellerPayout": float(str(escrow.sellerAmount)) if escrow.sellerAmount is not None else 0.0
        }
