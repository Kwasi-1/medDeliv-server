"""
routes/tenant/staff.py
Tenant staff management (owners/managers managing cashiers and other staff).
Auth: staff_required(roles=['owner', 'manager'])
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
import logging

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import validate_uuid, get_pagination_from_request
from security.auth import staff_required, PasswordSecurity

from models.staff import StaffUser, StaffRole

logger = logging.getLogger(__name__)

tenant_staff_bp = Blueprint("tenant_staff", __name__, url_prefix="/api/v1/tenant/staff")

# Only owners and managers can manage staff
ALLOWED_ROLES = ["owner", "manager"]


@tenant_staff_bp.route("", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
def get_staff_members():
    """List all staff for the tenant."""
    try:
        tenant = g.current_tenant
        pagination = get_pagination_from_request()
        
        query = StaffUser.query.filter_by(tenant_id=tenant.id).order_by(StaffUser.date_created.desc())
        
        # Managers shouldn't see owners
        if g.current_staff.role == StaffRole.MANAGER:
            query = query.filter(StaffUser.role != StaffRole.OWNER)
            
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "staff": [s.to_dict() for s in result["items"]],
                    "pagination": result["pagination"]
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Get staff error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_staff_bp.route("", methods=["POST"])
@staff_required(roles=ALLOWED_ROLES)
def create_staff():
    """Create a new staff member."""
    try:
        tenant = g.current_tenant
        data = request.get_json()
        
        email = data.get("email", "").strip().lower()
        if not email:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Email is required", "code": 400}}), 400
            
        if StaffUser.query.filter_by(email=email).first():
            return jsonify({"error": {"status": "CONFLICT", "message": "Email already registered", "code": 409}}), 409
            
        role_str = data.get("role", "cashier").lower()
        try:
            role = StaffRole(role_str)
        except ValueError:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid role", "code": 400}}), 400
            
        if role == StaffRole.OWNER and g.current_staff.role != StaffRole.OWNER:
            return jsonify({"error": {"status": "FORBIDDEN", "message": "Only owners can create other owners", "code": 403}}), 403
            
        password = data.get("password")
        if not password:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Password is required", "code": 400}}), 400
            
        staff = StaffUser(
            tenant_id=tenant.id,
            email=email,
            hPassword=PasswordSecurity.hash_password(password),
            first_name=data.get("first_name", "").strip(),
            last_name=data.get("last_name", "").strip(),
            role=role,
            is_active=True
        )
        
        db.session.add(staff)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Staff member created successfully",
                "code": 201,
                "data": {"staff": staff.to_dict()}
            }
        }), 201

    except Exception as e:
        logger.error(f"Create staff error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_staff_bp.route("/<staff_id>/role", methods=["PUT"])
@staff_required(roles=ALLOWED_ROLES)
def update_staff_role(staff_id: str):
    """Update staff member role."""
    try:
        tenant = g.current_tenant
        if not validate_uuid(staff_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid staff ID", "code": 400}}), 400
            
        staff = StaffUser.query.filter_by(id=staff_id, tenant_id=tenant.id).first()
        if not staff:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Staff not found", "code": 404}}), 404
            
        if staff.role == StaffRole.OWNER and g.current_staff.role != StaffRole.OWNER:
            return jsonify({"error": {"status": "FORBIDDEN", "message": "Cannot modify owner role", "code": 403}}), 403
            
        data = request.get_json()
        role_str = data.get("role", "").lower()
        try:
            new_role = StaffRole(role_str)
        except ValueError:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid role", "code": 400}}), 400
            
        if new_role == StaffRole.OWNER and g.current_staff.role != StaffRole.OWNER:
            return jsonify({"error": {"status": "FORBIDDEN", "message": "Only owners can promote to owner", "code": 403}}), 403
            
        staff.role = new_role
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Role updated successfully",
                "code": 200,
                "data": {"staff": staff.to_dict()}
            }
        }), 200

    except Exception as e:
        logger.error(f"Update staff role error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_staff_bp.route("/<staff_id>", methods=["DELETE"])
@staff_required(roles=ALLOWED_ROLES)
def deactivate_staff(staff_id: str):
    """Deactivate a staff member."""
    try:
        tenant = g.current_tenant
        if not validate_uuid(staff_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid staff ID", "code": 400}}), 400
            
        staff = StaffUser.query.filter_by(id=staff_id, tenant_id=tenant.id).first()
        if not staff:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Staff not found", "code": 404}}), 404
            
        if staff.id == g.current_staff.id:
            return jsonify({"error": {"status": "BAD_REQUEST", "message": "Cannot deactivate yourself", "code": 400}}), 400
            
        if staff.role == StaffRole.OWNER and g.current_staff.role != StaffRole.OWNER:
            return jsonify({"error": {"status": "FORBIDDEN", "message": "Cannot deactivate an owner", "code": 403}}), 403
            
        staff.is_active = False
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Staff deactivated successfully",
                "code": 200
            }
        }), 200

    except Exception as e:
        logger.error(f"Deactivate staff error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_staff_bp.route("/<staff_id>/set-pin", methods=["POST"])
@staff_required(roles=ALLOWED_ROLES)
def set_staff_pin(staff_id: str):
    """Set a 4-digit PIN for quick POS access."""
    try:
        tenant = g.current_tenant
        if not validate_uuid(staff_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid staff ID", "code": 400}}), 400
            
        staff = StaffUser.query.filter_by(id=staff_id, tenant_id=tenant.id).first()
        if not staff:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Staff not found", "code": 404}}), 404
            
        if staff.role == StaffRole.OWNER and g.current_staff.role != StaffRole.OWNER and staff.id != g.current_staff.id:
            return jsonify({"error": {"status": "FORBIDDEN", "message": "Cannot modify owner PIN", "code": 403}}), 403
            
        data = request.get_json()
        pin = str(data.get("pin", "")).strip()
        
        if not pin.isdigit() or len(pin) != 4:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "PIN must be exactly 4 digits", "code": 400}}), 400
            
        staff.pos_pin_hash = PasswordSecurity.hash_password(pin)
        staff.last_pin_change = datetime.utcnow()
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "PIN set successfully",
                "code": 200
            }
        }), 200

    except Exception as e:
        logger.error(f"Set PIN error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
