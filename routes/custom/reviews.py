"""
User Reviews Routes
Submit and manage reviews
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
import logging

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import validate_uuid, get_pagination_from_request
from security.auth import jwt_required
from models.operations import Review, Order, OrderStatus, Product
from models.store import Store

logger = logging.getLogger(__name__)

reviews_bp = Blueprint('reviews', __name__, url_prefix='/api/v1/reviews')


@reviews_bp.route('/my-reviews', methods=['GET'])
@jwt_required
def get_my_reviews():
    """Get reviews written by the user"""
    try:
        user = g.current_user
        pagination = get_pagination_from_request()
        
        query = Review.query.filter_by(userID=user.id).order_by(
            Review.dateCreated.desc()
        )
        
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        reviews = []
        for review in result["items"]:
            review_data = {
                "id": str(review.id),
                "rating": review.rating,
                "title": review.title,
                "comment": review.comment,
                "images": review.images,
                "isVerifiedPurchase": review.isVerifiedPurchase,
                "sellerResponse": review.sellerResponse,
                "dateCreated": review.dateCreated.isoformat() if review.dateCreated else None
            }
            
            if review.product:
                review_data["product"] = {
                    "id": str(review.product.id),
                    "name": review.product.name,
                    "thumbnail": review.product.thumbnail
                }
            
            if review.store:
                review_data["store"] = {
                    "id": str(review.store.id),
                    "name": review.store.storeName
                }
            
            reviews.append(review_data)
        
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
        logger.error(f"Get my reviews error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@reviews_bp.route('/pending', methods=['GET'])
@jwt_required
def get_pending_reviews():
    """Get orders that can be reviewed"""
    try:
        user = g.current_user
        
        # Get completed orders without reviews
        completed_orders = Order.query.filter(
            Order.userID == user.id,
            Order.status == OrderStatus.COMPLETED
        ).all()
        
        pending_reviews = []
        
        for order in completed_orders:
            # Check if order has been reviewed
            existing_review = Review.query.filter_by(
                userID=user.id,
                orderID=order.id
            ).first()
            
            if not existing_review:
                pending_reviews.append({
                    "orderID": str(order.id),
                    "orderNumber": order.orderNumber,
                    "store": {
                        "id": str(order.store.id),
                        "name": order.store.storeName
                    } if order.store else None,
                    "items": [item.to_dict() for item in order.items],
                    "completedAt": order.completedAt.isoformat() if order.completedAt else None
                })
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "pendingReviews": pending_reviews
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get pending reviews error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@reviews_bp.route('', methods=['POST'])
@jwt_required
def create_review():
    """Create a new review"""
    try:
        user = g.current_user
        data = request.get_json()
        
        # Validate required fields
        rating = data.get('rating')
        if not rating or not isinstance(rating, int) or rating < 1 or rating > 5:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Rating must be between 1 and 5",
                    "code": 400
                }
            }), 400
        
        order_id = data.get('orderID')
        product_id = data.get('productID')
        store_id = data.get('storeID')
        
        if not order_id:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Order ID is required",
                    "code": 400
                }
            }), 400
        
        # Verify order belongs to user and is completed
        order = Order.query.filter_by(
            id=order_id,
            userID=user.id,
            status=OrderStatus.COMPLETED
        ).first()
        
        if not order:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Order not found or not eligible for review",
                    "code": 404
                }
            }), 404
        
        # Check if already reviewed this order
        existing = Review.query.filter_by(
            userID=user.id,
            orderID=order_id
        ).first()
        
        if existing:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "You have already reviewed this order",
                    "code": 409
                }
            }), 409
        
        # Determine what to review (product or store)
        target_product_id = None
        target_store_id = order.storeID
        
        if product_id and validate_uuid(product_id):
            # Verify product was in the order
            order_product_ids = [str(item.productID) for item in order.items if item.productID]
            if product_id in order_product_ids:
                target_product_id = product_id
        
        # Create review
        review = Review(
            userID=user.id,
            productID=target_product_id,
            storeID=target_store_id,
            orderID=order.id,
            rating=rating,
            title=data.get('title', '')[:100] if data.get('title') else None,
            comment=data.get('comment', '')[:1000] if data.get('comment') else None,
            images=data.get('images', [])[:5],  # Max 5 images
            isVerifiedPurchase=True
        )
        
        db.session.add(review)
        
        # Update product/store rating
        if target_product_id:
            product = Product.query.get(target_product_id)
            if product:
                # Calculate new average rating
                all_reviews = Review.query.filter_by(
                    productID=target_product_id,
                    isVisible=True
                ).all()
                total_rating = sum(r.rating for r in all_reviews) + rating
                new_count = len(all_reviews) + 1
                product.rating = round(total_rating / new_count, 1)
                product.reviewCount = new_count
        
        if target_store_id:
            store = Store.query.get(target_store_id)
            if store:
                all_store_reviews = Review.query.filter_by(
                    storeID=target_store_id,
                    isVisible=True
                ).all()
                total_rating = sum(r.rating for r in all_store_reviews) + rating
                new_count = len(all_store_reviews) + 1
                store.rating = round(total_rating / new_count, 1)
        
        db.session.commit()
        
        # Notify store owner
        from helpers.custom.notification_service import NotificationService
        from models.operations import NotificationType
        if order.store:
            NotificationService.create_and_push(
                user_id=order.store.ownerID,
                title="New Review",
                message=f"You received a {rating}-star review for order #{order.orderNumber}",
                notification_type=NotificationType.REVIEW,
                reference_type="review",
                reference_id=review.id
            )
            db.session.commit()
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Review submitted successfully",
                "code": 201,
                "data": {
                    "review": {
                        "id": str(review.id),
                        "rating": review.rating,
                        "title": review.title,
                        "comment": review.comment,
                        "isVerifiedPurchase": review.isVerifiedPurchase
                    }
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Create review error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@reviews_bp.route('/<review_id>', methods=['PUT'])
@jwt_required
def update_review(review_id: str):
    """Update own review"""
    try:
        user = g.current_user
        data = request.get_json()
        
        if not validate_uuid(review_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid review ID",
                    "code": 400
                }
            }), 400
        
        review = Review.query.filter_by(
            id=review_id,
            userID=user.id
        ).first()
        
        if not review:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Review not found",
                    "code": 404
                }
            }), 404
        
        # Update allowed fields
        if 'rating' in data:
            rating = data['rating']
            if isinstance(rating, int) and 1 <= rating <= 5:
                review.rating = rating
        
        if 'title' in data:
            review.title = data['title'][:100] if data['title'] else None
        
        if 'comment' in data:
            review.comment = data['comment'][:1000] if data['comment'] else None
        
        if 'images' in data:
            review.images = data['images'][:5]
        
        db.session.commit()
        
        # Recalculate ratings if rating changed
        if 'rating' in data:
            if review.productID:
                product = Product.query.get(review.productID)
                if product:
                    all_reviews = Review.query.filter_by(
                        productID=review.productID,
                        isVisible=True
                    ).all()
                    if all_reviews:
                        avg_rating = sum(r.rating for r in all_reviews) / len(all_reviews)
                        product.rating = round(avg_rating, 1)
            
            if review.storeID:
                store = Store.query.get(review.storeID)
                if store:
                    all_reviews = Review.query.filter_by(
                        storeID=review.storeID,
                        isVisible=True
                    ).all()
                    if all_reviews:
                        avg_rating = sum(r.rating for r in all_reviews) / len(all_reviews)
                        store.rating = round(avg_rating, 1)
            
            db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Review updated",
                "code": 200,
                "data": {
                    "review": {
                        "id": str(review.id),
                        "rating": review.rating,
                        "title": review.title,
                        "comment": review.comment
                    }
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Update review error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@reviews_bp.route('/<review_id>', methods=['DELETE'])
@jwt_required
def delete_review(review_id: str):
    """Delete own review"""
    try:
        user = g.current_user
        
        if not validate_uuid(review_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid review ID",
                    "code": 400
                }
            }), 400
        
        review = Review.query.filter_by(
            id=review_id,
            userID=user.id
        ).first()
        
        if not review:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Review not found",
                    "code": 404
                }
            }), 404
        
        product_id = review.productID
        store_id = review.storeID
        
        db.session.delete(review)
        db.session.commit()
        
        # Recalculate ratings
        if product_id:
            product = Product.query.get(product_id)
            if product:
                all_reviews = Review.query.filter_by(
                    productID=product_id,
                    isVisible=True
                ).all()
                if all_reviews:
                    avg_rating = sum(r.rating for r in all_reviews) / len(all_reviews)
                    product.rating = round(avg_rating, 1)
                    product.reviewCount = len(all_reviews)
                else:
                    product.rating = None
                    product.reviewCount = 0
        
        if store_id:
            store = Store.query.get(store_id)
            if store:
                all_reviews = Review.query.filter_by(
                    storeID=store_id,
                    isVisible=True
                ).all()
                if all_reviews:
                    avg_rating = sum(r.rating for r in all_reviews) / len(all_reviews)
                    store.rating = round(avg_rating, 1)
                else:
                    store.rating = None
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Review deleted",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Delete review error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
