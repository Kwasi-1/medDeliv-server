"""
Campuzon API Endpoint Test Script
Comprehensive testing of all API endpoints
"""
from __future__ import annotations
import requests
import json
import time
import uuid
from datetime import datetime
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from enum import Enum

# Configuration
BASE_URL = "http://localhost:5000/api/v1"
TIMEOUT = 30

# Test data
TEST_USER_EMAIL = f"testuser_{uuid.uuid4().hex[:8]}@example.com"
TEST_USER_PHONE = f"+233{uuid.uuid4().hex[:9]}"
TEST_USER_PASSWORD = "Test@123456"


class TestStatus(Enum):
    PASSED = "✅ PASSED"
    FAILED = "❌ FAILED"
    SKIPPED = "⏭️ SKIPPED"
    WARNING = "⚠️ WARNING"


@dataclass
class TestResult:
    name: str
    endpoint: str
    method: str
    status: TestStatus
    status_code: Optional[int] = None
    response_time: float = 0.0
    message: str = ""
    

@dataclass
class TestContext:
    """Holds tokens and IDs from tests for use in subsequent tests"""
    user_access_token: Optional[str] = None
    user_refresh_token: Optional[str] = None
    user_id: Optional[str] = None
    admin_access_token: Optional[str] = None
    admin_refresh_token: Optional[str] = None
    admin_id: Optional[str] = None
    store_id: Optional[str] = None
    product_id: Optional[str] = None
    order_id: Optional[str] = None
    conversation_id: Optional[str] = None
    institution_id: Optional[str] = None
    hall_id: Optional[str] = None
    notification_id: Optional[str] = None
    review_id: Optional[str] = None


