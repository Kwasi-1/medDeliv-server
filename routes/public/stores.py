"""
Public Store Routes
Browse stores without authentication
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify
from datetime import datetime
from sqlalchemy import or_
import logging

from helpers.extensions.database import db, paginate_query
from helpers.extensions.cache import cached
from helpers.custom.utils import get_pagination_from_request, validate_uuid
from models.store import Store, StoreStatus, Subscription
from models.operations import Product, ProductStatus

logger = logging.getLogger(__name__)

stores_bp = Blueprint('public_stores', __name__, url_prefix='/api/v1/stores')


def get_stores_with_active_subscription():
    """Get store IDs that have active, non-expired subscriptions"""
    now = datetime.utcnow()
    active_subs = Subscription.query.filter(
        Subscription.isActive == True,
        or_(
            Subscription.expiresAt.is_(None),
            Subscription.expiresAt > now
        )
    ).with_entities(Subscription.storeID).distinct().scalar_subquery()
    return active_subs


@stores_bp.route('', methods=['GET'])
def get_stores():
    """Get list of stores with filtering (only stores with active subscriptions)"""
    try:
        pagination = get_pagination_from_request()
        
        # Get stores with active subscriptions
        active_subscription_stores = get_stores_with_active_subscription()
        
        query = Store.query.filter(
            Store.status == StoreStatus.ACTIVE,
            Store.id.in_(active_subscription_stores)  # Only stores with active subs
        )
        
        # Filter by institution
        institution_id = request.args.get('institution')
        if institution_id and validate_uuid(institution_id):
            query = query.filter(Store.institutionID == institution_id)
        
        # Search
        search = request.args.get('search', '').strip()
        if search:
            query = query.filter(Store.storeName.ilike(f'%{search}%'))
        
        # Sort
        sort = request.args.get('sort', 'popular')
        if sort == 'newest':
            query = query.order_by(Store.dateCreated.desc())
        elif sort == 'rating':
            query = query.order_by(Store.rating.desc().nullslast())
        else:  # popular
            query = query.order_by(Store.totalOrders.desc())
        
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "stores": [s.to_dict() for s in result["items"]],
                    "pagination": result["pagination"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get stores error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@stores_bp.route('/<store_identifier>', methods=['GET'])
def get_store(store_identifier: str):
    """Get store by ID or slug (only if has active subscription)"""
    try:
        # Get stores with active subscriptions
        active_subscription_stores = get_stores_with_active_subscription()
        
        # Try UUID first
        if validate_uuid(store_identifier):
            store = Store.query.filter(
                Store.id == store_identifier,
                Store.status == StoreStatus.ACTIVE,
                Store.id.in_(active_subscription_stores)
            ).first()
        else:
            # Try slug
            store = Store.query.filter(
                Store.storeSlug == store_identifier,
                Store.status == StoreStatus.ACTIVE,
                Store.id.in_(active_subscription_stores)
            ).first()
        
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
                    "store": store.to_dict()
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get store error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@stores_bp.route('/<store_identifier>/products', methods=['GET'])
def get_store_products(store_identifier: str):
    """Get products for a specific store"""
    try:
        # Find store
        if validate_uuid(store_identifier):
            store = Store.query.filter(
                Store.id == store_identifier,
                Store.status == StoreStatus.ACTIVE
            ).first()
        else:
            store = Store.query.filter(
                Store.storeSlug == store_identifier,
                Store.status == StoreStatus.ACTIVE
            ).first()
        
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        pagination = get_pagination_from_request()
        
        query = Product.query.filter(
            Product.storeID == store.id,
            Product.status == ProductStatus.ACTIVE,
            Product.isActive == True
        )
        
        # Filter by category
        category = request.args.get('category')
        if category:
            from models.operations import Category
            try:
                cat_enum = Category(category)
                query = query.filter(Product.category == cat_enum)
            except ValueError:
                pass
        
        # Sort
        sort = request.args.get('sort', 'newest')
        if sort == 'price_low':
            query = query.order_by(Product.price.asc())
        elif sort == 'price_high':
            query = query.order_by(Product.price.desc())
        elif sort == 'popular':
            query = query.order_by(Product.soldCount.desc())
        else:
            query = query.order_by(Product.dateCreated.desc())
        
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "store": store.to_dict(),
                    "products": [p.to_dict() for p in result["items"]],
                    "pagination": result["pagination"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get store products error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@stores_bp.route('/<store_id>/reviews', methods=['GET'])
def get_store_reviews(store_id: str):
    """Get reviews for a store"""
    try:
        from models.operations import Review
        
        if not validate_uuid(store_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid store ID",
                    "code": 400
                }
            }), 400
        
        pagination = get_pagination_from_request()
        
        query = Review.query.filter(
            Review.storeID == store_id,
            Review.isVisible == True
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
                    "displayName": review.user.displayName or "Anonymous"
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
        logger.error(f"Get store reviews error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
