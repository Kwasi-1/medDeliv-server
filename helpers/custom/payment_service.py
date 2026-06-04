"""
Payment Service
Integration with Paystack for payments and payouts
"""
from __future__ import annotations
import hashlib
import hmac
import requests
import logging
from typing import Optional, Dict, Any
from flask import current_app

logger = logging.getLogger(__name__)


class PaystackError(Exception):
    """Custom exception for Paystack errors"""
    pass


class PaymentService:
    """
    Payment service using Paystack
    Handles payments, verifications, and payouts
    """
    
    BASE_URL = "https://api.paystack.co"
    
    @classmethod
    def _get_headers(cls) -> dict:
        """Get authorization headers"""
        secret_key = current_app.config.get("PAYSTACK_SECRET_KEY")
        return {
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": "application/json"
        }
    
    @classmethod
    def initialize_transaction(
        cls,
        email: str,
        amount: float,
        reference: str,
        callback_url: str,
        metadata: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Initialize a payment transaction
        Amount should be in GHS, will be converted to pesewas
        """
        try:
            # Convert to pesewas (smallest unit)
            amount_pesewas = int(amount * 100)
            
            payload = {
                "email": email,
                "amount": amount_pesewas,
                "reference": reference,
                "callback_url": callback_url,
                "currency": "GHS",
                "channels": ["card", "mobile_money", "bank"],
                "metadata": metadata or {}
            }
            
            response = requests.post(
                f"{cls.BASE_URL}/transaction/initialize",
                json=payload,
                headers=cls._get_headers(),
                timeout=30
            )
            
            data = response.json()
            
            if response.status_code == 200 and data.get("status"):
                return {
                    "success": True,
                    "authorization_url": data["data"]["authorization_url"],
                    "access_code": data["data"]["access_code"],
                    "reference": data["data"]["reference"]
                }
            else:
                logger.error(f"Paystack init failed: {data}")
                return {
                    "success": False,
                    "message": data.get("message", "Payment initialization failed")
                }
                
        except requests.RequestException as e:
            logger.error(f"Paystack request error: {e}")
            return {
                "success": False,
                "message": "Payment service unavailable"
            }
    
    @classmethod
    def verify_transaction(cls, reference: str) -> Dict[str, Any]:
        """Verify a transaction by reference"""
        try:
            response = requests.get(
                f"{cls.BASE_URL}/transaction/verify/{reference}",
                headers=cls._get_headers(),
                timeout=30
            )
            
            data = response.json()
            
            if response.status_code == 200 and data.get("status"):
                tx_data = data["data"]
                return {
                    "success": True,
                    "verified": tx_data["status"] == "success",
                    "amount": tx_data["amount"] / 100,  # Convert back to GHS
                    "currency": tx_data["currency"],
                    "reference": tx_data["reference"],
                    "channel": tx_data.get("channel"),
                    "paid_at": tx_data.get("paid_at"),
                    "customer": tx_data.get("customer", {}),
                    "metadata": tx_data.get("metadata", {})
                }
            else:
                return {
                    "success": False,
                    "verified": False,
                    "message": data.get("message", "Verification failed")
                }
                
        except requests.RequestException as e:
            logger.error(f"Paystack verify error: {e}")
            return {
                "success": False,
                "verified": False,
                "message": "Verification service unavailable"
            }
    
    @classmethod
    def create_transfer_recipient(
        cls,
        name: str,
        account_number: str,
        bank_code: str,
        account_type: str = "mobile_money"
    ) -> Dict[str, Any]:
        """Create a transfer recipient for payouts"""
        try:
            payload = {
                "type": account_type,
                "name": name,
                "account_number": account_number,
                "bank_code": bank_code,
                "currency": "GHS"
            }
            
            response = requests.post(
                f"{cls.BASE_URL}/transferrecipient",
                json=payload,
                headers=cls._get_headers(),
                timeout=30
            )
            
            data = response.json()
            
            if response.status_code in [200, 201] and data.get("status"):
                return {
                    "success": True,
                    "recipient_code": data["data"]["recipient_code"],
                    "details": data["data"]
                }
            else:
                return {
                    "success": False,
                    "message": data.get("message", "Failed to create recipient")
                }
                
        except requests.RequestException as e:
            logger.error(f"Paystack recipient error: {e}")
            return {
                "success": False,
                "message": "Service unavailable"
            }
    
    @classmethod
    def initiate_transfer(
        cls,
        amount: float,
        recipient_code: str,
        reference: str,
        reason: str = "HeadlessPOS Payout"
    ) -> Dict[str, Any]:
        """Initiate a transfer (payout) to a recipient"""
        try:
            amount_pesewas = int(amount * 100)
            
            payload = {
                "source": "balance",
                "amount": amount_pesewas,
                "recipient": recipient_code,
                "reference": reference,
                "reason": reason,
                "currency": "GHS"
            }
            
            response = requests.post(
                f"{cls.BASE_URL}/transfer",
                json=payload,
                headers=cls._get_headers(),
                timeout=30
            )
            
            data = response.json()
            
            if response.status_code in [200, 201] and data.get("status"):
                return {
                    "success": True,
                    "transfer_code": data["data"]["transfer_code"],
                    "reference": data["data"]["reference"],
                    "status": data["data"]["status"]
                }
            else:
                return {
                    "success": False,
                    "message": data.get("message", "Transfer failed")
                }
                
        except requests.RequestException as e:
            logger.error(f"Paystack transfer error: {e}")
            return {
                "success": False,
                "message": "Transfer service unavailable"
            }
    
    @classmethod
    def get_banks(cls, country: str = "ghana") -> Dict[str, Any]:
        """Get list of supported banks"""
        try:
            response = requests.get(
                f"{cls.BASE_URL}/bank",
                params={"country": country},
                headers=cls._get_headers(),
                timeout=30
            )
            
            data = response.json()
            
            if response.status_code == 200 and data.get("status"):
                return {
                    "success": True,
                    "banks": data["data"]
                }
            else:
                return {
                    "success": False,
                    "message": "Failed to fetch banks"
                }
                
        except requests.RequestException as e:
            logger.error(f"Paystack banks error: {e}")
            return {
                "success": False,
                "message": "Service unavailable"
            }
    
    @classmethod
    def verify_account(
        cls,
        account_number: str,
        bank_code: str
    ) -> Dict[str, Any]:
        """Verify bank account details"""
        try:
            response = requests.get(
                f"{cls.BASE_URL}/bank/resolve",
                params={
                    "account_number": account_number,
                    "bank_code": bank_code
                },
                headers=cls._get_headers(),
                timeout=30
            )
            
            data = response.json()
            
            if response.status_code == 200 and data.get("status"):
                return {
                    "success": True,
                    "account_name": data["data"]["account_name"],
                    "account_number": data["data"]["account_number"]
                }
            else:
                return {
                    "success": False,
                    "message": data.get("message", "Account verification failed")
                }
                
        except requests.RequestException as e:
            logger.error(f"Paystack verify account error: {e}")
            return {
                "success": False,
                "message": "Verification service unavailable"
            }

    @staticmethod
    def verify_webhook_signature(raw_body: bytes, signature: str) -> bool:
        """
        Verify Paystack webhook HMAC-SHA512 signature.

        Paystack signs the raw request body with the secret key using
        HMAC-SHA512 and sends the hex digest in the x-paystack-signature header.
        We recompute it and compare with hmac.compare_digest to prevent
        timing attacks.

        Args:
            raw_body: Request body bytes (request.get_data())
            signature: Value of the x-paystack-signature header

        Returns:
            True if signature is valid, False otherwise.
        """
        secret_key = current_app.config.get("PAYSTACK_SECRET_KEY", "")
        computed = hmac.new(
            secret_key.encode("utf-8"),
            raw_body,
            hashlib.sha512
        ).hexdigest()
        return hmac.compare_digest(computed, signature)


class MobileMoneyService:
    """Mobile Money integration for Ghana (MTN, TELECEL, AirtelTigo)"""
    
    PROVIDERS = {
        "MTN": "mtn",
        "TELECEL": "tel", 
        "AIRTELTIGO": "at"
    }
    
    @classmethod
    def detect_provider(cls, phone: str) -> Optional[str]:
        """Detect mobile money provider from phone number"""
        # Remove non-digits
        phone = ''.join(filter(str.isdigit, phone))
        
        # Get last 9 digits (Ghana format)
        if len(phone) >= 9:
            phone = phone[-9:]
        
        # MTN: 024, 054, 055, 059, 053
        if phone[:2] in ['24', '54', '55', '59', '53']:
            return "MTN"
        # TELECEL: 020, 050
        elif phone[:2] in ['20', '50']:
            return "TELECEL"
        # AirtelTigo: 027, 057, 026, 056, 023
        elif phone[:2] in ['27', '57', '26', '56', '23']:
            return "AIRTELTIGO"
        
        return None
