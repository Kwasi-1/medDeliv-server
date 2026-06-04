"""
routes/webhooks/paystack.py
Paystack webhook event handler.

Security: HMAC-SHA512 signature verification on every request.
          Paystack signs the raw POST body using the secret key.
          We verify before processing any event.

Handled events (Section 10 of REPURPOSE_GUIDE.md):
    charge.success   → mark Order paid, mark Transaction success
    transfer.success → mark WalletTransaction completed, credit wallet balance
    transfer.failed  → mark WalletTransaction failed, restore pending balance

Removed from Campuzon:
    charge.success escrow creation (EscrowManager.create_escrow)
    payment.dispute.* events (out of scope Phase 1)
    escrow auto-release events
"""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal
import logging

from flask import Blueprint, request, jsonify

from helpers.extensions.database import db
from helpers.custom.payment_service import PaymentService
from models.operations import (
    Order, OrderStatus,
    Transaction, TransactionStatus,
    Wallet, WalletTransaction, WalletTransactionStatus, WalletTransactionType,
)

logger = logging.getLogger(__name__)

paystack_webhook_bp = Blueprint(
    "paystack_webhook", __name__, url_prefix="/api/v1/webhooks"
)


# ─────────────────────────────────────────────────────────────────────────────
# HMAC-SHA512 signature guard
# ─────────────────────────────────────────────────────────────────────────────

def _verify_signature() -> bool:
    """
    Verify the x-paystack-signature header against the raw request body.
    Must read raw bytes — NOT the parsed JSON — to produce the correct digest.
    Returns True if valid, False otherwise.
    """
    signature = request.headers.get("x-paystack-signature", "")
    if not signature:
        logger.warning("Webhook received with no x-paystack-signature header")
        return False

    raw_body = request.get_data()  # raw bytes, before any parsing
    return PaymentService.verify_webhook_signature(raw_body, signature)


# ─────────────────────────────────────────────────────────────────────────────
# Event handlers
# ─────────────────────────────────────────────────────────────────────────────

def _handle_charge_success(data: dict) -> None:
    """
    charge.success
    Paystack confirms a customer payment was received.

    Actions:
      1. Find the matching Transaction by Paystack reference
      2. Mark Transaction → SUCCESS
      3. Mark Order → PAID, set paidAt timestamp
      4. Credit the tenant's Wallet with the net amount (amount - fee)
    """
    reference = data.get("reference", "")
    amount_pesewas = data.get("amount", 0)
    amount_ghs = Decimal(str(amount_pesewas)) / 100

    logger.info(f"[webhook] charge.success reference={reference} amount={amount_ghs}")

    # Find the transaction by Paystack reference
    transaction = Transaction.query.filter(
        Transaction.providerReference == reference
    ).first()

    if not transaction:
        # Fallback: find by our own reference field
        transaction = Transaction.query.filter_by(reference=reference).first()

    if not transaction:
        logger.warning(f"[webhook] charge.success — no Transaction found for ref={reference}")
        return

    if transaction.status == TransactionStatus.SUCCESS:
        logger.info(f"[webhook] charge.success — already processed ref={reference}")
        return

    # Update transaction
    transaction.status = TransactionStatus.SUCCESS
    transaction.providerReference = reference
    transaction.provider = data.get("channel", "paystack")
    transaction.dateCompleted = datetime.utcnow()

    # Update order
    order = Order.query.get(transaction.orderID) if transaction.orderID else None
    if order and order.status not in (OrderStatus.PAID, OrderStatus.COMPLETED):
        order.status = OrderStatus.PAID
        order.paidAt = datetime.utcnow()
        logger.info(f"[webhook] Order {order.orderNumber} marked PAID")

    # Credit tenant wallet (net = amount - paystack fee)
    net_amount = Decimal(str(transaction.netAmount)) if transaction.netAmount else amount_ghs
    if order and order.tenant_id:
        _credit_wallet(
            tenant_id=order.tenant_id,
            amount=net_amount,
            reference_type="order",
            reference_id=order.id,
            description=f"Payment received for order #{order.orderNumber}"
        )


def _handle_transfer_success(data: dict) -> None:
    """
    transfer.success
    Paystack completed a payout to the tenant's bank/mobile money account.

    Actions:
      1. Find WalletTransaction by transferReference or transferCode
      2. Mark it → COMPLETED
      3. Update wallet's totalWithdrawn + lastWithdrawalAt
    """
    transfer_code = data.get("transfer_code", "")
    reference = data.get("reference", "")

    logger.info(f"[webhook] transfer.success transfer_code={transfer_code} ref={reference}")

    wallet_tx = WalletTransaction.query.filter(
        (WalletTransaction.transferCode == transfer_code) |
        (WalletTransaction.transferReference == reference)
    ).first()

    if not wallet_tx:
        logger.warning(f"[webhook] transfer.success — no WalletTransaction found for code={transfer_code}")
        return

    if wallet_tx.status == WalletTransactionStatus.COMPLETED:
        logger.info(f"[webhook] transfer.success — already completed tx={wallet_tx.id}")
        return

    wallet_tx.status = WalletTransactionStatus.COMPLETED

    wallet = Wallet.query.get(wallet_tx.walletID)
    if wallet:
        amount = Decimal(str(wallet_tx.amount))
        wallet.totalWithdrawn = (Decimal(str(wallet.totalWithdrawn)) + amount)
        wallet.lastWithdrawalAt = datetime.utcnow()
        logger.info(f"[webhook] Wallet {wallet.id} — totalWithdrawn updated +{amount}")


