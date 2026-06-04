"""
Dispute Resolution Functions (Admin)
Business logic for handling disputes between buyers and sellers
"""
from __future__ import annotations
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
import logging

from sqlalchemy import or_

from helpers.extensions.database import db
from models.operations import (
    Dispute, DisputeStatus, DisputeReason,
    Order, OrderStatus, Escrow, EscrowStatus
)
from models.chat import (
    Conversation, ChatMessage
)
from models.users import User
from models.store import Store
from models.admin import Admin

logger = logging.getLogger(__name__)


class DisputeResolver:
    """Admin operations for dispute management and resolution"""
    
    @staticmethod
    def get_disputes(
        status: DisputeStatus, #if the admin wants to filter by status there should be a an option with the values to select from
        dispute_reason: DisputeReason, # same here, inform kwesi and kelvin
        priority: bool = False,
        assigned_to: str = "",
        page: int = 1,
        per_page: int = 20
    ) -> Tuple[List[Dispute], int]:
        """
        Get disputes with filters
        
        Args:
            status: Filter by status
            dispute_reason: Filter by reason
            priority: Filter by priority
            assigned_to: Filter by assigned admin
            page: Page number
            per_page: Items per page
            
        Returns:
            Tuple of (disputes list, total count)
        """
        query = Dispute.query
        
        if status:
            query = query.filter(Dispute.status == status)
        
        if dispute_reason:
            query = query.filter(Dispute.reason == dispute_reason)
        
        if priority:
            """Get all the disputes under review for it come be completed, that should be a priority"""
            query = query.filter(Dispute.status == DisputeStatus.UNDER_REVIEW)
        
        if assigned_to:
            query = query.filter(Dispute.assignedTo == assigned_to)
        
        total = query.count()
        disputes = query.order_by(
            Dispute.status,  # High priority first
            Dispute.dateCreated.asc()   # Oldest first
        ).paginate(page=page, per_page=per_page, error_out=False).items
        
        return disputes, total
    
    @staticmethod
    def get_open_disputes() -> List[Dispute]:
        """Get all open/in-review disputes"""
        return Dispute.query.filter(
            Dispute.status.in_([DisputeStatus.OPEN, DisputeStatus.UNDER_REVIEW])
        ).order_by(Dispute.dateCreated.asc()).all()
    
    @staticmethod
    def get_dispute_details(dispute: Dispute) -> Dict:
        """Get comprehensive dispute details"""
        order = dispute.order
        buyer = User.query.get(order.userID)
        store = Store.query.get(order.storeID)
        seller = User.query.get(store.ownerID) if store else None
        
        result = {
            "id": str(dispute.id),
            "orderID": dispute.orderID,
            "status": dispute.status.value,
            "reason": dispute.reason.value,
            "description": dispute.description,
            "createdAt": dispute.dateCreated.isoformat(),
            "order": {
                "id": str(order.id),
                "orderNumber": order.orderNumber,
                "status": order.status.value,
                "totalAmount": float(str(order.totalAmount)),
                "subtotal": float(str(order.subtotal))
            },
            "buyer": {
                "id": str(buyer.id),
                "name": f"{buyer.firstName} {buyer.lastName}",
                "email": buyer.email
            } if buyer else None,
            "seller": {
                "id": str(seller.id),
                "name": f"{seller.firstName} {seller.lastName}",
                "storeName": store.storeName
            } if seller and store else None,
            "escrow": None,
            "messages": [],
            "evidence": dispute.evidence if dispute.evidence is not None else None,
            "resolution": dispute.resolution
        }
        
        # Add escrow info
        escrow = order.escrow
        if escrow:
            result["escrow"] = {
                "id": str(escrow.id),
                "amount": float(str(escrow.amount)),
                "status": escrow.status.value,
                "holdUntil": escrow.holdUntil.isoformat() if escrow.holdUntil is not None else None
            }
        
        # Get all messages associated to the products in this order
        product_ids = [item.productID for item in order.items]
        conversations = Conversation.query.filter(
            or_(
                Conversation.productID.in_(product_ids),
                Conversation.orderID == order.id
            )
        ).all()
        
        messages = []
        for convo in conversations:
            convo_messages = ChatMessage.query.filter_by(
                conversationID=convo.id
            ).all()
            messages.extend(convo_messages)
        
        result["messages"] = [
            {
                "id": str(m.id),
                "senderType": m.messageType,
                "senderID": str(m.senderID),
                "message": m.content,
                "createdAt": m.dateCreated.isoformat()
            }
            for m in messages
        ]
        
        
        return result
    
    @staticmethod
    def assign_dispute(dispute: Dispute, admin: Admin) -> Dispute:
        """Assign a dispute to an admin for handling"""
        dispute.assignedTo = admin.id  # type: ignore[assignment]
        dispute.assignedDate = datetime.utcnow()  # type: ignore[assignment]
        
        if bool(dispute.status == DisputeStatus.OPEN):
            dispute.status = DisputeStatus.UNDER_REVIEW  # type: ignore[assignment]
        
        logger.info(f"Dispute {dispute.id} assigned to admin {admin.id}")
        
        return dispute
    
    @staticmethod
    def add_admin_resolution(dispute: Dispute, admin: Admin, message) -> Dispute:
        """Add an admin message to the dispute"""
        dispute.resolution = message 
        db.session.commit()
        
        logger.info(f"Admin {admin.id} added message to dispute {dispute.id}")
        
        return dispute
    
    @staticmethod
    def extend_escrow_for_dispute(dispute: Dispute, admin: Admin, hours: int = 72) -> Dispute:
        """Extend escrow period during dispute investigation"""
        from functions.custom.escrow_management import EscrowManager
        
        escrow = dispute.order.escrow
        if escrow and escrow.status == EscrowStatus.HOLDING:
            EscrowManager.extend_escrow(
                escrow,
                hours=hours,
                reason=f"Dispute investigation: {dispute.id}"
            )
            
            logger.info(f"Escrow extended by {hours}h for dispute {dispute.id}")
        
        return dispute
    
    @staticmethod
    def resolve_in_buyer_favor(
        dispute: Dispute,
        admin: Admin,
        notes: str,
        refund_amount: Optional[Decimal] = None
    ) -> Dict:
        """
        Resolve dispute in buyer's favor (refund)
        
        Args:
            dispute: Dispute to resolve
            admin: Admin resolving
            notes: Resolution notes
            refund_amount: Amount to refund (default: full amount)
            
        Returns:
            Dict with resolution details
        """
        from functions.custom.escrow_management import EscrowManager
        
        order = dispute.order
        escrow = order.escrow
        
        if not escrow or escrow.status != EscrowStatus.HOLDING:
            raise ValueError("No escrow available for refund")
        
        # Default to full refund
        if refund_amount is None:
            refund_amount = escrow.amount
        
        # Process refund
        refund_result = EscrowManager.process_refund(
            escrow,
            refund_amount=refund_amount,
            reason=f"Dispute resolved in buyer favor: {notes}"
        )
        
        # Update dispute
        dispute.status = DisputeStatus.RESOLVED_BUYER  # type: ignore[assignment]
        dispute.resolution = notes  # type: ignore[assignment]
        dispute.resolvedAt = datetime.utcnow()  # type: ignore[assignment]
        dispute.resolvedByID = admin.id  # type: ignore[assignment] — NOTE: FK is to users.id, admin must exist in users table
        
        logger.info(f"Dispute {dispute.id} resolved in buyer favor by admin {admin.id}")
        
        return {
            "success": True,
            "outcome": "buyer_favor",
            "refundAmount": float(str(refund_amount)),
            "disputeID": str(dispute.id)
        }
    
    @staticmethod
    def resolve_in_seller_favor(
        dispute: Dispute,
        admin: Admin,
        notes: str
    ) -> Dict:
        """
        Resolve dispute in seller's favor (release escrow)
        
        Args:
            dispute: Dispute to resolve
            admin: Admin resolving
            notes: Resolution notes
            
        Returns:
            Dict with resolution details
        """
        from functions.custom.escrow_management import EscrowManager
        
        order = dispute.order
        escrow = order.escrow
        
        if escrow and escrow.status == EscrowStatus.HOLDING:
            # Release escrow to seller
            EscrowManager.release_escrow(escrow, released_by=f"admin:{admin.id}")
        
        # Update dispute
        dispute.status = DisputeStatus.RESOLVED_SELLER  # type: ignore[assignment]
        dispute.resolution = notes  # type: ignore[assignment]
        dispute.resolvedAt = datetime.utcnow()  # type: ignore[assignment]
        dispute.resolvedByID = admin.id  # type: ignore[assignment]
        
        logger.info(f"Dispute {dispute.id} resolved in seller favor by admin {admin.id}")
        
        return {
            "success": True,
            "outcome": "seller_favor",
            "disputeID": str(dispute.id)
        }
    
    @staticmethod
    def resolve_with_partial_refund(
        dispute: Dispute,
        admin: Admin,
        notes: str,
        refund_percentage: int
    ) -> Dict:
        """
        Resolve with partial refund (compromise)
        
        Args:
            dispute: Dispute to resolve
            admin: Admin resolving
            notes: Resolution notes
            refund_percentage: Percentage to refund (0-100)
            
        Returns:
            Dict with resolution details
        """
        if refund_percentage < 0 or refund_percentage > 100:
            raise ValueError("Refund percentage must be between 0 and 100")
        
        order = dispute.order
        escrow = order.escrow
        
        if not escrow or escrow.status != EscrowStatus.HOLDING:
            raise ValueError("No escrow available")
        
        # Calculate refund amount
        escrow_amount = Decimal(str(escrow.amount))
        seller_commission = Decimal(str(escrow.sellerCommission))
        buyer_fee = Decimal(str(escrow.buyerFee))
        refund_amount = (escrow_amount * Decimal(refund_percentage)) / Decimal('100')
        seller_amount = escrow_amount - refund_amount - seller_commission - buyer_fee
        
        # Process partial refund
        from functions.custom.escrow_management import EscrowManager
        
        if refund_amount > 0:
            EscrowManager.process_refund(
                escrow,
                refund_amount=refund_amount,
                reason=f"Partial refund ({refund_percentage}%): {notes}"
            )
        
        # Update dispute
        dispute.status = DisputeStatus.RESOLVED_BUYER  # type: ignore[assignment] — Partial refund favors buyer
        dispute.resolution = f"Partial refund ({refund_percentage}%): {notes}"  # type: ignore[assignment]
        dispute.resolvedAt = datetime.utcnow()  # type: ignore[assignment]
        dispute.resolvedByID = admin.id  # type: ignore[assignment]
        
        logger.info(f"Dispute {dispute.id} resolved with {refund_percentage}% refund by admin {admin.id}")
        
        return {
            "success": True,
            "outcome": "partial_refund",
            "refundPercentage": refund_percentage,
            "refundAmount": float(str(refund_amount)),
            "sellerAmount": float(str(seller_amount)) if seller_amount > 0 else 0,
            "disputeID": str(dispute.id)
        }
    
    @staticmethod
    def close_dispute_no_action(dispute: Dispute, admin: Admin, reason: str) -> Dispute:
        """Close dispute without action (invalid/spam)"""
        dispute.status = DisputeStatus.CLOSED  # type: ignore[assignment]
        dispute.resolution = f"Closed - no action: {reason}"  # type: ignore[assignment]
        dispute.resolvedAt = datetime.utcnow()  # type: ignore[assignment]
        dispute.resolvedByID = admin.id  # type: ignore[assignment]
        
        logger.info(f"Dispute {dispute.id} closed with no action by admin {admin.id}")
        
        return dispute
    
    @staticmethod
    def get_dispute_stats() -> Dict:
        """Get dispute statistics"""
        total = Dispute.query.count()
        
        by_status = {
            "open": Dispute.query.filter_by(status=DisputeStatus.OPEN).count(),
            "underReview": Dispute.query.filter_by(status=DisputeStatus.UNDER_REVIEW).count(),
            "resolvedBuyer": Dispute.query.filter_by(status=DisputeStatus.RESOLVED_BUYER).count(),
            "resolvedSeller": Dispute.query.filter_by(status=DisputeStatus.RESOLVED_SELLER).count(),
            "closed": Dispute.query.filter_by(status=DisputeStatus.CLOSED).count(),
            "cancelled": Dispute.query.filter_by(status=DisputeStatus.CANCELLED).count()
        }
        
        # Average resolution time (for resolved disputes)
        resolved_disputes = Dispute.query.filter(
            Dispute.status.in_([DisputeStatus.RESOLVED_BUYER, DisputeStatus.RESOLVED_SELLER])
        ).all()
        if resolved_disputes:
            total_time = sum(
                (d.resolvedAt - d.dateCreated).total_seconds()
                for d in resolved_disputes
                if d.resolvedAt and d.dateCreated
            )
            avg_resolution_hours = (total_time / len(resolved_disputes)) / 3600
        else:
            avg_resolution_hours = 0
        
        # Disputes this week
        week_ago = datetime.utcnow() - timedelta(days=7)
        new_this_week = Dispute.query.filter(Dispute.dateCreated >= week_ago).count()
        
        return {
            "total": total,
            "byStatus": by_status,
            "activeDisputes": by_status["open"] + by_status["underReview"],
            "averageResolutionHours": round(avg_resolution_hours, 1),
            "newThisWeek": new_this_week
        }
