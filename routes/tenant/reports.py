"""
routes/tenant/reports.py
Aggregated reporting for POS and e-commerce.
Auth: staff_required(roles=['owner', 'manager'])
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime, timedelta
from sqlalchemy import func
import logging

from helpers.extensions.database import db
from security.auth import staff_required

from models.operations import Order, OrderStatus, OrderItem, OrderChannel
from models.pos import POSTransaction, Shift, ShiftStatus
from models.staff import StaffUser
from models.operations import Product

logger = logging.getLogger(__name__)

tenant_reports_bp = Blueprint("tenant_reports", __name__, url_prefix="/api/v1/tenant/reports")

ALLOWED_ROLES = ["owner", "manager"]


def _get_date_range():
    start_date_str = request.args.get("start_date")
    end_date_str = request.args.get("end_date")
    
    if start_date_str:
        try:
            start_date = datetime.fromisoformat(start_date_str)
        except ValueError:
            start_date = datetime.utcnow() - timedelta(days=30)
    else:
        start_date = datetime.utcnow() - timedelta(days=30)
        
    if end_date_str:
        try:
            end_date = datetime.fromisoformat(end_date_str)
        except ValueError:
            end_date = datetime.utcnow()
    else:
        end_date = datetime.utcnow()
        
    return start_date, end_date


@tenant_reports_bp.route("/sales", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
def get_sales_report():
    """Get total sales and transaction counts within date range."""
    try:
        tenant = g.current_tenant
        start_date, end_date = _get_date_range()
        
        # We look at completed orders
        query = db.session.query(
            Order.channel,
            func.count(Order.id).label("count"),
            func.sum(Order.totalAmount).label("total")
        ).filter(
            Order.tenant_id == tenant.id,
            Order.status == OrderStatus.COMPLETED,
            Order.date_created >= start_date,
            Order.date_created <= end_date
        ).group_by(Order.channel)
        
        results = query.all()
        
        breakdown = {}
        total_sales = 0.0
        total_count = 0
        
        for channel, count, total in results:
            channel_val = channel.value
            val = float(total or 0)
            breakdown[channel_val] = {"count": count, "total": val}
            total_sales += val
            total_count += count
            
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "summary": {
                        "total_sales": total_sales,
                        "total_transactions": total_count,
                        "breakdown_by_channel": breakdown
                    },
                    "date_range": {
                        "start": start_date.isoformat(),
                        "end": end_date.isoformat()
                    }
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Sales report error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_reports_bp.route("/products", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
def get_products_report():
    """Get top selling products."""
    try:
        tenant = g.current_tenant
        start_date, end_date = _get_date_range()
        
        query = db.session.query(
            OrderItem.productID,
            OrderItem.productName,
            func.sum(OrderItem.quantity).label("total_quantity"),
            func.sum(OrderItem.subtotal).label("total_revenue")
        ).join(Order, Order.id == OrderItem.orderID).filter(
            Order.tenant_id == tenant.id,
            Order.status == OrderStatus.COMPLETED,
            Order.date_created >= start_date,
            Order.date_created <= end_date
        ).group_by(
            OrderItem.productID,
            OrderItem.productName
        ).order_by(
            func.sum(OrderItem.quantity).desc()
        ).limit(10)
        
        results = query.all()
        
        top_products = [
            {
                "product_id": str(pid),
                "product_name": name,
                "quantity_sold": int(qty),
                "revenue": float(rev or 0)
            }
            for pid, name, qty, rev in results
        ]
            
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "top_products": top_products,
                    "date_range": {
                        "start": start_date.isoformat(),
                        "end": end_date.isoformat()
                    }
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Products report error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_reports_bp.route("/cashiers", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
def get_cashiers_report():
    """Get cashier performance (number of sales, total amounts)."""
    try:
        tenant = g.current_tenant
        start_date, end_date = _get_date_range()
        
        query = db.session.query(
            StaffUser.first_name,
            StaffUser.last_name,
            func.count(POSTransaction.id).label("transactions_count"),
            func.sum(POSTransaction.amount_tendered - POSTransaction.change_given).label("total_sales")
        ).join(
            POSTransaction, POSTransaction.cashier_id == StaffUser.id
        ).filter(
            StaffUser.tenant_id == tenant.id,
            POSTransaction.date_created >= start_date,
            POSTransaction.date_created <= end_date
        ).group_by(
            StaffUser.id,
            StaffUser.first_name,
            StaffUser.last_name
        )
        
        results = query.all()
        
        cashiers = [
            {
                "name": f"{fname} {lname}",
                "transactions_count": int(count),
                "total_sales": float(sales or 0)
            }
            for fname, lname, count, sales in results
        ]
            
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "cashier_performance": cashiers,
                    "date_range": {
                        "start": start_date.isoformat(),
                        "end": end_date.isoformat()
                    }
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Cashiers report error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_reports_bp.route("/end-of-day", methods=["GET"])
@staff_required(roles=ALLOWED_ROLES)
def get_eod_report():
    """Get end-of-day summary for a specific date."""
    try:
        tenant = g.current_tenant
        date_str = request.args.get("date")
        
        if date_str:
            try:
                target_date = datetime.fromisoformat(date_str).date()
            except ValueError:
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid date format", "code": 400}}), 400
        else:
            target_date = datetime.utcnow().date()
            
        start_of_day = datetime.combine(target_date, datetime.min.time())
        end_of_day = start_of_day + timedelta(days=1)
        
        # 1. Total POS Sales
        pos_sales = db.session.query(
            func.count(POSTransaction.id),
            func.sum(POSTransaction.amount_tendered - POSTransaction.change_given)
        ).filter(
            POSTransaction.tenant_id == tenant.id,
            POSTransaction.date_created >= start_of_day,
            POSTransaction.date_created < end_of_day
        ).first()
        
        pos_count = pos_sales[0] or 0
        pos_total = float(pos_sales[1] or 0)
        
        # 2. Total E-commerce Sales (Online Orders Completed)
        ecom_sales = db.session.query(
            func.count(Order.id),
            func.sum(Order.totalAmount)
        ).filter(
            Order.tenant_id == tenant.id,
            Order.channel == OrderChannel.STOREFRONT,
            Order.status == OrderStatus.COMPLETED,
            Order.date_created >= start_of_day,
            Order.date_created < end_of_day
        ).first()
        
        ecom_count = ecom_sales[0] or 0
        ecom_total = float(ecom_sales[1] or 0)
        
        # 3. Shifts summary
        shifts = db.session.query(
            Shift.status,
            func.sum(Shift.variance).label("total_variance")
        ).filter(
            Shift.tenant_id == tenant.id,
            Shift.opened_at >= start_of_day,
            Shift.opened_at < end_of_day
        ).group_by(Shift.status).all()
        
        shifts_summary = {
            "open_shifts": 0,
            "closed_shifts": 0,
            "total_variance": 0.0
        }
        
        for status, variance in shifts:
            if status == ShiftStatus.OPEN:
                shifts_summary["open_shifts"] += 1
            elif status == ShiftStatus.CLOSED:
                shifts_summary["closed_shifts"] += 1
                if variance is not None:
                    shifts_summary["total_variance"] += float(variance)
            
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "date": target_date.isoformat(),
                    "summary": {
                        "pos": {
                            "transactions": pos_count,
                            "sales": pos_total
                        },
                        "ecommerce": {
                            "transactions": ecom_count,
                            "sales": ecom_total
                        },
                        "total_sales": pos_total + ecom_total,
                        "shifts": shifts_summary
                    }
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"EOD report error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
