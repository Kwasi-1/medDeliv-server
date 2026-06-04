"""
Authentication Routes
Public endpoints for user registration, login, and password reset
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g, current_app, redirect
from datetime import datetime
from sqlalchemy import func
import logging

from helpers.extensions.database import db
from helpers.extensions.cache import cache
from helpers.custom.utils import validate_email, validate_phone, get_client_ip, get_user_agent
from helpers.custom.email_service import EmailService
from security.auth import (
    PasswordSecurity, 
    TokenManager, 
    BruteForceProtection,
    InputSanitizer
)
from models.users import User, UserActivity, Institution, Hall, Address, AddressType

logger = logging.getLogger(__name__)

auth_bp = Blueprint('auth', __name__, url_prefix='/api/v1/auth')


@auth_bp.route('/register', methods=['POST'])
def register():
    """Register a new user"""
    try:
        data = request.get_json()
        
        # Validate required fields
        required_fields = ['firstName', 'lastName', 'email', 'phoneNumber', 'password', 'institutionName']
        for field in required_fields:
            if not data.get(field):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"{field} is required",
                        "code": 400
                    }
                }), 400
        
        # Sanitize inputs
        email = InputSanitizer.sanitize_email(data['email'])
        phone = InputSanitizer.sanitize_phone(data['phoneNumber'])
        
        if not validate_email(email):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid email format",
                    "code": 400
                }
            }), 400
        
        if not validate_phone(phone):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid phone number",
                    "code": 400
                }
            }), 400
        
        # Validate password
        is_valid, error_msg = PasswordSecurity.validate_password(data['password'])
        if not is_valid:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": error_msg,
                    "code": 400
                }
            }), 400
        
        # Check if user exists
        existing_user = User.query.filter(
            (User.email == email) | (User.phoneNumber == phone)
        ).first()
        
        if existing_user:
            field = "email" if existing_user.email == email else "phone number"
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": f"User with this {field} already exists",
                    "code": 409
                }
            }), 409
        
        # Find institution by name (case-insensitive)
        institution_name = data['institutionName'].strip().lower()
        
        institution = Institution.query.filter(
            func.lower(Institution.name) == institution_name
        ).first()
        
        if not institution:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Institution not found. Please check the institution name.",
                    "code": 404
                }
            }), 404
            
        # Find hall by teh name (case-insensitive)
        hall_name = data.get('hallName', '').strip().lower()
        
        hall = None
        if hall_name: 
            hall = Hall.query.filter(
                func.lower(Hall.name) == hall_name
            ).first()
            
            if not hall:
                return jsonify({
                    "error": {
                        "status": "NOT_FOUND",
                        "message": "Hall not found. Please check the Hall name.",
                        "code": 404
                    }
                }), 404
            
        # Create user
        user = User(**{
            "firstName":InputSanitizer.sanitize_string(data['firstName']),
            "lastName":InputSanitizer.sanitize_string(data['lastName']),
            "displayName":data.get('displayName', f"{data['firstName']} {data['lastName'][0]}."),
            "email":email,
            "phoneNumber":phone,
            "hPassword":PasswordSecurity.hash_password(data['password']),
            "institutionID":institution.id,
            "hallID": hall.id if hall is not None else None,
            "isActive":True,
            "isVerified":False,
            "emailVerified":False
        })
            
        
        db.session.add(user)
        db.session.commit()
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":"REGISTER",
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent()
        })
        db.session.add(activity)
        db.session.commit()
        
        # Generate OTP and send via SMS/Email
        from helpers.custom.utils import generate_otp_with_expiry
        from helpers.custom.sms_service import SMSService
        
        otp_data = generate_otp_with_expiry(length=6, expiry_minutes=15)
        
        # Store OTP in cache
        cache.set(f"verification_otp:{user.id}", {
            "otp_hash": otp_data["otp_hash"],
            "expires_at": otp_data["expires_at_iso"]
        }, ttl=900)  # 15 minutes
        
        # Send OTP via SMS
        sms_sent = SMSService.send_otp(str(user.phoneNumber), otp_data["otp"], purpose="account verification")
        
        # Also send via Email for fallback
        EmailService.send_otp_email(
            str(user.email),
            str(user.firstName),
            otp_data["otp"],
            purpose="Account Verification"
        )
        
        # Generate tokens (optional, user might need to verify first, but let's provide them)
        access_token = TokenManager.generate_access_token(str(user.id))
        refresh_token = TokenManager.generate_refresh_token(str(user.id))
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Account created successfully. Please verify your account with the OTP sent to your phone and email.",
                "code": 201,
                "data": {
                    "user": user.to_dict(include_sensitive=True),
                    "accessToken": access_token,
                    "refreshToken": refresh_token,
                    "verificationRequired": True
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Registration error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred during registration",
                "code": 500
            }
        }), 500


@auth_bp.route('/login', methods=['POST'])
def login():
    """User login"""
    try:
        data = request.get_json()
        
        email = data.get('email', '').lower().strip()
        password = data.get('password', '')
        
        if not email or not password:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Email and password are required",
                    "code": 400
                }
            }), 400
        
        # Check brute force protection
        client_ip = get_client_ip()
        brute_force = BruteForceProtection(cache.redis) if cache.redis else None
        
        if brute_force and brute_force.is_locked_out(email):
            remaining = brute_force.get_lockout_remaining(email)
            return jsonify({
                "error": {
                    "status": "LOCKED_OUT",
                    "message": f"Account temporarily locked. Try again in {remaining // 60} minutes.",
                    "code": 429
                }
            }), 429
        
        # Find user
        user = User.query.filter_by(email=email).first()
        
        if not user or not PasswordSecurity.verify_password(password, user.hPassword):
            # Record failed attempt
            if brute_force:
                attempts = brute_force.record_failed_attempt(email)
                remaining_attempts = 5 - attempts
                
                if remaining_attempts <= 0:
                    return jsonify({
                        "error": {
                            "status": "LOCKED_OUT",
                            "message": "Too many failed attempts. Account locked for 30 minutes.",
                            "code": 429
                        }
                    }), 429
            
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Invalid email or password",
                    "code": 401
                }
            }), 401
        
        # Check if user is active
        if not user.isActive:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Account is deactivated",
                    "code": 403
                }
            }), 403
        
        if user.isSuspended:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Account is suspended. Please contact campuzon support.",
                    "code": 403
                }
            }), 403
            
        # Check if account is verified
        if not user.emailVerified:
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "ACCOUNT_NOT_VERIFIED",
                    "code": 401,
                    "data": {
                        "userId": str(user.id),
                        "email": user.email,
                        "phoneNumber": user.phoneNumber
                    }
                }
            }), 401
        
        # Clear failed attempts
        if brute_force:
            brute_force.clear_failed_attempts(email)
        
        # Update last login
        user.lastLogin = datetime.utcnow()
        db.session.commit()
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":"LOGIN",
            "ipAddress":client_ip,
            "userAgent":get_user_agent()
        })
        db.session.add(activity)
        db.session.commit()
        
        # Generate tokens
        access_token = TokenManager.generate_access_token(
            str(user.id),
            additional_claims={"isOwner": user.isOwner}
        )
        refresh_token = TokenManager.generate_refresh_token(str(user.id))
        
        # Initialize last activity timestamp for sliding session
        from datetime import timedelta
        inactivity_timeout = current_app.config.get("SESSION_INACTIVITY_TIMEOUT", timedelta(hours=1))
        cache.set(f"user_last_activity:{user.id}", datetime.utcnow().isoformat(), ttl=int(inactivity_timeout.total_seconds()) + 60)
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Login successful",
                "code": 200,
                "data": {
                    "user": user.to_dict(include_sensitive=True),
                    "accessToken": access_token,
                    "refreshToken": refresh_token
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Login error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred during login",
                "code": 500
            }
        }), 500


@auth_bp.route('/logout', methods=['POST'])
def logout():
    """User logout - invalidate JWT tokens"""
    try:
        # Get the current token from request
        token = TokenManager.get_token_from_request()
        
        if not token:
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "No token provided",
                    "code": 401
                }
            }), 401
        
        # Decode token to get user info for logging
        payload = TokenManager.decode_token(token)
        user_id = payload.get('sub') if payload else None
        
        # Blacklist the current access token
        TokenManager.blacklist_token(token)
        
        # Also blacklist the refresh token if provided
        try:
            data = request.get_json(silent=True) or {}
        except Exception:
            data = {}
        refresh_token = data.get('refreshToken')
        if refresh_token:
            TokenManager.blacklist_token(refresh_token)
        
        # Log activity if we have user_id
        if user_id:
            activity = UserActivity(**{
                "userID":user_id,
                "action":"LOGOUT",
                "description":"User logged out - tokens invalidated",
                "ipAddress":get_client_ip(),
                "userAgent":get_user_agent()
            }
                
            )
            db.session.add(activity)
            db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "message": "Logged out successfully. Tokens have been invalidated."
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Logout error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@auth_bp.route('/refresh', methods=['POST'])
def refresh_token():
    """Refresh access token"""
    try:
        data = request.get_json()
        refresh_token = data.get('refreshToken')
        
        if not refresh_token:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Refresh token is required",
                    "code": 400
                }
            }), 400
        
        # Decode refresh token
        payload = TokenManager.decode_token(refresh_token)
        if not payload or payload.get('type') != TokenManager.TOKEN_TYPE_REFRESH:
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Invalid or expired refresh token",
                    "code": 401
                }
            }), 401
        
        # Get user
        user = User.query.get(payload['sub'])
        if not user or not user.isActive:
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "User not found or inactive",
                    "code": 401
                }
            }), 401
        
        # Generate new access token
        access_token = TokenManager.generate_access_token(
            str(user.id),
            additional_claims={"isOwner": user.isOwner}
        )
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Token refreshed",
                "code": 200,
                "data": {
                    "accessToken": access_token
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Token refresh error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@auth_bp.route('/forgot-password', methods=['POST'])
def forgot_password():
    """Request password reset"""
    try:
        data = request.get_json()
        email = data.get('email', '').lower().strip()
        
        if not email:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Email is required",
                    "code": 400
                }
            }), 400
        
        # Always return success to prevent email enumeration
        user = User.query.filter_by(email=email).first()
        
        if user:
            reset_token = TokenManager.generate_reset_token(str(user.id))
            reset_link = f"{current_app.config.get('FRONTEND_URL', '')}/reset-password?token={reset_token}"
            EmailService.send_password_reset_email(
                user.email,
                user.firstName,
                reset_link
            )
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "If an account exists with this email, you will receive a password reset link.",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Forgot password error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@auth_bp.route('/reset-password', methods=['POST'])
def reset_password():
    """Reset password with token"""
    try:
        data = request.get_json()
        token = data.get('token')
        new_password = data.get('password')
        
        if not token or not new_password:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Token and new password are required",
                    "code": 400
                }
            }), 400
        
        # Validate password
        is_valid, error_msg = PasswordSecurity.validate_password(new_password)
        if not is_valid:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": error_msg,
                    "code": 400
                }
            }), 400
        
        # Decode token
        payload = TokenManager.decode_token(token)
        if not payload or payload.get('type') != TokenManager.TOKEN_TYPE_RESET:
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Invalid or expired reset token",
                    "code": 401
                }
            }), 401
        
        # Get user
        user = User.query.get(payload['sub'])
        if not user:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "User not found",
                    "code": 404
                }
            }), 404
        
        # Update password
        user.hPassword = PasswordSecurity.hash_password(new_password)
        user.lastPasswordChange = datetime.utcnow()
        db.session.commit()
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":"PASSWORD_RESET",
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent()
        }
            
        )
        db.session.add(activity)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Password reset successful. Please login with your new password.",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Reset password error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@auth_bp.route('/verify-email', methods=['GET'])
def verify_email():
    """Verify email via link click (GET) — verifies user and redirects to home page"""
    frontend_url = current_app.config.get('FRONTEND_URL', 'https://campuzon.me')
    try:
        token = request.args.get('token')
        
        if not token:
            return redirect(f"{frontend_url}?verified=error&reason=missing_token")
        
        # Decode token
        payload = TokenManager.decode_token(token)
        if not payload or payload.get('type') != TokenManager.TOKEN_TYPE_VERIFICATION:
            return redirect(f"{frontend_url}?verified=error&reason=invalid_token")
        
        # Get user
        user = User.query.get(payload['sub'])
        if not user:
            return redirect(f"{frontend_url}?verified=error&reason=user_not_found")
        
        # Already verified
        if user.emailVerified:
            return redirect(f"{frontend_url}?verified=already")
        
        # Update verification status
        user.emailVerified = True
        user.isVerified = user.emailVerified and user.phoneVerified
        db.session.commit()
        
        return redirect(f"{frontend_url}?verified=success")
        
    except Exception as e:
        logger.error(f"Email verification error: {e}")
        return redirect(f"{frontend_url}?verified=error&reason=server_error")


@auth_bp.route('/verify-email', methods=['POST'])
def verify_email_post():
    """Verify email with token (API endpoint)"""
    try:
        data = request.get_json()
        token = data.get('token')
        
        if not token:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Token is required",
                    "code": 400
                }
            }), 400
        
        # Decode token
        payload = TokenManager.decode_token(token)
        if not payload or payload.get('type') != TokenManager.TOKEN_TYPE_VERIFICATION:
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Invalid or expired verification token",
                    "code": 401
                }
            }), 401
        
        # Get user
        user = User.query.get(payload['sub'])
        if not user:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "User not found",
                    "code": 404
                }
            }), 404
        
        # Update verification status
        user.emailVerified = True
        user.isVerified = user.emailVerified and user.phoneVerified
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Email verified successfully",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Email verification error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


# ============================================
# OAuth / Social Login Routes
# ============================================

@auth_bp.route('/oauth/google', methods=['POST'])
def google_oauth():
    """
    Authenticate with Google OAuth
    Expects the Google ID token from the frontend (after user signs in with Google)
    """
    try:
        from google.oauth2 import id_token
        from google.auth.transport import requests as google_requests
        
        data = request.get_json()
        id_token_str = data.get('idToken')
        
        if not id_token_str:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Google ID token is required",
                    "code": 400
                }
            }), 400
        
        # Verify the Google ID token
        try:
            google_client_id = current_app.config.get('GOOGLE_CLIENT_ID')
            if not google_client_id:
                logger.error("Google OAuth not configured")
                return jsonify({
                    "error": {
                        "status": "SERVER_ERROR",
                        "message": "Google OAuth not configured",
                        "code": 500
                    }
                }), 500
            
            idinfo = id_token.verify_oauth2_token(
                id_token_str,
                google_requests.Request(),
                google_client_id
            )
            
            # Verify issuer
            if idinfo['iss'] not in ['accounts.google.com', 'https://accounts.google.com']:
                return jsonify({
                    "error": {
                        "status": "UNAUTHORIZED",
                        "message": "Invalid token issuer",
                        "code": 401
                    }
                }), 401
            
            # Extract user info from Google token
            google_user_id = idinfo['sub']
            email = idinfo.get('email')
            email_verified = idinfo.get('email_verified', False)
            first_name = idinfo.get('given_name', '')
            last_name = idinfo.get('family_name', '')
            profile_image = idinfo.get('picture')
            
            if not email:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Email not provided by Google",
                        "code": 400
                    }
                }), 400
            
        except ValueError as e:
            logger.error(f"Google token verification failed: {e}")
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Invalid Google token",
                    "code": 401
                }
            }), 401
        
        # Check if user exists with this Google ID
        user = User.query.filter_by(
            authProvider='google',
            authProviderID=google_user_id
        ).first()
        
        if not user:
            # Check if user exists with this email (might have registered with email)
            user = User.query.filter_by(email=email.lower()).first()
            
            if user:
                # Link Google account to existing user
                if user.authProvider and user.authProvider != 'google':
                    return jsonify({
                        "error": {
                            "status": "CONFLICT",
                            "message": f"This email is already linked to a {user.authProvider} account",
                            "code": 409
                        }
                    }), 409
                
                user.authProvider = 'google'
                user.authProviderID = google_user_id
                if profile_image and not user.profileImage:
                    user.profileImage = profile_image
            else:
                # New user via Google - return partial data for registration completion
                return jsonify({
                    "success": {
                        "status": "OK",
                        "code": 200,
                        "data": {
                            "isNewUser": True,
                            "provider": "google",
                            "providerUserID": google_user_id,
                            "email": email,
                            "firstName": first_name,
                            "lastName": last_name,
                            "profileImage": profile_image,
                            "emailVerified": email_verified,
                            "message": "Please complete registration with institution and phone number"
                        }
                    }
                }), 200
        
        # User exists - log them in
        if not user.isActive:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Account is deactivated",
                    "code": 403
                }
            }), 403
        
        if user.isSuspended:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Account is suspended",
                    "code": 403
                }
            }), 403
        
        # Update last login
        user.lastLogin = datetime.utcnow()
        if email_verified and not user.emailVerified:
            user.emailVerified = True
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":"LOGIN_GOOGLE",
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent()
        })
        db.session.add(activity)
        db.session.commit()
        
        # Generate tokens
        access_token = TokenManager.generate_access_token(str(user.id))
        refresh_token = TokenManager.generate_refresh_token(str(user.id))
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "isNewUser": False,
                    "user": user.to_dict(include_sensitive=True),
                    "accessToken": access_token,
                    "refreshToken": refresh_token
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Google OAuth error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred during Google authentication",
                "code": 500
            }
        }), 500


@auth_bp.route('/oauth/apple', methods=['POST'])
def apple_oauth():
    """
    Authenticate with Apple Sign In
    Expects the Apple identity token from the frontend
    """
    try:
        import jwt as pyjwt
        import requests as http_requests
        
        data = request.get_json()
        identity_token = data.get('identityToken')
        authorization_code = data.get('authorizationCode')  # Optional, for server-side verification
        user_data = data.get('user')  # Only provided on first sign-in
        
        if not identity_token:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Apple identity token is required",
                    "code": 400
                }
            }), 400
        
        # Verify the Apple identity token
        try:
            # Fetch Apple's public keys
            apple_keys_url = "https://appleid.apple.com/auth/keys"
            keys_response = http_requests.get(apple_keys_url)
            apple_keys = keys_response.json()['keys']
            
            # Decode token header to get key ID
            unverified_header = pyjwt.get_unverified_header(identity_token)
            kid = unverified_header.get('kid')
            
            # Find matching key
            apple_key = None
            for key in apple_keys:
                if key['kid'] == kid:
                    apple_key = key
                    break
            
            if not apple_key:
                return jsonify({
                    "error": {
                        "status": "UNAUTHORIZED",
                        "message": "Apple public key not found",
                        "code": 401
                    }
                }), 401
            
            # Convert JWK to public key
            from jwt.algorithms import RSAAlgorithm
            public_key = RSAAlgorithm.from_jwk(apple_key)
            
            # Verify and decode the token
            apple_client_id = current_app.config.get('APPLE_CLIENT_ID')
            if not apple_client_id:
                logger.error("Apple OAuth not configured")
                return jsonify({
                    "error": {
                        "status": "SERVER_ERROR",
                        "message": "Apple OAuth not configured",
                        "code": 500
                    }
                }), 500
            
            decoded_token = pyjwt.decode(
                identity_token,
                public_key,
                algorithms=['RS256'],
                audience=apple_client_id,
                issuer='https://appleid.apple.com'
            )
            
            # Extract user info
            apple_user_id = decoded_token['sub']
            email = decoded_token.get('email')
            email_verified = decoded_token.get('email_verified', 'false') == 'true'
            
            # Apple only provides name on first sign-in
            first_name = ''
            last_name = ''
            if user_data:
                name_info = user_data.get('name', {})
                first_name = name_info.get('firstName', '')
                last_name = name_info.get('lastName', '')
            
        except pyjwt.ExpiredSignatureError:
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Apple token has expired",
                    "code": 401
                }
            }), 401
        except pyjwt.InvalidTokenError as e:
            logger.error(f"Apple token verification failed: {e}")
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Invalid Apple token",
                    "code": 401
                }
            }), 401
        
        # Check if user exists with this Apple ID
        user = User.query.filter_by(
            authProvider='apple',
            authProviderID=apple_user_id
        ).first()
        
        if not user and email:
            # Check if user exists with this email
            user = User.query.filter_by(email=email.lower()).first()
            
            if user:
                # Link Apple account to existing user
                if user.authProvider and user.authProvider != 'apple':
                    return jsonify({
                        "error": {
                            "status": "CONFLICT",
                            "message": f"This email is already linked to a {user.authProvider} account",
                            "code": 409
                        }
                    }), 409
                
                user.authProvider = 'apple'
                user.authProviderID = apple_user_id
        
        if not user:
            # New user via Apple - return partial data for registration completion
            return jsonify({
                "success": {
                    "status": "OK",
                    "code": 200,
                    "data": {
                        "isNewUser": True,
                        "provider": "apple",
                        "providerUserID": apple_user_id,
                        "email": email,
                        "firstName": first_name,
                        "lastName": last_name,
                        "emailVerified": email_verified,
                        "message": "Please complete registration with institution and phone number"
                    }
                }
            }), 200
        
        # User exists - log them in
        if not user.isActive:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Account is deactivated",
                    "code": 403
                }
            }), 403
        
        if user.isSuspended:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Account is suspended",
                    "code": 403
                }
            }), 403
        
        # Update last login
        user.lastLogin = datetime.utcnow()
        if email_verified and not user.emailVerified:
            user.emailVerified = True
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":"LOGIN_APPLE",
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent()
        })
        db.session.add(activity)
        db.session.commit()
        
        # Generate tokens
        access_token = TokenManager.generate_access_token(str(user.id))
        refresh_token = TokenManager.generate_refresh_token(str(user.id))
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "isNewUser": False,
                    "user": user.to_dict(include_sensitive=True),
                    "accessToken": access_token,
                    "refreshToken": refresh_token
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Apple OAuth error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred during Apple authentication",
                "code": 500
            }
        }), 500


@auth_bp.route('/oauth/complete-registration', methods=['POST'])
def complete_oauth_registration():
    """
    Complete registration for OAuth users
    Called after Google/Apple sign-in for new users who need to provide additional info
    """
    try:
        data = request.get_json()
        
        # Validate required fields
        required_fields = ['provider', 'providerUserID', 'email', 'firstName', 'lastName', 'phoneNumber', 'institutionID']
        for field in required_fields:
            if not data.get(field):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"{field} is required",
                        "code": 400
                    }
                }), 400
        
        provider = data['provider'].lower()
        if provider not in ['google', 'apple']:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid provider. Must be 'google' or 'apple'",
                    "code": 400
                }
            }), 400
        
        email = InputSanitizer.sanitize_email(data['email'])
        phone = InputSanitizer.sanitize_phone(data['phoneNumber'])
        
        if not validate_email(email):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid email format",
                    "code": 400
                }
            }), 400
        
        if not validate_phone(phone):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid phone number",
                    "code": 400
                }
            }), 400
        
        # Check if user already exists
        existing_user = User.query.filter(
            (User.email == email) | (User.phoneNumber == phone)
        ).first()
        
        if existing_user:
            field = "email" if existing_user.email == email else "phone number"
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": f"User with this {field} already exists",
                    "code": 409
                }
            }), 409
        
        # Check if OAuth account already registered
        existing_oauth = User.query.filter_by(
            authProvider=provider,
            authProviderID=data['providerUserID']
        ).first()
        
        if existing_oauth:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "This social account is already registered",
                    "code": 409
                }
            }), 409
        
        # Verify institution exists
        institution = Institution.query.get(data['institutionID'])
        if not institution:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Institution not found",
                    "code": 404
                }
            }), 404
        
        # Create user
        user = User(**{
            "firstName":InputSanitizer.sanitize_string(data['firstName']),
            "lastName":InputSanitizer.sanitize_string(data['lastName']),
            "displayName":data.get('displayName', f"{data['firstName']} {data['lastName'][0]}."),
            "email":email,
            "phoneNumber":phone,
            "hPassword":None,  # No password for OAuth users
            "profileImage":data.get('profileImage'),
            "authProvider":provider,
            "authProviderID":data['providerUserID'],
            "institutionID":data['institutionID'],
            "hallID":data.get('hallID'),
            "isActive":True,
            "isVerified":False,
            "emailVerified":data.get('emailVerified', False)
        })
        
        db.session.add(user)
        db.session.commit()
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":f"REGISTER_{provider.upper()}",
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent()
        })
        db.session.add(activity)
        db.session.commit()
        
        # Generate tokens
        access_token = TokenManager.generate_access_token(str(user.id))
        refresh_token = TokenManager.generate_refresh_token(str(user.id))
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Account created successfully",
                "code": 201,
                "data": {
                    "user": user.to_dict(include_sensitive=True),
                    "accessToken": access_token,
                    "refreshToken": refresh_token
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"OAuth registration completion error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred during registration",
                "code": 500
            }
        }), 500
@auth_bp.route('/verify-otp', methods=['POST'])
def verify_otp_route():
    """Verify account using OTP"""
    try:
        data = request.get_json()
        user_id = data.get('userId')
        otp_code = data.get('otp', '').strip()
        
        if not user_id or not otp_code:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "User ID and OTP are required",
                    "code": 400
                }
            }), 400
        
        # Get user
        user = User.query.get(user_id)
        if not user:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "User not found",
                    "code": 404
                }
            }), 404
        
        if user.emailVerified:
            return jsonify({
                "success": {
                    "status": "OK",
                    "message": "Account already verified",
                    "code": 200
                }
            }), 200
        
        # Get OTP from cache
        from helpers.custom.utils import verify_otp as verify_otp_func
        cache_key = f"verification_otp:{user_id}"
        otp_data = cache.get(cache_key)
        
        if not otp_data:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "OTP expired or not found. Please request a new one.",
                    "code": 404
                }
            }), 404
        
        # Verify OTP
        expires_at = datetime.fromisoformat(otp_data["expires_at"])
        verification_result = verify_otp_func(otp_code, otp_data["otp_hash"], expires_at)
        
        if not verification_result["valid"]:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": verification_result["error"],
                    "code": 400
                }
            }), 400
        
        # Mark as verified
        user.emailVerified = True
        user.phoneVerified = True
        user.isVerified = True
        db.session.commit()
        
        # Clear OTP from cache
        cache.delete(cache_key)
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":"ACCOUNT_VERIFIED",
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent()
        })
        db.session.add(activity)
        db.session.commit()
        
        # Generate new tokens
        access_token = TokenManager.generate_access_token(str(user.id))
        refresh_token = TokenManager.generate_refresh_token(str(user.id))
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Account verified successfully",
                "code": 200,
                "data": {
                    "user": user.to_dict(include_sensitive=True),
                    "accessToken": access_token,
                    "refreshToken": refresh_token
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"OTP verification error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred during verification",
                "code": 500
            }
        }), 500


@auth_bp.route('/resend-otp', methods=['POST'])
def resend_otp_route():
    """Resend verification OTP"""
    try:
        data = request.get_json()
        user_id = data.get('userId')
        
        if not user_id:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "User ID is required",
                    "code": 400
                }
            }), 400
        
        # Get user
        user = User.query.get(user_id)
        if not user:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "User not found",
                    "code": 404
                }
            }), 404
        
        if user.emailVerified:
            return jsonify({
                "error": {
                    "status": "BAD_REQUEST",
                    "message": "Account already verified",
                    "code": 400
                }
            }), 400
        
        # Generate new OTP
        from helpers.custom.utils import generate_otp_with_expiry
        from helpers.custom.sms_service import SMSService
        
        otp_data = generate_otp_with_expiry(length=6, expiry_minutes=15)
        
        # Store OTP in cache
        cache.set(f"verification_otp:{user.id}", {
            "otp_hash": otp_data["otp_hash"],
            "expires_at": otp_data["expires_at_iso"]
        }, ttl=300)  # Throttling resend to 5 minutes between requests
        
        # Set a separate TTL for the actual OTP (15 mins) but use the same key for throttling if we want, 
        # actually let's just use 900 for TTL.
        cache.set(f"verification_otp:{user.id}", {
            "otp_hash": otp_data["otp_hash"],
            "expires_at": otp_data["expires_at_iso"]
        }, ttl=900)
        
        # Send OTP via SMS
        SMSService.send_otp(user.phoneNumber, otp_data["otp"], purpose="account verification")
        
        # Also send via Email
        EmailService.send_otp_email(
            user.email,
            user.firstName,
            otp_data["otp"],
            purpose="Account Verification"
        )
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "OTP resent successfully",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Resend OTP error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
