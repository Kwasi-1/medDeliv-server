"""
Public Campus and Delivery Rates Lookup Routes
"""
from __future__ import annotations
from flask import Blueprint, jsonify, request
import logging

from helpers.custom.utils import validate_uuid
from models.campus import University, Hall, DeliveryRate

logger = logging.getLogger(__name__)

public_campus_bp = Blueprint('public_campus', __name__, url_prefix='/api/v1/public')


@public_campus_bp.route('/universities', methods=['GET'])
def get_universities():
    """
    List all active universities.
    """
    try:
        universities = University.query.filter_by(is_active=True).order_by(University.name.asc()).all()
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "universities": [u.to_dict() for u in universities]
                }
            }
        }), 200
    except Exception as e:
        logger.error(f"Get universities error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching universities",
                "code": 500
            }
        }), 500


@public_campus_bp.route('/universities/<university_id>/halls', methods=['GET'])
def get_halls(university_id: str):
    """
    List active halls for a university.
    """
    try:
        if not validate_uuid(university_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid university ID format",
                    "code": 400
                }
            }), 400

        university = University.query.filter_by(id=university_id, is_active=True).first()
        if not university:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "University not found or inactive",
                    "code": 404
                }
            }), 404

        halls = Hall.query.filter_by(
            university_id=university_id,
            is_active=True
        ).order_by(Hall.name.asc()).all()

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "halls": [h.to_dict() for h in halls]
                }
            }
        }), 200
    except Exception as e:
        logger.error(f"Get halls error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching halls",
                "code": 500
            }
        }), 500


@public_campus_bp.route('/delivery-rates', methods=['GET'])
def get_delivery_rates():
    """
    List all active DeliveryRates.
    """
    try:
        rates = DeliveryRate.query.filter_by(is_active=True).all()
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
        logger.error(f"Get delivery rates error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching delivery rates",
                "code": 500
            }
        }), 500
