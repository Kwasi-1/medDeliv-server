"""
Campuzon API Comprehensive Test Script
Tests ALL API endpoints from A to Z using seeded data
"""
from __future__ import annotations
import requests
import json
import time
import sys
from datetime import datetime
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from enum import Enum
from colorama import init, Fore, Style

# Initialize colorama for colored output
init()

# Configuration
BASE_URL = "https://test-api.campuzon.me/api/v1"
TIMEOUT = 30

# Test Credentials from Seeded Data
CREDENTIALS = {
    "super_admin": {"email": "superadmin@campuzon.com", "password": "Admin@123456"},
    "admin": {"email": "admin@campuzon.com", "password": "Admin@123456"},
    "support": {"email": "support@campuzon.com", "password": "Support@123456"},
    "store_owner_premium": {"email": "kofi.mensah@example.com", "password": "Test@123456"},
    "store_owner_basic": {"email": "ama.asante@example.com", "password": "Test@123456"},
    "store_owner_free": {"email": "efua.owusu@example.com", "password": "Test@123456"},
    "buyer": {"email": "kwame.boateng@example.com", "password": "Test@123456"},
    "unverified_user": {"email": "yaw.adjei@example.com", "password": "Test@123456"},
}


class TestStatus(Enum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    WARNING = "WARNING"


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
    # User tokens
    user_access_token: Optional[str] = None
    user_refresh_token: Optional[str] = None
    user_id: Optional[str] = None
    
    # Store owner tokens
    store_owner_token: Optional[str] = None
    store_owner_refresh: Optional[str] = None
    store_id: Optional[str] = None
    
    # Admin tokens
    admin_access_token: Optional[str] = None
    admin_refresh_token: Optional[str] = None
    admin_id: Optional[str] = None
    
    # Entity IDs discovered during tests
    product_id: Optional[str] = None
    product_store_id: Optional[str] = None
    order_id: Optional[str] = None
    conversation_id: Optional[str] = None
    message_id: Optional[str] = None
    institution_id: Optional[str] = None
    hall_id: Optional[str] = None
    review_id: Optional[str] = None
    wishlist_product_id: Optional[str] = None
    payout_account_id: Optional[str] = None
    notification_id: Optional[str] = None


class ComprehensiveAPITester:
    def __init__(self, base_url: str = BASE_URL):
        self.base_url = base_url
        self.results: List[TestResult] = []
        self.ctx = TestContext()
        self.session = requests.Session()
        self.total_tests = 0
        self.passed_tests = 0
        self.failed_tests = 0
        self.skipped_tests = 0
        self.warning_tests = 0
        
    def log(self, message: str, color: str = Fore.WHITE):
        """Print colored log message"""
        print(f"{color}{message}{Style.RESET_ALL}")
    
    def request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict] = None,
        headers: Optional[Dict] = None,
        token: Optional[str] = None,
        files: Optional[Dict] = None,
        params: Optional[Dict] = None
    ) -> requests.Response:
        """Make an HTTP request"""
        url = f"{self.base_url}{endpoint}"
        
        req_headers = {"Content-Type": "application/json"}
        if token:
            req_headers["Authorization"] = f"Bearer {token}"
        if headers:
            req_headers.update(headers)
        
        if files:
            req_headers.pop("Content-Type", None)
        
        start_time = time.time()
        
        try:
            if method.upper() == "GET":
                response = self.session.get(url, headers=req_headers, params=params, timeout=TIMEOUT)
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
        except Exception as e:
            # Create a mock response for connection errors
            class MockResponse:
                status_code = 0
                text = str(e)
                elapsed_time = time.time() - start_time
                def json(self):
                    return {"error": {"message": str(e)}}
            return MockResponse()

    def test(
        self,
        name: str,
        method: str,
        endpoint: str,
        data: Optional[Dict] = None,
        token: Optional[str] = None,
        params: Optional[Dict] = None,
        expected_status: int = 200,
        extract: Optional[Dict[str, str]] = None,
        skip_if: Optional[str] = None,
        allow_statuses: Optional[List[int]] = None
    ) -> TestResult:
        """Run a single test"""
        self.total_tests += 1
        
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
            self.skipped_tests += 1
            self.log(f"  {name}: SKIPPED ({skip_if} not available)", Fore.YELLOW)
            return result
        
        try:
            response = self.request(method, endpoint, data=data, token=token, params=params)
            response_time = getattr(response, 'elapsed_time', 0)
            
            # Determine test status
            valid_statuses = allow_statuses or [expected_status]
            if response.status_code in valid_statuses:
                status = TestStatus.PASSED
                message = "OK"
                self.passed_tests += 1
                self.log(f"  {name}: PASSED ({response.status_code}) [{response_time:.2f}s]", Fore.GREEN)
            elif response.status_code in [200, 201, 204]:
                status = TestStatus.WARNING
                message = f"Expected {expected_status}, got {response.status_code}"
                self.warning_tests += 1
                self.log(f"  {name}: WARNING - {message}", Fore.YELLOW)
            else:
                status = TestStatus.FAILED
                try:
                    error_data = response.json()
                    message = error_data.get('error', {}).get('message', response.text[:100])
                except:
                    message = response.text[:100] if response.text else "Unknown error"
                self.failed_tests += 1
                self.log(f"  {name}: FAILED ({response.status_code}) - {message}", Fore.RED)
            
            # Extract values if test passed or warning
            if status in [TestStatus.PASSED, TestStatus.WARNING] and extract:
                try:
                    resp_data = response.json()
                    for ctx_key, json_path in extract.items():
                        value = resp_data
                        for key in json_path.split('.'):
                            if isinstance(value, dict):
                                value = value.get(key)
                            elif isinstance(value, list) and key.isdigit():
                                value = value[int(key)] if len(value) > int(key) else None
                            else:
                                value = None
                                break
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
            self.failed_tests += 1
            self.log(f" {name}: FAILED - Connection refused", Fore.RED)
        except Exception as e:
            result = TestResult(
                name=name,
                endpoint=endpoint,
                method=method,
                status=TestStatus.FAILED,
                message=str(e)
            )
            self.failed_tests += 1
            self.log(f" {name}: FAILED - {str(e)}", Fore.RED)
        
        self.results.append(result)
        return result

    def section(self, title: str):
        """Print section header"""
        print()
        self.log(f"{'='*60}", Fore.CYAN)
        self.log(f"  {title}", Fore.CYAN)
        self.log(f"{'='*60}", Fore.CYAN)

    # ==================== PUBLIC AUTH TESTS ====================
    def test_public_auth(self):
        """Test public authentication endpoints"""
        self.section("PUBLIC AUTH ENDPOINTS")
        
        # Login with buyer account
        self.test(
            name="User Login (Buyer)",
            method="POST",
            endpoint="/auth/login",
            data=CREDENTIALS["buyer"],
            expected_status=200,
            extract={
                "user_access_token": "success.data.accessToken",
                "user_refresh_token": "success.data.refreshToken",
                "user_id": "success.data.user.id"
            }
        )
        
        # Refresh token
        self.test(
            name="Refresh User Token",
            method="POST",
            endpoint="/auth/refresh",
            data={"refreshToken": self.ctx.user_refresh_token},
            expected_status=200,
            skip_if="user_refresh_token"
        )
        
        # Login with store owner (Premium)
        self.test(
            name="User Login (Store Owner - Premium)",
            method="POST",
            endpoint="/auth/login",
            data=CREDENTIALS["store_owner_premium"],
            expected_status=200,
            extract={
                "store_owner_token": "success.data.accessToken",
                "store_owner_refresh": "success.data.refreshToken"
            }
        )
        
        # Forgot password (should return success even for non-existent email for security)
        self.test(
            name="Forgot Password Request",
            method="POST",
            endpoint="/auth/forgot-password",
            data={"email": "test@example.com"},
            expected_status=200,
            allow_statuses=[200, 404]  # May vary based on implementation
        )
        
        # Invalid login attempt
        self.test(
            name="Invalid Login (Wrong Password)",
            method="POST",
            endpoint="/auth/login",
            data={"email": CREDENTIALS["buyer"]["email"], "password": "wrongpassword"},
            expected_status=401
        )

    # ==================== PUBLIC PRODUCTS TESTS ====================
    def test_public_products(self):
        """Test public product endpoints"""
        self.section("PUBLIC PRODUCT ENDPOINTS")
        
        # Get all products
        self.test(
            name="Get All Products",
            method="GET",
            endpoint="/products",
            expected_status=200,
            extract={
                "product_id": "success.data.products.0.id",
                "product_store_id": "success.data.products.0.store.id"
            }
        )
        
        if not self.ctx.product_id:
            self.log("  ⚠ No public products found — store subscriptions may have expired. Re-run seed_data.py to refresh.", Fore.YELLOW)
        
        # Get products with category filter
        self.test(
            name="Get Products by Category (ELECTRONICS)",
            method="GET",
            endpoint="/products?category=ELECTRONICS",
            expected_status=200
        )
        
        # Get products with empty category
        self.test(
            name="Get Products by Category (Empty - BOOKS)",
            method="GET",
            endpoint="/products?category=BOOKS",
            expected_status=200
        )
        
        # Get products with search
        self.test(
            name="Search Products",
            method="GET",
            endpoint="/products?search=charger",
            expected_status=200
        )
        
        # Get products with price filter
        self.test(
            name="Get Products with Price Filter",
            method="GET",
            endpoint="/products?min_price=10&max_price=100",
            expected_status=200
        )
        
        # Get products with sorting
        self.test(
            name="Get Products Sorted by Price (Low to High)",
            method="GET",
            endpoint="/products?sort=price_low",
            expected_status=200
        )
        
        # Get featured products
        self.test(
            name="Get Featured Products",
            method="GET",
            endpoint="/products/featured",
            expected_status=200
        )
        
        # Get product categories
        self.test(
            name="Get Product Categories",
            method="GET",
            endpoint="/products/categories",
            expected_status=200
        )
        
        # Get single product
        self.test(
            name="Get Single Product",
            method="GET",
            endpoint=f"/products/{self.ctx.product_id}",
            expected_status=200,
            skip_if="product_id"
        )
        
        # Get product reviews
        self.test(
            name="Get Product Reviews",
            method="GET",
            endpoint=f"/products/{self.ctx.product_id}/reviews",
            expected_status=200,
            skip_if="product_id"
        )

    # ==================== PUBLIC STORES TESTS ====================
    def test_public_stores(self):
        """Test public store endpoints"""
        self.section("PUBLIC STORE ENDPOINTS")
        
        # Get all stores
        self.test(
            name="Get All Stores",
            method="GET",
            endpoint="/stores",
            expected_status=200,
            extract={"store_id": "success.data.stores.0.id"}
        )
        
        # Get store by slug
        self.test(
            name="Get Store by Slug",
            method="GET",
            endpoint="/stores/techhub-campus",
            expected_status=200
        )
        
        # Get store by ID
        self.test(
            name="Get Store by ID",
            method="GET",
            endpoint=f"/stores/{self.ctx.store_id}",
            expected_status=200,
            skip_if="store_id"
        )
        
        # Get store products
        self.test(
            name="Get Store Products",
            method="GET",
            endpoint=f"/stores/{self.ctx.store_id}/products",
            expected_status=200,
            skip_if="store_id"
        )
        
        # Get store reviews
        self.test(
            name="Get Store Reviews",
            method="GET",
            endpoint=f"/stores/{self.ctx.store_id}/reviews",
            expected_status=200,
            skip_if="store_id"
        )

    # ==================== USER PROFILE TESTS ====================
    def test_user_profile(self):
        """Test user profile endpoints"""
        self.section("USER PROFILE ENDPOINTS")
        
        # Get current user profile
        self.test(
            name="Get User Profile",
            method="GET",
            endpoint="/user/me",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="user_access_token"
        )
        
        # Update user profile
        self.test(
            name="Update User Profile",
            method="PATCH",
            endpoint="/user/me",
            token=self.ctx.user_access_token,
            data={"displayName": "Kwame Updated"},
            expected_status=200,
            skip_if="user_access_token"
        )
        
        # Get user activity
        self.test(
            name="Get User Activity",
            method="GET",
            endpoint="/user/me/activity",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="user_access_token"
        )
        
        # Get institutions
        self.test(
            name="Get All Institutions",
            method="GET",
            endpoint="/user/institutions",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="user_access_token",
            extract={"institution_id": "success.data.institutions.0.id"}
        )
        
        # Get halls for institution
        self.test(
            name="Get Institution Halls",
            method="GET",
            endpoint=f"/user/institutions/{self.ctx.institution_id}/halls",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="institution_id"
        )
        
        # Get available halls for user
        self.test(
            name="Get User Available Halls",
            method="GET",
            endpoint="/user/me/available-halls",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="user_access_token"
        )

    # ==================== WISHLIST TESTS ====================
    def test_wishlist(self):
        """Test wishlist endpoints"""
        self.section("WISHLIST ENDPOINTS")
        
        # Get wishlist
        self.test(
            name="Get Wishlist",
            method="GET",
            endpoint="/wishlist",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="user_access_token"
        )
        
        # Add to wishlist (only if we have a valid product_id)
        if self.ctx.product_id:
            self.test(
                name="Add Product to Wishlist",
                method="POST",
                endpoint="/wishlist",
                token=self.ctx.user_access_token,
                data={"productID": f'{self.ctx.product_id}'},
                expected_status=201,
                allow_statuses=[201, 409],  # 409 if already in wishlist
                skip_if="user_access_token"
            )
        else:
            self.log("  Add Product to Wishlist: SKIPPED (product_id not available)", Fore.YELLOW)
            self.skipped_tests += 1
            self.total_tests += 1
        
        # Check if product in wishlist
        self.test(
            name="Check Product in Wishlist",
            method="GET",
            endpoint=f"/wishlist/check/{self.ctx.product_id}",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="product_id"
        )
        
        # Remove from wishlist
        self.test(
            name="Remove Product from Wishlist",
            method="DELETE",
            endpoint=f"/wishlist/{self.ctx.product_id}",
            token=self.ctx.user_access_token,
            expected_status=200,
            allow_statuses=[200, 404],
            skip_if="product_id"
        )

    # ==================== CHAT TESTS ====================
    def test_chat(self):
        """Test chat/messaging endpoints"""
        self.section("CHAT ENDPOINTS")
        
        # Get conversations
        self.test(
            name="Get User Conversations",
            method="GET",
            endpoint="/chat/conversations",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="user_access_token",
            extract={"conversation_id": "success.data.conversations.0.id"}
        )
        
        # Start new conversation with store (requires productId)
        if self.ctx.product_id and self.ctx.store_id:
            self.test(
                name="Start New Conversation",
                method="POST",
                endpoint="/chat/conversations",
                token=self.ctx.user_access_token,
                data={
                    "productID": self.ctx.product_id,
                    "message": "Hello, I have a question about your products"
                },
                expected_status=201,
                allow_statuses=[200, 201, 409],  # 200 if conversation exists, 201 new, 409 conflict
                skip_if="user_access_token",
                extract={"conversation_id": "success.data.conversation.id"}
            )
        else:
            self.log("    Start New Conversation: SKIPPED (product_id or store_id not available)", Fore.YELLOW)
            self.skipped_tests += 1
            self.total_tests += 1
        
        # Get conversation messages
        self.test(
            name="Get Conversation Messages",
            method="GET",
            endpoint=f"/chat/conversations/{self.ctx.conversation_id}",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="conversation_id"
        )
        
        # Send message
        self.test(
            name="Send Message",
            method="POST",
            endpoint=f"/chat/conversations/{self.ctx.conversation_id}/messages",
            token=self.ctx.user_access_token,
            data={"content": "This is a test message"},
            expected_status=201,
            skip_if="conversation_id",
            extract={"message_id": "success.data.message.id"}
        )
        
        # Mark conversation as read
        self.test(
            name="Mark Conversation as Read",
            method="POST",
            endpoint=f"/chat/conversations/{self.ctx.conversation_id}/read",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="conversation_id"
        )
        
        # Get unread count
        self.test(
            name="Get Unread Message Count",
            method="GET",
            endpoint="/chat/unread-count",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="user_access_token"
        )

    # ==================== ORDER TESTS ====================
    def test_orders(self):
        """Test order endpoints"""
        self.section("ORDER ENDPOINTS (BUYER)")
        
        # Create an order so subsequent tests have an order_id
        if self.ctx.product_id and self.ctx.product_store_id:
            self.test(
                name="Create Order",
                method="POST",
                endpoint="/orders",
                token=self.ctx.user_access_token,
                data={
                    "storeID": self.ctx.product_store_id,
                    "items": [
                        {
                            "productID": self.ctx.product_id,
                            "quantity": 1
                        }
                    ],
                    "deliveryMethod": "pickup"
                },
                expected_status=201,
                allow_statuses=[201, 400, 403, 409],
                extract={"order_id": "success.data.order.id"},
                skip_if="user_access_token"
            )
        else:
            self.log("  Create Order: SKIPPED (product_id or product_store_id not available)", Fore.YELLOW)
            self.skipped_tests += 1
            self.total_tests += 1
        
        # Get buyer orders
        self.test(
            name="Get Buyer Orders",
            method="GET",
            endpoint="/orders",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="user_access_token",
            extract={"order_id": "success.data.orders.0.id"}
        )
        
        # Get single order
        self.test(
            name="Get Single Order",
            method="GET",
            endpoint=f"/orders/{self.ctx.order_id}",
            token=self.ctx.user_access_token,
            expected_status=200,
            allow_statuses=[200, 404],
            skip_if="order_id"
        )
        
        # Track order
        self.test(
            name="Track Order",
            method="GET",
            endpoint=f"/orders/{self.ctx.order_id}/track",
            token=self.ctx.user_access_token,
            expected_status=200,
            allow_statuses=[200, 404],
            skip_if="order_id"
        )

    # ==================== REVIEW TESTS ====================
    def test_reviews(self):
        """Test review endpoints"""
        self.section("REVIEW ENDPOINTS")
        
        # Get user's reviews
        self.test(
            name="Get My Reviews",
            method="GET",
            endpoint="/reviews/my-reviews",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="user_access_token"
        )
        
        # Get pending reviews
        self.test(
            name="Get Pending Reviews",
            method="GET",
            endpoint="/reviews/pending",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="user_access_token"
        )

    # ==================== STORE OWNER ENDPOINTS ====================
    def test_store_owner(self):
        """Test store owner endpoints"""
        self.section("STORE OWNER ENDPOINTS")
        
        # Get store products (as owner)
        self.test(
            name="Get My Store Products",
            method="GET",
            endpoint="/store/products",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token",
            extract={"product_id": "success.data.products.0.id"}
        )
        
        # Get single product (as owner)
        self.test(
            name="Get Single Product (Owner)",
            method="GET",
            endpoint=f"/store/products/{self.ctx.product_id}",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="product_id"
        )
        
        # Get store orders
        self.test(
            name="Get Store Orders",
            method="GET",
            endpoint="/store/orders",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get pending orders
        self.test(
            name="Get Pending Orders",
            method="GET",
            endpoint="/store/orders/pending",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get order stats
        self.test(
            name="Get Order Stats",
            method="GET",
            endpoint="/store/orders/stats",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get store disputes
        self.test(
            name="Get Store Disputes",
            method="GET",
            endpoint="/store/orders/disputes",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )

    # ==================== STORE SETTINGS TESTS ====================
    def test_store_settings(self):
        """Test store settings endpoints"""
        self.section("STORE SETTINGS ENDPOINTS")
        
        # Get store settings
        self.test(
            name="Get Store Settings",
            method="GET",
            endpoint="/store/settings",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get auto-responder settings
        self.test(
            name="Get Auto-Responder Settings",
            method="GET",
            endpoint="/store/settings/auto-responder",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get subscription plans
        self.test(
            name="Get Subscription Plans",
            method="GET",
            endpoint="/store/settings/subscription/plans",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get payout accounts
        self.test(
            name="Get Payout Accounts",
            method="GET",
            endpoint="/store/settings/payout-accounts",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token",
            extract={"payout_account_id": "success.data.accounts.0.id"}
        )
        
        # Get supported banks
        self.test(
            name="Get Supported Banks",
            method="GET",
            endpoint="/store/settings/banks",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get MoMo providers
        self.test(
            name="Get MoMo Providers",
            method="GET",
            endpoint="/store/settings/momo-providers",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )

    # ==================== STORE ANALYTICS TESTS ====================
    def test_store_analytics(self):
        """Test store analytics endpoints"""
        self.section("STORE ANALYTICS ENDPOINTS")
        
        # Get analytics overview
        self.test(
            name="Get Analytics Overview",
            method="GET",
            endpoint="/store/analytics/overview",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get revenue analytics
        self.test(
            name="Get Revenue Analytics",
            method="GET",
            endpoint="/store/analytics/revenue",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get product analytics
        self.test(
            name="Get Product Analytics",
            method="GET",
            endpoint="/store/analytics/products",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get customer analytics
        self.test(
            name="Get Customer Analytics",
            method="GET",
            endpoint="/store/analytics/customers",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get review analytics
        self.test(
            name="Get Review Analytics",
            method="GET",
            endpoint="/store/analytics/reviews",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get transaction history
        self.test(
            name="Get Transaction History",
            method="GET",
            endpoint="/store/analytics/transactions",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get payout history
        self.test(
            name="Get Payout History",
            method="GET",
            endpoint="/store/analytics/payouts",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get earnings summary
        self.test(
            name="Get Earnings Summary",
            method="GET",
            endpoint="/store/analytics/earnings",
            token=self.ctx.store_owner_token,
            expected_status=200,
            skip_if="store_owner_token"
        )
        
        # Get enterprise insights (should fail for non-enterprise)
        self.test(
            name="Get Enterprise Insights (Premium - Should Fail)",
            method="GET",
            endpoint="/store/analytics/enterprise/insights",
            token=self.ctx.store_owner_token,
            expected_status=403,
            skip_if="store_owner_token"
        )

    # ==================== ADMIN AUTH TESTS ====================
    def test_admin_auth(self):
        """Test admin authentication endpoints"""
        self.section("ADMIN AUTH ENDPOINTS")
        
        # Admin login
        self.test(
            name="Admin Login",
            method="POST",
            endpoint="/admin/auth/login",
            data=CREDENTIALS["super_admin"],
            expected_status=200,
            extract={
                "admin_access_token": "success.data.accessToken",
                "admin_refresh_token": "success.data.refreshToken",
                "admin_id": "success.data.admin.id"
            }
        )
        
        # Get admin profile
        self.test(
            name="Get Admin Profile",
            method="GET",
            endpoint="/admin/auth/me",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_access_token"
        )
        
        # Refresh admin token
        self.test(
            name="Refresh Admin Token",
            method="POST",
            endpoint="/admin/auth/refresh",
            data={"refreshToken": self.ctx.admin_refresh_token},
            expected_status=200,
            skip_if="admin_refresh_token"
        )
        
        # Invalid admin login
        self.test(
            name="Invalid Admin Login",
            method="POST",
            endpoint="/admin/auth/login",
            data={"email": "superadmin@campuzon.com", "password": "wrongpassword"},
            expected_status=401
        )

    # ==================== ADMIN STORE MANAGEMENT TESTS ====================
    def test_admin_stores(self):
        """Test admin store management endpoints"""
        self.section("ADMIN STORE MANAGEMENT")
        
        # Get all stores
        self.test(
            name="Admin: Get All Stores",
            method="GET",
            endpoint="/admin/stores",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_access_token",
            extract={"store_id": "success.data.stores.0.id"}
        )
        
        # Get pending stores
        self.test(
            name="Admin: Get Pending Stores",
            method="GET",
            endpoint="/admin/stores/pending",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_access_token"
        )
        
        # Get store details
        self.test(
            name="Admin: Get Store Details",
            method="GET",
            endpoint=f"/admin/stores/{self.ctx.store_id}",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="store_id"
        )
        
        # Get store products
        self.test(
            name="Admin: Get Store Products",
            method="GET",
            endpoint=f"/admin/stores/{self.ctx.store_id}/products",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="store_id"
        )
        
        # Get store stats
        self.test(
            name="Admin: Get Store Stats",
            method="GET",
            endpoint="/admin/stores/stats",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_access_token"
        )

    # ==================== ADMIN USER MANAGEMENT TESTS ====================
    def test_admin_users(self):
        """Test admin user management endpoints"""
        self.section("ADMIN USER MANAGEMENT")
        
        # Get all users
        self.test(
            name="Admin: Get All Users",
            method="GET",
            endpoint="/admin/users",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_access_token"
        )

    # ==================== ADMIN INSTITUTION MANAGEMENT TESTS ====================
    def test_admin_institutions(self):
        """Test admin institution management endpoints"""
        self.section("ADMIN INSTITUTION MANAGEMENT")
        
        # Get all institutions
        self.test(
            name="Admin: Get All Institutions",
            method="GET",
            endpoint="/admin/institutions",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_access_token",
            extract={"institution_id": "success.data.institutions.0.id"}
        )
        
        # Get institution details
        self.test(
            name="Admin: Get Institution Details",
            method="GET",
            endpoint=f"/admin/institutions/{self.ctx.institution_id}",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="institution_id"
        )
        
        # Get institution halls
        self.test(
            name="Admin: Get Institution Halls",
            method="GET",
            endpoint=f"/admin/institutions/{self.ctx.institution_id}/halls",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="institution_id",
            extract={"hall_id": "success.data.halls.0.id"}
        )
        
        # Get institution stats
        self.test(
            name="Admin: Get Institution Stats",
            method="GET",
            endpoint="/admin/institutions/stats",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_access_token"
        )

    # ==================== ADMIN MANAGEMENT TESTS ====================
    def test_admin_management(self):
        """Test admin management endpoints"""
        self.section("ADMIN MANAGEMENT (SUPER ADMIN)")
        
        # Get all admins
        self.test(
            name="Super Admin: Get All Admins",
            method="GET",
            endpoint="/admin/admins",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_access_token"
        )
        
        # Get admin details
        self.test(
            name="Super Admin: Get Admin Details",
            method="GET",
            endpoint=f"/admin/admins/{self.ctx.admin_id}",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_id"
        )
        
        # Get admin activity
        self.test(
            name="Super Admin: Get Admin Activity",
            method="GET",
            endpoint=f"/admin/admins/{self.ctx.admin_id}/activity",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_id"
        )

    # ==================== BACKGROUND TASKS TESTS ====================
    def test_admin_tasks(self):
        """Test admin background task endpoints"""
        self.section("ADMIN BACKGROUND TASKS")
        
        # Check subscriptions
        self.test(
            name="Admin: Check Subscriptions Task",
            method="POST",
            endpoint="/admin/admins/tasks/subscriptions/check",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_access_token"
        )
        
        # Check featured products
        self.test(
            name="Admin: Check Featured Products Task",
            method="POST",
            endpoint="/admin/admins/tasks/featured/check",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_access_token"
        )

    # ==================== LOGOUT TESTS ====================
    def test_logout(self):
        """Test logout endpoints"""
        self.section("LOGOUT ENDPOINTS")
        
        # User logout
        self.test(
            name="User Logout",
            method="POST",
            endpoint="/auth/logout",
            token=self.ctx.user_access_token,
            expected_status=200,
            skip_if="user_access_token"
        )
        
        # Admin logout
        self.test(
            name="Admin Logout",
            method="POST",
            endpoint="/admin/auth/logout",
            token=self.ctx.admin_access_token,
            expected_status=200,
            skip_if="admin_access_token"
        )

    def run_all_tests(self):
        """Run all test suites"""
        print()
        self.log("=" * 70, Fore.MAGENTA)
        self.log("   CAMPUZON API COMPREHENSIVE TEST SUITE", Fore.MAGENTA)
        self.log(f"   Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", Fore.MAGENTA)
        self.log(f"   Base URL: {self.base_url}", Fore.MAGENTA)
        self.log("=" * 70, Fore.MAGENTA)
        
        start_time = time.time()
        
        # Run test suites in order
        try:
            # Public endpoints (no auth)
            self.test_public_auth()
            self.test_public_products()
            self.test_public_stores()
            
            # Authenticated user endpoints
            self.test_user_profile()
            self.test_wishlist()
            self.test_chat()
            self.test_orders()
            self.test_reviews()
            
            # Store owner endpoints
            self.test_store_owner()
            self.test_store_settings()
            self.test_store_analytics()
            
            # Admin endpoints
            self.test_admin_auth()
            self.test_admin_stores()
            self.test_admin_users()
            self.test_admin_institutions()
            self.test_admin_management()
            self.test_admin_tasks()
            
            # Logout (cleanup)
            self.test_logout()
            
        except KeyboardInterrupt:
            self.log("\n\n  Tests interrupted by user", Fore.YELLOW)
        except Exception as e:
            self.log(f"\n\n Test suite error: {str(e)}", Fore.RED)
        
        elapsed_time = time.time() - start_time
        
        # Print summary
        self.print_summary(elapsed_time)
    
    def print_summary(self, elapsed_time: float):
        """Print test summary"""
        print()
        self.log("=" * 70, Fore.MAGENTA)
        self.log("   TEST SUMMARY", Fore.MAGENTA)
        self.log("=" * 70, Fore.MAGENTA)
        print()
        
        pass_rate = (self.passed_tests / self.total_tests * 100) if self.total_tests > 0 else 0
        
        self.log(f"   Total Tests:    {self.total_tests}", Fore.WHITE)
        self.log(f"    Passed:      {self.passed_tests}", Fore.GREEN)
        self.log(f"  Failed:      {self.failed_tests}", Fore.RED)
        self.log(f"     Skipped:     {self.skipped_tests}", Fore.YELLOW)
        self.log(f"     Warnings:    {self.warning_tests}", Fore.YELLOW)
        print()
        self.log(f"   Pass Rate:      {pass_rate:.1f}%", Fore.CYAN)
        self.log(f"   Duration:       {elapsed_time:.2f}s", Fore.CYAN)
        print()
        
        # Print failed tests
        failed = [r for r in self.results if r.status == TestStatus.FAILED]
        if failed:
            self.log("   FAILED TESTS:", Fore.RED)
            for r in failed:
                self.log(f"   • {r.name}: {r.message}", Fore.RED)
        
        print()
        self.log("=" * 70, Fore.MAGENTA)
        
        # Return exit code
        return 0 if self.failed_tests == 0 else 1


def main():
    """Main entry point"""
    tester = ComprehensiveAPITester()
    exit_code = tester.run_all_tests()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
