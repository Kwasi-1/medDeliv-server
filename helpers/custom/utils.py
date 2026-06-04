"""
Custom Helper Utilities
Common utility functions used across the application
"""
from __future__ import annotations
import re
import uuid
import secrets
import hashlib
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from functools import wraps
from flask import request, current_app
import logging

logger = logging.getLogger(__name__)


def is_valid_ghana_post(address):
    if not address:
        return False
    pattern = r"^[A-Z]{2}-?[0-9]{3,4}-?[0-9]{4}$"
    return bool(re.match(pattern, address.upper().strip()))

def generate_order_number() -> str:
    """Generate unique order number"""
    timestamp = datetime.utcnow().strftime("%Y%m%d")
    random_part = secrets.token_hex(4).upper()
    return f"CPZ-{timestamp}-{random_part}"


def generate_transaction_reference() -> str:
    """Generate unique transaction reference"""
    timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")
    random_part = secrets.token_hex(6).upper()
    return f"TXN_{timestamp}_{random_part}"


def generate_otp(length: int = 6, alphanumeric: bool = False) -> str:
    """
    Generate a secure One-Time Password (OTP)
    
    Args:
        length: Length of OTP (default: 6)
        alphanumeric: If True, include letters. If False, digits only (default: False)
    
    Returns:
        str: Generated OTP
    
    Example:
        >>> generate_otp()  # Returns "482957"
        >>> generate_otp(4)  # Returns "7284"
        >>> generate_otp(8, alphanumeric=True)  # Returns "A8K2M5P9"
    """
    if alphanumeric:
        # Use uppercase letters and digits (excluding confusing chars: 0, O, I, 1, L)
        characters = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
        return ''.join(secrets.choice(characters) for _ in range(length))
    else:
        # Numeric only - generate cryptographically secure random digits
        return ''.join(str(secrets.randbelow(10)) for _ in range(length))


def generate_otp_with_expiry(length: int = 6, expiry_minutes: int = 10) -> Dict[str, Any]:
    """
    Generate OTP with expiry timestamp and hash for verification
    
    Args:
        length: Length of OTP (default: 6)
        expiry_minutes: Minutes until OTP expires (default: 10)
    
    Returns:
        dict: {
            'otp': The OTP code to send to user,
            'otp_hash': Hashed OTP for storage,
            'expires_at': Expiry datetime,
            'expires_at_iso': Expiry as ISO string
        }
    """
    otp = generate_otp(length)
    expires_at = datetime.utcnow() + timedelta(minutes=expiry_minutes)
    
    # Create hash of OTP for secure storage (don't store plain OTP in DB)
    otp_hash = hashlib.sha256(otp.encode()).hexdigest()
    
    return {
        'otp': otp,
        'otp_hash': otp_hash,
        'expires_at': expires_at,
        'expires_at_iso': expires_at.isoformat()
    }


def verify_otp(otp: str, otp_hash: str, expires_at: datetime) -> Dict[str, Any]:
    """
    Verify an OTP against its hash and expiry
    
    Args:
        otp: The OTP code provided by user
        otp_hash: The stored hash of the original OTP
        expires_at: The expiry datetime
    
    Returns:
        dict: {'valid': bool, 'error': str or None}
    """
    # Check expiry first
    if datetime.utcnow() > expires_at:
        return {'valid': False, 'error': 'OTP has expired'}
    
    # Verify hash
    provided_hash = hashlib.sha256(otp.encode()).hexdigest()
    if not secrets.compare_digest(provided_hash, otp_hash):
        return {'valid': False, 'error': 'Invalid OTP'}
    
    return {'valid': True, 'error': None}


def generate_slug(text: str, max_length: int = 100) -> str:
    """Generate URL-friendly slug from text"""
    # Convert to lowercase
    slug = text.lower()
    # Replace spaces with hyphens
    slug = re.sub(r'\s+', '-', slug)
    # Remove special characters
    slug = re.sub(r'[^a-z0-9-]', '', slug)
    # Remove multiple consecutive hyphens
    slug = re.sub(r'-+', '-', slug)
    # Trim hyphens from ends
    slug = slug.strip('-')
    # Truncate
    if len(slug) > max_length:
        slug = slug[:max_length].rsplit('-', 1)[0]
    # Add unique suffix to ensure uniqueness
    unique_suffix = secrets.token_hex(4)
    return f"{slug}-{unique_suffix}"


