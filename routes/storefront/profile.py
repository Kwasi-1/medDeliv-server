"""
Storefront Customer Profile Routes
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
import logging

from helpers.extensions.database import db
from security.auth import customer_required, PasswordSecurity, InputSanitizer
from models.customers import Customer

logger = logging.getLogger(__name__)

storefront_profile_bp = Blueprint('storefront_profile', __name__, url_prefix='/api/v1/storefront/profile')


@storefront_profile_bp.route('/me', methods=['GET'])
@customer_required
def get_profile():
    """Get current customer's profile"""
    try:
        customer = g.current_customer
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "customer": customer.to_dict()
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get profile error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@storefront_profile_bp.route('/me', methods=['PATCH'])
@customer_required
def update_profile():
    """Update current customer's profile"""
    try:
        customer = g.current_customer
        data = request.get_json()
        
        allowed_fields = ['first_name', 'last_name']
        
        for field in allowed_fields:
            if field in data and data[field] is not None:
                setattr(customer, field, InputSanitizer.sanitize_string(data[field]))
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Profile updated successfully",
                "code": 200,
                "data": {
                    "customer": customer.to_dict()
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Update profile error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@storefront_profile_bp.route('/me/password', methods=['PUT'])
@customer_required
def change_password():
    """Change customer password"""
    try:
        customer = g.current_customer
        data = request.get_json()
        
        current_password = data.get('currentPassword')
        new_password = data.get('newPassword')
        
        if not current_password or not new_password:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Current password and new password are required",
                    "code": 400
                }
            }), 400
        
        if not PasswordSecurity.verify_password(current_password, customer.hPassword):
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Current password is incorrect",
                    "code": 401
                }
            }), 401
        
        is_valid, error_msg = PasswordSecurity.validate_password(new_password)
        if not is_valid:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": error_msg,
                    "code": 400
                }
            }), 400
        
        customer.hPassword = PasswordSecurity.hash_password(new_password)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Password changed successfully",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Change password error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
