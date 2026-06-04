# REPURPOSE_GUIDE.md
## Campuzon → HeadlessPOS: AI-Assisted Restructuring Brief

**Purpose:** This document is written for an AI model (or developer) tasked with restructuring the `test-server` (Campuzon) codebase into the HeadlessPOS backend. It is a technical brief — not a proposal. Read it before touching any code.

---

## 1. What Campuzon Is

**Campuzon** is a campus-focused, eBay-style multi-vendor ecommerce platform for Ghanaian university students. Key traits:

- **Framework:** Flask (Python), PostgreSQL via SQLAlchemy ORM, Redis for cache and WebSocket
- **Architecture:** Single-user-type marketplace — students can be both buyers and sellers. One `User` table serves both roles.
- **Auth:** JWT (access + refresh tokens), role-based via decorators (`store_owner_required`, `admin_required`, etc.)
- **Payments:** Paystack (GHS, card + mobile money), escrow system, wallet per store, Paystack payout to mobile money/bank
- **Infra:** Flask blueprints, Cloudinary for image uploads, APScheduler for background tasks, Firebase FCM for push, SocketIO for real-time chat/notifications, Sentry for error tracking, Docker + Gunicorn/wsgi ready
- **Route groups:** `public/`, `custom/` (buyer-facing), `store/` (seller-facing), `admin/`

**Campuzon-specific concepts to strip out:**
- `Institution`, `Hall`, `HallType` — campus/university context, irrelevant to HeadlessPOS
- `UserRole.STUDENT`, `UserRole.SELLER` — replace with HeadlessPOS user model
- Campus delivery logic (hall-based addresses, GPS coordinates for dormitories)
- `SubscriptionPlan` tiers (Campuzon-specific feature gating)
- Platform escrow / buyer protection model (keep the Paystack integration, discard the escrow-hold logic)
- `chat` module (SocketIO-based buyer-seller chat) — not needed in HeadlessPOS Phase 1
- Firebase FCM push notifications — optional, deprioritise
- Dispute / refund workflow — out of scope for Phase 1

---

## 2. What HeadlessPOS Is

**HeadlessPOS** is a multi-tenant, headless ecommerce + point-of-sale backend built for Ghanaian SMEs. It serves two kinds of businesses: those running a physical shop (POS), an online store, or both — unified through a single backend.

### The three-phase product:

| Phase | What it is |
|-------|-----------|
| **Phase 1** | Multi-tenant backend: tenant management, product/inventory, orders, Paystack checkout |
| **Phase 2** | Admin portal UI + POS interface (separate frontend, not this repo) |
| **Phase 3** | AI-powered storefront generator (Anthropic API + Vercel Deploy API) — internal agency tool |

**This repurpose task covers Phase 1 only.** You are building the backend engine that Phases 2 and 3 plug into.

---

## 3. Core Architecture Difference

### Campuzon (what it is)
```
User (student/seller) → Store → Products → Orders
```
Single deployment. All stores are on the same domain. User IS the tenant.

### HeadlessPOS (what you're building)
```
Tenant → (Staff Users + Customer Users) → Store → Products → Orders
         ↑
   Identified by tenant_id + API key
```
**Multi-tenant.** Every business is a `Tenant`. All database queries are scoped to `tenant_id`. Staff (admin, cashier) and customers are separate user types with separate JWT scopes.

---

## 4. Multi-Tenancy Pattern — The Most Important Thing

Every model that holds business data must carry `tenant_id`. No exceptions.

### The pattern to enforce:

```python
# Every data model gets this
tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)

# Every query gets scoped
Product.query.filter_by(tenant_id=g.current_tenant.id, ...)
```

### Tenant identification at the request level:
- **Storefront API calls** → identified by `X-API-Key` header (per-tenant key, hashed in DB)
- **Staff/POS calls** → identified by JWT that embeds `tenant_id` in the payload
- **Platform admin calls** → superadmin JWT, no tenant scope

Create a `get_current_tenant()` function (similar to how Campuzon's `g.current_user` works) that runs early in the request cycle and sets `g.current_tenant`.

---

## 5. Model Mapping: What Survives, What Changes, What's New

### KEEP (with modifications)

| Campuzon model | HeadlessPOS equivalent | Key changes |
|---------------|----------------------|-------------|
| `Store` | `Tenant` | Rename. Remove `ownerID` FK to User (owner is a `StaffUser`). Add `api_key_hash`, `api_key_prefix`. Remove `institution_id`, `status=PENDING` approval flow |
| `Product` | `Product` | Add `tenant_id`. Add `sku` field (critical for POS barcode scanning). Replace `storeID` FK with `tenant_id`. Keep `quantity`, `price`, `images`, `category`, `status` |
| `Order` | `Order` | Add `tenant_id`. Add `channel` field: `ENUM('online', 'pos')`. Online orders need customer linkage; POS orders may be anonymous (walk-in). Keep `OrderItem`, `DeliveryMethod` |
| `Transaction` | `Transaction` | Add `tenant_id`. Keep Paystack reference fields. Add `payment_method` field: `card`, `mobile_money`, `cash` (POS needs cash) |
| `Account` | `Account` | Keep as-is. Paystack payout accounts for tenants |
| `Wallet` + `WalletTransaction` | `Wallet` + `WalletTransaction` | Add `tenant_id`. Keep structure |
| `Admin` | `PlatformAdmin` | Rename for clarity. Keep `AdminRole` enum. This is the platform superadmin — NOT the tenant's own staff |
| `Notification` | `Notification` | Add `tenant_id`. Keep structure |
| `Review` | `Review` | Add `tenant_id`. Keep structure |

### REMOVE (Campuzon-specific, not needed)

| Model | Reason |
|-------|--------|
| `Institution` | Campus context |
| `Hall` | Campus context |
| `Address` (hall-based) | Replace with simple address string for delivery |
| `UserActivity` | Can re-add later if needed |
| `UserSession` (device tracking) | Simplify for Phase 1 |
| `Escrow` | Remove escrow hold logic; keep Paystack webhook verification |
| `Dispute` | Out of scope Phase 1 |
| `PlatformRevenue` | Out of scope Phase 1 |
| `Wishlist` | Out of scope Phase 1 |
| `ProductView` | Nice-to-have, defer |
| `Subscription` / `SubscriptionPlan` | Replace with simpler `plan` field on `Tenant` if needed |
| `PaymentMethod` (saved cards) | Defer to Phase 2 |

### NEW (HeadlessPOS-specific)

| New model | Purpose |
|-----------|---------|
| `Tenant` | Core multi-tenancy model. Fields: `id`, `business_name`, `slug`, `api_key_hash`, `api_key_prefix`, `plan`, `is_active`, `date_created` |
| `StaffUser` | Tenant's own staff. Fields: `id`, `tenant_id`, `email`, `hPassword`, `role` (`ENUM: owner, manager, cashier`), `is_active`, JWT scope: `staff` |
| `Customer` | Customers of a specific tenant's online store. Fields: `id`, `tenant_id`, `email`, `hPassword`, `first_name`, `last_name`. JWT scope: `customer` |
| `POSTransaction` | A POS-specific record for in-store sales. Links to `Order` with `channel='pos'`. Fields: `id`, `tenant_id`, `order_id`, `cashier_id` (FK → `StaffUser`), `payment_method` (`cash`/`mobile_money`/`card`), `amount_tendered`, `change_given` |
| `StorefrontDeployment` | Phase 3. Records generated storefronts. Fields: `id`, `tenant_id`, `vercel_url`, `template_id`, `ai_generated_content` (JSON), `deployed_at` |

---

## 6. Authentication Model

Campuzon has one token type for users. HeadlessPOS needs **three distinct JWT scopes**:

### Scope 1 — Staff JWT (`scope: "staff"`)
- Issued on staff login (`POST /api/v1/auth/staff/login`)
- Payload includes: `sub` (staff_user_id), `tenant_id`, `role` (owner/manager/cashier), `scope: "staff"`
- Used for: admin portal, POS terminal, inventory management
- Cashier token: role `cashier` → can only access POS endpoints
- Owner/manager token: full access to tenant's routes

### Scope 2 — Customer JWT (`scope: "customer"`)
- Issued on customer login (`POST /api/v1/auth/customer/login`)
- Payload includes: `sub` (customer_id), `tenant_id`, `scope: "customer"`
- Used for: storefront API (browse, cart, checkout, order history)
- Always scoped to ONE tenant — a customer of Tenant A cannot authenticate against Tenant B's storefront

### Scope 3 — Platform Admin JWT (`scope: "platform_admin"`)
- Issued on platform admin login (`POST /api/v1/platform/auth/login`)
- Payload includes: `sub` (admin_id), `role`, `scope: "platform_admin"`
- No `tenant_id` — cross-tenant access
- Used for: platform management dashboard

### API Key (Storefront identification)
- Not a JWT — a static key per tenant
- Sent as `X-API-Key: hpos_live_xxxxxxxxxxxx` header on storefront API calls
- Hashed with SHA-256 before storage (never store plaintext)
- Identifies which tenant the storefront belongs to before any customer auth check

### Auth decorator pattern (adapt from Campuzon's `store_owner_required`):

```python
# Campuzon pattern to adapt:
def store_owner_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = extract_token(request)
        payload = TokenManager.verify_token(token)
        user = User.query.get(payload['sub'])
        g.current_user = user
        return f(*args, **kwargs)
    return decorated

# HeadlessPOS equivalent — create three decorators:
def staff_required(roles=None):         # checks scope='staff', optionally checks role
def customer_required():                 # checks scope='customer', sets g.current_customer
def platform_admin_required(roles=None): # checks scope='platform_admin'

# Plus one for API key:
def storefront_api_key_required():       # extracts X-API-Key, hashes it, finds Tenant
                                         # sets g.current_tenant
```

---

## 7. Route Structure

Campuzon's route groups map to HeadlessPOS like this:

| Campuzon | HeadlessPOS | Auth | Notes |
|----------|------------|------|-------|
| `routes/public/auth.py` | `routes/auth/staff.py` | None | Staff login/register |
| — | `routes/auth/customer.py` | None | Customer login/register (per tenant) |
| `routes/store/products.py` | `routes/tenant/products.py` | `staff_required` | Tenant product CRUD |
| `routes/store/orders.py` | `routes/tenant/orders.py` | `staff_required` | Tenant order management |
| `routes/store/dashboard.py` | `routes/tenant/dashboard.py` | `staff_required` | Tenant analytics |
| `routes/store/settings.py` | `routes/tenant/settings.py` | `staff_required(roles=['owner'])` | Tenant config |
| `routes/store/wallet.py` | `routes/tenant/wallet.py` | `staff_required` | Payouts |
| — | `routes/pos/transactions.py` | `staff_required(roles=['cashier','manager','owner'])` | POS in-store sales |
| — | `routes/pos/products.py` | `staff_required` | POS product lookup by SKU |
| `routes/custom/orders.py` | `routes/storefront/orders.py` | `customer_required` | Customer order history |
| `routes/public/products.py` | `routes/storefront/products.py` | `storefront_api_key_required` | Public product browse |
| `routes/admin/` | `routes/platform/` | `platform_admin_required` | Platform management |
| — | `routes/platform/tenants.py` | `platform_admin_required` | Tenant CRUD |
| — | `routes/platform/generate.py` | `platform_admin_required` | Phase 3: storefront generation |

---

## 8. What to Keep from Campuzon Helpers

### KEEP — these are reusable as-is or near as-is:

| File | What it does | Action |
|------|-------------|--------|
| `helpers/extensions/database.py` | SQLAlchemy `db` instance | Keep exactly |
| `helpers/extensions/cache.py` | Flask-Caching with Redis | Keep exactly |
| `helpers/custom/payment_service.py` | Paystack transactions, verify, transfer | Keep. Remove escrow-specific methods. Add `cash` payment path for POS |
| `helpers/custom/file_upload.py` | Cloudinary image upload | Keep exactly |
| `helpers/custom/email_service.py` | ZeptoMail SMTP | Keep. Update sender addresses (campuzon.me → your domain) |
| `helpers/custom/utils.py` | `validate_uuid`, `generate_slug`, `sanitize_input` | Keep exactly |
| `helpers/custom/wallet_service.py` | Wallet debit/credit logic | Keep, adapt for tenant context |
| `security/auth.py` (TokenManager, PasswordSecurity) | JWT generation/verification, password hashing | Keep. Add `tenant_id` to token payload. Add new scopes. |
| `settings/config.py` | Environment config | Keep structure. Remove campus-specific keys. Add `ANTHROPIC_API_KEY`, `VERCEL_API_TOKEN` |
| `messages/responses.py` | Standardised response helpers | Keep exactly |

### REMOVE or DEFER:

| File | Reason |
|------|--------|
| `helpers/extensions/websocket.py` + `models/chat.py` | SocketIO chat — defer |
| `helpers/extensions/firebase.py` | Push notifications — defer |
| `helpers/custom/sms_service.py` | SMS — optional, defer |
| `helpers/custom/push_service.py` | Firebase push — defer |
| `helpers/extensions/scheduler.py` | APScheduler background tasks — keep the extension, remove campus-specific scheduled jobs |
| `helpers/custom/totp_service.py` | 2FA — defer to Phase 2 |

---

## 9. The POS Module (New, No Campuzon Equivalent)

The POS is the key feature that doesn't exist in Campuzon. Build it fresh:

### What the POS does:
1. **Product lookup by SKU** — cashier scans barcode or types SKU, backend returns product
2. **Build cart** — add items, quantities
3. **Process sale** — deduct inventory, create Order with `channel='pos'`, create POSTransaction
4. **Payment methods** — cash (change calculation), MTN MoMo (Paystack), card (Paystack)
5. **Receipt** — return receipt data (JSON) that the POS UI renders/prints

### Key POS endpoints to build:

```
GET  /api/v1/pos/products/lookup?sku=SKU123       → product details + stock
POST /api/v1/pos/transactions                     → process sale, deduct inventory, create order
GET  /api/v1/pos/transactions/:id/receipt         → receipt data
GET  /api/v1/pos/transactions?date=2025-05-27     → transaction history for cashier
```

### Inventory rules:
- When a POS sale completes → `product.quantity -= quantity_sold`
- When an online order is placed → same deduction
- Both go through the same inventory deduction function — not two separate code paths

---

## 10. Paystack Integration Changes

Campuzon's `PaymentService` is excellent and mostly reusable. The key changes:

### What stays:
- `initialize_transaction()` — online checkout
- `verify_transaction()` — webhook verification (HMAC-SHA512)
- `initialize_transfer()` / `verify_transfer()` — payout to mobile money/bank

### What changes:
- Remove escrow hold logic (`ESCROW_HOLD_HOURS`, auto-release scheduler job)
- Add `cash` payment path for POS (no Paystack needed — just record the amount)
- Webhook endpoint: `POST /api/v1/webhooks/paystack` — keep the HMAC-SHA512 signature check, remove escrow-specific event handling

### Paystack webhook events to handle:
- `charge.success` → mark order as paid, trigger fulfilment
- `transfer.success` → mark payout as completed
- `transfer.failed` → mark payout as failed, notify tenant

---

## 11. Database Schema Key Decisions

### Tenant isolation approach: **shared schema, tenant_id column**
Do NOT use separate schemas or separate databases per tenant. This is the correct approach for Phase 1.

Every table that holds tenant business data gets:
```python
tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
```

Tables that are tenant-scoped (add `tenant_id`):
`products`, `orders`, `order_items`, `transactions`, `pos_transactions`, `customers`, `staff_users`, `accounts`, `wallets`, `wallet_transactions`, `notifications`, `reviews`

Tables that are platform-level (no `tenant_id`):
`tenants`, `platform_admins`, `storefront_deployments`

### Index strategy (critical for multi-tenant performance):
```python
# Composite index on every tenant-scoped table:
Index('ix_product_tenant_status', 'tenant_id', 'status')
Index('ix_order_tenant_created', 'tenant_id', 'date_created')
# etc.
```

---

## 12. Config Changes

In `settings/config.py`, add:

```python
# HeadlessPOS additions
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")           # Phase 3: site generator
VERCEL_API_TOKEN = os.getenv("VERCEL_API_TOKEN")             # Phase 3: deploy API
VERCEL_TEAM_ID = os.getenv("VERCEL_TEAM_ID", None)          # Phase 3: optional

# API key config
API_KEY_PREFIX = "hpos_live_"                                 # prefix for tenant API keys
API_KEY_LENGTH = 32                                           # bytes of entropy

# Remove campus-specific:
# BUYER_PLATFORM_FEE_PERCENT
# SELLER_COMMISSION_PERCENT
# ESCROW_HOLD_HOURS
# DISPUTE_WINDOW_HOURS
# AUTO_CONFIRM_DAYS
```

Update these in `.env`:
- `APP_NAME` → `HeadlessPOS`
- Mail sender addresses → your domain
- `SMS_SENDER_ID` → `HeadlessPOS`

---

## 13. File & Folder Rename Map

```
campuzon-backend/          →  headlesspos-backend/
  app.py                   →  app.py  (update app name, remove campus-specific init calls)
  models/
    users.py               →  models/users.py  (keep User base but restructure — see Section 5)
    store.py               →  models/tenants.py
    operations.py          →  models/operations.py  (keep, add tenant_id, add POS models)
    admin.py               →  models/platform.py  (rename Admin → PlatformAdmin)
    chat.py                →  REMOVE (defer)
  routes/
    public/auth.py         →  routes/auth/staff.py + routes/auth/customer.py
    public/products.py     →  routes/storefront/products.py
    public/stores.py       →  routes/storefront/store_info.py
    custom/orders.py       →  routes/storefront/orders.py
    custom/profile.py      →  routes/storefront/profile.py
    custom/reviews.py      →  routes/storefront/reviews.py
    custom/chat.py         →  REMOVE
    custom/notifications.py →  routes/storefront/notifications.py
    custom/wishlist.py     →  REMOVE
    store/products.py      →  routes/tenant/products.py
    store/orders.py        →  routes/tenant/orders.py
    store/dashboard.py     →  routes/tenant/dashboard.py
    store/settings.py      →  routes/tenant/settings.py
    store/wallet.py        →  routes/tenant/wallet.py
    store/analytics.py     →  routes/tenant/analytics.py
    admin/                 →  routes/platform/
    NEW                    →  routes/pos/transactions.py
    NEW                    →  routes/pos/products.py
    NEW                    →  routes/platform/tenants.py
    NEW (Phase 3)          →  routes/platform/generate.py
```

---

## 14. Step-by-Step Repurpose Order

Do this in sequence. Each step should be a clean, testable state before moving to the next.

1. **Clone repo, set up env** — copy `settings/config.py`, update `.env`, rename app references from `campuzon` to `headlesspos`
2. **New models first** — create `Tenant`, `StaffUser`, `Customer`, `POSTransaction` in new files. Keep all existing models alongside for now.
3. **Add `tenant_id` to existing models** — `Product`, `Order`, `OrderItem`, `Transaction`, `Wallet`, `WalletTransaction`, `Notification`. Add composite indexes.
4. **Remove campus models** — delete `Institution`, `Hall`, `Address` (hall-based). Remove FK references.
5. **Auth rewrite** — update `security/auth.py` to support three scopes. Add `tenant_id` to JWT payload for staff and customer tokens. Add API key verification decorator.
6. **Update `app.py`** — remove campus-specific init calls (Firebase optional, SMS optional). Register new blueprints.
7. **Port routes group by group** — start with `routes/auth/`, then `routes/tenant/`, then `routes/storefront/`, then `routes/platform/`
8. **Build POS routes** — `routes/pos/` is entirely new; no Campuzon equivalent
9. **Paystack webhook cleanup** — remove escrow event handlers, keep `charge.success` and transfer events
10. **Smoke test** — create a tenant, create a staff user, issue a staff JWT, create a product, place a POS order
11. **Phase 3 stub** — add `StorefrontDeployment` model and empty `routes/platform/generate.py` blueprint (implement in Phase 3 weeks)

---

## 15. What the Proposal Says Phase 1 Delivers (for alignment)

The submitted HeadlessPOS proposal (updated May 2025) lists these Phase 1 deliverables:

- Multi-tenant backend with complete tenant isolation
- Tenant registration and API key provisioning
- Product and inventory management API
- Dual-channel order processing (online + POS)
- Paystack payment integration (card, MoMo, AirtelTigo)
- Staff and customer authentication (JWT with role scopes)
- Admin portal API (platform management)
- Webhook handling for payment events

Everything in this guide maps to those deliverables. Do not build beyond Phase 1 scope in this repurpose pass — Phase 3 (Anthropic API + Vercel deploy) is stubbed, not implemented.

---

*Guide written: May 2026. Based on codebase at https://github.com/Kwasi-1/test-server.git*
