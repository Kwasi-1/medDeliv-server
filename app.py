"""
HeadlessPOS Backend Application
Flask application factory and entry point
"""
from __future__ import annotations

# REMOVED: eventlet and eventlet.monkey_patch()

import os
import sys
import logging
from logging.handlers import RotatingFileHandler
from socketio.redis_manager import RedisManager
from redis import SSLConnection
# Sentry temporarily disabled due to Python 3.14+ eventlet/ssl bug
# import sentry_sdk
# from sentry_sdk.integrations.logging import LoggingIntegration
from flask import Flask, jsonify
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix

# Add the backend directory to Python path for proper imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from settings.config import Config
from helpers.extensions.database import db
from helpers.extensions.cache import cache
# ── WebSocket (SocketIO chat) — deferred to Phase 2 ──────────────────────────────────
# from helpers.extensions.websocket import socketio, register_handlers
# ───────────────────────────────────────────────────────────────────────────
from helpers.extensions.scheduler import init_scheduler
from helpers.custom.sms_service import init_sms
from helpers.custom.email_service import init_mail
# ── Firebase FCM — deferred (optional, Phase 2) ────────────────────────────────────
# from helpers.extensions.firebase import init_firebase
# ───────────────────────────────────────────────────────────────────────────

logger = logging.getLogger(__name__)


def _init_sentry(config_class):
    """Initialize Sentry SDK for error tracking and performance monitoring."""
    pass


def create_app(config_class=Config):
    """
    Application factory pattern
    Creates and configures the Flask application
    """
    # Initialize Sentry before creating the Flask app
    _init_sentry(config_class)
    
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
    
    # Initialize extensions
    db.init_app(app)
    cache.init_app(app)
    init_mail(app)  # Initialize Flask-Mail for email sending
    # ── Firebase FCM — deferred (Phase 2) ───────────────────────────────────────────
    # init_firebase(app)
    # ───────────────────────────────────────────────────────────────────────────
    
    # Configure CORS
    CORS(app, resources={
        r"/api/*": {
            "origins": app.config.get('CORS_ORIGINS', ['http://localhost:3000']),
            "methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            "allow_headers": ["Content-Type", "Authorization", "X-API-Key"],
            "supports_credentials": True
        }
    })
    
    # Configure logging
    configure_logging(app)
    
    # Register blueprints
    register_blueprints(app)
    
    # Register error handlers
    register_error_handlers(app)
    
    # -- WebSocket/SocketIO init -- deferred to Phase 2 -- commented out --

    # Create database tables
    with app.app_context():
        db.create_all()
        
        # Initialize SMS service (optional — graceful failure if not configured)
        if app.config.get('SMS_ENABLED', True):
            try:
                init_sms(app)
            except Exception as e:
                app.logger.warning(f'SMS service init skipped: {e}')
        
        # Initialize APScheduler for background tasks
        if app.config.get('SCHEDULER_ENABLED', True):
            init_scheduler(app)
            app.logger.info('APScheduler initialized for background tasks')
    
    # Health check endpoint
    @app.route('/health')
    def health_check():
        return jsonify({
            "status": "healthy",
            "service": "headlesspos-api",
            "version": "1.0.0"
        })
    
    
    @app.route('/api/v1')
    def api_info():
        return jsonify({
            "name": "HeadlessPOS API",
            "version": "1.0.0",
            "description": "Multi-tenant Headless Ecommerce + Point-of-Sale Backend"
        })
    
    return app


import os
import sys
import logging
from logging.handlers import RotatingFileHandler

def configure_logging(app):
    # 1. Define your custom format
    log_format = logging.Formatter(
        '%(asctime)s %(levelname)s: %(message)s'
    )

    # 2. Clear existing handlers to stop the "Double-Log"
    app.logger.handlers = []
    # Prevent logs from bubbling up to the root logger (the "Magic" fix)
    app.logger.propagate = False 

    # 3. Add StreamHandler (Essential for Azure Log Stream & Local Console)
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(log_format)
    stream_handler.setLevel(logging.INFO)
    app.logger.addHandler(stream_handler)

    # 4. Handle Production Specifics (Gunicorn & Files)
    if not app.debug:
        # File Logging
        os.makedirs('logs', exist_ok=True)
        file_handler = RotatingFileHandler(
            'logs/headlesspos.log', maxBytes=10240000, backupCount=10
        )
        file_handler.setFormatter(log_format)
        file_handler.setLevel(logging.INFO)
        app.logger.addHandler(file_handler)

        gunicorn_logger = logging.getLogger('gunicorn.error')
        if gunicorn_logger.handlers:
            # We add Gunicorn's handlers to ours
            for handler in gunicorn_logger.handlers:
                app.logger.addHandler(handler)

    app.logger.setLevel(logging.INFO)
    app.logger.info('HeadlessPOS Backend Starting Up...')
    


