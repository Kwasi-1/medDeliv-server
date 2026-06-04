"""
scripts/smoke_test.py
End-to-end POS smoke test using requests against a local server.
"""
import os
import sys
import time
import requests
import subprocess
import json
from uuid import uuid4

def safe_request(method, url, **kwargs):
    kwargs.setdefault("timeout", 10)
    try:
        if method.lower() == "get":
            return requests.get(url, **kwargs)
        elif method.lower() == "post":
            return requests.post(url, **kwargs)
        else:
            return requests.request(method, url, **kwargs)
    except requests.exceptions.RequestException as e:
        print(f"\nRequest failed: {e}")
        class DummyResponse:
            status_code = 500
            text = str(e)
            def json(self): return {}
        return DummyResponse()

# Setup test environment BEFORE importing any app modules
os.environ["DATABASE_URL"] = "sqlite:///smoke_test.db"
os.environ["SCHEDULER_ENABLED"] = "false"

# Add parent directory to path so we can import app models
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from helpers.extensions.database import db
from models.platform import PlatformAdmin, PlatformAdminRole
from security.auth import PasswordSecurity

BASE_URL = "http://localhost:5000/api/v1"

def print_result(step, result, details=""):
    color = "\033[92m" if result == "PASS" else "\033[91m"
    reset = "\033[0m"
    print(f"{color}[{result}]{reset} {step}")
    if details:
        print(f"       {details}")
    if result == "FAIL":
        sys.exit(1)

def setup_platform_admin():
    """Create a temporary platform admin for the test."""
    app = create_app()
    with app.app_context():
        # Clean up previous test runs if any
        existing = PlatformAdmin.query.filter_by(email="smoke.test.admin@hpos.com").first()
        if existing:
            db.session.delete(existing)
            db.session.commit()

        admin = PlatformAdmin(
            email="smoke.test.admin@hpos.com",
            hPassword=PasswordSecurity.hash_password("SmokeTest123!"),
            firstName="Smoke",
            lastName="Test",
            role=PlatformAdminRole.SUPER_ADMIN.value,
            isActive=True
        )
        db.session.add(admin)
        db.session.commit()
    
        # Dispose the engine to release any file locks on the SQLite DB
        db.engine.dispose()

