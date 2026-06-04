"""
routes/pos/products.py
POS product lookup — by SKU (barcode scan) or name search.
Auth: staff_required()
New — no Campuzon equivalent.

Endpoints (Section 9 of REPURPOSE_GUIDE.md):
    GET /api/v1/pos/products/lookup?sku=SKU123     → product details + stock
    GET /api/v1/pos/products/search?q=name         → fuzzy name search (fallback)
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
import logging

from security.auth import staff_required, pos_module_required
from models.operations import Product, ProductStatus

logger = logging.getLogger(__name__)

pos_products_bp = Blueprint("pos_products", __name__, url_prefix="/api/v1/pos/products")


def _product_pos_dict(product: Product) -> dict:
    """Compact product representation for the POS terminal."""
    return {
        "id": str(product.id),
        "name": product.name,
        "sku": product.sku,
        "price": float(str(product.price)),
        "comparePrice": float(str(product.comparePrice)) if product.comparePrice else None,
        "quantity": product.quantity,
        "thumbnail": product.thumbnail,
        "category": product.category.value if product.category else None,
        "status": product.status.value if product.status else None,
        "inStock": product.quantity > 0,
    }


@pos_products_bp.route("/lookup", methods=["GET"])
@staff_required()
@pos_module_required
def lookup_by_sku():
    """
    Look up a product by SKU (barcode scan).

    Query params:
        sku  (required)  — exact SKU string from barcode scanner

    Returns product details + current stock level so the POS terminal
    can immediately validate availability before adding to the cart.
    """
    try:
        tenant = g.current_tenant
        sku = request.args.get("sku", "").strip()

        if not sku:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "sku query parameter is required",
                    "code": 400
                }
            }), 400

        product = Product.query.filter(
            Product.tenant_id == tenant.id,
            Product.sku == sku,
            Product.isActive.is_(True)
        ).first()

        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": f"No product found with SKU '{sku}'",
                    "code": 404
                }
            }), 404

        if product.status == ProductStatus.DELETED:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product has been removed",
                    "code": 404
                }
            }), 404

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "product": _product_pos_dict(product)
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"POS SKU lookup error: {e}")
        return jsonify({
            "error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}
        }), 500


@pos_products_bp.route("/search", methods=["GET"])
@staff_required()
@pos_module_required
def search_by_name():
    """
    Fallback name search for the POS terminal (when cashier types a product name).

    Query params:
        q  (required)  — partial product name to search for
    """
    try:
        tenant = g.current_tenant
        query_str = request.args.get("q", "").strip()

        if not query_str or len(query_str) < 2:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Search query must be at least 2 characters",
                    "code": 400
                }
            }), 400

        products = Product.query.filter(
            Product.tenant_id == tenant.id,
            Product.isActive.is_(True),
            Product.status == ProductStatus.ACTIVE,
            Product.name.ilike(f"%{query_str}%")
        ).order_by(Product.name).limit(20).all()

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "products": [_product_pos_dict(p) for p in products],
                    "count": len(products)
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"POS product search error: {e}")
        return jsonify({
            "error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}
        }), 500
