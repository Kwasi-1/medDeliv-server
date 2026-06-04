"""
Store Dashboard Routes
Store overview and quick stats
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g, redirect
from datetime import datetime, timedelta
from sqlalchemy import func
import logging

from helpers.extensions.database import db
from helpers.extensions.cache import cache, cached
from helpers.custom.utils import validate_uuid, generate_slug
from security.auth import staff_required
from models.tenants import Tenant

from models.operations import Order, OrderStatus, Product, ProductStatus, Transaction, TransactionStatus

logger = logging.getLogger(__name__)

tenant_dashboard_bp = Blueprint('tenant_dashboard', __name__, url_prefix='/api/v1/tenant')



@tenant_dashboard_bp.route('/my-store', methods=['GET'])
@staff_required()
def get_my_store():
    """Get current user's store"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        # this request should be handled in the frontend --- remind Kwesi and Kelvin
        if staff.role != 'owner':
            return redirect('/api/v1/tenant/create', 301)
        
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "You don't have a store yet",
                    "code": 404
                }
            }), 404
        
        store_data = tenant.to_dict(include_sensitive=True)
        
        # Include accounts
        store_data["accounts"] = [a.to_dict() for a in tenant.accounts]
        
        # Include active subscription
        active_sub = Subscription.query.filter_by(
            tenant_id=tenant.id,
            isActive=True
        ).first()
        if active_sub:
            store_data["subscription"] = {
                "plan": active_sub.plan.value,
                "expiresAt": active_sub.expiresAt.isoformat() if active_sub.expiresAt else None
            }
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "store": store_data
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get my store error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_dashboard_bp.route('/dashboard', methods=['GET'])
@staff_required()
def get_dashboard():
    """Get store dashboard with stats"""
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
        
        # Time ranges
        today = datetime.utcnow().date()
        week_ago = today - timedelta(days=7)
        month_ago = today - timedelta(days=30)
        
        # Order stats
        total_orders = Order.query.filter_by(tenant_id=tenant.id).count()
        pending_orders = Order.query.filter_by(
            tenant_id=tenant.id,
            status=OrderStatus.PAID
        ).count()
        
        processing_orders = Order.query.filter_by(
            tenant_id=tenant.id,
            status=OrderStatus.PROCESSING
        ).count()
        
        # Revenue stats
        completed_orders = Order.query.filter(
            Order.tenant_id == tenant.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED])
        ).all()
        
        total_revenue = sum(float(o.totalAmount) for o in completed_orders)
        
        # This month revenue
        month_orders = [o for o in completed_orders if o.completedAt and o.completedAt.date() >= month_ago]
        month_revenue = sum(float(o.totalAmount) for o in month_orders)
        
        # This week revenue
        week_orders = [o for o in completed_orders if o.completedAt and o.completedAt.date() >= week_ago]
        week_revenue = sum(float(o.totalAmount) for o in week_orders)
        
        # Product stats
        total_products = Product.query.filter_by(tenant_id=tenant.id).count()
        active_products = Product.query.filter_by(
            tenant_id=tenant.id,
            status=ProductStatus.ACTIVE
        ).count()
        
        low_stock_products = Product.query.filter(
            Product.tenant_id == tenant.id,
            Product.status == ProductStatus.ACTIVE,
            Product.quantity <= 5
        ).count()
        
        # Recent orders
        recent_orders = Order.query.filter_by(
            tenant_id=tenant.id
        ).order_by(Order.dateCreated.desc()).limit(5).all()
        
        # Unread messages
        unread_messages = 0  # Chat module removed; reserved for future integration
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "store": tenant.to_dict(include_sensitive=True),
                    "stats": {
                        "orders": {
                            "total": total_orders,
                            "pending": pending_orders,
                            "processing": processing_orders
                        },
                        "revenue": {
                            "total": total_revenue,
                            "thisMonth": month_revenue,
                            "thisWeek":week_revenue
                        },
                        "products": {
                            "total": total_products,
                            "active": active_products,
                            "lowStock": low_stock_products
                        },
                        "messages": {
                            "unread": int(unread_messages)
                        }
                    },
                    "recentOrders": [
                        {
                            "id": str(o.id),
                            "orderNumber": o.orderNumber,
                            "status": o.status.value,
                            "totalAmount": float(o.totalAmount),
                            "dateCreated": o.dateCreated.isoformat() if o.dateCreated else None
                        }
                        for o in recent_orders
                    ]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get dashboard error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_dashboard_bp.route('/my-store', methods=['PATCH'])
