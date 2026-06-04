"""
User Profile Routes
Authenticated user profile management
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
import logging

from helpers.extensions.database import db
from helpers.extensions.cache import cache
from helpers.custom.utils import (
    validate_email, validate_phone, get_client_ip, get_user_agent,
    generate_otp_with_expiry, verify_otp, validate_uuid, is_valid_ghana_post
)
from helpers.custom.file_upload import FileUploadService
from helpers.custom.sms_service import SMSService
from helpers.custom.totp_service import (
    generate_totp_secret, confirm_totp_setup,
    verify_totp_code, disable_totp
)
from helpers.custom.push_service import register_fcm_token, unregister_fcm_token
from security.auth import jwt_required, PasswordSecurity, TokenManager, InputSanitizer
from models.users import User, UserActivity, Institution, Hall, Address, AddressType, PaymentMethod

logger = logging.getLogger(__name__)

profile_bp = Blueprint('profile', __name__, url_prefix='/api/v1/user')


@profile_bp.route('/me', methods=['GET'])
@jwt_required
def get_profile():
    """Get current user's profile"""
    try:
        user = g.current_user
        
        # Include institution and hall info
        user_data = user.to_dict(include_sensitive=True)
        
        if user.institution:
            user_data["institution"] = user.institution.to_dict()
        if user.hall:
            user_data["residence"] = user.hall.to_dict() if user.hall else user.address.to_dict()
        
        # Get store info if any exists (even if pending)
        from models.store import Store
        store = Store.query.filter_by(ownerID=user.id).first()
        if store:
            user_data["store"] = store.to_dict(include_sensitive=True)
            user_data["storeStatus"] = store.status.value
            user_data["storeId"] = str(store.id)
        else:
            user_data["storeStatus"] = None
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "user": user_data
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get profile error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me', methods=['PATCH'])
@jwt_required
def update_profile():
    """Update current user's profile"""
    try:
        user = g.current_user
        data = request.get_json()
        
        # Allowed fields to update
        allowed_fields = ['firstName', 'lastName', 'displayName']
        
        for field in allowed_fields:
            if field in data and data[field] is not None:
                setattr(user, field, InputSanitizer.sanitize_string(data[field]))
        
        # Handle hallID separately - user selects from available halls or clears it
        if 'hallID' in data:
            if data['hallID'] is None or data['hallID'] == "":
                user.hallID = None
            else:
                if not validate_uuid(data['hallID']):
                    return jsonify({
                        "error": {
                            "status": "VALIDATION_ERROR",
                            "message": "Invalid hall ID format",
                            "code": 400
                        }
                    }), 400
                
                # Verify hall exists and belongs to user's institution
                hall = Hall.query.filter_by(
                    id=data['hallID'],
                    institutionID=user.institutionID,
                    isActive=True
                ).first()
                
                if not hall:
                    return jsonify({
                        "error": {
                            "status": "VALIDATION_ERROR",
                            "message": "Invalid hall. Please select a hall from your institution.",
                            "code": 400
                        }
                    }), 400
                
                user.hallID = hall.id
        
        db.session.commit()
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":"PROFILE_UPDATE",
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent()
        })
        db.session.add(activity)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Profile updated successfully",
                "code": 200,
                "data": {
                    "user": user.to_dict(include_sensitive=True)
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Update profile error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/avatar', methods=['POST'])
@jwt_required
def upload_avatar():
    """Upload profile image"""
    try:
        user = g.current_user
        
        if 'file' not in request.files:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "No file provided",
                    "code": 400
                }
            }), 400
        
        file = request.files['file']
        
        # Upload to ImgHippo
        upload_result = FileUploadService.upload_image(
            file,
            folder="avatars"
        )
        
        if not upload_result["success"]:
            return jsonify({
                "error": {
                    "status": "UPLOAD_ERROR",
                    "message": upload_result["error"],
                    "code": 400
                }
            }), 400
        
        # Update user profile
        user.profileImage = upload_result["url"]
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Profile image updated",
                "code": 200,
                "data": {
                    "profileImage": upload_result["url"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Upload avatar error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/avatar', methods=['DELETE'])
@jwt_required
def remove_avatar():
    """Remove profile image"""
    try:
        user = g.current_user
        user.profileImage = None
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Profile image removed",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Remove avatar error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/password', methods=['PUT'])
@jwt_required
def change_password():
    """Change user password"""
    try:
        user = g.current_user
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
        
        # Verify current password
        if not PasswordSecurity.verify_password(current_password, user.hPassword):
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Current password is incorrect",
                    "code": 401
                }
            }), 401
        
        # Validate new password
        is_valid, error_msg = PasswordSecurity.validate_password(new_password)
        if not is_valid:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": error_msg,
                    "code": 400
                }
            }), 400
        
        # Update password
        user.hPassword = PasswordSecurity.hash_password(new_password)
        user.lastPasswordChange = datetime.utcnow()
        db.session.commit()
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":"PASSWORD_CHANGE",
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent()
        })
        db.session.add(activity)
        db.session.commit()
        
        # Invalidate cache if needed
        cache.delete_pattern(f"user_sessions:{user.id}:*")
        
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
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/email', methods=['PUT'])
@jwt_required
def change_email():
    """Request email change"""
    try:
        user = g.current_user
        data = request.get_json()
        
        new_email = InputSanitizer.sanitize_email(data.get('email', ''))
        password = data.get('password')
        
        if not new_email or not password:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Email and password are required",
                    "code": 400
                }
            }), 400
        
        if not validate_email(new_email):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid email format",
                    "code": 400
                }
            }), 400
        
        # Verify password
        if not PasswordSecurity.verify_password(password, user.hPassword):
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Password is incorrect",
                    "code": 401
                }
            }), 401
        
        # Check if email already in use
        existing = User.query.filter_by(email=new_email).first()
        if existing:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "Email already in use",
                    "code": 409
                }
            }), 409
        
        # Generate verification token and send email
        from helpers.custom.email_service import EmailService
        from flask import current_app
        
        verification_token = TokenManager.generate_verification_token(
            str(user.id),
            purpose="email_change"
        )
        
        # Store new email in cache temporarily
        cache.set(f"email_change:{user.id}", new_email, ttl=3600)
        
        verification_link = f"{current_app.config.get('FRONTEND_URL', '')}/verify-email-change?token={verification_token}"
        EmailService.send_email_change_verification(
            new_email,
            user.firstName,
            verification_link
        )
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Verification email sent to new address",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Change email error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/phone', methods=['PUT'])
@jwt_required
def change_phone():
    """Request phone number change"""
    try:
        user = g.current_user
        data = request.get_json()
        
        new_phone = InputSanitizer.sanitize_phone(data.get('phoneNumber', ''))
        password = data.get('password')
        
        if not new_phone or not password:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Phone number and password are required",
                    "code": 400
                }
            }), 400
        
        if not validate_phone(new_phone):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid phone number",
                    "code": 400
                }
            }), 400
        
        # Verify password
        if not PasswordSecurity.verify_password(password, user.hPassword):
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Password is incorrect",
                    "code": 401
                }
            }), 401
        
        # Check if phone already in use
        existing = User.query.filter_by(phoneNumber=new_phone).first()
        if existing:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "Phone number already in use",
                    "code": 409
                }
            }), 409
        
        # Generate OTP and send to new phone number
        otp_data = generate_otp_with_expiry(length=6, expiry_minutes=10)
        
        # Store OTP data and new phone in cache
        cache_key = f"phone_change:{user.id}"
        cache.set(cache_key, {
            "new_phone": new_phone,
            "otp_hash": otp_data["otp_hash"],
            "expires_at": otp_data["expires_at_iso"]
        }, ttl=600)  # 10 minutes
        
        # Send OTP to the NEW phone number
        sms_sent = SMSService.send_otp(new_phone, otp_data["otp"], purpose="phone change")
        
        if not sms_sent:
            logger.warning(f"Failed to send OTP SMS to {new_phone}")
            # Still allow proceeding - they can request resend
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":"PHONE_CHANGE_REQUESTED",
            "description":f"Phone change requested to {new_phone[:6]}***",
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent()
        })
        db.session.add(activity)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "OTP sent to your new phone number. Please verify to complete the change.",
                "code": 200,
                "data": {
                    "phoneNumberMasked": new_phone[:6] + "****" + new_phone[-2:],
                    "expiresInMinutes": 10
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Change phone error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/phone/verify', methods=['POST'])
@jwt_required
def verify_phone_change():
    """Verify OTP and complete phone number change"""
    try:
        user = g.current_user
        data = request.get_json()
        
        otp_code = data.get('otp', '').strip()
        
        if not otp_code or len(otp_code) != 6:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Valid 6-digit OTP is required",
                    "code": 400
                }
            }), 400
        
        # Get pending phone change from cache
        cache_key = f"phone_change:{user.id}"
        pending_change = cache.get(cache_key)
        
        if not pending_change:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "No pending phone change request. Please request a new OTP.",
                    "code": 404
                }
            }), 404
        
        # Verify OTP
        expires_at = datetime.fromisoformat(pending_change["expires_at"])
        verification_result = verify_otp(otp_code, pending_change["otp_hash"], expires_at)
        
        if not verification_result["valid"]:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": verification_result["error"],
                    "code": 400
                }
            }), 400
        
        # Update phone number
        old_phone = user.phoneNumber
        new_phone = pending_change["new_phone"]
        
        user.phoneNumber = new_phone
        user.phoneVerified = True
        db.session.commit()
        
        # Clear cache
        cache.delete(cache_key)
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":"PHONE_CHANGE_COMPLETED",
            "description":f"Phone changed from {old_phone[:6]}*** to {new_phone[:6]}***",
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent()
        })
        db.session.add(activity)
        db.session.commit()
        
        # Send confirmation SMS to both old and new numbers
        SMSService.send_sms(
            [old_phone], 
            f"Campuzon: Your phone number has been changed. If you didn't do this, contact support immediately."
        )
        SMSService.send_sms(
            [new_phone],
            f"Campuzon: Your phone number has been successfully verified and updated."
        )
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Phone number updated successfully",
                "code": 200,
                "data": {
                    "phoneNumber": new_phone,
                    "phoneVerified": True
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Verify phone change error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/phone/resend-otp', methods=['POST'])
@jwt_required
def resend_phone_otp():
    """Resend OTP for phone change verification"""
    try:
        user = g.current_user
        
        # Get pending phone change from cache
        cache_key = f"phone_change:{user.id}"
        pending_change = cache.get(cache_key)
        
        if not pending_change:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "No pending phone change request. Please request a phone change first.",
                    "code": 404
                }
            }), 404
        
        new_phone = pending_change["new_phone"]
        
        # Generate new OTP
        otp_data = generate_otp_with_expiry(length=6, expiry_minutes=10)
        
        # Update cache with new OTP
        cache.set(cache_key, {
            "new_phone": new_phone,
            "otp_hash": otp_data["otp_hash"],
            "expires_at": otp_data["expires_at_iso"]
        }, ttl=600)  # 10 minutes
        
        # Send OTP
        sms_sent = SMSService.send_otp(new_phone, otp_data["otp"], purpose="phone change")
        
        if not sms_sent:
            return jsonify({
                "error": {
                    "status": "SERVICE_UNAVAILABLE",
                    "message": "Failed to send OTP. Please try again later.",
                    "code": 503
                }
            }), 503
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "OTP resent successfully",
                "code": 200,
                "data": {
                    "phoneNumberMasked": new_phone[:6] + "****" + new_phone[-2:],
                    "expiresInMinutes": 10
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Resend phone OTP error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/activity', methods=['GET'])
@jwt_required
def get_activity():
    """Get user's recent activity log"""
    try:
        user = g.current_user
        
        from helpers.custom.utils import get_pagination_from_request
        pagination = get_pagination_from_request()
        
        activities = UserActivity.query.filter_by(
            userID=user.id
        ).order_by(
            UserActivity.dateCreated.desc()
        ).limit(pagination.per_page).offset(pagination.offset).all()
        
        total = UserActivity.query.filter_by(userID=user.id).count()
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "activities": [
                        {
                            "id": str(a.id),
                            "action": a.action,
                            "description": a.description,
                            "ipAddress": a.ipAddress[:8] + "***" if a.ipAddress else None,
                            "userAgent": a.userAgent if a.userAgent else None,
                            "dateCreated": a.dateCreated.isoformat() if a.dateCreated else None
                        }
                        for a in activities
                    ],
                    "pagination": pagination.get_metadata(total)
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get activity error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/deactivate', methods=['POST'])
@jwt_required
def deactivate_account():
    """Deactivate user account"""
    try:
        user = g.current_user
        data = request.get_json()
        
        password = data.get('password')
        reason = data.get('reason', '')
        
        if not password:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Password is required",
                    "code": 400
                }
            }), 400
        
        # Verify password
        if not PasswordSecurity.verify_password(password, user.hPassword):
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Password is incorrect",
                    "code": 401
                }
            }), 401
        
        # Deactivate account
        user.isActive = False
        db.session.commit()
        
        # Log activity
        activity = UserActivity(**{
            "userID":user.id,
            "action":"ACCOUNT_DEACTIVATED",
            "description":reason[:500] if reason else None,
            "ipAddress":get_client_ip(),
            "userAgent":get_user_agent()
        })
        db.session.add(activity)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Account deactivated successfully",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Deactivate account error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


