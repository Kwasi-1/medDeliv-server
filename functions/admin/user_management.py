"""
User Management Functions (Admin)
Business logic for admin user operations
"""
from __future__ import annotations
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import logging

from sqlalchemy import func, or_

from helpers.extensions.database import db
from models.users import User, UserRole, UserStatus
from models.store import Store
from models.admin import Admin

logger = logging.getLogger(__name__)


class UserManagement:
    """Admin operations for managing users"""
    
    @staticmethod
    def get_users(
        search: str = None,
        role: UserRole = None,
        status: UserStatus = None,
        institution_id: str = None,
        verified_only: bool = None,
        page: int = 1,
        per_page: int = 20
    ) -> Tuple[List[User], int]:
        """
        Get users with filters and pagination
        
        Args:
            search: Search by name, email, or phone
            role: Filter by role
            status: Filter by status
            institution_id: Filter by institution
            verified_only: Only verified users
            page: Page number
            per_page: Items per page
            
        Returns:
            Tuple of (users list, total count)
        """
        query = User.query
        
        if search:
            search_filter = or_(
                User.firstName.ilike(f"%{search}%"),
                User.lastName.ilike(f"%{search}%"),
                User.email.ilike(f"%{search}%"),
                User.phoneNumber.ilike(f"%{search}%")
            )
            query = query.filter(search_filter)
        
        if role:
            query = query.filter(User.role == role)
        
        if status:
            query = query.filter(User.status == status)
        
        if institution_id:
            query = query.filter(User.institutionID == institution_id)
        
        if verified_only is True:
            query = query.filter(User.isEmailVerified == True)
        
        total = query.count()
        users = query.order_by(User.dateCreated.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        ).items
        
        return users, total
    
    @staticmethod
    def get_user_details(user: User) -> Dict:
        """Get comprehensive user details"""
        result = {
            "id": str(user.id),
            "email": user.email,
            "firstName": user.firstName,
            "lastName": user.lastName,
            "phoneNumber": user.phoneNumber,
            "role": user.role.value,
            "status": user.status.value,
            "isEmailVerified": user.isEmailVerified,
            "authProvider": user.authProvider,
            "dateCreated": user.dateCreated.isoformat() if user.dateCreated else None,
            "lastLogin": user.lastLogin.isoformat() if user.lastLogin else None
        }
        
        # Add institution info
        if user.institution:
            result["institution"] = {
                "id": str(user.institution.id),
                "name": user.institution.name
            }
        
        # Add hall info
        if user.hall:
            result["hall"] = {
                "id": str(user.hall.id),
                "name": user.hall.name
            }
        
        # Add store info for sellers
        if user.role == UserRole.SELLER:
            store = Store.query.filter_by(ownerID=user.id).first()
            if store:
                result["store"] = {
                    "id": str(store.id),
                    "name": store.storeName,
                    "status": store.status
                }
        
        return result
    
    @staticmethod
    def suspend_user(user: User, admin: Admin, reason: str, duration_days: int = None) -> User:
        """
        Suspend a user account
        
        Args:
            user: User to suspend
            admin: Admin performing the action
            reason: Suspension reason
            duration_days: Optional suspension duration (None = indefinite)
            
        Returns:
            Updated User
        """
        user.status = UserStatus.SUSPENDED
        user.suspendedAt = datetime.utcnow()
        user.suspendedBy = admin.id
        user.suspensionReason = reason
        
        if duration_days:
            user.suspensionEndsAt = datetime.utcnow() + timedelta(days=duration_days)
        
        # Deactivate store if seller
        if user.role == UserRole.SELLER:
            store = Store.query.filter_by(ownerID=user.id).first()
            if store:
                store.status = 'suspended'
                store.suspendedAt = datetime.utcnow()
        
        logger.info(f"User {user.id} suspended by admin {admin.id}: {reason}")
        
        return user
    
    @staticmethod
    def unsuspend_user(user: User, admin: Admin) -> User:
        """
        Lift suspension from a user
        
        Args:
            user: User to unsuspend
            admin: Admin performing the action
            
        Returns:
            Updated User
        """
        user.status = UserStatus.ACTIVE
        user.unsuspendedAt = datetime.utcnow()
        user.unsuspendedBy = admin.id
        user.suspensionReason = None
        user.suspensionEndsAt = None
        
        # Reactivate store if seller
        if user.role == UserRole.SELLER:
            store = Store.query.filter_by(ownerID=user.id).first()
            if store and store.status == 'suspended':
                store.status = 'approved'  # Restore to approved
                store.suspendedAt = None
        
        logger.info(f"User {user.id} unsuspended by admin {admin.id}")
        
        return user
    
    @staticmethod
    def ban_user(user: User, admin: Admin, reason: str) -> User:
        """
        Permanently ban a user
        
        Args:
            user: User to ban
            admin: Admin performing the action
            reason: Ban reason
            
        Returns:
            Updated User
        """
        user.status = UserStatus.BANNED
        user.bannedAt = datetime.utcnow()
        user.bannedBy = admin.id
        user.banReason = reason
        
        # Also ban store if seller
        if user.role == UserRole.SELLER:
            store = Store.query.filter_by(ownerID=user.id).first()
            if store:
                store.status = 'banned'
        
        logger.info(f"User {user.id} banned by admin {admin.id}: {reason}")
        
        return user
    
    @staticmethod
    def verify_user_email(user: User, admin: Admin) -> User:
        """Manually verify a user's email"""
        user.isEmailVerified = True
        user.emailVerifiedAt = datetime.utcnow()
        user.verifiedBy = admin.id
        
        logger.info(f"User {user.id} email verified by admin {admin.id}")
        
        return user
    
    @staticmethod
    def get_user_stats() -> Dict:
        """Get overall user statistics"""
        total_users = User.query.count()
        
        students = User.query.filter_by(role=UserRole.STUDENT).count()
        sellers = User.query.filter_by(role=UserRole.SELLER).count()
        
        active = User.query.filter_by(status=UserStatus.ACTIVE).count()
        suspended = User.query.filter_by(status=UserStatus.SUSPENDED).count()
        banned = User.query.filter_by(status=UserStatus.BANNED).count()
        
        verified = User.query.filter_by(isEmailVerified=True).count()
        
        # New users this month
        month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        new_this_month = User.query.filter(User.dateCreated >= month_start).count()
        
        # Active today (logged in today)
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        active_today = User.query.filter(User.lastLogin >= today_start).count()
        
        return {
            "totalUsers": total_users,
            "byRole": {
                "students": students,
                "sellers": sellers
            },
            "byStatus": {
                "active": active,
                "suspended": suspended,
                "banned": banned
            },
            "verified": verified,
            "unverified": total_users - verified,
            "newThisMonth": new_this_month,
            "activeToday": active_today
        }
    
    @staticmethod
    def get_user_activity(user: User, days: int = 30) -> Dict:
        """Get user activity over a period"""
        from ...models.operations import Order
        
        start_date = datetime.utcnow() - timedelta(days=days)
        
        # Orders placed (for buyers)
        orders_placed = Order.query.filter(
            Order.userID == user.id,
            Order.dateCreated >= start_date
        ).count()
        
        # Store orders (for sellers)
        store_orders = 0
        if user.role == UserRole.SELLER:
            store = Store.query.filter_by(ownerID=user.id).first()
            if store:
                store_orders = Order.query.filter(
                    Order.storeID == store.id,
                    Order.dateCreated >= start_date
                ).count()
        
        return {
            "period": f"{days} days",
            "ordersPlaced": orders_placed,
            "storeOrders": store_orders,
            "lastLogin": user.lastLogin.isoformat() if user.lastLogin else None
        }
