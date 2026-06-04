"""
WebSocket Manager for Real-time Chat
Using Flask-SocketIO for WebSocket support
"""
from flask_socketio import SocketIO, emit, join_room, leave_room
from flask import request
import logging
from functools import wraps
import os

logger = logging.getLogger(__name__)

socketio = SocketIO(manage_session=False)

# ---------------------------------------------------------------------------
# Session store: Redis in production, in-memory dict for local dev
# ---------------------------------------------------------------------------
# In production, Redis handles multi-process SID→user_id persistence.
# Locally (no Redis / Redis down), we fall back to a plain dict so that
# authentication and room-joining work without any external dependencies.

class _InMemoryFallback:
    """Mirrors the Redis get / setex / delete API backed by a plain dict."""
    def __init__(self):
        self._store: dict = {}

    def setex(self, key, ttl, value):
        self._store[key] = value

    def get(self, key):
        return self._store.get(key)

    def delete(self, key):
        self._store.pop(key, None)

    def ping(self):
        return True


def _make_session_store():
    redis_url = os.getenv('REDIS_URL')
    if not redis_url:
        logger.warning(
            "REDIS_URL not set — using in-memory session store (local dev only, "
            "not safe for multi-process/multi-worker deployments)"
        )
        return _InMemoryFallback()
    try:
        import redis as redis_lib
        client = redis_lib.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=2,
        )
        client.ping()  # Fail fast so we know immediately if Redis is unreachable
        logger.info("Redis connected — using Redis for WebSocket session store")
        return client
    except Exception as e:
        logger.warning(
            f"Redis unavailable ({e}) — falling back to in-memory session store. "
            "Real-time will work but won't persist across worker restarts."
        )
        return _InMemoryFallback()


# Single module-level instance — initialised once at import time
redis_client = _make_session_store()


