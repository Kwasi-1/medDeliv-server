"""
Store Settings Routes
Store configuration and preferences
"""
from __future__ import annotations
from typing import Any
from flask import Blueprint, request, jsonify, g
from datetime import datetime, timedelta
import logging
import json

from helpers.extensions.database import db
from helpers.custom.utils import validate_uuid, sanitize_input
from helpers.custom.payment_service import PaymentService, MobileMoneyService
from security.auth import staff_required
from models.tenants import Tenant


logger = logging.getLogger(__name__)

tenant_settings_bp = Blueprint('tenant_settings', __name__, url_prefix='/api/v1/tenant/settings')


@tenant_settings_bp.route('', methods=['GET'])
@staff_required()
def get_settings():
    """Get store settings"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        settings: dict[str, Any] = {
            "store": {
                "id": str(tenant.id),
                "name": tenant.business_name,
                "slug": tenant.slug,
                "description": tenant.description,
                "email": tenant.email,
                "phoneNumber": tenant.phoneNumber,
                "additionalNumber": tenant.additionalNumber,
                "logo": tenant.logo,
                "banner": tenant.banner,
                "status": tenant.is_active.value,
                "isVerified": tenant.isVerified
            },
            "preferences": {
                "autoPayout": tenant.autoPayout,
                "autoConfirmDelivery": tenant.autoConfirmDelivery,
                "notifyOnOrder": tenant.notifyOnOrder
            },
            "location": {
                "address": getattr(tenant, "address", None)
            },
            "autoResponder": {
                "enabled": bool(getattr(store, 'autoResponderEnabled', False)),
                "name": getattr(store, 'autoResponderName', None),
                "config": (json.loads(tenant.autoResponderConfig) if getattr(store, 'autoResponderConfig', None) else None)
            }
        }
        
        # Subscription info
        subscription = Subscription.query.filter_by(
            tenant_id=tenant.id,
            isActive=True
        ).first()
        
        if subscription:
            settings["subscription"] = {
                "plan": subscription.plan.value,
                "startsAt": subscription.startsAt.isoformat() if subscription.startsAt else None,
                "expiresAt": subscription.expiresAt.isoformat() if subscription.expiresAt else None,
                "isActive": subscription.isActive
            }
        else:
            settings["subscription"] = None
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": settings
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get settings error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('', methods=['PUT'])
@staff_required()
def update_settings():
    """Update general tenant/pharmacy settings"""
    try:
        tenant = g.current_tenant
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404

        data = request.get_json() or {}

        # Pharmacy-specific fields
        if 'pharmacy_license_number' in data:
            tenant.pharmacy_license_number = data['pharmacy_license_number']

        if 'accepts_rx_orders' in data:
            tenant.accepts_rx_orders = bool(data['accepts_rx_orders'])

        if 'delivery_enabled' in data:
            tenant.delivery_enabled = bool(data['delivery_enabled'])

        if 'delivery_radius_km' in data:
            val = data['delivery_radius_km']
            if val is not None and val != '':
                try:
                    from decimal import Decimal
                    tenant.delivery_radius_km = Decimal(str(val))
                except (ValueError, TypeError):
                    return jsonify({
                        "error": {
                            "status": "VALIDATION_ERROR",
                            "message": "delivery_radius_km must be a valid number",
                            "code": 400
                        }
                    }), 400
            else:
                tenant.delivery_radius_km = None

        if 'operating_hours' in data:
            val = data['operating_hours']
            if isinstance(val, dict):
                tenant.operating_hours = json.dumps(val)
            elif isinstance(val, str):
                try:
                    json.loads(val)
                    tenant.operating_hours = val
                except ValueError:
                    return jsonify({
                        "error": {
                            "status": "VALIDATION_ERROR",
                            "message": "operating_hours must be a valid JSON string or object",
                            "code": 400
                        }
                    }), 400
            elif val is None:
                tenant.operating_hours = None

        if 'university_ids' in data:
            val = data['university_ids']
            if isinstance(val, list):
                tenant.university_ids = json.dumps(val)
            elif isinstance(val, str):
                try:
                    parsed = json.loads(val)
                    if not isinstance(parsed, list):
                        raise ValueError()
                    tenant.university_ids = val
                except ValueError:
                    return jsonify({
                        "error": {
                            "status": "VALIDATION_ERROR",
                            "message": "university_ids must be a valid JSON list of UUID strings",
                            "code": 400
                        }
                    }), 400
            elif val is None:
                tenant.university_ids = None

        if 'address' in data:
            tenant.address = data['address']

        if 'city' in data:
            tenant.city = data['city']

        if 'logo' in data:
            tenant.logo = data['logo']

        if 'cover_image' in data:
            tenant.cover_image = data['cover_image']

        if 'short_description' in data:
            tenant.short_description = data['short_description']

        if 'rating' in data:
            val = data['rating']
            if val is not None:
                try:
                    from decimal import Decimal
                    tenant.rating = Decimal(str(val))
                except (ValueError, TypeError):
                    return jsonify({
                        "error": {
                            "status": "VALIDATION_ERROR",
                            "message": "rating must be a valid number",
                            "code": 400
                        }
                    }), 400
            else:
                tenant.rating = None

        db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Settings updated successfully",
                "code": 200,
                "data": {
                    "tenant": tenant.to_dict()
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Update settings error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/pharmacy', methods=['GET'])
@staff_required()
def get_pharmacy_settings():
    """Get pharmacy-specific settings"""
    try:
        tenant = g.current_tenant
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": tenant.to_dict()
            }
        }), 200
    except Exception as e:
        logger.error(f"Get pharmacy settings error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/pharmacy', methods=['PATCH'])
@staff_required()
def update_pharmacy_settings():
    """Update pharmacy-specific settings"""
    try:
        tenant = g.current_tenant
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404

        data = request.get_json() or {}

        if 'pharmacy_license_number' in data:
            tenant.pharmacy_license_number = data['pharmacy_license_number']

        if 'accepts_rx_orders' in data:
            tenant.accepts_rx_orders = bool(data['accepts_rx_orders'])

        if 'delivery_enabled' in data:
            tenant.delivery_enabled = bool(data['delivery_enabled'])

        if 'delivery_radius_km' in data:
            val = data['delivery_radius_km']
            if val is not None and val != '':
                try:
                    from decimal import Decimal
                    tenant.delivery_radius_km = Decimal(str(val))
                except (ValueError, TypeError):
                    return jsonify({
                        "error": {
                            "status": "VALIDATION_ERROR",
                            "message": "delivery_radius_km must be a valid number",
                            "code": 400
                        }
                    }), 400
            else:
                tenant.delivery_radius_km = None

        if 'operating_hours' in data:
            val = data['operating_hours']
            if isinstance(val, dict):
                tenant.operating_hours = json.dumps(val)
            elif isinstance(val, str):
                try:
                    json.loads(val)
                    tenant.operating_hours = val
                except ValueError:
                    return jsonify({
                        "error": {
                            "status": "VALIDATION_ERROR",
                            "message": "operating_hours must be a valid JSON string or object",
                            "code": 400
                        }
                    }), 400
            elif val is None:
                tenant.operating_hours = None

        if 'university_ids' in data:
            val = data['university_ids']
            if isinstance(val, list):
                tenant.university_ids = json.dumps(val)
            elif isinstance(val, str):
                try:
                    parsed = json.loads(val)
                    if not isinstance(parsed, list):
                        raise ValueError()
                    tenant.university_ids = val
                except ValueError:
                    return jsonify({
                        "error": {
                            "status": "VALIDATION_ERROR",
                            "message": "university_ids must be a valid JSON list of UUID strings",
                            "code": 400
                        }
                    }), 400
            elif val is None:
                tenant.university_ids = None

        if 'address' in data:
            tenant.address = data['address']

        if 'city' in data:
            tenant.city = data['city']

        if 'logo' in data:
            tenant.logo = data['logo']

        if 'cover_image' in data:
            tenant.cover_image = data['cover_image']

        if 'short_description' in data:
            desc = data['short_description']
            tenant.short_description = desc[:500] if desc else None

        db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Pharmacy settings updated successfully",
                "code": 200,
                "data": tenant.to_dict()
            }
        }), 200

    except Exception as e:
        logger.error(f"Update pharmacy settings error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/auto-responder', methods=['GET'])
@staff_required()
def get_auto_responder():
    """Get auto responder configuration."""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "enabled": bool(getattr(store, 'autoResponderEnabled', False)),
                    "name": getattr(store, 'autoResponderName', None),
                    "config": (json.loads(tenant.autoResponderConfig) if getattr(store, 'autoResponderConfig', None) else None)
                }
            }
        }), 200
    except Exception as e:
        logger.error(f"Get auto responder error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/auto-responder', methods=['PATCH'])
@staff_required()
def update_auto_responder():
    """Update auto responder settings."""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json() or {}
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404

        if 'enabled' in data:
            tenant.autoResponderEnabled = bool(data['enabled'])
        if 'name' in data:
            name = (data['name'] or '').strip()
            tenant.autoResponderName = name[:50] if name else None
        if 'config' in data:
            # Basic schema validation
            config = data['config'] or {}
            if not isinstance(config, dict):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "config must be an object",
                        "code": 400
                    }
                }), 400
            # Normalize keys
            normalized = {
                "tone": (config.get('tone') or 'friendly'),
                "greeting": config.get('greeting'),
                "negotiation": {
                    "enabled": bool(config.get('negotiation', {}).get('enabled', True)),
                    "minDiscountPercent": float(config.get('negotiation', {}).get('minDiscountPercent', 5.0)),
                    "maxDiscountPercent": float(config.get('negotiation', {}).get('maxDiscountPercent', 15.0)),
                    "floorPricePercent": float(config.get('negotiation', {}).get('floorPricePercent', 90.0)),
                },
                "knowledge": {
                    "useDescription": bool(config.get('knowledge', {}).get('useDescription', True)),
                    "tagsBoost": bool(config.get('knowledge', {}).get('tagsBoost', True)),
                    "keyFacts": config.get('knowledge', {}).get('keyFacts') or None,
                }
            }
            tenant.autoResponderConfig = json.dumps(normalized)

        db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Auto responder updated",
                "code": 200,
                "data": {
                    "enabled": tenant.autoResponderEnabled,
                    "name": tenant.autoResponderName,
                    "config": (json.loads(tenant.autoResponderConfig) if tenant.autoResponderConfig else None)
                }
            }
        }), 200
    except Exception as e:
        logger.error(f"Update auto responder error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/preferences', methods=['PATCH'])
@staff_required()
def update_preferences():
    """Update store preferences"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Update preferences
        if 'autoPayout' in data:
            tenant.autoPayout = bool(data['autoPayout'])
        
        if 'autoConfirmDelivery' in data:
            tenant.autoConfirmDelivery = bool(data['autoConfirmDelivery'])
        
        if 'notifyOnOrder' in data:
            tenant.notifyOnOrder = bool(data['notifyOnOrder'])
        if 'autoAcceptOrders' in data:
            tenant.autoAcceptOrders = bool(data['autoAcceptOrders'])
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Preferences updated",
                "code": 200,
                "data": {
                    "autoPayout": tenant.autoPayout,
                    "autoConfirmDelivery": tenant.autoConfirmDelivery,
                    "notifyOnOrder": tenant.notifyOnOrder,
                    "autoAcceptOrders": tenant.autoAcceptOrders
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Update preferences error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/contact', methods=['PATCH'])
@staff_required()
def update_contact():
    """Update store contact info"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        if 'email' in data:
            email = data['email'].lower().strip()
            # Basic email validation
            if '@' not in email or '.' not in email:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Invalid email format",
                        "code": 400
                    }
                }), 400
            tenant.email = email
        
        if 'phoneNumber' in data:
            tenant.phoneNumber = data['phoneNumber']
        
        if 'additionalNumber' in data:
            tenant.additionalNumber = data['additionalNumber']
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Contact info updated",
                "code": 200,
                "data": {
                    "email": tenant.email,
                    "phoneNumber": tenant.phoneNumber,
                    "additionalNumber": tenant.additionalNumber
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Update contact error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/location', methods=['PATCH'])
@staff_required()
def update_location():
    """Update store location"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        if 'address' in data:
            tenant.address = data['address']
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Location updated",
                "code": 200,
                "data": {
                    "address": getattr(tenant, "address", None)
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Update location error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/profile', methods=['PATCH'])
@staff_required()
def update_profile():
    """Update store profile (name, description)"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        if 'description' in data:
            tenant.description = sanitize_input(data['description'])[:1000] if data['description'] else None
        
        # Store name change (requires re-verification in a real scenario)
        if 'storeName' in data and data['storeName'] != tenant.business_name:
            from sqlalchemy import func
            
            new_name = data['storeName'].strip()
            
            # Check uniqueness
            existing = Tenant.query.filter(
                func.lower(Store.storeName) == new_name.lower(),
                Store.id != tenant.id
            ).first()
            
            if existing:
                return jsonify({
                    "error": {
                        "status": "CONFLICT",
                        "message": "Store name already taken",
                        "code": 409
                    }
                }), 409
            
            from helpers.custom.utils import generate_slug
            
            tenant.business_name = new_name
            tenant.slug = generate_slug(new_name)
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Profile updated",
                "code": 200,
                "data": {
                    "storeName": tenant.business_name,
                    "storeSlug": tenant.slug,
                    "description": tenant.description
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


@tenant_settings_bp.route('/subscription/plans', methods=['GET'])
@staff_required()
def get_subscription_plans():
    """Get available subscription plans"""
    try:
        plans = [
            {
                "id": SubscriptionPlan.FREE.value,
                "name": "Free",
                "price": 0,
                "duration": "30-days",
                "features": [
                    "Up to 5 products",
                    "Basic analytics",
                    "Standard support", 
                    "Available to new stores"
                ],
                "limits": {
                    "products": 5,
                    "featuredProducts": 0
                }
            },
            {
                "id": SubscriptionPlan.BASIC.value,
                "name": "Basic",
                "price": 50.00,
                "duration": "monthly",
                "features": [
                    "Up to 25 products",
                    "Advanced analytics",
                    "Priority support",
                    "1 Featured product"
                ],
                "limits": {
                    "products": 25,
                    "featuredProducts": 1
                }
            },
            {
                "id": SubscriptionPlan.PREMIUM.value,
                "name": "Premium",
                "price": 100.00,
                "duration": "monthly",
                "badge": "Most Popular",
                "features": [
                    "Up to 60 products",
                    "Full analytics suite",
                    "24/7 Priority support",
                    "5 Featured products",
                    "Promotional tools"
                ],
                "limits": {
                    "products": 60,  
                    "featuredProducts": 5
                }
            },
            {
                "id": SubscriptionPlan.ENTERPRISE.value,
                "name": "Enterprise",
                "price": 250.00,
                "duration": "monthly",
                "features": [
                    "Unlimited products",
                    "20 Featured products",
                    "Advanced analytics dashboard",
                    "24/7 Priority support",
                    "Promotional tools"
                ],
                "limits": {
                    "products": -1,  # unlimited product upload
                    "featuredProducts": 20
                }
            }
        ]
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "plans": plans
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get plans error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/subscription/subscribe', methods=['POST'])
@staff_required()
def subscribe():
    """Subscribe to a plan"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        plan_id = data.get('plan')
        if not plan_id:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "plan is required",
                    "code": 400
                }
            }), 400
        
        try:
            plan = SubscriptionPlan(plan_id)
        except ValueError:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid plan",
                    "code": 400
                }
            }), 400
        
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # For free plan - check if already used
        if plan == SubscriptionPlan.FREE:
            # Check if store has ever had a free subscription (one-time only)
            used_free_subscription = Subscription.query.filter_by(
                tenant_id=tenant.id,
                plan=SubscriptionPlan.FREE
            ).first()
            
            if used_free_subscription:
                return jsonify({
                    "error": {
                        "status": "USED_FREEMIUM",
                        "message": "Sorry! Free trial can only be used once per tenant. Please upgrade to a paid plan.",
                        "code": 403
                    }
                }), 403
            
            # Deactivate current subscription
            Subscription.query.filter_by(
                tenant_id=tenant.id,
                isActive=True
            ).update({"isActive": False})
            
            # Create free subscription (30 days)
            subscription = Subscription(**{
                "storeID":tenant.id,
                "plan":SubscriptionPlan.FREE,
                "startsAt":datetime.utcnow(),
                "expiresAt":datetime.utcnow() + timedelta(days=30),
                "isActive":True,
                "productLimit":5,
                "featuredProductLimit":0  # Free plan: no featured products
            })
            
            db.session.add(subscription)
            db.session.commit()
            
            return jsonify({
                "success": {
                    "status": "OK",
                    "message": "Subscribed to free plan (30 days)",
                    "code": 200
                }
            }), 200
        
        # For paid plans, initiate payment
        from helpers.custom.payment_service import PaymentService
        
        plan_prices = {
            SubscriptionPlan.BASIC: 50.00,
            SubscriptionPlan.PREMIUM: 100.00,
            SubscriptionPlan.ENTERPRISE: 250.00
        }
        
        amount = plan_prices.get(plan, 0)
        
        payment_result = PaymentService.initialize_transaction(
            email=staff.email,
            amount=amount,
            callback_url=data.get("callbackUrl"),
            reference=f"SUB-{tenant.id}-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
            metadata={
                "type": "subscription",
                "tenantId": str(tenant.id),
                "plan": plan.value
            }
        )
        
        if not payment_result["success"]:
            return jsonify({
                "error": {
                    "status": "PAYMENT_ERROR",
                    "message": payment_result.get("error", "Payment initialization failed"),
                    "code": 400
                }
            }), 400
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "authorizationUrl": payment_result["authorization_url"],
                    "reference": payment_result["reference"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Subscribe error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/subscription/verify', methods=['POST'])
@staff_required()
def verify_subscription():
    """Verify subscription payment"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        reference = data.get('reference')
        if not reference:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "reference is required",
                    "code": 400
                }
            }), 400
        
        from helpers.custom.payment_service import PaymentService
        from datetime import timedelta
        
        verify_result = PaymentService.verify_transaction(reference)
        
        if not verify_result["success"]:
            return jsonify({
                "error": {
                    "status": "PAYMENT_ERROR",
                    "message": verify_result.get("error", "Payment verification failed"),
                    "code": 400
                }
            }), 400
        
        # Extract plan from reference or metadata
        metadata = verify_result.get("metadata", {})
        store_id = metadata.get("tenantId")
        plan_value = metadata.get("plan")
        
        if not store_id or not plan_value:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid payment metadata",
                    "code": 400
                }
            }), 400
        
        
        
        if str(tenant.id) != store_id:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Payment not for your store",
                    "code": 403
                }
            }), 403
        
        try:
            plan = SubscriptionPlan(plan_value)
        except ValueError:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid plan in payment",
                    "code": 400
                }
            }), 400
        
        # Deactivate current subscription
        Subscription.query.filter_by(
            tenant_id=tenant.id,
            isActive=True
        ).update({"isActive": False})
        
        # Plan limits configuration
        plan_limits = {
            SubscriptionPlan.BASIC: {"products": 25, "featured": 1},
            SubscriptionPlan.PREMIUM: {"products": 60, "featured": 5},
            SubscriptionPlan.ENTERPRISE: {"products": -1, "featured": 20}  # -1 = unlimited
        }
        limits = plan_limits.get(plan, {"products": 25, "featured": 1})
        
        # Create new subscription (1 month)
        subscription = Subscription(**{
            "storeID":tenant.id,
            "plan":plan,
            "startsAt":datetime.utcnow(),
            "expiresAt":datetime.utcnow() + timedelta(days=30),
            "isActive":True,
            "paymentReference":reference,
            "productLimit":limits["products"],
            "featuredProductLimit":limits["featured"]
        })
        
        db.session.add(subscription)
        db.session.flush()  # Get subscription ID
        
        # Record subscription revenue (separate from transaction fees)
        from models.operations import PlatformRevenue, RevenueType
        
        subscription_amount = verify_result.get("amount", 0) # Conversion handled in the verify payment side
        
        subscription_revenue = PlatformRevenue(**{
            "type":RevenueType.SUBSCRIPTION,
            "amount":subscription_amount,
            "storeID":tenant.id,
            "subscriptionID":subscription.id,
            "description":f"{plan.value.title()} monthly subscription for {tenant.business_name}"
        })
        db.session.add(subscription_revenue)
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Subscription activated",
                "code": 200,
                "data": {
                    "plan": plan.value,
                    "expiresAt": subscription.expiresAt.isoformat()
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Verify subscription error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/subscription/status', methods=['GET'])
@staff_required()
def get_subscription_status():
    """Get current subscription status with days remaining and lifecycle flags."""
    try:
        from datetime import datetime, timezone
        staff = g.current_staff
        tenant = g.current_tenant
        

        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404

        # Get active subscription
        subscription = Subscription.query.filter_by(
            tenant_id=tenant.id,
            isActive=True
        ).order_by(Subscription.dateCreated.desc()).first()

        # Check if free trial has ever been used
        used_free_trial = Subscription.query.filter_by(
            tenant_id=tenant.id,
            plan=SubscriptionPlan.FREE
        ).first() is not None

        now = datetime.now(timezone.utc)

        if subscription:
            expires_at = subscription.expiresAt
            if expires_at and expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)

            days_left = max(0, (expires_at - now).days) if expires_at else None

            return jsonify({
                "success": {
                    "status": "OK",
                    "code": 200,
                    "data": {
                        "plan": subscription.plan.value,
                        "isActive": bool(subscription.isActive),
                        "startsAt": subscription.startsAt.isoformat() if subscription.startsAt else None,
                        "expiresAt": expires_at.isoformat() if expires_at else None,
                        "daysLeft": days_left,
                        "productLimit": subscription.productLimit,
                        "featuredProductLimit": subscription.featuredProductLimit,
                        "usedFreeTrial": used_free_trial,
                        "storeStatus": tenant.is_active.value
                    }
                }
            }), 200
        else:
            return jsonify({
                "success": {
                    "status": "OK",
                    "code": 200,
                    "data": {
                        "plan": None,
                        "isActive": False,
                        "startsAt": None,
                        "expiresAt": None,
                        "daysLeft": 0,
                        "productLimit": 0,
                        "featuredProductLimit": 0,
                        "usedFreeTrial": used_free_trial,
                        "storeStatus": tenant.is_active.value
                    }
                }
            }), 200

    except Exception as e:
        logger.error(f"Get subscription status error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/deactivate', methods=['POST'])
@staff_required()
def deactivate_store():
    """Deactivate store (soft delete)"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        reason = data.get('reason')
        
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Check for pending orders
        from models.operations import Order, OrderStatus
        
        pending_orders = Order.query.filter(
            Order.tenant_id == tenant.id,
            Order.status.in_([
                OrderStatus.PENDING,
                OrderStatus.PAID,
                OrderStatus.PROCESSING,
                OrderStatus.SHIPPED
            ])
        ).count()
        
        if pending_orders > 0:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": f"Cannot deactivate store with {pending_orders} pending orders",
                    "code": 409
                }
            }), 409
        
        tenant.is_active = TenantStatus.SUSPENDED
        tenant.deactivatedAt = datetime.utcnow()
        tenant.deactivationReason = reason
        
        user.isOwner = False
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Store deactivated. Contact support to reactivate.",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Deactivate store error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


