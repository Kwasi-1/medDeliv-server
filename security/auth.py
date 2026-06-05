"""
HeadlessPOS Security Module
Production-grade security utilities including JWT, password hashing, and protection mechanisms
"""
from __future__ import annotations
import os
import re
import secrets
import hashlib
import uuid
from datetime import datetime, timedelta
from functools import wraps
from typing import Optional, Tuple

import jwt
from flask import request, current_app, g
from werkzeug.security import generate_password_hash, check_password_hash

from helpers.extensions.database import db
from models.users import User
from models.platform import PlatformAdmin

# ── HeadlessPOS new model imports ───────────────────────────────────────────
from models.staff import StaffUser, StaffRole
from models.customers import Customer
from models.tenants import Tenant, TenantPlan
from models.marketplace import MarketplaceCustomer
# ────────────────────────────────────────────────────────────────────────────


class PasswordSecurity:
    """Secure password handling with best practices"""
    
    MIN_LENGTH = 8
    REQUIRE_UPPERCASE = True
    REQUIRE_LOWERCASE = True
    REQUIRE_DIGIT = True
    REQUIRE_SPECIAL = True
    SPECIAL_CHARS = "!@#$%^&*()_+-=[]{}|;:',.<>?"
    
    @classmethod
    def validate_password(cls, password: str) -> Tuple[bool, str]:
        """
        Validate password against security requirements
        Returns (is_valid, error_message)
        """
        if len(password) < cls.MIN_LENGTH:
            return False, f"Password must be at least {cls.MIN_LENGTH} characters"
        
        if cls.REQUIRE_UPPERCASE and not re.search(r"[A-Z]", password):
            return False, "Password must contain at least one uppercase letter"
        
        if cls.REQUIRE_LOWERCASE and not re.search(r"[a-z]", password):
            return False, "Password must contain at least one lowercase letter"
        
        if cls.REQUIRE_DIGIT and not re.search(r"\d", password):
            return False, "Password must contain at least one digit"
        
        if cls.REQUIRE_SPECIAL and not any(c in cls.SPECIAL_CHARS for c in password):
            return False, "Password must contain at least one special character"
        
        # Check for common weak passwords
        common_passwords = ["password", "12345678", "qwerty", "abc123", "IloveYou", "admin"]
        if password.lower() in common_passwords:
            return False, "Password is too common"
        
        return True, ""
    
    @staticmethod
    def hash_password(password: str) -> str:
        """Hash password with secure algorithm"""
        return generate_password_hash(
            password,
            method="pbkdf2:sha256:600000",
            salt_length=16
        )
    
    @staticmethod
    def verify_password(password: str, password_hash: str) -> bool:
        """Verify password against hash"""
        return check_password_hash(password_hash, password)
    
    @staticmethod
    def generate_temp_password(length: int = 12) -> str:
        """Generate a secure temporary password"""
        alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*"
        return ''.join(secrets.choice(alphabet) for _ in range(length))


