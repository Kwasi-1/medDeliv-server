"""
Public Product Routes
Browse products without authentication
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify
from datetime import datetime
from sqlalchemy import and_, or_
import logging

from security.auth import InputSanitizer
from helpers.extensions.database import db, paginate_query
from helpers.extensions.cache import cached
from helpers.custom.utils import get_pagination_from_request, validate_uuid, track_product_view, get_client_ip
from models.operations import Product, ProductStatus, Category
from models.store import Store, StoreStatus, Subscription

logger = logging.getLogger(__name__)

products_bp = Blueprint('public_products', __name__, url_prefix='/api/v1/products')


def get_stores_with_active_subscription():
    """Get store IDs that have active, non-expired subscriptions"""
    now = datetime.utcnow()
    active_subs = Subscription.query.filter(
        Subscription.isActive == True,  # noqa: E712
        or_(
            Subscription.expiresAt.is_(None),
            Subscription.expiresAt > now
        )
    ).with_entities(Subscription.storeID).distinct().scalar_subquery()
    return active_subs


@products_bp.route('', methods=['GET'])
def get_products():
    """
    Get list of products with filtering and pagination
    Query params:
    - page: Page number (default: 1)
    - per_page: Items per page (default: 20, max: 100)
    - category: Filter by category
    - institution: Filter by institution ID
    - search: Search in product name
    - min_price: Minimum price
    - max_price: Maximum price
    - sort: Sort by (newest, price_low, price_high, popular)
    """
    try:
        pagination = get_pagination_from_request()
        
        # Get stores with active subscriptions
        active_subscription_stores = get_stores_with_active_subscription()
        
        # Base query for active products from stores with active subscriptions
        query = Product.query.join(Store).filter(
            Product.status == ProductStatus.ACTIVE,
            Product.isActive.is_(True),
            Store.status == StoreStatus.ACTIVE,
            Store.id.in_(active_subscription_stores)  # Only show products from stores with active subs
        )
        
        # Apply filters
        category = request.args.get('category')
        if category:
            try:
                cat_enum = Category(category)
                query = query.filter(Product.category == cat_enum)
            except ValueError:
                pass
        
        institution_id = request.args.get('institution')
        if institution_id and validate_uuid(institution_id):
            query = query.filter(Store.institutionID == institution_id)
        
        search = request.args.get('search', '').strip()
        search = InputSanitizer.sanitize_string(search)
        if search:
            query = query.filter(Product.name.ilike(f'%{search}%'))
        
        min_price = request.args.get('min_price', type=float)
        if min_price is not None:
            query = query.filter(Product.price >= min_price)
        
        max_price = request.args.get('max_price', type=float)
        if max_price is not None:
            query = query.filter(Product.price <= max_price)
        
        # Sorting
        sort = request.args.get('sort', 'newest')
        if sort == 'price_low':
            query = query.order_by(Product.price.asc())
        elif sort == 'price_high':
            query = query.order_by(Product.price.desc())
        elif sort == 'popular':
            query = query.order_by(Product.soldCount.desc())
        else:  # newest
            query = query.order_by(Product.dateCreated.desc())
        
        # Paginate
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        # Check if no products found when category is specified
        if result["pagination"]["total"] == 0:
            message = "No products found"
            if category:
                message = f"No products found in the '{category}' category"
            elif search:
                message = f"No products found matching '{search}'"
            
            return jsonify({
                "success": {
                    "status": "OK",
                    "code": 200,
                    "message": message,
                    "data": {
                        "products": [],
                        "pagination": result["pagination"]
                    }
                }
            }), 200
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "products": [p.to_dict(include_store=True) for p in result["items"]],
                    "pagination": result["pagination"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get products error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@products_bp.route('/<product_id>', methods=['GET'])
def get_product(product_id: str):
    """Get single product by ID with intelligent view tracking"""
    try:
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        # Get stores with active subscriptions
        active_subscription_stores = get_stores_with_active_subscription()
        
        product = Product.query.join(Store).filter(
            Product.id == product_id,
            Product.status == ProductStatus.ACTIVE,
            Store.status == StoreStatus.ACTIVE,
            Store.id.in_(active_subscription_stores)  # Only show if store has active subscription
        ).first()
        
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found",
                    "code": 404
                }
            }), 404
        
        # Track view with throttling (unique views per user/IP per hour)
        # Get user ID from JWT if authenticated (optional)
        user_id = None
        auth_header = request.headers.get('Authorization')
        if auth_header and auth_header.startswith('Bearer '):
            from security.auth import TokenManager
            token = auth_header.split(' ')[1]
            payload = TokenManager.decode_token(token)
            if payload:
                user_id = payload.get('sub')  # 'sub' contains the user_id
        
        track_product_view(
            product_id=product_id,
            user_id=user_id,
            ip_address=get_client_ip(),
            user_agent=request.headers.get('User-Agent'),
            referrer=request.headers.get('Referer'),
            throttle_seconds=3600  # 1 hour throttle
        )
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "product": product.to_dict(include_store=True)
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get product error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@products_bp.route('/featured', methods=['GET'])
@cached(ttl=300, key_prefix="featured_products")
def get_featured_products():
    """Get featured products (only non-expired featured with active subscriptions)"""
    try:
        now = datetime.utcnow()
        
        # Get stores with active subscriptions
        active_subscription_stores = get_stores_with_active_subscription()
        
        products = Product.query.join(Store).filter(
            Product.isFeatured.is_(True),
            Product.status == ProductStatus.ACTIVE,
            Product.isActive.is_(True),
            Store.status == StoreStatus.ACTIVE,
            Store.id.in_(active_subscription_stores),  # Only from stores with active subs
            or_(
                Product.featuredExpiresAt.is_(None),  # No expiry set (legacy)
                Product.featuredExpiresAt > now  # Not expired
            )
        ).order_by(Product.dateCreated.desc()).limit(12).all()
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "products": [p.to_dict(include_store=True) for p in products]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get featured products error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@products_bp.route('/categories', methods=['GET'])
@cached(ttl=3600, key_prefix="product_categories")
def get_categories():
    """Get all product categories"""
    try:
        categories = [
            {"value": cat.value, "name": cat.name.replace("_", " ").title()}
            for cat in Category
        ]
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "categories": categories
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get categories error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@products_bp.route('/<product_id>/reviews', methods=['GET'])
def get_product_reviews(product_id: str):
    """Get reviews for a product"""
    try:
        from models.operations import Review
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        pagination = get_pagination_from_request()
        
        query = Review.query.filter(
            Review.productID == product_id,
            Review.isVisible.is_(True)
        ).order_by(Review.dateCreated.desc())
        
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        reviews = []
        for review in result["items"]:
            review_dict = {
                "id": str(review.id),
                "rating": review.rating,
                "title": review.title,
                "comment": review.comment,
                "images": review.images,
                "isVerifiedPurchase": review.isVerifiedPurchase,
                "sellerResponse": review.sellerResponse,
                "dateCreated": review.dateCreated.isoformat() if review.dateCreated else None
            }
            if review.user:
                review_dict["user"] = {
                    "displayName": review.user.displayName or f"{review.user.firstName[0]}***",
                    "profileImage": review.user.profileImage
                }
            reviews.append(review_dict)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "reviews": reviews,
                    "pagination": result["pagination"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get product reviews error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
