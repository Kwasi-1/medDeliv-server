"""
    TOTP Two-Factor Authentication Service
    Handles TOTP secret generation, encryption/decryption, and code verification.
    Uses Fernet symmetric encryption to store TOTP secrets at rest.
"""
from __future__ import annotations
import logging
from typing import Optional, Tuple

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from flask import current_app

from helpers.extensions.database import db
from models.users import User

logger = logging.getLogger(__name__)

# TOTP issuer name shown in authenticator apps
TOTP_ISSUER = "Campuzon"


def _get_fernet() -> Fernet:
    """
    Get or create the Fernet cipher using the app's TOTP_ENCRYPTION_KEY.
    Raises RuntimeError if the key is not configured.
    """
    key = current_app.config.get("TOTP_ENCRYPTION_KEY")
    if not key:
        raise RuntimeError(
            "TOTP_ENCRYPTION_KEY is not set. Generate one with: "
            "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        )
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_secret(plain_secret: str) -> bytes:
    """Encrypt a TOTP secret string ciphertext bytes."""
    f = _get_fernet()
    return f.encrypt(plain_secret.encode())


def decrypt_secret(encrypted_secret: bytes) -> str:
    """Decrypt ciphertext bytes plain TOTP secret string."""
    f = _get_fernet()
    try:
        return f.decrypt(encrypted_secret).decode()
    except InvalidToken:
        logger.error("Failed to decrypt TOTP secret – possible key rotation or corruption")
        raise ValueError("Unable to decrypt TOTP secret")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_totp_secret(user: User) -> Tuple[str, str]:
    """
    Generate a new TOTP secret for a user, encrypt it, and persist.
    Does NOT enable 2FA yet – the user must confirm with a valid code first.

    Returns:
        (secret, provisioning_uri)
        - secret: base32-encoded secret (show once for manual entry)
        - provisioning_uri: otpauth:// URI for QR-code scanning
    """
    secret = pyotp.random_base32()

    # Encrypt and store (but don't enable yet)
    user.totpSecretEncrypted = encrypt_secret(secret)  # type: ignore[assignment]
    db.session.commit()

    # Build the provisioning URI (used to generate a QR code on the frontend)
    totp = pyotp.TOTP(secret)
    uri = totp.provisioning_uri(
        name=str(user.email),
        issuer_name=TOTP_ISSUER,
    )

    logger.info(f"TOTP secret generated for user {user.id}")
    return secret, uri


def confirm_totp_setup(user: User, code: str) -> bool:
    """
    Confirm TOTP setup by verifying the first code from the authenticator.
    On success, sets twoFactorEnabled = True.

    Args:
        user: User object (must already have totpSecretEncrypted set)
        code: 6-digit TOTP code from the authenticator app

    Returns:
        True if code is valid and 2FA is now enabled.
    """
    if not bool(user.totpSecretEncrypted):
        return False

    secret = decrypt_secret(user.totpSecretEncrypted)  # type: ignore[arg-type]
    totp = pyotp.TOTP(secret)

    if totp.verify(code, valid_window=1):  # ±30 s tolerance
        user.twoFactorEnabled = True  # type: ignore[assignment]
        db.session.commit()
        logger.info(f"2FA enabled for user {user.id}")
        return True

    return False


def verify_totp_code(user: User, code: str) -> bool:
    """
    Verify a TOTP code for an already-enrolled user.

    Args:
        user: User object with 2FA enabled
        code: 6-digit TOTP code

    Returns:
        True if valid.
    """
    if not bool(user.twoFactorEnabled) or not bool(user.totpSecretEncrypted):
        return False

    try:
        secret = decrypt_secret(user.totpSecretEncrypted)  # type: ignore[arg-type]
    except ValueError:
        return False

    totp = pyotp.TOTP(secret)
    return totp.verify(code, valid_window=1)


def disable_totp(user: User, code: str) -> bool:
    """
    Disable 2FA after verifying the current code.

    Args:
        user: User object
        code: 6-digit TOTP code (must be valid to disable)

    Returns:
        True if 2FA was successfully disabled.
    """
    if not verify_totp_code(user, code):
        return False

    user.twoFactorEnabled = False  # type: ignore[assignment]
    user.totpSecretEncrypted = None  # type: ignore[assignment]
    db.session.commit()
    logger.info(f"2FA disabled for user {user.id}")
    return True


def user_requires_totp_for_payout(user: User) -> bool:
    """
    Check whether this user must supply a TOTP code before initiating a payout.
    Payout TOTP is mandatory for all store owners, regardless of whether they
    have explicitly enabled 2FA on their account.

    Returns:
        True if the user is a store owner.
    """
    return bool(user.isOwner)
