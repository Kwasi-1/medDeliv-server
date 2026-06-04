"""
Campuzon Response Helpers
Standardized API response formatting
"""
from flask import jsonify
from typing import Any, Optional


def success_response(
    data: Any = None,
    message: str = "Success",
    code: int = 200,
    status: str = "OK"
):
    """
    Generate a standardized success response
    
    Args:
        data: The response data
        message: Success message
        code: HTTP status code
        status: Status string
    
    Returns:
        tuple: (response, status_code)
    """
    response = {
        "success": {
            "status": status,
            "code": code,
            "message": message
        }
    }
    if data is not None:
        response["success"]["data"] = data
    
    return jsonify(response), code


def error_response(
    message: str,
    code: int = 400,
    status: str = "ERROR",
    details: Optional[dict] = None
):
    """
    Generate a standardized error response
    
    Args:
        message: Error message
        code: HTTP status code
        status: Status string
        details: Additional error details
    
    Returns:
        tuple: (response, status_code)
    """
    response = {
        "error": {
            "status": status,
            "code": code,
            "message": message
        }
    }
    if details:
        response["error"]["details"] = details
    
    return jsonify(response), code


def validation_error(message: str, field: str = None):
    """Validation error response (400)"""
    details = {"field": field} if field else None
    return error_response(
        message=message,
        code=400,
        status="VALIDATION_ERROR",
        details=details
    )


def not_found_error(resource: str = "Resource"):
    """Resource not found error (404)"""
    return error_response(
        message=f"{resource} not found",
        code=404,
        status="NOT_FOUND"
    )


def unauthorized_error(message: str = "Authentication required"):
    """Unauthorized error (401)"""
    return error_response(
        message=message,
        code=401,
        status="UNAUTHORIZED"
    )


def forbidden_error(message: str = "Access denied"):
    """Forbidden error (403)"""
    return error_response(
        message=message,
        code=403,
        status="FORBIDDEN"
    )


def conflict_error(message: str):
    """Conflict error (409)"""
    return error_response(
        message=message,
        code=409,
        status="CONFLICT"
    )


def server_error(message: str = "An internal error occurred"):
    """Server error (500)"""
    return error_response(
        message=message,
        code=500,
        status="SERVER_ERROR"
    )


# ============================================
# Specific Success Messages
# ============================================

class SuccessMessages:
    """Pre-defined success messages"""
    
    @staticmethod
    def account_created(user_data: dict):
        return success_response(
            data=user_data,
            message="Account created successfully",
            code=201,
            status="CREATED"
        )
    
    @staticmethod
    def login_success(user_data: dict, access_token: str, refresh_token: str):
        return success_response(
            data={
                "user": user_data,
                "accessToken": access_token,
                "refreshToken": refresh_token
            },
            message="Login successful",
            code=200
        )
    
    @staticmethod
    def order_placed(order_data: dict):
        return success_response(
            data=order_data,
            message="Order placed successfully",
            code=201,
            status="CREATED"
        )
    
    @staticmethod
    def order_confirmed(order_id: str):
        return success_response(
            data={"orderID": order_id},
            message="Order confirmed successfully",
            code=200
        )
    
    @staticmethod
    def payment_initiated(payment_data: dict):
        return success_response(
            data=payment_data,
            message="Payment initiated",
            code=200
        )
    
    @staticmethod
    def payment_verified(order_data: dict):
        return success_response(
            data=order_data,
            message="Payment verified successfully",
            code=200
        )
    
    @staticmethod
    def escrow_released(escrow_data: dict):
        return success_response(
            data=escrow_data,
            message="Funds released to seller",
            code=200
        )
    
    @staticmethod
    def dispute_filed(dispute_data: dict):
        return success_response(
            data=dispute_data,
            message="Dispute filed successfully",
            code=201,
            status="CREATED"
        )
    
    @staticmethod
    def dispute_resolved(dispute_data: dict, resolution: str):
        return success_response(
            data=dispute_data,
            message=f"Dispute resolved: {resolution}",
            code=200
        )
    
    @staticmethod
    def store_created(store_data: dict):
        return success_response(
            data=store_data,
            message="Store created successfully. Pending approval.",
            code=201,
            status="CREATED"
        )
    
    @staticmethod
    def store_approved(store_data: dict):
        return success_response(
            data=store_data,
            message="Store approved successfully",
            code=200
        )
    
    @staticmethod
    def product_created(product_data: dict):
        return success_response(
            data=product_data,
            message="Product created successfully",
            code=201,
            status="CREATED"
        )
    
    @staticmethod
    def product_updated(product_data: dict):
        return success_response(
            data=product_data,
            message="Product updated successfully",
            code=200
        )
    
    @staticmethod
    def payout_requested(payout_data: dict):
        return success_response(
            data=payout_data,
            message="Payout requested successfully",
            code=200
        )
    
    @staticmethod
    def subscription_updated(subscription_data: dict):
        return success_response(
            data=subscription_data,
            message="Subscription updated successfully",
            code=200
        )


