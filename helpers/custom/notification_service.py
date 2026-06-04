"""
Notification Service
Unified notification service that handles Email, SMS, and Push notifications
"""
from __future__ import annotations
import logging
from typing import Optional, List, Dict, Any
from enum import Enum

from helpers.extensions.database import db
from helpers.custom.email_service import EmailService
from helpers.custom.sms_service import SMSService
from helpers.custom.push_service import send_push_to_user

logger = logging.getLogger(__name__)


class NotificationChannel(Enum):
    """Notification delivery channels"""
    EMAIL = "email"
    SMS = "sms"
    BOTH = "both"
    PUSH = "push"           # Mobile push notification only
    EMAIL_PUSH = "email_push"  # Email + push
    SMS_PUSH = "sms_push"      # SMS + push
    ALL = "all"                # Email + SMS + push


class NotificationType(Enum):
    """Types of notifications"""
    # Order related
    ORDER_ACCEPTED = "order_accepted"
    ORDER_PLACED = "order_placed"
    ORDER_CONFIRMED = "order_confirmed"
    ORDER_READY = "order_ready"
    ORDER_DELIVERED = "order_delivered"
    ORDER_CANCELLED = "order_cancelled"
    
    # Payment related
    PAYMENT_RECEIVED = "payment_received"
    PAYOUT_COMPLETED = "payout_completed"
    PAYMENT_FAILED = "payment_failed"
    
    # Security related
    OTP_VERIFICATION = "otp_verification"
    LOGIN_ALERT = "login_alert"
    PASSWORD_CHANGED = "password_changed"
    
    # Dispute related
    DISPUTE_OPENED = "dispute_opened"
    DISPUTE_UPDATED = "dispute_updated"
    DISPUTE_RESOLVED = "dispute_resolved"
    
    # Seller related
    NEW_ORDER = "new_order"
    LOW_STOCK = "low_stock"
    STORE_APPROVED = "store_approved"
    
    # General
    WELCOME = "welcome"
    ACCOUNT_VERIFIED = "account_verified"


