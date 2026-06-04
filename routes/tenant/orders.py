"""
Store Orders Routes
Order management for store owners
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime, timedelta
from sqlalchemy import func
from sqlalchemy.orm import joinedload, selectinload
import logging

from helpers.extensions.database import db
from helpers.extensions.cache import cache
from helpers.custom.utils import validate_uuid
from security.auth import staff_required, ecommerce_module_required
from models.tenants import Tenant

from models.operations import (
    Order, OrderStatus, OrderItem, Transaction, TransactionStatus, 
    Escrow, EscrowStatus, Dispute, DisputeStatus, Notification, NotificationType
)
from models.users import User
from helpers.custom.notification_service import NotificationService

logger = logging.getLogger(__name__)

tenant_orders_bp = Blueprint('tenant_orders', __name__, url_prefix='/api/v1/tenant/orders')


@tenant_orders_bp.route('', methods=['GET'])
@staff_required()
@ecommerce_module_required
def get_orders():
    """Get store orders"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        

        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404

        page = request.args.get('page', 1, type=int)
        per_page = min(request.args.get('per_page', 20, type=int), 100)
        status = request.args.get('status')
        date_from = request.args.get('from')
        date_to = request.args.get('to')
        search = request.args.get('search')

        query = Order.query.filter_by(tenant_id=tenant.id)

        # Filter by status
        if status:
            try:
                query = query.filter_by(status=OrderStatus(status))
            except ValueError:
                pass

        # Date range filter
            if date_from:
                try:
                    from_date = datetime.fromisoformat(date_from.replace('Z', '+00:00'))
                    query = query.filter(Order.dateCreated >= from_date)
                except ValueError:
                    pass

        if date_to:
            try:
                to_date = datetime.fromisoformat(date_to.replace('Z', '+00:00'))
                query = query.filter(Order.dateCreated <= to_date)
            except ValueError:
                pass

        # Search by order number
        if search:
            query = query.filter(Order.orderNumber.ilike(f"%{search}%"))

        # Order by most recent
        query = query.order_by(Order.dateCreated.desc())
        
        # loading the order items in the server memory

        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        order_ids = [order.id for order in pagination.items]
        
        item_counts = []
        if order_ids:
            item_counts = db.session.query(
                OrderItem.orderID, 
                func.count(OrderItem.id)
            ).filter(
                OrderItem.orderID.in_(order_ids)
            ).group_by(OrderItem.orderID).all()
            
        counts_dict = {str(order_id): count for order_id, count in item_counts}

        orders_data = []
        for order in pagination.items:
            order_dict = {
                "id": str(order.id),
                "orderNumber": order.orderNumber,
                "status": order.status.value,
                "totalAmount": float(order.totalAmount),
                "itemCount": counts_dict.get(str(order.id), 0),
                "tenantId": str(order.storeID),
                "createdAt": order.dateCreated.isoformat() if order.dateCreated else None,
                "dateCreated": order.dateCreated.isoformat() if order.dateCreated else None,
                "buyer": {
                    "id": str(order.userID),
                    "name": order.user.firstName + " " + order.user.lastName if order.user else "Unknown",
                    "email": order.user.email if order.user else None
                }
            }
            orders_data.append(order_dict)

        return jsonify({
        "success": {
            "status": "OK",
            "code": 200,
            "data": {
                "orders": orders_data,
                "pagination": {
                    "page": pagination.page,
                    "perPage": pagination.per_page,
                    "total": pagination.total,
                    "pages": pagination.pages,
                    "hasNext": pagination.has_next,
                    "hasPrev": pagination.has_prev
                }
            }
        }
        }), 200

    except Exception as e:
        logger.error(f"Get store orders error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500



@tenant_orders_bp.route('/pending', methods=['GET'])
@staff_required()
@ecommerce_module_required
def get_pending_orders():
    """Get orders needing attention"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Orders that need action (paid but not processed)
        pending_orders = Order.query.filter(
            Order.tenant_id == tenant.id,
            Order.status.in_([OrderStatus.PAID, OrderStatus.PROCESSING])
        ).order_by(Order.dateCreated.asc()).all()
        
        orders_data = []
        for order in pending_orders:
            order_dict = {
                "id": str(order.id),
                "orderNumber": order.orderNumber,
                "status": order.status.value,
                "totalAmount": float(order.totalAmount),
                "tenantId": str(order.storeID),
                "createdAt": order.dateCreated.isoformat() if order.dateCreated else None,
                "dateCreated": order.dateCreated.isoformat() if order.dateCreated else None,
                "items": [
                    {
                        "productName": item.product.name if item.product else "Unknown",
                        "quantity": item.quantity,
                        "price": float(item.price)
                    }
                    for item in order.items
                ],
                "buyer": {
                    "name": order.user.firstName + " " + order.user.lastName if order.user else "Unknown",
                    "phone": order.user.phoneNumber if order.user else None,
                    "deliveryAddress": order.deliveryAddress,
                    "institutionName": order.user.institution.name if order.user and order.user.institution else None
                },
                "deliveryAddress": order.deliveryAddress
            }
            orders_data.append(order_dict)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "orders": orders_data,
                    "count": len(orders_data)
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get pending orders error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_orders_bp.route('/<order_id>', methods=['GET'])
@staff_required()
@ecommerce_module_required
def get_order(order_id: str):
    """Get order details"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        order = Order.query.filter_by(
            id=order_id,
            tenant_id=tenant.id
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order not found",
                    "code": 404
                }
            }), 404
        
        order_data = {
            "id": str(order.id),
            "orderNumber": order.orderNumber,
            "status": order.status.value,
            "totalAmount": float(order.totalAmount),
            "subtotal": float(order.subtotal),
            "serviceFee": float(order.serviceFee),
            "deliveryFee": float(order.deliveryFee) if order.deliveryFee else 0,
            "deliveryAddress": order.deliveryAddress,
            "deliveryNotes": order.deliveryNotes,
            "dateCreated": order.dateCreated.isoformat() if order.dateCreated else None,
            "paidAt": order.paidAt.isoformat() if order.paidAt else None,
            "shippedAt": order.shippedAt.isoformat() if order.shippedAt else None,
            "deliveredAt": order.deliveredAt.isoformat() if order.deliveredAt else None,
            "completedAt": order.completedAt.isoformat() if order.completedAt else None,
            "buyer": {
                "id": str(order.userID),
                "name": order.user.firstName + " " + order.user.lastName if order.user else "Unknown",
                "email": order.user.email if order.user else None,
                "phone": order.user.phoneNumber if order.user else None,
                "deliveryAddress": order.deliveryAddress,
                "institutionName": order.user.institution.name if order.user and order.user.institution else None
            },
            "items": [
                {
                    "id": str(item.id),
                    "productId": str(item.productID),
                    "productName": item.product.name if item.product else "Unknown",
                    "productImage": item.product.images[0] if item.product and item.product.images else None,
                    "quantity": item.quantity,
                    "price": float(item.subtotal / item.quantity),
                    "total": float(item.subtotal)
                }
                for item in order.items
            ]
        }
        
        # Include escrow info
        escrow = Escrow.query.filter_by(orderID=order.id).first()
        if escrow:
            order_data["escrow"] = {
                "status": escrow.status.value,
                "amount": float(escrow.amount),
                "holdUntil": escrow.holdUntil.isoformat() if escrow.holdUntil else None,
                "isReleased": escrow.status == EscrowStatus.RELEASED
            }
        
        # Include dispute info
        dispute = Dispute.query.filter_by(orderID=order.id).first()
        if dispute:
            order_data["dispute"] = {
                "status": dispute.status.value,
                "reason": dispute.reason.value,
                "createdAt": dispute.dateCreated.isoformat() if dispute.dateCreated else None
            }
        
        # Transaction info
        transaction = Transaction.query.filter_by(
            orderID=order.id,
            status=TransactionStatus.SUCCESS
        ).first()
        if transaction:
            order_data["transaction"] = {
                "reference": transaction.reference,
                "amount": float(transaction.amount),
                "paidAt": transaction.dateCreated.isoformat() if transaction.dateCreated else None
            }
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "order": order_data
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get order details error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_orders_bp.route('/<order_id>/accept', methods=['POST'])
@staff_required()
@ecommerce_module_required
def accept_order(order_id: str):
    """Stores accepts the offer and It moves to pending"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        # checking if the order id is valid
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        # getting the store with the user id
        store = Tenant.query.filter_by(ownerID = user.id).first()
        if not tenant:
            return jsonify({
                "error": {
                    "status": "STORE_NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
            
        # get the order with the store id
        order = Order.query.filter_by(id = order_id, storeID = tenant.id).first()
        if not order:
            return jsonify({
                "error": {
                    "status": "ORDER_NOT_FOUND",
                    "message": f"order not found for this particular order id {order_id}",
                    "code": 404
                }
            }), 404
        
        if order.status != OrderStatus.OFFERED:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": f"Order cannot be accepted. Current status: {order.status.value}",
                    "code": 409
                }
            }), 409
        
        order.status = OrderStatus.PENDING
        order.dateAccepted = datetime.utcnow()
        
        # now i have to notify the user that the offer has been accepted by the store
        notification = Notification(**{
            "userID":order.userID,
            "title":"Order Accepted",
            "message":f"Your order #{order.orderNumber} is being acceoted by the store please make payment to start processing",
            "type":NotificationType.ORDER
        })
        db.session.add(notification)
        
        # Push notification to buyer
        try:
            buyer = User.query.get(order.userID)
            NotificationService.notify_order_accepted(
                buyer_phone=buyer.phoneNumber or "" if buyer else "",
                order_id=order.orderNumber,
                buyer_user=buyer
            )
        except Exception as e:
            logger.warning(f"Failed to send order confirmed notification: {e}")
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Order accepted by store",
                "code": 200,
                "data": {
                    "status": order.status.value
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Accept order error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_orders_bp.route('/<order_id>/reject', methods=['POST'])
@staff_required()
@ecommerce_module_required
def reject_order(order_id: str):
    """Stores accepts the offer and It moves to pending"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        # checking if the order id is valid
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        # getting the store with the user id
        store = Tenant.query.filter_by(ownerID = user.id).first()
        if not tenant:
            return jsonify({
                "error": {
                    "status": "STORE_NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
            
        # get the order with the store id
        order = Order.query.filter_by(id = order_id, storeID = tenant.id).first()
        if not order:
            return jsonify({
                "error": {
                    "status": "ORDER_NOT_FOUND",
                    "message": f"order not found for this particular order id {order_id}",
                    "code": 404
                }
            }), 404
        
        if order.status != OrderStatus.OFFERED:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": f"Order cannot be rejected. Current status: {order.status.value}",
                    "code": 409
                }
            }), 409
        
        order.status = OrderStatus.REJECTED
        order.dateAccepted = datetime.utcnow()
        
        # now i have to notify the user that the offer has been accepted by the store
        notification = Notification(**{
            "userID":order.userID,
            "title":"Order Rejected",
            "message":f"Your order #{order.orderNumber} is being rejected by the store please make a new offer from a different store",
            "type":NotificationType.ORDER
        })
        db.session.add(notification)
        
        # Push notification to buyer
        try:
            buyer = User.query.get(order.userID)
            NotificationService.notify_order_accepted(
                buyer_phone=buyer.phoneNumber or "" if buyer else "",
                order_id=order.orderNumber,
                buyer_user=buyer
            )
        except Exception as e:
            logger.warning(f"Failed to send order rejection notification: {e}")
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Order rejected by store",
                "code": 200,
                "data": {
                    "status": order.status.value
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Reject order error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_orders_bp.route('/<order_id>/process', methods=['POST'])
@staff_required()
@ecommerce_module_required
def process_order(order_id: str):
    """Mark order as processing"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        order = Order.query.filter_by(
            id=order_id,
            tenant_id=tenant.id
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order not found",
                    "code": 404
                }
            }), 404
        
        if order.status != OrderStatus.PAID:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": f"Order cannot be processed. Current status: {order.status.value}",
                    "code": 409
                }
            }), 409
        
        order.status = OrderStatus.PROCESSING
        order.processedAt = datetime.utcnow()
        
        # Notify buyer
        notification = Notification(**{
            "userID":order.userID,
            "title":"Order Processing",
            "message":f"Your order #{order.orderNumber} is being prepared",
            "type":NotificationType.ORDER
        })
        db.session.add(notification)
        
        # Push notification to buyer
        try:
            buyer = User.query.get(order.userID)
            NotificationService.notify_order_confirmed(
                buyer_phone=buyer.phoneNumber or "" if buyer else "",
                order_id=order.orderNumber,
                buyer_user=buyer
            )
        except Exception as e:
            logger.warning(f"Failed to send order confirmed notification: {e}")
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Order marked as processing",
                "code": 200,
                "data": {
                    "status": order.status.value
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Process order error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_orders_bp.route('/<order_id>/ship', methods=['POST'])
@staff_required()
@ecommerce_module_required
def ship_order(order_id: str):
    """Mark order as shipped/ready for pickup"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json() or {}
        
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        order = Order.query.filter_by(
            id=order_id,
            tenant_id=tenant.id
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order not found",
                    "code": 404
                }
            }), 404
        
        if order.status not in [OrderStatus.PAID, OrderStatus.PROCESSING]:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": f"Order cannot be shipped. Current status: {order.status.value}",
                    "code": 409
                }
            }), 409
        
        order.status = OrderStatus.SHIPPED
        order.shippedAt = datetime.utcnow()
        
        # Optional tracking info
        if data.get('trackingNote'):
            order.trackingNote = data['trackingNote']
        
        # Notify buyer
        notification = Notification(**{
            "userID":order.userID,
            "title":"Order Shipped",
            "message":f"Your order #{order.orderNumber} is on the way! Please confirm when you receive it.",
            "type":NotificationType.ORDER
        })
        db.session.add(notification)
        
        # Multi-channel notification (email + SMS + push) to buyer
        try:
            buyer = User.query.get(order.userID)
            NotificationService.notify_order_shipped(
                buyer_email=buyer.email if buyer else "",
                buyer_phone=buyer.phoneNumber or "" if buyer else "",
                buyer_name=f"{buyer.firstName} {buyer.lastName}" if buyer else "Customer",
                order_id=order.orderNumber,
                tenant_name=tenant.business_name,
                buyer_user=buyer
            )
        except Exception as e:
            logger.warning(f"Failed to send order shipped notification: {e}")
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Order marked as shipped",
                "code": 200,
                "data": {
                    "status": order.status.value
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Ship order error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_orders_bp.route('/<order_id>/respond-dispute', methods=['POST'])
@staff_required()
@ecommerce_module_required
def respond_to_dispute(order_id: str):
    """Respond to a buyer dispute"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        response_text = data.get('response')
        if not response_text:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "response is required",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        order = Order.query.filter_by(
            id=order_id,
            tenant_id=tenant.id
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order not found",
                    "code": 404
                }
            }), 404
        
        dispute = Dispute.query.filter_by(orderID=order.id).first()
        
        if not dispute:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "No dispute found for this order",
                    "code": 404
                }
            }), 404
        
        if dispute.status not in [DisputeStatus.OPEN, DisputeStatus.UNDER_REVIEW]:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "Dispute is no longer open for responses",
                    "code": 409
                }
            }), 409
        
        dispute.sellerResponse = response_text[:2000]
        dispute.sellerRespondedAt = datetime.utcnow()
        dispute.status = DisputeStatus.UNDER_REVIEW
        
        # Notify buyer
        NotificationService.create_and_push(
            user_id=order.userID,
            title="Dispute Response",
            message=f"The seller has responded to your dispute for order #{order.orderNumber}",
            notification_type=NotificationType.DISPUTE
        )
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Response submitted",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Respond to dispute error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_orders_bp.route('/stats', methods=['GET'])
@staff_required()
@ecommerce_module_required
def get_order_stats():
    """Get order statistics"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Get timeframe
        days = request.args.get('days', 30, type=int)
        start_date = datetime.utcnow() - timedelta(days=days)
        
        # Order counts by status
        status_counts = db.session.query(
            Order.status,
            func.count(Order.id)
        ).filter(
            Order.tenant_id == tenant.id,
            Order.dateCreated >= start_date
        ).group_by(Order.status).all()
        
        status_dict = {s.value: 0 for s in OrderStatus}
        for status, count in status_counts:
            status_dict[status.value] = count
        
        # Total orders
        total_orders = sum(count for _, count in status_counts)
        
        # Revenue (completed orders)
        completed_revenue = db.session.query(
            func.sum(Order.totalAmount)
        ).filter(
            Order.tenant_id == tenant.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED]),
            Order.completedAt >= start_date
        ).scalar() or 0
        
        # Average order value
        avg_order_value = db.session.query(
            func.avg(Order.totalAmount)
        ).filter(
            Order.tenant_id == tenant.id,
            Order.dateCreated >= start_date
        ).scalar() or 0
        
        # Dispute rate
        disputed_count = db.session.query(
            func.count(Dispute.id)
        ).join(Order).filter(
            Order.tenant_id == tenant.id,
            Dispute.dateCreated >= start_date
        ).scalar() or 0
        
        dispute_rate = (disputed_count / total_orders * 100) if total_orders > 0 else 0
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "period": f"Last {days} days",
                    "totalOrders": total_orders,
                    "byStatus": status_dict,
                    "revenue": float(completed_revenue),
                    "averageOrderValue": round(float(avg_order_value), 2),
                    "disputeRate": round(dispute_rate, 2),
                    "pendingAction": status_dict.get(OrderStatus.PAID.value, 0) + status_dict.get(OrderStatus.PROCESSING.value, 0)
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get order stats error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_orders_bp.route('/disputes', methods=['GET'])
@staff_required()
@ecommerce_module_required
def get_disputes():
    """Get store disputes"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        page = request.args.get('page', 1, type=int)
        per_page = min(request.args.get('per_page', 20, type=int), 100)
        status = request.args.get('status')
        
        query = Dispute.query.join(Order).filter(Order.tenant_id == tenant.id)
        
        if status:
            try:
                query = query.filter(Dispute.status == DisputeStatus(status))
            except ValueError:
                pass
        
        query = query.order_by(Dispute.dateCreated.desc())
        
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        disputes_data = []
        for dispute in pagination.items:
            disputes_data.append({
                "id": str(dispute.id),
                "orderNumber": dispute.order.orderNumber,
                "orderId": str(dispute.orderID),
                "reason": str(dispute.reason.value).capitalize().replace("_"," "),
                "description": dispute.description,
                "status": str(dispute.status.value).capitalize().replace("_"," "),
                "createdAt": dispute.dateCreated.isoformat() if dispute.dateCreated else None,
                "buyerName": dispute.order.user.firstName + " " + dispute.order.user.lastName if dispute.order.user else "Unknown"
            })
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "disputes": disputes_data,
                    "pagination": {
                        "page": pagination.page,
                        "perPage": pagination.per_page,
                        "total": pagination.total,
                        "pages": pagination.pages,
                        "hasNext": pagination.has_next,
                        "hasPrev": pagination.has_prev
                    }
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get disputes error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