class TokenManager:
    """JWT Token Management with enhanced security"""
    
    TOKEN_TYPE_ACCESS = "access"
    TOKEN_TYPE_REFRESH = "refresh"
    TOKEN_TYPE_VERIFICATION = "verification"
    TOKEN_TYPE_RESET = "reset"
    
    @staticmethod
    def generate_access_token(user_id: str, additional_claims: dict = None, is_admin: bool = False) -> str:
        """Generate JWT access token"""
        payload = {
            "sub": str(user_id),
            "type": TokenManager.TOKEN_TYPE_ACCESS,
            "isAdmin": is_admin,
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + current_app.config.get("JWT_ACCESS_TOKEN_EXPIRES", timedelta(hours=1)),
            "jti": secrets.token_hex(16)  # Unique token ID for revocation
        }
        if additional_claims:
            payload.update(additional_claims)
        
        return jwt.encode(
            payload,
            current_app.config["JWT_SECRET_KEY"],
            algorithm="HS256"
        )
    
    @staticmethod
    def generate_refresh_token(user_id: str, is_admin: bool = False) -> str:
        """Generate JWT refresh token"""
        payload = {
            "sub": str(user_id),
            "type": TokenManager.TOKEN_TYPE_REFRESH,
            "isAdmin": is_admin,
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + current_app.config.get("JWT_REFRESH_TOKEN_EXPIRES", timedelta(days=30)),
            "jti": secrets.token_hex(16)
        }
        
        return jwt.encode(
            payload,
            current_app.config["JWT_SECRET_KEY"],
            algorithm="HS256"
        )
    
    @staticmethod
    def generate_verification_token(user_id: str, purpose: str = "email") -> str:
        """Generate email/phone verification token"""
        payload = {
            "sub": str(user_id),
            "type": TokenManager.TOKEN_TYPE_VERIFICATION,
            "purpose": purpose,
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + timedelta(hours=24),
            "jti": secrets.token_hex(16)
        }
        
        return jwt.encode(
            payload,
            current_app.config["JWT_SECRET_KEY"],
            algorithm="HS256"
        )
    
    @staticmethod
    def generate_reset_token(user_id: str) -> str:
        """Generate password reset token"""
        payload = {
            "sub": str(user_id),
            "type": TokenManager.TOKEN_TYPE_RESET,
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + timedelta(hours=1),
            "jti": secrets.token_hex(16)
        }
        
        return jwt.encode(
            payload,
            current_app.config["JWT_SECRET_KEY"],
            algorithm="HS256"
        )
    
    @staticmethod
    def decode_token(token: str) -> Optional[dict]:
        """Decode and validate JWT token"""
        try:
            payload = jwt.decode(
                token,
                current_app.config["JWT_SECRET_KEY"],
                algorithms=["HS256"]
            )
            
            # Check if token is blacklisted
            if TokenManager.is_token_blacklisted(payload.get("jti")):
                return None
            
            return payload
        except jwt.ExpiredSignatureError:
            return None
        except jwt.InvalidTokenError:
            return None
    
    @staticmethod
    def blacklist_token(token: str) -> bool:
        """
        Add a token to the blacklist (for logout/revocation)
        Stores the jti in Redis until the token would have expired
        """
        try:
            from helpers.extensions.cache import cache
            
            # Decode without verification to get jti and exp
            payload = jwt.decode(
                token,
                current_app.config["JWT_SECRET_KEY"],
                algorithms=["HS256"],
                options={"verify_exp": False}  # Allow decoding expired tokens for cleanup
            )
            
            jti = payload.get("jti")
            exp = payload.get("exp")
            
            if not jti:
                return False
            
            # Calculate TTL (time until token would expire)
            if exp:
                exp_datetime = datetime.utcfromtimestamp(exp)
                ttl = int((exp_datetime - datetime.utcnow()).total_seconds())
                if ttl <= 0:
                    # Token already expired, no need to blacklist
                    return True
            else:
                # Default TTL of 24 hours if no expiry
                ttl = 86400
            
            # Add to blacklist in Redis
            blacklist_key = f"token_blacklist:{jti}"
            cache.set(blacklist_key, "revoked", ttl=ttl)
            
            return True
        except Exception as e:
            import logging
            logging.getLogger(__name__).error(f"Error blacklisting token: {e}")
            return False
    
    @staticmethod
    def is_token_blacklisted(jti: str) -> bool:
        """Check if a token JTI is in the blacklist"""
        if not jti:
            return False
        
        try:
            from helpers.extensions.cache import cache
            blacklist_key = f"token_blacklist:{jti}"
            return cache.get(blacklist_key) is not None
        except Exception:
            # If Redis is down, fail open (don't block valid requests)
            return False
    
    @staticmethod
    def blacklist_all_user_tokens(user_id: str, is_admin: bool = False) -> bool:
        """
        Invalidate all tokens for a user by storing a 'tokens_invalidated_at' timestamp
        Any token issued before this timestamp will be considered invalid
        """
        try:
            from helpers.extensions.cache import cache
            
            prefix = "admin" if is_admin else "user"
            key = f"{prefix}_tokens_invalidated:{user_id}"
            
            # Store current timestamp - tokens issued before this are invalid
            cache.set(key, datetime.utcnow().isoformat(), ttl=86400 * 30)  # 30 days
            
            return True
        except Exception as e:
            import logging
            logging.getLogger(__name__).error(f"Error invalidating all tokens: {e}")
            return False
    
    @staticmethod
    def is_token_issued_before_invalidation(user_id: str, token_iat: int, is_admin: bool = False) -> bool:
        """Check if token was issued before user's tokens were invalidated"""
        try:
            from helpers.extensions.cache import cache
            
            prefix = "admin" if is_admin else "user"
            key = f"{prefix}_tokens_invalidated:{user_id}"
            
            invalidated_at = cache.get(key)
            if not invalidated_at:
                return False
            
            invalidated_datetime = datetime.fromisoformat(invalidated_at)
            token_datetime = datetime.utcfromtimestamp(token_iat)
            
            return token_datetime < invalidated_datetime
        except Exception:
            return False
    
    @staticmethod
    def get_token_from_request() -> Optional[str]:
        """Extract token from request headers or cookies"""
        # Check Authorization header first
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            return auth_header.split(" ")[1]
        
        # Check cookies
        return request.cookies.get("access_token")

    # ── HeadlessPOS scope-aware token generators ─────────────────────────────

    @staticmethod
    def generate_staff_token(staff_user_id: str, tenant_id: str, role: str) -> str:
        """
        Generate a Staff JWT (scope='staff').
        Embeds tenant_id and role so every route can scope queries without
        an extra DB lookup for the common case.

        Payload:
            sub        → staff_user.id
            scope      → 'staff'
            tenant_id  → tenant.id
            role       → 'owner' | 'manager' | 'cashier'
            type       → 'access'
        """
        payload = {
            "sub": str(staff_user_id),
            "type": TokenManager.TOKEN_TYPE_ACCESS,
            "scope": "staff",
            "tenant_id": str(tenant_id),
            "role": str(role),
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + current_app.config.get("JWT_ACCESS_TOKEN_EXPIRES", timedelta(hours=24)),
            "jti": secrets.token_hex(16),
        }
        return jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm="HS256")

    @staticmethod
    def generate_customer_token(customer_id: str, tenant_id: str) -> str:
        """
        Generate a Customer JWT (scope='customer').
        Always scoped to ONE tenant — a customer of Tenant A cannot
        authenticate against Tenant B's storefront.

        Payload:
            sub        → customer.id
            scope      → 'customer'
            tenant_id  → tenant.id
            type       → 'access'
        """
        payload = {
            "sub": str(customer_id),
            "type": TokenManager.TOKEN_TYPE_ACCESS,
            "scope": "customer",
            "tenant_id": str(tenant_id),
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + current_app.config.get("JWT_ACCESS_TOKEN_EXPIRES", timedelta(hours=24)),
            "jti": secrets.token_hex(16),
        }
        return jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm="HS256")

    @staticmethod
    def generate_platform_admin_token(admin_id: str, role: str) -> str:
        """
        Generate a Platform Admin JWT (scope='platform_admin').
        No tenant_id — cross-tenant access for HeadlessPOS superadmins.

        Payload:
            sub    → admin.id
            scope  → 'platform_admin'
            role   → AdminRole value
            type   → 'access'
        """
        payload = {
            "sub": str(admin_id),
            "type": TokenManager.TOKEN_TYPE_ACCESS,
            "scope": "platform_admin",
            "role": str(role),
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + current_app.config.get("JWT_ACCESS_TOKEN_EXPIRES", timedelta(hours=24)),
            "jti": secrets.token_hex(16),
        }
        return jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm="HS256")

    @staticmethod
    def generate_staff_refresh_token(staff_user_id: str, tenant_id: str) -> str:
        """Refresh token for staff — carries scope so the refresh endpoint
        can issue the correct scoped access token."""
        payload = {
            "sub": str(staff_user_id),
            "type": TokenManager.TOKEN_TYPE_REFRESH,
            "scope": "staff",
            "tenant_id": str(tenant_id),
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + current_app.config.get("JWT_REFRESH_TOKEN_EXPIRES", timedelta(days=30)),
            "jti": secrets.token_hex(16),
        }
        return jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm="HS256")

    @staticmethod
    def generate_customer_refresh_token(customer_id: str, tenant_id: str) -> str:
        """Refresh token for customers."""
        payload = {
            "sub": str(customer_id),
            "type": TokenManager.TOKEN_TYPE_REFRESH,
            "scope": "customer",
            "tenant_id": str(tenant_id),
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + current_app.config.get("JWT_REFRESH_TOKEN_EXPIRES", timedelta(days=30)),
            "jti": secrets.token_hex(16),
        }
        return jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm="HS256")

    @staticmethod
    def generate_marketplace_customer_token(customer_id: str) -> str:
        """
        Generate an access token for a MedDeliv MarketplaceCustomer.

        Scope: 'marketplace_customer'
        No tenant_id — the account is platform-wide.
        Tenant context is established separately via X-API-Key on
        pharmacy-specific endpoints (checkout, addresses, etc.).

        Expiry: 7 days (longer than staff/customer tokens because
        consumers expect to stay logged in on mobile apps).
        """
        payload = {
            "sub": str(customer_id),
            "type": TokenManager.TOKEN_TYPE_ACCESS,
            "scope": "marketplace_customer",
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + timedelta(days=7),
            "jti": secrets.token_hex(16),
        }
        return jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm="HS256")

    @staticmethod
    def generate_marketplace_customer_refresh_token(customer_id: str) -> str:
        """Long-lived refresh token for MarketplaceCustomer. Expiry: 30 days."""
        payload = {
            "sub": str(customer_id),
            "type": TokenManager.TOKEN_TYPE_REFRESH,
            "scope": "marketplace_customer",
            "iat": datetime.utcnow(),
            "exp": datetime.utcnow() + timedelta(days=30),
            "jti": secrets.token_hex(16),
        }
        return jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm="HS256")

    # ─────────────────────────────────────────────────────────────────────────


