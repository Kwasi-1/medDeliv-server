"""
routes/tenant/purchase_orders.py
Purchase order management and stock receiving.
Auth: staff_required(roles=['owner', 'manager'])
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
import logging

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import validate_uuid, get_pagination_from_request
from security.auth import staff_required

from models.inventory import (
    PurchaseOrder, PurchaseOrderItem, PurchaseOrderStatus,
    StockMovement, StockMovementType, Supplier
)
from models.operations import Product

logger = logging.getLogger(__name__)

tenant_purchase_orders_bp = Blueprint("tenant_purchase_orders", __name__, url_prefix="/api/v1/tenant/purchase-orders")

ALLOWED_ROLES = ["owner", "manager"]


@tenant_purchase_orders_bp.route("", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
def get_purchase_orders():
    """Get purchase orders for the tenant."""
    try:
        tenant = g.current_tenant
        pagination = get_pagination_from_request()
        
        query = PurchaseOrder.query.filter_by(tenant_id=tenant.id)
        
        status = request.args.get('status')
        if status:
            try:
                status_enum = PurchaseOrderStatus(status)
                query = query.filter(PurchaseOrder.status == status_enum)
            except ValueError:
                pass
                
        query = query.order_by(PurchaseOrder.date_created.desc())
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "purchaseOrders": [po.to_dict() for po in result["items"]],
                    "pagination": result["pagination"]
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Get purchase orders error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_purchase_orders_bp.route("", methods=["POST"])
@staff_required(roles=ALLOWED_ROLES)
def create_purchase_order():
    """Create a new purchase order."""
    try:
        tenant = g.current_tenant
        data = request.get_json()
        
        supplier_id = data.get("supplier_id")
        if not supplier_id or not validate_uuid(supplier_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Valid supplier_id is required", "code": 400}}), 400
            
        supplier = Supplier.query.filter_by(id=supplier_id, tenant_id=tenant.id, is_active=True).first()
        if not supplier:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Supplier not found", "code": 404}}), 404

        reference_number = data.get("reference_number", "").strip()
        if not reference_number:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "reference_number is required", "code": 400}}), 400
            
        items_data = data.get("items", [])
        if not items_data or not isinstance(items_data, list):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "items array is required", "code": 400}}), 400
            
        # Create PO
        po = PurchaseOrder(
            tenant_id=tenant.id,
            supplier_id=supplier.id,
            reference_number=reference_number,
            status=PurchaseOrderStatus.DRAFT,
            notes=data.get("notes", ""),
            total_amount=0
        )
        db.session.add(po)
        db.session.flush()
        
        total = 0.0
        
        for item_data in items_data:
            product_id = item_data.get("product_id")
            quantity = item_data.get("quantity")
            cost_price = item_data.get("cost_price")
            
            if not product_id or not quantity or cost_price is None:
                continue
                
            quantity = int(quantity)
            cost_price = float(cost_price)
            subtotal = quantity * cost_price
            
            po_item = PurchaseOrderItem(
                tenant_id=tenant.id,
                purchase_order_id=po.id,
                product_id=product_id,
                quantity_ordered=quantity,
                cost_price=cost_price,
                subtotal=subtotal
            )
            db.session.add(po_item)
            total += subtotal
            
        if total == 0:
            db.session.rollback()
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Purchase order must contain valid items", "code": 400}}), 400
            
        po.total_amount = total
        db.session.commit()
        
        # Refresh to get items
        db.session.refresh(po)
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Purchase order created successfully",
                "code": 201,
                "data": {"purchaseOrder": po.to_dict()}
            }
        }), 201

    except Exception as e:
        logger.error(f"Create PO error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_purchase_orders_bp.route("/<po_id>", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
def get_purchase_order(po_id: str):
    """Get purchase order details."""
    try:
        tenant = g.current_tenant
        if not validate_uuid(po_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid PO ID", "code": 400}}), 400
            
        po = PurchaseOrder.query.filter_by(id=po_id, tenant_id=tenant.id).first()
        if not po:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Purchase order not found", "code": 404}}), 404
            
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {"purchaseOrder": po.to_dict()}
            }
        }), 200

    except Exception as e:
        logger.error(f"Get PO error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_purchase_orders_bp.route("/<po_id>/receive", methods=["POST"])
@staff_required(roles=ALLOWED_ROLES)
def receive_purchase_order(po_id: str):
    """
    Mark a purchase order as received and update inventory.
    Creates a StockMovement record for each product received.
    """
    try:
        tenant = g.current_tenant
        if not validate_uuid(po_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid PO ID", "code": 400}}), 400
            
        po = PurchaseOrder.query.filter_by(id=po_id, tenant_id=tenant.id).first()
        if not po:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Purchase order not found", "code": 404}}), 404
            
        if po.status == PurchaseOrderStatus.RECEIVED:
            return jsonify({"error": {"status": "BAD_REQUEST", "message": "PO is already marked as received", "code": 400}}), 400
            
        if po.status == PurchaseOrderStatus.CANCELLED:
            return jsonify({"error": {"status": "BAD_REQUEST", "message": "Cannot receive a cancelled PO", "code": 400}}), 400
            
        units_received = 0
        
        # Loop through items and update stock
        for item in po.items:
            # We assume receiving exactly the ordered amount for this basic version
            receive_qty = item.quantity_ordered
            
            product = Product.query.get(item.product_id)
            if product:
                prev_qty = product.quantity
                new_qty = prev_qty + receive_qty
                
                # Update product stock
                product.quantity = new_qty
                
                # Create stock movement
                movement = StockMovement(
                    tenant_id=tenant.id,
                    product_id=product.id,
                    reference_type=StockMovementType.PURCHASE_ORDER,
                    reference_id=str(po.id),
                    quantity_change=receive_qty,
                    previous_quantity=prev_qty,
                    new_quantity=new_qty
                )
                db.session.add(movement)
                
                item.quantity_received = receive_qty
                units_received += receive_qty
                
        # Update PO status
        po.status = PurchaseOrderStatus.RECEIVED
        po.actual_delivery_date = datetime.utcnow()
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": f"PO received. {units_received} units added to stock.",
                "code": 200,
                "data": {"purchaseOrder": po.to_dict(), "unitsReceived": units_received}
            }
        }), 200

    except Exception as e:
        logger.error(f"Receive PO error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
