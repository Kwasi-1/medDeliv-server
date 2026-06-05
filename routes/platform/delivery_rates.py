"""
Platform Admin Delivery Rates Management Routes
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
import logging
from decimal import Decimal

from security.auth import platform_admin_required
from helpers.extensions.database import db
from helpers.custom.utils import validate_uuid
from models.campus import DeliveryRate, University

logger = logging.getLogger(__name__)

platform_delivery_rates_bp = Blueprint('platform_delivery_rates', __name__, url_prefix='/api/v1/platform/delivery-rates')


@platform_delivery_rates_bp.route('', methods=['GET'])
@platform_admin_required()
def get_rates():
    """
    List all delivery rates (both active and inactive).
    """
    try:
        rates = DeliveryRate.query.order_by(DeliveryRate.date_created.desc()).all()
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "delivery_rates": [r.to_dict() for r in rates]
                }
            }
        }), 200
    except Exception as e:
        logger.error(f"Get platform delivery rates error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching delivery rates",
                "code": 500
            }
        }), 500


@platform_delivery_rates_bp.route('', methods=['POST'])
@platform_admin_required()
def create_rate():
    """
    Create a new delivery rate.
    """
    try:
        data = request.get_json() or {}

        label = data.get("label", "").strip()
        university_id = data.get("university_id")
        fee_raw = data.get("fee")
        is_active = bool(data.get("is_active", True))

        # Validation
        if not label:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Label is required",
                    "code": 400
                }
            }), 400

        if fee_raw is None:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Fee is required",
                    "code": 400
                }
            }), 400

        try:
            fee = Decimal(str(fee_raw))
            if fee < 0:
                raise ValueError()
        except (ValueError, TypeError):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Fee must be a valid positive number",
                    "code": 400
                }
            }), 400

        if university_id:
            if not validate_uuid(university_id):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Invalid university ID format",
                        "code": 400
                    }
                }), 400
            uni = University.query.filter_by(id=university_id).first()
            if not uni:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "University not found",
                        "code": 400
                    }
                }), 400

            # Check uniqueness
            existing = DeliveryRate.query.filter_by(university_id=university_id).first()
            if existing:
                return jsonify({
                    "error": {
                        "status": "CONFLICT",
                        "message": f"A delivery rate for university '{uni.name}' already exists",
                        "code": 409
                    }
                }), 409
        else:
            # Check uniqueness of default off-campus rate
            existing = DeliveryRate.query.filter_by(university_id=None).first()
            if existing:
                return jsonify({
                    "error": {
                        "status": "CONFLICT",
                        "message": "A default off-campus delivery rate already exists",
                        "code": 409
                    }
                }), 409

        rate = DeliveryRate(
            university_id=university_id,
            label=label,
            fee=fee,
            is_active=is_active
        )

        db.session.add(rate)
        db.session.commit()

        return jsonify({
            "success": {
                "status": "Created",
                "code": 201,
                "data": {
                    "delivery_rate": rate.to_dict()
                }
            }
        }), 201

    except Exception as e:
        logger.error(f"Create platform delivery rate error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while creating delivery rate",
                "code": 500
            }
        }), 500


@platform_delivery_rates_bp.route('/<rate_id>', methods=['PUT'])
@platform_admin_required()
def update_rate(rate_id: str):
    """
    Update a delivery rate.
    """
    try:
        data = request.get_json() or {}

        if not validate_uuid(rate_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid rate ID format",
                    "code": 400
                }
            }), 400

        rate = DeliveryRate.query.filter_by(id=rate_id).first()
        if not rate:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Delivery rate not found",
                    "code": 404
                }
            }), 404

        if "label" in data:
            label = data["label"].strip()
            if not label:
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Label cannot be empty", "code": 400}}), 400
            rate.label = label

        if "fee" in data:
            try:
                fee = Decimal(str(data["fee"]))
                if fee < 0:
                    raise ValueError()
                rate.fee = fee
            except (ValueError, TypeError):
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Fee must be a valid positive number", "code": 400}}), 400

        if "is_active" in data:
            rate.is_active = bool(data["is_active"])

        if "university_id" in data:
            university_id = data["university_id"]
            if university_id:
                if not validate_uuid(university_id):
                    return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid university ID format", "code": 400}}), 400
                uni = University.query.filter_by(id=university_id).first()
                if not uni:
                    return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "University not found", "code": 400}}), 400

                # Check uniqueness (excluding current rate)
                existing = DeliveryRate.query.filter(
                    DeliveryRate.university_id == university_id,
                    DeliveryRate.id != rate.id
                ).first()
                if existing:
                    return jsonify({"error": {"status": "CONFLICT", "message": f"A delivery rate for university '{uni.name}' already exists", "code": 409}}), 409
                rate.university_id = university_id
            else:
                existing = DeliveryRate.query.filter(
                    DeliveryRate.university_id == None,
                    DeliveryRate.id != rate.id
                ).first()
                if existing:
                    return jsonify({"error": {"status": "CONFLICT", "message": "A default off-campus delivery rate already exists", "code": 409}}), 409
                rate.university_id = None

        db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Delivery rate updated successfully",
                "code": 200,
                "data": {
                    "delivery_rate": rate.to_dict()
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Update platform delivery rate error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while updating delivery rate",
                "code": 500
            }
        }), 500


@platform_delivery_rates_bp.route('/<rate_id>', methods=['DELETE'])
@platform_admin_required()
def delete_rate(rate_id: str):
    """
    Soft delete a delivery rate by setting is_active=False.
    """
    try:
        if not validate_uuid(rate_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid rate ID format",
                    "code": 400
                }
            }), 400

        rate = DeliveryRate.query.filter_by(id=rate_id).first()
        if not rate:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Delivery rate not found",
                    "code": 404
                }
            }), 404

        # Soft delete
        rate.is_active = False
        db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Delivery rate soft-deleted successfully",
                "code": 200
            }
        }), 200

    except Exception as e:
        logger.error(f"Delete platform delivery rate error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while deleting delivery rate",
                "code": 500
            }
        }), 500
