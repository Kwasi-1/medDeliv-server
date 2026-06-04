"""
User Notifications Routes
Manage user notifications
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
import logging

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import validate_uuid, get_pagination_from_request
from security.auth import jwt_required
from models.operations import Notification

logger = logging.getLogger(__name__)

notifications_bp = Blueprint('notifications', __name__, url_prefix='/api/v1/notifications')


@notifications_bp.route('', methods=['GET'])
@jwt_required
def get_notifications():
    """Get user notifications"""
    try:
        user = g.current_user
        pagination = get_pagination_from_request()
        
        query = Notification.query.filter_by(userID=user.id)
        
        # Filter by read status
        unread_only = request.args.get('unread', 'false').lower() == 'true'
        if unread_only:
            query = query.filter_by(isRead=False)
        
        # Filter by type
        notification_type = request.args.get('type')
        if notification_type:
            query = query.filter_by(type=notification_type)
        
        query = query.order_by(Notification.dateCreated.desc())
        
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "notifications": [n.to_dict() for n in result["items"]],
                    "pagination": result["pagination"]
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get notifications error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@notifications_bp.route('/count', methods=['GET'])
@jwt_required
def get_unread_count():
    """Get unread notification count"""
    try:
        user = g.current_user
        
        count = Notification.query.filter_by(
            userID=user.id,
            isRead=False
        ).count()
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "unreadCount": count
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


@notifications_bp.route('/<notification_id>/read', methods=['POST'])
@jwt_required
def mark_as_read(notification_id: str):
    """Mark notification as read"""
    try:
        user = g.current_user
        
        if not validate_uuid(notification_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid notification ID",
                    "code": 400
                }
            }), 400
        
        notification = Notification.query.filter_by(
            id=notification_id,
            userID=user.id
        ).first()
        
        if not notification:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Notification not found",
                    "code": 404
                }
            }), 404
        
        notification.isRead = True
        notification.readAt = datetime.utcnow()
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Notification marked as read",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Mark as read error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@notifications_bp.route('/read-all', methods=['POST'])
@jwt_required
def mark_all_as_read():
    """Mark all notifications as read"""
    try:
        user = g.current_user
        
        Notification.query.filter_by(
            userID=user.id,
            isRead=False
        ).update({
            "isRead": True,
            "readAt": datetime.utcnow()
        })
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "All notifications marked as read",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Mark all as read error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@notifications_bp.route('/<notification_id>', methods=['DELETE'])
@jwt_required
def delete_notification(notification_id: str):
    """Delete a notification"""
    try:
        user = g.current_user
        
        if not validate_uuid(notification_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid notification ID",
                    "code": 400
                }
            }), 400
        
        notification = Notification.query.filter_by(
            id=notification_id,
            userID=user.id
        ).first()
        
        if not notification:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Notification not found",
                    "code": 404
                }
            }), 404
        
        db.session.delete(notification)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Notification deleted",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Delete notification error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@notifications_bp.route('/clear', methods=['DELETE'])
@jwt_required
def clear_notifications():
    """Clear all notifications"""
    try:
        user = g.current_user
        
        # Only clear read notifications or all based on param
        clear_all = request.args.get('all', 'false').lower() == 'true'
        
        if clear_all:
            Notification.query.filter_by(userID=user.id).delete()
        else:
            Notification.query.filter_by(
                userID=user.id,
                isRead=True
            ).delete()
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Notifications cleared",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Clear notifications error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
