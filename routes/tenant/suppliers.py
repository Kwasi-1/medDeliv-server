"""
routes/tenant/suppliers.py
Supplier management for the tenant's inventory.
Auth: staff_required(roles=['owner', 'manager'])
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
import logging

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import validate_uuid, get_pagination_from_request
from security.auth import staff_required

from models.inventory import Supplier

logger = logging.getLogger(__name__)

tenant_suppliers_bp = Blueprint("tenant_suppliers", __name__, url_prefix="/api/v1/tenant/suppliers")

ALLOWED_ROLES = ["owner", "manager"]


@tenant_suppliers_bp.route("", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
def get_suppliers():
    """Get all active suppliers for the tenant."""
    try:
        tenant = g.current_tenant
        pagination = get_pagination_from_request()
        
        query = Supplier.query.filter_by(
            tenant_id=tenant.id,
            is_active=True
        ).order_by(Supplier.date_created.desc())
        
        # Optional search
        search = request.args.get('search', '').strip()
        if search:
            query = query.filter(Supplier.name.ilike(f"%{search}%"))

        result = paginate_query(query, pagination.page, pagination.per_page)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "suppliers": [s.to_dict() for s in result["items"]],
                    "pagination": result["pagination"]
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Get suppliers error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_suppliers_bp.route("", methods=["POST"])
@staff_required(roles=ALLOWED_ROLES)
def create_supplier():
    """Create a new supplier."""
    try:
        tenant = g.current_tenant
        data = request.get_json()
        
        name = data.get("name", "").strip()
        if not name:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Supplier name is required", "code": 400}}), 400
            
        supplier = Supplier(
            tenant_id=tenant.id,
            name=name,
            contact_person=data.get("contact_person", "").strip(),
            email=data.get("email", "").strip(),
            phone=data.get("phone", "").strip(),
            address=data.get("address", "").strip(),
            tax_id=data.get("tax_id", "").strip(),
            is_active=True
        )
        
        db.session.add(supplier)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Supplier created successfully",
                "code": 201,
                "data": {"supplier": supplier.to_dict()}
            }
        }), 201

    except Exception as e:
        logger.error(f"Create supplier error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_suppliers_bp.route("/<supplier_id>", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
def get_supplier(supplier_id: str):
    """Get supplier details."""
    try:
        tenant = g.current_tenant
        if not validate_uuid(supplier_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid supplier ID", "code": 400}}), 400
            
        supplier = Supplier.query.filter_by(
            id=supplier_id,
            tenant_id=tenant.id,
            is_active=True
        ).first()
        
        if not supplier:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Supplier not found", "code": 404}}), 404
            
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {"supplier": supplier.to_dict()}
            }
        }), 200

    except Exception as e:
        logger.error(f"Get supplier error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_suppliers_bp.route("/<supplier_id>", methods=["PUT"])
@staff_required(roles=ALLOWED_ROLES)
def update_supplier(supplier_id: str):
    """Update supplier details."""
    try:
        tenant = g.current_tenant
        if not validate_uuid(supplier_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid supplier ID", "code": 400}}), 400
            
        supplier = Supplier.query.filter_by(
            id=supplier_id,
            tenant_id=tenant.id,
            is_active=True
        ).first()
        
        if not supplier:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Supplier not found", "code": 404}}), 404
            
        data = request.get_json()
        
        if "name" in data and not data["name"].strip():
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Supplier name cannot be empty", "code": 400}}), 400
            
        updateable_fields = ["name", "contact_person", "email", "phone", "address", "tax_id"]
        for field in updateable_fields:
            if field in data:
                setattr(supplier, field, data[field].strip() if isinstance(data[field], str) else data[field])
                
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Supplier updated successfully",
                "code": 200,
                "data": {"supplier": supplier.to_dict()}
            }
        }), 200

    except Exception as e:
        logger.error(f"Update supplier error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_suppliers_bp.route("/<supplier_id>", methods=["DELETE"])
@staff_required(roles=ALLOWED_ROLES)
def deactivate_supplier(supplier_id: str):
    """Soft delete a supplier."""
    try:
        tenant = g.current_tenant
        if not validate_uuid(supplier_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid supplier ID", "code": 400}}), 400
            
        supplier = Supplier.query.filter_by(
            id=supplier_id,
            tenant_id=tenant.id
        ).first()
        
        if not supplier:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Supplier not found", "code": 404}}), 404
            
        supplier.is_active = False
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Supplier deactivated successfully",
                "code": 200
            }
        }), 200

    except Exception as e:
        logger.error(f"Deactivate supplier error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