class RateLimiter:
    """Rate limiting for API protection"""
    
    def __init__(self, redis_client):
        self.redis = redis_client
    
    def is_rate_limited(self, key: str, limit: int, window: int) -> bool:
        """
        Check if request is rate limited
        key: unique identifier (IP, user_id, etc.)
        limit: max requests allowed
        window: time window in seconds
        """
        current = self.redis.get(key)
        if current is None:
            self.redis.setex(key, window, 1)
            return False
        
        if int(current) >= limit:
            return True
        
        self.redis.incr(key)
        return False
    
    def get_remaining(self, key: str, limit: int) -> int:
        """Get remaining requests in current window"""
        current = self.redis.get(key)
        if current is None:
            return limit
        return max(0, limit - int(current))


class BruteForceProtection:
    """Protection against brute force attacks"""
    
    def __init__(self, redis_client):
        self.redis = redis_client
        self.max_attempts = 5
        self.lockout_duration = 1800  # 30 minutes
    
    def record_failed_attempt(self, identifier: str) -> int:
        """Record a failed login attempt"""
        if not self.redis:
            return 1  # No Redis, can't track attempts
        try:
            key = f"failed_attempts:{identifier}"
            attempts = self.redis.incr(key)
            if attempts == 1:
                self.redis.expire(key, self.lockout_duration)
            return int(attempts)
        except Exception:
            return 1
    
    def is_locked_out(self, identifier: str) -> bool:
        """Check if user/IP is locked out"""
        if not self.redis:
            return False  # No Redis, can't check lockout
        try:
            key = f"failed_attempts:{identifier}"
            attempts = self.redis.get(key)
            return attempts is not None and int(attempts) >= self.max_attempts
        except Exception:
            return False
    
    def clear_failed_attempts(self, identifier: str):
        """Clear failed attempts after successful login"""
        if not self.redis:
            return
        try:
            key = f"failed_attempts:{identifier}"
            self.redis.delete(key)
        except Exception:
            pass
    
    def get_lockout_remaining(self, identifier: str) -> int:
        """Get remaining lockout time in seconds"""
        if not self.redis:
            return 0
        try:
            key = f"failed_attempts:{identifier}"
            return self.redis.ttl(key)
        except Exception:
            return 0


