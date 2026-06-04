"""
Custom Routes (Authenticated User Routes)
Routes for logged-in users - profile, orders, wishlist, chat, etc.
"""
from .profile import profile_bp
from .orders import orders_bp
from .wishlist import wishlist_bp
from .chat import chat_bp
from .reviews import reviews_bp
from .notifications import notifications_bp

__all__ = [
    "profile_bp",
    "orders_bp", 
    "wishlist_bp",
    "chat_bp",
    "reviews_bp",
    "notifications_bp"
]
