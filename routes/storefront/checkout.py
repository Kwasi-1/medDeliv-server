"""
Storefront Checkout and Orders Routes
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
import logging
import uuid
from decimal import Decimal

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import (
    validate_uuid, 
    get_pagination_from_request, 
    generate_order_number,
    generate_transaction_reference
)
from helpers.custom.payment_service import PaymentService
from security.auth import marketplace_customer_required, storefront_api_key_required
from models.operations import (
    Order, OrderStatus, OrderItem, DeliveryMethod, OrderChannel,
    Product, ProductStatus, Prescription, PrescriptionStatus
)
from models.campus import DeliveryAddress, DeliveryRate

logger = logging.getLogger(__name__)

storefront_checkout_bp = Blueprint('storefront_checkout', __name__, url_prefix='/api/v1/storefront')


@storefront_checkout_bp.route('/checkout', methods=['POST'])
@marketplace_customer_required
@storefront_api_key_required
def checkout():
    """
    Perform checkout process for a customer order.
    """
    try:
        tenant = g.current_tenant
        customer = g.current_marketplace_customer
        data = request.get_json() or {}

        items_data = data.get('items')
        delivery_address_id = data.get('delivery_address_id')
        payment_method = data.get('payment_method')
        prescription_id = data.get('prescription_id')

        # Basic validations
        if not items_data or not isinstance(items_data, list):
            return jsonify({"error": "Items list is required"}), 400
        
        if not delivery_address_id:
            return jsonify({"error": "delivery_address_id is required"}), 400
        
        if payment_method not in ['mobile_money', 'cash_on_delivery']:
            return jsonify({"error": "Invalid payment method"}), 400

        # Step 1 & 2: Validate products and check stock
        items_to_process = []
        subtotal = Decimal('0.00')
        has_rx_product = False

        for item_entry in items_data:
            product_id = item_entry.get('product_id')
            quantity = item_entry.get('quantity')

            if not product_id or quantity is None or int(quantity) <= 0:
                return jsonify({"error": "Invalid item or quantity"}), 400
            
            quantity = int(quantity)

            if not validate_uuid(product_id):
                return jsonify({"error": f"Invalid product ID: {product_id}"}), 400

            product = Product.query.filter(
                Product.id == uuid.UUID(product_id),
                Product.tenant_id == tenant.id,
                Product.status == ProductStatus.ACTIVE
            ).first()

            if not product:
                return jsonify({"error": "Product not found"}), 404

            if product.quantity < quantity:
                return jsonify({
                    "error": "Insufficient stock",
                    "product": product.name
                }), 400

            item_subtotal = Decimal(str(product.price)) * quantity
            subtotal += item_subtotal

            if product.requires_rx:
                has_rx_product = True

            items_to_process.append({
                "product": product,
                "quantity": quantity,
                "subtotal": item_subtotal
            })

        # Step 3: Validate prescription if required
        prescription = None
        if has_rx_product:
            if not prescription_id:
                return jsonify({"error": "Prescription ID is required"}), 400

            if not validate_uuid(prescription_id):
                return jsonify({"error": "Invalid prescription ID format"}), 400

            prescription = Prescription.query.filter(
                Prescription.id == uuid.UUID(prescription_id),
                Prescription.customer_id == customer.id,
                Prescription.status == PrescriptionStatus.APPROVED
            ).first()

            if not prescription:
                return jsonify({"error": "Approved prescription is required"}), 400

        # Step 4: Delivery fee lookup
        if not validate_uuid(delivery_address_id):
            return jsonify({"error": "Invalid delivery address ID format"}), 400

        address = DeliveryAddress.query.filter(
            DeliveryAddress.id == uuid.UUID(delivery_address_id),
            DeliveryAddress.customer_id == customer.id
        ).first()

        if not address:
            return jsonify({"error": "Delivery address not found"}), 404

        delivery_rate = None
        if address.university_id:
            delivery_rate = DeliveryRate.query.filter(
                DeliveryRate.university_id == address.university_id,
                DeliveryRate.is_active == True
            ).first()

        if not delivery_rate:
            delivery_rate = DeliveryRate.query.filter(
                DeliveryRate.university_id.is_(None),
                DeliveryRate.is_active == True
            ).first()

        if not delivery_rate:
            return jsonify({"error": "Delivery not available for this address"}), 400

        fee = Decimal(str(delivery_rate.fee))
        total = subtotal + fee

        # Step 5: DB Transaction to create Order, OrderItems, decrement stock, and link Rx
        try:
            # Format delivery address string
            addr_parts = []
            if address.university_name:
                addr_parts.append(address.university_name)
            elif address.university:
                addr_parts.append(address.university.name)
            if address.hall_name:
                addr_parts.append(address.hall_name)
            elif address.hall:
                addr_parts.append(address.hall.name)
            if address.room_number:
                addr_parts.append(f"Room {address.room_number}")
            if address.street_address:
                addr_parts.append(address.street_address)
            formatted_address = ", ".join(addr_parts) if addr_parts else address.label

            order_status = OrderStatus.PENDING_RX if has_rx_product else OrderStatus.CONFIRMED

            order = Order(
                orderNumber=generate_order_number(),
                marketplace_customer_id=customer.id,
                tenant_id=tenant.id,
                channel=OrderChannel.ONLINE,
                status=order_status,
                deliveryMethod=DeliveryMethod.DELIVERY,
                deliveryFee=fee,
                subtotal=subtotal,
                totalAmount=total,
                deliveryAddress=formatted_address,
                delivery_address_id=address.id
            )

            db.session.add(order)
            db.session.flush()

            for item in items_to_process:
                prod = item["product"]
                qty = item["quantity"]
                sub = item["subtotal"]

                order_item = OrderItem(
                    orderID=order.id,
                    productID=prod.id,
                    tenant_id=tenant.id,
                    productName=prod.name,
                    productImage=prod.thumbnail or (prod.images[0] if prod.images else None),
                    unitPrice=prod.price,
                    quantity=qty,
                    subtotal=sub
                )
                db.session.add(order_item)
                prod.quantity -= qty

            if prescription:
                prescription.order_id = order.id

            db.session.commit()

        except Exception as tx_err:
            db.session.rollback()
            logger.error(f"Checkout transaction failed: {tx_err}")
            return jsonify({"error": "Failed to complete transaction"}), 500

        # Step 6 & 7: Payment handling
        if payment_method == 'mobile_money':
            ref = generate_transaction_reference()
            callback_url = data.get('callbackUrl') or data.get('callback_url') or "https://localhost:3000/checkout/success"
            
            payment_result = PaymentService.initialize_transaction(
                email=customer.email,
                amount=float(total),
                reference=str(ref),
                callback_url=callback_url,
                metadata={"order_id": str(order.id)}
            )

            if not payment_result.get("success"):
                logger.error(f"Payment initialize failed: {payment_result.get('message')}")
                return jsonify({
                    "error": payment_result.get("message", "Payment initialization failed"),
                    "order_id": str(order.id)
                }), 400

            payment_url = payment_result.get("authorization_url")
            return jsonify({
                "order_id": str(order.id),
                "payment_url": payment_url,
                "total": float(total)
            }), 200

        elif payment_method == 'cash_on_delivery':
            return jsonify({
                "order_id": str(order.id),
                "total": float(total)
            }), 200

    except Exception as e:
        logger.error(f"Checkout endpoint error: {e}")
        return jsonify({"error": "An unexpected error occurred"}), 500


@storefront_checkout_bp.route('/orders', methods=['GET'])
@marketplace_customer_required
def get_orders():
    """
    Get paginated order history for the current marketplace customer.
    Filterable by status.
    """
    try:
        customer = g.current_marketplace_customer
        pagination = get_pagination_from_request()

        query = Order.query.filter(
            Order.marketplace_customer_id == customer.id
        )

        status_filter = request.args.get('status')
        if status_filter:
            try:
                status_enum = OrderStatus(status_filter)
                query = query.filter(Order.status == status_enum)
            except ValueError:
                # If status is invalid, do not filter (or return empty if preferred)
                pass

        query = query.order_by(Order.dateCreated.desc())

        result = paginate_query(query, pagination.page, pagination.per_page)

        orders_list = []
        for order in result["items"]:
            # Item count summary
            item_count = sum(item.quantity for item in order.items)
            business_name = order.tenant.business_name if order.tenant else "Unknown Pharmacy"

            orders_list.append({
                "id": str(order.id),
                "orderNumber": order.orderNumber,
                "status": order.status.value,
                "subtotal": float(order.subtotal),
                "deliveryFee": float(order.deliveryFee),
                "totalAmount": float(order.totalAmount),
                "dateCreated": order.dateCreated.isoformat() if order.dateCreated else None,
                "tenant_business_name": business_name,
                "item_count": item_count
            })

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "orders": orders_list,
                    "pagination": result["pagination"]
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Get orders error: {e}")
        return jsonify({"error": "An error occurred fetching orders"}), 500


@storefront_checkout_bp.route('/orders/<order_id>', methods=['GET'])
@marketplace_customer_required
def get_order_detail(order_id: str):
    """
    Get detailed view of a single order.
    """
    try:
        customer = g.current_marketplace_customer

        if not validate_uuid(order_id):
            return jsonify({"error": "Invalid order ID format"}), 400

        order = Order.query.filter_by(id=uuid.UUID(order_id)).first()
        if not order:
            return jsonify({"error": "Order not found"}), 404

        if order.marketplace_customer_id != customer.id:
            return jsonify({"error": "Access denied"}), 403

        # Prepare items with product name, images, prices, quantities
        items_data = []
        for item in order.items:
            items_data.append({
                "id": str(item.id),
                "productId": str(item.productID) if item.productID else None,
                "productName": item.productName,
                "productImage": item.productImage,
                "unitPrice": float(item.unitPrice),
                "quantity": item.quantity,
                "subtotal": float(item.subtotal)
            })

        # Prescription status (if any)
        prescription = Prescription.query.filter_by(order_id=order.id).first()
        prescription_status = prescription.status.value if prescription else None

        # Delivery Address Detail
        delivery_address_detail = None
        if order.delivery_address_id:
            addr = DeliveryAddress.query.get(order.delivery_address_id)
            if addr:
                delivery_address_detail = addr.to_dict()

        order_data = {
            "id": str(order.id),
            "orderNumber": order.orderNumber,
            "status": order.status.value,
            "subtotal": float(order.subtotal),
            "deliveryFee": float(order.deliveryFee),
            "serviceFee": float(order.serviceFee),
            "discount": float(order.discount),
            "totalAmount": float(order.totalAmount),
            "deliveryAddress": order.deliveryAddress,
            "deliveryAddressDetail": delivery_address_detail,
            "prescriptionStatus": prescription_status,
            "dateCreated": order.dateCreated.isoformat() if order.dateCreated else None,
            "items": items_data,
            "tenant": {
                "id": str(order.tenant.id) if order.tenant else None,
                "business_name": order.tenant.business_name if order.tenant else None,
                "slug": order.tenant.slug if order.tenant else None
            }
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
        logger.error(f"Get order detail error: {e}")
        return jsonify({"error": "An error occurred fetching order details"}), 500