class NotificationService:
    """
    Unified notification service that routes notifications
    to appropriate channels (Email, SMS, or both)
    """
    
    # Default channel preferences for each notification type
    DEFAULT_CHANNELS: Dict[NotificationType, NotificationChannel] = {
        # Critical - send both (no push, these are sensitive)
        NotificationType.OTP_VERIFICATION: NotificationChannel.SMS,
        NotificationType.LOGIN_ALERT: NotificationChannel.SMS,
        NotificationType.PASSWORD_CHANGED: NotificationChannel.BOTH,
        
        # Time-sensitive - push + SMS/email
        NotificationType.ORDER_READY: NotificationChannel.ALL,
        NotificationType.NEW_ORDER: NotificationChannel.ALL,
        NotificationType.ORDER_DELIVERED: NotificationChannel.ALL,
        
        # Important - email + push
        NotificationType.ORDER_PLACED: NotificationChannel.ALL,
        NotificationType.PAYMENT_RECEIVED: NotificationChannel.EMAIL_PUSH,
        NotificationType.PAYOUT_COMPLETED: NotificationChannel.EMAIL_PUSH,
        NotificationType.DISPUTE_OPENED: NotificationChannel.ALL,
        NotificationType.DISPUTE_RESOLVED: NotificationChannel.ALL,
        NotificationType.DISPUTE_UPDATED: NotificationChannel.PUSH,
        
        # Seller alerts - push
        NotificationType.ORDER_CONFIRMED: NotificationChannel.PUSH,
        NotificationType.LOW_STOCK: NotificationChannel.SMS_PUSH,
        NotificationType.STORE_APPROVED: NotificationChannel.EMAIL_PUSH,
        
        # Informational - email only
        NotificationType.WELCOME: NotificationChannel.EMAIL,
        NotificationType.ACCOUNT_VERIFIED: NotificationChannel.EMAIL,
    }
    
    @staticmethod
    def send_notification(
        notification_type: NotificationType,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        user=None,
        channel: Optional[NotificationChannel] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Send notification through appropriate channel(s)
        
        Args:
            notification_type: Type of notification to send
            email: Recipient email address
            phone: Recipient phone number
            user: User model object (needed for push notifications)
            channel: Override default channel preference
            **kwargs: Additional data for the notification
            
        Returns:
            Dict with results for each channel attempted
        """
        # Determine which channel to use
        selected_channel = channel or NotificationService.DEFAULT_CHANNELS.get(
            notification_type, 
            NotificationChannel.EMAIL
        )
        
        results = {
            "email_sent": False,
            "sms_sent": False,
            "push_sent": False,
            "errors": []
        }
        
        # Channels that include email
        email_channels = [
            NotificationChannel.EMAIL,
            NotificationChannel.BOTH,
            NotificationChannel.EMAIL_PUSH,
            NotificationChannel.ALL,
        ]
        
        # Channels that include SMS
        sms_channels = [
            NotificationChannel.SMS,
            NotificationChannel.BOTH,
            NotificationChannel.SMS_PUSH,
            NotificationChannel.ALL,
        ]
        
        # Channels that include push
        push_channels = [
            NotificationChannel.PUSH,
            NotificationChannel.EMAIL_PUSH,
            NotificationChannel.SMS_PUSH,
            NotificationChannel.ALL,
        ]
        
        # Send email if applicable
        if selected_channel in email_channels:
            if email:
                try:
                    email_result = NotificationService._send_email_notification(
                        notification_type, email, **kwargs
                    )
                    results["email_sent"] = email_result
                except Exception as e:
                    logger.error(f"Email notification failed: {e}")
                    results["errors"].append(f"Email: {str(e)}")
            else:
                logger.warning(f"Email requested but no email address provided for {notification_type}")
        
        # Send SMS if applicable
        if selected_channel in sms_channels:
            if phone:
                try:
                    sms_result = NotificationService._send_sms_notification(
                        notification_type, phone, **kwargs
                    )
                    results["sms_sent"] = sms_result
                except Exception as e:
                    logger.error(f"SMS notification failed: {e}")
                    results["errors"].append(f"SMS: {str(e)}")
            else:
                logger.warning(f"SMS requested but no phone number provided for {notification_type}")
        
        # Send push notification if applicable
        if selected_channel in push_channels:
            if user:
                try:
                    push_result = NotificationService._send_push_notification(
                        notification_type, user, **kwargs
                    )
                    results["push_sent"] = push_result
                except Exception as e:
                    logger.error(f"Push notification failed: {e}")
                    results["errors"].append(f"Push: {str(e)}")
            else:
                logger.debug(f"Push requested but no user object provided for {notification_type}")
        
        results["success"] = results["email_sent"] or results["sms_sent"] or results["push_sent"]
        return results
    
    @staticmethod
    def _send_email_notification(
        notification_type: NotificationType,
        email: str,
        **kwargs
    ) -> bool:
        """Route to appropriate email method"""
        
        handlers = {
            NotificationType.WELCOME: lambda: EmailService.send_verification_email(
                email, kwargs.get("name", "User"), kwargs.get("verification_link", ""), is_beta=True
            ),
            NotificationType.OTP_VERIFICATION: lambda: EmailService.send_verification_email(
                email, kwargs.get("name", "User"), kwargs.get("verification_link", ""), is_beta=True
            ),
            NotificationType.PASSWORD_CHANGED: lambda: EmailService.send_password_reset_email(
                email, kwargs.get("name", "User"), kwargs.get("reset_link", "")
            ),
            NotificationType.ORDER_PLACED: lambda: EmailService.send_order_confirmation(
                email, 
                kwargs.get("name", "User"),
                kwargs.get("order_id", ""),
                {
                    "items": kwargs.get("items", []),
                    "total": kwargs.get("total", 0)
                }
            ),
            NotificationType.NEW_ORDER: lambda: EmailService.send_seller_new_order_notification(
                email,
                kwargs.get("store_name", "Store"),
                kwargs.get("order_id", ""),
                kwargs.get("total", 0)
            ),
            NotificationType.PAYOUT_COMPLETED: lambda: EmailService.send_payout_notification(
                email,
                kwargs.get("store_name", "Store"),
                kwargs.get("amount", 0),
                kwargs.get("reference", "")
            ),
            NotificationType.ORDER_READY: lambda: EmailService.send_order_shipped_notification(
                email,
                kwargs.get("name", "Customer"),
                kwargs.get("order_id", "")
            ),
            NotificationType.STORE_APPROVED: lambda: EmailService.send_store_approved_email(
                email,
                kwargs.get("store_name", "Store")
            ),
        }
        
        handler = handlers.get(notification_type)
        if handler:
            return handler()
        
        # Generic email fallback
        logger.info(f"No specific email handler for {notification_type}, skipping email")
        return False
    
    @staticmethod
    def _send_sms_notification(
        notification_type: NotificationType,
        phone: str,
        **kwargs
    ) -> bool:
        """Route to appropriate SMS method"""
        
        handlers = {
            NotificationType.OTP_VERIFICATION: lambda: SMSService.send_otp(
                phone, kwargs.get("otp", ""), kwargs.get("purpose", "verification")
            ),
            NotificationType.LOGIN_ALERT: lambda: SMSService.send_login_alert(
                phone, kwargs.get("device", "Unknown device"), kwargs.get("location", "Unknown")
            ),
            NotificationType.PASSWORD_CHANGED: lambda: SMSService.send_password_changed(phone),
            
            NotificationType.ORDER_PLACED: lambda: SMSService.send_order_confirmation(
                phone, kwargs.get("order_id", ""), kwargs.get("total", 0)
            ),
            NotificationType.ORDER_READY: lambda: SMSService.send_order_ready_pickup(
                phone, kwargs.get("order_id", ""), kwargs.get("store_name", "")
            ),
            NotificationType.ORDER_DELIVERED: lambda: SMSService.send_order_delivered(
                phone, kwargs.get("order_id", "")
            ),
            
            NotificationType.NEW_ORDER: lambda: SMSService.send_new_order_alert(
                phone, kwargs.get("order_id", ""), kwargs.get("item_count", 1)
            ),
            NotificationType.PAYMENT_RECEIVED: lambda: SMSService.send_payment_received(
                phone, kwargs.get("amount", 0), kwargs.get("order_id", "")
            ),
            NotificationType.PAYOUT_COMPLETED: lambda: SMSService.send_payout_completed(
                phone, kwargs.get("amount", 0)
            ),
            
            NotificationType.DISPUTE_OPENED: lambda: SMSService.send_dispute_opened(
                phone, kwargs.get("order_id", "")
            ),
            NotificationType.DISPUTE_RESOLVED: lambda: SMSService.send_dispute_resolved(
                phone, kwargs.get("order_id", ""), kwargs.get("outcome", "")
            ),
            
            NotificationType.LOW_STOCK: lambda: SMSService.send_low_stock_alert(
                phone, kwargs.get("product_name", ""), kwargs.get("quantity", 0)
            ),
        }
        
        handler = handlers.get(notification_type)
        if handler:
            return handler()
        
        logger.info(f"No specific SMS handler for {notification_type}, skipping SMS")
        return False
    
    @staticmethod
    def _send_push_notification(
        notification_type: NotificationType,
        user,
        **kwargs
    ) -> bool:
        """Route to appropriate push notification"""
        
        # Map notification types to push title/body
        push_content = {
            NotificationType.ORDER_PLACED: {
                "title": "Order Placed!",
                "body": f"Your order #{kwargs.get('order_id', '')} has been placed successfully."
            },
            NotificationType.ORDER_CONFIRMED: {
                "title": "Order Confirmed",
                "body": f"Order #{kwargs.get('order_id', '')} has been confirmed by the seller."
            },
            NotificationType.ORDER_READY: {
                "title": "Order Ready for Pickup!",
                "body": f"Your order #{kwargs.get('order_id', '')} is ready at {kwargs.get('store_name', 'the store')}."
            },
            NotificationType.ORDER_DELIVERED: {
                "title": "Order Delivered",
                "body": f"Order #{kwargs.get('order_id', '')} has been delivered."
            },
            NotificationType.ORDER_CANCELLED: {
                "title": "Order Cancelled",
                "body": f"Order #{kwargs.get('order_id', '')} has been cancelled."
            },
            NotificationType.NEW_ORDER: {
                "title": "New Order Received!",
                "body": f"You have a new order #{kwargs.get('order_id', '')} ({kwargs.get('item_count', 1)} item(s))."
            },
            NotificationType.PAYMENT_RECEIVED: {
                "title": "Payment Received",
                "body": f"GH₵{kwargs.get('amount', 0):.2f} received for order #{kwargs.get('order_id', '')}."
            },
            NotificationType.PAYOUT_COMPLETED: {
                "title": "Payout Sent",
                "body": f"GH₵{kwargs.get('amount', 0):.2f} has been sent to your account."
            },
            NotificationType.PAYMENT_FAILED: {
                "title": "Payment Failed",
                "body": f"Payment for order #{kwargs.get('order_id', '')} could not be processed."
            },
            NotificationType.DISPUTE_OPENED: {
                "title": "Dispute Opened",
                "body": f"A dispute has been opened for order #{kwargs.get('order_id', '')}."
            },
            NotificationType.DISPUTE_UPDATED: {
                "title": "Dispute Updated",
                "body": f"There's an update on the dispute for order #{kwargs.get('order_id', '')}."
            },
            NotificationType.DISPUTE_RESOLVED: {
                "title": "Dispute Resolved",
                "body": f"The dispute for order #{kwargs.get('order_id', '')} has been resolved: {kwargs.get('outcome', '')}."
            },
            NotificationType.LOW_STOCK: {
                "title": "Low Stock Alert",
                "body": f"{kwargs.get('product_name', 'A product')} has only {kwargs.get('quantity', 0)} left."
            },
            NotificationType.STORE_APPROVED: {
                "title": "Store Approved!",
                "body": f"Your store '{kwargs.get('store_name', '')}' has been approved. Start selling!"
            },
        }
        
        content = push_content.get(notification_type)
        if not content:
            logger.info(f"No push content mapped for {notification_type}, skipping push")
            return False
        
        # Build data payload for the app to handle
        data = {
            "notification_type": notification_type.value,
            "click_action": kwargs.get("click_action", "default"),
        }
        # Forward relevant kwargs as string data
        for key in ("order_id", "store_name", "amount", "product_name"):
            if key in kwargs:
                data[key] = str(kwargs[key])
        
        # Also broadcast via WebSocket for real-time in-app popup
        try:
            from helpers.extensions.websocket import broadcast_notification
            broadcast_notification(str(user.id), {
                "title": content["title"],
                "message": content["body"],
                "type": notification_type.value,
            })
        except Exception as e:
            logger.warning(f"WebSocket broadcast failed: {e}")
        
        return send_push_to_user(
            user=user,
            title=content["title"],
            body=content["body"],
            data=data
        )
    
    # ==================== Convenience Methods ====================
    
    @staticmethod
    def notify_order_placed(
        buyer_email: str,
        buyer_phone: str,
        buyer_name: str,
        seller_phone: str,
        order_id: str,
        items: List[Dict],
        total: float,
        buyer_user=None,
        seller_user=None
    ) -> Dict[str, Any]:
        """Notify both buyer and seller when order is placed"""
        
        # Notify buyer
        buyer_result = NotificationService.send_notification(
            NotificationType.ORDER_PLACED,
            email=buyer_email,
            phone=buyer_phone,
            user=buyer_user,
            name=buyer_name,
            order_id=order_id,
            items=items,
            total=total
        )
        
        # Notify seller
        seller_result = NotificationService.send_notification(
            NotificationType.NEW_ORDER,
            phone=seller_phone,
            user=seller_user,
            order_id=order_id,
            item_count=len(items)
        )
        
        return {
            "buyer": buyer_result,
            "seller": seller_result
        }
    
    @staticmethod
    def notify_order_ready(
        buyer_email: str,
        buyer_phone: str,
        order_id: str,
        store_name: str,
        buyer_user=None
    ) -> Dict[str, Any]:
        """Notify buyer that order is ready for pickup"""
        return NotificationService.send_notification(
            NotificationType.ORDER_READY,
            email=buyer_email,
            phone=buyer_phone,
            user=buyer_user,
            order_id=order_id,
            store_name=store_name
        )
    
    @staticmethod
    def notify_payment_received(
        seller_phone: str,
        seller_email: str,
        amount: float,
        order_id: str,
        seller_user=None
    ) -> Dict[str, Any]:
        """Notify seller of payment received"""
        return NotificationService.send_notification(
            NotificationType.PAYMENT_RECEIVED,
            email=seller_email,
            phone=seller_phone,
            user=seller_user,
            amount=amount,
            order_id=order_id
        )
    
    @staticmethod
    def send_otp(
        phone: str,
        otp: str,
        purpose: str = "verification"
    ) -> Dict[str, Any]:
        """Send OTP via SMS (primary) with email backup option"""
        return NotificationService.send_notification(
            NotificationType.OTP_VERIFICATION,
            phone=phone,
            otp=otp,
            purpose=purpose
        )

    @staticmethod
    def notify_new_order(
        seller_email: str,
        seller_phone: str,
        store_name: str,
        order_id: str,
        total: float,
        item_count: int = 1,
        seller_user=None
    ) -> Dict[str, Any]:
        """Notify seller of a new paid order"""
        return NotificationService.send_notification(
            NotificationType.NEW_ORDER,
            email=seller_email,
            phone=seller_phone,
            user=seller_user,
            store_name=store_name,
            order_id=order_id,
            total=total,
            item_count=item_count
        )

    @staticmethod
    def notify_order_accepted(
        buyer_phone: str,
        order_id: str,
        buyer_user = None
    ) -> Dict[str, Any]:
        """Nptify buyer that seller accepted the order"""
        return NotificationService.send_notification(
            NotificationType.ORDER_ACCEPTED,
            channel=NotificationChannel.PUSH,
            phone=buyer_phone,
            order_id = order_id,
            user=buyer_user
        )

    @staticmethod
    def notify_order_confirmed(
        buyer_phone: str,
        order_id: str,
        buyer_user=None
    ) -> Dict[str, Any]:
        """Notify buyer that seller confirmed/is processing their order"""
        return NotificationService.send_notification(
            NotificationType.ORDER_CONFIRMED,
            phone=buyer_phone,
            user=buyer_user,
            order_id=order_id
        )

    @staticmethod
    def notify_order_shipped(
        buyer_email: str,
        buyer_phone: str,
        buyer_name: str,
        order_id: str,
        store_name: str,
        buyer_user=None
    ) -> Dict[str, Any]:
        """Notify buyer that order is shipped/ready for pickup"""
        return NotificationService.send_notification(
            NotificationType.ORDER_READY,
            email=buyer_email,
            phone=buyer_phone,
            user=buyer_user,
            name=buyer_name,
            order_id=order_id,
            store_name=store_name
        )

    @staticmethod
    def notify_delivery_confirmed(
        seller_phone: str,
        order_id: str,
        seller_user=None
    ) -> Dict[str, Any]:
        """Notify seller that buyer confirmed delivery"""
        return NotificationService.send_notification(
            NotificationType.ORDER_DELIVERED,
            phone=seller_phone,
            user=seller_user,
            order_id=order_id
        )

    @staticmethod
    def notify_funds_released(
        seller_phone: str,
        seller_email: str,
        amount: float,
        order_id: str,
        seller_user=None
    ) -> Dict[str, Any]:
        """Notify seller that funds have been released"""
        return NotificationService.send_notification(
            NotificationType.PAYMENT_RECEIVED,
            email=seller_email,
            phone=seller_phone,
            user=seller_user,
            amount=amount,
            order_id=order_id
        )

    @staticmethod
    def notify_dispute_opened(
        seller_phone: str,
        order_id: str,
        seller_user=None
    ) -> Dict[str, Any]:
        """Notify seller that a dispute was opened"""
        return NotificationService.send_notification(
            NotificationType.DISPUTE_OPENED,
            phone=seller_phone,
            user=seller_user,
            order_id=order_id
        )

    @staticmethod
    def notify_dispute_resolved(
        user_phone: str,
        user_email: str,
        order_id: str,
        outcome: str,
        user=None
    ) -> Dict[str, Any]:
        """Notify a party that dispute was resolved"""
        return NotificationService.send_notification(
            NotificationType.DISPUTE_RESOLVED,
            email=user_email,
            phone=user_phone,
            user=user,
            order_id=order_id,
            outcome=outcome
        )

    @staticmethod
    def notify_store_approved(
        owner_email: str,
        store_name: str,
        owner_user=None
    ) -> Dict[str, Any]:
        """Notify store owner that their store was approved"""
        return NotificationService.send_notification(
            NotificationType.STORE_APPROVED,
            email=owner_email,
            user=owner_user,
            store_name=store_name
        )

    @staticmethod
    def create_and_push(
        user_id,
        title: str,
        message: str,
        notification_type=None,
        reference_type: Optional[str] = None,
        reference_id=None
    ):
        """
        Create a Notification in DB and send real-time push (FCM + WebSocket).
        Does NOT commit the session — caller is responsible for committing.
        """
        from models.operations import Notification, NotificationType as OpNotificationType
        from models.users import User
        from helpers.extensions.websocket import broadcast_notification

        if notification_type is None:
            notification_type = OpNotificationType.SYSTEM

        notif_kwargs: Dict[str, Any] = {
            "userID": user_id,
            "title": title,
            "message": message,
            "type": notification_type,
        }
        if reference_type:
            notif_kwargs["referenceType"] = reference_type
        if reference_id:
            notif_kwargs["referenceID"] = reference_id

        notification = Notification(**notif_kwargs)
        db.session.add(notification)

        # FCM push notification
        try:
            user = User.query.get(user_id)
            if user:
                push_data = {
                    "type": notification_type.value if hasattr(notification_type, 'value') else str(notification_type),
                }
                if reference_type:
                    push_data["referenceType"] = reference_type
                if reference_id:
                    push_data["referenceID"] = str(reference_id)
                send_push_to_user(user, title, message, data=push_data)
        except Exception as e:
            logger.warning(f"FCM push failed for user {user_id}: {e}")

        # WebSocket broadcast for real-time in-app popup
        try:
            broadcast_notification(str(user_id), {
                "title": title,
                "message": message,
                "type": notification_type.value if hasattr(notification_type, 'value') else str(notification_type),
                "referenceType": reference_type,
                "referenceID": str(reference_id) if reference_id else None,
            })
        except Exception as e:
            logger.warning(f"WebSocket broadcast failed for user {user_id}: {e}")

        return notification
