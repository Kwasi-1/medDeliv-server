"""
Store Routes (Seller Routes)
Routes for store owners - store management, products, orders, analytics, wallet
"""
from .dashboard import store_dashboard_bp
from .products import store_products_bp
from .orders import store_orders_bp
from .settings import store_settings_bp
from .analytics import store_analytics_bp
from .wallet import store_wallet_bp

__all__ = [
    "store_dashboard_bp",
    "store_products_bp",
    "store_orders_bp",
    "store_settings_bp",
    "store_analytics_bp",
    "store_wallet_bp"
]
