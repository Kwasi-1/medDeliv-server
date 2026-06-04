"""
Storefront Products Routes
Browse products with storefront API key
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
from sqlalchemy import or_
import logging

from security.auth import storefront_api_key_required, ecommerce_module_required, InputSanitizer
from helpers.extensions.database import db, paginate_query
from helpers.extensions.cache import cached
from helpers.custom.utils import get_pagination_from_request, validate_uuid, track_product_view, get_client_ip
from models.operations import Product, ProductStatus, Category

logger = logging.getLogger(__name__)

storefront_products_bp = Blueprint('storefront_products', __name__, url_prefix='/api/v1/storefront/products')


@storefront_products_bp.route('', methods=['GET'])
@storefront_api_key_required
@ecommerce_module_required
def get_products():
    """Get list of products for the tenant"""
    try:
        tenant = g.current_tenant
        pagination = get_pagination_from_request()
        
        query = Product.query.filter(
            Product.tenant_id == tenant.id,
            Product.status == ProductStatus.ACTIVE,
            Product.isActive.is_(True)
        )
        
        category = request.args.get('category')
        if category:
            try:
                cat_enum = Category(category)
                query = query.filter(Product.category == cat_enum)
            except ValueError:
                pass
        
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
                    "products": [p.to_dict() for p in result["items"]],
                    "pagination": result["pagination"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get products error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@storefront_products_bp.route('/<product_id>', methods=['GET'])
@storefront_api_key_required
@ecommerce_module_required
def get_product(product_id: str):
    """Get single product"""
    try:
        tenant = g.current_tenant
        if not validate_uuid(product_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid product ID", "code": 400}}), 400
        
        product = Product.query.filter(
            Product.id == product_id,
            Product.tenant_id == tenant.id,
            Product.status == ProductStatus.ACTIVE,
            Product.isActive.is_(True)
        ).first()
        
        if not product:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Product not found", "code": 404}}), 404
        
        track_product_view(
            product_id=product_id,
            user_id=None,
            ip_address=get_client_ip(),
            user_agent=request.headers.get('User-Agent'),
            referrer=request.headers.get('Referer'),
            throttle_seconds=3600
        )
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {"product": product.to_dict()}
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get product error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@storefront_products_bp.route('/featured', methods=['GET'])
@storefront_api_key_required
@ecommerce_module_required
def get_featured_products():
    """Get featured products for the tenant"""
    try:
        tenant = g.current_tenant
        now = datetime.utcnow()
        
        products = Product.query.filter(
            Product.tenant_id == tenant.id,
            Product.isFeatured.is_(True),
            Product.status == ProductStatus.ACTIVE,
            Product.isActive.is_(True),
            or_(
                Product.featuredExpiresAt.is_(None),
                Product.featuredExpiresAt > now
            )
        ).order_by(Product.dateCreated.desc()).limit(12).all()
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {"products": [p.to_dict() for p in products]}
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get featured products error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@storefront_products_bp.route('/categories', methods=['GET'])
@storefront_api_key_required
@ecommerce_module_required
def get_categories():
    """Get categories"""
    try:
        categories = [{"value": cat.value, "name": cat.name.replace("_", " ").title()} for cat in Category]
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {"categories": categories}
            }
        }), 200
    except Exception as e:
        logger.error(f"Get categories error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
