"""
Order Fulfillment Functions
Business logic for seller order processing
"""
from __future__ import annotations
from datetime import datetime
from typing import Dict, List, Optional
import logging

from flask import current_app

from helpers.extensions.database import db
from models.operations import Order, OrderStatus, OrderItem, DeliveryMethod
from models.store import Store

logger = logging.getLogger(__name__)


class OrderFulfillment:
    """Handles seller-side order operations"""
    
    @staticmethod
    def get_store_orders(
        store: Store,
        status: Optional[OrderStatus] = None,
        page: int = 1,
        per_page: int = 20
    ) -> Dict:
        """
        Get orders for a store with pagination
        
        Args:
            store: Store object
            status: Filter by status
            page: Page number
            per_page: Items per page
            
        Returns:
            Dict with orders and pagination info
        """
        query = Order.query.filter_by(storeID=store.id)
        
        if status:
            query = query.filter_by(status=status)
        
        pagination = query.order_by(Order.dateCreated.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        return {
            "orders": pagination.items,
            "total": pagination.total,
            "pages": pagination.pages,
            "currentPage": page
        }
    
    @staticmethod
    def confirm_order(order: Order) -> Order:
        """
        Seller confirms an order
        
        Args:
            order: Order to confirm
            
        Returns:
            Updated Order
        """
        if bool(order.status != OrderStatus.PAID):
            raise ValueError("Order must be in PAID status to confirm")
        
        order.status = OrderStatus.PROCESSING  # type: ignore[assignment]
        
        logger.info(f"Order {order.orderNumber} confirmed by seller")
        
        return order
    
    @staticmethod
    def mark_processing(order: Order) -> Order:
        """
        Mark order as being processed/prepared
        
        Args:
            order: Order to update
            
        Returns:
            Updated Order
        """
        if bool(order.status != OrderStatus.PAID):
            raise ValueError("Order must be PAID to mark as processing")
        
        order.status = OrderStatus.PROCESSING  # type: ignore[assignment]
        
        logger.info(f"Order {order.orderNumber} marked as processing")
        
        return order
    
    @staticmethod
    def mark_ready_for_pickup(order: Order, pickup_instructions: Optional[str] = None) -> Order:
        """
        Mark order as ready for pickup
        
        Args:
            order: Order to update
            pickup_instructions: Optional pickup instructions
            
        Returns:
            Updated Order
        """
        if order.status not in [OrderStatus.PAID, OrderStatus.PROCESSING]:  # type: ignore[operator]
            raise ValueError("Invalid order status for this operation")
        
        if bool(order.deliveryMethod != DeliveryMethod.PICKUP):
            raise ValueError("This order is not for pickup")
        
        order.status = OrderStatus.SHIPPED  # type: ignore[assignment]
        order.shippedAt = datetime.utcnow()  # type: ignore[assignment]
        if pickup_instructions:
            order.sellerNote = pickup_instructions  # type: ignore[assignment]
        
        logger.info(f"Order {order.orderNumber} ready for pickup")
        
        return order
    
    @staticmethod
    def mark_shipped(
        order: Order,
        delivery_service: Optional[str] = None,
        tracking_number: Optional[str] = None,
        estimated_delivery: Optional[datetime] = None
    ) -> Order:
        """
        Mark order as shipped/out for delivery
        
        Args:
            order: Order to update
            delivery_service: Delivery service name
            tracking_number: Tracking number if available
            estimated_delivery: Estimated delivery datetime
            
        Returns:
            Updated Order
        """
        if order.status not in [OrderStatus.PAID, OrderStatus.PROCESSING]:  # type: ignore[operator]
            raise ValueError("Invalid order status for shipping")
        
        if bool(order.deliveryMethod != DeliveryMethod.DELIVERY):
            raise ValueError("This order is not for delivery")
        
        order.status = OrderStatus.SHIPPED  # type: ignore[assignment]
        order.shippedAt = datetime.utcnow()  # type: ignore[assignment]
        # Store shipping details in deliveryNotes
        import json
        shipping_info = {}
        if delivery_service:
            shipping_info["deliveryService"] = delivery_service
        if tracking_number:
            shipping_info["trackingNumber"] = tracking_number
        if estimated_delivery:
            shipping_info["estimatedDelivery"] = estimated_delivery.isoformat()
        if shipping_info:
            order.deliveryNotes = json.dumps(shipping_info)  # type: ignore[assignment]
        
        logger.info(f"Order {order.orderNumber} shipped")
        
        return order
    
    @staticmethod
    def mark_delivered(order: Order) -> Order:
        """
        Seller marks order as delivered
        Starts the 12-hour escrow countdown for buyer confirmation
        
        Args:
            order: Order to update
            
        Returns:
            Updated Order
        """
        valid_statuses = [
            OrderStatus.SHIPPED,
            OrderStatus.PROCESSING,
            OrderStatus.PAID
        ]
        
        if order.status not in valid_statuses:  # type: ignore[operator]
            raise ValueError("Invalid order status for delivery confirmation")
        
        order.status = OrderStatus.DELIVERED  # type: ignore[assignment]
        order.deliveredAt = datetime.utcnow()  # type: ignore[assignment]
        
        logger.info(f"Order {order.orderNumber} marked as delivered")
        
        return order
    
    @staticmethod
    def reject_order(order: Order, reason: str) -> Order:
        """
        Seller rejects an order
        
        Args:
            order: Order to reject
            reason: Rejection reason
            
        Returns:
            Updated Order
        """
        if order.status not in [OrderStatus.PENDING, OrderStatus.PAID]:  # type: ignore[operator]
            raise ValueError("Order cannot be rejected at this stage")
        
        # Restore stock
        for item in order.items:
            item.product.stock += item.quantity
        
        order.status = OrderStatus.CANCELLED  # type: ignore[assignment]
        order.sellerNote = f"Rejected: {reason}"  # type: ignore[assignment]
        
        # If paid, trigger refund
        if bool(order.status == OrderStatus.PAID):
            from functions.custom.escrow_management import EscrowManager
            escrow = order.escrow
            if escrow:
                EscrowManager.process_refund(escrow, reason=f"Order rejected: {reason}")
        
        logger.info(f"Order {order.orderNumber} rejected by seller: {reason}")
        
        return order
    
    @staticmethod
    def get_order_stats(store: Store) -> Dict:
        """
        Get order statistics for a store
        
        Returns:
            Dict with order stats
        """
        from sqlalchemy import func
        
        total_orders = Order.query.filter_by(storeID=store.id).count()
        
        pending_orders = Order.query.filter_by(
            storeID=store.id,
            status=OrderStatus.PENDING
        ).count()
        
        confirmed_orders = Order.query.filter_by(
            storeID=store.id,
            status=OrderStatus.PAID
        ).count()
        
        processing_orders = Order.query.filter(
            Order.storeID == store.id,
            Order.status.in_([OrderStatus.PROCESSING, OrderStatus.SHIPPED])
        ).count()
        
        completed_orders = Order.query.filter_by(
            storeID=store.id,
            status=OrderStatus.COMPLETED
        ).count()
        
        cancelled_orders = Order.query.filter(
            Order.storeID == store.id,
            Order.status == OrderStatus.CANCELLED  # type: ignore[arg-type]
        ).count()
        
        # Revenue from completed orders
        revenue = db.session.query(func.sum(Order.subtotal)).filter(
            Order.storeID == store.id,
            Order.status == OrderStatus.COMPLETED
        ).scalar() or 0
        
        return {
            "totalOrders": total_orders,
            "pendingOrders": pending_orders,
            "confirmedOrders": confirmed_orders,
            "processingOrders": processing_orders,
            "completedOrders": completed_orders,
            "cancelledOrders": cancelled_orders,
            "totalRevenue": float(revenue),
            "fulfillmentRate": round((completed_orders / total_orders * 100), 2) if total_orders > 0 else 0
        }
    
    @staticmethod
    def get_pending_actions(store: Store) -> Dict:
        """
        Get orders requiring seller action
        
        Returns:
            Dict with orders needing attention
        """
        # Orders needing confirmation
        awaiting_confirmation = Order.query.filter_by(
            storeID=store.id,
            status=OrderStatus.PAID
        ).order_by(Order.dateCreated.asc()).all()
        
        # Orders to process
        to_process = Order.query.filter_by(
            storeID=store.id,
            status=OrderStatus.PAID
        ).order_by(Order.paidAt.asc()).all()
        
        # Orders to ship/mark ready
        to_fulfill = Order.query.filter_by(
            storeID=store.id,
            status=OrderStatus.PROCESSING
        ).order_by(Order.dateUpdated.asc()).all()
        
        return {
            "awaitingConfirmation": len(awaiting_confirmation),
            "toProcess": len(to_process),
            "toFulfill": len(to_fulfill),
            "orders": {
                "awaitingConfirmation": [
                    {"id": str(o.id), "orderNumber": o.orderNumber, "total": float(o.subtotal)}
                    for o in awaiting_confirmation[:5]
                ],
                "toProcess": [
                    {"id": str(o.id), "orderNumber": o.orderNumber, "total": float(o.subtotal)}
                    for o in to_process[:5]
                ],
                "toFulfill": [
                    {"id": str(o.id), "orderNumber": o.orderNumber, "total": float(o.subtotal)}
                    for o in to_fulfill[:5]
                ]
            }
        }
