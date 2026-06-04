"""
Order Processing Functions
Business logic for placing and managing orders
"""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal
from typing import List, Dict, Tuple, Optional
import logging
import uuid

from flask import current_app

from helpers.extensions.database import db
from models.operations import (
    Order, OrderItem, OrderStatus, Product, Escrow, EscrowStatus,
    Transaction, TransactionType, TransactionStatus, PlatformRevenue, RevenueType
)
from models.store import Store
from models.users import User

logger = logging.getLogger(__name__)


class OrderProcessor:
    """Handles order creation and management"""
    
    @staticmethod
    def generate_order_number() -> str:
        """Generate unique order number"""
        import random
        import string
        timestamp = datetime.utcnow().strftime("%Y%m%d%H%M")
        random_suffix = ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))
        return f"CZ-{timestamp}-{random_suffix}"
    
    @staticmethod
    def calculate_order_totals(items: List[Dict], store: Store) -> Dict:
        """
        Calculate order totals including fees
        
        Args:
            items: List of {productID, quantity}
            store: Store object
            
        Returns:
            Dict with subtotal, serviceFee, total, itemDetails
        """
        buyer_fee_percent = Decimal(str(current_app.config.get('BUYER_PLATFORM_FEE_PERCENT', 5.0)))
        
        subtotal = Decimal('0')
        item_details = []
        
        for item in items:
            product = Product.query.get(item['productID'])
            if not product:
                raise ValueError(f"Product {item['productID']} not found")
            
            if product.storeID != store.id:
                raise ValueError(f"Product {product.name} does not belong to this store")
            
            if product.quantity < item['quantity']:
                raise ValueError(f"Insufficient stock for {product.name}. Available: {product.quantity}")
            
            item_total = product.price * item['quantity']
            subtotal += item_total
            
            item_details.append({
                'product': product,
                'quantity': item['quantity'],
                'unitPrice': product.price,
                'itemTotal': item_total
            })
        
        # Calculate buyer platform fee
        service_fee = (subtotal * buyer_fee_percent) / Decimal('100')
        total = subtotal + service_fee
        
        return {
            'subtotal': subtotal,
            'serviceFee': service_fee,
            'total': total,
            'itemDetails': item_details
        }
    
    @staticmethod
    def create_order(
        user: User,
        store: Store,
        items: List[Dict],
        delivery_method: str,
        delivery_address: Optional[str] = None,
        notes: Optional[str] = None
    ) -> Tuple[Order, List[OrderItem]]:
        """
        Create a new order with items
        
        Args:
            user: Buyer user object
            store: Store object
            items: List of {productID, quantity}
            delivery_method: 'pickup' or 'delivery'
            delivery_address: Required if delivery
            notes: Optional order notes
            
        Returns:
            Tuple of (Order, List[OrderItem])
        """
        # Calculate totals
        totals = OrderProcessor.calculate_order_totals(items, store)
        
        # Create order
        order = Order(**{
            "orderNumber": OrderProcessor.generate_order_number(),
            "userID": user.id,
            "storeID": store.id,
            "subtotal": totals['subtotal'],
            "serviceFee": totals['serviceFee'],
            "totalAmount": totals['total'],
            "status": OrderStatus.PENDING,
            "deliveryMethod": delivery_method,
            "deliveryAddress": delivery_address,
            "buyerNote": notes
        })
        
        db.session.add(order)
        db.session.flush()  # Get order ID
        
        # Create order items and update stock
        order_items = []
        for item_detail in totals['itemDetails']:
            product = item_detail['product']
            
            order_item = OrderItem(**{
                "orderID": order.id,
                "productID": product.id,
                "productName": product.name,
                "productImage": product.thumbnail,
                "unitPrice": item_detail['unitPrice'],
                "quantity": item_detail['quantity'],
                "subtotal": item_detail['itemTotal']
            })
            db.session.add(order_item)
            order_items.append(order_item)
            
            # Reserve stock
            product.quantity -= item_detail['quantity']
        
        logger.info(f"Order {order.orderNumber} created for user {user.id}")
        
        return order, order_items
    
    @staticmethod
    def cancel_order(order: Order, cancelled_by: str, reason: Optional[str] = None) -> bool:
        """
        Cancel an order and restore stock
        
        Args:
            order: Order to cancel
            cancelled_by: 'buyer', 'seller', or 'admin'
            reason: Cancellation reason
            
        Returns:
            bool: Success status
        """
        if order.status not in [OrderStatus.PENDING, OrderStatus.PAID]:
            raise ValueError("Order cannot be cancelled at this stage")
        
        # Restore stock
        for item in order.items:
            item.product.quantity += item.quantity
        
        order.status = OrderStatus.CANCELLED  # type: ignore[assignment]
        
        logger.info(f"Order {order.orderNumber} cancelled by {cancelled_by}")
        
        return True
    
    @staticmethod
    def confirm_delivery(order: Order, confirmed_by: str = 'buyer') -> bool:
        """
        Confirm order delivery and trigger escrow release
        
        Args:
            order: Order to confirm
            confirmed_by: 'buyer' or 'system' (auto-confirm)
            
        Returns:
            bool: Success status
        """
        if bool(order.status != OrderStatus.DELIVERED):
            raise ValueError("Order must be in DELIVERED status to confirm")
        
        order.status = OrderStatus.COMPLETED  # type: ignore[assignment]
        order.completedAt = datetime.utcnow()  # type: ignore[assignment]
        
        # Update store stats
        store = order.store
        store.totalOrders += 1
        store.totalSales += order.subtotal  # Subtotal, not including buyer fee
        
        logger.info(f"Order {order.orderNumber} completed, confirmed by {confirmed_by}")
        
        return True
    
    @staticmethod
    def get_order_summary(order: Order) -> Dict:
        """Get order summary with all details"""
        return {
            "id": str(order.id),
            "orderNumber": order.orderNumber,
            "status": order.status.value,
            "subtotal": float(str(order.subtotal)),
            "serviceFee": float(str(order.serviceFee)),
            "totalAmount": float(str(order.totalAmount)),
            "items": [
                {
                    "productID": str(item.productID),
                    "productName": item.product.name,
                    "quantity": item.quantity,
                    "unitPrice": float(str(item.unitPrice)),
                    "itemTotal": float(str(item.subtotal))
                }
                for item in order.items
            ],
            "store": {
                "id": str(order.store.id),
                "name": order.store.storeName
            },
            "deliveryMethod": order.deliveryMethod,
            "deliveryAddress": order.deliveryAddress,
            "dateCreated": order.dateCreated.isoformat() if order.dateCreated is not None else None
        }
