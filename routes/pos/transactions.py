"""
routes/pos/transactions.py
POS in-store sale processing.
Auth: staff_required(roles=['cashier', 'manager', 'owner'])
New — no Campuzon equivalent.

Endpoints (Section 9 of REPURPOSE_GUIDE.md):
    POST /api/v1/pos/transactions                   → process a sale
    GET  /api/v1/pos/transactions/:id/receipt       → receipt data for printing
    GET  /api/v1/pos/transactions                   → transaction history (filterable by date)
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
import logging

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import (
    validate_uuid,
    get_pagination_from_request,
    generate_order_number,
    generate_transaction_reference,
)
from helpers.custom.payment_service import PaymentService
from security.auth import staff_required, pos_module_required
from models.operations import (
    Order, OrderStatus, OrderItem, OrderChannel, DeliveryMethod,
    Transaction, TransactionType, TransactionStatus, TransactionPaymentMethod,
    Product, ProductStatus,
)
from models.pos import POSTransaction, POSPaymentMethod, Shift, ShiftStatus

logger = logging.getLogger(__name__)

pos_transactions_bp = Blueprint(
    "pos_transactions", __name__, url_prefix="/api/v1/pos/transactions"
)

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

ALLOWED_ROLES = ["cashier", "manager", "owner"]


def _deduct_inventory(product: Product, quantity: int) -> None:
    """
    Shared inventory deduction used by both POS and online orders.
    Raises ValueError if stock is insufficient.
    """
    if product.quantity < quantity:
        raise ValueError(
            f"Insufficient stock for '{product.name}'. "
            f"Available: {product.quantity}, requested: {quantity}"
        )
    product.quantity -= quantity
    product.soldCount += quantity


def _receipt_dict(pos_tx: POSTransaction, order: Order) -> dict:
    """Build a complete receipt payload for printing / display."""
    tenant = order.tenant
    cashier = pos_tx.cashier

    return {
        "receiptNumber": pos_tx.id,
        "transactionId": str(pos_tx.id),
        "orderNumber": order.orderNumber,
        "date": pos_tx.date_created.isoformat() if pos_tx.date_created else None,
        "tenant": {
            "name": tenant.business_name if tenant else None,
            "email": tenant.email if tenant else None,
            "phone": tenant.phoneNumber if tenant else None,
        },
        "cashier": {
            "id": str(cashier.id) if cashier else None,
            "name": f"{cashier.first_name} {cashier.last_name}" if cashier else "Unknown",
        },
        "items": [
            {
                "name": item.productName,
                "quantity": item.quantity,
                "unitPrice": float(str(item.unitPrice)),
                "subtotal": float(str(item.subtotal)),
            }
            for item in order.items
        ],
        "summary": {
            "subtotal": float(str(order.subtotal)),
            "total": float(str(order.totalAmount)),
        },
        "payment": {
            "method": pos_tx.payment_method.value,
            "amountTendered": float(str(pos_tx.amount_tendered)),
            "changeGiven": float(str(pos_tx.change_given)),
            "paystackReference": pos_tx.paystack_reference,
        },
        "channel": "pos",
    }


# ─────────────────────────────────────────────────────────────────────────────
# POST /api/v1/pos/transactions — Process a POS sale
# ─────────────────────────────────────────────────────────────────────────────

@pos_transactions_bp.route("", methods=["POST"])
@staff_required(roles=ALLOWED_ROLES)
@pos_module_required
def process_sale():
    """
    Process a POS in-store sale.

    Request body:
    {
        "items": [
            {"productId": "<uuid>", "quantity": 2}
        ],
        "paymentMethod": "cash" | "mobile_money" | "card",

        # Required for cash:
        "amountTendered": 50.00,

        # Required for mobile_money / card:
        "paystackReference": "PS-xxxx"   # reference from Paystack mobile SDK
    }

    Flow:
        1. Validate each item: product exists, belongs to tenant, has stock
        2. Deduct inventory (shared function)
        3. Create Order (channel='pos', status='completed')
        4. Create POSTransaction record
        5. For cash: compute change_given
        6. For mobile_money/card: verify Paystack reference
        7. Return receipt data
    """
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()

        if not data:
            return jsonify({"error": {"status": "BAD_REQUEST", "message": "No input data", "code": 400}}), 400

        # Check active shift
        active_shift = Shift.query.filter_by(
            tenant_id=tenant.id,
            cashier_id=staff.id,
            status=ShiftStatus.OPEN
        ).first()
        if not active_shift:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "You must open a shift before processing sales",
                    "code": 403
                }
            }), 403

        items_data = data.get("items", [])
        if not items_data or not isinstance(items_data, list):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "items array is required", "code": 400}}), 400

        payment_method_str = (data.get("paymentMethod") or "").lower()
        try:
            payment_method = POSPaymentMethod(payment_method_str)
        except ValueError:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": f"Invalid paymentMethod. Must be one of: {[m.value for m in POSPaymentMethod]}",
                    "code": 400
                }
            }), 400

        # ── Validate items and compute totals ───────────────────────────────
        order_items = []
        subtotal = 0.0

        for item_data in items_data:
            product_id = item_data.get("productId")
            quantity = item_data.get("quantity")

            if not product_id or not quantity:
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Each item requires productId and quantity", "code": 400}}), 400

            if not validate_uuid(product_id):
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": f"Invalid productId: {product_id}", "code": 400}}), 400

            quantity = int(quantity)
            if quantity < 1:
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "quantity must be >= 1", "code": 400}}), 400

            product = Product.query.filter(
                Product.id == product_id,
                Product.tenant_id == tenant.id,
                Product.isActive.is_(True),
                Product.status == ProductStatus.ACTIVE
            ).first()

            if not product:
                return jsonify({"error": {"status": "NOT_FOUND", "message": f"Product '{product_id}' not found or unavailable", "code": 404}}), 404

            if product.quantity < quantity:
                return jsonify({
                    "error": {
                        "status": "INSUFFICIENT_STOCK",
                        "message": f"Insufficient stock for '{product.name}'. Available: {product.quantity}",
                        "code": 409
                    }
                }), 409

            item_subtotal = float(str(product.price)) * quantity
            subtotal += item_subtotal
            order_items.append({"product": product, "quantity": quantity, "subtotal": item_subtotal})

        # ── Payment method validation ────────────────────────────────────────
        amount_tendered = subtotal  # default — overridden below
        change_given = 0.0
        paystack_reference = None

        if payment_method == POSPaymentMethod.CASH:
            amount_tendered_raw = data.get("amountTendered")
            if amount_tendered_raw is None:
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "amountTendered is required for cash payment", "code": 400}}), 400

            amount_tendered = round(float(amount_tendered_raw), 2)
            if amount_tendered < subtotal:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"amountTendered ({amount_tendered}) is less than total ({subtotal:.2f})",
                        "code": 400
                    }
                }), 400

            change_given = round(amount_tendered - subtotal, 2)

        elif payment_method in (POSPaymentMethod.MOBILE_MONEY, POSPaymentMethod.CARD):
            paystack_reference = data.get("paystackReference", "").strip()
            if not paystack_reference:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "paystackReference is required for mobile_money/card payment",
                        "code": 400
                    }
                }), 400

            # Verify with Paystack before committing inventory
            verification = PaymentService.verify_transaction(paystack_reference)
            if not verification.get("success"):
                return jsonify({
                    "error": {
                        "status": "PAYMENT_ERROR",
                        "message": verification.get("error", "Paystack payment verification failed"),
                        "code": 402
                    }
                }), 402

            amount_tendered = subtotal  # exact — Paystack charged the right amount

        # ── Create Order ─────────────────────────────────────────────────────
        order = Order(
            orderNumber=generate_order_number(),
            tenant_id=tenant.id,
            channel=OrderChannel.POS,
            status=OrderStatus.COMPLETED,   # POS = immediate completion
            deliveryMethod=DeliveryMethod.PICKUP,
            subtotal=subtotal,
            deliveryFee=0,
            serviceFee=0,
            totalAmount=subtotal,
            deliveryAddress="In-store (POS)",
            deliveryNotes="",
        )
        db.session.add(order)
        db.session.flush()  # get order.id

        # ── Create OrderItems + deduct inventory ─────────────────────────────
        for item in order_items:
            _deduct_inventory(item["product"], item["quantity"])

            order_item = OrderItem(
                orderID=order.id,
                productID=item["product"].id,
                tenant_id=tenant.id,
                productName=item["product"].name,
                productImage=item["product"].thumbnail,
                unitPrice=float(str(item["product"].price)),
                quantity=item["quantity"],
                subtotal=item["subtotal"],
            )
            db.session.add(order_item)

        # ── Create POSTransaction ────────────────────────────────────────────
        pos_tx = POSTransaction(
            tenant_id=tenant.id,
            order_id=order.id,
            cashier_id=staff.id,
            shift_id=active_shift.id,
            payment_method=payment_method,
            amount_tendered=amount_tendered,
            change_given=change_given,
            paystack_reference=paystack_reference,
        )
        db.session.add(pos_tx)

        # ── Create Transaction record (financial audit trail) ─────────────────
        tx_payment_method = TransactionPaymentMethod(payment_method.value)
        transaction = Transaction(
            reference=generate_transaction_reference(),
            orderID=order.id,
            tenant_id=tenant.id,
            type=TransactionType.PAYMENT,
            status=TransactionStatus.SUCCESS,
            payment_method=tx_payment_method,
            amount=subtotal,
            fee=0,
            netAmount=subtotal,
            provider="cash" if payment_method == POSPaymentMethod.CASH else "paystack",
            providerReference=paystack_reference,
            dateCompleted=datetime.utcnow(),
        )
        db.session.add(transaction)

        db.session.commit()

        # Reload relationships for receipt
        db.session.refresh(pos_tx)
        db.session.refresh(order)

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Sale processed successfully",
                "code": 201,
                "data": {
                    "posTransactionId": str(pos_tx.id),
                    "receipt": _receipt_dict(pos_tx, order),
                }
            }
        }), 201

    except ValueError as ve:
        db.session.rollback()
        return jsonify({"error": {"status": "VALIDATION_ERROR", "message": str(ve), "code": 400}}), 400
    except Exception as e:
        db.session.rollback()
        logger.error(f"POS process_sale error: {e}", exc_info=True)
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


# ─────────────────────────────────────────────────────────────────────────────
# GET /api/v1/pos/transactions/:id/receipt — Receipt data
# ─────────────────────────────────────────────────────────────────────────────

@pos_transactions_bp.route("/<transaction_id>/receipt", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
@pos_module_required
def get_receipt(transaction_id: str):
    """Return full receipt data for a given POS transaction (for reprinting)."""
    try:
        tenant = g.current_tenant

        if not validate_uuid(transaction_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid transaction ID", "code": 400}}), 400

        pos_tx = POSTransaction.query.filter_by(
            id=transaction_id,
            tenant_id=tenant.id
        ).first()

        if not pos_tx:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "POS transaction not found", "code": 404}}), 404

        order = Order.query.get(pos_tx.order_id)
        if not order:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Linked order not found", "code": 404}}), 404

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "receipt": _receipt_dict(pos_tx, order)
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"POS get_receipt error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


# ─────────────────────────────────────────────────────────────────────────────
# GET /api/v1/pos/transactions — Transaction history
# ─────────────────────────────────────────────────────────────────────────────

@pos_transactions_bp.route("", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
@pos_module_required
def get_transactions():
    """
    Get POS transaction history for the tenant.

    Query params:
        date      (optional) — filter by date ISO string, e.g. 2025-05-27
        cashier   (optional) — filter by cashier staff user ID
        page      (optional) — pagination page (default 1)
        per_page  (optional) — items per page (default 20, max 100)
    """
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        pagination = get_pagination_from_request()

        query = POSTransaction.query.filter_by(tenant_id=tenant.id)

        # Date filter
        date_str = request.args.get("date", "").strip()
        if date_str:
            try:
                filter_date = datetime.strptime(date_str, "%Y-%m-%d").date()
                from sqlalchemy import cast, Date
                query = query.filter(
                    cast(POSTransaction.date_created, Date) == filter_date
                )
            except ValueError:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Invalid date format. Use YYYY-MM-DD",
                        "code": 400
                    }
                }), 400

        # Cashier filter — managers/owners can see all; cashier sees only their own
        cashier_id = request.args.get("cashier", "").strip()
        if cashier_id:
            if not validate_uuid(cashier_id):
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid cashier ID", "code": 400}}), 400
            query = query.filter_by(cashier_id=cashier_id)
        elif staff.role.value == "cashier":
            # Cashiers automatically scoped to their own transactions
            query = query.filter_by(cashier_id=staff.id)

        query = query.order_by(POSTransaction.date_created.desc())
        result = paginate_query(query, pagination.page, pagination.per_page)

        transactions = []
        for pos_tx in result["items"]:
            tx_dict = pos_tx.to_dict()
            order = Order.query.get(pos_tx.order_id)
            if order:
                tx_dict["orderNumber"] = order.orderNumber
                tx_dict["total"] = float(str(order.totalAmount))
                tx_dict["itemCount"] = order.items.count()
            transactions.append(tx_dict)

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "transactions": transactions,
                    "pagination": result["pagination"]
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"POS get_transactions error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