def validate_uuid(uuid_string: str) -> bool:
    """Validate if string is a valid UUID"""
    try:
        uuid.UUID(str(uuid_string))
        return True
    except (ValueError, TypeError):
        return False


def validate_email(email: str) -> bool:
    """Validate email format"""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return bool(re.match(pattern, email))


def validate_phone(phone: str) -> bool:
    """Validate phone number format (supports international)"""
    # Remove all non-digit characters except +
    cleaned = re.sub(r'[^\d+]', '', phone)
    # Check if it's a valid length (7-15 digits)
    digits_only = re.sub(r'\D', '', cleaned)
    return 7 <= len(digits_only) <= 15


def format_currency(amount: float, currency: str = "GHS") -> str:
    """Format amount as currency"""
    return f"{currency} {amount:,.2f}"


def calculate_percentage(value: float, percentage: float) -> float:
    """Calculate percentage of a value"""
    return round(value * (percentage / 100), 2)


def get_client_ip() -> Optional[str]:
    """
    Get the client's IP address, handling proxies.
    
    Returns:
        str: Client IP address or None
    """
    # Check for forwarded IP (when behind proxy/load balancer)
    forwarded_for = request.headers.get('X-Forwarded-For')
    if forwarded_for:
        return forwarded_for.split(',')[0].strip()
    
    # Check other common proxy headers
    real_ip = request.headers.get('X-Real-IP')
    if real_ip:
        return real_ip.strip()
    
    return request.remote_addr


def get_user_agent() -> str:
    """Get user agent from request"""
    return request.headers.get('User-Agent', '')[:255]


def mask_sensitive_data(data: str, visible_chars: int = 4, mask_char: str = '*') -> str:
    """Mask sensitive data like phone numbers, emails"""
    if len(data) <= visible_chars:
        return mask_char * len(data)
    return mask_char * (len(data) - visible_chars) + data[-visible_chars:]