class APITester:
    def __init__(self, base_url: str = BASE_URL):
        self.base_url = base_url
        self.results: List[TestResult] = []
        self.ctx = TestContext()
        self.session = requests.Session()
    
    def request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict] = None,
        headers: Optional[Dict] = None,
        token: Optional[str] = None,
        files: Optional[Dict] = None
    ) -> requests.Response:
        """Make an HTTP request"""
        url = f"{self.base_url}{endpoint}"
        
        req_headers = {"Content-Type": "application/json"}
        if token:
            req_headers["Authorization"] = f"Bearer {token}"
        if headers:
            req_headers.update(headers)
        
        if files:
            # Remove content-type for multipart
            req_headers.pop("Content-Type", None)
        
        start_time = time.time()
        
        if method.upper() == "GET":
            response = self.session.get(url, headers=req_headers, timeout=TIMEOUT)
        elif method.upper() == "POST":
            if files:
                response = self.session.post(url, headers=req_headers, data=data, files=files, timeout=TIMEOUT)
            else:
                response = self.session.post(url, headers=req_headers, json=data, timeout=TIMEOUT)
        elif method.upper() == "PUT":
            response = self.session.put(url, headers=req_headers, json=data, timeout=TIMEOUT)
        elif method.upper() == "PATCH":
            response = self.session.patch(url, headers=req_headers, json=data, timeout=TIMEOUT)
        elif method.upper() == "DELETE":
            response = self.session.delete(url, headers=req_headers, json=data, timeout=TIMEOUT)
        else:
            raise ValueError(f"Unsupported HTTP method: {method}")
        
        response.elapsed_time = time.time() - start_time
        return response
    
    def test(
        self,
        name: str,
        method: str,
        endpoint: str,
        data: Optional[Dict] = None,
        token: Optional[str] = None,
        expected_status: int = 200,
        extract: Optional[Dict[str, str]] = None,
        skip_if: Optional[str] = None
    ) -> TestResult:
        """Run a single test"""
        
        # Check skip condition
        if skip_if and not getattr(self.ctx, skip_if, None):
            result = TestResult(
                name=name,
                endpoint=endpoint,
                method=method,
                status=TestStatus.SKIPPED,
                message=f"Skipped: {skip_if} not available"
            )
            self.results.append(result)
            return result
        
        try:
            response = self.request(method, endpoint, data=data, token=token)
            response_time = getattr(response, 'elapsed_time', 0)
            
            # Determine test status
            if response.status_code == expected_status:
                status = TestStatus.PASSED
                message = "OK"
            elif response.status_code in [200, 201, 204]:
                status = TestStatus.WARNING
                message = f"Expected {expected_status}, got {response.status_code}"
            else:
                status = TestStatus.FAILED
                try:
                    error_data = response.json()
                    message = error_data.get('error', {}).get('message', response.text[:100])
                except:
                    message = response.text[:100]
            
            # Extract values if test passed
            if status in [TestStatus.PASSED, TestStatus.WARNING] and extract:
                try:
                    resp_data = response.json()
                    for ctx_key, json_path in extract.items():
                        value = resp_data
                        for key in json_path.split('.'):
                            value = value.get(key, {}) if isinstance(value, dict) else None
                        if value:
                            setattr(self.ctx, ctx_key, value)
                except Exception as e:
                    pass
            
            result = TestResult(
                name=name,
                endpoint=endpoint,
                method=method,
                status=status,
                status_code=response.status_code,
                response_time=response_time,
                message=message
            )
            
        except requests.exceptions.ConnectionError:
            result = TestResult(
                name=name,
                endpoint=endpoint,
                method=method,
                status=TestStatus.FAILED,
                message="Connection refused - is the server running?"
            )
        except requests.exceptions.Timeout:
            result = TestResult(
                name=name,
                endpoint=endpoint,
                method=method,
                status=TestStatus.FAILED,
                message="Request timed out"
            )
        except Exception as e:
            result = TestResult(
                name=name,
                endpoint=endpoint,
                method=method,
                status=TestStatus.FAILED,
                message=str(e)
            )
        
        self.results.append(result)
        return result
    
    def print_result(self, result: TestResult):
        """Print a single test result"""
        status_str = result.status.value
        time_str = f"({result.response_time*1000:.0f}ms)" if result.response_time else ""
        code_str = f"[{result.status_code}]" if result.status_code else ""
        print(f"  {status_str} {result.method:6} {result.endpoint:50} {code_str:5} {time_str}")
        if result.status == TestStatus.FAILED:
            print(f"         └─ {result.message}")
    
    def print_summary(self):
        """Print test summary"""
        passed = sum(1 for r in self.results if r.status == TestStatus.PASSED)
        failed = sum(1 for r in self.results if r.status == TestStatus.FAILED)
        skipped = sum(1 for r in self.results if r.status == TestStatus.SKIPPED)
        warnings = sum(1 for r in self.results if r.status == TestStatus.WARNING)
        total = len(self.results)
        
        print("\n" + "="*70)
        print("TEST SUMMARY")
        print("="*70)
        print(f"  Total:    {total}")
        print(f"  ✅ Passed:  {passed}")
        print(f"  ❌ Failed:  {failed}")
        print(f"  ⚠️ Warning: {warnings}")
        print(f"  ⏭️ Skipped: {skipped}")
        print(f"  Success Rate: {(passed/total*100) if total > 0 else 0:.1f}%")
        print("="*70)


