"""
Email Service
Email sending functionality with templates and async support
"""
from __future__ import annotations
from flask import current_app
from flask_mail import Mail, Message
import logging
import threading
from typing import List, Optional

logger = logging.getLogger(__name__)

mail = Mail()

# Sender category constants
SENDER_ONBOARDING = "onboarding"  # account-related emails
SENDER_ORDERS = "orders"          # transaction / order emails
SENDER_SUPPORT = "support"        # dispute / support emails
SENDER_PAYOUTS = "payouts"        # payout / disbursement emails


def init_mail(app):
    """Initialize Flask-Mail with app"""
    mail.init_app(app)
    logger.info("Flask-Mail initialized successfully")
    return mail


def _send_async_email(app, msg):
    """Send email in a background thread with app context"""
    with app.app_context():
        try:
            mail.send(msg)
            logger.info(f"Email sent successfully to {msg.recipients}")
        except Exception as e:
            logger.error(f"Failed to send async email: {e}")


class EmailService:
    """Email service for sending various types of emails"""
    
    @staticmethod
    def _get_sender(category: Optional[str] = None):
        """
            Resolve the sender as 'Display Name <email>' string for a given category.
            
        """
        mapping = {
            SENDER_ONBOARDING: (
                "Campuzon Onboarding",
                current_app.config.get("MAIL_SENDER_ONBOARDING", "onboardingteam@campuzon.me"),
            ),
            SENDER_ORDERS: (
                "Campuzon Orders",
                current_app.config.get("MAIL_SENDER_ORDERS", "orders@campuzon.me"),
            ),
            SENDER_SUPPORT: (
                "Campuzon Support",
                current_app.config.get("MAIL_SENDER_SUPPORT", "support@campuzon.me"),
            ),
            SENDER_PAYOUTS: (
                "Campuzon Payouts",
                current_app.config.get("MAIL_DEFAULT_SENDER", "notifications@campuzon.me"),
            ),
        }
        if category is None:
            default_email = current_app.config.get("MAIL_DEFAULT_SENDER", "notifications@campuzon.me")
            return f"Campuzon <{default_email}>"
        result = mapping.get(category)
        if result:
            display_name, email = result
            return f"{display_name} <{email}>"
        default_email = current_app.config.get("MAIL_DEFAULT_SENDER", "notifications@campuzon.me")
        return f"Campuzon <{default_email}>"
    
    @staticmethod
    def send_email(
        to: List[str],
        subject: str,
        body: str,
        html_body: Optional[str] = None,
        sender: Optional[str] = None,
        async_send: bool = True,
        sender_category: Optional[str] = None,
        reply_to: Optional[str] = None
    ) -> bool:
        """Send an email (async by default to avoid blocking requests)"""
        try:
            # Check if mail is configured
            if not current_app.config.get("MAIL_USERNAME"):
                logger.warning("Email not configured - MAIL_USERNAME is missing")
                return False
            
            resolved_sender = sender or EmailService._get_sender(sender_category)
            
            msg = Message(
                subject=subject,
                recipients=to,
                body=body,
                html=html_body,
                sender=resolved_sender,
                reply_to=reply_to
            )
            
            if async_send:
                # Send in background thread to avoid blocking the request
                app = current_app._get_current_object()  # type: ignore[attr-defined]
                thread = threading.Thread(target=_send_async_email, args=(app, msg))
                thread.daemon = True
                thread.start()
                logger.info(f"Email queued for async delivery to {to}")
            else:
                # Send synchronously (blocks until complete)
                mail.send(msg)
                logger.info(f"Email sent synchronously to {to}")
            
            return True
        except Exception as e:
            logger.error(f"Failed to send email: {e}")
            return False
    
    @staticmethod
    def send_verification_email(email: str, name: str, verification_link: str, is_beta: bool, is_seller: bool = False) -> bool:
        """Send email verification — priority: Beta > Seller > Buyer"""
        
        if is_beta:
            # ── BETA PIONEER VARIANT ──
            subject = "Welcome to the Zone: Verify your Campuzon Beta Access"
            body = f"""
    Hello {name},

    CAMPUZON
    Your Campus • Your Business • Your Zone

    You're a Pioneer! Welcome to the Campuzon Beta Testing program.

    We're building the ultimate ecosystem for student entrepreneurs at UG, UPSA, and across Ghana. As a beta tester, your feedback is the fuel that helps us build the perfect "Zone."

    Before you start exploring and testing, please verify your email:

    VERIFY & START TESTING:
    {verification_link}

    (Note: This link will expire in 24 hours.)

    Your mission as a Beta Pioneer:
    1. Verify your account (takes 5 seconds)
    2. Explore the platform — try to find bugs or things we can improve
    3. Set up a test store or chat with other vendors
    4. Tell us what you think!
    5. In cyber security? Good find the vulnerabilites.

    Found something weird? Reply to this email or hit the feedback button in the app.

    Welcome to the future of campus commerce.

    Best regards,

    Davisone & The Campuzon Team
    www.campuzon.me | onboarding@campuzon.me
            """
            html_body = f"""
            <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
                <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                    <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                    <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
                </div>

                <div style="padding: 40px 30px; line-height: 1.6;">
                    <div style="display: inline-block; background-color: #e8f4fd; color: #2980b9; padding: 4px 12px; border-radius: 20px; font-size: 12px; font-weight: bold; margin-bottom: 15px;">
                        BETA PIONEER ACCESS
                    </div>
                    <h2 style="color: #2c3e50; margin-top: 0;">Welcome to the Zone, {name}!</h2>
                    <p style="color: #4a4a4a; font-size: 16px;">
                        You're a Pioneer! Welcome to the Campuzon Beta Testing program. 
                        You’re officially one of the first students at <strong>UG</strong> and <strong>UPSA</strong> to join Campuzon.
                        We're building the ultimate ecosystem for student entrepreneurs at UG, UPSA, and across Ghana. As a beta tester, your feedback is the fuel that helps us build the perfect "Zone."
                    </p>

                    <div style="text-align: center; margin: 40px 0;">
                        <a href="{verification_link}"
                        style="background-color: #d35400; color: #ffffff; padding: 15px 35px;
                                text-decoration: none; border-radius: 6px; display: inline-block;
                                font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                            Verify & Start Testing
                        </a>
                    </div>

                    <div style="background-color: #f8f9fa; border-radius: 6px; padding: 20px 25px; margin: 25px 0;">
                        <p style="color: #2c3e50; font-weight: bold; margin: 0 0 12px; font-size: 15px;">Your Mission as a Beta Pioneer:</p>
                        <table style="width: 100%; font-size: 14px; color: #4a4a4a;">
                            <tr><td style="padding: 6px 0; vertical-align: top; width: 24px;"></td><td style="padding: 6px 0;"><strong>1. Verifiy Account & Explore:</strong> Verify your account, explore the platform — try to find bugs or things we can improve.</td></tr>
                            <tr><td style="padding: 6px 0; vertical-align: top;"></td><td style="padding: 6px 0;"><strong>2. Test & Break:</strong> Set up a test store or chat with other vendors. Break something and report to us</td></tr>
                            <tr><td style="padding: 6px 0; vertical-align: top;"></td><td style="padding: 6px 0;"><strong>3. In Cyber?:</strong> Great, find major vulnerabilities. From SQL injection to DDoS</td></tr>
                            <tr><td style="padding: 6px 0; vertical-align: top;"></td><td style="padding: 6px 0;"><strong>4. Feedback:</strong> Tell us what's broken or what you love.</td></tr>
                            <tr><td style="padding: 6px 0; vertical-align: top;"></td><td style="padding: 6px 0;"><strong>5. Reward:</strong> All active pioneer testers would be rewarded at the end of the testing program</td></tr>
                            <tr><td style="padding: 6px 0; vertical-align: top;"></td><td style="padding: 6px 0;"><strong>6. Official Invitation:</strong> At the grand launch of Campuzon, you would receive an invitation from the managing director himself</td></tr>
                        </table>
                    </div>

                    <p style="color: #7f8c8d; font-size: 13px; text-align: center;">
                        This pioneer link is valid for 24 hours. <br>
                        Button not working? Copy and paste this: <br>
                        <span style="color: #3498db;">{verification_link}</span>
                    </p>
                </div>

                <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                    <p style="color: #95a5a6; font-size: 12px; margin: 0;">
                        Found something? Great, send us an official email.
                        Help us build the ultimate campus hustle zone.
                    </p>
                    <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 15px 0 5px;">
                        Davisone & The Campuzon Team 
                    </p>
                    <p style="color: #bdc3c7; font-size: 11px;">
                        www.campuzon.me | onboarding@campuzon.me
                    </p>
                </div>
            </div>
            """

        elif is_seller:
            # ── SELLER VARIANT ──
            subject = "Action Required: Verify your Campuzon Seller account"
            body = f"""
    Hello {name},

    CAMPUZON
    Your Campus • Your Business • Your Zone

    Welcome aboard — you're one step away from launching your store on Campuzon!

    We connect campus entrepreneurs like you directly with thousands of students at your university. Before you can start listing products, please verify your email address:

    VERIFY MY ACCOUNT:
    {verification_link}

    (Note: This link will expire in 24 hours.)

    What happens next:
    1. Verify your email (takes 5 seconds)
    2. Set up your store and add your first products
    3. Start receiving orders from students on campus

    Why verify? Verification keeps every transaction in your "Zone" safe and ensures buyers trust your store from day one.

    If you didn't create an account with Campuzon, please ignore this email.

    Best regards,

    The Campuzon Team
    www.campuzon.me | support@campuzon.me
            """
            html_body = f"""
            <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
                <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                    <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                    <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
                </div>

                <div style="padding: 40px 30px; line-height: 1.6;">
                    <h2 style="color: #2c3e50; margin-top: 0;">Welcome aboard, {name}!</h2>
                    <p style="color: #4a4a4a; font-size: 16px;">
                        You're one step away from launching your store on Campuzon. We connect campus
                        entrepreneurs like you directly with thousands of students at your university.
                    </p>
                    <p style="color: #4a4a4a; font-size: 16px;">
                        Before you can start listing products, please verify your email address.
                    </p>

                    <div style="text-align: center; margin: 40px 0;">
                        <a href="{verification_link}"
                        style="background-color: #27ae60; color: #ffffff; padding: 15px 35px;
                                text-decoration: none; border-radius: 6px; display: inline-block;
                                font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                            Verify My Account
                        </a>
                    </div>

                    <div style="background-color: #f8f9fa; border-radius: 6px; padding: 20px 25px; margin: 25px 0;">
                        <p style="color: #2c3e50; font-weight: bold; margin: 0 0 12px; font-size: 15px;">What happens next:</p>
                        <table style="width: 100%; font-size: 14px; color: #4a4a4a;">
                            <tr><td style="padding: 6px 0; vertical-align: top; width: 24px;">1.</td><td style="padding: 6px 0;">Verify your email (takes 5 seconds)</td></tr>
                            <tr><td style="padding: 6px 0; vertical-align: top;">2.</td><td style="padding: 6px 0;">Set up your store and add your first products</td></tr>
                            <tr><td style="padding: 6px 0; vertical-align: top;">3.</td><td style="padding: 6px 0;">Start receiving orders from students on campus</td></tr>
                        </table>
                    </div>

                    <p style="color: #7f8c8d; font-size: 13px; text-align: center;">
                        This link is valid for 24 hours. <br>
                        If the button doesn't work, copy and paste this link: <br>
                        <span style="color: #3498db;">{verification_link}</span>
                    </p>
                </div>

                <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                    <p style="color: #95a5a6; font-size: 12px; margin: 0;">
                        If you did not create a Campuzon account, you can safely ignore this email.
                    </p>
                    <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 15px 0 5px;">
                        The Campuzon Team
                    </p>
                    <p style="color: #bdc3c7; font-size: 11px;">
                        www.campuzon.me | support@campuzon.me
                    </p>
                </div>
            </div>
            """

        else:
            # ── BUYER / GENERAL CUSTOMER VARIANT ──
            subject = "Welcome to Campuzon: Verify your account"
            body = f"""
    Hello {name},

    CAMPUZON
    Your Campus • Your Business • Your Zone

    Welcome to Campuzon — your one-stop marketplace built exclusively for your campus community!

    Before you can start shopping, please verify your email address to secure your account:

    VERIFY MY ACCOUNT:
    {verification_link}

    (Note: This link will expire in 24 hours.)

    Here's what you can do on Campuzon:
    • Browse and buy products from trusted sellers within your university
    • Enjoy secure payments with escrow protection on every order
    • Chat directly with sellers and track your orders in real time

    Did you know? You can also open your own store on Campuzon and start earning by selling to fellow students. It only takes a few minutes to get started!

    Why verify? Verification keeps every transaction in your "Zone" safe and restricted to your university community.

    If you didn't create an account with Campuzon, please ignore this email.

    Best regards,

    The Campuzon Team
    www.campuzon.me | support@campuzon.me
            """
            html_body = f"""
            <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
                <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                    <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                    <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
                </div>

                <div style="padding: 40px 30px; line-height: 1.6;">
                    <h2 style="color: #2c3e50; margin-top: 0;">Welcome to the community, {name}!</h2>
                    <p style="color: #4a4a4a; font-size: 16px;">
                        Thank you for joining Campuzon — your one-stop marketplace built exclusively for your
                        campus community. Before you can start shopping, please verify your email address.
                    </p>

                    <div style="text-align: center; margin: 40px 0;">
                        <a href="{verification_link}"
                        style="background-color: #27ae60; color: #ffffff; padding: 15px 35px;
                                text-decoration: none; border-radius: 6px; display: inline-block;
                                font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                            Verify My Account
                        </a>
                    </div>

                    <div style="background-color: #f8f9fa; border-radius: 6px; padding: 20px 25px; margin: 25px 0;">
                        <p style="color: #2c3e50; font-weight: bold; margin: 0 0 12px; font-size: 15px;">Here's what you can do:</p>
                        <ul style="margin: 0; padding-left: 20px; color: #4a4a4a; font-size: 14px;">
                            <li style="padding: 4px 0;">Browse and buy products from trusted sellers within your university</li>
                            <li style="padding: 4px 0;">Enjoy secure payments with escrow protection on every order</li>
                            <li style="padding: 4px 0;">Chat directly with sellers and track your orders in real time</li>
                        </ul>
                    </div>

                    <div style="background-color: #eafaf1; border-left: 4px solid #27ae60; padding: 15px 20px; margin: 25px 0; border-radius: 0 6px 6px 0;">
                        <p style="color: #2c3e50; font-size: 14px; margin: 0;">
                            <strong>Did you know?</strong> You can also open your own store on Campuzon and start
                            earning by selling to fellow students. It only takes a few minutes to get started!
                        </p>
                    </div>

                    <p style="color: #7f8c8d; font-size: 13px; text-align: center;">
                        This link is valid for 24 hours. <br>
                        If the button doesn't work, copy and paste this link: <br>
                        <span style="color: #3498db;">{verification_link}</span>
                    </p>
                </div>

                <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                    <p style="color: #95a5a6; font-size: 12px; margin: 0;">
                        If you did not create a Campuzon account, you can safely ignore this email.
                    </p>
                    <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 15px 0 5px;">
                        The Campuzon Team
                    </p>
                    <p style="color: #bdc3c7; font-size: 11px;">
                        www.campuzon.me | support@campuzon.me
                    </p>
                </div>
            </div>
            """

        return EmailService.send_email([email], subject, body, html_body, sender_category=SENDER_ONBOARDING)
    
    @staticmethod
    def send_otp_email(email: str, name: str, otp: str, purpose: str = "Account Verification") -> bool:
        """Send OTP verification email"""
        subject = f"{otp} is your Campuzon verification code"
        body = f"""
Hello {name},

    CAMPUZON
    Your Campus • Your Business • Your Zone

    Use the verification code below to complete {purpose}:

    CODE: {otp}

This code will expire in 15 minutes.

If you didn't request this code, please ignore this email.

Best regards,
    The Campuzon Team
    www.campuzon.me | support@campuzon.me
        """
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden; background-color: #ffffff;">
            <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
            </div>

            <div style="padding: 40px 30px; line-height: 1.6;">
                <div style="display: inline-block; background-color: #eafaf1; color: #27ae60; padding: 4px 12px; border-radius: 20px; font-size: 12px; font-weight: bold; margin-bottom: 15px;">
                    VERIFICATION CODE
                </div>
                <h2 style="color: #2c3e50; margin-top: 0;">Confirm your account</h2>
                <p style="color: #4a4a4a; font-size: 16px;">
                    Hello {name}, use the code below to complete <strong>{purpose}</strong>.
                </p>

                <div style="background-color: #f8f9fa; border-radius: 6px; padding: 24px; margin: 25px 0; text-align: center; border: 1px solid #eef0f2;">
                    <p style="margin: 0 0 10px; color: #7f8c8d; font-size: 13px; text-transform: uppercase; letter-spacing: 1px;">Your code</p>
                    <p style="margin: 0; font-size: 34px; font-weight: bold; letter-spacing: 6px; color: #27ae60;">{otp}</p>
                </div>

                <div style="background-color: #fef9e7; border-left: 4px solid #f39c12; padding: 15px 20px; margin: 25px 0; border-radius: 0 6px 6px 0;">
                    <p style="color: #7d6608; font-size: 14px; margin: 0; font-weight: bold;">
                        This code will expire in 15 minutes.
                    </p>
                </div>

                <p style="color: #7f8c8d; font-size: 13px; text-align: center; margin-bottom: 0;">
                    If you didn't request this code, you can safely ignore this email.
                </p>
            </div>

            <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 0 0 5px;">
                    The Campuzon Team
                </p>
                <p style="color: #bdc3c7; font-size: 11px; margin: 0;">
                    www.campuzon.me | support@campuzon.me
                </p>
            </div>
        </div>
        """
        return EmailService.send_email([email], subject, body, html_body, sender_category=SENDER_ONBOARDING)
    
    @staticmethod
    def send_email_change_verification(email: str, name: str, verification_link: str) -> bool:
        """Send email change verification"""
        subject = "Action Required: Verify Your New Email Address"
        body = f"""