def jwt_required(f):
    """Decorator to require valid JWT token for regular users with sliding session expiration"""
    @wraps(f)
    def decorated(*args, **kwargs):
        from helpers.extensions.cache import cache
        
        token = TokenManager.get_token_from_request()
        if not token:
            return {"error": {"status": "UNAUTHORIZED", "message": "Missing token", "code": 401}}, 401
        
        payload = TokenManager.decode_token(token)
        if not payload:
            return {"error": {"status": "UNAUTHORIZED", "message": "Invalid or expired token", "code": 401}}, 401
        
        if payload.get("type") != TokenManager.TOKEN_TYPE_ACCESS:
            return {"error": {"status": "UNAUTHORIZED", "message": "Invalid token type", "code": 401}}, 401
        
        # Check if this is an admin token trying to access user routes
        if payload.get("isAdmin"):
            return {"error": {"status": "FORBIDDEN", "message": "Admin tokens cannot access user routes", "code": 403}}, 403
        
        user_id = payload["sub"]
        
        # Check inactivity timeout (sliding session expiration)
        inactivity_timeout = current_app.config.get("SESSION_INACTIVITY_TIMEOUT", timedelta(hours=1))
        activity_key = f"user_last_activity:{user_id}"
        last_activity = cache.get(activity_key)
        
        if last_activity:
            try:
                last_activity_time = datetime.fromisoformat(last_activity)
                if datetime.utcnow() - last_activity_time > inactivity_timeout:
                    return {"error": {"status": "UNAUTHORIZED", "message": "Session expired due to inactivity. Please login again.", "code": 401}}, 401
            except (ValueError, TypeError):
                pass  # Invalid timestamp, continue
        
        # Get user from database
        user = User.query.get(uuid.UUID(user_id))
        if not user or not user.isActive:
            return {"error": {"status": "UNAUTHORIZED", "message": "User not found or inactive", "code": 401}}, 401
        
        # Update last activity timestamp (sliding expiration)
        cache.set(activity_key, datetime.utcnow().isoformat(), ttl=int(inactivity_timeout.total_seconds()) + 60)
        
        g.current_user = user
        g.token_payload = payload
        
        return f(*args, **kwargs)
    return decorated


