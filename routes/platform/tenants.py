"""
Platform Tenant Management Routes
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
import logging
import uuid
import hashlib
import secrets

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import validate_uuid, get_pagination_from_request, validate_email
from security.auth import platform_admin_required, InputSanitizer
from models.tenants import Tenant
from models.staff import StaffUser
from security.auth import PasswordSecurity

logger = logging.getLogger(__name__)

platform_tenants_bp = Blueprint('platform_tenants', __name__, url_prefix='/api/v1/platform/tenants')


@platform_tenants_bp.route('', methods=['GET'])
@platform_admin_required()
def get_tenants():
    """List all tenants"""
    try:
        pagination = get_pagination_from_request()
        query = Tenant.query.order_by(Tenant.date_created.desc())
        
        status = request.args.get('status')
        if status == 'active':
            query = query.filter(Tenant.is_active.is_(True))
        elif status == 'inactive':
            query = query.filter(Tenant.is_active.is_(False))
            
        search = request.args.get('search')
        if search:
            search = InputSanitizer.sanitize_string(search)
            query = query.filter(Tenant.business_name.ilike(f'%{search}%'))
            
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "tenants": [t.to_dict() for t in result["items"]],
                    "pagination": result["pagination"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get tenants error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@platform_tenants_bp.route('', methods=['POST'])
@platform_admin_required(roles=['super_admin', 'manager'])
def create_tenant():
    """Create a new tenant and their first staff owner"""
    try:
        data = request.get_json()
        
        business_name = InputSanitizer.sanitize_string(data.get('businessName', ''))
        email = InputSanitizer.sanitize_email(data.get('email', ''))
        
        # Staff Owner info
        owner_first_name = InputSanitizer.sanitize_string(data.get('ownerFirstName', ''))
        owner_last_name = InputSanitizer.sanitize_string(data.get('ownerLastName', ''))
        owner_email = InputSanitizer.sanitize_email(data.get('ownerEmail', email))
        owner_password = data.get('ownerPassword')
        
        if not business_name or not email or not owner_email or not owner_password:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Missing required fields", "code": 400}}), 400
            
        if not validate_email(email) or not validate_email(owner_email):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid email format", "code": 400}}), 400
            
        # Check uniqueness
        if Tenant.query.filter_by(email=email).first() or Tenant.query.filter_by(business_name=business_name).first():
            return jsonify({"error": {"status": "CONFLICT", "message": "Tenant with this email or name already exists", "code": 409}}), 409
            
        # Generate initial API key
        raw_api_key = f"mdeliv_live_{secrets.token_hex(24)}"
        api_key_hash = hashlib.sha256(raw_api_key.encode("utf-8")).hexdigest()
        
        # Create Tenant
        tenant = Tenant(
            business_name=business_name,
            email=email,
            phoneNumber=data.get('phoneNumber'),
            api_key_hash=api_key_hash,
            is_active=True
        )
        
        db.session.add(tenant)
        db.session.flush() # Get tenant.id
        
        # Create Staff Owner
        is_valid, error_msg = PasswordSecurity.validate_password(owner_password)
        if not is_valid:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": error_msg, "code": 400}}), 400
            
        staff = StaffUser(
            tenant_id=tenant.id,
            email=owner_email,
            hPassword=PasswordSecurity.hash_password(owner_password),
            first_name=owner_first_name,
            last_name=owner_last_name,
            role='owner',
            is_active=True
        )
        db.session.add(staff)
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Tenant created successfully",
                "code": 201,
                "data": {
                    "tenant": tenant.to_dict(),
                    "apiKey": raw_api_key, # ONLY SHOWN ONCE
                    "owner": staff.to_dict()
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Create tenant error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@platform_tenants_bp.route('/<tenant_id>/api-key', methods=['POST'])
@platform_admin_required(roles=['super_admin'])
def rotate_api_key(tenant_id: str):
    """Issue a new API key for a tenant (invalidates old one)"""
    try:
        if not validate_uuid(tenant_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid tenant ID", "code": 400}}), 400
            
        tenant = Tenant.query.get(tenant_id)
        if not tenant:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Tenant not found", "code": 404}}), 404
            
        raw_api_key = f"mdeliv_live_{secrets.token_hex(24)}"
        tenant.api_key_hash = hashlib.sha256(raw_api_key.encode("utf-8")).hexdigest()
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "API key rotated successfully",
                "code": 200,
                "data": {
                    "apiKey": raw_api_key # ONLY SHOWN ONCE
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Rotate API key error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@platform_tenants_bp.route('/<tenant_id>/status', methods=['PATCH'])
@platform_admin_required(roles=['super_admin', 'manager'])
def update_tenant_status(tenant_id: str):
    """Deactivate or activate a tenant"""
    try:
        if not validate_uuid(tenant_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid tenant ID", "code": 400}}), 400
            
        data = request.get_json()
        is_active = data.get('isActive')
        
        if is_active is None:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "isActive is required", "code": 400}}), 400
            
        tenant = Tenant.query.get(tenant_id)
        if not tenant:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Tenant not found", "code": 404}}), 404
            
        tenant.is_active = bool(is_active)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": f"Tenant {'activated' if tenant.is_active else 'deactivated'} successfully",
                "code": 200,
                "data": {
                    "tenant": tenant.to_dict()
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Update tenant status error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