Hello {name},

CAMPUZON
Your Campus • Your Business • Your Zone

We received a request to update the email address associated with your Campuzon account.

To complete this change, please verify your new email address by clicking the link below:

VERIFY NEW EMAIL:
{verification_link}

(Note: This link will expire in 24 hours.)

If you did not request this change, please ignore this email. Your current email address will remain unchanged.

Best regards,

The Campuzon Team
www.campuzon.me | support@campuzon.me
        """
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
            <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
            </div>

            <div style="padding: 40px 30px; line-height: 1.6;">
                <h2 style="color: #2c3e50; margin-top: 0;">Verify Your New Email Address</h2>
                <p style="color: #4a4a4a; font-size: 16px;">
                    Hello {name}, we received a request to update the email address on your Campuzon account.
                    Please confirm this change by clicking the button below.
                </p>

                <div style="text-align: center; margin: 40px 0;">
                    <a href="{verification_link}"
                       style="background-color: #3498db; color: #ffffff; padding: 15px 35px;
                              text-decoration: none; border-radius: 6px; display: inline-block;
                              font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                        Verify New Email
                    </a>
                </div>

                <p style="color: #7f8c8d; font-size: 13px; text-align: center;">
                    This link is valid for 24 hours. <br>
                    If the button doesn't work, copy and paste this link: <br>
                    <span style="color: #3498db;">{verification_link}</span>
                </p>
            </div>

            <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                <p style="color: #95a5a6; font-size: 12px; margin: 0;">
                    If you did not request this change, you can safely ignore this email.
                </p>
                <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 15px 0 5px;">
                    The Campuzon Team
                </p>
                <p style="color: #bdc3c7; font-size: 11px;">
                    www.campuzon.me | support@campuzon.me
                </p>
            </div>
        </div>
        """
        return EmailService.send_email([email], subject, body, html_body, sender_category=SENDER_ONBOARDING)
    
    
    @staticmethod
    def send_password_reset_email(email: str, name: str, reset_link: str) -> bool:
        """Send password reset email"""
        subject = "Password Reset Request — Campuzon"
        body = f"""
Hello {name},

CAMPUZON
Your Campus • Your Business • Your Zone

We received a request to reset the password for your Campuzon account.

To proceed, click the link below:

RESET MY PASSWORD:
{reset_link}

(Note: This link will expire in 1 hour for your security.)

If you did not request a password reset, no action is needed — your account remains secure. If you have concerns, please contact us at support@campuzon.me.

Best regards,

The Campuzon Team
www.campuzon.me | support@campuzon.me
        """
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
            <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
            </div>

            <div style="padding: 40px 30px; line-height: 1.6;">
                <h2 style="color: #2c3e50; margin-top: 0;">Password Reset Request</h2>
                <p style="color: #4a4a4a; font-size: 16px;">
                    Hello {name}, we received a request to reset the password for your Campuzon account.
                    Click the button below to create a new password.
                </p>

                <div style="text-align: center; margin: 40px 0;">
                    <a href="{reset_link}"
                       style="background-color: #e74c3c; color: #ffffff; padding: 15px 35px;
                              text-decoration: none; border-radius: 6px; display: inline-block;
                              font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                        Reset My Password
                    </a>
                </div>

                <p style="color: #7f8c8d; font-size: 13px; text-align: center;">
                    This link is valid for 1 hour. <br>
                    If the button doesn't work, copy and paste this link: <br>
                    <span style="color: #3498db;">{reset_link}</span>
                </p>
            </div>

            <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                <p style="color: #95a5a6; font-size: 12px; margin: 0;">
                    If you did not request this reset, no action is needed — your account is secure.
                </p>
                <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 15px 0 5px;">
                    The Campuzon Team
                </p>
                <p style="color: #bdc3c7; font-size: 11px;">
                    www.campuzon.me | support@campuzon.me
                </p>
            </div>
        </div>
        """
        return EmailService.send_email([email], subject, body, html_body, sender_category=SENDER_ONBOARDING)
    
    @staticmethod
    def send_order_confirmation(email: str, name: str, order_number: str, order_details: dict) -> bool:
        """Send order confirmation email"""
        subject = f"Order Confirmed — #{order_number}"
        
        items_text = "\n".join([
            f"  • {item['name']} x{item['quantity']} — GHS {item['price']:.2f}"
            for item in order_details.get('items', [])
        ])
        total = order_details.get('total', 0)
        
        body = f"""
