"""
routes/auth/staff.py
Staff authentication — login, register, refresh token.
Auth: None (public)
Migrated from: routes/public/auth.py (Campuzon)
"""
from datetime import datetime
from flask import Blueprint, request, jsonify

from helpers.extensions.database import db
from security.auth import TokenManager, PasswordSecurity
from models.staff import StaffUser, StaffRole
from models.tenants import Tenant

staff_auth_bp = Blueprint("staff_auth", __name__, url_prefix="/api/v1/auth/staff")


@staff_auth_bp.route("/register", methods=["POST"])
def register():
    """Register a new staff user (usually the first owner of a tenant)."""
    data = request.get_json()
    if not data:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "No input data provided", "code": 400}}), 400

    tenant_id = data.get("tenant_id")
    email = data.get("email", "").strip().lower()
    password = data.get("password")
    first_name = data.get("first_name", "").strip()
    last_name = data.get("last_name", "").strip()
    role_str = data.get("role", "cashier").lower()

    if not all([tenant_id, email, password, first_name, last_name]):
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "Missing required fields", "code": 400}}), 400

    # Validate role
    try:
        role = StaffRole(role_str)
    except ValueError:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": f"Invalid role. Must be one of: {[r.value for r in StaffRole]}", "code": 400}}), 400

    # Validate tenant exists
    tenant = Tenant.query.get(tenant_id)
    if not tenant or not tenant.is_active:
        return jsonify({"error": {"status": "NOT_FOUND", "message": "Tenant not found or inactive", "code": 404}}), 404

    # Check if email is already taken in this tenant
    existing = StaffUser.query.filter_by(tenant_id=tenant_id, email=email).first()
    if existing:
        return jsonify({"error": {"status": "CONFLICT", "message": "Email already registered for this tenant", "code": 409}}), 409

    # Validate password strength
    is_valid, error_msg = PasswordSecurity.validate_password(password)
    if not is_valid:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": error_msg, "code": 400}}), 400

    # Create staff user
    staff = StaffUser(
        tenant_id=tenant_id,
        email=email,
        hPassword=PasswordSecurity.hash_password(password),
        first_name=first_name,
        last_name=last_name,
        role=role
    )
    staff.save()

    return jsonify({
        "message": "Staff registered successfully",
        "staff": staff.to_dict()
    }), 201


@staff_auth_bp.route("/login", methods=["POST"])
def login():
    """Staff login"""
    data = request.get_json()
    if not data:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "No input data provided", "code": 400}}), 400

    email = data.get("email", "").strip().lower()
    password = data.get("password")

    if not email or not password:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "Email and password are required", "code": 400}}), 400

    # NOTE: Since email is unique per tenant, a staff member working across multiple tenants 
    # might theoretically have multiple accounts. For simplicity, we assume staff log in via a portal 
    # and we fetch the first matching active account. If a tenant ID is provided, we use it.
    tenant_id = data.get("tenant_id")
    
    query = StaffUser.query.filter_by(email=email, is_active=True)
    if tenant_id:
        query = query.filter_by(tenant_id=tenant_id)
        
    staff = query.first()

    if not staff or not PasswordSecurity.verify_password(password, staff.hPassword):
        return jsonify({"error": {"status": "UNAUTHORIZED", "message": "Invalid email or password", "code": 401}}), 401

    if not staff.tenant.is_active:
        return jsonify({"error": {"status": "FORBIDDEN", "message": "Tenant account is inactive", "code": 403}}), 403

    # Update last login
    staff.update(last_login=datetime.utcnow())

    # Generate tokens
    access_token = TokenManager.generate_staff_token(
        staff_user_id=str(staff.id),
        tenant_id=str(staff.tenant_id),
        role=staff.role.value
    )
    refresh_token = TokenManager.generate_staff_refresh_token(
        staff_user_id=str(staff.id),
        tenant_id=str(staff.tenant_id)
    )

    return jsonify({
        "message": "Login successful",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "staff": staff.to_dict()
    }), 200


@staff_auth_bp.route("/pin-login", methods=["POST"])
def pin_login():
    """Cashier PIN login. Requires email and 4-digit PIN."""
    data = request.get_json()
    if not data:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "No input data provided", "code": 400}}), 400

    email = data.get("email", "").strip().lower()
    pin = data.get("pin", "").strip()

    if not email or not pin:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "Email and PIN are required", "code": 400}}), 400

    tenant_id = data.get("tenant_id")
    
    query = StaffUser.query.filter_by(email=email, is_active=True)
    if tenant_id:
        query = query.filter_by(tenant_id=tenant_id)
        
    staff = query.first()

    if not staff or not staff.pos_pin_hash or not PasswordSecurity.verify_password(pin, staff.pos_pin_hash):
        return jsonify({"error": {"status": "UNAUTHORIZED", "message": "Invalid email or PIN", "code": 401}}), 401

    if not staff.tenant.is_active:
        return jsonify({"error": {"status": "FORBIDDEN", "message": "Tenant account is inactive", "code": 403}}), 403

    # Generate tokens
    access_token = TokenManager.generate_staff_token(
        staff_user_id=str(staff.id),
        tenant_id=str(staff.tenant_id),
        role=staff.role.value
    )
    refresh_token = TokenManager.generate_staff_refresh_token(
        staff_user_id=str(staff.id),
        tenant_id=str(staff.tenant_id)
    )

    return jsonify({
        "message": "Login successful",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "staff": staff.to_dict()
    }), 200



@staff_auth_bp.route("/refresh", methods=["POST"])
def refresh():
    """Refresh staff access token using a refresh token."""
    data = request.get_json()
    if not data or "refresh_token" not in data:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "Refresh token is required", "code": 400}}), 400

    refresh_token = data["refresh_token"]
    payload = TokenManager.decode_token(refresh_token)

    if not payload or payload.get("type") != TokenManager.TOKEN_TYPE_REFRESH:
        return jsonify({"error": {"status": "UNAUTHORIZED", "message": "Invalid or expired refresh token", "code": 401}}), 401

    if payload.get("scope") != "staff":
        return jsonify({"error": {"status": "FORBIDDEN", "message": "Invalid token scope", "code": 403}}), 403

    staff_id = payload.get("sub")
    
    # Verify staff still exists and is active
    staff = StaffUser.query.get(staff_id)
    if not staff or not staff.is_active or not staff.tenant.is_active:
        return jsonify({"error": {"status": "UNAUTHORIZED", "message": "Account no longer active", "code": 401}}), 401

    # Generate new access token
    access_token = TokenManager.generate_staff_token(
        staff_user_id=str(staff.id),
        tenant_id=str(staff.tenant_id),
        role=staff.role.value
    )

    return jsonify({
        "message": "Token refreshed successfully",
        "access_token": access_token
    }), 200

