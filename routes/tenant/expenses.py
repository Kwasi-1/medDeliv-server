"""
routes/tenant/expenses.py
Expense tracking and petty cash management.
Auth: staff_required(roles=['owner', 'manager', 'cashier'])
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
from datetime import datetime
from sqlalchemy import func
import logging

from helpers.extensions.database import db, paginate_query
from helpers.custom.utils import validate_uuid, get_pagination_from_request
from security.auth import staff_required

from models.inventory import Expense, ExpenseCategory

logger = logging.getLogger(__name__)

tenant_expenses_bp = Blueprint("tenant_expenses", __name__, url_prefix="/api/v1/tenant/expenses")

# All staff can log expenses, but only managers/owners can void or view all summaries
ALLOWED_ROLES = ["owner", "manager", "cashier"]


@tenant_expenses_bp.route("", methods=["GET"])
@staff_required(roles=["owner", "manager"])
def get_expenses():
    """Get all expenses (paginated, filterable)."""
    try:
        tenant = g.current_tenant
        pagination = get_pagination_from_request()
        
        query = Expense.query.filter_by(tenant_id=tenant.id)
        
        category = request.args.get('category')
        if category:
            try:
                cat_enum = ExpenseCategory(category)
                query = query.filter(Expense.category == cat_enum)
            except ValueError:
                pass
                
        # Date filtering
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        if start_date:
            try:
                query = query.filter(Expense.date_incurred >= datetime.fromisoformat(start_date))
            except ValueError:
                pass
        if end_date:
            try:
                query = query.filter(Expense.date_incurred <= datetime.fromisoformat(end_date))
            except ValueError:
                pass
                
        query = query.order_by(Expense.date_incurred.desc())
        result = paginate_query(query, pagination.page, pagination.per_page)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "expenses": [e.to_dict() for e in result["items"]],
                    "pagination": result["pagination"]
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Get expenses error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_expenses_bp.route("", methods=["POST"])
@staff_required(roles=ALLOWED_ROLES)
def log_expense():
    """Log a new expense."""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        category_str = data.get("category")
        try:
            category = ExpenseCategory(category_str)
        except ValueError:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": f"Invalid category. Must be one of {[c.value for c in ExpenseCategory]}", "code": 400}}), 400
            
        amount = data.get("amount")
        if amount is None or float(amount) <= 0:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Valid positive amount is required", "code": 400}}), 400
            
        description = data.get("description", "").strip()
        if not description:
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Description is required", "code": 400}}), 400
            
        date_incurred_str = data.get("date_incurred")
        if date_incurred_str:
            try:
                date_incurred = datetime.fromisoformat(date_incurred_str.replace("Z", "+00:00"))
            except ValueError:
                return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid date_incurred format", "code": 400}}), 400
        else:
            date_incurred = datetime.utcnow()
            
        expense = Expense(
            tenant_id=tenant.id,
            category=category,
            description=description,
            amount=float(amount),
            date_incurred=date_incurred,
            receipt_url=data.get("receipt_url"),
            recorded_by=staff.id,
            is_voided=False
        )
        
        db.session.add(expense)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Expense logged successfully",
                "code": 201,
                "data": {"expense": expense.to_dict()}
            }
        }), 201

    except Exception as e:
        logger.error(f"Log expense error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_expenses_bp.route("/summary", methods=["GET"])
@staff_required(roles=["owner", "manager"])
def get_expenses_summary():
    """Get expense summary grouped by category."""
    try:
        tenant = g.current_tenant
        
        query = db.session.query(
            Expense.category,
            func.sum(Expense.amount).label("total_amount")
        ).filter(
            Expense.tenant_id == tenant.id,
            Expense.is_voided == False
        )
        
        # Optional date filtering
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        
        if start_date:
            try:
                query = query.filter(Expense.date_incurred >= datetime.fromisoformat(start_date))
            except ValueError:
                pass
        if end_date:
            try:
                query = query.filter(Expense.date_incurred <= datetime.fromisoformat(end_date))
            except ValueError:
                pass
                
        results = query.group_by(Expense.category).all()
        
        summary = {}
        total = 0.0
        
        for category, amount in results:
            cat_value = category.value
            val = float(amount or 0)
            summary[cat_value] = val
            total += val
            
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "summary": summary,
                    "total": total
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Expenses summary error: {e}")
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500


@tenant_expenses_bp.route("/<expense_id>/void", methods=["PUT"])
@staff_required(roles=["owner", "manager"])
def void_expense(expense_id: str):
    """Void an expense entry."""
    try:
        tenant = g.current_tenant
        
        if not validate_uuid(expense_id):
            return jsonify({"error": {"status": "VALIDATION_ERROR", "message": "Invalid expense ID", "code": 400}}), 400
            
        expense = Expense.query.filter_by(id=expense_id, tenant_id=tenant.id).first()
        if not expense:
            return jsonify({"error": {"status": "NOT_FOUND", "message": "Expense not found", "code": 404}}), 404
            
        expense.is_voided = True
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Expense voided successfully",
                "code": 200,
                "data": {"expense": expense.to_dict()}
            }
        }), 200

    except Exception as e:
        logger.error(f"Void expense error: {e}")
        db.session.rollback()
        return jsonify({"error": {"status": "SERVER_ERROR", "message": "An error occurred", "code": 500}}), 500