Hello {name},

CAMPUZON
Your Campus • Your Business • Your Zone

Great news — your order has been confirmed!

ORDER NUMBER: {order_number}

Items ordered:
{items_text}

Total: GHS {total:.2f}

Your payment is securely held in escrow and will only be released to the seller once you confirm delivery.

You can track your order at any time from your Campuzon dashboard.

Best regards,

The Campuzon Team
www.campuzon.me | support@campuzon.me
        """
        
        items_html = "".join([
            f'<tr><td style="padding: 10px 0; color: #4a4a4a; border-bottom: 1px solid #f0f0f0;">{item["name"]}</td>'
            f'<td style="padding: 10px 0; color: #4a4a4a; text-align: center; border-bottom: 1px solid #f0f0f0;">x{item["quantity"]}</td>'
            f'<td style="padding: 10px 0; color: #4a4a4a; text-align: right; border-bottom: 1px solid #f0f0f0;">GHS {item["price"]:.2f}</td></tr>'
            for item in order_details.get('items', [])
        ])
        
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
            <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
            </div>

            <div style="padding: 40px 30px; line-height: 1.6;">
                <h2 style="color: #2c3e50; margin-top: 0;">Order Confirmed!</h2>
                <p style="color: #4a4a4a; font-size: 16px;">
                    Hello {name}, your order has been placed successfully. Here's a summary:
                </p>

                <div style="background-color: #f8f9fa; border-radius: 6px; padding: 20px; margin: 25px 0;">
                    <p style="margin: 0 0 15px; color: #7f8c8d; font-size: 13px; text-transform: uppercase; letter-spacing: 1px;">Order #{order_number}</p>
                    <table style="width: 100%; border-collapse: collapse; font-size: 14px;">
                        <thead>
                            <tr>
                                <th style="text-align: left; padding: 8px 0; color: #2c3e50; border-bottom: 2px solid #eee;">Item</th>
                                <th style="text-align: center; padding: 8px 0; color: #2c3e50; border-bottom: 2px solid #eee;">Qty</th>
                                <th style="text-align: right; padding: 8px 0; color: #2c3e50; border-bottom: 2px solid #eee;">Price</th>
                            </tr>
                        </thead>
                        <tbody>{items_html}</tbody>
                    </table>
                    <p style="text-align: right; font-size: 18px; font-weight: bold; color: #2c3e50; margin: 15px 0 0;">
                        Total: GHS {total:.2f}
                    </p>
                </div>

                <p style="color: #4a4a4a; font-size: 14px;">
                    Your payment is securely held in escrow and will only be released to the seller once you confirm delivery.
                </p>

                <div style="text-align: center; margin: 30px 0;">
                    <a href="https://campuzon.me/orders"
                       style="background-color: #27ae60; color: #ffffff; padding: 15px 35px;
                              text-decoration: none; border-radius: 6px; display: inline-block;
                              font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                        Track My Order
                    </a>
                </div>
            </div>

            <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 0 0 5px;">
                    The Campuzon Team
                </p>
                <p style="color: #bdc3c7; font-size: 11px;">
                    www.campuzon.me | support@campuzon.me
                </p>
            </div>
        </div>
        """
        return EmailService.send_email([email], subject, body, html_body, sender_category=SENDER_ORDERS)
    
    @staticmethod
    def send_order_shipped_notification(email: str, name: str, order_number: str) -> bool:
        """Send notification when order is shipped"""
        subject = f"Your Order Is On Its Way! — #{order_number}"
        body = f"""
Hello {name},

CAMPUZON
Your Campus • Your Business • Your Zone

Great news — your order #{order_number} has been shipped and is on its way to you!

IMPORTANT: Please confirm delivery within 12 hours of receiving your order so that payment can be released to the seller.

You can track your order from your Campuzon dashboard at any time.

Best regards,

The Campuzon Team
www.campuzon.me | support@campuzon.me
        """
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
            <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
            </div>

            <div style="padding: 40px 30px; line-height: 1.6;">
                <h2 style="color: #2c3e50; margin-top: 0;">Your Order Is On Its Way!</h2>
                <p style="color: #4a4a4a; font-size: 16px;">
                    Hello {name}, your order <strong>#{order_number}</strong> has been shipped and is heading to you.
                </p>

                <div style="background-color: #fef9e7; border-left: 4px solid #f39c12; padding: 15px 20px; margin: 25px 0; border-radius: 0 6px 6px 0;">
                    <p style="color: #7d6608; font-size: 14px; margin: 0; font-weight: bold;">
                        Please confirm delivery within 12 hours of receiving your order so that payment can be released to the seller.
                    </p>
                </div>

                <div style="text-align: center; margin: 30px 0;">
                    <a href="https://campuzon.me/orders"
                       style="background-color: #27ae60; color: #ffffff; padding: 15px 35px;
                              text-decoration: none; border-radius: 6px; display: inline-block;
                              font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                        Track My Order
                    </a>
                </div>
            </div>

            <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 0 0 5px;">
                    The Campuzon Team
                </p>
                <p style="color: #bdc3c7; font-size: 11px;">
                    www.campuzon.me | support@campuzon.me
                </p>
            </div>
        </div>
        """
        return EmailService.send_email([email], subject, body, html_body, sender_category=SENDER_ORDERS)
    
    @staticmethod
    def send_seller_new_order_notification(email: str, store_name: str, order_number: str, total: float) -> bool:
        """Send notification to seller about new order"""
        subject = f"New Order Received — #{order_number}"
        body = f"""
