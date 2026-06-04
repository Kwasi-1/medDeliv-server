"""
routes/pos/shifts.py
POS Shift and cash drawer management.
Auth: staff_required(roles=['cashier', 'manager', 'owner']), pos_module_required
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
from sqlalchemy import func
import logging

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import validate_uuid, get_pagination_from_request
from security.auth import staff_required, pos_module_required

from models.pos import Shift, ShiftStatus, POSTransaction, POSPaymentMethod

logger = logging.getLogger(__name__)

pos_shifts_bp = Blueprint("pos_shifts", __name__, url_prefix="/api/v1/pos/shifts")

ALLOWED_ROLES = ["cashier", "manager", "owner"]


@pos_shifts_bp.route("/current", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
@pos_module_required
def get_current_shift():
    """Get the currently open shift for the logged-in cashier."""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        shift = Shift.query.filter_by(
            tenant_id=tenant.id,
            cashier_id=staff.id,
            status=ShiftStatus.OPEN
        ).first()
        
        if not shift:
            return jsonify({
                "success": {
                    "status": "OK",
                    "code": 200,
                    "data": {"shift": None}
                }
            }), 200
            
        # Calculate current expected cash
        cash_sales = db.session.query(func.sum(POSTransaction.amount_tendered - POSTransaction.change_given)).filter(
            POSTransaction.shift_id == shift.id,
            POSTransaction.payment_method == POSPaymentMethod.CASH
        ).scalar() or 0.0
        
        expected_cash = float(shift.opening_float) + float(cash_sales)
        
        shift_data = shift.to_dict()
        shift_data["current_expected_cash"] = expected_cash
            
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {"shift": shift_data}
            }
        }), 200

    except Exception as e:
        logger.error(f"Get current shift error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@pos_shifts_bp.route("/open", methods=["POST"])
@staff_required(roles=ALLOWED_ROLES)
@pos_module_required
def open_shift():
    """Open a new shift with an opening float."""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        # Check if already open
        existing_shift = Shift.query.filter_by(
            tenant_id=tenant.id,
            cashier_id=staff.id,
            status=ShiftStatus.OPEN
        ).first()
        
        if existing_shift:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "You already have an open shift. Please close it first.",
                    "code": 409
                }
            }), 409
            
        data = request.get_json() or {}
        opening_float = data.get("opening_float", 0.0)
        
        shift = Shift(
            tenant_id=tenant.id,
            cashier_id=staff.id,
            status=ShiftStatus.OPEN,
            opening_float=opening_float,
            opened_at=datetime.utcnow()
        )
        
        db.session.add(shift)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Shift opened successfully",
                "code": 201,
                "data": {"shift": shift.to_dict()}
            }
        }), 201

    except Exception as e:
        logger.error(f"Open shift error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@pos_shifts_bp.route("/close", methods=["POST"])
@staff_required(roles=ALLOWED_ROLES)
@pos_module_required
def close_shift():
    """Close the current shift and calculate variance."""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        shift = Shift.query.filter_by(
            tenant_id=tenant.id,
            cashier_id=staff.id,
            status=ShiftStatus.OPEN
        ).first()
        
        if not shift:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "No open shift found",
                    "code": 404
                }
            }), 404
            
        data = request.get_json()
        if not data or "closing_count" not in data:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "closing_count is required", "code": 400}}), 400
            
        closing_count = float(data["closing_count"])
        
        # Calculate expected cash from POS transactions
        cash_sales = db.session.query(func.sum(POSTransaction.amount_tendered - POSTransaction.change_given)).filter(
            POSTransaction.shift_id == shift.id,
            POSTransaction.payment_method == POSPaymentMethod.CASH
        ).scalar() or 0.0
        
        expected_cash = float(shift.opening_float) + float(cash_sales)
        variance = closing_count - expected_cash
        
        shift.status = ShiftStatus.CLOSED
        shift.closed_at = datetime.utcnow()
        shift.closing_count = closing_count
        shift.expected_cash = expected_cash
        shift.variance = variance
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Shift closed successfully",
                "code": 200,
                "data": {"shift": shift.to_dict()}
            }
        }), 200

    except Exception as e:
        logger.error(f"Close shift error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@pos_shifts_bp.route("", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
@pos_module_required
def list_shifts():
    """List shift history."""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        pagination = get_pagination_from_request()
        
        query = Shift.query.filter_by(tenant_id=tenant.id)
        
        # If cashier, only see own shifts
        if staff.role.value == "cashier":
            query = query.filter_by(cashier_id=staff.id)
        else:
            cashier_id = request.args.get("cashier_id")
            if cashier_id and validate_uuid(cashier_id):
                query = query.filter_by(cashier_id=cashier_id)
                
        query = query.order_by(Shift.opened_at.desc())
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "shifts": [s.to_dict() for s in result["items"]],
                    "pagination": result["pagination"]
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"List shifts error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@pos_shifts_bp.route("/<shift_id>/report", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
@pos_module_required
def shift_report(shift_id: str):
    """Get detailed report for a specific shift."""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        if not validate_uuid(shift_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid shift ID", "code": 400}}), 400
            
        shift = Shift.query.filter_by(id=shift_id, tenant_id=tenant.id).first()
        
        if not shift:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Shift not found", "code": 404}}), 404
            
        if staff.role.value == "cashier" and shift.cashier_id != staff.id:
            return jsonify({"error": {"status": "FORBIDDEN", "message": "Access denied", "code": 403}}), 403
            
        # Get transaction breakdown
        transactions = db.session.query(
            POSTransaction.payment_method,
            func.count(POSTransaction.id).label("count"),
            func.sum(POSTransaction.amount_tendered - POSTransaction.change_given).label("total")
        ).filter(POSTransaction.shift_id == shift.id).group_by(POSTransaction.payment_method).all()
        
        breakdown = {pm.value: {"count": 0, "total": 0.0} for pm in POSPaymentMethod}
        for pm, count, total in transactions:
            breakdown[pm.value] = {"count": count, "total": float(total or 0)}
            
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "shift": shift.to_dict(),
                    "payment_breakdown": breakdown
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Shift report error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
