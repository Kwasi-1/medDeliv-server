"""
HeadlessPOS Backend Configuration
Production-ready configuration with environment-based settings
"""
from __future__ import annotations
import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

# Load .env from the root folder
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)

class Config:
    """Base configuration class"""
    # Application
    APP_NAME = "HeadlessPOS"
    APP_VERSION = "1.0.0"
    SECRET_KEY = os.getenv("SECRET_KEY", os.urandom(32).hex())
    
    # Database
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_size": 10,
        "pool_recycle": 3600,
        "pool_pre_ping": True,
        "max_overflow": 20,
    }
    
    # Redis for caching and sessions
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    
    # JWT Configuration
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", os.urandom(32).hex())
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=24)  # Max token lifetime (safety net)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=30)
    JWT_TOKEN_LOCATION = ["headers", "cookies"]
    JWT_COOKIE_SECURE = True
    JWT_COOKIE_CSRF_PROTECT = True
    JWT_COOKIE_SAMESITE = "Lax"
    
    # Session Inactivity Timeout (sliding expiration)
    # Token is rejected if user is inactive for this duration
    SESSION_INACTIVITY_TIMEOUT = timedelta(hours=1)
    
    # Security
    BCRYPT_LOG_ROUNDS = 12
    PASSWORD_MIN_LENGTH = 8
    MAX_LOGIN_ATTEMPTS = 5
    LOCKOUT_DURATION = timedelta(minutes=30)
    
    # TOTP 2FA Encryption Key (Fernet) - generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    TOTP_ENCRYPTION_KEY = os.getenv("TOTP_ENCRYPTION_KEY")
    
    # Rate Limiting
    RATELIMIT_ENABLED = True
    RATELIMIT_DEFAULT = "200 per minute"
    RATELIMIT_STORAGE_URL = os.getenv("REDIS_URL", "redis://localhost:6379/1")
    
    # File Upload
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max file size
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "uploads")
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
    
    # Mail Configuration (ZeptoMail SMTP)
    MAIL_SERVER = os.getenv("MAIL_SERVER", "smtp.zeptomail.com")
    MAIL_PORT = int(os.getenv("MAIL_PORT", 587))
    MAIL_USE_TLS = True
    MAIL_USERNAME = os.getenv("MAIL_USERNAME")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "notifications@headlesspos.app")
    
    # Reply-To address (all notification emails reply to support)
    MAIL_REPLY_TO = os.getenv("MAIL_REPLY_TO", "support@headlesspos.app")
    
    # Per-category sender addresses
    MAIL_SENDER_ONBOARDING = os.getenv("MAIL_SENDER_ONBOARDING", "onboarding@headlesspos.app")
    MAIL_SENDER_ORDERS = os.getenv("MAIL_SENDER_ORDERS", "orders@headlesspos.app")
    MAIL_SENDER_SUPPORT = os.getenv("MAIL_SENDER_SUPPORT", "support@headlesspos.app")
    
    # Payment Gateway (Paystack for African market)
    PAYSTACK_SECRET_KEY = os.getenv("PAYSTACK_SECRET_KEY")
    PAYSTACK_PUBLIC_KEY = os.getenv("PAYSTACK_PUBLIC_KEY")
    
    # Image Upload (Cloudinary)
    CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME")
    CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY")
    CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET")
    
    # SMS Configuration (Multi-provider support)
    SMS_PROVIDER = os.getenv("SMS_PROVIDER", "arkesel")  # arkesel, hubtel, or mtn
    SMS_SENDER_ID = os.getenv("SMS_SENDER_ID", "HeadlessPOS")
    SMS_ENABLED = os.getenv("SMS_ENABLED", "true").lower() == "true"
    
    # Background Scheduler Configuration
    SCHEDULER_ENABLED = os.getenv("SCHEDULER_ENABLED", "true").lower() == "true"
    
    # Arkesel (Recommended for Ghana)
    ARKESEL_API_KEY = os.getenv("ARKESEL_API_KEY")
    
    # Hubtel (Alternative for Ghana)
    HUBTEL_CLIENT_ID = os.getenv("HUBTEL_CLIENT_ID")
    HUBTEL_CLIENT_SECRET = os.getenv("HUBTEL_CLIENT_SECRET")
    
    # MTN SMS API v3
    MTN_SMS_API_KEY = os.getenv("MTN_SMS_API_KEY")
    MTN_SMS_API_SECRET = os.getenv("MTN_SMS_API_SECRET")
    MTN_SMS_SERVICE_CODE = os.getenv("MTN_SMS_SERVICE_CODE")
    
    # OAuth Configuration (Google)
    GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
    GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")
    
    # OAuth Configuration (Apple)
    APPLE_CLIENT_ID = os.getenv("APPLE_CLIENT_ID")  # Bundle ID for iOS, Service ID for web
    APPLE_TEAM_ID = os.getenv("APPLE_TEAM_ID")
    APPLE_KEY_ID = os.getenv("APPLE_KEY_ID")
    APPLE_PRIVATE_KEY = os.getenv("APPLE_PRIVATE_KEY")  # Contents of .p8 file
    
    # WebSocket Configuration
    SOCKETIO_MESSAGE_QUEUE = os.getenv("REDIS_URL", "redis://localhost:6379/2")
    
    # HeadlessPOS additions — Phase 3: AI Storefront Generator
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")           # Phase 3: site generator
    VERCEL_API_TOKEN = os.getenv("VERCEL_API_TOKEN")             # Phase 3: deploy API
    VERCEL_TEAM_ID = os.getenv("VERCEL_TEAM_ID", None)          # Phase 3: optional

    # API key config (tenant storefront API keys)
    API_KEY_PREFIX = "hpos_live_"                                 # prefix for tenant API keys
    API_KEY_LENGTH = 32                                           # bytes of entropy
    
    # Pagination
    DEFAULT_PAGE_SIZE = 20
    MAX_PAGE_SIZE = 100
    
    # Sentry (Error Tracking)
    SENTRY_DSN = os.getenv("SENTRY_DSN", "")
    SENTRY_TRACES_SAMPLE_RATE = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.2"))
    SENTRY_PROFILES_SAMPLE_RATE = float(os.getenv("SENTRY_PROFILES_SAMPLE_RATE", "0.1"))
    SENTRY_ENVIRONMENT = os.getenv("SENTRY_ENVIRONMENT", "development")
    
    # CORS
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")


class DevelopmentConfig(Config):
    """Development configuration"""
    DEBUG = True
    SQLALCHEMY_ECHO = True
    JWT_COOKIE_SECURE = False
    RATELIMIT_ENABLED = False


class ProductionConfig(Config):
    """Production configuration"""
    DEBUG = False
    SQLALCHEMY_ECHO = False
    
    # Stricter security in production
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Strict"
    PREFERRED_URL_SCHEME = "https"


class TestingConfig(Config):
    """Testing configuration"""
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    JWT_COOKIE_SECURE = False
    RATELIMIT_ENABLED = False


config = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
    "default": DevelopmentConfig
}


def get_config():
    """Get configuration based on environment"""
    env = os.getenv("FLASK_ENV", "development")
    return config.get(env, config["default"])