Hello {store_name},

CAMPUZON
Your Campus • Your Business • Your Zone

You have a new order!

ORDER NUMBER: {order_number}
TOTAL: GHS {total:.2f}

Please process this order promptly. Log in to your store dashboard to view the full details and prepare the order.

Best regards,

The Campuzon Team
www.campuzon.me | support@campuzon.me
        """
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
            <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
            </div>

            <div style="padding: 40px 30px; line-height: 1.6;">
                <h2 style="color: #2c3e50; margin-top: 0;">New Order Received!</h2>
                <p style="color: #4a4a4a; font-size: 16px;">
                    Hello {store_name}, you have a new order waiting to be processed.
                </p>

                <div style="background-color: #f8f9fa; border-radius: 6px; padding: 20px; margin: 25px 0; text-align: center;">
                    <p style="margin: 0 0 5px; color: #7f8c8d; font-size: 13px; text-transform: uppercase; letter-spacing: 1px;">Order #{order_number}</p>
                    <p style="margin: 0; font-size: 28px; font-weight: bold; color: #27ae60;">GHS {total:.2f}</p>
                </div>

                <p style="color: #4a4a4a; font-size: 14px;">
                    Please process this order promptly. Log in to your store dashboard to view the full details and prepare the order for the buyer.
                </p>

                <div style="text-align: center; margin: 30px 0;">
                    <a href="https://campuzon.me/store/orders"
                       style="background-color: #27ae60; color: #ffffff; padding: 15px 35px;
                              text-decoration: none; border-radius: 6px; display: inline-block;
                              font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                        View Order Details
                    </a>
                </div>
            </div>

            <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 0 0 5px;">
                    The Campuzon Team
                </p>
                <p style="color: #bdc3c7; font-size: 11px;">
                    www.campuzon.me | support@campuzon.me
                </p>
            </div>
        </div>
        """
        return EmailService.send_email([email], subject, body, html_body, sender_category=SENDER_ORDERS)
    
    @staticmethod
    def send_payout_notification(email: str, store_name: str, amount: float, reference: str) -> bool:
        """Send payout notification to seller"""
        subject = f"Payout Processed — GHS {amount:.2f}"
        body = f"""
Hello {store_name},

CAMPUZON
Your Campus • Your Business • Your Zone

Your payout has been processed successfully!

AMOUNT: GHS {amount:.2f}
REFERENCE: {reference}

The funds should reflect in your account within 24 hours.

If you have any questions about this payout, please contact us at support@campuzon.me.

Best regards,

The Campuzon Team
www.campuzon.me | support@campuzon.me
        """
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
            <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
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

                <div style="text-align: center; margin: 30px 0;">
                    <a href="https://campuzon.me/store/wallet"
                       style="background-color: #27ae60; color: #ffffff; padding: 15px 35px;
                              text-decoration: none; border-radius: 6px; display: inline-block;
                              font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                        View Wallet
                    </a>
                </div>
            </div>

            <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 0 0 5px;">
                    The Campuzon Team
                </p>
                <p style="color: #bdc3c7; font-size: 11px;">
                    www.campuzon.me | support@campuzon.me
                </p>
            </div>
        </div>
        """
        return EmailService.send_email(
            [email], subject, body, html_body,
            sender_category=SENDER_PAYOUTS,
            reply_to=current_app.config.get("MAIL_REPLY_TO", "support@campuzon.me")
        )

    @staticmethod
    def send_store_approved_email(email: str, store_name: str) -> bool:
        """Send notification when store is approved"""
        subject = f"Congratulations — Your Store '{store_name}' Has Been Approved!"
        body = f"""
