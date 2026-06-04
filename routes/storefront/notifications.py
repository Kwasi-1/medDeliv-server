"""
routes/storefront/notifications.py
Customer notifications (online storefront).
Auth: customer_required
Migrated from: routes/custom/notifications.py (Campuzon)
TODO Step 7: Port notification routes here.
"""
from flask import Blueprint

storefront_notifications_bp = Blueprint("storefront_notifications", __name__, url_prefix="/api/v1/storefront/notifications")


@storefront_notifications_bp.route("/ping")
def ping():
    return {"status": "stub", "route": "storefront_notifications"}, 200