def admin_required(f):
    """Decorator to require admin privileges - uses Admin table, not User table, with sliding session"""
    @wraps(f)
    def decorated(*args, **kwargs):
        from helpers.extensions.cache import cache
        
        token = TokenManager.get_token_from_request()
        if not token:
            return {"error": {"status": "UNAUTHORIZED", "message": "Missing token", "code": 401}}, 401
        
        payload = TokenManager.decode_token(token)
        if not payload:
            return {"error": {"status": "UNAUTHORIZED", "message": "Invalid or expired token", "code": 401}}, 401
        
        if payload.get("type") != TokenManager.TOKEN_TYPE_ACCESS:
            return {"error": {"status": "UNAUTHORIZED", "message": "Invalid token type", "code": 401}}, 401
        
        # Verify this is an admin token
        if not payload.get("isAdmin"):
            return {"error": {"status": "FORBIDDEN", "message": "Admin access required", "code": 403}}, 403
        
        admin_id = payload["sub"]
        
        # Check inactivity timeout (sliding session expiration)
        inactivity_timeout = current_app.config.get("SESSION_INACTIVITY_TIMEOUT", timedelta(hours=1))
        activity_key = f"admin_last_activity:{admin_id}"
        last_activity = cache.get(activity_key)
        
        if last_activity:
            try:
                last_activity_time = datetime.fromisoformat(last_activity)
                if datetime.utcnow() - last_activity_time > inactivity_timeout:
                    return {"error": {"status": "UNAUTHORIZED", "message": "Session expired due to inactivity. Please login again.", "code": 401}}, 401
            except (ValueError, TypeError):
                pass  # Invalid timestamp, continue
        
        # Get admin from Admin table (not User table)
        admin = PlatformAdmin.query.get(uuid.UUID(admin_id))
        if not admin or not admin.isActive:
            return {"error": {"status": "UNAUTHORIZED", "message": "Admin not found or inactive", "code": 401}}, 401
        
        # Update last activity timestamp (sliding expiration)
        cache.set(activity_key, datetime.utcnow().isoformat(), ttl=int(inactivity_timeout.total_seconds()) + 60)
        
        g.current_platform_admin = admin
        g.token_payload = payload
        
        return f(*args, **kwargs)
    return decorated


