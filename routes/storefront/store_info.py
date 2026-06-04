"""
routes/storefront/store_info.py
Public store/tenant info for the online storefront.
Auth: storefront_api_key_required (X-API-Key)
"""
from flask import Blueprint, jsonify, g

from security.auth import storefront_api_key_required, ecommerce_module_required
from models.tenants import Tenant

storefront_store_info_bp = Blueprint("storefront_store_info", __name__, url_prefix="/api/v1/storefront/store")


@storefront_store_info_bp.route("", methods=["GET"])
@storefront_api_key_required
@ecommerce_module_required
def get_store_info():
    """Return public-facing tenant/storefront info."""
    tenant = g.current_tenant
    return jsonify({
        "success": {
            "status": "OK",
            "code": 200,
            "data": {
                "store": {
                    "id": str(tenant.id),
                    "name": tenant.business_name,
                    "slug": tenant.slug,
                    "description": tenant.description,
                    "email": tenant.email,
                    "phoneNumber": tenant.phoneNumber,
                    "logo": tenant.logo,
                    "banner": tenant.banner,
                }
            }
        }
    }), 200