def register_blueprints(app):
    """
    Register all HeadlessPOS blueprints.

    Route groups (Section 7 of REPURPOSE_GUIDE.md):
        /api/v1/auth/staff/*          — staff login/register      (no auth)
        /api/v1/auth/customer/*       — customer login/register   (no auth)
        /api/v1/tenant/*              — staff-facing management   (staff JWT)
        /api/v1/storefront/*          — customer-facing storefront (API key + customer JWT)
        /api/v1/pos/*                 — POS terminal              (staff JWT)
        /api/v1/platform/*            — platform admin            (platform_admin JWT)
        /api/v1/webhooks/*            — Paystack webhooks         (HMAC-verified)
    """

    # ══ Auth routes (public — no JWT required) ════════════════════════════════════════
    from routes.auth.staff import staff_auth_bp
    from routes.auth.customer import customer_auth_bp
    from routes.auth.marketplace_customer import marketplace_customer_auth_bp

    app.register_blueprint(staff_auth_bp)
    app.register_blueprint(customer_auth_bp)
    # MedDeliv platform-wide consumer auth (scope='marketplace_customer', no tenant_id)
    app.register_blueprint(marketplace_customer_auth_bp)

    # ══ Public routes (no auth required) ══════════════════════════════════════════════
    from routes.public.campus import public_campus_bp
    from routes.public.marketplace import public_marketplace_bp
    app.register_blueprint(public_campus_bp)
    app.register_blueprint(public_marketplace_bp)

    # ══ Tenant routes (staff_required) ══════════════════════════════════════════════
    from routes.tenant.products import tenant_products_bp
    from routes.tenant.orders import tenant_orders_bp
    from routes.tenant.dashboard import tenant_dashboard_bp
    from routes.tenant.settings import tenant_settings_bp
    from routes.tenant.wallet import tenant_wallet_bp
    from routes.tenant.analytics import tenant_analytics_bp
    from routes.tenant.suppliers import tenant_suppliers_bp
    from routes.tenant.purchase_orders import tenant_purchase_orders_bp
    from routes.tenant.expenses import tenant_expenses_bp
    from routes.tenant.staff import tenant_staff_bp
    from routes.tenant.reports import tenant_reports_bp
    from routes.tenant.prescriptions import tenant_prescriptions_bp

    app.register_blueprint(tenant_products_bp)
    app.register_blueprint(tenant_orders_bp)
    app.register_blueprint(tenant_dashboard_bp)
    app.register_blueprint(tenant_settings_bp)
    app.register_blueprint(tenant_wallet_bp)
    app.register_blueprint(tenant_analytics_bp)
    app.register_blueprint(tenant_suppliers_bp)
    app.register_blueprint(tenant_purchase_orders_bp)
    app.register_blueprint(tenant_expenses_bp)
    app.register_blueprint(tenant_staff_bp)
    app.register_blueprint(tenant_reports_bp)
    app.register_blueprint(tenant_prescriptions_bp)

    # ══ Storefront routes (storefront_api_key_required + customer_required) ═════════
    from routes.storefront.products import storefront_products_bp
    # from routes.storefront.orders import storefront_orders_bp
    from routes.storefront.checkout import storefront_checkout_bp
    from routes.storefront.store_info import storefront_store_info_bp
    from routes.storefront.profile import storefront_profile_bp
    from routes.storefront.reviews import storefront_reviews_bp
    from routes.storefront.notifications import storefront_notifications_bp
    from routes.storefront.prescriptions import storefront_prescriptions_bp
    from routes.storefront.addresses import storefront_addresses_bp

    app.register_blueprint(storefront_products_bp)
    # app.register_blueprint(storefront_orders_bp)
    app.register_blueprint(storefront_checkout_bp)
    app.register_blueprint(storefront_store_info_bp)
    app.register_blueprint(storefront_profile_bp)
    app.register_blueprint(storefront_reviews_bp)
    app.register_blueprint(storefront_notifications_bp)
    app.register_blueprint(storefront_prescriptions_bp)
    app.register_blueprint(storefront_addresses_bp)

    # ══ POS routes (staff_required + pos_module_required) ═════════════════════════
    from routes.pos.transactions import pos_transactions_bp
    from routes.pos.products import pos_products_bp
    from routes.pos.shifts import pos_shifts_bp

    app.register_blueprint(pos_transactions_bp)
    app.register_blueprint(pos_products_bp)
    app.register_blueprint(pos_shifts_bp)

    # ══ Platform admin routes (platform_admin_required) ══════════════════════════
    from routes.platform.auth import platform_auth_bp
    from routes.platform.dashboard import platform_dashboard_bp
    from routes.platform.tenants import platform_tenants_bp
    from routes.platform.generate import platform_generate_bp  # Phase 3 stub
    from routes.platform.delivery_rates import platform_delivery_rates_bp

    app.register_blueprint(platform_auth_bp)
    app.register_blueprint(platform_dashboard_bp)
    app.register_blueprint(platform_tenants_bp)
    app.register_blueprint(platform_generate_bp)
    app.register_blueprint(platform_delivery_rates_bp)

    # ══ Webhooks (HMAC-verified) ═════════════════════════════════════════════════
    from routes.webhooks.paystack import paystack_webhook_bp
    app.register_blueprint(paystack_webhook_bp)

    # ══ Legacy Campuzon blueprints ══───────────────────────────────────────────────
    # These will be removed as each group is ported in Step 7.
    # Keeping them commented out here so nothing import-breaks mid-migration.
    #
    # from routes.public.auth import auth_bp
    # from routes.public.products import products_bp
    # from routes.public.stores import stores_bp
    # from routes.custom.profile import profile_bp
    # from routes.custom.orders import orders_bp
    # from routes.custom.notifications import notifications_bp
    # from routes.custom.reviews import reviews_bp
    # from routes.store.dashboard import store_dashboard_bp
    # from routes.store.products import store_products_bp
    # from routes.store.orders import store_orders_bp
    # from routes.store.analytics import store_analytics_bp
    # from routes.store.settings import store_settings_bp
    # from routes.store.wallet import store_wallet_bp
    # from routes.admin.auth import admin_auth_bp
    # from routes.admin.dashboard import admin_dashboard_bp
    # from routes.admin.users import admin_users_bp
    # from routes.admin.stores import admin_stores_bp
    # from routes.admin.disputes import admin_disputes_bp
    # from routes.admin.analytics import admin_analytics_bp
    # from routes.admin.institutions import admin_institutions_bp  # REMOVED
    # from routes.admin.management import admin_management_bp
    # from routes.admin.orders import admin_orders_bp
    # from routes.admin.escrows import admin_escrows_bp
    # ───────────────────────────────────────────────────────────────────────────