def parse_bool(value: Any) -> bool:
    """Parse various boolean representations"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in ('true', '1', 'yes', 'on')
    return bool(value)


def safe_json_loads(json_string: str, default: Any = None) -> Any:
    """Safely parse JSON string"""
    import json
    try:
        return json.loads(json_string)
    except (json.JSONDecodeError, TypeError):
        return default


def truncate_string(text: str, max_length: int = 100, suffix: str = "...") -> str:
    """Truncate string to max length"""
    if len(text) <= max_length:
        return text
    return text[:max_length - len(suffix)] + suffix


def time_ago(dt: datetime) -> str:
    """Convert datetime to 'time ago' format"""
    now = datetime.utcnow()
    diff = now - dt
    
    seconds = diff.total_seconds()
    
    if seconds < 60:
        return "just now"
    elif seconds > 60 and seconds < 3600:
        minutes = int(seconds / 60)
        return f"{minutes} minute{'s' if minutes > 1 else ''} ago"
    elif seconds > 3600 and seconds < 86400:
        hours = int(seconds / 3600)
        return f"{hours} hour{'s' if hours > 1 else ''} ago"
    elif seconds > 86400 and seconds < 604800:
        days = int(seconds / 86400)
        return f"{days} day{'s' if days > 1 else ''} ago"
    else:
        return dt.strftime("%b %d, %Y")


def calculate_escrow_release_date(order_date: datetime, hold_hours: int = 12) -> datetime:
    """Calculate when escrow should be released (12 hours after delivery confirmation)"""
    return order_date + timedelta(hours=hold_hours)


def calculate_auto_confirm_date(shipped_date: datetime, confirm_days: int = 3) -> datetime:
    """Calculate auto-confirm date for delivery"""
    return shipped_date + timedelta(days=confirm_days)


class Pagination:
    """Pagination helper class"""
    
    def __init__(self, page: int = 1, per_page: int = 20, max_per_page: int = 100):
        self.page = max(1, page)
        self.per_page = min(max(1, per_page), max_per_page)
    
    @property
    def offset(self) -> int:
        return (self.page - 1) * self.per_page
    
    def get_metadata(self, total: int) -> dict:
        return {
            "page": self.page,
            "perPage": self.per_page,
            "total": total,
            "pages": (total + self.per_page - 1) // self.per_page,
            "hasNext": self.page * self.per_page < total,
            "hasPrev": self.page > 1
        }


def get_pagination_from_request() -> Pagination:
    """Get pagination parameters from request"""
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    return Pagination(page=page, per_page=per_page)


def sanitize_input(text: str, max_length: Optional[int] = None) -> str:
    """
    Sanitize user input to prevent XSS and injection attacks.
    Removes/escapes potentially dangerous characters.
    
    Args:
        text: The input text to sanitize
        max_length: Optional maximum length to truncate to
        
    Returns:
        Sanitized string safe for storage and display
    """
    if not isinstance(text, str):
        return ""
    
    import html
    
    # Strip leading/trailing whitespace
    text = text.strip()
    
    # Escape HTML special characters
    text = html.escape(text, quote=True)
    
    # Remove null bytes and other control characters (except newlines and tabs)
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
    
    # Normalize multiple spaces/newlines
    text = re.sub(r' +', ' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    
    # Truncate if max_length specified
    if max_length and len(text) > max_length:
        text = text[:max_length]
    
    return text


def sanitize_html(html_content: str) -> str:
    """
    Sanitize HTML content allowing only safe tags.
    For rich text content that needs some HTML formatting.
    
    Args:
        html_content: HTML string to sanitize
        
    Returns:
        Sanitized HTML with only allowed tags
    """
    import html
    
    if not isinstance(html_content, str):
        return ""
    
    # Allowed tags for rich text
    allowed_tags = ['p', 'br', 'b', 'i', 'u', 'strong', 'em', 'ul', 'ol', 'li', 'a', 'span']
    
    # Basic sanitization - escape everything then selectively unescape allowed tags
    sanitized = html.escape(html_content)
    
    # Re-enable allowed tags (simplified - for production use bleach library)
    for tag in allowed_tags:
        # Opening tags
        sanitized = re.sub(
            rf'&lt;({tag})(\s+[^&]*)?&gt;',
            lambda m: f'<{m.group(1)}{html.unescape(m.group(2) or "")}>',
            sanitized,
            flags=re.IGNORECASE
        )
        # Closing tags
        sanitized = re.sub(
            rf'&lt;/({tag})&gt;',
            lambda m: f'</{m.group(1)}>',
            sanitized,
            flags=re.IGNORECASE
        )
    
    return sanitized


def track_product_view(
    product_id: str,
    user_id: Optional[str] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    referrer: Optional[str] = None,
    throttle_seconds: int = 3600
) -> bool:
    """
    Track a product view with Redis-based throttling to prevent duplicate counts.
    
    Uses Redis to ensure the same user/IP can only increment the view count
    once per throttle period (default: 1 hour).
    
    Args:
        product_id: UUID of the product being viewed
        user_id: Optional UUID of the authenticated user
        ip_address: IP address of the viewer
        user_agent: Browser user agent string
        referrer: Referrer URL
        throttle_seconds: Time window for throttling (default: 3600 = 1 hour)
    
    Returns:
        bool: True if this is a new/unique view, False if throttled
    """
    from helpers.extensions.cache import cache
    from helpers.extensions.database import db
    from models.operations import Product, ProductView
    
    # Build unique identifier for this viewer
    viewer_id = user_id or ip_address or "anonymous"
    cache_key = f"product_view:{product_id}:{viewer_id}"
    
    # Check if this view should be throttled
    if cache.exists(cache_key):
        logger.debug(f"Throttled view for product {product_id} from {viewer_id}")
        return False
    
    try:
        # Record the view in database
        view = ProductView(**{
            "productID": product_id,
            "userID": user_id if user_id else None,
            "ipAddress": ip_address,
            "userAgent": user_agent[:500] if user_agent else None,
            "referrer": referrer[:500] if referrer else None
        })
        db.session.add(view)
        
        # Increment the product's view count
        product = Product.query.get(product_id)
        if product:
            product.viewCount += 1
        
        db.session.commit()
        
        # Set throttle key in Redis
        cache.set(cache_key, "1", throttle_seconds)
        
        logger.debug(f"Recorded view for product {product_id} from {viewer_id}")
        return True
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error tracking product view: {e}")
        return False
