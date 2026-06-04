"""
Firebase Admin SDK Initialization
Initializes Firebase for Cloud Messaging (FCM) push notifications.
"""
from __future__ import annotations
import json
import logging
import os

import firebase_admin
from firebase_admin import credentials

logger = logging.getLogger(__name__)

_firebase_app = None


def init_firebase(app=None):
    """
    Initialize Firebase Admin SDK.
    
    Supports three credential sources (checked in order):
    1. FIREBASE_CREDENTIALS_JSON env var  – inline JSON string (for Azure / Docker)
    2. FIREBASE_CREDENTIALS_PATH env var  – path to service-account JSON file
    3. Application Default Credentials (GOOGLE_APPLICATION_CREDENTIALS)
    """
    global _firebase_app

    if _firebase_app is not None:
        return _firebase_app

    try:
        # Source 1: inline JSON string
        creds_json = os.getenv("FIREBASE_CREDENTIALS_JSON")
        if creds_json:
            cred_dict = json.loads(creds_json)
            cred = credentials.Certificate(cred_dict)
            _firebase_app = firebase_admin.initialize_app(cred)
            logger.info("Firebase initialized from FIREBASE_CREDENTIALS_JSON")
            return _firebase_app

        # Source 2: file path
        creds_path = os.getenv("FIREBASE_CREDENTIALS_PATH")
        if creds_path and os.path.exists(creds_path):
            cred = credentials.Certificate(creds_path)
            _firebase_app = firebase_admin.initialize_app(cred)
            logger.info(f"Firebase initialized from file: {creds_path}")
            return _firebase_app

        # Source 3: Application Default Credentials
        _firebase_app = firebase_admin.initialize_app()
        logger.info("Firebase initialized with Application Default Credentials")
        return _firebase_app

    except Exception as e:
        logger.warning(f"Firebase initialization failed: {e}. Push notifications will be disabled.")
        return None


def get_firebase_app():
    """Return the initialized Firebase app, or None if not available."""
    return _firebase_app