def register_error_handlers(app):
    """Register global error handlers"""
    
    @app.errorhandler(400)
    def bad_request(error):
        return jsonify({
            "error": {
                "status": "BAD_REQUEST",
                "message": "Invalid request",
                "code": 400
            }
        }), 400
    
    @app.errorhandler(401)
    def unauthorized(error):
        return jsonify({
            "error": {
                "status": "UNAUTHORIZED",
                "message": "Authentication required",
                "code": 401
            }
        }), 401
    
    @app.errorhandler(403)
    def forbidden(error):
        return jsonify({
            "error": {
                "status": "FORBIDDEN",
                "message": "Access denied",
                "code": 403
            }
        }), 403
    
    @app.errorhandler(404)
    def not_found(error):
        return jsonify({
            "error": {
                "status": "NOT_FOUND",
                "message": "Resource not found",
                "code": 404
            }
        }), 404
    
    @app.errorhandler(405)
    def method_not_allowed(error):
        return jsonify({
            "error": {
                "status": "METHOD_NOT_ALLOWED",
                "message": "Method not allowed",
                "code": 405
            }
        }), 405
    
    @app.errorhandler(429)
    def rate_limit_exceeded(error):
        return jsonify({
            "error": {
                "status": "TOO_MANY_REQUESTS",
                "message": "Rate limit exceeded. Please try again later.",
                "code": 429
            }
        }), 429
    
    @app.errorhandler(500)
    def internal_error(error):
        db.session.rollback()
        app.logger.error(f'Internal error: {error}')
        return jsonify({
            "error": {
                "status": "INTERNAL_ERROR",
                "message": "An unexpected error occurred",
                "code": 500
            }
        }), 500


if __name__ == '__main__':
    # Create application instance
    app = create_app()
    # Run development server (no SocketIO until Phase 2)
    app.run(
        host='0.0.0.0',
        port=int(os.environ.get('PORT', 5000)),
        debug=app.config.get('DEBUG', False)
    )
    # Phase 2: re-enable when chat/websocket is implemented
    # socketio.run(app, host='0.0.0.0',
    #              port=int(os.environ.get('PORT', 5000)),
    #              debug=app.config.get('DEBUG', False))
