"""
SMS Service
SMS notification functionality supporting multiple providers:
- Arkesel (recommended for Ghana - easy setup)
- Hubtel (popular in Ghana)
- MTN SMS API (requires MTN Developer Portal subscription)
"""
from __future__ import annotations
import requests
from flask import current_app
import logging
from typing import List, Optional, Dict, Any
import uuid
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# Global SMS config
_sms_config = None


def init_sms(app):
    """Initialize SMS service with app config - supports multiple providers"""
    global _sms_config
    
    # Check if SMS is explicitly disabled
    if not app.config.get("SMS_ENABLED", True):
        logger.info("SMS service disabled via SMS_ENABLED=false")
        _sms_config = None
        return None
    
    # Determine which provider to use
    provider = app.config.get("SMS_PROVIDER", "arkesel").lower()
    
    if provider == "arkesel":
        return _init_arkesel(app)
    elif provider == "hubtel":
        return _init_hubtel(app)
    elif provider == "mtn":
        return _init_mtn(app)
    else:
        logger.warning(f"Unknown SMS provider: {provider}. Trying Arkesel...")
        return _init_arkesel(app)


def _init_arkesel(app):
    """Initialize Arkesel SMS (Ghana) - https://arkesel.com"""
    global _sms_config
    
    api_key = app.config.get("ARKESEL_API_KEY")
    sender_id = app.config.get("SMS_SENDER_ID", "Campuzon")
    
    if not api_key:
        logger.warning("Arkesel API key not configured. SMS will be disabled.")
        return None
    
    try:
        _sms_config = {
            "provider": "arkesel",
            "api_key": api_key,
            "sender_id": sender_id,
            "base_url": "https://sms.arkesel.com/api/v2/sms/send"
        }
        logger.info(f"Arkesel SMS initialized successfully (sender: {sender_id})")
        return _sms_config
    except Exception as e:
        logger.error(f"Failed to initialize Arkesel SMS: {e}")
        return None


def _init_hubtel(app):
    """Initialize Hubtel SMS (Ghana) - https://hubtel.com"""
    global _sms_config
    
    client_id = app.config.get("HUBTEL_CLIENT_ID")
    client_secret = app.config.get("HUBTEL_CLIENT_SECRET")
    sender_id = app.config.get("SMS_SENDER_ID", "Campuzon")
    
    if not client_id or not client_secret:
        logger.warning("Hubtel credentials not configured. SMS will be disabled.")
        return None
    
    try:
        _sms_config = {
            "provider": "hubtel",
            "client_id": client_id,
            "client_secret": client_secret,
            "sender_id": sender_id,
            "base_url": "https://smsc.hubtel.com/v1/messages/send"
        }
        logger.info(f"Hubtel SMS initialized successfully (sender: {sender_id})")
        return _sms_config
    except Exception as e:
        logger.error(f"Failed to initialize Hubtel SMS: {e}")
        return None


def _init_mtn(app):
    """Initialize MTN SMS API v3"""
    global _sms_config
    
    api_key = app.config.get("MTN_SMS_API_KEY")
    api_secret = app.config.get("MTN_SMS_API_SECRET")
    sender_id = app.config.get("SMS_SENDER_ID", "Campuzon")
    service_code = app.config.get("MTN_SMS_SERVICE_CODE")
    
    if not api_key or not api_secret:
        logger.warning("MTN SMS credentials not configured. SMS will be disabled.")
        return None
    
    if not service_code:
        logger.warning("MTN SMS service code not configured. SMS will be disabled.")
        return None
    
    try:
        _sms_config = {
            "provider": "mtn",
            "api_key": api_key,
            "api_secret": api_secret,
            "sender_id": sender_id,
            "service_code": service_code,
            "base_url": "https://api.mtn.com/v3/sms",
            "access_token": None,
            "token_expires": None
        }
        logger.info(f"MTN SMS v3 initialized successfully (sender: {sender_id}, serviceCode: {service_code})")
        return _sms_config
    except Exception as e:
        logger.error(f"Failed to initialize MTN SMS: {e}")
        return None


