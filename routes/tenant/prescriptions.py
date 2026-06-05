"""
Tenant Staff Prescriptions Routes
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
import logging

from security.auth import staff_required
from helpers.extensions.database import db
from helpers.custom.utils import validate_uuid
from models.operations import Prescription, PrescriptionStatus, Order, OrderStatus

logger = logging.getLogger(__name__)

tenant_prescriptions_bp = Blueprint('tenant_prescriptions', __name__, url_prefix='/api/v1/tenant/prescriptions')


@tenant_prescriptions_bp.route('', methods=['GET'])
@staff_required()
def get_prescriptions():
    """
    List prescriptions for this tenant, filterable by status.
    """
    try:
        tenant = g.current_tenant
        page = request.args.get('page', 1, type=int)
        per_page = min(request.args.get('per_page', 20, type=int), 100)
        status = request.args.get('status')

        query = Prescription.query.filter_by(tenant_id=tenant.id)

        if status:
            try:
                query = query.filter_by(status=PrescriptionStatus(status.lower()))
            except ValueError:
                pass

        query = query.order_by(Prescription.date_created.desc())
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "prescriptions": [p.to_dict() for p in pagination.items],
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
        logger.error(f"Get tenant prescriptions error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching prescriptions",
                "code": 500
            }
        }), 500


@tenant_prescriptions_bp.route('/<prescription_id>', methods=['GET'])
@staff_required()
def get_prescription(prescription_id: str):
    """
    Detail view of a prescription.
    """
    try:
        tenant = g.current_tenant

        if not validate_uuid(prescription_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid prescription ID",
                    "code": 400
                }
            }), 400

        prescription = Prescription.query.filter_by(
            id=prescription_id,
            tenant_id=tenant.id
        ).first()

        if not prescription:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Prescription not found",
                    "code": 404
                }
            }), 404

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "prescription": prescription.to_dict()
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Get tenant prescription details error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching prescription details",
                "code": 500
            }
        }), 500


@tenant_prescriptions_bp.route('/<prescription_id>/approve', methods=['POST'])
@staff_required()
def approve_prescription(prescription_id: str):
    """
    Approve prescription: set status=approved, reviewed_by=g.current_staff.id, date_reviewed=now().
    Also update the linked order's status from pending_rx to confirmed if an order_id is set.
    """
    try:
        tenant = g.current_tenant
        staff = g.current_staff

        if not validate_uuid(prescription_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid prescription ID",
                    "code": 400
                }
            }), 400

        prescription = Prescription.query.filter_by(
            id=prescription_id,
            tenant_id=tenant.id
        ).first()

        if not prescription:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Prescription not found",
                    "code": 404
                }
            }), 404

        prescription.status = PrescriptionStatus.APPROVED
        prescription.reviewed_by = staff.id
        prescription.date_reviewed = datetime.utcnow()

        # Update linked order status from pending_rx to confirmed if order_id is set
        order_updated = False
        if prescription.order_id:
            order = Order.query.filter_by(
                id=prescription.order_id,
                tenant_id=tenant.id
            ).first()
            if order and order.status == OrderStatus.PENDING_RX:
                order.status = OrderStatus.CONFIRMED
                order_updated = True

        db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Prescription approved successfully",
                "code": 200,
                "data": {
                    "prescription": prescription.to_dict(),
                    "order_updated": order_updated
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Approve prescription error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while approving prescription",
                "code": 500
            }
        }), 500


@tenant_prescriptions_bp.route('/<prescription_id>/reject', methods=['POST'])
@staff_required()
def reject_prescription(prescription_id: str):
    """
    Reject prescription: accept body { notes }, set status=rejected, save notes.
    """
    try:
        tenant = g.current_tenant
        staff = g.current_staff
        data = request.get_json() or {}

        if not validate_uuid(prescription_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid prescription ID",
                    "code": 400
                }
            }), 400

        prescription = Prescription.query.filter_by(
            id=prescription_id,
            tenant_id=tenant.id
        ).first()

        if not prescription:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Prescription not found",
                    "code": 404
                }
            }), 404

        notes = data.get("notes") or data.get("review_notes", "")

        prescription.status = PrescriptionStatus.REJECTED
        prescription.reviewed_by = staff.id
        prescription.date_reviewed = datetime.utcnow()
        prescription.review_notes = notes

        db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Prescription rejected successfully",
                "code": 200,
                "data": {
                    "prescription": prescription.to_dict()
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Reject prescription error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while rejecting prescription",
                "code": 500
            }
        }), 500
