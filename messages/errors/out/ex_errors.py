"""
This File contains the User and Store Error Messages
"""
from flask import jsonify

# USER ERROR MESSAGES

def UserCustomErrors(code:int):
    if code in [701, 702, 703, 704, 705]:
        if code == 701:
            message = "Sorry, please verify your account to access this page"
            status = "NOT_VERIFIED"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 702:
            message = "Sorry, please prvide a valid email address"
            status = "NOT_VALID_EMAIL"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 703:
            message = "Sorry, please provide a valid phone nunmber"
            status = "NOT_VALID_PHONE"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 704:
            message = "Sorry, could not process your request"
            status = "PROCESS_ERROR"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 705:
            message = "Sorry, incorrect password"
            status = "INCORRECT_PASSWORD"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        
# STORE CUSTOM ERROR MESSAGES
def StoreCustomErrors(code:int):
    if code in [801, 802, 803, 804, 805]:
        if code == 801:
            message = "incorrect password"
            status = "INCORRECT_PASSWORD"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 802:
            message = "Sorry, image failed to upload"
            status = "UPLOAD_FAILED"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 803:
            message = "Sorry, you are not a store owner"
            status = "NOT_OWNER" 
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 804:
            message = "Sorry, could not process your request"
            status = "INVALID_REQUEST"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        if code == 805:
            message = "Sorry, please verify your account to access this page"
            status = "NOT_VERIFIED"
            code = code
            return jsonify({"error": {"status": status, "code": code, "message": message}})
        
        
def custom_errorhandler(app):
    @app.errorhandle()
    def error(code):
        if code in [701, 702, 703, 704, 705]:
            UserCustomErrors(code=code)
        if code in [801, 802, 803, 804, 805]:
            StoreCustomErrors(code=code)
        
        
