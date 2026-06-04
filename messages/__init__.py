"""
Campuzon Messages Module
Centralized response messages for consistent API responses
"""
from .responses import (
    success_response,
    error_response,
    validation_error,
    not_found_error,
    unauthorized_error,
    forbidden_error,
    conflict_error,
    server_error,
    paginated_response,
    SuccessMessages,
    ErrorMessages
)
from .errors.In.in_errors import errorHandlers, DefaultErrors, CustomErrors

__all__ = [
    # Response helpers
    "success_response",
    "error_response",
    "validation_error",
    "not_found_error",
    "unauthorized_error",
    "forbidden_error",
    "conflict_error",
    "server_error",
    "paginated_response",
    # Message classes
    "SuccessMessages",
    "ErrorMessages",
    # Error handlers
    "errorHandlers",
    "DefaultErrors",
    "CustomErrors"
]
