"""
routes/tenant/analytics.py
Tenant analytics — sales reports, revenue charts.
Auth: staff_required()
Migrated from: routes/store/analytics.py (Campuzon)
TODO Step 7: Port analytics routes here.
"""
from flask import Blueprint

tenant_analytics_bp = Blueprint("tenant_analytics", __name__, url_prefix="/api/v1/tenant/analytics")


@tenant_analytics_bp.route("/ping")
def ping():
    return {"status": "stub", "route": "tenant_analytics"}, 200