Hello,

CAMPUZON
Your Campus • Your Business • Your Zone

Great news — your store '{store_name}' has been approved on Campuzon!

You now have a 30-day free trial to start adding products and selling on campus.

What's next:
  1. Add your first products to your store
  2. Set up your payout account to receive payments
  3. Start selling!

Free trial includes:
  • Up to 5 products
  • Basic analytics
  • Standard support

After your trial, upgrade to a paid plan to unlock more features and increase your product limit.

Get started: https://campuzon.me/store/dashboard

Best regards,

The Campuzon Team
www.campuzon.me | support@campuzon.me
        """
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
            <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
            </div>

            <div style="padding: 40px 30px; line-height: 1.6;">
                <h2 style="color: #27ae60; margin-top: 0;">Congratulations!</h2>
                <p style="color: #4a4a4a; font-size: 16px;">
                    Your store <strong>{store_name}</strong> has been approved on Campuzon! You now have a
                    <strong>30-day free trial</strong> to start adding products and selling on campus.
                </p>

                <div style="background-color: #f8f9fa; border-radius: 6px; padding: 20px 25px; margin: 25px 0;">
                    <p style="color: #2c3e50; font-weight: bold; margin: 0 0 12px; font-size: 15px;">What's next:</p>
                    <table style="width: 100%; font-size: 14px; color: #4a4a4a;">
                        <tr><td style="padding: 6px 0;">1.</td><td style="padding: 6px 0;">Add your first products to your store</td></tr>
                        <tr><td style="padding: 6px 0;">2.</td><td style="padding: 6px 0;">Set up your payout account to receive payments</td></tr>
                        <tr><td style="padding: 6px 0;">3.</td><td style="padding: 6px 0;">Start selling!</td></tr>
                    </table>
                </div>

                <div style="background-color: #eafaf1; border-radius: 6px; padding: 20px 25px; margin: 25px 0;">
                    <p style="color: #27ae60; font-weight: bold; margin: 0 0 12px; font-size: 15px;">Free trial includes:</p>
                    <ul style="margin: 0; padding-left: 20px; color: #4a4a4a; font-size: 14px;">
                        <li style="padding: 4px 0;">Up to 5 products</li>
                        <li style="padding: 4px 0;">Basic analytics</li>
                        <li style="padding: 4px 0;">Standard support</li>
                    </ul>
                </div>

                <p style="color: #7f8c8d; font-size: 14px;">
                    After your trial, upgrade to a paid plan to unlock more features and increase your product limit.
                </p>

                <div style="text-align: center; margin: 30px 0;">
                    <a href="https://campuzon.me/store/dashboard"
                       style="background-color: #27ae60; color: #ffffff; padding: 15px 35px;
                              text-decoration: none; border-radius: 6px; display: inline-block;
                              font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                        Go to Dashboard
                    </a>
                </div>
            </div>

            <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 0 0 5px;">
                    The Campuzon Team
                </p>
                <p style="color: #bdc3c7; font-size: 11px;">
                    www.campuzon.me | support@campuzon.me
                </p>
            </div>
        </div>
        """
        return EmailService.send_email([email], subject, body, html_body, sender_category=SENDER_ONBOARDING)

    @staticmethod
    def send_store_rejected_email(email: str, store_name: str, reason: str) -> bool:
        """Send notification when store application is rejected"""
        subject = f"Store Application Update — '{store_name}'"
        body = f"""
Hello,

CAMPUZON
Your Campus • Your Business • Your Zone

We've reviewed your store application for '{store_name}' and unfortunately it was not approved at this time.

Reason: {reason}

What you can do:
  1. Review the feedback above
  2. Update your store details and reapply
  3. Contact support if you need more information

We'd love to have you on Campuzon — please don't hesitate to try again!

Best regards,

The Campuzon Team
www.campuzon.me | support@campuzon.me
        """
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
            <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
            </div>

            <div style="padding: 40px 30px; line-height: 1.6;">
                <h2 style="color: #e74c3c; margin-top: 0;">Store Application Update</h2>
                <p style="color: #4a4a4a; font-size: 16px;">
                    We've reviewed your store application for <strong>{store_name}</strong> and unfortunately it was not approved at this time.
                </p>

                <div style="background-color: #fdf2f2; border-left: 4px solid #e74c3c; border-radius: 4px; padding: 15px 20px; margin: 25px 0;">
                    <p style="color: #2c3e50; font-weight: bold; margin: 0 0 5px; font-size: 14px;">Reason:</p>
                    <p style="color: #4a4a4a; margin: 0; font-size: 14px;">{reason}</p>
                </div>

                <p style="color: #4a4a4a; font-size: 14px;">
                    You can update your store details and reapply. We'd love to have you on Campuzon!
                </p>

                <div style="text-align: center; margin: 30px 0;">
                    <a href="https://campuzon.me/store/apply"
                       style="background-color: #3498db; color: #ffffff; padding: 15px 35px;
                              text-decoration: none; border-radius: 6px; display: inline-block;
                              font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                        Reapply
                    </a>
                </div>
            </div>

            <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 0 0 5px;">
                    The Campuzon Team
                </p>
                <p style="color: #bdc3c7; font-size: 11px;">
                    www.campuzon.me | support@campuzon.me
                </p>
            </div>
        </div>
        """
        return EmailService.send_email([email], subject, body, html_body, sender_category=SENDER_ONBOARDING)

    @staticmethod
    def send_store_suspended_email(email: str, store_name: str, reason: str) -> bool:
        """Send notification when store is suspended"""
        subject = f"Important: Your Store '{store_name}' Has Been Suspended"
        body = f"""
