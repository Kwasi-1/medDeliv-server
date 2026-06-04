"""
routes/platform/dashboard.py
Platform admin dashboard — cross-tenant stats, system health.
Auth: platform_admin_required()
Migrated from: routes/admin/dashboard.py (Campuzon)
TODO Step 7: Port admin dashboard here.
"""
from flask import Blueprint

platform_dashboard_bp = Blueprint("platform_dashboard", __name__, url_prefix="/api/v1/platform/dashboard")


@platform_dashboard_bp.route("/ping")
def ping():
    return {"status": "stub", "route": "platform_dashboard"}, 200
