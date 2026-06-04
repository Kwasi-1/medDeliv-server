"""
routes/storefront/reviews.py
Product and store reviews (online storefront).
Auth: customer_required
Migrated from: routes/custom/reviews.py (Campuzon)
TODO Step 7: Port review routes here.
"""
from flask import Blueprint

storefront_reviews_bp = Blueprint("storefront_reviews", __name__, url_prefix="/api/v1/storefront/reviews")


@storefront_reviews_bp.route("/ping")
def ping():
    return {"status": "stub", "route": "storefront_reviews"}, 200