def _handle_transfer_failed(data: dict) -> None:
    """
    transfer.failed
    Paystack could not complete the payout.

    Actions:
      1. Find WalletTransaction by transferCode / reference
      2. Mark it → FAILED
      3. Restore the amount back to wallet.balance (reversal)
    """
    transfer_code = data.get("transfer_code", "")
    reference = data.get("reference", "")

    logger.warning(f"[webhook] transfer.failed transfer_code={transfer_code} ref={reference}")

    wallet_tx = WalletTransaction.query.filter(
        (WalletTransaction.transferCode == transfer_code) |
        (WalletTransaction.transferReference == reference)
    ).first()

    if not wallet_tx:
        logger.warning(f"[webhook] transfer.failed — no WalletTransaction found for code={transfer_code}")
        return

    if wallet_tx.status == WalletTransactionStatus.FAILED:
        logger.info(f"[webhook] transfer.failed — already marked failed tx={wallet_tx.id}")
        return

    wallet_tx.status = WalletTransactionStatus.FAILED

    # Restore balance — the debit is reversed since transfer didn't go through
    wallet = Wallet.query.get(wallet_tx.walletID)
    if wallet:
        amount = Decimal(str(wallet_tx.amount))
        wallet.balance = Decimal(str(wallet.balance)) + amount
        logger.info(f"[webhook] Wallet {wallet.id} — balance restored +{amount} (failed transfer)")


def _credit_wallet(
    tenant_id,
    amount: Decimal,
    reference_type: str,
    reference_id,
    description: str
) -> None:
    """
    Credit a tenant's wallet after a successful payment.
    Creates a WalletTransaction record and updates the wallet balance.
    """
    wallet = Wallet.query.filter_by(tenant_id=tenant_id).first()
    if not wallet:
        logger.warning(f"[webhook] No wallet found for tenant_id={tenant_id}")
        return

    wallet.balance = Decimal(str(wallet.balance)) + amount
    wallet.totalEarnings = Decimal(str(wallet.totalEarnings)) + amount
    wallet.lastCreditAt = datetime.utcnow()

    wallet_tx = WalletTransaction(
        walletID=wallet.id,
        tenant_id=tenant_id,
        type=WalletTransactionType.CREDIT,
        status=WalletTransactionStatus.COMPLETED,
        amount=amount,
        balanceAfter=wallet.balance,
        referenceType=reference_type,
        referenceID=reference_id,
        description=description
    )
    db.session.add(wallet_tx)
    logger.info(f"[webhook] Wallet {wallet.id} credited +{amount}")


# ─────────────────────────────────────────────────────────────────────────────
# Main webhook endpoint
# ─────────────────────────────────────────────────────────────────────────────

@paystack_webhook_bp.route("/paystack", methods=["POST"])
def paystack_webhook():
    """
    POST /api/v1/webhooks/paystack

    Entry point for all Paystack webhook events.
    Paystack expects a 200 response quickly — heavy processing should be async.
    For Phase 1 simplicity we process synchronously but keep handlers lean.
    """
    # ── 1. Verify signature ────────────────────────────────────────────────
    if not _verify_signature():
        logger.warning("[webhook] Invalid Paystack signature — rejected")
        return jsonify({"error": "Invalid signature"}), 401

    # ── 2. Parse event ────────────────────────────────────────────────────
    payload = request.get_json(force=True, silent=True)
    if not payload:
        return jsonify({"error": "Empty payload"}), 400

    event = payload.get("event", "")
    data = payload.get("data", {})

    logger.info(f"[webhook] Received event={event}")

    # ── 3. Dispatch to handler ────────────────────────────────────────────
    try:
        if event == "charge.success":
            _handle_charge_success(data)

        elif event == "transfer.success":
            _handle_transfer_success(data)

        elif event == "transfer.failed":
            _handle_transfer_failed(data)

        else:
            # Unsupported event — acknowledge receipt so Paystack stops retrying
            logger.info(f"[webhook] Unhandled event={event} — acknowledged and ignored")
            return jsonify({"status": "ignored", "event": event}), 200

        db.session.commit()
        return jsonify({"status": "ok", "event": event}), 200

    except Exception as e:
        db.session.rollback()
        logger.error(f"[webhook] Error handling event={event}: {e}", exc_info=True)
        # Return 200 anyway — Paystack will retry on non-2xx but we want to
        # investigate via logs, not create an infinite retry loop
        return jsonify({"status": "error", "message": "Handler failed"}), 200
