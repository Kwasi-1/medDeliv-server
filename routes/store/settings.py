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
from security.auth import store_owner_required
from models.store import Store, StoreStatus, Subscription, SubscriptionPlan, Account, AccountType

logger = logging.getLogger(__name__)

store_settings_bp = Blueprint('store_settings', __name__, url_prefix='/api/v1/store/settings')


@store_settings_bp.route('', methods=['GET'])
@store_owner_required
def get_settings():
    """Get store settings"""
    try:
        user = g.current_user
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        settings: dict[str, Any] = {
            "store": {
                "id": str(store.id),
                "name": store.storeName,
                "slug": store.storeSlug,
                "description": store.description,
                "email": store.email,
                "phoneNumber": store.phoneNumber,
                "additionalNumber": store.additionalNumber,
                "logo": store.logo,
                "banner": store.banner,
                "status": store.status.value,
                "isVerified": store.isVerified
            },
            "preferences": {
                "autoPayout": store.autoPayout,
                "autoConfirmDelivery": store.autoConfirmDelivery,
                "notifyOnOrder": store.notifyOnOrder
            },
            "location": {
                "institutionName": store.institution.name if store.institution else None,
                "hallName": store.hall.name if store.hall else None
            },
            "autoResponder": {
                "enabled": bool(getattr(store, 'autoResponderEnabled', False)),
                "name": getattr(store, 'autoResponderName', None),
                "config": (json.loads(store.autoResponderConfig) if getattr(store, 'autoResponderConfig', None) else None)
            }
        }
        
        # Subscription info
        subscription = Subscription.query.filter_by(
            storeID=store.id,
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


@store_settings_bp.route('/auto-responder', methods=['GET'])
@store_owner_required
def get_auto_responder():
    """Get auto responder configuration."""
    try:
        user = g.current_user
        store = Store.query.filter_by(ownerID=user.id).first()
        if not store:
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
                    "config": (json.loads(store.autoResponderConfig) if getattr(store, 'autoResponderConfig', None) else None)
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


@store_settings_bp.route('/auto-responder', methods=['PATCH'])
@store_owner_required
def update_auto_responder():
    """Update auto responder settings."""
    try:
        user = g.current_user
        data = request.get_json() or {}
        store = Store.query.filter_by(ownerID=user.id).first()
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404

        if 'enabled' in data:
            store.autoResponderEnabled = bool(data['enabled'])
        if 'name' in data:
            name = (data['name'] or '').strip()
            store.autoResponderName = name[:50] if name else None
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
            store.autoResponderConfig = json.dumps(normalized)

        db.session.commit()

        return jsonify({
            "success": {
                "status": "OK",
                "message": "Auto responder updated",
                "code": 200,
                "data": {
                    "enabled": store.autoResponderEnabled,
                    "name": store.autoResponderName,
                    "config": (json.loads(store.autoResponderConfig) if store.autoResponderConfig else None)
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


@store_settings_bp.route('/preferences', methods=['PATCH'])
@store_owner_required
def update_preferences():
    """Update store preferences"""
    try:
        user = g.current_user
        data = request.get_json()
        
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Update preferences
        if 'autoPayout' in data:
            store.autoPayout = bool(data['autoPayout'])
        
        if 'autoConfirmDelivery' in data:
            store.autoConfirmDelivery = bool(data['autoConfirmDelivery'])
        
        if 'notifyOnOrder' in data:
            store.notifyOnOrder = bool(data['notifyOnOrder'])
        if 'autoAcceptOrders' in data:
            store.autoAcceptOrders = bool(data['autoAcceptOrders'])
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Preferences updated",
                "code": 200,
                "data": {
                    "autoPayout": store.autoPayout,
                    "autoConfirmDelivery": store.autoConfirmDelivery,
                    "notifyOnOrder": store.notifyOnOrder,
                    "autoAcceptOrders": store.autoAcceptOrders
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


@store_settings_bp.route('/contact', methods=['PATCH'])
@store_owner_required
def update_contact():
    """Update store contact info"""
    try:
        user = g.current_user
        data = request.get_json()
        
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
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
            store.email = email
        
        if 'phoneNumber' in data:
            store.phoneNumber = data['phoneNumber']
        
        if 'additionalNumber' in data:
            store.additionalNumber = data['additionalNumber']
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Contact info updated",
                "code": 200,
                "data": {
                    "email": store.email,
                    "phoneNumber": store.phoneNumber,
                    "additionalNumber": store.additionalNumber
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


@store_settings_bp.route('/location', methods=['PATCH'])
@store_owner_required
def update_location():
    """Update store location"""
    try:
        user = g.current_user
        data = request.get_json()
        
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        from models.users import Hall
        
        if 'hallId' in data:
            if data['hallId']:
                hall = Hall.query.filter_by(id=data['hallId']).first()
                if not hall:
                    return jsonify({
                        "error": {
                            "status": "NOT_FOUND",
                            "message": "Hall not found",
                            "code": 404
                        }
                    }), 404
                
                store.hallID = hall.id
                store.institutionID = hall.institutionID
            else:
                store.hallID = None
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Location updated",
                "code": 200,
                "data": {
                    "institutionId": str(store.institutionID) if store.institutionID else None,
                    "hallId": str(store.hallID) if store.hallID else None,
                    "institutionName": store.institution.name if store.institution else None,
                    "hallName": store.hall.name if store.hall else None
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


@store_settings_bp.route('/profile', methods=['PATCH'])
@store_owner_required
def update_profile():
    """Update store profile (name, description)"""
    try:
        user = g.current_user
        data = request.get_json()
        
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        if 'description' in data:
            store.description = sanitize_input(data['description'])[:1000] if data['description'] else None
        
        # Store name change (requires re-verification in a real scenario)
        if 'storeName' in data and data['storeName'] != store.storeName:
            from sqlalchemy import func
            
            new_name = data['storeName'].strip()
            
            # Check uniqueness
            existing = Store.query.filter(
                func.lower(Store.storeName) == new_name.lower(),
                Store.id != store.id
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
            
            store.storeName = new_name
            store.storeSlug = generate_slug(new_name)
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Profile updated",
                "code": 200,
                "data": {
                    "storeName": store.storeName,
                    "storeSlug": store.storeSlug,
                    "description": store.description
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


@store_settings_bp.route('/subscription/plans', methods=['GET'])
@store_owner_required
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


@store_settings_bp.route('/subscription/subscribe', methods=['POST'])
@store_owner_required
def subscribe():
    """Subscribe to a plan"""
    try:
        user = g.current_user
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
        
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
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
                storeID=store.id,
                plan=SubscriptionPlan.FREE
            ).first()
            
            if used_free_subscription:
                return jsonify({
                    "error": {
                        "status": "USED_FREEMIUM",
                        "message": "Sorry! Free trial can only be used once per store. Please upgrade to a paid plan.",
                        "code": 403
                    }
                }), 403
            
            # Deactivate current subscription
            Subscription.query.filter_by(
                storeID=store.id,
                isActive=True
            ).update({"isActive": False})
            
            # Create free subscription (30 days)
            subscription = Subscription(**{
                "storeID":store.id,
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
            email=user.email,
            amount=amount,
            callback_url=data.get("callbackUrl"),
            reference=f"SUB-{store.id}-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
            metadata={
                "type": "subscription",
                "storeId": str(store.id),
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


@store_settings_bp.route('/subscription/verify', methods=['POST'])
@store_owner_required
def verify_subscription():
    """Verify subscription payment"""
    try:
        user = g.current_user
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
        store_id = metadata.get("storeId")
        plan_value = metadata.get("plan")
        
        if not store_id or not plan_value:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid payment metadata",
                    "code": 400
                }
            }), 400
        
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store or str(store.id) != store_id:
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
            storeID=store.id,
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
            "storeID":store.id,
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
            "storeID":store.id,
            "subscriptionID":subscription.id,
            "description":f"{plan.value.title()} monthly subscription for {store.storeName}"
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


@store_settings_bp.route('/subscription/status', methods=['GET'])
@store_owner_required
def get_subscription_status():
    """Get current subscription status with days remaining and lifecycle flags."""
    try:
        from datetime import datetime, timezone
        user = g.current_user
        store = Store.query.filter_by(ownerID=user.id).first()

        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404

        # Get active subscription
        subscription = Subscription.query.filter_by(
            storeID=store.id,
            isActive=True
        ).order_by(Subscription.dateCreated.desc()).first()

        # Check if free trial has ever been used
        used_free_trial = Subscription.query.filter_by(
            storeID=store.id,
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
                        "storeStatus": store.status.value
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
                        "storeStatus": store.status.value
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


@store_settings_bp.route('/deactivate', methods=['POST'])
@store_owner_required
def deactivate_store():
    """Deactivate store (soft delete)"""
    try:
        user = g.current_user
        data = request.get_json()
        
        reason = data.get('reason')
        
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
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
            Order.storeID == store.id,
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
        
        store.status = StoreStatus.SUSPENDED
        store.deactivatedAt = datetime.utcnow()
        store.deactivationReason = reason
        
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

@store_settings_bp.route('/payout-accounts', methods=['GET'])
@store_owner_required
def get_payout_accounts():
    """Get all payout accounts for the store"""
    try:
        user = g.current_user
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        accounts = Account.query.filter_by(storeID=store.id).all()
        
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


@store_settings_bp.route('/payout-accounts', methods=['POST'])
@store_owner_required
def add_payout_account():
    """Add a new payout account (MoMo or Bank)"""
    try:
        user = g.current_user
        data = request.get_json()
        
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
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
            storeID=store.id,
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
        account_count = Account.query.filter_by(storeID=store.id).count()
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
            "storeID":store.id,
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
        
        logger.info(f"Payout account added for store {store.id}: {account_type} - {provider}")
        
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


@store_settings_bp.route('/payout-accounts/<account_id>', methods=['DELETE'])
@store_owner_required
def delete_payout_account(account_id):
    """Delete a payout account"""
    try:
        user = g.current_user
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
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
        
        account = Account.query.filter_by(id=account_id, storeID=store.id).first()
        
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
            other_account = Account.query.filter_by(storeID=store.id).first()
            if other_account:
                other_account.isDefault = True
        
        db.session.commit()
        
        logger.info(f"Payout account {account_id} deleted for store {store.id}")
        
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


@store_settings_bp.route('/payout-accounts/<account_id>/default', methods=['POST'])
@store_owner_required
def set_default_payout_account(account_id):
    """Set a payout account as default"""
    try:
        user = g.current_user
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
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
        
        account = Account.query.filter_by(id=account_id, storeID=store.id).first()
        
        if not account:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Account not found",
                    "code": 404
                }
            }), 404
        
        # Remove default from all other accounts
        Account.query.filter_by(storeID=store.id).update({'isDefault': False})
        
        # Set this account as default
        account.isDefault = True
        db.session.commit()
        
        logger.info(f"Default payout account set to {account_id} for store {store.id}")
        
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


@store_settings_bp.route('/banks', methods=['GET'])
@store_owner_required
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


@store_settings_bp.route('/momo-providers', methods=['GET'])
@store_owner_required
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
