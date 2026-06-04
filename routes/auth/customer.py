"""
routes/auth/customer.py
Customer authentication — login, register, refresh token (per-tenant).
Auth: None (public) — identified by X-API-Key to scope to the right tenant
"""
from datetime import datetime
from flask import Blueprint, request, jsonify, g

from helpers.extensions.database import db
from security.auth import TokenManager, PasswordSecurity, storefront_api_key_required
from models.customers import Customer

customer_auth_bp = Blueprint("customer_auth", __name__, url_prefix="/api/v1/auth/customer")


@customer_auth_bp.route("/register", methods=["POST"])
@storefront_api_key_required
def register():
    """Register a new customer scoped to the tenant (identified via X-API-Key)."""
    data = request.get_json()
    if not data:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "No input data provided", "code": 400}}), 400

    tenant = g.current_tenant
    email = data.get("email", "").strip().lower()
    password = data.get("password")
    first_name = data.get("first_name", "").strip()
    last_name = data.get("last_name", "").strip()

    if not all([email, password, first_name, last_name]):
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "Missing required fields", "code": 400}}), 400

    # Check if email is already taken in this tenant
    existing = Customer.query.filter_by(tenant_id=tenant.id, email=email).first()
    if existing:
        return jsonify({"error": {"status": "CONFLICT", "message": "Email already registered in this store", "code": 409}}), 409

    # Validate password strength
    is_valid, error_msg = PasswordSecurity.validate_password(password)
    if not is_valid:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": error_msg, "code": 400}}), 400

    # Create customer
    customer = Customer(
        tenant_id=tenant.id,
        email=email,
        hPassword=PasswordSecurity.hash_password(password),
        first_name=first_name,
        last_name=last_name
    )
    customer.save()

    return jsonify({
        "message": "Customer registered successfully",
        "customer": customer.to_dict()
    }), 201


@customer_auth_bp.route("/login", methods=["POST"])
@storefront_api_key_required
def login():
    """Customer login scoped to the tenant (identified via X-API-Key)."""
    data = request.get_json()
    if not data:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "No input data provided", "code": 400}}), 400

    tenant = g.current_tenant
    email = data.get("email", "").strip().lower()
    password = data.get("password")

    if not email or not password:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "Email and password are required", "code": 400}}), 400

    customer = Customer.query.filter_by(tenant_id=tenant.id, email=email, is_active=True).first()

    if not customer or not PasswordSecurity.verify_password(password, customer.hPassword):
        return jsonify({"error": {"status": "UNAUTHORIZED", "message": "Invalid email or password", "code": 401}}), 401

    # Update last login
    customer.update(last_login=datetime.utcnow())

    # Generate tokens
    access_token = TokenManager.generate_customer_token(
        customer_id=str(customer.id),
        tenant_id=str(customer.tenant_id)
    )
    refresh_token = TokenManager.generate_customer_refresh_token(
        customer_id=str(customer.id),
        tenant_id=str(customer.tenant_id)
    )

    return jsonify({
        "message": "Login successful",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "customer": customer.to_dict()
    }), 200


@customer_auth_bp.route("/refresh", methods=["POST"])
def refresh():
    """Refresh customer access token using a refresh token."""
    data = request.get_json()
    if not data or "refresh_token" not in data:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "Refresh token is required", "code": 400}}), 400

    refresh_token = data["refresh_token"]
    payload = TokenManager.decode_token(refresh_token)

    if not payload or payload.get("type") != TokenManager.TOKEN_TYPE_REFRESH:
        return jsonify({"error": {"status": "UNAUTHORIZED", "message": "Invalid or expired refresh token", "code": 401}}), 401

    if payload.get("scope") != "customer":
        return jsonify({"error": {"status": "FORBIDDEN", "message": "Invalid token scope", "code": 403}}), 403

    customer_id = payload.get("sub")
    
    # Verify customer still exists and is active
    customer = Customer.query.get(customer_id)
    if not customer or not customer.is_active or not customer.tenant.is_active:
        return jsonify({"error": {"status": "UNAUTHORIZED", "message": "Account no longer active", "code": 401}}), 401

    # Generate new access token
    access_token = TokenManager.generate_customer_token(
        customer_id=str(customer.id),
        tenant_id=str(customer.tenant_id)
    )

    return jsonify({
        "message": "Token refreshed successfully",
        "access_token": access_token
    }), 200