Hello,

CAMPUZON
Your Campus • Your Business • Your Zone

Your store '{store_name}' has been suspended.

Reason: {reason}

Your products have been temporarily deactivated and are no longer visible to buyers.

If you believe this is a mistake, please contact our support team for assistance.

Best regards,

The Campuzon Team
www.campuzon.me | support@campuzon.me
        """
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; max-width: 600px; margin: 0 auto; border: 1px solid #f0f0f0; border-radius: 8px; overflow: hidden;">
            <div style="background-color: #fcfcfc; padding: 20px; text-align: center; border-bottom: 1px solid #f0f0f0;">
                <h1 style="margin: 0; color: #1a1a1a; font-size: 24px; letter-spacing: -0.5px;">CAMPUZON</h1>
                <p style="margin: 5px 0 0; color: #d35400; font-size: 12px; font-weight: bold; text-transform: uppercase;">Your Campus • Your Business • Your Zone</p>
            </div>

            <div style="padding: 40px 30px; line-height: 1.6;">
                <h2 style="color: #e74c3c; margin-top: 0;">Store Suspended</h2>
                <p style="color: #4a4a4a; font-size: 16px;">
                    Your store <strong>{store_name}</strong> has been suspended.
                </p>

                <div style="background-color: #fdf2f2; border-left: 4px solid #e74c3c; border-radius: 4px; padding: 15px 20px; margin: 25px 0;">
                    <p style="color: #2c3e50; font-weight: bold; margin: 0 0 5px; font-size: 14px;">Reason:</p>
                    <p style="color: #4a4a4a; margin: 0; font-size: 14px;">{reason}</p>
                </div>

                <p style="color: #4a4a4a; font-size: 14px;">
                    Your products have been temporarily deactivated and are no longer visible to buyers.
                    If you believe this is a mistake, please contact our support team.
                </p>

                <div style="text-align: center; margin: 30px 0;">
                    <a href="mailto:support@campuzon.me"
                       style="background-color: #e74c3c; color: #ffffff; padding: 15px 35px;
                              text-decoration: none; border-radius: 6px; display: inline-block;
                              font-weight: bold; font-size: 16px; box-shadow: 0 4px 6px rgba(0,0,0,0.1);">
                        Contact Support
                    </a>
                </div>
            </div>

            <div style="background-color: #f9f9f9; padding: 20px 30px; text-align: center;">
                <p style="color: #2c3e50; font-size: 14px; font-weight: bold; margin: 0 0 5px;">
                    The Campuzon Team
                </p>
                <p style="color: #bdc3c7; font-size: 11px;">
                    www.campuzon.me | support@campuzon.me
                </p>
            </div>
        </div>
        """
        return EmailService.send_email([email], subject, body, html_body, sender_category=SENDER_ONBOARDING)
