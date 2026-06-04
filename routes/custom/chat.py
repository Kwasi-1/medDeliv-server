"""
Chat Routes
Real-time messaging between buyers and sellers
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
import json
import logging
from sqlalchemy import or_, func, cast
from typing import Any

from helpers.extensions.database import db, paginate_query
from helpers.extensions.websocket import socketio
from helpers.custom.utils import validate_uuid, get_pagination_from_request
from helpers.custom.file_upload import FileUploadService
from helpers.custom.push_service import send_push_to_user
from security.auth import jwt_required
from models.chat import Conversation, ChatMessage
from models.store import Store
from functions.store.auto_responder import AutoResponder
from models.users import User
from sqlalchemy.orm import selectinload,joinedload

logger = logging.getLogger(__name__)

chat_bp = Blueprint('chat', __name__, url_prefix='/api/v1/chat')


@chat_bp.route('/conversations', methods=['GET'])
@jwt_required
def get_conversations():
    """Get user's conversations"""
    try:
        user = g.current_user
        pagination = get_pagination_from_request()
        
        # User can be buyer or seller (store owner)
        # Build query for both cases
        
        query = Conversation.query.options(
            selectinload(Conversation.store),
            selectinload(Conversation.buyer),
            joinedload(Conversation.latest_message) # pyright: ignore
        ).filter(
            or_(
                Conversation.buyerID == user.id,
                Conversation.storeID.in_(
                    db.session.query(Store.id).filter(Store.ownerID == user.id)
                )
            ),
            Conversation.isActive == True
        )
        
        # Filter archived
        show_archived = request.args.get('archived', 'false').lower() == 'true'
        if not show_archived:
            query = query.filter(
                # Not archived by current user (buyer or seller)
                db.or_(
                    db.and_(Conversation.buyerID == user.id, Conversation.isBuyerArchived == False),
                    db.and_(
                        Conversation.storeID.in_(
                            db.session.query(Store.id).filter(Store.ownerID == user.id)
                        ),
                        Conversation.isSellerArchived == False
                    )
                )
            )
        
        # Sort by last message
        query = query.order_by(Conversation.lastMessageAt.desc())
        
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        conversations = []
        for conv in result["items"]:
            conv_data = conv.to_dict(include_last_message=True)
            
            # Add participant info
            is_buyer = conv.buyerID == user.id
            
            if is_buyer:
                # User is buyer, show store info
                conv_data["participant"] = {
                    "type": "store",
                    "id": str(conv.storeID),
                    "name": conv.store.storeName if conv.store else None,
                    "image": conv.store.logo if conv.store else None
                }
                conv_data["unreadCount"] = conv.buyerUnreadCount
            else:
                # User is seller, show buyer info
                conv_data["participant"] = {
                    "type": "user",
                    "id": str(conv.buyerID),
                    "name": conv.buyer.displayName if conv.buyer else None,
                    "image": conv.buyer.profileImage if conv.buyer else None
                }
                conv_data["unreadCount"] = conv.sellerUnreadCount
            
            conversations.append(conv_data)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "conversations": conversations,
                    "pagination": result["pagination"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get conversations error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@chat_bp.route('/conversations/<conversation_id>', methods=['GET'])
@jwt_required
def get_conversation(conversation_id: str):
    """Get single conversation with messages - READ ONLY"""
    try:
        user = g.current_user
        
        if not validate_uuid(conversation_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid conversation ID",
                    "code": 400
                }
            }), 400
        
        conversation = Conversation.query.get(conversation_id)
        
        if not conversation:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Conversation not found",
                    "code": 404
                }
            }), 404
        
        # Check access
        is_buyer = conversation.buyerID == user.id
        is_seller = conversation.store and conversation.store.ownerID == user.id
        
        if not is_buyer and not is_seller:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Access denied",
                    "code": 403
                }
            }), 403

        # Get messages with pagination
        pagination = get_pagination_from_request()
        messages_query = ChatMessage.query.options(
            joinedload(ChatMessage.sender) 
        ).filter_by(
            conversationID=conversation.id,
            isDeleted=False
        ).order_by(ChatMessage.dateCreated.desc())
        
        messages_result = paginate_query(messages_query, pagination.page, pagination.per_page)
        
        if is_buyer:
            conversation.mark_read_by_buyer()
        if is_seller:
            conversation.mark_read_by_seller()
            
        # Persist the read status change so unread counts reset correctly
        db.session.commit()
            
        conv_data = conversation.to_dict(include_last_message=False)
        
        # Add participant info
        if is_buyer:
            conv_data["participant"] = {
                "type": "store",
                "id": str(conversation.storeID),
                "name": conversation.store.storeName if conversation.store else "Store",
                "image": conversation.store.logo if conversation.store else None
            }
        else:
            conv_data["participant"] = {
                "type": "user",
                "id": str(conversation.buyerID),
                "name": conversation.buyer.displayName if conversation.buyer else "User",
                "image": conversation.buyer.profileImage if conversation.buyer else None
            }
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "conversation": conv_data,
                    # We reverse them here so the frontend gets them in chronological order
                    "messages": [m.to_dict() for m in reversed(messages_result["items"])],
                    "pagination": messages_result["pagination"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get conversation error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": str(e), "code": 500}}), 500


@chat_bp.route('/conversations', methods=['POST'])
@jwt_required
def start_conversation():
    """
    Start a new conversation with a store about a specific product.
    Buyer must be viewing a product to start a conversation.
    """
    try:
        user = g.current_user
        data = request.get_json()
        
        product_id = data.get('productID')
        initial_message = data.get('message')
        
        # Product ID is required - conversations are product-based
        if not product_id or not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Valid product ID is required to start a conversation",
                    "code": 400
                }
            }), 400
        
        # Verify product exists and get store info
        from models.operations import Product
        product = Product.query.get(product_id)
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found",
                    "code": 404
                }
            }), 404
        
        store = product.store
        if not store:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Can't message own store
        if store.ownerID == user.id:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Cannot message your own store",
                    "code": 403
                }
            }), 403
        
        # Check if conversation already exists for this buyer + product
        existing = Conversation.query.filter_by(
            buyerID=user.id,
            productID=product_id,
            isActive=True
        ).first()
        
        if existing:
            return jsonify({
                "success": {
                    "status": "OK",
                    "message": "Conversation already exists for this product",
                    "code": 200,
                    "data": {
                        "conversation": existing.to_dict(),
                        "isExisting": True
                    }
                }
            }), 200
        
        # Create conversation tied to the product
        conversation = Conversation(
            buyerID=user.id,
            storeID=store.id,
            productID=product_id,
            type="inquiry",
            subject=f"Inquiry about {product.name[:150]}"
        )
        db.session.add(conversation)
        db.session.flush()
        
        # Add initial message if provided
        if initial_message:
            message = ChatMessage(**{
                "conversationID":conversation.id,
                "senderID":user.id,
                "content":initial_message[:2000],
                "messageType":"text"
            }
                
            )
            db.session.add(message)
            
            conversation.lastMessageAt = datetime.utcnow() # type: ignore
            conversation.sellerUnreadCount = 1
        
        db.session.commit()
        
        # Notify store owner
        from models.operations import Notification, NotificationType
        notification = Notification(
            userID=store.ownerID,
            title="New Product Inquiry",
            message=f"{user.displayName or user.firstName} is interested in {product.name[:50]}",
            type=NotificationType.CHAT,
            referenceType="conversation",
            referenceID=conversation.id
        )
        db.session.add(notification)
        db.session.commit()
        
        # Emit socket event
        socketio.emit('new_conversation', {
            'conversation_id': str(conversation.id),
            'store_id': str(store.id),
            'product_id': str(product_id),
            'product_name': product.name
        }, room=f"store_{store.id}") # pyright: ignore
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Conversation started",
                "code": 201,
                "data": {
                    "conversation": conversation.to_dict(),
                    "isExisting": False
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Start conversation error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@chat_bp.route('/conversations/<conversation_id>/messages', methods=['POST'])
@jwt_required
def send_message(conversation_id: str):
    """Send a message in a conversation"""
    try:
        user = g.current_user
        data = request.get_json()
        
        if not validate_uuid(conversation_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid conversation ID",
                    "code": 400
                }
            }), 400
        
        conversation = Conversation.query.get(conversation_id)
        
        if not conversation:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Conversation not found",
                    "code": 404
                }
            }), 404
        
        # Check access
        is_buyer = conversation.buyerID == user.id
        is_seller = conversation.store and conversation.store.ownerID == user.id
        
        if not is_buyer and not is_seller:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Access denied",
                    "code": 403
                }
            }), 403
        
        # Validate content
        content = data.get('content', '').strip()
        message_type = data.get('type', 'text')
        attachments = data.get('attachments', [])
        
        if not content and not attachments:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Message content or attachment is required",
                    "code": 400
                }
            }), 400
        
        # Create message
        message = ChatMessage(**{
            "conversationID":conversation.id,
            "senderID":user.id,
            "content":content[:2000] if content else "",
            "messageType":message_type,
            "attachments":json.dumps(attachments) if attachments else None
        })
        db.session.add(message)
        
        # Update conversation
        conversation.lastMessageAt = datetime.utcnow()
        
        if is_buyer:
            conversation.sellerUnreadCount += 1
            conversation.isBuyerArchived = False
            conversation.mark_read_by_buyer()
        else:
            conversation.buyerUnreadCount += 1
            conversation.isSellerArchived = False
            conversation.mark_read_by_seller()
        
        db.session.commit()
        
        message_data = message.to_dict()
        
        # Target the specific conversation room
        socketio.emit('new_message', {
            'conversation_id': str(conversation_id),
            'message': message_data
        }, room=f"conversation_{conversation_id}") # pyright: ignore

        # ALSO target the recipient's private room 
        # This ensures they get the data even if they are just on the home page/sidebar
        recipient_id = conversation.store.ownerID if is_buyer else conversation.buyerID
        socketio.emit('message_received', {
            'conversation_id': str(conversation_id),
            'message': message_data
        }, room=f"user_{recipient_id}") # pyright: ignore
                
        # Create notification for recipient
        from models.operations import Notification, NotificationType
        recipient_id = conversation.store.ownerID if is_buyer else conversation.buyerID
        
        notification = Notification(
            userID=recipient_id,
            title="New Message",
            message=f"New message: {content[:50]}..." if len(content) > 50 else content,
            type=NotificationType.CHAT,
            referenceType="conversation",
            referenceID=conversation.id
        )
        db.session.add(notification)
        db.session.commit()
        
        # Send FCM push notification to recipient
        try:
            recipient = User.query.get(recipient_id)
            if recipient:
                sender_name = user.firstName or "Someone"
                preview = (content[:80] + "...") if len(content) > 80 else content
                send_push_to_user(
                    user=recipient,
                    title=f"{sender_name}",
                    body=preview or "Sent an attachment",
                    data={
                        "notification_type": "chat_message",
                        "conversation_id": str(conversation.id),
                        "message_id": str(message.id),
                        "sender_id": str(user.id),
                        "click_action": "OPEN_CONVERSATION"
                    }
                )
        except Exception as push_e:
            logger.warning(f"Chat push notification failed: {push_e}")
        # Auto-responder: if buyer sent message and store has bot enabled
        auto_reply_data = None
        try:
            if is_buyer and conversation.store and getattr(conversation.store, 'autoResponderEnabled', False):
                bot_reply = AutoResponder.generate_reply(conversation, content or "")
                if bot_reply:
                    responder_name = getattr(conversation.store, 'autoResponderName', None)
                    auto_reply_data = AutoResponder.create_system_reply(conversation, bot_reply, responder_name=responder_name)
                    # Emit bot reply
                    socketio.emit('new_message', {
                        'conversation_id': str(conversation_id),
                        'message': auto_reply_data
                    }, room=f"conversation_{conversation_id}") # pyright: ignore
                    # Notify buyer
                    bot_notif = Notification(
                        userID=conversation.buyerID,
                        title=responder_name or "Store Assistant",
                        message=(bot_reply[:50] + "...") if len(bot_reply) > 50 else bot_reply,
                        type=NotificationType.CHAT,
                        referenceType="conversation",
                        referenceID=conversation.id
                    )
                    db.session.add(bot_notif)
                    db.session.commit()
        except Exception as bot_e:
            logger.error(f"Auto-responder error: {bot_e}")

        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Message sent",
                "code": 201,
                "data": {
                    "message": message_data,
                    "autoReply": auto_reply_data
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Send message error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@chat_bp.route('/conversations/<conversation_id>/messages/<message_id>', methods=['DELETE'])
@jwt_required
def delete_message(conversation_id: str, message_id: str):
    """Delete (soft) a message"""
    try:
        user = g.current_user
        
        if not validate_uuid(conversation_id) or not validate_uuid(message_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid ID",
                    "code": 400
                }
            }), 400
        
        message = ChatMessage.query.filter_by(
            id=message_id,
            conversationID=conversation_id,
            senderID=user.id
        ).first()
        
        if not message:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Message not found or access denied",
                    "code": 404
                }
            }), 404
        
        message.soft_delete()
        
        # Emit deletion event
        socketio.emit('message_deleted', {
            'conversation_id': str(conversation_id),
            'message_id': str(message_id)
        }, room=f"conversation_{conversation_id}") # pyright: ignore
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Message deleted",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Delete message error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@chat_bp.route('/conversations/<conversation_id>/read', methods=['POST'])
@jwt_required
def mark_read(conversation_id: str):
    """Mark conversation as read"""
    try:
        user = g.current_user
        
        if not validate_uuid(conversation_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid conversation ID",
                    "code": 400
                }
            }), 400
        
        conversation = Conversation.query.get(conversation_id)
        
        if not conversation:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Conversation not found",
                    "code": 404
                }
            }), 404
        
        is_buyer = conversation.buyerID == user.id
        is_seller = conversation.store and conversation.store.ownerID == user.id
        
        if not is_buyer and not is_seller:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Access denied",
                    "code": 403
                }
            }), 403
        
        if is_buyer:
            conversation.mark_read_by_buyer()
        else:
            conversation.mark_read_by_seller()
        
        # Emit read event
        socketio.emit('messages_read', {
            'conversation_id': str(conversation_id),
            'reader_id': str(user.id),
            'is_buyer': is_buyer
        }, room=f"conversation_{conversation_id}") # pyright: ignore
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Marked as read",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Mark read error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@chat_bp.route('/conversations/<conversation_id>/archive', methods=['POST'])
@jwt_required
def archive_conversation(conversation_id: str):
    """Archive a conversation"""
    try:
        user = g.current_user
        
        if not validate_uuid(conversation_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid conversation ID",
                    "code": 400
                }
            }), 400
        
        conversation = Conversation.query.get(conversation_id)
        
        if not conversation:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Conversation not found",
                    "code": 404
                }
            }), 404
        
        is_buyer = conversation.buyerID == user.id
        is_seller = conversation.store and conversation.store.ownerID == user.id
        
        if not is_buyer and not is_seller:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Access denied",
                    "code": 403
                }
            }), 403
        
        if is_buyer:
            conversation.isBuyerArchived = True
        else:
            conversation.isSellerArchived = True
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Conversation archived",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Archive conversation error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@chat_bp.route('/unread-count', methods=['GET'])
@jwt_required
def get_unread_count():
    """Get total unread message count"""
    try:
        user = g.current_user
        # Count as buyer
        buyer_unread = db.session.query(
            func.sum(Conversation.buyerUnreadCount)
        ).filter(
            Conversation.buyerID == user.id,
            Conversation.isActive == True,
            Conversation.isBuyerArchived == False
        ).scalar() or 0
        
        # Count as seller
        seller_unread = db.session.query(
            func.sum(Conversation.sellerUnreadCount)
        ).filter(
            Conversation.storeID.in_(
                db.session.query(Store.id).filter(Store.ownerID == user.id)
            ),
            Conversation.isActive == True,
            Conversation.isSellerArchived == False
        ).scalar() or 0
        
        total_unread = int(buyer_unread) + int(seller_unread)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "unreadCount": total_unread,
                    "buyerUnread": int(buyer_unread),
                    "sellerUnread": int(seller_unread)
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get unread count error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@chat_bp.route('/messages/<conversation_id>/upload', methods=['POST'])
@jwt_required
def upload_chat_image(conversation_id: str):
    """Upload image in chat"""
    try:
        user = g.current_user
        
        if not validate_uuid(conversation_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid conversation ID",
                    "code": 400
                }
            }), 400
        
        conversation = Conversation.query.get(conversation_id)
        
        if not conversation:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Conversation not found",
                    "code": 404
                }
            }), 404
        
        # Check access
        is_buyer = conversation.buyerID == user.id
        is_seller = conversation.store and conversation.store.ownerID == user.id
        
        if not is_buyer and not is_seller:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Access denied",
                    "code": 403
                }
            }), 403
        
        if 'file' not in request.files:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "No file provided",
                    "code": 400
                }
            }), 400
        
        file = request.files['file']
        
        upload_result = FileUploadService.upload_image(
            file,
            folder="f{user.firstName}-{conversation.store.storeName}"
        )
        
        if not upload_result["success"]:
            return jsonify({
                "error": {
                    "status": "UPLOAD_ERROR",
                    "message": upload_result["error"],
                    "code": 400
                }
            }), 400
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Image uploaded",
                "code": 200,
                "data": {
                    "url": upload_result["url"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Upload chat image error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
