"""
Store Management Functions (Admin)
Business logic for admin store operations
"""
from __future__ import annotations
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import logging

from sqlalchemy import func, or_

from helpers.extensions.database import db
from models.store import Store, StoreStatus
from models.users import User, UserRole
from models.admin import Admin
from models.operations import Order, OrderStatus, Product, ProductStatus

logger = logging.getLogger(__name__)


class StoreManagement:
    """Admin operations for managing stores"""
    
    @staticmethod
    def get_stores(
        search: str = None,
        status: str = None,
        institution_id: str = None,
        page: int = 1,
        per_page: int = 20
    ) -> Tuple[List[Store], int]:
        """
        Get stores with filters and pagination
        
        Args:
            search: Search by store name
            status: Filter by status
            institution_id: Filter by institution
            page: Page number
            per_page: Items per page
            
        Returns:
            Tuple of (stores list, total count)
        """
        query = Store.query
        
        if search:
            query = query.filter(Store.storeName.ilike(f"%{search}%"))
        
        if status:
            query = query.filter(Store.status == status)
        
        if institution_id:
            query = query.filter(Store.institutionID == institution_id)
        
        total = query.count()
        stores = query.order_by(Store.dateCreated.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        ).items
        
        return stores, total
    
    @staticmethod
    def get_pending_stores() -> List[Store]:
        """Get stores awaiting approval"""
        return Store.query.filter_by(status=StoreStatus.PENDING).order_by(
            Store.dateCreated.asc()
        ).all()
    
    @staticmethod
    def get_store_details(store: Store) -> Dict:
        """Get comprehensive store details"""
        owner = User.query.get(store.ownerID)
        
        result = {
            "id": str(store.id),
            "storeName": store.storeName,
            "description": store.description,
            "status": store.status.value if store.status is not None else None,
            "logo": store.logo,
            "totalProducts": store.productCount if store.productCount is not None else 0,
            "totalOrders": store.totalOrders if store.totalOrders is not None else 0,
            "totalSales": float(store.totalSales) if store.totalSales is not None else 0,
            "averageRating": float(store.rating) if store.rating is not None else None,
            "dateCreated": store.dateCreated.isoformat() if store.dateCreated is not None else None,
            "owner": {
                "id": str(owner.id),
                "name": f"{owner.firstName} {owner.lastName}",
                "email": owner.email,
                "phoneNumber": owner.phoneNumber
            } if owner else None
        }
        
        # Add approval info
        if store.approvedAt is not None:
            result["approval"] = {
                "approvedAt": store.approvedAt.isoformat(),
                "approvedBy": str(store.approvedBy) if store.approvedBy is not None else None
            }
        
        # Add institution info
        if store.institution:
            result["institution"] = {
                "id": str(store.institution.id),
                "name": store.institution.name
            }
        
        # Payout status - check if store has any verified account with recipient code
        default_account = store.accounts.filter_by(isDefault=True).first()
        result["payoutConfigured"] = bool(default_account and default_account.recipientCode)
        
        return result
    
    @staticmethod
    def approve_store(store: Store, admin: Admin, notes: str = None) -> Store:
        """
        Approve a pending store
        
        Args:
            store: Store to approve
            admin: Admin approving
            notes: Optional approval notes
            
        Returns:
            Updated Store
        """
        if store.status != StoreStatus.PENDING:
            raise ValueError("Store is not pending approval")
        
        store.status = StoreStatus.ACTIVE
        store.approvedAt = datetime.utcnow()
        store.approvedBy = admin.id
        
        # Update owner's role to SELLER if not already
        owner = User.query.get(store.ownerID)
        if owner:
            if owner.role != UserRole.SELLER:
                owner.role = UserRole.SELLER
        
        logger.info(f"Store {store.id} approved by admin {admin.id}")
        
        return store
    
    @staticmethod
    def reject_store(store: Store, admin: Admin, reason: str) -> Store:
        """
        Reject a pending store
        
        Args:
            store: Store to reject
            admin: Admin rejecting
            reason: Rejection reason
            
        Returns:
            Updated Store
        """
        if store.status != StoreStatus.PENDING:
            raise ValueError("Store is not pending approval")
        
        # Use CLOSED status for rejected stores since REJECTED doesn't exist
        store.status = StoreStatus.CLOSED
        
        logger.info(f"Store {store.id} rejected by admin {admin.id}: {reason}")
        
        return store
    
    @staticmethod
    def suspend_store(store: Store, admin: Admin, reason: str, duration_days: int = None) -> Store:
        """
        Suspend an active store
        
        Args:
            store: Store to suspend
            admin: Admin performing the action
            reason: Suspension reason
            duration_days: Optional duration
            
        Returns:
            Updated Store
        """
        store.status = StoreStatus.SUSPENDED
        
        # Deactivate all products
        Product.query.filter_by(storeID=store.id).update({
            'status': ProductStatus.PAUSED
        })
        
        logger.info(f"Store {store.id} suspended by admin {admin.id}: {reason}")
        
        return store
    
    @staticmethod
    def unsuspend_store(store: Store, admin: Admin) -> Store:
        """
        Lift suspension from a store
        
        Args:
            store: Store to unsuspend
            admin: Admin performing the action
            
        Returns:
            Updated Store
        """
        if store.status != StoreStatus.SUSPENDED:
            raise ValueError("Store is not suspended")
        
        store.status = StoreStatus.ACTIVE
        
        # Reactivate products
        Product.query.filter_by(storeID=store.id, status=ProductStatus.PAUSED).update({
            'status': ProductStatus.ACTIVE
        })
        
        logger.info(f"Store {store.id} unsuspended by admin {admin.id}")
        
        return store
    
    @staticmethod
    def get_store_stats() -> Dict:
        """Get overall store statistics"""
        total_stores = Store.query.count()
        
        by_status = {
            "pending": Store.query.filter_by(status=StoreStatus.PENDING).count(),
            "active": Store.query.filter_by(status=StoreStatus.ACTIVE).count(),
            "suspended": Store.query.filter_by(status=StoreStatus.SUSPENDED).count(),
            "closed": Store.query.filter_by(status=StoreStatus.CLOSED).count()
        }
        
        # Total sales across all stores
        total_sales = db.session.query(func.sum(Store.totalSales)).scalar() or 0
        
        # Total orders
        total_orders = db.session.query(func.sum(Store.totalOrders)).scalar() or 0
        
        # Top performing stores
        top_stores = Store.query.filter_by(status=StoreStatus.ACTIVE).order_by(
            Store.totalSales.desc()
        ).limit(5).all()
        
        return {
            "totalStores": total_stores,
            "byStatus": by_status,
            "totalSales": float(total_sales),
            "totalOrders": total_orders,
            "topStores": [
                {
                    "id": str(s.id),
                    "name": s.storeName,
                    "sales": float(s.totalSales) if s.totalSales is not None else 0,
                    "orders": s.totalOrders if s.totalOrders is not None else 0
                }
                for s in top_stores
            ]
        }
    
    @staticmethod
    def get_store_performance(store: Store, days: int = 30) -> Dict:
        """Get store performance metrics"""
        start_date = datetime.utcnow() - timedelta(days=days)
        
        # Orders in period
        orders_query = Order.query.filter(
            Order.storeID == store.id,
            Order.dateCreated >= start_date
        )
        
        total_orders = orders_query.count()
        completed_orders = orders_query.filter(
            Order.status == OrderStatus.COMPLETED
        ).count()
        
        cancelled_orders = orders_query.filter(
            Order.status.in_([OrderStatus.CANCELLED, OrderStatus.REFUNDED])
        ).count()
        
        # Revenue
        revenue = db.session.query(func.sum(Order.subtotal)).filter(
            Order.storeID == store.id,
            Order.status == OrderStatus.COMPLETED,
            Order.completedAt >= start_date
        ).scalar() or 0
        
        # Active products
        active_products = Product.query.filter_by(
            storeID=store.id,
            status=ProductStatus.ACTIVE
        ).count()
        
        return {
            "period": f"{days} days",
            "totalOrders": total_orders,
            "completedOrders": completed_orders,
            "cancelledOrders": cancelled_orders,
            "fulfillmentRate": round((completed_orders / total_orders * 100), 2) if total_orders > 0 else 0,
            "revenue": float(revenue),
            "activeProducts": active_products,
            "averageRating": float(store.rating) if store.rating is not None else None
        }
