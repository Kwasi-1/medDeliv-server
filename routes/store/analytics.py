"""
Store Analytics Routes
Store performance analytics and reports
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime, timedelta
from sqlalchemy import func, extract
import logging

from helpers.extensions.database import db
from helpers.extensions.cache import cache, cached
from helpers.custom.utils import validate_uuid
from security.auth import store_owner_required
from models.store import Store, Account
from models.operations import (
    Order, OrderStatus, OrderItem, Product, ProductStatus, Category,
    Transaction, TransactionStatus, Review, Escrow, EscrowStatus
)
from models.users import User
from functions.store.payout_processing import PayoutProcessor
from helpers.custom.email_service import EmailService

logger = logging.getLogger(__name__)

store_analytics_bp = Blueprint('store_analytics', __name__, url_prefix='/api/v1/store/analytics')


@store_analytics_bp.route('/overview', methods=['GET'])
@store_owner_required
def get_overview():
    """Get analytics overview"""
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
        
        # Date ranges
        today = datetime.utcnow().date()
        week_ago = today - timedelta(days=7)
        month_ago = today - timedelta(days=30)
        prev_month_start = today - timedelta(days=60)
        
        # Total revenue (all time)
        total_revenue = db.session.query(
            func.sum(Order.totalAmount)
        ).filter(
            Order.storeID == store.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED])
        ).scalar() or 0
        
        # This month revenue
        month_revenue = db.session.query(
            func.sum(Order.totalAmount)
        ).filter(
            Order.storeID == store.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED]),
            Order.completedAt >= month_ago
        ).scalar() or 0
        
        # Previous month revenue (for comparison)
        prev_month_revenue = db.session.query(
            func.sum(Order.totalAmount)
        ).filter(
            Order.storeID == store.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED]),
            Order.completedAt >= prev_month_start,
            Order.completedAt < month_ago
        ).scalar() or 0
        
        revenue_growth = 0
        if prev_month_revenue > 0:
            revenue_growth = ((float(month_revenue) - float(prev_month_revenue)) / float(prev_month_revenue)) * 100
        
        # Total orders
        total_orders = Order.query.filter_by(storeID=store.id).count()
        month_orders = Order.query.filter(
            Order.storeID == store.id,
            Order.dateCreated >= month_ago
        ).count()
        
        # Products
        active_products = Product.query.filter_by(
            storeID=store.id,
            status=ProductStatus.ACTIVE
        ).count()
        
        # Average order value
        avg_order_value = db.session.query(
            func.avg(Order.totalAmount)
        ).filter(
            Order.storeID == store.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED])
        ).scalar() or 0
        
        # Conversion rate (orders / product views) - simplified
        total_views = db.session.query(
            func.sum(Product.viewCount)
        ).filter(Product.storeID == store.id).scalar() or 0
        
        conversion_rate = (total_orders / total_views * 100) if total_views > 0 else 0
        
        # Pending payouts (escrow)
        pending_payouts = db.session.query(
            func.sum(Escrow.amount)
        ).join(Order).filter(
            Order.storeID == store.id,
            Escrow.status == EscrowStatus.HOLDING
        ).scalar() or 0
        
        # Store rating
        avg_rating = store.rating
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "revenue": {
                        "total": float(total_revenue),
                        "thisMonth": float(month_revenue),
                        "growth": round(revenue_growth, 1)
                    },
                    "orders": {
                        "total": total_orders,
                        "thisMonth": month_orders
                    },
                    "products": {
                        "active": active_products,
                        "total": store.productCount
                    },
                    "metrics": {
                        "averageOrderValue": round(float(avg_order_value), 2),
                        "conversionRate": round(conversion_rate, 2),
                        "rating": float(avg_rating) if avg_rating is not None else 0.0,
                        "totalViews": int(total_views)
                    },
                    "pendingPayouts": float(pending_payouts)
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get overview error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@store_analytics_bp.route('/revenue', methods=['GET'])
@store_owner_required
def get_revenue_chart():
    """Get revenue chart data"""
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
        
        # Period: 7d, 30d, 90d, 1y
        period = request.args.get('period', '30d')
        
        period_days = {
            '7d': 7,
            '30d': 30,
            '90d': 90,
            '1y': 365
        }
        
        days = period_days.get(period, 30)
        start_date = datetime.utcnow() - timedelta(days=days)
        
        # Group by day
        revenue_data = db.session.query(
            func.date(Order.completedAt).label('date'),
            func.sum(Order.totalAmount).label('revenue'),
            func.count(Order.id).label('orders')
        ).filter(
            Order.storeID == store.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED]),
            Order.completedAt >= start_date
        ).group_by(
            func.date(Order.completedAt)
        ).order_by(
            func.date(Order.completedAt)
        ).all()
        
        chart_data = [
            {
                "date": row.date.isoformat() if row.date else None,
                "revenue": float(row.revenue or 0),
                "orders": row.orders
            }
            for row in revenue_data
        ]
        
        # Calculate totals
        total_revenue = sum(d['revenue'] for d in chart_data)
        total_orders = sum(d['orders'] for d in chart_data)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "period": period,
                    "chart": chart_data,
                    "totals": {
                        "revenue": total_revenue,
                        "orders": total_orders
                    }
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get revenue chart error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@store_analytics_bp.route('/products', methods=['GET'])
@store_owner_required
def get_product_analytics():
    """Get product performance analytics"""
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
        
        # Top selling products
        top_products = db.session.query(
            Product.id,
            Product.name,
            Product.images,
            func.sum(OrderItem.quantity).label('total_sold'),
            func.sum(OrderItem.unitPrice * OrderItem.quantity).label('total_revenue')
        ).join(OrderItem).join(Order).filter(
            Product.storeID == store.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED])
        ).group_by(
            Product.id, Product.name, Product.images
        ).order_by(
            func.sum(OrderItem.quantity).desc()
        ).limit(10).all()
        
        top_products_data = [
            {
                "id": str(p.id),
                "name": p.name,
                "image": p.images[0] if p.images else None,
                "totalSold": int(p.total_sold or 0),
                "revenue": float(p.total_revenue or 0)
            }
            for p in top_products
        ]
        
        # Low stock products
        low_stock = Product.query.filter(
            Product.storeID == store.id,
            Product.status == ProductStatus.ACTIVE,
            Product.quantity <= 5
        ).order_by(Product.quantity.asc()).limit(10).all()
        
        low_stock_data = [
            {
                "id": str(p.id),
                "name": p.name,
                "quantity": p.quantity,
                "image": p.images[0] if p.images else None
            }
            for p in low_stock
        ]
        
        # Category breakdown
        category_stats = db.session.query(
            Product.category,
            func.count(Product.id).label('count'),
            func.sum(OrderItem.quantity).label('sold')
        ).outerjoin(OrderItem).outerjoin(Order).filter(
            Product.storeID == store.id,
            Product.status != ProductStatus.DELETED
        ).group_by(Product.category).all()
        
        category_data = [
            {
                "category": c.category.value if c.category else "uncategorized",
                "productCount": c.count,
                "totalSold": int(c.sold or 0)
            }
            for c in category_stats
        ]
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "topProducts": top_products_data,
                    "lowStock": low_stock_data,
                    "categories": category_data
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get product analytics error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@store_analytics_bp.route('/customers', methods=['GET'])
@store_owner_required
def get_customer_analytics():
    """Get customer analytics"""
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
        
        # Top customers by order value
        top_customers = db.session.query(
            User.id,
            User.firstName,
            User.lastName,
            func.count(Order.id).label('order_count'),
            func.sum(Order.totalAmount).label('total_spent')
        ).join(Order).filter(
            Order.storeID == store.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED])
        ).group_by(
            User.id, User.firstName, User.lastName
        ).order_by(
            func.sum(Order.totalAmount).desc()
        ).limit(10).all()
        
        top_customers_data = [
            {
                "id": str(c.id),
                "name": f"{c.firstName} {c.lastName}",
                "orderCount": c.order_count,
                "totalSpent": float(c.total_spent or 0)
            }
            for c in top_customers
        ]
        
        # Repeat vs new customers
        all_customers = db.session.query(
            Order.userID,
            func.count(Order.id).label('orders')
        ).filter(
            Order.storeID == store.id
        ).group_by(Order.userID).all()
        
        total_customers = len(all_customers)
        repeat_customers = len([c for c in all_customers if c.orders > 1])
        new_customers = total_customers - repeat_customers
        
        # Customer by institution
        institution_stats = db.session.query(
            User.institutionID,
            func.count(func.distinct(Order.userID)).label('customer_count')
        ).join(Order).filter(
            Order.storeID == store.id
        ).group_by(User.institutionID).all()
        
        from models.users import Institution
        institution_data = []
        for stat in institution_stats:
            if stat.institutionID:
                inst = Institution.query.get(stat.institutionID)
                institution_data.append({
                    "institution": inst.name if inst else "Unknown",
                    "customers": stat.customer_count
                })
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "topCustomers": top_customers_data,
                    "breakdown": {
                        "total": total_customers,
                        "repeat": repeat_customers,
                        "new": new_customers,
                        "repeatRate": round((repeat_customers / total_customers * 100) if total_customers > 0 else 0, 1)
                    },
                    "byInstitution": institution_data
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get customer analytics error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@store_analytics_bp.route('/reviews', methods=['GET'])
@store_owner_required
def get_review_analytics():
    """Get review analytics"""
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
        
        # Rating distribution
        rating_dist = db.session.query(
            Review.rating,
            func.count(Review.id).label('count')
        ).filter(
            Review.storeID == store.id
        ).group_by(Review.rating).all()
        
        distribution = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}
        for r in rating_dist:
            distribution[int(r[0])] = int(r[1])
        
        total_reviews = sum(distribution.values())
        
        # Recent reviews
        recent_reviews = Review.query.filter_by(
            storeID=store.id
        ).order_by(Review.dateCreated.desc()).limit(10).all()
        
        recent_data = [
            {
                "id": str(r.id),
                "rating": r.rating,
                "comment": r.comment,
                "userName": r.user.firstName + " " + r.user.lastName if r.user else "Anonymous",
                "productName": r.product.name if r.product else None,
                "createdAt": r.dateCreated.isoformat() if r.dateCreated else None
            }
            for r in recent_reviews
        ]
        
        # Rating trend (last 6 months)
        six_months_ago = datetime.utcnow() - timedelta(days=180)
        monthly_ratings = db.session.query(
            extract('year', Review.dateCreated).label('year'),
            extract('month', Review.dateCreated).label('month'),
            func.avg(Review.rating).label('avg_rating'),
            func.count(Review.id).label('count')
        ).filter(
            Review.storeID == store.id,
            Review.dateCreated >= six_months_ago
        ).group_by(
            extract('year', Review.dateCreated),
            extract('month', Review.dateCreated)
        ).order_by(
            extract('year', Review.dateCreated),
            extract('month', Review.dateCreated)
        ).all()
        
        trend_data = [
            {
                "month": f"{int(m.year)}-{int(m.month):02d}",
                "averageRating": round(float(m.avg_rating), 2) if m.avg_rating is not None else 0.0,
                "count": m.count
            }
            for m in monthly_ratings
        ]
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "overview": {
                        "totalReviews": total_reviews,
                        "averageRating": float(store.rating) if store.rating is not None else 0.0,
                        "distribution": distribution
                    },
                    "recentReviews": recent_data,
                    "trend": trend_data
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get review analytics error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@store_analytics_bp.route('/transactions', methods=['GET'])
@store_owner_required
def get_transactions():
    """Get transaction history"""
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
        
        page = request.args.get('page', 1, type=int)
        per_page = min(request.args.get('per_page', 20, type=int), 100)
        status = request.args.get('status')
        
        query = Transaction.query.join(Order).filter(Order.storeID == store.id)
        
        if status:
            try:
                query = query.filter(Transaction.status == TransactionStatus(status))
            except ValueError:
                pass
        
        query = query.order_by(Transaction.dateCreated.desc())
        
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        transactions_data = [
            {
                "id": str(t.id),
                "reference": t.reference,
                "orderNumber": t.order.orderNumber if t.order else None,
                "amount": float(t.amount),
                "status": t.status.value,
                "type": t.type.value if t.type else None,
                "dateCreated": t.dateCreated.isoformat() if t.dateCreated else None
            }
            for t in pagination.items
        ]
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "transactions": transactions_data,
                    "pagination": {
                        "page": pagination.page,
                        "perPage": pagination.per_page,
                        "total": pagination.total,
                        "pages": pagination.pages,
                        "hasNext": pagination.has_next,
                        "hasPrev": pagination.has_prev
                    }
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get transactions error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@store_analytics_bp.route('/payouts', methods=['GET'])
@store_owner_required
def get_payouts():
    """Get payout history and pending payouts"""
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
        
        # Pending escrows (money held)
        pending_escrows = Escrow.query.join(Order).filter(
            Order.storeID == store.id,
            Escrow.status == EscrowStatus.HOLDING
        ).order_by(Escrow.holdUntil.asc()).all()
        
        pending_data = [
            {
                "id": str(e.id),
                "orderNumber": e.order.orderNumber if e.order else None,
                "amount": float(e.amount),
                "releaseDate": e.releaseDate.isoformat() if e.releaseDate else None,
                "daysUntilRelease": (e.releaseDate.date() - datetime.utcnow().date()).days if e.releaseDate else None
            }
            for e in pending_escrows
        ]
        
        total_pending = sum(float(e.amount) for e in pending_escrows)
        
        # Released escrows (completed payouts)
        released_escrows = Escrow.query.join(Order).filter(
            Order.storeID == store.id,
            Escrow.status == EscrowStatus.RELEASED
        ).order_by(Escrow.releasedAt.desc()).limit(20).all()
        
        released_data = [
            {
                "id": str(e.id),
                "orderNumber": e.order.orderNumber if e.order else None,
                "amount": float(e.amount),
                "releasedAt": e.releasedAt.isoformat() if e.releasedAt else None
            }
            for e in released_escrows
        ]
        
        total_released = db.session.query(
            func.sum(Escrow.amount)
        ).join(Order).filter(
            Order.storeID == store.id,
            Escrow.status == EscrowStatus.RELEASED
        ).scalar() or 0
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "pending": {
                        "items": pending_data,
                        "total": total_pending
                    },
                    "released": {
                        "items": released_data,
                        "total": float(total_released)
                    }
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get payouts error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@store_analytics_bp.route('/payouts/request', methods=['POST'])
@store_owner_required
def request_payout():
    """Request a payout to MoMo or bank account"""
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
        
        # Check if store has a payout account
        default_account = Account.query.filter_by(
            storeID=store.id,
            isDefault=True
        ).first()
        
        if not default_account:
            return jsonify({
                "error": {
                    "status": "PRECONDITION_FAILED",
                    "message": "Please add a payout account (MoMo or Bank) in store settings first",
                    "code": 412
                }
            }), 412
        
        # Get optional parameters
        amount = data.get('amount')
        account_id = data.get('accountId')
        
        # Validate account_id if provided
        if account_id:
            if not validate_uuid(account_id):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Invalid account ID",
                        "code": 400
                    }
                }), 400
            
            # Verify account belongs to store
            account = Account.query.filter_by(id=account_id, storeID=store.id).first()
            if not account:
                return jsonify({
                    "error": {
                        "status": "NOT_FOUND",
                        "message": "Account not found",
                        "code": 404
                    }
                }), 404
        
        # Parse amount
        from decimal import Decimal, InvalidOperation
        payout_amount = None
        if amount is not None:
            try:
                payout_amount = Decimal(str(amount))
            except (InvalidOperation, ValueError):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Invalid amount format",
                        "code": 400
                    }
                }), 400
        
        # Request payout
        result = PayoutProcessor.request_manual_payout(
            store=store,
            amount=payout_amount or Decimal('0'),
            account_id=account_id or ''
        )
        
        if result.get('success'):
            # Send payout confirmation email
            try:
                EmailService.send_payout_notification(
                    email=user.email,
                    store_name=store.storeName,
                    amount=result.get('amount', 0),
                    reference=result.get('reference', '')
                )
            except Exception as email_err:
                logger.error(f"Failed to send payout email: {email_err}")

            return jsonify({
                "success": {
                    "status": "OK",
                    "message": result.get('message'),
                    "code": 200,
                    "data": {
                        "transactionId": result.get('transactionID'),
                        "reference": result.get('reference'),
                        "amount": result.get('amount'),
                        "account": result.get('account')
                    }
                }
            }), 200
        else:
            return jsonify({
                "error": {
                    "status": "PAYOUT_FAILED",
                    "message": result.get('error'),
                    "code": 400
                }
            }), 400
        
    except Exception as e:
        logger.error(f"Request payout error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@store_analytics_bp.route('/earnings', methods=['GET'])
@store_owner_required
def get_earnings_summary():
    """Get earnings summary for the store"""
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
        
        period = request.args.get('period', 'all')
        
        summary = PayoutProcessor.get_earnings_summary(store, period)
        
        # Add payout account info
        default_account = Account.query.filter_by(
            storeID=store.id,
            isDefault=True
        ).first()
        
        summary['payoutAccount'] = default_account.to_dict() if default_account else None
        summary['hasPayoutAccount'] = default_account is not None
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": summary
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get earnings summary error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


# ==================== ENTERPRISE ANALYTICS (Advanced Insights) ====================

@store_analytics_bp.route('/enterprise/insights', methods=['GET'])
@store_owner_required
def get_enterprise_insights():
    """
    Get advanced analytics insights - ENTERPRISE PLAN ONLY
    Includes: Top selling products intel, product performance scores, 
    sales predictions, and algorithmic recommendations
    """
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
        
        # Check if store has Enterprise subscription
        from models.store import Subscription, SubscriptionPlan
        
        subscription = Subscription.query.filter_by(
            storeID=store.id,
            isActive=True
        ).first()
        
        if not subscription or subscription.plan != SubscriptionPlan.ENTERPRISE:
            return jsonify({
                "error": {
                    "status": "PLAN_REQUIRED",
                    "message": "Advanced insights are only available for Enterprise plan subscribers. Please upgrade to access this feature.",
                    "code": 403,
                    "data": {
                        "currentPlan": subscription.plan.value if subscription else None,
                        "requiredPlan": "enterprise"
                    }
                }
            }), 403
        
        # Check subscription expiry
        if subscription.expiresAt and subscription.expiresAt < datetime.utcnow():
            return jsonify({
                "error": {
                    "status": "SUBSCRIPTION_EXPIRED",
                    "message": "Your Enterprise subscription has expired. Please renew to access advanced insights.",
                    "code": 403
                }
            }), 403
        
        # Date ranges for analysis
        today = datetime.utcnow().date()
        last_30_days = today - timedelta(days=30)
        last_7_days = today - timedelta(days=7)
        last_90_days = today - timedelta(days=90)
        
        # ========== TOP SELLING PRODUCTS INTEL ==========
        top_products = db.session.query(
            Product.id,
            Product.name,
            Product.price,
            Product.quantity,
            Product.thumbnail,
            func.sum(OrderItem.quantity).label('units_sold'),
            func.sum(OrderItem.subtotal).label('revenue'),
            func.count(OrderItem.id).label('order_count')
        ).join(
            OrderItem, OrderItem.productID == Product.id
        ).join(
            Order, Order.id == OrderItem.orderID
        ).filter(
            Product.storeID == store.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED]),
            Order.completedAt >= last_30_days
        ).group_by(
            Product.id
        ).order_by(
            func.sum(OrderItem.subtotal).desc()
        ).limit(10).all()
        
        top_products_data = []
        for p in top_products:
            # Calculate performance score (0-100)
            performance_score = _calculate_product_performance_score(
                units_sold=p.units_sold,
                revenue=float(p.revenue),
                order_count=p.order_count,
                stock_remaining=p.quantity
            )
            
            top_products_data.append({
                "id": str(p.id),
                "name": p.name,
                "thumbnail": p.thumbnail,
                "price": float(p.price),
                "unitsSold": p.units_sold,
                "revenue": float(p.revenue),
                "orderCount": p.order_count,
                "stockRemaining": p.quantity,
                "performanceScore": performance_score,
                "performanceLabel": _get_performance_label(performance_score)
            })
        
        # ========== PRODUCT PERFORMANCE ANALYSIS ==========
        all_products = Product.query.filter_by(
            storeID=store.id,
            status=ProductStatus.ACTIVE
        ).all()
        
        product_insights = []
        underperforming = []
        trending_up = []
        
        for product in all_products:
            # Get sales data for this product
            current_period_sales = db.session.query(
                func.sum(OrderItem.quantity),
                func.sum(OrderItem.subtotal)
            ).join(Order).filter(
                OrderItem.productID == product.id,
                Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED]),
                Order.completedAt >= last_30_days
            ).first()
            
            previous_period_sales = db.session.query(
                func.sum(OrderItem.quantity),
                func.sum(OrderItem.subtotal)
            ).join(Order).filter(
                OrderItem.productID == product.id,
                Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED]),
                Order.completedAt >= last_90_days,
                Order.completedAt < last_30_days
            ).first()
            
            current_units = current_period_sales[0] if current_period_sales is not None else 0
            current_revenue = float(current_period_sales[1] if current_period_sales is not None else 0)
            prev_units = previous_period_sales[0] if previous_period_sales is not None else 0
            
            # Calculate growth
            growth_rate = 0
            if prev_units > 0:
                growth_rate = ((current_units - prev_units) / prev_units) * 100
            
            # Get view count for conversion analysis
            view_to_sale_ratio = 0
            if product.viewCount > 0 and current_units > 0:
                view_to_sale_ratio = (current_units / product.viewCount) * 100
            
            insight = {
                "productId": str(product.id),
                "name": product.name,
                "currentPeriodSales": current_units,
                "currentPeriodRevenue": current_revenue,
                "previousPeriodSales": prev_units,
                "growthRate": round(growth_rate, 1),
                "viewCount": product.viewCount,
                "conversionRate": round(view_to_sale_ratio, 2),
                "stockLevel": product.quantity,
                "recommendation": _generate_product_recommendation(
                    current_units, prev_units, growth_rate, 
                    product.quantity, view_to_sale_ratio
                )
            }
            
            product_insights.append(insight)
            
            # Categorize products
            if current_units == 0 and product.viewCount > 10:
                underperforming.append(insight)
            elif growth_rate > 20:
                trending_up.append(insight)
        
        # ========== SALES PREDICTIONS ==========
        # Simple prediction based on recent trends
        weekly_sales = db.session.query(
            func.date_trunc('week', Order.completedAt).label('week'),
            func.sum(Order.totalAmount).label('revenue'),
            func.count(Order.id).label('orders')
        ).filter(
            Order.storeID == store.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED]),
            Order.completedAt >= last_90_days
        ).group_by('week').order_by('week').all()
        
        # Calculate average weekly growth
        weekly_revenues = [float(w.revenue) for w in weekly_sales if w.revenue]
        predicted_next_week = 0
        avg_weekly_revenue = 0
        growth_trend = "stable"
        
        if len(weekly_revenues) >= 2:
            avg_weekly_revenue = sum(weekly_revenues) / len(weekly_revenues)
            recent_avg = sum(weekly_revenues[-3:]) / min(3, len(weekly_revenues[-3:]))
            older_avg = sum(weekly_revenues[:-3]) / max(1, len(weekly_revenues[:-3])) if len(weekly_revenues) > 3 else recent_avg
            
            if older_avg > 0:
                trend_rate = (recent_avg - older_avg) / older_avg
                if trend_rate > 0.1:
                    growth_trend = "growing"
                    predicted_next_week = recent_avg * 1.1
                elif trend_rate < -0.1:
                    growth_trend = "declining"
                    predicted_next_week = recent_avg * 0.95
                else:
                    growth_trend = "stable"
                    predicted_next_week = recent_avg
            else:
                predicted_next_week = recent_avg
        
        # ========== ALGORITHMIC RECOMMENDATIONS ==========
        recommendations = _generate_store_recommendations(
            store=store,
            top_products=top_products_data,
            underperforming=underperforming,
            trending_up=trending_up,
            growth_trend=growth_trend,
            avg_weekly_revenue=avg_weekly_revenue
        )
        
        # ========== CUSTOMER INSIGHTS ==========
        # Top customers (repeat buyers)
        top_customers = db.session.query(
            User.id,
            User.displayName,
            func.count(Order.id).label('order_count'),
            func.sum(Order.totalAmount).label('total_spent')
        ).join(
            Order, Order.userID == User.id
        ).filter(
            Order.storeID == store.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED])
        ).group_by(
            User.id
        ).order_by(
            func.sum(Order.totalAmount).desc()
        ).limit(5).all()
        
        top_customers_data = [{
            "id": str(c.id),
            "displayName": c.displayName,
            "orderCount": c.order_count,
            "totalSpent": float(c.total_spent),
            "loyaltyTier": "Gold" if c.order_count >= 10 else "Silver" if c.order_count >= 5 else "Bronze"
        } for c in top_customers]
        
        # ========== CATEGORY PERFORMANCE ==========
        category_performance = db.session.query(
            Product.category,
            func.sum(OrderItem.quantity).label('units_sold'),
            func.sum(OrderItem.subtotal).label('revenue')
        ).join(
            OrderItem, OrderItem.productID == Product.id
        ).join(
            Order, Order.id == OrderItem.orderID
        ).filter(
            Product.storeID == store.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED]),
            Order.completedAt >= last_30_days
        ).group_by(
            Product.category
        ).all()
        
        category_data = [{
            "category": cp.category.value if cp.category else "uncategorized",
            "unitsSold": cp.units_sold or 0,
            "revenue": float(cp.revenue or 0)
        } for cp in category_performance]
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "generatedAt": datetime.utcnow().isoformat(),
                    "period": "last_30_days",
                    "topSellingProducts": top_products_data,
                    "productInsights": {
                        "total": len(product_insights),
                        "trending": trending_up[:5],
                        "underperforming": underperforming[:5],
                        "all": product_insights[:20]  # Limit to avoid huge response
                    },
                    "salesPrediction": {
                        "predictedNextWeekRevenue": round(predicted_next_week, 2),
                        "averageWeeklyRevenue": round(avg_weekly_revenue, 2),
                        "growthTrend": growth_trend,
                        "confidence": "medium" if len(weekly_revenues) >= 4 else "low"
                    },
                    "recommendations": recommendations,
                    "topCustomers": top_customers_data,
                    "categoryPerformance": category_data
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get enterprise insights error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


def _calculate_product_performance_score(units_sold: int, revenue: float, order_count: int, stock_remaining: int) -> int:
    """Calculate a product performance score from 0-100"""
    score = 0
    
    # Units sold weight (40%)
    if units_sold >= 50:
        score += 40
    elif units_sold >= 20:
        score += 30
    elif units_sold >= 10:
        score += 20
    elif units_sold >= 5:
        score += 10
    elif units_sold > 0:
        score += 5
    
    # Revenue weight (30%)
    if revenue >= 1000:
        score += 30
    elif revenue >= 500:
        score += 25
    elif revenue >= 200:
        score += 15
    elif revenue >= 50:
        score += 10
    elif revenue > 0:
        score += 5
    
    # Order frequency weight (20%)
    if order_count >= 20:
        score += 20
    elif order_count >= 10:
        score += 15
    elif order_count >= 5:
        score += 10
    elif order_count > 0:
        score += 5
    
    # Stock health (10%)
    if stock_remaining > 20:
        score += 10
    elif stock_remaining > 10:
        score += 7
    elif stock_remaining > 0:
        score += 3
    
    return min(100, score)


def _get_performance_label(score: int) -> str:
    """Get human-readable performance label"""
    if score >= 80:
        return "Excellent"
    elif score >= 60:
        return "Good"
    elif score >= 40:
        return "Average"
    elif score >= 20:
        return "Below Average"
    else:
        return "Needs Attention"


def _generate_product_recommendation(current_sales: int, prev_sales: int, growth_rate: float, stock: int, conversion_rate: float) -> dict:
    """Generate actionable recommendation for a product"""
    recommendation = {
        "action": "maintain",
        "priority": "low",
        "message": "Product is performing well. Maintain current strategy."
    }
    
    # Low stock alert
    if stock <= 5 and current_sales > 0:
        return {
            "action": "restock",
            "priority": "high",
            "message": f"Low stock alert! Only {stock} units remaining. Restock soon to avoid stockouts."
        }
    
    # No sales but has views - pricing or description issue
    if current_sales == 0 and conversion_rate == 0:
        return {
            "action": "optimize",
            "priority": "medium",
            "message": "Product has views but no sales. Consider adjusting price, improving description, or adding better images."
        }
    
    # Declining sales
    if growth_rate < -20:
        return {
            "action": "promote",
            "priority": "medium",
            "message": "Sales declining. Consider running a promotion or featuring this product."
        }
    
    # Growing fast - capitalize
    if growth_rate > 50:
        return {
            "action": "scale",
            "priority": "high",
            "message": "Product is trending! Consider increasing stock and featuring it prominently."
        }
    
    # Low conversion rate
    if conversion_rate < 1 and current_sales > 0:
        return {
            "action": "optimize",
            "priority": "low",
            "message": "Low conversion rate. Review product images and description to improve appeal."
        }
    
    return recommendation


def _generate_store_recommendations(store, top_products, underperforming, trending_up, growth_trend, avg_weekly_revenue) -> list:
    """Generate actionable store-level recommendations"""
    recommendations = []
    
    # Inventory recommendations
    if len(underperforming) > 3:
        recommendations.append({
            "type": "inventory",
            "priority": "medium",
            "title": "Review Underperforming Products",
            "message": f"You have {len(underperforming)} products with views but no recent sales. Consider adjusting prices or descriptions.",
            "actionUrl": "/store/products?filter=underperforming"
        })
    
    # Capitalize on trending products
    if len(trending_up) > 0:
        trending_names = ", ".join([p["name"] for p in trending_up[:3]])
        recommendations.append({
            "type": "opportunity",
            "priority": "high",
            "title": "Capitalize on Trending Products",
            "message": f"These products are growing fast: {trending_names}. Consider featuring them or increasing stock.",
            "actionUrl": "/store/products?filter=trending"
        })
    
    # Sales trend warnings
    if growth_trend == "declining":
        recommendations.append({
            "type": "alert",
            "priority": "high",
            "title": "Sales Declining",
            "message": "Your sales have been declining recently. Consider running promotions or adding new products.",
            "actionUrl": "/store/products"
        })
    elif growth_trend == "growing":
        recommendations.append({
            "type": "success",
            "priority": "low",
            "title": "Great Progress!",
            "message": "Your sales are growing! Keep up the good work and consider expanding your product range.",
            "actionUrl": "/store/analytics"
        })
    
    # Product count recommendation
    product_count = store.productCount if hasattr(store, 'productCount') else 0
    if product_count < 10:
        recommendations.append({
            "type": "growth",
            "priority": "medium",
            "title": "Expand Your Catalog",
            "message": f"You have {product_count} products. Stores with 20+ products typically see 3x more sales.",
            "actionUrl": "/store/products/new"
        })
    
    # Featured products recommendation
    featured_count = len([p for p in top_products if p.get("performanceScore", 0) >= 60])
    if featured_count > 0 and len(top_products) > featured_count:
        recommendations.append({
            "type": "opportunity",
            "priority": "low",
            "title": "Feature Your Best Products",
            "message": f"You have {featured_count} high-performing products. Consider featuring them to boost visibility.",
            "actionUrl": "/store/products?sort=performance"
        })
    
    # Sort by priority
    priority_order = {"high": 0, "medium": 1, "low": 2}
    recommendations.sort(key=lambda x: priority_order.get(x["priority"], 3))
    
    return recommendations[:5]  # Return top 5 recommendations
