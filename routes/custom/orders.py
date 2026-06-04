"""
User Orders Routes
Order management for buyers
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g, current_app
from datetime import datetime, timedelta
import logging
from sqlalchemy.orm import joinedload, selectinload

from helpers.custom.notification_service import NotificationService
from helpers.extensions.database import db, paginate_query
from helpers.extensions.cache import cache 
from helpers.custom.utils import (
    validate_uuid, 
    get_pagination_from_request, 
    generate_order_number,
    generate_transaction_reference,
    calculate_escrow_release_date,
    get_client_ip, get_user_agent
)
from helpers.custom.payment_service import PaymentService
from models.users import User, UserActivity, Address
from security.auth import jwt_required
from models.operations import (
    Order, OrderStatus, OrderItem, DeliveryMethod,
    Transaction, TransactionType, TransactionStatus,
    Escrow, EscrowStatus, Product, ProductStatus,
    Dispute, DisputeStatus, DisputeReason, NotificationType, Notification, Wallet, WalletTransactionType,
    PlatformRevenue, RevenueType
)
from models.store import Store, StoreStatus
from models.chat import Conversation, ConversationType, ChatMessage

logger = logging.getLogger(__name__)

orders_bp = Blueprint('orders', __name__, url_prefix='/api/v1/orders')


@orders_bp.route('', methods=['GET'])
@jwt_required
def get_orders():
    """Get user's orders"""
    try:
        user = g.current_user
        pagination = get_pagination_from_request()
        
        # Build query
        query = Order.query.options(
            joinedload(Order.store), 
            selectinload(Order.items)
        ).filter(Order.userID == user.id)
        
        # Filter by status
        status = request.args.get('status')
        if status:
            try:
                status_enum = OrderStatus(status)
                query = query.filter(Order.status == status_enum)
            except ValueError:
                pass
        
        # Sort by date
        query = query.order_by(Order.dateCreated.desc())
        
        # Paginate
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        orders = []
        for order in result["items"]:
            order_data = order.to_dict(include_items=True)
            if order.store:
                order_data["store"] = {
                    "id": str(order.store.id),
                    "name": order.store.storeName,
                    "slug": order.store.storeSlug
                }
            orders.append(order_data)
        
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
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@orders_bp.route('/<order_id>', methods=['GET'])
@jwt_required
def get_order(order_id: str):
    """Get single order details"""
    try:
        user = g.current_user
        
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        order = Order.query.filter_by(
            id=order_id,
            userID=user.id
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order not found",
                    "code": 404
                }
            }), 404
        
        order_data = order.to_dict(include_items=True)
        
        # Include store info
        if order.store:
            order_data["store"] = order.store.to_dict()
        
        # Include escrow info
        if order.escrow:
            order_data["escrow"] = order.escrow.to_dict()
        
        # Include dispute info if exists
        if order.dispute:
            order_data["dispute"] = order.dispute.to_dict()
        
        # Include conversation link
        conversation = Conversation.query.filter_by(
            orderID=order.id,
            buyerID=user.id
        ).first()
        if conversation:
            order_data["conversationID"] = str(conversation.id)
        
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
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@orders_bp.route('', methods=['POST'])
@jwt_required
def create_order():
    """Create a new order"""
    try:
        user = g.current_user
        data = request.get_json()
        
        # Validate required fields
        if not data.get('items') or not isinstance(data['items'], list):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Items array is required",
                    "code": 400
                }
            }), 400
        
        if not data.get('storeID'):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Store ID is required",
                    "code": 400
                }
            }), 400
        
        # Verify store
        store = Store.query.filter(
            Store.id == data['storeID'],
            Store.status == StoreStatus.ACTIVE
        ).first()
        
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found or inactive",
                    "code": 404
                }
            }), 404
        
        # Can't order from own store
        if store.ownerID == user.id:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Cannot order from your own store",
                    "code": 403
                }
            }), 403
        
        # Process items and calculate totals
        order_items = []
        subtotal = 0
        
        for item_data in data['items']:
            if not item_data.get('productID') or not item_data.get('quantity'):
                continue
            
            product = Product.query.filter(
                Product.id == item_data['productID'],
                Product.storeID == store.id,
                Product.status == ProductStatus.ACTIVE
            ).first()
            
            if not product:
                return jsonify({
                    "error": {
                        "status": "NOT_FOUND",
                        "message": f"Product {item_data['productID']} not found or unavailable",
                        "code": 404
                    }
                }), 404
            
            quantity = int(item_data['quantity'])
            
            # Check stock
            if product.quantity < quantity:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"Insufficient stock for {product.name}",
                        "code": 400
                    }
                }), 400
            
            # Check order quantity limits
            if quantity < product.minOrderQuantity:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"Minimum order quantity for {product.name} is {product.minOrderQuantity}",
                        "code": 400
                    }
                }), 400
            
            if product.maxOrderQuantity and quantity > product.maxOrderQuantity:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"Maximum order quantity for {product.name} is {product.maxOrderQuantity}",
                        "code": 400
                    }
                }), 400
            
            item_subtotal = float(product.price) * quantity
            subtotal += item_subtotal
            
            order_items.append({
                "product": product,
                "quantity": quantity,
                "subtotal": item_subtotal
            })
        
        if not order_items:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "No valid items in order",
                    "code": 400
                }
            }), 400
        
        address_u = Address.query.filter(Address.userID == user.id, Address.isDefault == 'True').first()
        
        # Calculate fees
        delivery_method = DeliveryMethod(data.get('deliveryMethod', 'pickup'))
        delivery_fee = float(data.get('deliveryFee', 0)) if delivery_method == DeliveryMethod.DELIVERY else 0
        
        # Buyer pays 5% platform fee
        buyer_fee_percent = current_app.config.get("BUYER_PLATFORM_FEE_PERCENT", 5.0)
        service_fee = round(subtotal * (buyer_fee_percent / 100), 2)  # 5% platform fee for buyer
        total_amount = subtotal + delivery_fee + service_fee
        
        # check if store auto accepts orders
        if store.autoAcceptOrders:
            initial_status = OrderStatus.PENDING
        else:
            initial_status = OrderStatus.OFFERED
        # Create order -- DRY
        order = Order(
            orderNumber=generate_order_number(),
            userID=user.id,
            storeID=store.id,
            status=initial_status,
            deliveryMethod=delivery_method,
            subtotal=subtotal,
            deliveryFee=delivery_fee,
            serviceFee=service_fee,
            totalAmount=total_amount,
            deliveryAddress=data.get("deliveryAddress",address_u.name if address_u else user.hall.name),
            deliveryNotes=data.get('deliveryNotes',''),
            institutionID=user.institutionID,
            hallID=user.hallID,
            addressID=user.addressID,
            buyerNote=data.get('buyerNote')
        )
            
        db.session.add(order)
        db.session.flush()  # Get order ID
        # Create order items
        for item in order_items:
            order_item = OrderItem(
                orderID=order.id,
                productID=item["product"].id,
                productName=item["product"].name,
                productImage=item["product"].thumbnail or (item["product"].images[0] if item["product"].images else None),
                unitPrice=float(item["product"].price),
                quantity=item["quantity"],
                subtotal=item["subtotal"]
            )
            db.session.add(order_item)
            
            # Reserve stock (reduce quantity)
            item["product"].quantity -= item["quantity"]
        
        db.session.commit()
        
        # Create User activities
        import json
        userActivities = UserActivity(**{
            "userID": user.id,
            "action": "OREDER_CREATED",
            "description": 'Created an order offer awaiting acceptance',
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent(),
            "activityData": json.dumps({
                "storeName": store.storeName,
                "order#": order.orderNumber
            }),
        })
        
        db.session.add(userActivities)
        db.session.commit()
        
        # check if there was an initial inquiry for this product
        conversation = Conversation.query.filter(
            Conversation.buyerID == user.id,
            Conversation.storeID == store.id,
            Conversation.productID == data['items'][0].get('productID'),
            Conversation.type == ConversationType.INQUIRY.value
        ).first()
        
        if conversation:
            conversation.orderID = order.id
            conversation.type = ConversationType.ORDER.value
            db.session.add(conversation)
            # Create a system message
            if store.autoAcceptOrders:
                msg_content = f"Order {order.orderNumber} is confirmed! continue your chat with the seller here."
            else:
                msg_content = f"Order {order.orderNumber} has been offered! you will be notified to make payment if seller accepts"
            message = ChatMessage(**{
                "conversationID":conversation.id,
                "senderID":None,
                "content":f"this conversation is now order related as {msg_content}",
                "messageType":"system",
                "attachments": None,
                "isSystemMessage": True,
            })
            db.session.add(message)
            db.session.flush()
        else:
            # Create conversation for order
            conversation = Conversation(
                buyerID=user.id,
                storeID=store.id,
                orderID=order.id,
                type="order",
                subject=f"Order #{order.orderNumber}"
            )
            db.session.add(conversation)
            db.session.flush()
            
            # Create a system message
            if store.autoAcceptOrders:
                msg_content = f"Order {order.orderNumber} is confirmed! Chat with the seller here."
            else:
                msg_content = f"Order {order.orderNumber} has been offered! You will be notified to make payment if seller accepts"
            message = ChatMessage(**{
                "conversationID":conversation.id,
                "senderID":None,
                "content":msg_content,
                "messageType":"system",
                "attachments": None,
                "isSystemMessage": True,
            })
            db.session.add(message)
            db.session.flush()
            system_notif = Notification(
                        userID=conversation.buyerID,
                        title="Order Management Team",
                        message=(msg_content[:50] + "...") if len(msg_content) > 50 else msg_content,
                        type=NotificationType.CHAT,
                        referenceType="conversation",
                        referenceID=conversation.id
                    )
            db.session.add(system_notif)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": order.status.value,
                "message": "Order accepted. Please proceed to payment." if store.autoAcceptOrders else "Order offered successfully, awaiting acceptance.",
                "code": 201,
                "data": {
                    "order": order.to_dict(include_items=True),
                    "conversationID": str(conversation.id)
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Create order error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@orders_bp.route('/<order_id>/pay', methods=['POST'])
@jwt_required
def pay_order(order_id: str):
    """Initialize payment for an order"""
    try:
        user = g.current_user
        data = request.get_json()
        
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        order = Order.query.filter_by(
            id=order_id,
            userID=user.id,
            status=OrderStatus.PENDING
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order was not accepted or cancelled by user",
                    "code": 404
                }
            }), 404
        
        # Create transaction record
        transaction = Transaction(
            reference=generate_transaction_reference(),
            orderID=order.id,
            userID=user.id,
            storeID=order.storeID,
            type=TransactionType.PAYMENT,
            status=TransactionStatus.PENDING,
            amount=order.totalAmount,
            fee=order.serviceFee,
            netAmount=order.totalAmount - order.serviceFee
        )
        db.session.add(transaction)
        db.session.commit()
        
        # Initialize payment with provider (Paystack)
        payment_result = PaymentService.initialize_transaction(
            email=user.email,
            amount=float(order.totalAmount),  # PaymentService handles pesewa conversion
            reference=str(transaction.reference),
            callback_url=data.get('callbackUrl'),
            metadata={
                "order_id": str(order.id),
                "order_number": order.orderNumber,
                "user_id": str(user.id)
            }
        )
        
        if not payment_result["success"]:
            transaction.status = TransactionStatus.FAILED  # type: ignore[assignment]
            db.session.commit()
            return jsonify({
                "error": {
                    "status": "PAYMENT_ERROR",
                    "message": payment_result.get("error", "Payment initialization failed"),
                    "code": 400
                }
            }), 400
        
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
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@orders_bp.route('/payment/verify', methods=['POST'])
@jwt_required
def verify_payment():
    """Verify payment and update order status"""
    try:
        data = request.get_json()
        reference = data.get('reference')
        
        if not reference:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Transaction reference is required",
                    "code": 400
                }
            }), 400
        
        # Verify with payment provider
        verification = PaymentService.verify_transaction(reference)
        
        if not verification["success"]:
            return jsonify({
                "error": {
                    "status": "PAYMENT_ERROR",
                    "message": "Payment verification failed",
                    "code": 400
                }
            }), 400
        
        # Update transaction
        transaction = Transaction.query.filter_by(reference=reference).first()
        if not transaction:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Transaction not found",
                    "code": 404
                }
            }), 404
        
        transaction.status = TransactionStatus.SUCCESS
        transaction.provider = verification.get("channel")
        transaction.providerReference = verification.get("transaction_id")
        transaction.dateCompleted = datetime.utcnow()
        
        # Update order status
        order = Order.query.get(transaction.orderID)
        if order:
            order.status = OrderStatus.PAID
            order.paidAt = datetime.utcnow()
            
            # Buyer's platform fee (5% of subtotal)
            buyer_fee = float(order.serviceFee)
            
            # Seller pays 5% commission on their revenue (subtotal)
            seller_commission_percent = current_app.config.get("SELLER_COMMISSION_PERCENT", 5.0)
            seller_commission = round(float(order.subtotal) * (seller_commission_percent / 100), 2)
            
            # Total platform revenue = buyer fee + seller commission
            total_platform_fee = buyer_fee + seller_commission
            
            # Seller receives: subtotal - seller_commission (delivery fee goes to seller if applicable)
            seller_amount = float(order.subtotal) - seller_commission + float(order.deliveryFee)
            
            escrow = Escrow(
                orderID=order.id,
                storeID=order.storeID,
                amount=float(order.totalAmount),
                buyerFee=buyer_fee,
                sellerCommission=seller_commission,
                platformFee=total_platform_fee,  # Combined buyer fee + seller commission
                sellerAmount=seller_amount,
                status=EscrowStatus.HOLDING,
            )
            db.session.add(escrow)
            db.session.commit()
            
            # Record buyer fee
            if buyer_fee > 0:
                buyer_fee_revenue = PlatformRevenue(
                    type=RevenueType.BUYER_FEE,
                    amount=buyer_fee,
                    orderID=order.id,
                    storeID=order.storeID,
                    transactionID=transaction.id,
                    description=f"5% buyer platform fee on order #{order.orderNumber}"
                )
                db.session.add(buyer_fee_revenue)
                db.session.commit()
            
            # Record seller commission
            if seller_commission > 0:
                seller_commission_revenue = PlatformRevenue(
                    type=RevenueType.SELLER_COMMISSION,
                    amount=seller_commission,
                    orderID=order.id,
                    storeID=order.storeID,
                    transactionID=transaction.id,
                    description=f"5% seller commission on order #{order.orderNumber}"
                )
                db.session.add(seller_commission_revenue)
                db.session.commit()
            
            # Send notification to seller
            NotificationService.create_and_push(
                user_id=order.store.ownerID,
                title="New Order Received!",
                message=f"Order #{order.orderNumber} has been paid. Review and process it.",
                notification_type=NotificationType.ORDER,
                reference_type="order",
                reference_id=order.id
            )
            
            # Multi-channel notification (email + SMS + push) to seller
            try:
                emailStore = Store.query.filter(Store.id == order.storeID).first()
                seller_user = User.query.get(order.store.ownerID)
                if emailStore:
                    NotificationService.notify_new_order(
                        seller_email=emailStore.email,
                        seller_phone=emailStore.phoneNumber or "",
                        store_name=emailStore.storeName,
                        order_id=order.orderNumber,
                        total=float(order.subtotal),
                        item_count=order.items.count(),
                        seller_user=seller_user
                    )
            except Exception as e:
                logger.warning(f"Failed to send seller new order notification: {e}")

            # Send order confirmation email to buyer
            try:
                from helpers.custom.email_service import EmailService
                buyer = User.query.get(order.userID)
                if buyer:
                    order_items_list = [
                        {
                            "name": item.productName,
                            "quantity": item.quantity,
                            "price": float(item.unitPrice) * item.quantity
                        }
                        for item in order.items
                    ]
                    EmailService.send_order_confirmation(
                        email=buyer.email,
                        name=buyer.firstName,
                        order_number=order.orderNumber,
                        order_details={
                            "items": order_items_list,
                            "total": float(order.totalAmount)
                        }
                    )
            except Exception as e:
                logger.warning(f"Failed to send buyer order confirmation email: {e}")

        db.session.commit()
         
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Payment verified successfully, Your order would be processed soon!",
                "code": 200,
                "data": {
                    "order": order.to_dict(include_items=True) if order else None
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Verify payment error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@orders_bp.route('/<order_id>/confirm-delivery', methods=['POST'])
@jwt_required
def confirm_delivery(order_id: str):
    """Buyer confirms delivery of order"""
    try:
        user = g.current_user
        
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        order = Order.query.filter_by(
            id=order_id,
            userID=user.id
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order not found",
                    "code": 404
                }
            }), 404
        
        # Must be in shipped status
        if order.status != OrderStatus.SHIPPED:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": f"Order must be shipped to confirm delivery. Current status: {order.status.value}",
                    "code": 400
                }
            }), 400
        
        # Update order status
        order.status = OrderStatus.DELIVERED
        order.deliveredAt = datetime.utcnow()
        
        # Update product sold counts
        for item in order.items:
            if item.product:
                item.product.soldCount += item.quantity
        
        # Update store stats
        if order.store:
            order.store.totalOrders += 1
            order.store.totalSales += order.subtotal
        
        # Update escrow hold timer - starts 12hr countdown from delivery confirmation
        # Buyer can release funds early via /release-funds endpoint
        escrow = Escrow.query.filter(Escrow.orderID == order_id).first()
        if escrow:
            hold_hours = current_app.config.get("ESCROW_HOLD_HOURS", 12)
            escrow.holdUntil = calculate_escrow_release_date(datetime.utcnow(), hold_hours)
            # Escrow remains in HOLDING status until buyer releases or 12hrs pass
        
        # Credit Pending balance of the seller wallet
        wallet = Wallet.query.filter(Wallet.storeID == order.storeID).first()
        if wallet:
            wallet.pendingBalance += order.escrow.sellerAmount
            wallet.totalCommission += order.escrow.sellerCommission
            wallet.lastCreditAt = datetime.utcnow()
            db.session.add(wallet)
            db.session.commit()
        
        # Notify seller
        notification = Notification(
            userID=order.store.ownerID,
            title="Delivery Confirmed!",
            message=f"Buyer has confirmed delivery for order #{order.orderNumber}. Fund release countdown initiated.",
            type=NotificationType.ORDER,
            referenceType="order",
            referenceID=order.id
        )
        db.session.add(notification)
        
        # Multi-channel notification (SMS + push) to seller
        try:
            seller_user = User.query.get(order.store.ownerID)
            NotificationService.notify_delivery_confirmed(
                seller_phone=order.store.phoneNumber or "",
                order_id=order.orderNumber,
                seller_user=seller_user
            )
        except Exception as e:
            logger.warning(f"Failed to send delivery confirmed notification: {e}")
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Delivery confirmed successfully",
                "code": 200,
                "data": {
                    "order": order.to_dict(include_items=True),
                    "escrow": escrow.to_dict() if escrow else None,
                    "canReleaseFundsEarly": True
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Confirm delivery error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@orders_bp.route('/<order_id>/release-funds', methods=['POST'])
@jwt_required
def release_funds_early(order_id: str):
    """
    Buyer releases escrow funds early to seller.
    This is the "I'm satisfied" button - releases payment immediately instead of waiting 12hrs.
    """
    try:
        user = g.current_user
        
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        order = Order.query.filter_by(
            id=order_id,
            userID=user.id
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order not found",
                    "code": 404
                }
            }), 404
        
        # Must be delivered (buyer confirmed receipt)
        if order.status != OrderStatus.DELIVERED:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": f"Order must be delivered first. Current status: {order.status.value}",
                    "code": 400
                }
            }), 400
        
        # Check escrow exists and is still holding
        if not order.escrow:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "No escrow found for this order",
                    "code": 404
                }
            }), 404
        
        if order.escrow.status != EscrowStatus.HOLDING:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": f"Escrow already {order.escrow.status.value}",
                    "code": 409
                }
            }), 409
        
        # Release escrow to seller
        order.escrow.status = EscrowStatus.RELEASED
        order.escrow.releasedAt = datetime.utcnow()
        
        # Mark order as completed
        order.status = OrderStatus.COMPLETED
        order.completedAt = datetime.utcnow()
        
        # Credit wallet.balance; Debit wallet.pendingBalance (Double entry principle)
        wallet = Wallet.query.filter(Wallet.storeID == order.storeID).first()
        if wallet:
            wallet.balance += order.escrow.sellerAmount
            wallet.totalEarnings += order.escrow.sellerAmount
            wallet.pendingBalance -= order.escrow.sellerAmount
            wallet.lastcreditAt = datetime.utcnow()
            db.session.add(wallet)
            db.session.commit()
        
        # Notify seller
        from models.operations import Notification, NotificationType
        notification = Notification(
            userID=order.store.ownerID,
            title="Funds Released!",
            message=f"Buyer released payment early for order #{order.orderNumber}. GHS {order.escrow.sellerAmount:.2f} will be transferred to your account.",
            type=NotificationType.ORDER,
            referenceType="order",
            referenceID=order.id
        )
        db.session.add(notification)
        
        # Multi-channel notification (email + push) to seller
        try:
            from helpers.custom.notification_service import NotificationService
            from models.users import User as UserModel
            seller_user = UserModel.query.get(order.store.ownerID)
            NotificationService.notify_funds_released(
                seller_phone=order.store.phoneNumber or "",
                seller_email=order.store.email or "",
                amount=float(order.escrow.sellerAmount),
                order_id=order.orderNumber,
                seller_user=seller_user
            )
        except Exception as e:
            logger.warning(f"Failed to send funds released notification: {e}")
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Funds released to seller",
                "code": 200,
                "data": {
                    "order": order.to_dict(include_items=True),
                    "amountReleased": float(order.escrow.sellerAmount),
                    "releasedAt": order.escrow.releasedAt.isoformat()
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Release funds error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@orders_bp.route('/<order_id>/cancel', methods=['POST'])
@jwt_required
def cancel_order(order_id: str):
    """Cancel an order (only if pending)"""
    try:
        user = g.current_user
        data = request.get_json()
        
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        order = Order.query.filter_by(
            id=order_id,
            userID=user.id
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order not found",
                    "code": 404
                }
            }), 404
        
        # Can only cancel pending orders
        if order.status != OrderStatus.PENDING:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Only pending orders can be cancelled",
                    "code": 400
                }
            }), 400
        
        # Restore stock
        for item in order.items:
            if item.product:
                item.product.quantity += item.quantity
        
        order.status = OrderStatus.CANCELLED
        order.buyerNote = data.get('reason', order.buyerNote)
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Order cancelled successfully",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Cancel order error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@orders_bp.route('/<order_id>/dispute', methods=['POST'])
@jwt_required
def create_dispute(order_id: str):
    """Raise a dispute for an order"""
    try:
        user = g.current_user
        data = request.get_json()
        
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        order = Order.query.filter_by(
            id=order_id,
            userID=user.id
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order not found",
                    "code": 404
                }
            }), 404
        
        # Can only dispute paid/shipped/delivered orders
        if order.status not in [OrderStatus.PAID, OrderStatus.PROCESSING, OrderStatus.SHIPPED, OrderStatus.DELIVERED]:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Cannot dispute this order",
                    "code": 400
                }
            }), 400
        
        # Check if already disputed
        if order.dispute:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "Dispute already exists for this order",
                    "code": 409
                }
            }), 409
        
        required_fields = ['reason', 'evidence', 'description']
        uploaded_urls = []
        if order.status in [OrderStatus.DELIVERED, OrderStatus.COMPLETED]:
            
            for field in required_fields:
                if not data.get(field):
                    return jsonify({
                        "error": {
                            "status": "VALIDATION_ERROR",
                            "message": f"{field} is required to create dispute",
                            "code": 400
                        }
                    }), 400
                    
            # save image into cloudinary and return the url
            from helpers.custom.file_upload import FileUploadService
            images = request.files.getlist('evidence')
            for file in images:
                upload_result = FileUploadService.upload_image(
                    file,
                    folder=f"{order.orderNumber}-Disputes"
                )
                
                if upload_result["success"]:
                    uploaded_urls.append(upload_result["url"])
                else:
                    return jsonify({
                        "error": {
                            "status": "UPLOAD_ERROR",
                            "message": upload_result["error"],
                            "code": 400
                        }
                    }), 400
            
            if not uploaded_urls:
                return jsonify({
                    "error": {
                        "status": "UPLOAD_ERROR",
                        "message": "Failed to upload any images",
                        "code": 400
                    }
                }), 400
        
        
        # Validate reason
        reason = data.get('reason')
        try:
            # should be handled in the frontend by making the user select it out of the avialble options
            reason_enum = DisputeReason(reason)
        except ValueError:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid dispute reason",
                    "code": 400
                }
            }), 400
        
        description = data.get('description', '')
        if len(description) < 20:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Please provide a detailed description (min 20 characters)",
                    "code": 400
                }
            }), 400
        
        # Create dispute
        dispute = Dispute(
            orderID=order.id,
            buyerID=user.id,
            reason=reason_enum,
            description=description,
            evidence=uploaded_urls[0] if uploaded_urls else None,
            status=DisputeStatus.OPEN
        )
        
        db.session.add(dispute)
        
        # Update order status
        order.status = OrderStatus.DISPUTED
        
        # Put escrow on hold
        if order.escrow:
            order.escrow.status = EscrowStatus.DISPUTED
        
        # Notify seller and admin
        from models.operations import Notification, NotificationType
        notification = Notification(
            userID=order.store.ownerID,
            title="Dispute Raised",
            message=f"A dispute has been raised for order #{order.orderNumber}: Engage your customer in a coversation to resolve the issue",
            type=NotificationType.DISPUTE,
            referenceType="order",
            referenceID=order.id
        )
        db.session.add(notification)
        
        # Multi-channel notification (SMS + push) to seller
        try:
            from helpers.custom.notification_service import NotificationService
            from models.users import User as UserModel
            seller_user = UserModel.query.get(order.store.ownerID)
            NotificationService.notify_dispute_opened(
                seller_phone=order.store.phoneNumber or "",
                order_id=order.orderNumber,
                seller_user=seller_user
            )
        except Exception as e:
            logger.warning(f"Failed to send dispute opened notification: {e}")
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Dispute created successfully. Our team will review it. Also contact seller through our chat system about it, and add the evidence you attached to this dispute",
                "code": 201,
                "data": {
                    "dispute": dispute.to_dict()
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Create dispute error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@orders_bp.route('/<order_id>/track', methods=['GET'])
@jwt_required
def track_order(order_id: str):
    """Get order tracking/timeline"""
    try:
        user = g.current_user
        
        if not validate_uuid(order_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid order ID",
                    "code": 400
                }
            }), 400
        
        order = Order.query.filter_by(
            id=order_id,
            userID=user.id
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order not found",
                    "code": 404
                }
            }), 404
        
        # Build timeline
        timeline = [
            {
                "status": "pending",
                "label": "Order Placed",
                "timestamp": order.dateCreated.isoformat() if order.dateCreated else None,
                "completed": True
            }
        ]
        
        if order.paidAt:
            timeline.append({
                "status": "paid",
                "label": "Payment Received",
                "timestamp": order.paidAt.isoformat(),
                "completed": True
            })
        
        if order.status in [OrderStatus.PROCESSING, OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.COMPLETED]:
            timeline.append({
                "status": "processing",
                "label": "Order Processing",
                "timestamp": None,
                "completed": True
            })
        
        if order.shippedAt:
            timeline.append({
                "status": "shipped",
                "label": "Order Shipped/Ready",
                "timestamp": order.shippedAt.isoformat(),
                "completed": True
            })
        
        if order.deliveredAt:
            timeline.append({
                "status": "delivered",
                "label": "Delivered",
                "timestamp": order.deliveredAt.isoformat(),
                "completed": True
            })
        
        if order.completedAt:
            timeline.append({
                "status": "completed",
                "label": "Order Completed",
                "timestamp": order.completedAt.isoformat(),
                "completed": True
            })
        
        if order.status == OrderStatus.CANCELLED:
            timeline.append({
                "status": "cancelled",
                "label": "Order Cancelled",
                "timestamp": order.dateUpdated.isoformat() if order.dateUpdated else None,
                "completed": True
            })
        
        if order.status == OrderStatus.DISPUTED:
            timeline.append({
                "status": "disputed",
                "label": "Under Dispute",
                "timestamp": order.dispute.dateCreated.isoformat() if order.dispute else None,
                "completed": True
            })
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "order": order.to_dict(),
                    "timeline": timeline
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Track order error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
