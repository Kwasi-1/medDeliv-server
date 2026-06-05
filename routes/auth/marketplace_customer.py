"""
routes/auth/marketplace_customer.py
MedDeliv marketplace-wide customer authentication.

Endpoints:
    POST /api/v1/auth/marketplace/register   — create a MarketplaceCustomer account
    POST /api/v1/auth/marketplace/login      — authenticate, return JWT (scope='marketplace_customer')
    GET  /api/v1/auth/marketplace/me         — return profile (marketplace_customer_required)
    POST /api/v1/auth/marketplace/refresh    — issue new access token from refresh token
    POST /api/v1/auth/marketplace/logout     — blacklist the current access token

No X-API-Key required for auth endpoints — a MarketplaceCustomer account is
platform-wide and not scoped to any single pharmacy/tenant.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from flask import Blueprint, request, jsonify, g, current_app

from helpers.extensions.database import db
from security.auth import (
    TokenManager,
    PasswordSecurity,
    marketplace_customer_required,
)
from models.marketplace import MarketplaceCustomer

marketplace_customer_auth_bp = Blueprint(
    "marketplace_customer_auth",
    __name__,
    url_prefix="/api/v1/auth/marketplace",
)


# ─── helpers ─────────────────────────────────────────────────────────────────

def _bad(msg: str, code: int = 400):
    return jsonify({"error": {"status": "BAD_REQUEST" if code == 400 else "UNAUTHORIZED", "message": msg, "code": code}}), code


# ─── Register ─────────────────────────────────────────────────────────────────

@marketplace_customer_auth_bp.route("/register", methods=["POST"])
def register():
    """
    Create a platform-wide MedDeliv customer account.

    Body (JSON):
        first_name  str  required
        last_name   str  required
        email       str  required
        password    str  required  (min 8 chars, strength-validated)
        phone       str  optional
    """
    data = request.get_json(silent=True)
    if not data:
        return _bad("No input data provided")

    first_name = data.get("first_name", "").strip()
    last_name  = data.get("last_name", "").strip()
    email      = data.get("email", "").strip().lower()
    password   = data.get("password", "")
    phone      = data.get("phone", "").strip() or None

    # Required field check
    if not all([first_name, last_name, email, password]):
        return _bad("first_name, last_name, email, and password are all required")

    # Email format
    if "@" not in email or "." not in email:
        return _bad("Invalid email address")

    # Password strength
    is_valid, error_msg = PasswordSecurity.validate_password(password)
    if not is_valid:
        return _bad(error_msg)

    # Uniqueness check — email is platform-wide unique for marketplace customers
    if MarketplaceCustomer.query.filter_by(email=email).first():
        return jsonify({
            "error": {
                "status": "CONFLICT",
                "message": "An account with this email already exists",
                "code": 409,
            }
        }), 409

    # Create account
    customer = MarketplaceCustomer(
        first_name=first_name,
        last_name=last_name,
        email=email,
        phone=phone,
        hPassword=PasswordSecurity.hash_password(password),
    )
    customer.save()

    current_app.logger.info(f"[Marketplace] New customer registered: {email}")

    return jsonify({
        "message": "Account created successfully",
        "customer": customer.to_dict(),
    }), 201


# ─── Login ────────────────────────────────────────────────────────────────────

@marketplace_customer_auth_bp.route("/login", methods=["POST"])
def login():
    """
    Authenticate a MarketplaceCustomer and return JWT tokens.

    Body (JSON):
        email     str  required
        password  str  required

    Response:
        access_token   — JWT scope='marketplace_customer', expires in 7 days
        refresh_token  — JWT scope='marketplace_customer' type='refresh', 30 days
        customer       — serialised MarketplaceCustomer dict
    """
    data = request.get_json(silent=True)
    if not data:
        return _bad("No input data provided")

    email    = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return _bad("Email and password are required")

    customer = MarketplaceCustomer.query.filter_by(email=email).first()

    # Constant-time comparison to avoid timing attacks
    if not customer or not PasswordSecurity.verify_password(password, customer.hPassword):
        return _bad("Invalid email or password", 401)

    if not customer.is_active:
        return _bad("Account is suspended. Please contact support.", 401)

    # Update last login
    customer.update(last_login=datetime.utcnow())

    # Generate tokens
    access_token  = TokenManager.generate_marketplace_customer_token(str(customer.id))
    refresh_token = TokenManager.generate_marketplace_customer_refresh_token(str(customer.id))

    current_app.logger.info(f"[Marketplace] Customer login: {email}")

    return jsonify({
        "message": "Login successful",
        "access_token":  access_token,
        "refresh_token": refresh_token,
        "customer":      customer.to_dict(),
    }), 200


# ─── Me (profile) ─────────────────────────────────────────────────────────────

@marketplace_customer_auth_bp.route("/me", methods=["GET"])
@marketplace_customer_required
def me():
    """
    Return the authenticated MarketplaceCustomer's profile.
    Requires: Authorization: Bearer <access_token> (scope='marketplace_customer')
    """
    return jsonify({
        "customer": g.current_marketplace_customer.to_dict()
    }), 200


# ─── Update profile ───────────────────────────────────────────────────────────

@marketplace_customer_auth_bp.route("/me", methods=["PUT"])
@marketplace_customer_required
def update_profile():
    """
    Update the authenticated customer's profile.

    Allowed fields: first_name, last_name, phone, profile_image
    Email and password changes have dedicated endpoints.
    """
    data = request.get_json(silent=True)
    if not data:
        return _bad("No input data provided")

    customer = g.current_marketplace_customer

    allowed = ["first_name", "last_name", "phone", "profile_image"]
    updates = {k: v for k, v in data.items() if k in allowed and v is not None}

    if not updates:
        return _bad("No updatable fields provided")

    # Strip strings
    for key in ["first_name", "last_name", "phone"]:
        if key in updates and isinstance(updates[key], str):
            updates[key] = updates[key].strip()

    customer.update(**updates)
    return jsonify({
        "message": "Profile updated successfully",
        "customer": customer.to_dict(),
    }), 200


# ─── Change password ──────────────────────────────────────────────────────────

@marketplace_customer_auth_bp.route("/me/password", methods=["PUT"])
@marketplace_customer_required
def change_password():
    """
    Change the authenticated customer's password.

    Body (JSON):
        current_password  str  required
        new_password      str  required
    """
    data = request.get_json(silent=True)
    if not data:
        return _bad("No input data provided")

    current_password = data.get("current_password", "")
    new_password     = data.get("new_password", "")

    if not current_password or not new_password:
        return _bad("current_password and new_password are required")

    customer = g.current_marketplace_customer

    if not PasswordSecurity.verify_password(current_password, customer.hPassword):
        return _bad("Current password is incorrect", 401)

    is_valid, error_msg = PasswordSecurity.validate_password(new_password)
    if not is_valid:
        return _bad(error_msg)

    customer.update(hPassword=PasswordSecurity.hash_password(new_password))

    return jsonify({"message": "Password changed successfully"}), 200


# ─── Token refresh ────────────────────────────────────────────────────────────

@marketplace_customer_auth_bp.route("/refresh", methods=["POST"])
def refresh():
    """
    Issue a new access token from a valid refresh token.

    Body (JSON):
        refresh_token  str  required
    """
    data = request.get_json(silent=True)
    if not data or "refresh_token" not in data:
        return _bad("refresh_token is required")

    payload = TokenManager.decode_token(data["refresh_token"])

    if not payload or payload.get("type") != TokenManager.TOKEN_TYPE_REFRESH:
        return _bad("Invalid or expired refresh token", 401)

    if payload.get("scope") != "marketplace_customer":
        return _bad("Invalid token scope", 401)

    customer_id = payload.get("sub")
    customer    = MarketplaceCustomer.query.get(customer_id)
    if not customer or not customer.is_active:
        return _bad("Account not found or inactive", 401)

    access_token = TokenManager.generate_marketplace_customer_token(str(customer.id))

    return jsonify({
        "message": "Token refreshed successfully",
        "access_token": access_token,
    }), 200


# ─── Logout ───────────────────────────────────────────────────────────────────

@marketplace_customer_auth_bp.route("/logout", methods=["POST"])
@marketplace_customer_required
def logout():
    """
    Blacklist the current access token (best-effort — requires Redis).
    """
    token = TokenManager.get_token_from_request()
    TokenManager.blacklist_token(token)
    return jsonify({"message": "Logged out successfully"}), 200