def run_tests():
    """Run all API tests"""
    tester = APITester()
    
    print("\n" + "="*70)
    print("🧪 CAMPUZON API ENDPOINT TESTS")
    print(f"   Base URL: {BASE_URL}")
    print(f"   Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*70)
    
    # ==========================================
    # HEALTH CHECK
    # ==========================================
    print("\n Health & Info Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Health Check",
        "GET", "/health".replace("/api/v1", ""),
    ))
    
    # Health check uses different base
    try:
        r = requests.get("http://localhost:5000/health", timeout=5)
        status = TestStatus.PASSED if r.status_code == 200 else TestStatus.FAILED
        tester.results.append(TestResult("Health Check", "/health", "GET", status, r.status_code))
        print(f"  {status.value} GET    /health")
    except Exception as e:
        tester.results.append(TestResult("Health Check", "/health", "GET", TestStatus.FAILED, message=str(e)))
        print(f"  ❌ FAILED GET    /health - {e}")
    
    # ==========================================
    # PUBLIC AUTH ENDPOINTS
    # ==========================================
    print("\n Public Auth Endpoints")
    print("-"*40)
    
    # Register
    tester.print_result(tester.test(
        "Register User",
        "POST", "/auth/register",
        data={
            "firstName": "Test",
            "lastName": "User",
            "email": TEST_USER_EMAIL,
            "phoneNumber": TEST_USER_PHONE,
            "password": TEST_USER_PASSWORD,
            "institutionName": "University of Ghana"
        },
        expected_status=201,
        extract={
            "user_access_token": "success.data.accessToken",
            "user_refresh_token": "success.data.refreshToken",
            "user_id": "success.data.user.id"
        }
    ))
    
    # Login
    tester.print_result(tester.test(
        "Login User",
        "POST", "/auth/login",
        data={
            "email": "kofi.mensah@example.com",  # Seeded user
            "password": "Test@123456"
        },
        expected_status=200,
        extract={
            "user_access_token": "success.data.accessToken",
            "user_refresh_token": "success.data.refreshToken",
            "user_id": "success.data.user.id"
        }
    ))
    
    # Refresh Token
    tester.print_result(tester.test(
        "Refresh Token",
        "POST", "/auth/refresh",
        data={"refreshToken": tester.ctx.user_refresh_token},
        expected_status=200,
        skip_if="user_refresh_token"
    ))
    
    # Forgot Password
    tester.print_result(tester.test(
        "Forgot Password",
        "POST", "/auth/forgot-password",
        data={"email": "kofi.mensah@example.com"},
        expected_status=200
    ))
    
    # Verify Email (invalid token - should fail)
    tester.print_result(tester.test(
        "Verify Email (invalid)",
        "POST", "/auth/verify-email",
        data={"token": "invalid-token"},
        expected_status=401
    ))
    
    # Reset Password (invalid token - should fail)
    tester.print_result(tester.test(
        "Reset Password (invalid)",
        "POST", "/auth/reset-password",
        data={"token": "invalid-token", "password": "NewPass@123"},
        expected_status=401
    ))
    
    # ==========================================
    # PUBLIC PRODUCTS ENDPOINTS
    # ==========================================
    print("\n Public Products Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Products",
        "GET", "/products",
        expected_status=200
    ))
    
    tester.print_result(tester.test(
        "Get Featured Products",
        "GET", "/products/featured",
        expected_status=200
    ))
    
    tester.print_result(tester.test(
        "Get Categories",
        "GET", "/products/categories",
        expected_status=200
    ))
    
    # ==========================================
    # PUBLIC STORES ENDPOINTS
    # ==========================================
    print("\n Public Stores Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Stores",
        "GET", "/stores",
        expected_status=200,
        extract={"store_id": "success.data.stores.0.id"}
    ))
    
    tester.print_result(tester.test(
        "Get Store by Slug",
        "GET", "/stores/techhub-campus",
        expected_status=200,
        extract={"store_id": "success.data.id"}
    ))
    
    if tester.ctx.store_id:
        tester.print_result(tester.test(
            "Get Store Products",
            "GET", f"/stores/{tester.ctx.store_id}/products",
            expected_status=200,
            extract={"product_id": "success.data.products.0.id"}
        ))
        
        tester.print_result(tester.test(
            "Get Store Reviews",
            "GET", f"/stores/{tester.ctx.store_id}/reviews",
            expected_status=200
        ))
    
    # ==========================================
    # USER PROFILE ENDPOINTS (Authenticated)
    # ==========================================
    print("\n User Profile Endpoints")
    print("-"*40)
    
    token = tester.ctx.user_access_token
    
    tester.print_result(tester.test(
        "Get My Profile",
        "GET", "/user/me",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Update Profile",
        "PATCH", "/user/me",
        token=token,
        data={"displayName": "Test Updated"},
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Institutions",
        "GET", "/user/institutions",
        token=token,
        expected_status=200,
        extract={"institution_id": "success.data.0.id"},
        skip_if="user_access_token"
    ))
    
    if tester.ctx.institution_id:
        tester.print_result(tester.test(
            "Get Institution Halls",
            "GET", f"/user/institutions/{tester.ctx.institution_id}/halls",
            token=token,
            expected_status=200,
            skip_if="user_access_token"
        ))
    
    tester.print_result(tester.test(
        "Get Activity",
        "GET", "/user/me/activity",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    # ==========================================
    # WISHLIST ENDPOINTS
    # ==========================================
    print("\n Wishlist Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Wishlist",
        "GET", "/wishlist",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    if tester.ctx.product_id:
        tester.print_result(tester.test(
            "Add to Wishlist",
            "POST", "/wishlist",
            token=token,
            data={"productID": tester.ctx.product_id},
            expected_status=201,
            skip_if="user_access_token"
        ))
        
        tester.print_result(tester.test(
            "Check Wishlist Item",
            "GET", f"/wishlist/check/{tester.ctx.product_id}",
            token=token,
            expected_status=200,
            skip_if="user_access_token"
        ))
        
        tester.print_result(tester.test(
            "Remove from Wishlist",
            "DELETE", f"/wishlist/{tester.ctx.product_id}",
            token=token,
            expected_status=200,
            skip_if="user_access_token"
        ))
    
    # ==========================================
    # NOTIFICATIONS ENDPOINTS
    # ==========================================
    print("\n Notifications Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Notifications",
        "GET", "/notifications",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Notification Count",
        "GET", "/notifications/count",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Mark All Read",
        "POST", "/notifications/read-all",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    # ==========================================
    # ORDERS ENDPOINTS
    # ==========================================
    print("\n Orders Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get My Orders",
        "GET", "/orders",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    # ==========================================
    # REVIEWS ENDPOINTS
    # ==========================================
    print("\n Reviews Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get My Reviews",
        "GET", "/reviews/my-reviews",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Pending Reviews",
        "GET", "/reviews/pending",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    # ==========================================
    # CHAT ENDPOINTS
    # ==========================================
    print("\n Chat Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Conversations",
        "GET", "/chat/conversations",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    # ==========================================
    # STORE DASHBOARD ENDPOINTS (Store Owner)
    # ==========================================
    print("\n Store Dashboard Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get My Store",
        "GET", "/store/my-store",
        token=token,
        expected_status=200,
        extract={"store_id": "success.data.id"},
        skip_if="user_access_token"
    ))
    
    if tester.ctx.store_id:
        tester.print_result(tester.test(
            "Get Store Dashboard",
            "GET", "/store/dashboard",
            token=token,
            expected_status=200,
            skip_if="user_access_token"
        ))
        
        tester.print_result(tester.test(
            "Get Store Accounts",
            "GET", "/store/accounts",
            token=token,
            expected_status=200,
            skip_if="user_access_token"
        ))
    
    # ==========================================
    # STORE PRODUCTS ENDPOINTS
    # ==========================================
    print("\n Store Products Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Store Products (Owner)",
        "GET", "/store/products",
        token=token,
        expected_status=200,
        extract={"product_id": "success.data.products.0.id"},
        skip_if="user_access_token"
    ))
    
    # ==========================================
    # STORE ORDERS ENDPOINTS
    # ==========================================
    print("\n Store Orders Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Store Orders",
        "GET", "/store/orders",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Pending Orders",
        "GET", "/store/orders/pending",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Order Stats",
        "GET", "/store/orders/stats",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    # ==========================================
    # STORE SETTINGS ENDPOINTS
    # ==========================================
    print("\n Store Settings Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Store Settings",
        "GET", "/store/settings",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Subscription Plans",
        "GET", "/store/settings/subscription/plans",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Banks List",
        "GET", "/store/settings/banks",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get MoMo Providers",
        "GET", "/store/settings/momo-providers",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    # ==========================================
    # STORE WALLET ENDPOINTS
    # ==========================================
    print("\n Store Wallet Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Wallet",
        "GET", "/store/wallet",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Wallet Transactions",
        "GET", "/store/wallet/transactions",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    # ==========================================
    # STORE ANALYTICS ENDPOINTS
    # ==========================================
    print("\n Store Analytics Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Analytics Overview",
        "GET", "/store/analytics/overview",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Revenue Analytics",
        "GET", "/store/analytics/revenue",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Product Analytics",
        "GET", "/store/analytics/products",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Customer Analytics",
        "GET", "/store/analytics/customers",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Earnings",
        "GET", "/store/analytics/earnings",
        token=token,
        expected_status=200,
        skip_if="user_access_token"
    ))
    
    # ==========================================
    # ADMIN AUTH ENDPOINTS
    # ==========================================
    print("\n Admin Auth Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Admin Login",
        "POST", "/admin/auth/login",
        data={
            "email": "superadmin@campuzon.com",
            "password": "Admin@123456"
        },
        expected_status=200,
        extract={
            "admin_access_token": "success.data.accessToken",
            "admin_refresh_token": "success.data.refreshToken",
            "admin_id": "success.data.admin.id"
        }
    ))
    
    admin_token = tester.ctx.admin_access_token
    
    tester.print_result(tester.test(
        "Get Admin Profile",
        "GET", "/admin/auth/me",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    # ==========================================
    # ADMIN DASHBOARD ENDPOINTS
    # ==========================================
    print("\n Admin Dashboard Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Admin Dashboard",
        "GET", "/admin/dashboard",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Quick Stats",
        "GET", "/admin/quick-stats",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get System Health",
        "GET", "/admin/system-health",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    # ==========================================
    # ADMIN INSTITUTIONS ENDPOINTS
    # ==========================================
    print("\n Admin Institutions Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Institutions (Admin)",
        "GET", "/admin/institutions",
        token=admin_token,
        expected_status=200,
        extract={"institution_id": "success.data.institutions.0.id"},
        skip_if="admin_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Institution Stats",
        "GET", "/admin/institutions/stats",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    if tester.ctx.institution_id:
        tester.print_result(tester.test(
            "Get Institution by ID",
            "GET", f"/admin/institutions/{tester.ctx.institution_id}",
            token=admin_token,
            expected_status=200,
            skip_if="admin_access_token"
        ))
        
        tester.print_result(tester.test(
            "Get Institution Halls (Admin)",
            "GET", f"/admin/institutions/{tester.ctx.institution_id}/halls",
            token=admin_token,
            expected_status=200,
            skip_if="admin_access_token"
        ))
    
    # ==========================================
    # ADMIN USERS ENDPOINTS
    # ==========================================
    print("\n Admin Users Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Users (Admin)",
        "GET", "/admin/users",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get User Stats",
        "GET", "/admin/users/stats",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    if tester.ctx.user_id:
        tester.print_result(tester.test(
            "Get User by ID (Admin)",
            "GET", f"/admin/users/{tester.ctx.user_id}",
            token=admin_token,
            expected_status=200,
            skip_if="admin_access_token"
        ))
    
    # ==========================================
    # ADMIN STORES ENDPOINTS
    # ==========================================
    print("\n Admin Stores Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Stores (Admin)",
        "GET", "/admin/stores",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Pending Stores",
        "GET", "/admin/stores/pending",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Store Stats (Admin)",
        "GET", "/admin/stores/stats",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    # ==========================================
    # ADMIN DISPUTES ENDPOINTS
    # ==========================================
    print("\n Admin Disputes Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Disputes (Admin)",
        "GET", "/admin/disputes",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Open Disputes",
        "GET", "/admin/disputes/open",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    tester.print_result(tester.test(
        "Get Dispute Stats",
        "GET", "/admin/disputes/stats",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    # ==========================================
    # ADMIN MANAGEMENT ENDPOINTS
    # ==========================================
    print("\n Admin Management Endpoints")
    print("-"*40)
    
    tester.print_result(tester.test(
        "Get Admins",
        "GET", "/admin/admins",
        token=admin_token,
        expected_status=200,
        skip_if="admin_access_token"
    ))
    
    # ==========================================
    # SUMMARY
    # ==========================================
    tester.print_summary()
    
    return tester.results


if __name__ == "__main__":
    run_tests()
