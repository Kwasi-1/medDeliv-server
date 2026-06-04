"""
Store Wallet Routes
Wallet balance, withdrawals, and transaction history
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
from decimal import Decimal, InvalidOperation
import logging

from helpers.extensions.database import db
from helpers.custom.utils import validate_uuid
from helpers.custom.wallet_service import WalletService
from helpers.custom.totp_service import verify_totp_code, user_requires_totp_for_payout
from security.auth import store_owner_required
from models.store import Store, Account

logger = logging.getLogger(__name__)

store_wallet_bp = Blueprint('store_wallet', __name__, url_prefix='/api/v1/store/wallet')


@store_wallet_bp.route('', methods=['GET'])
@store_owner_required
def get_wallet():
    """Get wallet balance and summary"""
    try:
        user = g.current_user
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        balance = WalletService.get_balance(store)
        
        # Get default payout account
        default_account = Account.query.filter_by(
            storeID=store.id,
            isDefault=True
        ).first()
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "wallet": balance,
                    "payoutAccount": default_account.to_dict() if default_account else None,
                    "hasPayoutAccount": default_account is not None
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get wallet error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@store_wallet_bp.route('/withdraw', methods=['POST'])
@store_owner_required
def withdraw():
    """Withdraw funds to MoMo or bank account"""
    try:
        user = g.current_user
        data = request.get_json() or {}
        
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Validate amount
        amount = data.get('amount')
        if not amount:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Amount is required",
                    "code": 400
                }
            }), 400
        
        try:
            amount = Decimal(str(amount))
        except (InvalidOperation, ValueError):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid amount format",
                    "code": 400
                }
            }), 400
        
        if amount <= 0:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Amount must be greater than 0",
                    "code": 400
                }
            }), 400
        
        # ── TOTP 2FA verification (mandatory for store owners) ──
        if user_requires_totp_for_payout(user):
            if not user.twoFactorEnabled:
                return jsonify({
                    "error": {
                        "status": "FORBIDDEN",
                        "message": "Two-factor authentication must be enabled before you can withdraw. Please set up 2FA in your profile settings.",
                        "code": 403
                    }
                }), 403

            totp_code = data.get('totpCode', '').strip()
            if not totp_code or len(totp_code) != 6 or not totp_code.isdigit():
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "A valid 6-digit authenticator code is required for withdrawals",
                        "code": 400
                    }
                }), 400

            if not verify_totp_code(user, totp_code):
                return jsonify({
                    "error": {
                        "status": "UNAUTHORIZED",
                        "message": "Invalid or expired authenticator code",
                        "code": 401
                    }
                }), 401

        # Optional: specific account
        account_id = data.get('accountId')
        if account_id and not validate_uuid(account_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid account ID",
                    "code": 400
                }
            }), 400
        
        # Process withdrawal
        result = WalletService.withdraw(
            store=store,
            amount=amount,
            account_id=account_id
        )
        
        if result.get('success'):
            return jsonify({
                "success": {
                    "status": "OK",
                    "message": result.get('message'),
                    "code": 200,
                    "data": {
                        "transactionId": result.get('transactionId'),
                        "reference": result.get('reference'),
                        "amount": result.get('amount'),
                        "newBalance": result.get('newBalance'),
                        "account": result.get('account')
                    }
                }
            }), 200
        else:
            return jsonify({
                "error": {
                    "status": "WITHDRAWAL_FAILED",
                    "message": result.get('error'),
                    "code": 400
                }
            }), 400
        
    except Exception as e:
        logger.error(f"Withdraw error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@store_wallet_bp.route('/transactions', methods=['GET'])
@store_owner_required
def get_transactions():
    """Get wallet transaction history"""
    try:
        user = g.current_user
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Pagination
        page = request.args.get('page', 1, type=int)
        per_page = min(request.args.get('perPage', 20, type=int), 100)
        
        # Filter by type
        tx_type = request.args.get('type')  # credit, debit
        
        result = WalletService.get_transactions(
            store=store,
            page=page,
            per_page=per_page,
            tx_type=tx_type
        )
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": result
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get transactions error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@store_wallet_bp.route('/withdraw/check', methods=['POST'])
@store_owner_required
def check_withdrawal():
    """Check if withdrawal is possible (pre-validation)"""
    try:
        user = g.current_user
        data = request.get_json() or {}
        
        store = Store.query.filter_by(ownerID=user.id).first()
        
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        amount = data.get('amount')
        if not amount:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Amount is required",
                    "code": 400
                }
            }), 400
        
        try:
            amount = Decimal(str(amount))
        except (InvalidOperation, ValueError):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid amount format",
                    "code": 400
                }
            }), 400
        
        wallet = WalletService.get_or_create_wallet(store)
        check = wallet.can_withdraw(amount)
        
        # Also check for payout account
        has_account = Account.query.filter_by(
            storeID=store.id,
            isDefault=True
        ).first() is not None
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "canWithdraw": check["allowed"] and has_account,
                    "reason": check["reason"] if not check["allowed"] else (
                        "No payout account" if not has_account else "OK"
                    ),
                    "balance": float(wallet.balance),
                    "amount": float(amount),
                    "hasPayoutAccount": has_account
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Check withdrawal error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