def store_owner_required(f):
    """Decorator to require store owner privileges (Campuzon legacy — kept for backward compat)"""
    @wraps(f)
    @jwt_required
    def decorated(*args, **kwargs):
        if not hasattr(g, 'current_user') or not g.current_user.isOwner:
            return {"error": {"status": "FORBIDDEN", "message": "Store owner access required", "code": 403}}, 403
        return f(*args, **kwargs)
    return decorated


# ═══════════════════════════════════════════════════════════════════════════════
# HeadlessPOS Decorators  (Section 6 of REPURPOSE_GUIDE.md)
# ═══════════════════════════════════════════════════════════════════════════════

def pos_module_required(f):
    """Enforce that the tenant's plan includes the POS module"""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not hasattr(g, 'current_tenant') or not g.current_tenant:
            return {"error": {"status": "UNAUTHORIZED", "message": "Tenant scope missing", "code": 401}}, 401
        if g.current_tenant.plan not in [TenantPlan.POS_ONLY, TenantPlan.FULL_SUITE]:
            return {"error": {"status": "FORBIDDEN", "message": "POS module not included in your plan", "code": 403}}, 403
        return f(*args, **kwargs)
    return decorated

def ecommerce_module_required(f):
    """Enforce that the tenant's plan includes the ecommerce module"""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not hasattr(g, 'current_tenant') or not g.current_tenant:
            return {"error": {"status": "UNAUTHORIZED", "message": "Tenant scope missing", "code": 401}}, 401
        if g.current_tenant.plan not in [TenantPlan.ECOMMERCE_ONLY, TenantPlan.FULL_SUITE]:
            return {"error": {"status": "FORBIDDEN", "message": "Ecommerce module not included in your plan", "code": 403}}, 403
        return f(*args, **kwargs)
    return decorated

def staff_required(roles: list = None):
    """
    Decorator factory for Staff JWT (scope='staff').

    Usage:
        @staff_required()                            # any role
        @staff_required(roles=['owner', 'manager'])  # specific roles

    Sets on g:
        g.current_staff   → StaffUser ORM object
        g.current_tenant  → Tenant ORM object
        g.token_payload   → decoded JWT payload
    """
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            token = TokenManager.get_token_from_request()
            if not token:
                return {"error": {"status": "UNAUTHORIZED", "message": "Missing token", "code": 401}}, 401

            payload = TokenManager.decode_token(token)
            if not payload:
                return {"error": {"status": "UNAUTHORIZED", "message": "Invalid or expired token", "code": 401}}, 401

            if payload.get("type") != TokenManager.TOKEN_TYPE_ACCESS:
                return {"error": {"status": "UNAUTHORIZED", "message": "Invalid token type", "code": 401}}, 401

            if payload.get("scope") != "staff":
                return {"error": {"status": "FORBIDDEN", "message": "Staff token required", "code": 403}}, 403

            # Role check (optional)
            if roles:
                token_role = payload.get("role", "")
                if token_role not in roles:
                    return {
                        "error": {
                            "status": "FORBIDDEN",
                            "message": f"Role '{token_role}' is not permitted. Required: {roles}",
                            "code": 403,
                        }
                    }, 403

            staff_id = payload["sub"]
            tenant_id = payload.get("tenant_id")

            # Fetch StaffUser from DB and verify they're still active
            staff = StaffUser.query.get(uuid.UUID(staff_id))
            if not staff or not staff.is_active:
                return {"error": {"status": "UNAUTHORIZED", "message": "Staff user not found or inactive", "code": 401}}, 401

            # Fetch Tenant and verify they're still active
            tenant = Tenant.query.get(uuid.UUID(tenant_id))
            if not tenant or not tenant.is_active:
                return {"error": {"status": "UNAUTHORIZED", "message": "Tenant not found or inactive", "code": 401}}, 401

            # Guard: token's tenant_id must match staff member's actual tenant
            if str(staff.tenant_id) != str(tenant_id):
                return {"error": {"status": "FORBIDDEN", "message": "Token tenant mismatch", "code": 403}}, 403

            g.current_staff = staff
            g.current_tenant = tenant
            g.token_payload = payload

            return f(*args, **kwargs)
        return decorated
    return decorator