# ==================== PAYOUT ACCOUNTS ====================

@tenant_settings_bp.route('/payout-accounts', methods=['GET'])
@staff_required()
def get_payout_accounts():
    """Get all payout accounts for the store"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        accounts = Account.query.filter_by(tenant_id=tenant.id).all()
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "accounts": [a.to_dict() for a in accounts],
                    "hasDefaultAccount": any(a.isDefault for a in accounts)
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get payout accounts error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/payout-accounts', methods=['POST'])
@staff_required()
def add_payout_account():
    """Add a new payout account (MoMo or Bank)"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Validate required fields
        account_type = data.get('type', '').lower()
        if account_type not in ['mobile_money', 'bank']:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Account type must be 'mobile_money' or 'bank'",
                    "code": 400
                }
            }), 400
        
        account_name = sanitize_input(data.get('name', ''))
        account_number = data.get('number', '').strip()
        provider = data.get('provider', '').strip().upper()
        
        if not account_name or len(account_name) < 3:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Account name must be at least 3 characters",
                    "code": 400
                }
            }), 400
        
        if not account_number:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Account number is required",
                    "code": 400
                }
            }), 400
        
        # Validate based on account type
        if account_type == 'mobile_money':
            # Validate mobile money provider
            valid_momo_providers = ['MTN', 'TELECEL', 'AIRTELTIGO']
            if provider not in valid_momo_providers:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"Mobile money provider must be one of: {', '.join(valid_momo_providers)}",
                        "code": 400
                    }
                }), 400
            
            # Validate phone number format
            phone = ''.join(filter(str.isdigit, account_number))
            if len(phone) < 9 or len(phone) > 15:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Invalid phone number format",
                        "code": 400
                    }
                }), 400
            
            # Auto-detect provider from phone if not matching
            detected_provider = MobileMoneyService.detect_provider(phone)
            if detected_provider and detected_provider != provider:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"Phone number appears to be {detected_provider}, not {provider}",
                        "code": 400
                    }
                }), 400
                
        elif account_type == 'bank':
            # Validate bank code
            if not provider:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Bank code is required",
                        "code": 400
                    }
                }), 400
            
            # Verify bank account with Paystack
            verify_result = PaymentService.verify_account(account_number, provider)
            if not verify_result.get('success'):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": verify_result.get('message', 'Could not verify bank account'),
                        "code": 400
                    }
                }), 400
            
            # Use verified account name
            account_name = verify_result.get('account_name', account_name)
        
        # Check if account already exists
        existing = Account.query.filter_by(
            tenant_id=tenant.id,
            number=account_number,
            provider=provider
        ).first()
        
        if existing:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "This account is already added",
                    "code": 409
                }
            }), 409
        
        # Check account limit (max 3 accounts)
        account_count = Account.query.filter_by(tenant_id=tenant.id).count()
        if account_count >= 3:
            return jsonify({
                "error": {
                    "status": "LIMIT_EXCEEDED",
                    "message": "Maximum 3 payout accounts allowed. Remove one to add a new account.",
                    "code": 400
                }
            }), 400
        
        # Create transfer recipient with Paystack
        recipient_result = PaymentService.create_transfer_recipient(
            name=account_name,
            account_number=account_number,
            bank_code=provider,
            account_type="mobile_money" if account_type == "mobile_money" else "nuban"
        )
        
        if not recipient_result.get('success'):
            return jsonify({
                "error": {
                    "status": "SERVICE_ERROR",
                    "message": recipient_result.get('message', 'Failed to register payout account'),
                    "code": 400
                }
            }), 400
        
        # Check if this is the first account (set as default)
        is_first = account_count == 0
        
        # Create account
        new_account = Account(**{
            "storeID":tenant.id,
            "name":account_name,
            "number":account_number,
            "provider":provider,
            "type":AccountType.MOBILE_MONEY if account_type == 'mobile_money' else AccountType.BANK,
            "isDefault":is_first,
            "isVerified":True,  # Verified via Paystack
            "recipientCode": recipient_result.get('recipient_code') # Store recipient code in metadata (we'll need a field for this)
        })
        
        
        
        db.session.add(new_account)
        db.session.commit()
        
        logger.info(f"Payout account added for store {tenant.id}: {account_type} - {provider}")
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Payout account added successfully",
                "code": 201,
                "data": new_account.to_dict()
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Add payout account error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/payout-accounts/<account_id>', methods=['DELETE'])
@staff_required()
def delete_payout_account(account_id):
    """Delete a payout account"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        if not validate_uuid(account_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid account ID",
                    "code": 400
                }
            }), 400
        
        account = Account.query.filter_by(id=account_id, tenant_id=tenant.id).first()
        
        if not account:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Account not found",
                    "code": 404
                }
            }), 404
        
        was_default = account.isDefault
        
        db.session.delete(account)
        
        # If deleted account was default, set another as default
        if was_default:
            other_account = Account.query.filter_by(tenant_id=tenant.id).first()
            if other_account:
                other_account.isDefault = True
        
        db.session.commit()
        
        logger.info(f"Payout account {account_id} deleted for store {tenant.id}")
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Payout account removed",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Delete payout account error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/payout-accounts/<account_id>/default', methods=['POST'])
@staff_required()
def set_default_payout_account(account_id):
    """Set a payout account as default"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        if not validate_uuid(account_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid account ID",
                    "code": 400
                }
            }), 400
        
        account = Account.query.filter_by(id=account_id, tenant_id=tenant.id).first()
        
        if not account:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Account not found",
                    "code": 404
                }
            }), 404
        
        # Remove default from all other accounts
        Account.query.filter_by(tenant_id=tenant.id).update({'isDefault': False})
        
        # Set this account as default
        account.isDefault = True
        db.session.commit()
        
        logger.info(f"Default payout account set to {account_id} for store {tenant.id}")
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Default payout account updated",
                "code": 200,
                "data": account.to_dict()
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Set default account error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/banks', methods=['GET'])
@staff_required()
def get_supported_banks():
    """Get list of supported banks for payouts"""
    try:
        result = PaymentService.get_banks(country="ghana")
        
        if result.get('success'):
            # Filter and format banks
            banks = [
                {
                    "code": bank.get("code"),
                    "name": bank.get("name"),
                    "type": bank.get("type", "nuban")
                }
                for bank in result.get('banks', [])
            ]
            
            return jsonify({
                "success": {
                    "status": "OK",
                    "code": 200,
                    "data": {
                        "banks": banks
                    }
                }
            }), 200
        else:
            return jsonify({
                "error": {
                    "status": "SERVICE_ERROR",
                    "message": "Could not fetch banks",
                    "code": 503
                }
            }), 503
            
    except Exception as e:
        logger.error(f"Get banks error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_settings_bp.route('/momo-providers', methods=['GET'])
@staff_required()
def get_momo_providers():
    """Get supported mobile money providers"""
    try:
        providers = [
            {
                "code": "MTN",
                "name": "MTN Mobile Money",
                "prefixes": ["024", "054", "055", "059", "053"]
            },
            {
                "code": "VODAFONE",
                "name": "Vodafone Cash",
                "prefixes": ["020", "050"]
            },
            {
                "code": "AIRTELTIGO",
                "name": "AirtelTigo Money",
                "prefixes": ["027", "057", "026", "056"]
            }
        ]
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "providers": providers
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get MoMo providers error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