# Institution/Hall endpoints
@profile_bp.route('/institutions', methods=['GET'])
def get_institutions():
    """Get all active institutions"""
    try:
        institutions = Institution.query.filter_by(isActive=True).all()
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "institutions": [i.to_dict() for i in institutions]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get institutions error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/institutions/<institution_id>/halls', methods=['GET'])
def get_halls(institution_id: str):
    """Get halls for an institution"""
    try:
        
        if not validate_uuid(institution_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid institution ID",
                    "code": 400
                }
            }), 400
        
        halls = Hall.query.filter_by(
            institutionID=institution_id,
            isActive=True
        ).all()
        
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
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/addresses', methods=['GET'])
@jwt_required
def get_my_addresses():
    """Get all available addresses provided by non-residents"""
    try:
        user = g.current_user
        
        # Fetch user's personal address book
        addresses = Address.query.filter_by(userID=user.id).order_by(Address.dateCreated.desc()).all()
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "addresses": [a.to_dict() for a in addresses],
                    "defaultAddressId": str(user.addressID) if user.addressID else None
                }
            }
        }), 200 
    
    except Exception as e:
        logger.error(f"Get my addresses error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
    
        
@profile_bp.route('/me/addresses', methods=['POST'])
@jwt_required
def add_address():
    """Add to the list of addresses of a non-resident (Limit: 5)"""
    try:
        user = g.current_user
        data = request.get_json()
        
        # Prevent residents from adding off-campus addresses
        if user.hallID:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "Sorry, you are a resident. Please use your assigned hall as your address.",
                    "code": 400
                }
            }), 400
            
        # Check the limit
        address_count = Address.query.filter_by(userID=user.id).count()
        if address_count >= 5:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "You have reached the maximum limit of 5 saved addresses.",
                    "code": 400
                }
            }), 400
        
        # Validate required fields
        required_fields = ['name', 'gpsLocation', 'type']
        for field in required_fields:
            if not data.get(field):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"'{field}' is required",
                        "code": 400
                    }
                }), 400
                
                
        # check if address is correct
        gps = str(data.get('gpsLocation', '')).upper().strip()
        if not is_valid_ghana_post(gps):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Use valid Ghana Post GPS format. (e.g., GA-123-4567)",
                    "code": 400
                }
            }), 400
        
        # Create the address
        is_first_address = (address_count == 0)
        addr_type_str = str(data.get('type')).lower()
        addr_type = AddressType.HOME if addr_type_str == AddressType.HOME.value else AddressType.OFF_CAMPUS_HOSTEL 
        
        address = Address(**{
            "userID":user.id,
            "name":InputSanitizer.sanitize_string(data.get('name')),
            "gpsLocation":InputSanitizer.sanitize_string(data.get('gpsLocation')),
            "type":addr_type,
            "isDefault":is_first_address
        }
            
        )

        db.session.add(address)
        db.session.flush() # Get the new ID before committing
        
        # Automatically set as default if it's their only address
        if is_first_address:
            user.addressID = address.id

        db.session.commit()

        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Address added successfully",
                "code": 201,
                "data": {
                    "address": address.to_dict()
                }
            }
        }), 201
    
    except Exception as e:
        logger.error(f"Add address error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
        

@profile_bp.route('/me/addresses/<address_id>', methods=['PATCH'])
@jwt_required
def update_address(address_id: str):
    """Update an existing saved address"""
    try:
        user = g.current_user
        data = request.get_json()
        
        if not validate_uuid(address_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid address ID format", "code": 400}}), 400
            
        gps = str(data.get('gpsLocation', '')).upper().strip()
        if not is_valid_ghana_post(gps):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Use valid Ghana Post GPS format. (e.g., GA-123-4567)",
                    "code": 400
                }
            }), 400
        
        address = Address.query.filter_by(id=address_id, userID=user.id).first()
        if not address:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Address not found", "code": 404}}), 404
            
        if data.get('name'):
            address.name = InputSanitizer.sanitize_string(data.get('name'))
        if data.get('gpsLocation'):
            address.gpsLocation = InputSanitizer.sanitize_string(data.get('gpsLocation'))
        if data.get('type'):
            addr_type_str = str(data.get('type')).lower()
            address.type = AddressType.HOME if addr_type_str == AddressType.HOME.value else AddressType.OFF_CAMPUS_HOSTEL 

        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Address updated successfully",
                "code": 200,
                "data": {"address": address.to_dict()}
            }
        }), 200

    except Exception as e:
        logger.error(f"Update address error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@profile_bp.route('/me/addresses/<address_id>', methods=['DELETE'])
@jwt_required
def delete_address(address_id: str):
    """Delete a saved address and handle default fallbacks"""
    try:
        user = g.current_user
        
        if not validate_uuid(address_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid address ID", "code": 400}}), 400
            
        address = Address.query.filter_by(id=address_id, userID=user.id).first()
        if not address:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Address not found", "code": 404}}), 404

        was_default = address.isDefault
        
        db.session.delete(address)
        db.session.commit()
        
        # If the user deleted their default address, assign a new default if possible
        if was_default or str(user.addressID) == address_id:
            next_address = Address.query.filter_by(userID=user.id).first()
            if next_address:
                next_address.isDefault = True
                user.addressID = next_address.id
            else:
                user.addressID = None
            db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Address deleted successfully",
                "code": 200
            }
        }), 200

    except Exception as e:
        logger.error(f"Delete address error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@profile_bp.route('/me/addresses/<address_id>/set-default', methods=['POST'])
@jwt_required
def set_default_address(address_id: str):
    """Set a specific address as the user's default"""
    try:
        user = g.current_user
        
        if not validate_uuid(address_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid address ID", "code": 400}}), 400
            
        address = Address.query.filter_by(id=address_id, userID=user.id).first()
        if not address:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Address not found", "code": 404}}), 404
            
        # Strip default status from all of the user's other addresses
        Address.query.filter_by(userID=user.id).update({"isDefault": False})
        
        # Apply default status to the target address
        address.isDefault = True
        user.addressID = address.id
        
        db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Default address updated",
                "code": 200,
                "data": {"defaultAddressId": str(address.id)}
            }
        }), 200

    except Exception as e:
        logger.error(f"Set default address error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500

@profile_bp.route('/me/available-halls', methods=['GET'])
@jwt_required
def get_my_available_halls():
    """
    Get available halls for the current user's institution.
    This is used when the user wants to update their hall.
    """
    try:
        user = g.current_user
        
        if not user.institutionID:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "You are not associated with any institution",
                    "code": 400
                }
            }), 400
        
        halls = Hall.query.filter_by(
            institutionID=user.institutionID,
            isActive=True
        ).order_by(Hall.name).all()
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "halls": [h.to_dict() for h in halls],
                    "currentHallID": str(user.hallID) if user.hallID else None
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get my available halls error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