def authenticated_only(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        # Retrieve the user_id from the session store using the current socket SID
        user_id = redis_client.get(f"sid_auth:{request.sid}")  # type: ignore
        if not user_id:
            emit('error', {'message': 'Authentication required'})
            return
        return f(user_id=user_id, *args, **kwargs)
    return wrapped


def register_handlers():
    """Register all SocketIO event handlers"""

    @socketio.on('connect')
    def handle_connect(auth):
        try:
            from security.auth import TokenManager
            token = auth.get('token') if isinstance(auth, dict) else request.args.get('token')

            if token:
                payload = TokenManager.decode_token(token)
                if payload and payload.get('sub'):
                    user_id = str(payload.get('sub'))

                    # Store SID → user_id mapping (TTL: 2 hours)
                    redis_client.setex(f"sid_auth:{request.sid}", 7200, user_id)  # pyright: ignore

                    join_room(f"user_{user_id}")
                    logger.info(f"Socket connected: user={user_id} sid={request.sid}")  # pyright: ignore
                    return True
            logger.warning(f"Socket connection rejected — no valid token (sid={request.sid})")  # pyright: ignore
            return False
        except Exception as e:
            logger.error(f"handle_connect error: {e}", exc_info=True)
            return False

    @socketio.on('disconnect')
    def handle_disconnect():
        """Handle client disconnection safely"""
        try:
            redis_client.delete(f"sid_auth:{request.sid}")  # type: ignore
            logger.info(f"Socket disconnected, session cleaned up: sid={request.sid}")  # type: ignore
        except Exception as e:
            if not isinstance(e, StopIteration):
                logger.error(f"handle_disconnect error: {e}", exc_info=True)

    @socketio.on('authenticate')
    def handle_authenticate(data):
        """Secondary authentication path — called by client after connect."""
        try:
            from security.auth import TokenManager
            if not data or not isinstance(data, dict):
                emit('auth_error', {'message': 'Invalid payload format'})
                return

            token = data.get('token')
            if not token:
                emit('auth_error', {'message': 'No token provided'})
                return

            try:
                payload = TokenManager.decode_token(token)
            except Exception as jwt_error:
                logger.error(f"JWT decode error: {jwt_error}")
                emit('auth_error', {'message': 'Token decoding failed'})
                return

            if not payload:
                emit('auth_error', {'message': 'Invalid token'})
                return

            user_id = str(payload.get('sub', ''))
            if user_id:
                redis_client.setex(f"sid_auth:{request.sid}", 7200, user_id)  # type: ignore
                emit('authenticated', {'user_id': user_id})
                logger.info(f"User {user_id} re-authenticated on sid {request.sid}")  # type: ignore
            else:
                emit('auth_error', {'message': 'User not found in token'})

        except Exception as e:
            logger.error(f"handle_authenticate error: {e}", exc_info=True)
            emit('error', {'message': 'Internal server error during authentication'})

    @socketio.on('join_conversation')
    @authenticated_only
    def handle_join_conversation(data, user_id):
        """Join a conversation room"""
        conversation_id = str(data.get('conversation_id', ''))
        if conversation_id:
            room = f"conversation_{conversation_id}"
            join_room(room)
            emit('joined', {'room': room})
            logger.debug(f"User {user_id} joined room {room}")  # type: ignore

    @socketio.on('leave_conversation')
    @authenticated_only
    def handle_leave_conversation(data, user_id):
        """Leave a conversation room"""
        conversation_id = data.get('conversation_id')
        if conversation_id:
            room = f"conversation_{conversation_id}"
            leave_room(room)
            emit('left', {'room': room})
            logger.debug(f"User {user_id} left room {room}")

    @socketio.on('send_message')
    @authenticated_only
    def handle_send_message(data, user_id):
        """Handle new chat message via WebSocket (alternative to REST)"""
        from models.chat import Conversation, ChatMessage
        from helpers.extensions.database import db

        conversation_id = str(data.get('conversation_id', ''))
        content = data.get('content')
        message_type = data.get('type', 'text')

        if not conversation_id or not content:
            emit('error', {'message': 'Invalid message data'})
            return

        try:
            message = ChatMessage(**{
                "conversationID": conversation_id,
                "senderID": user_id,
                "content": content,
                "messageType": message_type
            })
            db.session.add(message)
            db.session.flush()

            recipient_id = None
            conversation = Conversation.query.get(conversation_id)
            if conversation:
                is_buyer = str(user_id) == str(conversation.buyerID)
                if is_buyer:
                    conversation.sellerUnreadCount += 1
                    recipient_id = str(conversation.store.ownerID)
                else:
                    conversation.buyerUnreadCount += 1
                    recipient_id = str(conversation.buyerID)

            db.session.commit()

            message_data = message.to_dict()
            room = f"conversation_{conversation_id}"

            emit('new_message', message_data, room=room)  # type: ignore

            if recipient_id:
                emit('new_message', message_data, room=f"user_{recipient_id}")  # type: ignore
                new_count = get_total_unread_count(recipient_id)
                emit('update_badge_count', {"count": new_count}, room=f"user_{recipient_id}")  # type: ignore
        except Exception as e:
            db.session.rollback()
            logger.error(f"handle_send_message error: {e}", exc_info=True)
            emit('error', {'message': 'Failed to send message'})

    @socketio.on('typing')
    def handle_typing(data):
        """Broadcast typing status to other participants in the conversation room."""
        conversation_id = data.get('conversation_id')
        is_typing = data.get('is_typing', False)

        if not conversation_id:
            return

        # Resolve who is typing from the session store
        user_id = redis_client.get(f"sid_auth:{request.sid}")  # type: ignore
        user_name = "Someone"
        if user_id:
            try:
                from models.users import User
                user = User.query.get(user_id)
                if user:
                    user_name = user.firstName or user.displayName or "Someone"
            except Exception:
                pass

        room = f"conversation_{conversation_id}"
        emit('user_typing', {
            'user_id': user_id,
            'user_name': user_name,
            'is_typing': is_typing,
        }, room=room, include_self=False)  # pyright: ignore


    @socketio.on('mark_read')
    @authenticated_only
    def handle_mark_read(data, user_id):
        from models.chat import Conversation
        from helpers.extensions.database import db

        conversation_id = data.get('conversation_id')

        if not conversation_id or not user_id:
            return

        try:
            conversation = Conversation.query.get(conversation_id)
            if conversation:
                if str(user_id) == str(conversation.buyerID):
                    conversation.mark_read_by_buyer()
                else:
                    conversation.mark_read_by_seller()

                db.session.commit()
                new_count = get_total_unread_count(user_id)
                emit('update_badge_count', {"count": new_count}, room=f"user_{user_id}")  # type: ignore

                room = f"conversation_{conversation_id}"
                emit('messages_read', {
                    'conversation_id': conversation_id,
                    'user_id': user_id
                }, room=room)  # pyright: ignore

                logger.info(f"Conversation {conversation_id} marked read by {user_id}")

        except Exception as e:
            db.session.rollback()
            logger.error(f"handle_mark_read error: {e}", exc_info=True)


def emit_to_user(user_id: str, event: str, data: dict):
    """Emit event to a specific user (across all their connections)"""
    socketio.emit(event, data, room=f"user_{user_id}")  # type: ignore


def emit_to_conversation(conversation_id: str, event: str, data: dict):
    """Emit event to all participants in a conversation"""
    socketio.emit(event, data, room=f"conversation_{conversation_id}")  # type: ignore


def broadcast_notification(user_id: str, notification: dict):
    """Broadcast a notification to a user"""
    emit_to_user(user_id, 'notification', notification)


def get_total_unread_count(user_id):
    from models.chat import Conversation
    from models.store import Store
    from sqlalchemy import func
    from helpers.extensions.database import db

    buyer_unread = db.session.query(func.sum(Conversation.buyerUnreadCount))\
        .filter(Conversation.buyerID == user_id).scalar() or 0

    seller_unread = db.session.query(func.sum(Conversation.sellerUnreadCount))\
        .join(Store, Conversation.storeID == Store.id)\
        .filter(Store.ownerID == user_id).scalar() or 0

    return int(buyer_unread + seller_unread)