def run_tests():
    # 1. Login as platform admin -> get JWT
    print("\n--- Starting Smoke Tests ---")
    resp = safe_request("post", f"{BASE_URL}/platform/auth/login", json={
        "email": "smoke.test.admin@hpos.com",
        "password": "SmokeTest123!"
    })
    if resp.status_code == 200:
        admin_token = resp.json().get("access_token")
        print_result("PASS", "Platform Admin login")
    else:
        print_result("FAIL", "Platform Admin login", resp.text)

    # 2. Create a tenant
    tenant_email = f"test.tenant.{uuid4().hex[:6]}@example.com"
    resp = safe_request("post", 
        f"{BASE_URL}/platform/tenants",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "businessName": "Smoke Test POS",
            "email": tenant_email,
            "ownerFirstName": "Owner",
            "ownerLastName": "Test",
            "ownerPassword": "TenantPass123!"
        }
    )
    if resp.status_code == 201:
        data = resp.json()["success"]["data"]
        tenant_id = data["tenant"]["id"]
        # The owner is created automatically!
        owner_email = data["owner"]["email"]
        print_result("PASS", "Create tenant (Platform Admin call)", f"Tenant ID: {tenant_id}")
    else:
        print_result("FAIL", "Create tenant", resp.text)

    # 3. Login as that staff user (owner) -> get JWT
    resp = safe_request("post", f"{BASE_URL}/auth/staff/login", json={
        "email": owner_email,
        "password": "TenantPass123!"
    })
    if resp.status_code == 200:
        staff_token = resp.json().get("access_token")
        print_result("PASS", "Staff User login (Owner)", f"Email: {owner_email}")
    else:
        print_result("FAIL", "Staff User login", resp.text)

    # 4. Create a product with a SKU
    sku = f"SKU-{uuid4().hex[:6].upper()}"
    resp = safe_request("post", 
        f"{BASE_URL}/tenant/products",
        headers={"Authorization": f"Bearer {staff_token}"},
        json={
            "name": "Smoke Test Coffee",
            "description": "A delicious smoke test coffee",
            "price": 12.50,
            "quantity": 50,
            "category": "food",
            "sku": sku
        }
    )
    if resp.status_code == 201:
        product_id = resp.json()["success"]["data"]["product"]["id"]
        print_result("PASS", "Create product with SKU", f"SKU: {sku}, ID: {product_id}, Initial Qty: 50")
    else:
        print_result("FAIL", "Create product", resp.text)

    # 4.5. Open a shift (opening float = 50.0)
    resp = safe_request("post", 
        f"{BASE_URL}/pos/shifts/open",
        headers={"Authorization": f"Bearer {staff_token}"},
        json={"opening_float": 50.0}
    )
    if resp.status_code == 201:
        shift_id = resp.json()["success"]["data"]["shift"]["id"]
        print_result("PASS", "Open POS shift", f"Shift ID: {shift_id}, Float: 50.0")
    else:
        print_result("FAIL", "Open POS shift", resp.text)

    # 5. Look up that product by SKU via the POS endpoint
    resp = safe_request("get", 
        f"{BASE_URL}/pos/products/lookup?sku={sku}",
        headers={"Authorization": f"Bearer {staff_token}"}
    )
    if resp.status_code == 200:
        pos_product = resp.json()["success"]["data"]["product"]
        print_result("PASS", "POS product lookup by SKU", f"Found: {pos_product['name']} - Qty: {pos_product['quantity']}")
    else:
        print_result("FAIL", "POS product lookup", resp.text)

    # 6. Process a cash POS sale
    # We will buy 2 coffees.
    sale_data = {
        "items": [
            {"productId": product_id, "quantity": 2}
        ],
        "paymentMethod": "cash",
        "amountTendered": 30.00  # Cost is 2 * 12.50 = 25.00, change should be 5.00
    }
    resp = safe_request("post", 
        f"{BASE_URL}/pos/transactions",
        headers={"Authorization": f"Bearer {staff_token}"},
        json=sale_data
    )
    if resp.status_code == 201:
        receipt = resp.json()["success"]["data"]["receipt"]
        change = receipt["payment"]["changeGiven"]
        print_result("PASS", "Process cash POS sale", f"Bought 2 qty. Change given: {change}")
        if change != 5.0:
            print_result("FAIL", "Change calculation", f"Expected 5.0, got {change}")
    else:
        print_result("FAIL", "Process cash POS sale", resp.text)

    # 7. Verify the product's quantity decreased
    resp = safe_request("get", 
        f"{BASE_URL}/pos/products/lookup?sku={sku}",
        headers={"Authorization": f"Bearer {staff_token}"}
    )
    if resp.status_code == 200:
        new_qty = resp.json()["success"]["data"]["product"]["quantity"]
        if new_qty == 48:
            print_result("PASS", "Verify product quantity decreased", f"Quantity is now {new_qty} (expected 48)")
        else:
            print_result("FAIL", "Verify product quantity decreased", f"Expected 48, got {new_qty}")
    else:
        print_result("FAIL", "Verify product quantity decreased", resp.text)

    # 7.1. Close shift
    resp = safe_request("post", 
        f"{BASE_URL}/pos/shifts/close",
        headers={"Authorization": f"Bearer {staff_token}"},
        json={"closing_count": 75.0} # Float 50 + Sales 25 = 75 expected
    )
    if resp.status_code == 200:
        variance = resp.json()["success"]["data"]["shift"]["variance"]
        print_result("PASS", "Close POS shift", f"Variance: {variance}")
        if variance != 0.0:
            print_result("FAIL", "Shift variance", f"Expected 0.0, got {variance}")
    else:
        print_result("FAIL", "Close POS shift", resp.text)

    # 7.2. Supplier & PO creation
    resp = safe_request("post", 
        f"{BASE_URL}/tenant/suppliers",
        headers={"Authorization": f"Bearer {staff_token}"},
        json={"name": "Smoke Test Supplier"}
    )
    if resp.status_code == 201:
        supplier_id = resp.json()["success"]["data"]["supplier"]["id"]
        print_result("PASS", "Create supplier", f"Supplier ID: {supplier_id}")
    else:
        print_result("FAIL", "Create supplier", resp.text)

    resp = safe_request("post", 
        f"{BASE_URL}/tenant/purchase-orders",
        headers={"Authorization": f"Bearer {staff_token}"},
        json={
            "supplier_id": supplier_id,
            "reference_number": "PO-SMOKE-1",
            "items": [
                {
                    "product_id": product_id,
                    "quantity": 10,
                    "cost_price": 5.00
                }
            ]
        }
    )
    if resp.status_code == 201:
        po_id = resp.json()["success"]["data"]["purchaseOrder"]["id"]
        print_result("PASS", "Create Purchase Order", f"PO ID: {po_id}")
    else:
        print_result("FAIL", "Create Purchase Order", resp.text)

    # 7.3. PO Receive (stock check)
    resp = safe_request("post", 
        f"{BASE_URL}/tenant/purchase-orders/{po_id}/receive",
        headers={"Authorization": f"Bearer {staff_token}"}
    )
    if resp.status_code == 200:
        added = resp.json()["success"]["data"]["unitsReceived"]
        print_result("PASS", "Receive Purchase Order", f"Added {added} units")
    else:
        print_result("FAIL", "Receive Purchase Order", resp.text)

    resp = safe_request("get", 
        f"{BASE_URL}/pos/products/lookup?sku={sku}",
        headers={"Authorization": f"Bearer {staff_token}"}
    )
    if resp.status_code == 200:
        new_qty = resp.json()["success"]["data"]["product"]["quantity"]
        if new_qty == 58: # 48 + 10
            print_result("PASS", "Verify stock increased from PO", f"Quantity is now {new_qty} (expected 58)")
        else:
            print_result("FAIL", "Verify stock increased from PO", f"Expected 58, got {new_qty}")
    else:
        print_result("FAIL", "Verify stock increased from PO", resp.text)

    # 7.4. Logging an expense
    resp = safe_request("post", 
        f"{BASE_URL}/tenant/expenses",
        headers={"Authorization": f"Bearer {staff_token}"},
        json={
            "category": "supplies",
            "amount": 15.50,
            "description": "Paper rolls for receipt printer"
        }
    )
    if resp.status_code == 201:
        expense_id = resp.json()["success"]["data"]["expense"]["id"]
        print_result("PASS", "Log an Expense", f"Expense ID: {expense_id}")
    else:
        print_result("FAIL", "Log an Expense", resp.text)

    # 7.5. Fetch report summary
    resp = safe_request("get", 
        f"{BASE_URL}/tenant/reports/end-of-day",
        headers={"Authorization": f"Bearer {staff_token}"}
    )
    if resp.status_code == 200:
        summary = resp.json()["success"]["data"]["summary"]
        print_result("PASS", "Fetch EOD Report", f"Total Sales: {summary['total_sales']}")
    else:
        print_result("FAIL", "Fetch EOD Report", resp.text)

    print("\n\033[92mALL SMOKE TESTS PASSED!\033[0m")

if __name__ == "__main__":
    print("Setting up test data...")
    os.environ["DATABASE_URL"] = "sqlite:///smoke_test.db"
    
    # Remove existing smoke test DB if present
    if os.path.exists("smoke_test.db"):
        os.remove("smoke_test.db")
        
    setup_platform_admin()

    print("Starting Flask server...")
    env = os.environ.copy()
    env["FLASK_DEBUG"] = "0"
    env["PORT"] = "5000"
    env["SCHEDULER_ENABLED"] = "false"
    
    server_process = subprocess.Popen(
        [sys.executable, "app.py"], 
        env=env
    )

    try:
        # Wait for server to boot
        print("Waiting for server to boot (10 seconds)...")
        time.sleep(10)
        # Check if it died immediately
        if server_process.poll() is not None:
            stdout, stderr = server_process.communicate()
            print("Server failed to start!")
            print("STDOUT:", stdout.decode())
            print("STDERR:", stderr.decode())
            sys.exit(1)

        run_tests()
    finally:
        print("\nShutting down server...")
        server_process.terminate()
        server_process.wait(timeout=5)
