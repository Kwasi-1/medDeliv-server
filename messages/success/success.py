from flask_login import current_user
from flask import jsonify


def orderMessage(orderID, code):
    name = current_user.displayName
    message = f"Order successfully processed, {name}, your product would be delivered soon!"
    status = "ORDER_CONFIRMED"
    return jsonify({
        "success":{
            "message":message,
            "status":status,
            "code":code,
            "orderID": orderID
        }
    })

def UserSuccessMessage(code:int):
    if code in [211, 212, 213, 214, 215]:
        if code == 211:
            name = current_user.displayName
            message = f"Account created successfully, {name}, your current discount of 10 percent is waiting... Start shopping now!"
            userID = current_user.id
            status = "ACCOUNT_CREATED"
            return jsonify({
                "success":{
                    "message": message,
                    "status": status,
                    "code": code,
                    "user id": userID
                }
            })
        if code == 212: