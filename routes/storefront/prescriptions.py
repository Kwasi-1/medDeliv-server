"""
Storefront Prescriptions Routes
"""
from __future__ import annotations
from flask import Blueprint, request, jsonify, g
import logging

from security.auth import marketplace_customer_required, storefront_api_key_required
from helpers.extensions.database import db
from helpers.custom.file_upload import FileUploadService
from helpers.custom.utils import validate_uuid
from models.operations import Prescription, PrescriptionStatus

logger = logging.getLogger(__name__)

storefront_prescriptions_bp = Blueprint('storefront_prescriptions', __name__, url_prefix='/api/v1/storefront/prescriptions')


@storefront_prescriptions_bp.route('', methods=['POST'])
@marketplace_customer_required
@storefront_api_key_required
def create_prescription():
    """
    Upload a prescription image and create a Prescription record.
    """
    try:
        tenant = g.current_tenant
        customer = g.current_marketplace_customer

        if 'file' not in request.files:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Prescription file is required",
                    "code": 400
                }
            }), 400

        file = request.files['file']
        if not file or file.filename == '':
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "No file selected",
                    "code": 400
                }
            }), 400

        # Upload image to Cloudinary
        upload_result = FileUploadService.upload_image(
            file,
            folder="prescriptions"
        )

        if not upload_result["success"]:
            return jsonify({
                "error": {
                    "status": "UPLOAD_ERROR",
                    "message": upload_result.get("error", "Failed to upload image"),
                    "code": 400
                }
            }), 400

        image_url = upload_result["url"]
        
        # Check if optional order_id is provided in form or args
        order_id = request.form.get("order_id") or request.args.get("order_id")
        if order_id:
            if not validate_uuid(order_id):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Invalid order_id format",
                        "code": 400
                    }
                }), 400

        prescription = Prescription(
            tenant_id=tenant.id,
            customer_id=customer.id,
            order_id=order_id,
            image_url=image_url,
            status=PrescriptionStatus.PENDING
        )

        db.session.add(prescription)
        db.session.commit()

        return jsonify({
            "success": {
                "status": "Created",
                "code": 201,
                "data": {
                    "id": str(prescription.id),
                    "image_url": prescription.image_url
                }
            }
        }), 201

    except Exception as e:
        logger.error(f"Create prescription error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while uploading prescription",
                "code": 500
            }
        }), 500


@storefront_prescriptions_bp.route('', methods=['GET'])
@marketplace_customer_required
@storefront_api_key_required
def get_prescriptions():
    """
    Get all prescriptions uploaded by the current customer for the current tenant.
    """
    try:
        tenant = g.current_tenant
        customer = g.current_marketplace_customer

        prescriptions = Prescription.query.filter_by(
            customer_id=customer.id,
            tenant_id=tenant.id
        ).order_by(Prescription.date_created.desc()).all()

        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "prescriptions": [p.to_dict() for p in prescriptions]
                }
            }
        }), 200

    except Exception as e:
        logger.error(f"Get prescriptions error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred while fetching prescriptions",
                "code": 500
            }
        }), 500
