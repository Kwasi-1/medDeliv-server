"""
Storefront Customer Delivery Addresses CRUD Routes
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
import logging

from security.auth import marketplace_customer_required
from helpers.extensions.database import db
from helpers.custom.utils import validate_uuid
from models.campus import DeliveryAddress, University, Hall

logger = logging.getLogger(__name__)

storefront_addresses_bp = Blueprint('storefront_addresses', __name__, url_prefix='/api/v1/storefront/addresses')


@storefront_addresses_bp.route('', methods=['GET'])
@marketplace_customer_required
def get_addresses():
    """
    List all delivery addresses for the authenticated customer.
    """
    try:
        customer = g.current_marketplace_customer
        addresses = DeliveryAddress.query.filter_by(
            customer_id=customer.id
        ).order_by(DeliveryAddress.is_default.desc(), DeliveryAddress.date_created.desc()).all()

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "addresses": [addr.to_dict() for addr in addresses]
                }
            }
        }), 200
    except Exception as e:
        logger.error(f"Get customer addresses error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching addresses",
                "code": 500
            }
        }), 500


@storefront_addresses_bp.route('', methods=['POST'])
@marketplace_customer_required
def create_address():
    """
    Create a new delivery address for the authenticated customer.
    """
    try:
        customer = g.current_marketplace_customer
        data = request.get_json() or {}

        label = data.get("label", "Home").strip()
        university_id = data.get("university_id")
        hall_id = data.get("hall_id")
        room_number = data.get("room_number")
        street_address = data.get("street_address")
        is_default = bool(data.get("is_default", False))

        # Validation
        if not label:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Address label is required",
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
            uni = University.query.filter_by(id=university_id, is_active=True).first()
            if not uni:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "University not found or inactive",
                        "code": 400
                    }
                }), 400

        if hall_id:
            if not validate_uuid(hall_id):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Invalid hall ID format",
                        "code": 400
                    }
                }), 400
            hall = Hall.query.filter_by(id=hall_id, is_active=True).first()
            if not hall:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Hall not found or inactive",
                        "code": 400
                    }
                }), 400

        # Business Rules
        existing_count = DeliveryAddress.query.filter_by(customer_id=customer.id).count()
        if existing_count == 0:
            is_default = True

        if is_default:
            # Set all other addresses to false
            DeliveryAddress.query.filter_by(customer_id=customer.id).update({"is_default": False})

        address = DeliveryAddress(
            customer_id=customer.id,
            label=label,
            university_id=university_id,
            hall_id=hall_id,
            room_number=room_number,
            street_address=street_address,
            is_default=is_default
        )

        db.session.add(address)
        db.session.commit()

        return jsonify({
            "success": {
                "status": "Created",
                "code": 201,
                "data": {
                    "address": address.to_dict()
                }
            }
        }), 201

    except Exception as e:
        logger.error(f"Create customer address error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while creating address",
                "code": 500
            }
        }), 500


@storefront_addresses_bp.route('/<address_id>', methods=['GET'])
@marketplace_customer_required
def get_address(address_id: str):
    """
    Get details of a single delivery address.
    """
    try:
        customer = g.current_marketplace_customer

        if not validate_uuid(address_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid address ID format",
                    "code": 400
                }
            }), 400

        address = DeliveryAddress.query.filter_by(
            id=address_id,
            customer_id=customer.id
        ).first()

        if not address:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Address not found",
                    "code": 404
                }
            }), 404

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "address": address.to_dict()
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Get customer address detail error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching address details",
                "code": 500
            }
        }), 500


@storefront_addresses_bp.route('/<address_id>', methods=['PUT'])
@marketplace_customer_required
def update_address(address_id: str):
    """
    Update a delivery address.
    """
    try:
        customer = g.current_marketplace_customer
        data = request.get_json() or {}

        if not validate_uuid(address_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid address ID format",
                    "code": 400
                }
            }), 400

        address = DeliveryAddress.query.filter_by(
            id=address_id,
            customer_id=customer.id
        ).first()

        if not address:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Address not found",
                    "code": 404
                }
            }), 404

        # Validate updates if provided
        if "university_id" in data and data["university_id"]:
            if not validate_uuid(data["university_id"]):
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid university ID format", "code": 400}}), 400
            uni = University.query.filter_by(id=data["university_id"], is_active=True).first()
            if not uni:
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "University not found or inactive", "code": 400}}), 400
            address.university_id = data["university_id"]
        elif "university_id" in data:
            address.university_id = None

        if "hall_id" in data and data["hall_id"]:
            if not validate_uuid(data["hall_id"]):
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid hall ID format", "code": 400}}), 400
            hall = Hall.query.filter_by(id=data["hall_id"], is_active=True).first()
            if not hall:
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Hall not found or inactive", "code": 400}}), 400
            address.hall_id = data["hall_id"]
        elif "hall_id" in data:
            address.hall_id = None

        if "label" in data:
            label = data["label"].strip()
            if not label:
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Address label cannot be empty", "code": 400}}), 400
            address.label = label

        if "room_number" in data:
            address.room_number = data["room_number"]

        if "street_address" in data:
            address.street_address = data["street_address"]

        # Default rules
        if "is_default" in data:
            is_default = bool(data["is_default"])
            if is_default:
                DeliveryAddress.query.filter_by(customer_id=customer.id).update({"is_default": False})
                address.is_default = True
            else:
                # If trying to set default to False, check if it's the only address
                existing_count = DeliveryAddress.query.filter_by(customer_id=customer.id).count()
                if existing_count <= 1:
                    address.is_default = True
                else:
                    address.is_default = False

        db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Address updated successfully",
                "code": 200,
                "data": {
                    "address": address.to_dict()
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Update customer address error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while updating address",
                "code": 500
            }
        }), 500


@storefront_addresses_bp.route('/<address_id>', methods=['DELETE'])
@marketplace_customer_required
def delete_address(address_id: str):
    """
    Delete a delivery address.
    """
    try:
        customer = g.current_marketplace_customer

        if not validate_uuid(address_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid address ID format",
                    "code": 400
                }
            }), 400

        address = DeliveryAddress.query.filter_by(
            id=address_id,
            customer_id=customer.id
        ).first()

        if not address:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Address not found",
                    "code": 404
                }
            }), 404

        was_default = address.is_default
        db.session.delete(address)
        db.session.commit()

        # If we deleted the default address, set another address as default
        if was_default:
            another = DeliveryAddress.query.filter_by(
                customer_id=customer.id
            ).order_by(DeliveryAddress.date_created.desc()).first()
            if another:
                another.is_default = True
                db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Address deleted successfully",
                "code": 200
            }
        }), 200

    except Exception as e:
        logger.error(f"Delete customer address error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while deleting address",
                "code": 500
            }
        }), 500
