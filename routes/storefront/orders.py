"""
Storefront Customer Orders Routes
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g, current_app
from datetime import datetime
import logging
from sqlalchemy.orm import joinedload, selectinload

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import (
    validate_uuid, 
    get_pagination_from_request, 
    generate_order_number,
    generate_transaction_reference
)
from helpers.custom.payment_service import PaymentService
from security.auth import customer_required, ecommerce_module_required
from models.operations import (
    Order, OrderStatus, OrderItem, DeliveryMethod, OrderChannel,
    Transaction, TransactionType, TransactionStatus,
    Product, ProductStatus, PlatformRevenue, RevenueType
)

logger = logging.getLogger(__name__)

storefront_orders_bp = Blueprint('storefront_orders', __name__, url_prefix='/api/v1/storefront/orders')


@storefront_orders_bp.route('', methods=['GET'])
@customer_required
@ecommerce_module_required
def get_orders():
    """Get customer's orders"""
    try:
        customer = g.current_customer
        tenant = g.current_tenant
        pagination = get_pagination_from_request()
        
        query = Order.query.options(
            selectinload(Order.items)
        ).filter(
            Order.customer_id == customer.id,
            Order.tenant_id == tenant.id
        )
        
        status = request.args.get('status')
        if status:
            try:
                status_enum = OrderStatus(status)
                query = query.filter(Order.status == status_enum)
            except ValueError:
                pass
        
        query = query.order_by(Order.dateCreated.desc())
        
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        orders = [order.to_dict(include_items=True) for order in result["items"]]
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "orders": orders,
                    "pagination": result["pagination"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get orders error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@storefront_orders_bp.route('/<order_id>/verify', methods=['GET'])
@customer_required
@ecommerce_module_required
def get_order(order_id: str):
    """Get single order details"""
    try:
        customer = g.current_customer
        tenant = g.current_tenant
        
        if not validate_uuid(order_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid order ID", "code": 400}}), 400
        
        order = Order.query.filter_by(
            id=order_id,
            customer_id=customer.id,
            tenant_id=tenant.id
        ).first()
        
        if not order:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Order not found", "code": 404}}), 404
        
        order_data = order.to_dict(include_items=True)
        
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
        logger.error(f"Get order error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@storefront_orders_bp.route('', methods=['POST'])
@customer_required
@ecommerce_module_required
def create_order():
    """Create a new order"""
    try:
        customer = g.current_customer
        tenant = g.current_tenant
        data = request.get_json()
        
        if not data.get('items') or not isinstance(data['items'], list):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Items array is required", "code": 400}}), 400
        
        order_items = []
        subtotal = 0
        
        for item_data in data['items']:
            if not item_data.get('productID') or not item_data.get('quantity'):
                continue
            
            product = Product.query.filter(
                Product.id == item_data['productID'],
                Product.tenant_id == tenant.id,
                Product.status == ProductStatus.ACTIVE
            ).first()
            
            if not product:
                return jsonify({"error": {"status": "NOT_FOUND", "message": f"Product {item_data['productID']} not found", "code": 404}}), 404
            
            quantity = int(item_data['quantity'])
            
            if product.quantity < quantity:
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": f"Insufficient stock for {product.name}", "code": 400}}), 400
            
            item_subtotal = float(product.price) * quantity
            subtotal += item_subtotal
            
            order_items.append({
                "product": product,
                "quantity": quantity,
                "subtotal": item_subtotal
            })
        
        if not order_items:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "No valid items in order", "code": 400}}), 400
        
        delivery_method = DeliveryMethod(data.get('deliveryMethod', 'pickup'))
        delivery_fee = float(data.get('deliveryFee', 0)) if delivery_method == DeliveryMethod.DELIVERY else 0
        
        buyer_fee_percent = current_app.config.get("BUYER_PLATFORM_FEE_PERCENT", 5.0)
        service_fee = round(subtotal * (buyer_fee_percent / 100), 2)
        total_amount = subtotal + delivery_fee + service_fee
        
        initial_status = OrderStatus.PENDING if tenant.autoAcceptOrders else OrderStatus.OFFERED
        
        order = Order(
            orderNumber=generate_order_number(),
            customer_id=customer.id,
            tenant_id=tenant.id,
            channel=OrderChannel.ONLINE,
            status=initial_status,
            deliveryMethod=delivery_method,
            subtotal=subtotal,
            deliveryFee=delivery_fee,
            serviceFee=service_fee,
            totalAmount=total_amount,
            deliveryAddress=data.get("deliveryAddress", ""),
            deliveryNotes=data.get('deliveryNotes', ''),
            buyerNote=data.get('buyerNote')
        )
            
        db.session.add(order)
        db.session.flush()
        
        for item in order_items:
            order_item = OrderItem(
                orderID=order.id,
                productID=item["product"].id,
                tenant_id=tenant.id,
                productName=item["product"].name,
                productImage=item["product"].thumbnail or (item["product"].images[0] if item["product"].images else None),
                unitPrice=float(item["product"].price),
                quantity=item["quantity"],
                subtotal=item["subtotal"]
            )
            db.session.add(order_item)
            item["product"].quantity -= item["quantity"]
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": order.status.value,
                "message": "Order placed successfully",
                "code": 201,
                "data": {
                    "order": order.to_dict(include_items=True)
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Create order error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@storefront_orders_bp.route('/<order_id>/pay', methods=['POST'])
@customer_required
@ecommerce_module_required
def pay_order(order_id: str):
    """Initialize payment for an order"""
    try:
        customer = g.current_customer
        tenant = g.current_tenant
        data = request.get_json()
        
        if not validate_uuid(order_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid order ID", "code": 400}}), 400
        
        order = Order.query.filter_by(
            id=order_id,
            customer_id=customer.id,
            tenant_id=tenant.id,
            status=OrderStatus.PENDING
        ).first()
        
        if not order:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Order not found or not in pending state", "code": 404}}), 404
        
        transaction = Transaction(
            reference=generate_transaction_reference(),
            orderID=order.id,
            customer_id=customer.id,
            tenant_id=tenant.id,
            type=TransactionType.PAYMENT,
            status=TransactionStatus.PENDING,
            amount=order.totalAmount,
            fee=order.serviceFee,
            netAmount=order.totalAmount - order.serviceFee
        )
        db.session.add(transaction)
        db.session.commit()
        
        payment_result = PaymentService.initialize_transaction(
            email=customer.email,
            amount=float(order.totalAmount),
            reference=str(transaction.reference),
            callback_url=data.get('callbackUrl'),
            metadata={
                "order_id": str(order.id),
                "order_number": order.orderNumber,
                "customer_id": str(customer.id),
                "tenant_id": str(tenant.id)
            }
        )
        
        if not payment_result["success"]:
            transaction.status = TransactionStatus.FAILED
            db.session.commit()
            return jsonify({"error": {"status": "PAYMENT_ERROR", "message": payment_result.get("error", "Payment initialization failed"), "code": 400}}), 400
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Payment initialized",
                "code": 200,
                "data": {
                    "authorizationUrl": payment_result["authorization_url"],
                    "accessCode": payment_result.get("access_code"),
                    "reference": transaction.reference
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Pay order error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@storefront_orders_bp.route('/payment/verify', methods=['POST'])
@customer_required
@ecommerce_module_required
def verify_payment():
    """Verify payment and update order status"""
    try:
        customer = g.current_customer
        tenant = g.current_tenant
        data = request.get_json()
        reference = data.get('reference')
        
        if not reference:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Transaction reference is required", "code": 400}}), 400
        
        verification = PaymentService.verify_transaction(reference)
        
        if not verification["success"]:
            return jsonify({"error": {"status": "PAYMENT_ERROR", "message": "Payment verification failed", "code": 400}}), 400
        
        transaction = Transaction.query.filter_by(reference=reference, tenant_id=tenant.id).first()
        if not transaction:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Transaction not found", "code": 404}}), 404
        
        transaction.status = TransactionStatus.SUCCESS
        transaction.provider = verification.get("channel")
        transaction.providerReference = verification.get("transaction_id")
        transaction.dateCompleted = datetime.utcnow()
        
        order = Order.query.get(transaction.orderID)
        if order:
            order.status = OrderStatus.PAID
            order.paidAt = datetime.utcnow()
            
            buyer_fee = float(order.serviceFee)
            seller_commission_percent = current_app.config.get("SELLER_COMMISSION_PERCENT", 5.0)
            seller_commission = round(float(order.subtotal) * (seller_commission_percent / 100), 2)
            
            if buyer_fee > 0:
                db.session.add(PlatformRevenue(
                    type=RevenueType.BUYER_FEE, amount=buyer_fee, orderID=order.id, tenant_id=order.tenant_id,
                    transactionID=transaction.id, description=f"Buyer platform fee on order #{order.orderNumber}"
                ))
            
            if seller_commission > 0:
                db.session.add(PlatformRevenue(
                    type=RevenueType.SELLER_COMMISSION, amount=seller_commission, orderID=order.id, tenant_id=order.tenant_id,
                    transactionID=transaction.id, description=f"Seller commission on order #{order.orderNumber}"
                ))

        db.session.commit()
         
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Payment verified successfully",
                "code": 200,
                "data": {
                    "order": order.to_dict(include_items=True) if order else None
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Verify payment error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
