"""This file only have the internal error of the app"""
from __future__ import annotations
from flask import jsonify

def DefaultErrors(message: str, *,status: str, code: int):
        return jsonify({"error": {"status": status, "message": message, "code":code}})
    

def errorHandlers(app):
    @app.errorhandler(400)
    def bad_request(err):
        return DefaultErrors("Bad request", status="BAD_REQUEST", code=400)
    
    @app.errorhandler(401)
    def unauthorized(err):
        return DefaultErrors("Unauthorized Acess", status="UNAUTHORIZED", code=401)
    
    @app.errorhandler(403)
    def forbidden(err):
        return DefaultErrors("Forbidden", status="FORBIDDEN", code=403)
    
    @app.errorhandler(404)
    def notFound(err):
        return DefaultErrors("Page Not Found", status="NOT_FOUND", code=404)
    
    @app.errorhandler(500)
    def serverError(err):
        return DefaultErrors("Internal Server Error", status="SERVER_ERROR", code=500)
    
    

def CustomErrors(message:str, status:str, code:int):
    if code in [400, 401, 403, 404, 500]:
        DefaultErrors(message, status=status, code=code)
    if code in [901, 902, 903, 904, 905, 906, 907, 909]:
        if code == 901:
            message = "Sorry, Account privilages not assigned to you"
            status = "NOT_ACCOUNTANT"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 902:
            message = "Sorry, User Management privilages not assigned to you"
            status = "NOT_USER_MANAGER"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 903:
            message = "Sorry, Store Management privilages not assigned to you"
            status = "NOT_STORE_MANAGER"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 904:
            message = "Sorry, Forensic Management privilages not assigned to you"
            status = "NOT_FORENSIC_MANAGER"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 905:
            message = "Sorry, System Management privilages not assigned to you"
            status = "NOT_SYSTEM_MANAGER"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 906:
            message = "Sorry, Product Management privilages not assigned to you"
            status = "NOT_PRODUCT_MANAGER"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 909:
            message = "Sorry, Super Admin privilages not assigned to you"
            status = "NOT_SUPER_ADMIN"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})


def custom_errorhandler(app):
    @app.errorhandle()
    def error(code):
        CustomErrors(message="message", status="status", code=code)