def customer_required(f):
    """
    Decorator for Customer JWT (scope='customer').

    A customer of Tenant A cannot authenticate against Tenant B's storefront.
    The tenant_id in the token IS the scope — cross-tenant access is refused.

    Sets on g:
        g.current_customer  → Customer ORM object
        g.current_tenant    → Tenant ORM object
        g.token_payload     → decoded JWT payload
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        token = TokenManager.get_token_from_request()
        if not token:
            return {"error": {"status": "UNAUTHORIZED", "message": "Missing token", "code": 401}}, 401

        payload = TokenManager.decode_token(token)
        if not payload:
            return {"error": {"status": "UNAUTHORIZED", "message": "Invalid or expired token", "code": 401}}, 401

        if payload.get("type") != TokenManager.TOKEN_TYPE_ACCESS:
            return {"error": {"status": "UNAUTHORIZED", "message": "Invalid token type", "code": 401}}, 401

        if payload.get("scope") != "customer":
            return {"error": {"status": "FORBIDDEN", "message": "Customer token required", "code": 403}}, 403

        customer_id = payload["sub"]
        tenant_id = payload.get("tenant_id")

        customer = Customer.query.get(uuid.UUID(customer_id))
        if not customer or not customer.is_active:
            return {"error": {"status": "UNAUTHORIZED", "message": "Customer not found or inactive", "code": 401}}, 401

        # Enforce single-tenant scope
        if str(customer.tenant_id) != str(tenant_id):
            return {"error": {"status": "FORBIDDEN", "message": "Token tenant mismatch", "code": 403}}, 403

        tenant = Tenant.query.get(uuid.UUID(tenant_id))
        if not tenant or not tenant.is_active:
            return {"error": {"status": "UNAUTHORIZED", "message": "Tenant not found or inactive", "code": 401}}, 401

        g.current_customer = customer
        g.current_tenant = tenant
        g.token_payload = payload

        return f(*args, **kwargs)
    return decorated


def marketplace_customer_required(f):
    """
    Decorator for MedDeliv MarketplaceCustomer JWT (scope='marketplace_customer').

    This is a PLATFORM-WIDE decorator — the customer is NOT scoped to any tenant.
    Use alongside storefront_api_key_required() when a route also needs a
    pharmacy/tenant context (e.g. checkout, address management).

    Sets on g:
        g.current_marketplace_customer  → MarketplaceCustomer ORM object
        g.token_payload                 → decoded JWT payload

    Usage:
        @marketplace_customer_required
        def my_route():
            customer = g.current_marketplace_customer
            ...
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        token = TokenManager.get_token_from_request()
        if not token:
            return {"error": {"status": "UNAUTHORIZED", "message": "Missing token", "code": 401}}, 401

        payload = TokenManager.decode_token(token)
        if not payload:
            return {"error": {"status": "UNAUTHORIZED", "message": "Invalid or expired token", "code": 401}}, 401

        if payload.get("type") != TokenManager.TOKEN_TYPE_ACCESS:
            return {"error": {"status": "UNAUTHORIZED", "message": "Invalid token type", "code": 401}}, 401

        if payload.get("scope") != "marketplace_customer":
            return {
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Marketplace customer token required",
                    "code": 403,
                }
            }, 403

        customer_id = payload["sub"]
        customer = MarketplaceCustomer.query.get(uuid.UUID(customer_id))

        if not customer:
            return {"error": {"status": "UNAUTHORIZED", "message": "Account not found", "code": 401}}, 401

        if not customer.is_active:
            return {"error": {"status": "FORBIDDEN", "message": "Account is suspended", "code": 403}}, 403

        g.current_marketplace_customer = customer
        g.token_payload = payload

        return f(*args, **kwargs)
    return decorated