# ---------------------------------------------------------------------------
# Two-Factor Authentication (TOTP) endpoints
# ---------------------------------------------------------------------------

@profile_bp.route('/me/2fa/setup', methods=['POST'])
@jwt_required
def setup_2fa():
    """
    Start 2FA setup – generates a TOTP secret and returns the provisioning URI.
    The frontend should render this URI as a QR code for the authenticator app.
    The user must then call /me/2fa/confirm with the first code to activate.
    """
    try:
        user = g.current_user

        if user.twoFactorEnabled:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "Two-factor authentication is already enabled",
                    "code": 409
                }
            }), 409

        secret, provisioning_uri = generate_totp_secret(user)

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "message": "Scan the QR code with your authenticator app, then confirm with a code",
                "data": {
                    "secret": secret,
                    "provisioningUri": provisioning_uri
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"2FA setup error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while setting up 2FA",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/2fa/confirm', methods=['POST'])
@jwt_required
def confirm_2fa():
    """
    Confirm 2FA setup by providing the first TOTP code from the authenticator.
    This activates 2FA on the account.
    """
    try:
        user = g.current_user
        data = request.get_json() or {}

        code = data.get('code', '').strip()
        if not code or len(code) != 6 or not code.isdigit():
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "A valid 6-digit code is required",
                    "code": 400
                }
            }), 400

        if user.twoFactorEnabled:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "Two-factor authentication is already enabled",
                    "code": 409
                }
            }), 409

        if not user.totpSecretEncrypted:
            return jsonify({
                "error": {
                    "status": "BAD_REQUEST",
                    "message": "Please initiate 2FA setup first",
                    "code": 400
                }
            }), 400

        if confirm_totp_setup(user, code):
            return jsonify({
                "success": {
                    "status": "OK",
                    "code": 200,
                    "message": "Two-factor authentication has been enabled successfully"
                }
            }), 200
        else:
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Invalid code. Please try again",
                    "code": 401
                }
            }), 401

    except Exception as e:
        logger.error(f"2FA confirm error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/2fa/verify', methods=['POST'])
@jwt_required
def verify_2fa():
    """
    Verify a TOTP code (general-purpose verification).
    Can be used for sensitive actions that require a 2FA check.
    """
    try:
        user = g.current_user
        data = request.get_json() or {}

        if not user.twoFactorEnabled:
            return jsonify({
                "error": {
                    "status": "BAD_REQUEST",
                    "message": "Two-factor authentication is not enabled on this account",
                    "code": 400
                }
            }), 400

        code = data.get('code', '').strip()
        if not code or len(code) != 6 or not code.isdigit():
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "A valid 6-digit code is required",
                    "code": 400
                }
            }), 400

        if verify_totp_code(user, code):
            return jsonify({
                "success": {
                    "status": "OK",
                    "code": 200,
                    "message": "Code verified successfully"
                }
            }), 200
        else:
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Invalid or expired code",
                    "code": 401
                }
            }), 401

    except Exception as e:
        logger.error(f"2FA verify error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/2fa/disable', methods=['POST'])
@jwt_required
def disable_2fa():
    """
    Disable 2FA. Requires a valid TOTP code and the account password.
    Store owners cannot disable 2FA – it is mandatory for payouts.
    """
    try:
        user = g.current_user
        data = request.get_json() or {}

        if not user.twoFactorEnabled:
            return jsonify({
                "error": {
                    "status": "BAD_REQUEST",
                    "message": "Two-factor authentication is not enabled",
                    "code": 400
                }
            }), 400

        # Store owners cannot disable 2FA
        if user.isOwner:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Store owners cannot disable two-factor authentication. It is required for payout security.",
                    "code": 403
                }
            }), 403

        code = data.get('code', '').strip()
        password = data.get('password', '')

        if not code or len(code) != 6 or not code.isdigit():
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "A valid 6-digit code is required",
                    "code": 400
                }
            }), 400

        if not password:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Password is required to disable 2FA",
                    "code": 400
                }
            }), 400

        # Verify password
        if not PasswordSecurity.verify_password(password, user.hPassword):
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Incorrect password",
                    "code": 401
                }
            }), 401

        if disable_totp(user, code):
            return jsonify({
                "success": {
                    "status": "OK",
                    "code": 200,
                    "message": "Two-factor authentication has been disabled"
                }
            }), 200
        else:
            return jsonify({
                "error": {
                    "status": "UNAUTHORIZED",
                    "message": "Invalid code",
                    "code": 401
                }
            }), 401

    except Exception as e:
        logger.error(f"2FA disable error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/2fa/status', methods=['GET'])
@jwt_required
def get_2fa_status():
    """Get the current 2FA status for the user."""
    try:
        user = g.current_user
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "twoFactorEnabled": user.twoFactorEnabled,
                    "isRequired": user.isOwner,
                    "hasPendingSetup": user.totpSecretEncrypted is not None and not user.twoFactorEnabled
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"2FA status error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500




@profile_bp.route('/me/device-token', methods=['POST'])
@jwt_required
def register_device_token():
    """
    Register an FCM device token for push notifications.
    
    Request Body:
        token (str): FCM device token from the client app
        
    Returns:
        200: Token registered successfully
        400: Missing token
        500: Server error
    """
    try:
        user = g.current_user
        data = request.get_json()
        
        if not data or not data.get("token"):
            return jsonify({
                "error": {
                    "status": "BAD_REQUEST",
                    "message": "FCM device token is required",
                    "code": 400
                }
            }), 400
        
        token = data["token"].strip()
        if len(token) < 10:
            return jsonify({
                "error": {
                    "status": "BAD_REQUEST",
                    "message": "Invalid device token",
                    "code": 400
                }
            }), 400
        
        success = register_fcm_token(user, token)
        
        if success:
            return jsonify({
                "success": {
                    "status": "OK",
                    "message": "Device token registered successfully",
                    "code": 200
                }
            }), 200
        else:
            return jsonify({
                "error": {
                    "status": "SERVER_ERROR",
                    "message": "Failed to register device token",
                    "code": 500
                }
            }), 500
    
    except Exception as e:
        logger.error(f"Register device token error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@profile_bp.route('/me/device-token', methods=['DELETE'])
@jwt_required
def unregister_device_token():
    """
    Unregister an FCM device token (e.g. on logout).
    
    Request Body:
        token (str): FCM device token to remove
        
    Returns:
        200: Token removed successfully
        400: Missing token
        500: Server error
    """
    try:
        user = g.current_user
        data = request.get_json()
        
        if not data or not data.get("token"):
            return jsonify({
                "error": {
                    "status": "BAD_REQUEST",
                    "message": "FCM device token is required",
                    "code": 400
                }
            }), 400
        
        token = data["token"].strip()
        success = unregister_fcm_token(user, token)
        
        if success:
            return jsonify({
                "success": {
                    "status": "OK",
                    "message": "Device token removed successfully",
                    "code": 200
                }
            }), 200
        else:
            return jsonify({
                "error": {
                    "status": "SERVER_ERROR",
                    "message": "Failed to remove device token",
                    "code": 500
                }
            }), 500
    
    except Exception as e:
        logger.error(f"Unregister device token error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


# ─────────────────────────────────────────────────────────
# Payment Methods (Mobile Money convenience shortcuts)
# ─────────────────────────────────────────────────────────

PROVIDER_MAP = {
    "mtn": "MTN Mobile Money",
    "vodafone": "Vodafone Cash",
    "airteltigo": "AirtelTigo Money",
}


@profile_bp.route('/me/payment-methods', methods=['GET'])
@jwt_required
def get_payment_methods():
    """List all saved payment methods for the current user"""
    try:
        user = g.current_user
        methods = PaymentMethod.query.filter_by(userID=user.id).order_by(
            PaymentMethod.isDefault.desc(), PaymentMethod.dateCreated.asc()
        ).all()
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "paymentMethods": [m.to_dict() for m in methods]
                }
            }
        }), 200
    except Exception as e:
        logger.error(f"Get payment methods error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@profile_bp.route('/me/payment-methods/mobile-money', methods=['POST'])
@jwt_required
def add_mobile_money_method():
    """Save a new mobile money payment method"""
    try:
        user = g.current_user
        data = request.get_json()

        provider = str(data.get("providerId", "")).strip().lower()
        phone_number = str(data.get("phoneNumber", "")).strip()
        is_default = bool(data.get("isDefault", False))

        if provider not in PROVIDER_MAP:
            return jsonify({
                "error": {"status": "VALIDATION_ERROR", "message": "Invalid provider. Must be mtn, vodafone, or airteltigo.", "code": 400}
            }), 400

        if not phone_number or len(phone_number) < 9:
            return jsonify({
                "error": {"status": "VALIDATION_ERROR", "message": "A valid phone number is required.", "code": 400}
            }), 400

        # Enforce max 5 saved methods
        count = PaymentMethod.query.filter_by(userID=user.id).count()
        if count >= 5:
            return jsonify({
                "error": {"status": "LIMIT_EXCEEDED", "message": "You can save up to 5 payment methods.", "code": 400}
            }), 400

        # If this is default, demote current defaults
        if is_default:
            PaymentMethod.query.filter_by(userID=user.id, isDefault=True).update({"isDefault": False})

        method = PaymentMethod(
            userID=user.id,
            type="mobile_money",
            provider=provider,
            providerName=PROVIDER_MAP[provider],
            phoneNumber=phone_number,
            last4=phone_number[-4:],
            isDefault=is_default,
        )
        db.session.add(method)
        db.session.commit()

        methods = PaymentMethod.query.filter_by(userID=user.id).order_by(
            PaymentMethod.isDefault.desc(), PaymentMethod.dateCreated.asc()
        ).all()

        return jsonify({
            "success": {
                "status": "OK",
                "code": 201,
                "message": "Payment method saved",
                "data": {"paymentMethods": [m.to_dict() for m in methods]}
            }
        }), 201

    except Exception as e:
        logger.error(f"Add mobile money method error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@profile_bp.route('/me/payment-methods/<method_id>', methods=['DELETE'])
@jwt_required
def delete_payment_method(method_id: str):
    """Delete a saved payment method"""
    try:
        user = g.current_user

        if not validate_uuid(method_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid method ID", "code": 400}}), 400

        method = PaymentMethod.query.filter_by(id=method_id, userID=user.id).first()
        if not method:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Payment method not found", "code": 404}}), 404

        was_default = method.isDefault
        db.session.delete(method)
        db.session.commit()

        # If deleted method was default, promote the oldest remaining one
        if was_default:
            next_method = PaymentMethod.query.filter_by(userID=user.id).order_by(
                PaymentMethod.dateCreated.asc()
            ).first()
            if next_method:
                next_method.isDefault = True
                db.session.commit()

        methods = PaymentMethod.query.filter_by(userID=user.id).order_by(
            PaymentMethod.isDefault.desc(), PaymentMethod.dateCreated.asc()
        ).all()

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "message": "Payment method deleted",
                "data": {"paymentMethods": [m.to_dict() for m in methods]}
            }
        }), 200

    except Exception as e:
        logger.error(f"Delete payment method error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@profile_bp.route('/me/payment-methods/<method_id>/set-default', methods=['PATCH'])
@jwt_required
def set_default_payment_method(method_id: str):
    """Set a payment method as the default"""
    try:
        user = g.current_user

        if not validate_uuid(method_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid method ID", "code": 400}}), 400

        method = PaymentMethod.query.filter_by(id=method_id, userID=user.id).first()
        if not method:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Payment method not found", "code": 404}}), 404

        # Demote all, then promote the selected one
        PaymentMethod.query.filter_by(userID=user.id, isDefault=True).update({"isDefault": False})
        method.isDefault = True
        db.session.commit()

        methods = PaymentMethod.query.filter_by(userID=user.id).order_by(
            PaymentMethod.isDefault.desc(), PaymentMethod.dateCreated.asc()
        ).all()

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "message": "Default payment method updated",
                "data": {"paymentMethods": [m.to_dict() for m in methods]}
            }
        }), 200

    except Exception as e:
        logger.error(f"Set default payment method error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