@staff_required()
def update_store():
    """Update store details"""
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
        
        # Allowed fields to update
        allowed_fields = [
            'description', 'email', 'phoneNumber', 'additionalNumber',
            'autoPayout', 'autoConfirmDelivery', 'notifyOnOrder',
            'hallID'
        ]
        
        for field in allowed_fields:
            if field in data:
                setattr(store, field, data[field])
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Store updated successfully",
                "code": 200,
                "data": {
                    "store": tenant.to_dict(include_sensitive=True)
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Update store error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_dashboard_bp.route('/my-store/logo', methods=['POST'])
@staff_required()
def upload_logo():
    """Upload store logo"""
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
        
        if 'file' not in request.files:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "No file provided",
                    "code": 400
                }
            }), 400
        
        from helpers.custom.file_upload import FileUploadService
        
        file = request.files['file']
        upload_result = FileUploadService.upload_image(
            file,
            folder="store-logos"
        )
        
        if not upload_result["success"]:
            return jsonify({
                "error": {
                    "status": "UPLOAD_ERROR",
                    "message": upload_result["error"],
                    "code": 400
                }
            }), 400
        
        tenant.logo = upload_result["url"]
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Logo updated",
                "code": 200,
                "data": {
                    "logo": upload_result["url"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Upload logo error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_dashboard_bp.route('/my-store/banner', methods=['POST'])
@staff_required()
def upload_banner():
    """Upload store banner"""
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
        
        if 'file' not in request.files:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "No file provided",
                    "code": 400
                }
            }), 400
        
        from helpers.custom.file_upload import FileUploadService
        
        file = request.files['file']
        upload_result = FileUploadService.upload_image(
            file,
            folder="store-banners"
        )
        
        if not upload_result["success"]:
            return jsonify({
                "error": {
                    "status": "UPLOAD_ERROR",
                    "message": upload_result["error"],
                    "code": 400
                }
            }), 400
        
        tenant.banner = upload_result["url"]
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Banner updated",
                "code": 200,
                "data": {
                    "banner": upload_result["url"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Upload banner error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_dashboard_bp.route('/accounts', methods=['GET'])
@staff_required()
def get_accounts():
    """Get store payment accounts"""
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
                    "accounts": [a.to_dict() for a in accounts]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get accounts error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_dashboard_bp.route('/accounts', methods=['POST'])
@staff_required()
def add_account():
    """Add payment account"""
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
        
        required_fields = ['name', 'number', 'provider', 'type']
        for field in required_fields:
            if not data.get(field):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"{field} is required",
                        "code": 400
                    }
                }), 400
        

        

        try:
            account_type = AccountType(data['type'])
        except ValueError:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid account type",
                    "code": 400
                }
            }), 400
        
        # Check if this is the first account (make it default)
        existing_count = Account.query.filter_by(tenant_id=tenant.id).count()
        
        account = Account(**{
            "storeID":tenant.id,
            "name":data['name'],
            "number":data['number'],
            "provider":data['provider'],
            "type":account_type,
            "isDefault":existing_count == 0
        })
        
        db.session.add(account)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Account added successfully",
                "code": 201,
                "data": {
                    "account": account.to_dict()
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Add account error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_dashboard_bp.route('/accounts/<account_id>/default', methods=['POST'])
@staff_required()
def set_default_account(account_id: str):
    """Set account as default"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        if not validate_uuid(account_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid account ID",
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
        
        account = Account.query.filter_by(
            id=account_id,
            tenant_id=tenant.id
        ).first()
        
        if not account:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Account not found",
                    "code": 404
                }
            }), 404
        
        # Remove default from all other accounts
        Account.query.filter_by(tenant_id=tenant.id).update({"isDefault": False})
        
        account.isDefault = True
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Default account updated",
                "code": 200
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


@tenant_dashboard_bp.route('/accounts/<account_id>', methods=['DELETE'])
@staff_required()
def delete_account(account_id: str):
    """Delete payment account"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        if not validate_uuid(account_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid account ID",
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
        
        account = Account.query.filter_by(
            id=account_id,
            tenant_id=tenant.id
        ).first()
        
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
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Account deleted",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Delete account error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