# ============================================
# Specific Error Messages
# ============================================

class ErrorMessages:
    """Pre-defined error messages"""
    
    @staticmethod
    def invalid_credentials():
        return unauthorized_error("Invalid email or password")
    
    @staticmethod
    def account_suspended():
        return forbidden_error("Account is suspended. Please contact support.")
    
    @staticmethod
    def account_deactivated():
        return forbidden_error("Account is deactivated")
    
    @staticmethod
    def email_exists():
        return conflict_error("User with this email already exists")
    
    @staticmethod
    def phone_exists():
        return conflict_error("User with this phone number already exists")
    
    @staticmethod
    def store_name_exists():
        return conflict_error("Store with this name already exists")
    
    @staticmethod
    def insufficient_stock(available: int):
        return error_response(
            message=f"Insufficient stock. Only {available} available.",
            code=400,
            status="INSUFFICIENT_STOCK"
        )
    
    @staticmethod
    def order_not_cancellable():
        return error_response(
            message="Order cannot be cancelled at this stage",
            code=400,
            status="ORDER_NOT_CANCELLABLE"
        )
    
    @staticmethod
    def escrow_not_releasable():
        return error_response(
            message="Escrow cannot be released yet",
            code=400,
            status="ESCROW_NOT_RELEASABLE"
        )
    
    @staticmethod
    def dispute_window_closed():
        return error_response(
            message="Dispute window has closed",
            code=400,
            status="DISPUTE_WINDOW_CLOSED"
        )
    
    @staticmethod
    def payment_failed(reason: str = "Payment processing failed"):
        return error_response(
            message=reason,
            code=400,
            status="PAYMENT_FAILED"
        )
    
    @staticmethod
    def rate_limited(retry_after: int):
        return error_response(
            message=f"Too many requests. Try again in {retry_after} seconds.",
            code=429,
            status="RATE_LIMITED"
        )
    
    @staticmethod
    def admin_required():
        return forbidden_error("Admin access required")
    
    @staticmethod
    def store_owner_required():
        return forbidden_error("Store owner access required")
    
    @staticmethod
    def super_admin_required():
        return forbidden_error("Super admin access required")
    
    # Escrow and Payments
    @staticmethod
    def escrow_held(release_date: str):
        return error_response(
            message=f"Funds are held in escrow until {release_date}",
            code=400,
            status="ESCROW_HELD"
        )
    
    @staticmethod
    def payout_setup_required():
        return error_response(
            message="Please setup your payout details to receive payments",
            code=400,
            status="PAYOUT_SETUP_REQUIRED"
        )
    
    # Hall validation
    @staticmethod
    def invalid_hall():
        return error_response(
            message="Selected hall does not belong to your institution",
            code=400,
            status="INVALID_HALL"
        )
    
    # OAuth errors
    @staticmethod
    def oauth_token_invalid():
        return error_response(
            message="Invalid OAuth token",
            code=401,
            status="OAUTH_TOKEN_INVALID"
        )
    
    @staticmethod
    def oauth_email_exists():
        return conflict_error("An account with this email already exists. Please login with your password.")
    
    # Chat
    @staticmethod
    def chat_not_found():
        return not_found_error("Chat session")
    
    @staticmethod
    def cannot_chat_own_product():
        return error_response(
            message="You cannot start a chat for your own product",
            code=400,
            status="CANNOT_CHAT_OWN_PRODUCT"
        )
    
    # Reviews
    @staticmethod
    def already_reviewed():
        return conflict_error("You have already reviewed this product")
    
    @staticmethod
    def purchase_required_for_review():
        return error_response(
            message="You must purchase this product before leaving a review",
            code=403,
            status="PURCHASE_REQUIRED"
        )


def paginated_response(
    items: list,
    total: int,
    page: int,
    per_page: int,
    item_key: str = "items"
):
    """
    Generate a paginated response
    
    Args:
        items: List of items for current page
        total: Total number of items
        page: Current page number
        per_page: Items per page
        item_key: Key name for items in response
    
    Returns:
        tuple: (response, status_code)
    """
    total_pages = (total + per_page - 1) // per_page if per_page > 0 else 0
    
    return success_response(
        data={
            item_key: items,
            "pagination": {
                "total": total,
                "page": page,
                "perPage": per_page,
                "totalPages": total_pages,
                "hasNext": page < total_pages,
                "hasPrev": page > 1
            }
        }
    )
