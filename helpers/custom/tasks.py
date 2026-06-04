"""
Scheduled Tasks and Background Jobs
Handles subscription expiry, featured product expiry, and notifications

Note: Core expiry logic is managed by the respective models:
- Product.expire_featured_products() - managed by Product model
- Subscription.expire_subscriptions() - managed by Subscription/Store model

This module provides orchestration and notification services.
"""
from __future__ import annotations
from datetime import datetime, timedelta
import logging

from helpers.extensions.database import db
from models.store import Store, Subscription
from models.operations import Product, NotificationType
from helpers.custom.notification_service import NotificationService

logger = logging.getLogger(__name__)


def check_and_expire_subscriptions():
    """
    Check for expired subscriptions using Subscription model manager.
    Sends notifications to store owners.
    
    Should be run periodically (e.g., every hour or daily)
    """
    try:
        # Use the Subscription model's class method
        expired_info = Subscription.expire_subscriptions()
        
        # Send notifications for each expired subscription
        for info in expired_info:
            store = Store.query.get(info["storeId"])
            if store:
                NotificationService.create_and_push(
                    user_id=store.ownerID,
                    title="Subscription Expired!",
                    message=f"Your {info['plan'].title()} subscription for '{store.storeName}' has expired. Your products are now hidden from the marketplace. Please renew your subscription to continue selling.",
                    notification_type=NotificationType.SYSTEM
                )
                logger.info(f"Subscription expired for store {store.id} ({store.storeName})")
        
        if expired_info:
            db.session.commit()
            logger.info(f"Processed {len(expired_info)} expired subscriptions")
        
        return {"processed": len(expired_info), "details": expired_info}
        
    except Exception as e:
        logger.error(f"Error checking expired subscriptions: {e}")
        db.session.rollback()
        return {"error": str(e)}


def check_and_expire_featured_products(store_id=None):
    """
    Check for expired featured products using Product model manager.
    Sends notifications to store owners.
    
    Args:
        store_id: Optional - only check products for specific store
    
    Should be run periodically (e.g., every hour or daily)
    """
    try:
        # Use the Product model's class method
        expired_ids = Product.expire_featured_products(store_id=store_id)
        
        if not expired_ids:
            return {"processed": 0}
        
        # Get products to group notifications by store
        expired_products = Product.query.filter(Product.id.in_(expired_ids)).all()
        store_notifications = {}
        
        for product in expired_products:
            if product.storeID not in store_notifications:
                store_notifications[product.storeID] = []
            store_notifications[product.storeID].append(product.name)
        
        # Send grouped notifications to store owners
        for sid, product_names in store_notifications.items():
            store = Store.query.get(sid)
            if store:
                if len(product_names) == 1:
                    message = f"Your featured listing for '{product_names[0]}' has expired after 30 days."
                else:
                    names = ", ".join(product_names[:3])
                    if len(product_names) > 3:
                        names += f" and {len(product_names) - 3} more"
                    message = f"Featured listings expired for: {names}. Featured products are highlighted for 30 days."
                
                NotificationService.create_and_push(
                    user_id=store.ownerID,
                    title="Featured Listing Expired",
                    message=message + " You can re-feature products from your dashboard.",
                    notification_type=NotificationType.SYSTEM
                )
        
        db.session.commit()
        logger.info(f"Processed {len(expired_ids)} expired featured products")
        
        return {"processed": len(expired_ids), "productIds": expired_ids}
        
    except Exception as e:
        logger.error(f"Error checking expired featured products: {e}")
        db.session.rollback()
        return {"error": str(e)}


def send_subscription_expiry_reminders():
    """
    Send reminder notifications for subscriptions expiring soon
    - 7 days before expiry
    - 3 days before expiry
    - 1 day before expiry
    
    Should be run daily
    """
    try:
        now = datetime.utcnow()
        reminders_sent = 0
        
        # Define reminder periods
        reminder_periods = [
            (7, "7 days"),
            (3, "3 days"),
            (1, "1 day")
        ]
        
        for days, period_text in reminder_periods:
            # Find subscriptions expiring in this period (within a 24-hour window)
            period_start = now + timedelta(days=days)
            period_end = period_start + timedelta(hours=24)
            
            expiring_soon = Subscription.query.filter(
                Subscription.isActive == True,  # noqa: E712  # type: ignore[arg-type]
                Subscription.expiresAt.isnot(None),
                Subscription.expiresAt >= period_start,
                Subscription.expiresAt < period_end
            ).all()
            
            for subscription in expiring_soon:
                store = Store.query.get(subscription.storeID)
                if store:
                    NotificationService.create_and_push(
                        user_id=store.ownerID,
                        title=f"Subscription Expiring in {period_text}",
                        message=f"Your {subscription.plan.value.title()} subscription for '{store.storeName}' will expire in {period_text}. Renew now to keep your products visible on the marketplace.",
                        notification_type=NotificationType.SYSTEM
                    )
                    reminders_sent += 1
        
        if reminders_sent > 0:
            db.session.commit()
            logger.info(f"Sent {reminders_sent} subscription expiry reminders")
        
        return {"reminders_sent": reminders_sent}
        
    except Exception as e:
        logger.error(f"Error sending subscription reminders: {e}")
        db.session.rollback()
        return {"error": str(e)}


def run_all_scheduled_tasks():
    """Run all scheduled tasks - can be called by a cron job or scheduler"""
    results = {
        "subscription_expiry": check_and_expire_subscriptions(),
        "featured_expiry": check_and_expire_featured_products(),
        "expiry_reminders": send_subscription_expiry_reminders()
    }
    logger.info(f"Scheduled tasks completed: {results}")
    return results