def platform_admin_required(roles: list = None):
    """
    Decorator factory for Platform Admin JWT (scope='platform_admin').
    No tenant_id — cross-tenant access for HeadlessPOS superadmins.

    Usage:
        @platform_admin_required()                              # any platform admin
        @platform_admin_required(roles=['super_admin'])         # specific admin roles

    Sets on g:
        g.current_admin   → Admin ORM object
        g.token_payload   → decoded JWT payload
    """
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            token = TokenManager.get_token_from_request()
            if not token:
                return {"error": {"status": "UNAUTHORIZED", "message": "Missing token", "code": 401}}, 401

            payload = TokenManager.decode_token(token)
            if not payload:
                return {"error": {"status": "UNAUTHORIZED", "message": "Invalid or expired token", "code": 401}}, 401

            if payload.get("type") != TokenManager.TOKEN_TYPE_ACCESS:
                return {"error": {"status": "UNAUTHORIZED", "message": "Invalid token type", "code": 401}}, 401

            if payload.get("scope") != "platform_admin":
                return {"error": {"status": "FORBIDDEN", "message": "Platform admin token required", "code": 403}}, 403

            # Role check (optional)
            if roles:
                token_role = payload.get("role", "")
                if token_role not in roles:
                    return {
                        "error": {
                            "status": "FORBIDDEN",
                            "message": f"Admin role '{token_role}' is not permitted. Required: {roles}",
                            "code": 403,
                        }
                    }, 403

            admin_id = payload["sub"]
            admin = PlatformAdmin.query.get(admin_id)
            if not admin or not admin.isActive:
                return {"error": {"status": "UNAUTHORIZED", "message": "Admin not found or inactive", "code": 401}}, 401

            g.current_platform_admin = admin
            g.token_payload = payload

            return f(*args, **kwargs)
        return decorated
    return decorator


def storefront_api_key_required(f):
    """
    Decorator for storefront API calls identified by X-API-Key header.

    The API key is NOT a JWT — it is a static per-tenant key:
        Format:  mdeliv_live_<random>
        Storage: only the SHA-256 hex digest is stored in tenants.api_key_hash
        Header:  X-API-Key: mdeliv_live_xxxxxxxxxxxx

    Flow:
        1. Extract X-API-Key header
        2. Compute SHA-256(key) → compare against tenants.api_key_hash
        3. Set g.current_tenant if found and active

    Does NOT check customer auth — use alongside customer_required() if
    a storefront route also needs the customer to be logged in.

    Sets on g:
        g.current_tenant → Tenant ORM object
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        api_key = request.headers.get("X-API-Key", "").strip()
        if not api_key:
            return {
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Missing X-API-Key header",
                    "code": 401,
                }
            }, 401

        # Hash the incoming key with SHA-256 (same algorithm used at provisioning)
        key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()

        # Look up the tenant by hash (the plaintext key is never stored)
        tenant = Tenant.query.filter_by(api_key_hash=key_hash).first()

        if not tenant:
            return {
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Invalid API key",
                    "code": 401,
                }
            }, 401

        if not tenant.is_active:
            return {
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Tenant account is inactive",
                    "code": 403,
                }
            }, 403

        g.current_tenant = tenant

        return f(*args, **kwargs)
    return decorated

# ═══════════════════════════════════════════════════════════════════════════════


class CSRFProtection:
    """CSRF token generation and validation"""
    
    @staticmethod
    def generate_token() -> str:
        """Generate CSRF token"""
        return secrets.token_hex(32)
    
    @staticmethod
    def validate_token(token: str, stored_token: str) -> bool:
        """Validate CSRF token using constant-time comparison"""
        return secrets.compare_digest(token, stored_token)


class InputSanitizer:
    """Sanitize user inputs to prevent XSS and injection attacks"""
    
    @staticmethod
    def sanitize_string(value: str) -> str:
        """Basic string sanitization"""
        if not isinstance(value, str):
            return ""
        # Remove null bytes
        value = value.replace('\x00', '')
        # Escape HTML entities
        value = value.replace('&', '&amp;')
        value = value.replace('<', '&lt;')
        value = value.replace('>', '&gt;')
        value = value.replace('"', '&quot;')
        value = value.replace("'", '&#x27;')
        return value.strip()
    
    @staticmethod
    def sanitize_email(email: str) -> str:
        """Sanitize and validate email"""
        email = email.strip().lower()
        email_pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        if re.match(email_pattern, email):
            return email
        return ""
    
    @staticmethod
    def sanitize_phone(phone: str) -> str:
        """Sanitize phone number"""
        # Keep only digits and plus sign
        return re.sub(r'[^\d+]', '', phone)
