"""
routes/platform/auth.py
Platform admin authentication — login, refresh.
Auth: None (public)
"""
from __future__ import annotations
from datetime import datetime
from flask import Blueprint, request, jsonify

from security.auth import TokenManager, PasswordSecurity
from models.platform import PlatformAdmin

platform_auth_bp = Blueprint("platform_auth", __name__, url_prefix="/api/v1/platform/auth")


@platform_auth_bp.route("/login", methods=["POST"])
def login():
    """Platform admin login."""
    data = request.get_json()
    if not data:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "No input data provided", "code": 400}}), 400

    email = data.get("email", "").strip().lower()
    password = data.get("password")

    if not email or not password:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "Email and password are required", "code": 400}}), 400

    admin = PlatformAdmin.query.filter_by(email=email, isActive=True).first()

    if not admin or not PasswordSecurity.verify_password(password, admin.hPassword):
        return jsonify({"error": {"status": "UNAUTHORIZED", "message": "Invalid email or password", "code": 401}}), 401

    # Update last login
    admin.lastLogin = datetime.utcnow()
    from helpers.extensions.database import db
    db.session.commit()

    access_token = TokenManager.generate_platform_admin_token(
        admin_id=str(admin.id),
        role=admin.role
    )
    refresh_token = TokenManager.generate_refresh_token(
        user_id=str(admin.id),
        is_admin=True
    )

    return jsonify({
        "message": "Login successful",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "admin": admin.to_dict()
    }), 200


@platform_auth_bp.route("/refresh", methods=["POST"])
def refresh():
    """Refresh platform admin access token."""
    data = request.get_json()
    if not data or "refresh_token" not in data:
        return jsonify({"error": {"status": "BAD_REQUEST", "message": "Refresh token is required", "code": 400}}), 400

    refresh_token = data["refresh_token"]
    payload = TokenManager.decode_token(refresh_token)

    if not payload or payload.get("type") != TokenManager.TOKEN_TYPE_REFRESH:
        return jsonify({"error": {"status": "UNAUTHORIZED", "message": "Invalid or expired refresh token", "code": 401}}), 401

    if not payload.get("isAdmin"):
        return jsonify({"error": {"status": "FORBIDDEN", "message": "Not a platform admin token", "code": 403}}), 403

    admin_id = payload.get("sub")
    admin = PlatformAdmin.query.get(admin_id)
    if not admin or not admin.isActive:
        return jsonify({"error": {"status": "UNAUTHORIZED", "message": "Account no longer active", "code": 401}}), 401

    access_token = TokenManager.generate_platform_admin_token(
        admin_id=str(admin.id),
        role=admin.role
    )

    return jsonify({
        "message": "Token refreshed successfully",
        "access_token": access_token
    }), 200
