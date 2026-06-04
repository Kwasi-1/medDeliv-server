"""
Push Notification Service (Firebase Cloud Messaging) - DEFERRED
"""
import logging
from typing import Dict, List, Optional, Any

logger = logging.getLogger(__name__)

def send_push_to_token(*args, **kwargs) -> bool:
    return False

def send_push_to_tokens(*args, **kwargs) -> Dict[str, Any]:
    return {"success": 0, "failure": 0, "stale_tokens": []}

def send_push_to_user(*args, **kwargs) -> bool:
    return False

def send_push_to_users(*args, **kwargs) -> int:
    return 0

def register_fcm_token(*args, **kwargs) -> bool:
    return True

def unregister_fcm_token(*args, **kwargs) -> bool:
    return True
