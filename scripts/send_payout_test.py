"""One-off script to send a test payout email synchronously"""
import sys
import os
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
logging.basicConfig(level=logging.DEBUG, stream=sys.stdout)

from app import create_app
from helpers.custom.email_service import EmailService, SENDER_PAYOUTS, mail
from flask import current_app
from flask_mail import Message

app = create_app()
with app.app_context():
    try:
        sender = EmailService._get_sender(SENDER_PAYOUTS)
        reply_to = current_app.config.get("MAIL_REPLY_TO", "support@campuzon.me")
        amount = 150.00
        reference = "PAY-TEST-20260307-001"
        store_name = "Jane Catley"
        email = "janecatley0@gmail.com"

        subject = f"Payout Processed — GHS {amount:.2f}"
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
            <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus &bull; Your Business &bull; Your Zone</p>
            </div>
            <div style="padding: 40px 30px; line-height: 1.6;">
                <h2 style="color: #2c3e50; margin-top: 0;">Payout Processed!</h2>
                <p style="color: #4a4a4a; font-size: 16px;">
                    Hello {store_name}, your payout has been processed successfully.
                </p>
                <div style="background-color: #f8f9fa; border-radius: 6px; padding: 20px; margin: 25px 0; text-align: center;">
                    <p style="margin: 0 0 5px; color: #7f8c8d; font-size: 13px; text-transform: uppercase; letter-spacing: 1px;">Amount Paid</p>
                    <p style="margin: 0 0 15px; font-size: 32px; font-weight: bold; color: #27ae60;">GHS {amount:.2f}</p>
                    <p style="margin: 0; color: #95a5a6; font-size: 13px;">Reference: {reference}</p>
                </div>
                <p style="color: #4a4a4a; font-size: 14px;">
                    The funds should reflect in your account within 24 hours. If you have any questions about this payout, please contact us.
                </p>
            </div>
            <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 0 0 5px;">The Campuzon Team</p>
                <p style="color: #bdc3c7; font-size: 11px;">www.campuzon.me | support@campuzon.me</p>
            </div>
        </div>
        """
        body = f"Hello {store_name}, your payout of GHS {amount:.2f} (Ref: {reference}) has been processed successfully."

        msg = Message(
            subject=subject,
            recipients=[email],
            body=body,
            html=html_body,
            sender=sender,
            reply_to=reply_to
        )

        # Send SYNCHRONOUSLY so we see any SMTP errors
        mail.send(msg)
        print(f"\nSUCCESS: Payout email sent to {email}")

    except Exception as e:
        print(f"\nFAILED: {type(e).__name__}: {e}")
