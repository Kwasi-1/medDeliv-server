"""
User Wishlist Routes
Manage user's wishlist
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
import logging

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import validate_uuid, get_pagination_from_request
from security.auth import jwt_required
from models.operations import Wishlist, Product, ProductStatus
from models.store import Store, StoreStatus

logger = logging.getLogger(__name__)

wishlist_bp = Blueprint('wishlist', __name__, url_prefix='/api/v1/wishlist')


@wishlist_bp.route('', methods=['GET'])
@jwt_required
def get_wishlist():
    """Get user's wishlist"""
    try:
        user = g.current_user
        pagination = get_pagination_from_request()
        
        query = Wishlist.query.filter_by(userID=user.id).order_by(
            Wishlist.dateCreated.desc()
        )
        
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        wishlist_items = []
        for item in result["items"]:
            if item.product and item.product.status == ProductStatus.ACTIVE:
                product_data = item.product.to_dict(include_store=True)
                product_data["wishlistItemID"] = str(item.id)
                product_data["addedAt"] = item.dateCreated.isoformat() if item.dateCreated else None
                wishlist_items.append(product_data)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "wishlist": wishlist_items,
                    "pagination": result["pagination"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get wishlist error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@wishlist_bp.route('', methods=['POST'])
@jwt_required
def add_to_wishlist():
    """Add product to wishlist"""
    try:
        user = g.current_user
        data = request.get_json()
        
        product_id = data.get('productID')
        
        if not product_id or not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Valid product ID is required",
                    "code": 400
                }
            }), 400
        
        # Check if product exists and is active
        product = Product.query.join(Store).filter(
            Product.id == product_id,
            Product.status == ProductStatus.ACTIVE,
            Store.status == StoreStatus.ACTIVE
        ).first()
        
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found or unavailable",
                    "code": 404
                }
            }), 404
        
        # Check if already in wishlist
        existing = Wishlist.query.filter_by(
            userID=user.id,
            productID=product_id
        ).first()
        
        if existing:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "Product already in wishlist",
                    "code": 409
                }
            }), 409
        
        # Add to wishlist
        wishlist_item = Wishlist(
            userID=user.id,
            productID=product_id
        )
        db.session.add(wishlist_item)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Product added to wishlist",
                "code": 201,
                "data": {
                    "wishlistItemID": str(wishlist_item.id),
                    "product": product.to_dict()
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Add to wishlist error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@wishlist_bp.route('/<product_id>', methods=['DELETE'])
@jwt_required
def remove_from_wishlist(product_id: str):
    """Remove product from wishlist"""
    try:
        user = g.current_user
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        wishlist_item = Wishlist.query.filter_by(
            userID=user.id,
            productID=product_id
        ).first()
        
        if not wishlist_item:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not in wishlist",
                    "code": 404
                }
            }), 404
        
        db.session.delete(wishlist_item)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Product removed from wishlist",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Remove from wishlist error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@wishlist_bp.route('/check/<product_id>', methods=['GET'])
@jwt_required
def check_wishlist(product_id: str):
    """Check if product is in wishlist"""
    try:
        user = g.current_user
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        exists = Wishlist.query.filter_by(
            userID=user.id,
            productID=product_id
        ).first() is not None
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "inWishlist": exists
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Check wishlist error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@wishlist_bp.route('/clear', methods=['DELETE'])
@jwt_required
def clear_wishlist():
    """Clear entire wishlist"""
    try:
        user = g.current_user
        
        Wishlist.query.filter_by(userID=user.id).delete()
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Wishlist cleared",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Clear wishlist error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
