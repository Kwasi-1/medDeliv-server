"""
Public Marketplace Routes for MedDeliv Storefront.
No authentication is required for these endpoints.
"""
from __future__ import annotations
import json
import logging
from flask import Blueprint, request, jsonify
from sqlalchemy import or_

from helpers.extensions.database import db
from models.tenants import Tenant
from models.operations import Product, ProductStatus, DrugCategory

logger = logging.getLogger(__name__)

public_marketplace_bp = Blueprint('public_marketplace', __name__, url_prefix='/api/v1/public')


@public_marketplace_bp.route('/pharmacies', methods=['GET'])
def get_pharmacies():
    """
    GET /pharmacies
    List active pharmacies with optional filters for campus (university_id),
    city, and delivery enablement. Paginated.
    """
    try:
        query = Tenant.query.filter_by(is_active=True)

        university_id = request.args.get('university_id')
        if university_id:
            query = query.filter(Tenant.university_ids.like(f'%{university_id}%'))

        city = request.args.get('city')
        if city:
            query = query.filter(Tenant.city.ilike(f'%{city.strip()}%'))

        delivery_enabled_raw = request.args.get('delivery_enabled')
        if delivery_enabled_raw is not None:
            is_delivery = delivery_enabled_raw.lower() == 'true'
            query = query.filter(Tenant.delivery_enabled == is_delivery)

        # Pagination
        page = request.args.get('page', 1, type=int)
        limit = request.args.get('limit', 20, type=int)

        pagination = query.paginate(page=page, per_page=limit, error_out=False)
        tenants = pagination.items

        pharmacies_list = []
        for t in tenants:
            pharmacies_list.append({
                "id": str(t.id),
                "slug": t.slug,
                "business_name": t.business_name,
                "logo": t.logo,
                "rating": float(str(t.rating)) if t.rating is not None else None,
                "delivery_enabled": t.delivery_enabled,
                "short_description": t.short_description,
                "city": t.city
            })

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "pharmacies": pharmacies_list,
                    "pagination": {
                        "total": pagination.total,
                        "pages": pagination.pages,
                        "page": pagination.page,
                        "limit": pagination.per_page,
                        "has_prev": pagination.has_prev,
                        "has_next": pagination.has_next
                    }
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Get pharmacies error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching pharmacies",
                "code": 500
            }
        }), 500


@public_marketplace_bp.route('/pharmacies/<slug>', methods=['GET'])
def get_pharmacy_by_slug(slug: str):
    """
    GET /pharmacies/:slug
    Look up an active pharmacy/tenant by its slug and return its full details.
    """
    try:
        tenant = Tenant.query.filter_by(slug=slug, is_active=True).first()
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Pharmacy not found",
                    "code": 404
                }
            }), 404

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "pharmacy": tenant.to_dict(include_api_prefix=False)
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Get pharmacy by slug error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching pharmacy details",
                "code": 500
            }
        }), 500


@public_marketplace_bp.route('/pharmacies/<slug>/products', methods=['GET'])
def get_pharmacy_products(slug: str):
    """
    GET /pharmacies/:slug/products
    Get products belonging to a specific active pharmacy/tenant by slug.
    Filters: drug_category, requires_rx, search query. Paginated.
    """
    try:
        tenant = Tenant.query.filter_by(slug=slug, is_active=True).first()
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Pharmacy not found",
                    "code": 404
                }
            }), 404

        query = Product.query.filter_by(tenant_id=tenant.id, status=ProductStatus.ACTIVE)

        # Filters
        drug_category_raw = request.args.get('drug_category')
        if drug_category_raw:
            try:
                dc = DrugCategory(drug_category_raw.lower())
                query = query.filter(Product.drug_category == dc)
            except ValueError:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"Invalid drug category: '{drug_category_raw}'",
                        "code": 400
                    }
                }), 400

        requires_rx_raw = request.args.get('requires_rx')
        if requires_rx_raw is not None:
            is_rx = requires_rx_raw.lower() == 'true'
            query = query.filter_by(requires_rx=is_rx)

        search_q = request.args.get('q') or request.args.get('search')
        if search_q:
            search_q = search_q.strip()
            query = query.filter(
                or_(
                    Product.name.ilike(f'%{search_q}%'),
                    Product.generic_name.ilike(f'%{search_q}%'),
                    Product.brand_name.ilike(f'%{search_q}%')
                )
            )

        # Pagination
        page = request.args.get('page', 1, type=int)
        limit = request.args.get('limit', 20, type=int)

        pagination = query.paginate(page=page, per_page=limit, error_out=False)
        products = pagination.items

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "products": [p.to_dict() for p in products],
                    "pagination": {
                        "total": pagination.total,
                        "pages": pagination.pages,
                        "page": pagination.page,
                        "limit": pagination.per_page,
                        "has_prev": pagination.has_prev,
                        "has_next": pagination.has_next
                    }
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Get pharmacy products error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching pharmacy products",
                "code": 500
            }
        }), 500


@public_marketplace_bp.route('/products/search', methods=['GET'])
def search_marketplace_products():
    """
    GET /products/search
    Cross-pharmacy marketplace product search.
    Filters: q (search string), drug_category, university_id. Paginated.
    """
    try:
        # Join Product with Tenant, ensuring both are active
        query = db.session.query(Product).join(Tenant, Product.tenant_id == Tenant.id)\
            .filter(Product.status == ProductStatus.ACTIVE)\
            .filter(Tenant.is_active == True)

        # Search Query on name, generic_name, and brand_name
        search_q = request.args.get('q')
        if search_q:
            search_q = search_q.strip()
            query = query.filter(
                or_(
                    Product.name.ilike(f'%{search_q}%'),
                    Product.generic_name.ilike(f'%{search_q}%'),
                    Product.brand_name.ilike(f'%{search_q}%')
                )
            )

        # Category Filter
        drug_category_raw = request.args.get('drug_category')
        if drug_category_raw:
            try:
                dc = DrugCategory(drug_category_raw.lower())
                query = query.filter(Product.drug_category == dc)
            except ValueError:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"Invalid drug category: '{drug_category_raw}'",
                        "code": 400
                    }
                }), 400

        # Campus Filter (checks if university_id is in Tenant.university_ids JSON array string)
        university_id = request.args.get('university_id')
        if university_id:
            query = query.filter(Tenant.university_ids.like(f'%{university_id}%'))

        # Pagination
        page = request.args.get('page', 1, type=int)
        limit = request.args.get('limit', 20, type=int)

        pagination = query.paginate(page=page, per_page=limit, error_out=False)
        products = pagination.items

        results = []
        for p in products:
            p_dict = p.to_dict()
            p_dict["pharmacy"] = {
                "business_name": p.tenant.business_name if p.tenant else None,
                "slug": p.tenant.slug if p.tenant else None,
                "logo": p.tenant.logo if p.tenant else None
            }
            results.append(p_dict)

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "products": results,
                    "pagination": {
                        "total": pagination.total,
                        "pages": pagination.pages,
                        "page": pagination.page,
                        "limit": pagination.per_page,
                        "has_prev": pagination.has_prev,
                        "has_next": pagination.has_next
                    }
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Search marketplace products error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred during marketplace search",
                "code": 500
            }
        }), 500
