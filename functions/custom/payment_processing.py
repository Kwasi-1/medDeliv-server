"""
Payment Processing Functions
Business logic for Paystack payment integration
"""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal
from typing import Dict, Optional
import logging
import requests
import hashlib
import hmac

from flask import current_app

from helpers.extensions.database import db
from models.operations import (
    Order, OrderStatus, Transaction, TransactionType, TransactionStatus
)

logger = logging.getLogger(__name__)


class PaymentProcessor:
    """Handles payment operations with Paystack"""
    
    PAYSTACK_BASE_URL = "https://api.paystack.co"
    
    @staticmethod
    def get_headers() -> Dict:
        """Get Paystack API headers"""
        secret_key = current_app.config.get('PAYSTACK_SECRET_KEY')
        return {
            "Authorization": f"Bearer {secret_key}",
            "Content-Type": "application/json"
        }
    
    @staticmethod
    def initialize_payment(
        order: Order,
        email: str,
        callback_url: Optional[str] = None,
        metadata: Optional[Dict] = None
    ) -> Dict:
        """
        Initialize Paystack payment
        
        Args:
            order: Order to pay for
            email: Customer email
            callback_url: URL to redirect after payment
            metadata: Additional metadata
            
        Returns:
            Dict with authorization_url, access_code, reference
        """
        # Amount in pesewas (GHS smallest unit)
        amount_pesewas = int(float(str(order.totalAmount)) * 100)
        
        payload = {
            "email": email,
            "amount": amount_pesewas,
            "currency": "GHS",
            "reference": f"CZ-PAY-{order.orderNumber}-{datetime.utcnow().strftime('%H%M%S')}",
            "metadata": {
                "orderID": str(order.id),
                "orderNumber": order.orderNumber,
                "storeID": str(order.storeID),
                **(metadata or {})
            }
        }
        
        if callback_url:
            payload["callback_url"] = callback_url
        
        try:
            response = requests.post(
                f"{PaymentProcessor.PAYSTACK_BASE_URL}/transaction/initialize",
                json=payload,
                headers=PaymentProcessor.get_headers(),
                timeout=30
            )
            response.raise_for_status()
            data = response.json()
            
            if data.get("status"):
                # Create transaction record
                transaction = Transaction(**{
                    "orderID": order.id,
                    "reference": data["data"]["reference"],
                    "type": TransactionType.PAYMENT,
                    "amount": order.totalAmount,
                    "fee": Decimal('0'),
                    "netAmount": order.totalAmount,
                    "status": TransactionStatus.PENDING,
                    "provider": "paystack",
                    "providerReference": data["data"]["reference"],
                    "transactionData": str(payload["metadata"])
                })
                db.session.add(transaction)
                
                logger.info(f"Payment initialized for order {order.orderNumber}")
                
                return {
                    "success": True,
                    "authorizationURL": data["data"]["authorization_url"],
                    "accessCode": data["data"]["access_code"],
                    "reference": data["data"]["reference"]
                }
            else:
                logger.error(f"Paystack init failed: {data.get('message')}")
                return {"success": False, "error": data.get("message")}
                
        except requests.exceptions.RequestException as e:
            logger.error(f"Payment init request failed: {str(e)}")
            return {"success": False, "error": "Payment service unavailable"}
    
    @staticmethod
    def verify_payment(reference: str) -> Dict:
        """
        Verify Paystack payment status
        
        Args:
            reference: Paystack payment reference
            
        Returns:
            Dict with payment status and details
        """
        try:
            response = requests.get(
                f"{PaymentProcessor.PAYSTACK_BASE_URL}/transaction/verify/{reference}",
                headers=PaymentProcessor.get_headers(),
                timeout=30
            )
            response.raise_for_status()
            data = response.json()
            
            if data.get("status") and data["data"]["status"] == "success":
                return {
                    "success": True,
                    "verified": True,
                    "amount": Decimal(str(data["data"]["amount"])) / 100,  # Convert from pesewas
                    "currency": data["data"]["currency"],
                    "paidAt": data["data"]["paid_at"],
                    "channel": data["data"]["channel"],
                    "metadata": data["data"].get("metadata", {})
                }
            else:
                return {
                    "success": True,
                    "verified": False,
                    "status": data["data"].get("status", "unknown")
                }
                
        except requests.exceptions.RequestException as e:
            logger.error(f"Payment verification failed: {str(e)}")
            return {"success": False, "error": "Verification failed"}
    
    @staticmethod
    def verify_webhook_signature(payload: bytes, signature: str) -> bool:
        """
        Verify Paystack webhook signature
        
        Args:
            payload: Raw request body
            signature: x-paystack-signature header
            
        Returns:
            bool: Whether signature is valid
        """
        secret_key: str = current_app.config.get('PAYSTACK_SECRET_KEY', '')
        
        computed_signature = hmac.new(
            secret_key.encode('utf-8'),
            payload,
            hashlib.sha512
        ).hexdigest()
        
        return hmac.compare_digest(computed_signature, signature)
    
    @staticmethod
    def process_successful_payment(order: Order, reference: str) -> bool:
        """
        Process successful payment - update order and create escrow
        
        Args:
            order: Order that was paid
            reference: Payment reference
            
        Returns:
            bool: Success status
        """
        from .escrow_management import EscrowManager
        
        # Update transaction
        transaction = Transaction.query.filter_by(
            orderID=order.id,
            paystackReference=reference
        ).first()
        
        if transaction:
            transaction.status = TransactionStatus.SUCCESS  # type: ignore[assignment]
            transaction.dateCompleted = datetime.utcnow()  # type: ignore[assignment]
        
        # Update order status
        order.paidAt = datetime.utcnow()  # type: ignore[assignment]
        order.status = OrderStatus.PAID  # type: ignore[assignment]
        
        # Create escrow
        escrow = EscrowManager.create_escrow(order)
        
        logger.info(f"Payment processed for order {order.orderNumber}")
        
        return True
    
    @staticmethod
    def initiate_transfer(
        amount: Decimal,
        recipient_code: str,
        reason: str,
        reference: Optional[str] = None
    ) -> Dict:
        """
        Initiate transfer to seller (payout)
        
        Args:
            amount: Amount in GHS
            recipient_code: Paystack recipient code
            reason: Transfer reason
            reference: Optional custom reference
            
        Returns:
            Dict with transfer status
        """
        amount_pesewas = int(amount * 100)
        
        payload = {
            "source": "balance",
            "amount": amount_pesewas,
            "recipient": recipient_code,
            "reason": reason
        }
        
        if reference:
            payload["reference"] = reference
        
        try:
            response = requests.post(
                f"{PaymentProcessor.PAYSTACK_BASE_URL}/transfer",
                json=payload,
                headers=PaymentProcessor.get_headers(),
                timeout=30
            )
            response.raise_for_status()
            data = response.json()
            
            if data.get("status"):
                logger.info(f"Transfer initiated: {data['data']['reference']}")
                return {
                    "success": True,
                    "reference": data["data"]["reference"],
                    "status": data["data"]["status"],
                    "transferCode": data["data"]["transfer_code"]
                }
            else:
                return {"success": False, "error": data.get("message")}
                
        except requests.exceptions.RequestException as e:
            logger.error(f"Transfer initiation failed: {str(e)}")
            return {"success": False, "error": "Transfer failed"}
    
    @staticmethod
    def create_transfer_recipient(
        name: str,
        account_number: str,
        bank_code: str
    ) -> Dict:
        """
        Create Paystack transfer recipient for seller
        
        Args:
            name: Account holder name
            account_number: Bank account number
            bank_code: Bank code
            
        Returns:
            Dict with recipient_code
        """
        payload = {
            "type": "ghipss",  # Ghana Interbank Payment and Settlement Systems
            "name": name,
            "account_number": account_number,
            "bank_code": bank_code,
            "currency": "GHS"
        }
        
        try:
            response = requests.post(
                f"{PaymentProcessor.PAYSTACK_BASE_URL}/transferrecipient",
                json=payload,
                headers=PaymentProcessor.get_headers(),
                timeout=30
            )
            response.raise_for_status()
            data = response.json()
            
            if data.get("status"):
                return {
                    "success": True,
                    "recipientCode": data["data"]["recipient_code"],
                    "details": data["data"]["details"]
                }
            else:
                return {"success": False, "error": data.get("message")}
                
        except requests.exceptions.RequestException as e:
            logger.error(f"Create recipient failed: {str(e)}")
            return {"success": False, "error": "Failed to create recipient"}
    
    @staticmethod
    def get_banks() -> Dict:
        """Get list of banks for transfers"""
        try:
            response = requests.get(
                f"{PaymentProcessor.PAYSTACK_BASE_URL}/bank?country=ghana&currency=GHS",
                headers=PaymentProcessor.get_headers(),
                timeout=30
            )
            response.raise_for_status()
            data = response.json()
            
            if data.get("status"):
                return {
                    "success": True,
                    "banks": [
                        {"name": bank["name"], "code": bank["code"]}
                        for bank in data["data"]
                    ]
                }
            else:
                return {"success": False, "error": data.get("message")}
                
        except requests.exceptions.RequestException as e:
            logger.error(f"Get banks failed: {str(e)}")
            return {"success": False, "error": "Failed to fetch banks"}
