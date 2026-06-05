import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest
from unittest.mock import patch
import json
import hashlib
from datetime import datetime

from app import create_app
from helpers.extensions.database import db
from settings.config import TestingConfig

class LocalTestConfig(TestingConfig):
    SQLALCHEMY_ENGINE_OPTIONS = {}

from models.tenants import Tenant, TenantPlan
from models.staff import StaffUser, StaffRole
from models.marketplace import MarketplaceCustomer
from models.operations import Order, OrderStatus, Prescription, PrescriptionStatus
from security.auth import TokenManager

class PrescriptionTestCase(unittest.TestCase):
    def setUp(self):
        # Create Flask app using LocalTestConfig (which overrides engine options for SQLite)
        self.app = create_app(LocalTestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        
        # Create all tables
        db.create_all()
        
        # Seed test data
        self.api_key = "mdeliv_live_testapikey12345"
        api_key_hash = hashlib.sha256(self.api_key.encode("utf-8")).hexdigest()
        
        self.tenant = Tenant(
            business_name="Test Pharmacy",
            slug="test-pharmacy",
            plan=TenantPlan.FULL_SUITE,
            api_key_hash=api_key_hash,
            is_active=True
        )
        db.session.add(self.tenant)
        db.session.commit()
        
        self.customer = MarketplaceCustomer(
            email="buyer@test.com",
            phone="1234567890",
            hPassword="hashedpassword",
            first_name="John",
            last_name="Doe",
            is_active=True,
            is_verified=True
        )
        db.session.add(self.customer)
        db.session.commit()
        
        self.staff = StaffUser(
            tenant_id=self.tenant.id,
            email="pharmacist@test.com",
            hPassword="hashedpassword",
            first_name="Jane",
            last_name="Smith",
            role=StaffRole.OWNER,
            is_active=True
        )
        db.session.add(self.staff)
        db.session.commit()
        
        self.order = Order(
            orderNumber="ORD-1111",
            tenant_id=self.tenant.id,
            customer_id=self.customer.id,
            status=OrderStatus.PENDING_RX,
            subtotal=100.0,
            deliveryFee=0.0,
            serviceFee=0.0,
            totalAmount=100.0
        )
        db.session.add(self.order)
        db.session.commit()
        
        # Generate tokens
        self.customer_token = TokenManager.generate_marketplace_customer_token(str(self.customer.id))
        self.staff_token = TokenManager.generate_staff_token(
            staff_user_id=str(self.staff.id),
            tenant_id=str(self.tenant.id),
            role=self.staff.role.value
        )
        
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    @patch('helpers.custom.file_upload.FileUploadService.upload_image')
    def test_prescription_lifecycle(self, mock_upload_image):
        # Configure file upload mock
        mock_upload_image.return_value = {
            "success": True,
            "url": "https://res.cloudinary.com/test/image.jpg",
            "public_id": "test_public_id"
        }
        
        # 1. Post prescription via Storefront API (multipart/form-data)
        import io
        data = {
            'file': (io.BytesIO(b"dummy image data"), 'prescription.jpg'),
            'order_id': str(self.order.id)
        }
        
        headers = {
            'Authorization': f'Bearer {self.customer_token}',
            'X-API-Key': self.api_key
        }
        
        response = self.client.post(
            '/api/v1/storefront/prescriptions',
            data=data,
            headers=headers,
            content_type='multipart/form-data'
        )
        
        self.assertEqual(response.status_code, 201)
        res_json = response.get_json()
        self.assertTrue('success' in res_json)
        prescription_id = res_json['success']['data']['id']
        image_url = res_json['success']['data']['image_url']
        self.assertEqual(image_url, "https://res.cloudinary.com/test/image.jpg")
        
        # 2. Get customer's own prescriptions
        response = self.client.get(
            '/api/v1/storefront/prescriptions',
            headers=headers
        )
        self.assertEqual(response.status_code, 200)
        res_json = response.get_json()
        prescriptions = res_json['success']['data']['prescriptions']
        self.assertEqual(len(prescriptions), 1)
        self.assertEqual(prescriptions[0]['id'], prescription_id)
        self.assertEqual(prescriptions[0]['order_id'], str(self.order.id))
        self.assertEqual(prescriptions[0]['status'], 'pending')
        
        # 3. Get tenant prescriptions (as staff)
        staff_headers = {
            'Authorization': f'Bearer {self.staff_token}'
        }
        response = self.client.get(
            '/api/v1/tenant/prescriptions',
            headers=staff_headers
        )
        self.assertEqual(response.status_code, 200)
        res_json = response.get_json()
        tenant_prescriptions = res_json['success']['data']['prescriptions']
        self.assertEqual(len(tenant_prescriptions), 1)
        
        # Test status filtering: status=pending
        response = self.client.get(
            '/api/v1/tenant/prescriptions?status=pending',
            headers=staff_headers
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.get_json()['success']['data']['prescriptions']), 1)
        
        # Test status filtering: status=approved
        response = self.client.get(
            '/api/v1/tenant/prescriptions?status=approved',
            headers=staff_headers
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.get_json()['success']['data']['prescriptions']), 0)
        
        # 4. Get prescription detail
        response = self.client.get(
            f'/api/v1/tenant/prescriptions/{prescription_id}',
            headers=staff_headers
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['success']['data']['prescription']['id'], prescription_id)
        
        # 5. Reject prescription
        response = self.client.post(
            f'/api/v1/tenant/prescriptions/{prescription_id}/reject',
            json={'notes': 'Image blurry, please re-upload.'},
            headers=staff_headers
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['success']['data']['prescription']['status'], 'rejected')
        self.assertEqual(response.get_json()['success']['data']['prescription']['review_notes'], 'Image blurry, please re-upload.')
        
        # 6. Approve prescription and verify order confirmed status
        # First, set prescription status back to pending so we can approve it
        prescription_obj = Prescription.query.get(prescription_id)
        prescription_obj.status = PrescriptionStatus.PENDING
        db.session.commit()
        
        # Ensure order status is pending_rx
        order_obj = Order.query.get(self.order.id)
        self.assertEqual(order_obj.status, OrderStatus.PENDING_RX)
        
        response = self.client.post(
            f'/api/v1/tenant/prescriptions/{prescription_id}/approve',
            headers=staff_headers
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['success']['data']['prescription']['status'], 'approved')
        
        # Verify linked order status updated to confirmed
        order_obj = Order.query.get(self.order.id)
        self.assertEqual(order_obj.status, OrderStatus.CONFIRMED)
        print("\nAll prescription backend unit tests passed successfully!")

if __name__ == '__main__':
    unittest.main()