def _get_mtn_access_token() -> Optional[str]:
    """Get or refresh MTN OAuth access token"""
    global _sms_config
    
    if not _sms_config or _sms_config.get("provider") != "mtn":
        return None
    
    # Check if token is still valid
    if _sms_config.get("access_token") and _sms_config.get("token_expires"):
        if datetime.utcnow() < _sms_config["token_expires"]:
            return _sms_config["access_token"]
    
    try:
        # Get new access token
        auth_url = "https://api.mtn.com/v1/oauth/access_token/accesstoken?grant_type=client_credentials"
        response = requests.post(
            auth_url,
            data={
                "grant_type": "client_credentials",
                "client_id": _sms_config["api_key"],
                "client_secret": _sms_config["api_secret"]
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=30
        )
        
        if response.status_code == 200:
            token_data = response.json()
            _sms_config["access_token"] = token_data.get("access_token")
            # Ensure expires_in is an integer (API might return string)
            expires_in = token_data.get("expires_in", 3600)
            try:
                expires_in = int(expires_in)
            except (ValueError, TypeError):
                expires_in = 3600
            _sms_config["token_expires"] = datetime.utcnow() + timedelta(seconds=max(expires_in - 60, 60))
            return _sms_config["access_token"]
        else:
            logger.error(f"Failed to get MTN access token: Status {response.status_code} - {response.text}")
            return None
            
    except Exception as e:
        logger.error(f"Error getting MTN access token: {e}")
        return None


class SMSService:
    """SMS service for sending various types of notifications"""
    
    @staticmethod
    def is_enabled() -> bool:
        """Check if SMS service is enabled"""
        return _sms_config is not None
    
    @staticmethod
    def get_provider() -> Optional[str]:
        """Get current SMS provider name"""
        return _sms_config.get("provider") if _sms_config else None
    
    @staticmethod
    def format_phone_number(phone: str) -> str:
        """
        Format phone number to international format.
        Assumes Ghanaian numbers if no country code provided.
        """
        phone = phone.strip().replace(" ", "").replace("-", "")
        
        # Already in international format
        if phone.startswith("+"):
            return phone
        
        # Ghanaian format starting with 0
        if phone.startswith("0") and len(phone) == 10:
            return f"+233{phone[1:]}"
        
        # Already has country code without +
        if phone.startswith("233") and len(phone) == 12:
            return f"+{phone}"
        
        # Nigerian format starting with 0
        if phone.startswith("0") and len(phone) == 11:
            return f"+234{phone[1:]}"
        
        # Already has country code without +
        if phone.startswith("234") and len(phone) == 13:
            return f"+{phone}"
        
        # Default: assume it's correct format
        return f"+{phone}" if not phone.startswith("+") else phone
    
    @staticmethod
    def send_sms(
        to: List[str],
        message: str,
        sender_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Send SMS to one or more recipients.
        Automatically uses the configured provider (Arkesel, Hubtel, or MTN).
        
        Args:
            to: List of phone numbers
            message: Message content (max 160 chars for single SMS)
            sender_id: Optional sender ID
            
        Returns:
            Dict with success status and response details
        """
        if not SMSService.is_enabled():
            logger.warning("SMS service not enabled. Message not sent.")
            return {"success": False, "error": "SMS service not configured"}
        
        provider = _sms_config.get("provider")
        
        if provider == "arkesel":
            return SMSService._send_via_arkesel(to, message, sender_id)
        elif provider == "hubtel":
            return SMSService._send_via_hubtel(to, message, sender_id)
        elif provider == "mtn":
            return SMSService._send_via_mtn(to, message, sender_id)
        else:
            return {"success": False, "error": f"Unknown provider: {provider}"}
    
    @staticmethod
    def _send_via_arkesel(
        to: List[str],
        message: str,
        sender_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Send SMS via Arkesel API"""
        try:
            # Format phone numbers
            formatted_numbers = [SMSService.format_phone_number(p) for p in to]
            
            sender = sender_id or _sms_config.get("sender_id", "Campuzon")
            
            # Arkesel API payload
            payload = {
                "sender": sender[:11],  # Max 11 characters
                "message": message,
                "recipients": formatted_numbers
            }
            
            response = requests.post(
                _sms_config["base_url"],
                json=payload,
                headers={
                    "api-key": _sms_config["api_key"],
                    "Content-Type": "application/json"
                },
                timeout=30
            )
            
            response_data = response.json() if response.text else {}
            
            # Arkesel returns "status": "success" on success
            is_success = (
                response.status_code == 200 and 
                response_data.get("status") == "success"
            )
            
            if is_success:
                logger.info(f"[Arkesel] SMS sent to {formatted_numbers}")
            else:
                logger.error(f"[Arkesel] SMS failed: {response_data}")
            
            return {
                "success": is_success,
                "provider": "arkesel",
                "results": [{
                    "phone": p,
                    "success": is_success,
                    "response": response_data
                } for p in formatted_numbers],
                "response": response_data
            }
            
        except Exception as e:
            logger.error(f"[Arkesel] Failed to send SMS: {e}")
            return {"success": False, "error": str(e), "provider": "arkesel"}
    
    @staticmethod
    def _send_via_hubtel(
        to: List[str],
        message: str,
        sender_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Send SMS via Hubtel API"""
        try:
            import base64
            
            sender = sender_id or _sms_config.get("sender_id", "Campuzon")
            
            # Hubtel uses Basic Auth
            credentials = f"{_sms_config['client_id']}:{_sms_config['client_secret']}"
            auth_header = base64.b64encode(credentials.encode()).decode()
            
            results = []
            all_success = True
            
            # Hubtel sends one at a time
            for phone in to:
                formatted = SMSService.format_phone_number(phone)
                
                params = {
                    "From": sender[:11],
                    "To": formatted,
                    "Content": message
                }
                
                response = requests.get(
                    _sms_config["base_url"],
                    params=params,
                    headers={
                        "Authorization": f"Basic {auth_header}"
                    },
                    timeout=30
                )
                
                response_data = response.json() if response.text else {}
                is_success = response.status_code == 200
                
                results.append({
                    "phone": formatted,
                    "success": is_success,
                    "response": response_data
                })
                
                if not is_success:
                    all_success = False
            
            if all_success:
                logger.info(f"[Hubtel] SMS sent to {[r['phone'] for r in results]}")
            else:
                logger.error(f"[Hubtel] Some SMS failed: {results}")
            
            return {
                "success": all_success,
                "provider": "hubtel",
                "results": results
            }
            
        except Exception as e:
            logger.error(f"[Hubtel] Failed to send SMS: {e}")
            return {"success": False, "error": str(e), "provider": "hubtel"}
    
    @staticmethod
    def _send_via_mtn(
        to: List[str],
        message: str,
        sender_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Send SMS via MTN SMS API v3"""
        # Get access token
        access_token = _get_mtn_access_token()
        if not access_token:
            return {"success": False, "error": "Failed to authenticate with MTN", "provider": "mtn"}
        
        try:
            # Format phone numbers - remove + prefix for MTN API
            formatted_numbers = []
            for p in to:
                formatted = SMSService.format_phone_number(p)
                formatted_numbers.append(formatted.lstrip("+"))
            
            sender = sender_id or _sms_config.get("sender_id", "Campuzon")
            service_code = _sms_config.get("service_code")
            client_correlator_id = str(uuid.uuid4())
            
            payload = {
                "serviceCode": service_code,
                "receiverAddress": formatted_numbers,
                "message": message[:160],
                "clientCorrelatorId": client_correlator_id,
                "requestDeliveryReceipt": False
            }
            
            if sender:
                payload["senderAddress"] = sender
            
            api_url = f"{_sms_config['base_url']}/messages/sms/outbound"
            
            response = requests.post(
                api_url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json"
                },
                timeout=30
            )
            
            response_data = response.json() if response.text else {}
            
            is_success = (
                response.status_code == 200 and 
                response_data.get("statusCode") == "0000"
            )
            
            if is_success:
                logger.info(f"[MTN] SMS sent to {formatted_numbers}")
            else:
                logger.error(f"[MTN] SMS failed: {response.status_code} - {response_data}")
            
            return {
                "success": is_success,
                "provider": "mtn",
                "results": [{
                    "phone": p,
                    "success": is_success,
                    "response": response_data,
                    "correlatorId": client_correlator_id
                } for p in formatted_numbers],
                "transactionId": response_data.get("transactionId"),
                "statusCode": response_data.get("statusCode"),
                "statusMessage": response_data.get("statusMessage")
            }
            
        except Exception as e:
            logger.error(f"[MTN] Failed to send SMS: {e}")
            return {"success": False, "error": str(e), "provider": "mtn"}
    
    # ==================== Order Notifications ====================
    
    @staticmethod
    def send_order_confirmation(phone: str, order_id: str, total: float) -> bool:
        """Send order confirmation to buyer"""
        message = (
            f"Campuzon: Your order #{order_id[:8]} has been placed! "
            f"Total: GHS {total:.2f}. "
            f"We'll notify you when it's ready for pickup."
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    @staticmethod
    def send_order_ready_pickup(phone: str, order_id: str, store_name: str) -> bool:
        """Notify buyer that order is ready for pickup"""
        message = (
            f"Campuzon: Your order #{order_id[:8]} is ready for pickup at {store_name}! "
            f"Please collect within 24 hours."
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    @staticmethod
    def send_order_delivered(phone: str, order_id: str) -> bool:
        """Notify buyer that order has been delivered"""
        message = (
            f"Campuzon: Your order #{order_id[:8]} has been delivered! "
            f"Please confirm receipt in the app. Thanks for shopping with us!"
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    # ==================== Seller Notifications ====================
    
    @staticmethod
    def send_new_order_alert(phone: str, order_id: str, item_count: int) -> bool:
        """Alert seller of new order"""
        message = (
            f"Campuzon: New order #{order_id[:8]}! "
            f"{item_count} item(s) ordered. "
            f"Open the app to process this order."
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    @staticmethod
    def send_payment_received(phone: str, amount: float, order_id: str) -> bool:
        """Notify seller of payment received"""
        message = (
            f"Campuzon: Payment of GHS {amount:.2f} received for order #{order_id[:8]}. "
            f"Funds will be released after buyer confirms delivery."
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    @staticmethod
    def send_payout_completed(phone: str, amount: float, account_type: str = "account") -> bool:
        """Notify seller of successful payout"""
        message = (
            f"Campuzon: Payout of GHS {amount:.2f} has been sent to your {account_type}. "
            f"Thanks for selling on Campuzon!"
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    @staticmethod
    def send_payout_initiated(phone: str, amount: float, account_type: str, last_four: str) -> bool:
        """Notify seller that payout has been initiated"""
        message = (
            f"Campuzon: Payout of GHS {amount:.2f} initiated to your {account_type} ending in {last_four}. "
            f"You'll receive the funds shortly."
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    @staticmethod
    def send_payout_failed(phone: str, amount: float, reason: str = "processing error") -> bool:
        """Notify seller that payout failed"""
        message = (
            f"Campuzon: Payout of GHS {amount:.2f} failed due to {reason}. "
            f"Please check your payout account in settings or contact support."
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    # ==================== Security Notifications ====================
    
    @staticmethod
    def send_otp(phone: str, otp: str, purpose: str = "verification") -> bool:
        """Send OTP for verification"""
        message = f"Campuzon: Your {purpose} code is {otp}. Valid for 10 minutes. Do not share this code."
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    @staticmethod
    def send_login_alert(phone: str, device: str, location: str = "Unknown") -> bool:
        """Alert user of new login"""
        message = (
            f"Campuzon: New login detected on {device} from {location}. "
            f"If this wasn't you, secure your account immediately."
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    @staticmethod
    def send_password_changed(phone: str) -> bool:
        """Notify user that password was changed"""
        message = (
            "Campuzon: Your password has been changed. "
            "If you didn't do this, contact support immediately."
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    # ==================== Dispute Notifications ====================
    
    @staticmethod
    def send_dispute_opened(phone: str, order_id: str) -> bool:
        """Notify about dispute opened"""
        message = (
            f"Campuzon: A dispute has been opened for order #{order_id[:8]}. "
            f"Please respond in the app within 48 hours."
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    @staticmethod
    def send_dispute_resolved(phone: str, order_id: str, outcome: str) -> bool:
        """Notify about dispute resolution"""
        message = (
            f"Campuzon: Dispute for order #{order_id[:8]} has been resolved. "
            f"Outcome: {outcome}. Check the app for details."
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
    
    # ==================== Low Stock Alert ====================
    
    @staticmethod
    def send_low_stock_alert(phone: str, product_name: str, quantity: int) -> bool:
        """Alert seller of low stock"""
        message = (
            f"Campuzon: Low stock alert! '{product_name[:30]}' has only {quantity} units left. "
            f"Restock soon to avoid missing sales."
        )
        result = SMSService.send_sms([phone], message)
        return result.get("success", False)
