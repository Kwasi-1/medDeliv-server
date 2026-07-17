# MedDeliv Repurpose Guide
## HeadlessPOS → MedDeliv: AI-Prompt Playbook

> **Context:** You have already repurposed the Campuzon codebase into HeadlessPOS (server = `medDeliv-server`, tenant admin frontend = `medDeliv-frontend`). Both codebases are structurally correct for a generic multi-tenant POS + ecommerce platform. This guide converts them into **MedDeliv** — a multi-tenant pharmacy ecommerce marketplace where pharmacies are tenants and students/consumers are customers buying medicines online.
>
> The big idea: HeadlessPOS is the **engine**. MedDeliv is a **vertical skin** on top of it, adding pharmacy-specific data models, a consumer-facing storefront marketplace, and Ghanaian university campus launch context.

---

## What Changes vs. What Stays

### ✅ KEEP (reuse as-is)

- All backend models: `Tenant`, `StaffUser`, `Customer`, `Product`, `Order`, `POSTransaction`, `Shift`, `Wallet`, `Expense`, etc.
- Auth system: Staff JWT, Customer JWT, Platform Admin JWT, API key
- All tenant management routes (`/api/v1/tenant/*`)
- All POS routes (`/api/v1/pos/*`)
- All platform admin routes (`/api/v1/platform/*`)
- The `medDeliv-frontend` (tenant admin + POS dashboard) — this IS the pharmacy management portal
- Paystack integration

### 🔄 RENAME / REBRAND

| HeadlessPOS term | MedDeliv term |
|------------------|---------------|
| `Tenant` (in UI) | `Pharmacy` / `Partner Pharmacy` |
| `Product` (in UI) | `Medication` / `Medicine` |
| `Customer` | `Patient` / `Customer` |
| `StaffUser` | `Pharmacy Staff` |
| `hpos_live_` (API key prefix) | `mdeliv_live_` |
| Platform name | `MedDeliv` |
| App title | `MedDeliv — Campus Pharmacy` |

### 🆕 NEW (MedDeliv-specific additions)

1. **Pharmacy product extensions** — dosage form, strength, requires prescription flag, drug category
2. **Prescription upload** — customer uploads prescription image before checkout of Rx items
3. **Consumer storefront marketplace** — multi-pharmacy browsing (like eBay for pharmacies)
4. **Campus delivery** — university + hall selection for delivery (UG, KNUST, UCC, UDS, Ashesi at launch)
5. **Consumer frontend** — new `medDeliv-storefront` app (React, separate from the admin)
6. **Drug category taxonomy** — structured categories vs. generic product categories
7. **`MarketplaceCustomer` model** — platform-wide customer accounts (not tenant-scoped)
8. **Platform-managed delivery rates** — MedDeliv admin sets fees per university zone, not per pharmacy

---

## Codebase Map

```
medDeliv-server/          ← Flask backend (already repurposed HeadlessPOS)
medDeliv-frontend/        ← Tenant admin + POS (already repurposed HeadlessPOS)
medDeliv-storefront/      ← NEW: Consumer-facing marketplace (to be built)
```

> The guide is split into three phases:
> - **Phase A** — Server extensions (pharmacy-specific models + routes)
> - **Phase B** — Admin frontend rebrand + pharmacy-specific fields
> - **Phase C** — Consumer storefront (new codebase)

---

---

# PHASE A — SERVER EXTENSIONS

## A-1 · Add Pharmacy-Specific Product Fields

> **Why:** A medicine product needs more structured metadata than a generic retail product — dosage form, strength, prescription requirement. The `Product` model already exists; we're extending it.

**What to add to `models/inventory.py` (or `models/products.py` — wherever `Product` lives):**

```python
class DosageForm(Enum):
    TABLET      = "tablet"
    CAPSULE     = "capsule"
    SYRUP       = "syrup"
    INJECTION   = "injection"
    CREAM       = "cream"
    DROPS       = "drops"
    INHALER     = "inhaler"
    SUPPOSITORY = "suppository"
    PATCH       = "patch"
    OTHER       = "other"

class DrugCategory(Enum):
    ANALGESICS        = "analgesics"
    ANTIBIOTICS       = "antibiotics"
    ANTIMALARIALS     = "antimalarials"
    ANTIFUNGALS       = "antifungals"
    VITAMINS          = "vitamins"
    ANTIHYPERTENSIVES = "antihypertensives"
    ANTIDIABETICS     = "antidiabetics"
    ANTIHISTAMINES    = "antihistamines"
    SKINCARE          = "skincare"
    FAMILY_PLANNING   = "family_planning"
    GENERAL_OTC       = "general_otc"
    OTHER             = "other"

# New columns to add to the existing Product model:
dosage_form      = Column(SQLEnum(DosageForm), nullable=True)
strength         = Column(String(50), nullable=True)   # e.g. "500mg", "250mg/5ml"
drug_category    = Column(SQLEnum(DrugCategory), nullable=True)
requires_rx      = Column(Boolean, nullable=False, default=False)  # True = prescription required
manufacturer     = Column(String(150), nullable=True)
nafdac_number    = Column(String(50), nullable=True)   # Ghana FDA / NAFDAC registration number
generic_name     = Column(String(200), nullable=True)  # INN / generic name
brand_name       = Column(String(200), nullable=True)  # Trade name (can differ from Product.name)
```

**IDE Prompt — A-1:**

> Find the `Product` model in `models/inventory.py` (or whichever file it lives in). Add two new Python Enums before the class: `DosageForm` with values `tablet`, `capsule`, `syrup`, `injection`, `cream`, `drops`, `inhaler`, `suppository`, `patch`, `other`; and `DrugCategory` with values `analgesics`, `antibiotics`, `antimalarials`, `antifungals`, `vitamins`, `antihypertensives`, `antidiabetics`, `antihistamines`, `skincare`, `family_planning`, `general_otc`, `other`.
>
> Then add these nullable columns to the `Product` model: `dosage_form` (SQLEnum DosageForm), `strength` (String 50), `drug_category` (SQLEnum DrugCategory), `requires_rx` (Boolean, default False), `manufacturer` (String 150), `nafdac_number` (String 50), `generic_name` (String 200), `brand_name` (String 200).
>
> Update the `to_dict()` method to include all new fields. The existing `category` field (if it's a free-text string) can stay for backwards compatibility — `drug_category` replaces it for structured filtering.

---

## A-2 · Prescription Upload Model + Endpoints

> **Why:** When a customer orders a product where `requires_rx=True`, they must upload a prescription image. The order cannot be fulfilled until the pharmacy staff verifies it.

**New model (add to `models/operations.py` alongside `Order`):**

```python
class PrescriptionStatus(Enum):
    PENDING   = "pending"
    APPROVED  = "approved"
    REJECTED  = "rejected"

class Prescription(db.Model):
    __tablename__ = "prescriptions"
    id            = Column(UUID, primary_key=True, default=uuid.uuid4)
    tenant_id     = Column(UUID, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id   = Column(UUID, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id      = Column(UUID, ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, index=True)
    image_url     = Column(String(255), nullable=False)  # Cloudinary URL
    status        = Column(SQLEnum(PrescriptionStatus), default=PrescriptionStatus.PENDING)
    reviewed_by   = Column(UUID, ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True)
    review_notes  = Column(TEXT, nullable=True)
    date_created  = Column(DateTime(timezone=True), server_default=func.now())
    date_reviewed = Column(DateTime(timezone=True), nullable=True)
```

**New routes in `routes/storefront/prescriptions.py`:**

```
POST /api/v1/storefront/prescriptions          → customer uploads prescription image (Cloudinary)
GET  /api/v1/storefront/prescriptions          → customer's own prescriptions
```

**New routes in `routes/tenant/prescriptions.py`:**

```
GET  /api/v1/tenant/prescriptions              → list pending prescriptions for this pharmacy
GET  /api/v1/tenant/prescriptions/:id          → detail view
POST /api/v1/tenant/prescriptions/:id/approve  → approve (set status=approved, link to order)
POST /api/v1/tenant/prescriptions/:id/reject   → reject (set status=rejected, add notes)
```

**Business rule:** When a customer adds a `requires_rx=True` product to checkout, the storefront API returns a flag `prescription_required: true`. The storefront UI then prompts upload before completing the order. The order is created with `status='pending_rx'` until the prescription is approved.

**IDE Prompt — A-2:**

> Create a `PrescriptionStatus` enum and `Prescription` model. Fields: `id` (UUID PK), `tenant_id` (FK to tenants, CASCADE), `customer_id` (FK to customers, CASCADE), `order_id` (FK to orders, SET NULL, nullable), `image_url` (String 255), `status` (SQLEnum PrescriptionStatus, default PENDING), `reviewed_by` (FK to staff_users, SET NULL, nullable), `review_notes` (TEXT nullable), `date_created` (DateTime), `date_reviewed` (DateTime nullable). Add a composite index on `(tenant_id, status)`.
>
> Create `routes/storefront/prescriptions.py` with two endpoints: `POST /api/v1/storefront/prescriptions` (requires `customer_required` — uploads to Cloudinary via `file_upload.py`, creates Prescription record) and `GET /api/v1/storefront/prescriptions` (returns customer's own prescriptions, filtered by `customer_id=g.current_customer.id` and `tenant_id=g.current_tenant.id`).
>
> Create `routes/tenant/prescriptions.py` with four endpoints as listed above. The approve endpoint must also update the linked order's status from `pending_rx` to `confirmed`. All routes use `staff_required(roles=['owner', 'manager', 'pharmacist'])`.
>
> Register both blueprints in `app.py`.

---

## A-3 · Campus Delivery Model

> **Why:** MedDeliv launches on university campuses first. Delivery is hall/dormitory based — customers select their university and hall instead of typing a street address.

**New models (create `models/campus.py`):**

```python
class University(db.Model):
    __tablename__ = "universities"
    id        = Column(UUID, primary_key=True, default=uuid.uuid4)
    name      = Column(String(150), nullable=False)
    city      = Column(String(100), nullable=False, default="Accra")
    slug      = Column(String(100), unique=True, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    halls     = relationship("Hall", back_populates="university", lazy="dynamic")

class Hall(db.Model):
    __tablename__ = "halls"
    id            = Column(UUID, primary_key=True, default=uuid.uuid4)
    university_id = Column(UUID, ForeignKey("universities.id", ondelete="CASCADE"), nullable=False, index=True)
    name          = Column(String(150), nullable=False)
    is_active     = Column(Boolean, nullable=False, default=True)
    university    = relationship("University", back_populates="halls")

class DeliveryAddress(db.Model):
    __tablename__ = "delivery_addresses"
    id             = Column(UUID, primary_key=True, default=uuid.uuid4)
    customer_id    = Column(UUID, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    label          = Column(String(100), nullable=True, default="Home")
    university_id  = Column(UUID, ForeignKey("universities.id", ondelete="SET NULL"), nullable=True)
    hall_id        = Column(UUID, ForeignKey("halls.id", ondelete="SET NULL"), nullable=True)
    room_number    = Column(String(30), nullable=True)
    street_address = Column(String(255), nullable=True)  # For off-campus orders
    is_default     = Column(Boolean, nullable=False, default=False)
```

**New public routes in `routes/public/campus.py`:**

```
GET /api/v1/public/universities           → list all active universities
GET /api/v1/public/universities/:id/halls → halls for a given university
```

**New storefront routes in `routes/storefront/addresses.py`:**

```
GET    /api/v1/storefront/addresses       → list customer's saved addresses
POST   /api/v1/storefront/addresses       → add new delivery address
PUT    /api/v1/storefront/addresses/:id   → update address
DELETE /api/v1/storefront/addresses/:id   → remove address
```

Also add a **`DeliveryRate`** model — delivery fees are set by the MedDeliv platform admin, not by individual pharmacies:

```python
class DeliveryRate(db.Model):
    __tablename__ = "delivery_rates"
    id            = Column(UUID, primary_key=True, default=uuid.uuid4)
    university_id = Column(UUID, ForeignKey("universities.id", ondelete="CASCADE"), nullable=True, index=True)
    # If university_id is NULL, this is the default off-campus rate
    label         = Column(String(100), nullable=False)   # e.g. "UG Campus", "Off-Campus"
    fee           = Column(Numeric(10, 2), nullable=False) # e.g. 10.00
    is_active     = Column(Boolean, nullable=False, default=True)
    date_created  = Column(DateTime(timezone=True), server_default=func.now())
    date_updated  = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
```

**Platform admin routes for delivery rates** (add to `routes/platform/`):
```
GET  /api/v1/platform/delivery-rates        → list all rates
POST /api/v1/platform/delivery-rates        → create rate
PUT  /api/v1/platform/delivery-rates/:id    → update rate
DELETE /api/v1/platform/delivery-rates/:id  → deactivate rate
```

**IDE Prompt — A-3:**

> Create `models/campus.py` with four models: `University`, `Hall`, `DeliveryAddress`, and `DeliveryRate`. All models need `date_created` timestamps.
>
> **`University`**: id (UUID PK), name (String 150), city (String 100, default "Accra"), slug (String 100, unique), is_active (Boolean), relationship to Hall (lazy dynamic).
>
> **`Hall`**: id (UUID PK), university_id (FK → universities CASCADE), name (String 150), is_active (Boolean).
>
> **`DeliveryAddress`**: id (UUID PK), customer_id (FK → marketplace_customers CASCADE — note: NOT the old customers table), label (String 100, default "Home"), university_id (FK → universities SET NULL, nullable), hall_id (FK → halls SET NULL, nullable), room_number (String 30, nullable), street_address (String 255, nullable), is_default (Boolean, default False).
>
> **`DeliveryRate`**: id (UUID PK), university_id (FK → universities CASCADE, nullable — NULL means off-campus default), label (String 100), fee (Numeric 10,2), is_active (Boolean, default True), date_created, date_updated.
>
> Create `routes/public/campus.py` (no auth required): `GET /api/v1/public/universities` and `GET /api/v1/public/universities/:id/halls`. Also add `GET /api/v1/public/delivery-rates` — returns all active rates (the checkout UI uses this to display fees to customers).
>
> Create `routes/storefront/addresses.py` (requires `marketplace_customer_required` — see A-8 note): full CRUD for delivery addresses. The `POST` endpoint: if `is_default=True`, first set all other addresses for this customer to `is_default=False`. If customer has no addresses yet, auto-set `is_default=True`.
>
> Create `routes/platform/delivery_rates.py` (platform_admin_required): full CRUD for delivery rates.
>
> Register all blueprints in `app.py`. Create `scripts/seed_campus.py` that seeds: University of Ghana (Legon halls: Commonwealth, Volta, Mensah Sarbah, Elizabeth Frances Sey, Akuafo, Valco, Pentagon, Casely-Hayford), KNUST (Unity, Independence, University, Queen Elizabeth II, Katanga, University Hall), UCC (Adehye, Casford, Oguaa, Effutu, Atlantic), UDS (any main halls), Ashesi (on-campus residence halls). Run the seed script after `db.create_all()`.

---

## A-4 · Pharmacy Tenant Extensions

> **Why:** A pharmacy tenant needs extra fields that a general SME tenant doesn't — license number, operating hours, which universities they serve. Note: delivery fees are NOT set per-pharmacy — they are managed by the MedDeliv platform admin via the `DeliveryRate` model (see A-3).

**New columns on the existing `Tenant` model in `models/tenants.py`:**

```python
# Pharmacy-specific fields
pharmacy_license_number = Column(String(100), nullable=True)   # Ghana Pharmacy Council license
accepts_rx_orders       = Column(Boolean, nullable=False, default=False)
delivery_enabled        = Column(Boolean, nullable=False, default=True)
operating_hours         = Column(TEXT, nullable=True)            # JSON: { "mon": "8am-6pm", ... }
university_ids          = Column(TEXT, nullable=True)            # JSON array of university UUIDs they serve
address                 = Column(String(255), nullable=True)
city                    = Column(String(100), nullable=True, default="Accra")
logo                    = Column(String(255), nullable=True)     # Cloudinary URL
cover_image             = Column(String(255), nullable=True)     # Cloudinary URL
short_description       = Column(String(500), nullable=True)
rating                  = Column(Numeric(2, 1), nullable=True)   # Computed from reviews
```

**IDE Prompt — A-4:**

> Open `models/tenants.py`. Add these nullable columns to the `Tenant` model: `pharmacy_license_number` (String 100), `accepts_rx_orders` (Boolean default False), `delivery_enabled` (Boolean default True), `operating_hours` (TEXT nullable — stores JSON string), `university_ids` (TEXT nullable — stores JSON array of UUIDs), `address` (String 255), `city` (String 100 default "Accra"), `logo` (String 255), `cover_image` (String 255), `short_description` (String 500), `rating` (Numeric 2,1 nullable).
>
> Note: do NOT add a `delivery_fee` column — delivery fees are managed centrally by the MedDeliv platform admin via the `DeliveryRate` model.
>
> Update `to_dict()` to include all new fields — `university_ids` and `operating_hours` should be parsed from JSON string to Python list/dict before returning. Update `routes/tenant/settings.py` PUT endpoint to accept and save these new fields.

---

## A-5 · Public Marketplace Routes

> **Why:** The consumer-facing storefront needs to browse pharmacies and products across all tenants — this is the marketplace layer that makes MedDeliv different from a single-pharmacy ecommerce site.

**New file: `routes/public/marketplace.py`**

```
GET /api/v1/public/pharmacies
    Query params: university_id, city, delivery_enabled, page, limit
    Returns: paginated list of active pharmacies with name, logo, rating, delivery info
    Auth: none (public)

GET /api/v1/public/pharmacies/:slug
    Returns: pharmacy detail — operating hours, delivery info, short description
    Auth: none (public)

GET /api/v1/public/pharmacies/:slug/products
    Query params: drug_category, requires_rx, search, page, limit
    Returns: paginated product list for this pharmacy (active + in-stock only)
    Auth: none

GET /api/v1/public/products/search
    Query params: q (search term), drug_category, university_id
    Returns: products from multiple pharmacies matching the search
    Auth: none
```

**IDE Prompt — A-5:**

> Create `routes/public/marketplace.py`. No authentication required on any endpoint. All queries must only return `Tenant` records where `is_active=True`.
>
> `GET /api/v1/public/pharmacies` — filter by `university_id` (check if UUID appears in the `university_ids` JSON column using a `LIKE` check or PostgreSQL JSON operator). Paginate with `page` and `limit` params. Return each pharmacy with: `id`, `slug`, `business_name`, `logo`, `rating`, `delivery_enabled`, `short_description`.
>
> `GET /api/v1/public/pharmacies/:slug` — look up tenant by slug. Return full pharmacy detail including operating hours (parse JSON), `university_ids` (parse JSON).
>
> `GET /api/v1/public/pharmacies/:slug/products` — look up tenant by slug, then query `Product` filtered by `tenant_id` and `status='active'`. Apply `drug_category` filter if provided. Support text search on `name`, `generic_name`, `brand_name`. Paginate results.
>
> `GET /api/v1/public/products/search` — cross-pharmacy search. Query `Product` joined with `Tenant` where both are active. Apply `drug_category` and `q` filters. If `university_id` provided, only include products from pharmacies that serve that university. Return product data with pharmacy `business_name` and `slug` embedded in each result.
>
> Register blueprint in `app.py`.

---

## A-6 · Storefront Cart + Checkout Route

> **Why:** The HeadlessPOS storefront routes cover order history and profile but not a checkout flow. The consumer app needs a dedicated checkout endpoint.

**New file: `routes/storefront/checkout.py`**

```
POST /api/v1/storefront/checkout
    Auth: customer_required + storefront_api_key_required
    Body: {
        "items": [{ "product_id": "uuid", "quantity": 2 }],
        "delivery_address_id": "uuid",
        "payment_method": "mobile_money" | "card" | "cash_on_delivery",
        "prescription_id": "uuid"  (optional, required if any item has requires_rx=True)
    }
    Response: { "order_id": "uuid", "payment_url": "...", "total": 120.00 }

GET /api/v1/storefront/orders
    Auth: customer_required
    Returns: paginated order history for this customer

GET /api/v1/storefront/orders/:id
    Auth: customer_required (own orders only)
    Returns: full order detail with items, status, delivery info
```

**Checkout logic (in sequence):**

1. Validate all `product_id` values belong to this tenant and are active
2. Check stock: `product.quantity >= requested_quantity` for each item
3. If any item has `requires_rx=True`: verify `prescription_id` is provided and status is `approved`
4. Look up delivery fee from `DeliveryRate` table based on the delivery address's `university_id` (platform-admin-set rates — NOT per-pharmacy)
5. Calculate subtotal + delivery fee
6. Create `Order` with `channel='online'`, create `OrderItem` rows
7. Deduct stock in a single DB transaction (same function as POS)
8. If `payment_method == 'mobile_money'`: call `PaymentService.initialize_transaction()` with total + customer phone, return `payment_url`
9. If `payment_method == 'cash_on_delivery'`: set order `status='confirmed'`, return order_id + total

**IDE Prompt — A-6:**

> Create `routes/storefront/checkout.py`. The POST endpoint uses `marketplace_customer_required` (see note on auth below — `g.current_marketplace_customer`) and `storefront_api_key_required` (`g.current_tenant`).
>
> Validate each item: query `Product` where `id=product_id AND tenant_id=g.current_tenant.id AND status='active'`. Return 404 if not found. Return 400 with `{ "error": "Insufficient stock", "product": name }` if stock is low.
>
> If any product has `requires_rx=True`: require `prescription_id` in request. Query `Prescription` where `id=prescription_id AND customer_id=g.current_marketplace_customer.id AND status='approved'`. Return 400 if missing or not approved.
>
> **Delivery fee lookup:** query `DeliveryRate` where `university_id` matches the delivery address's `university_id` AND `is_active=True`. If no matching university rate, fall back to the rate where `university_id IS NULL` (off-campus default). If no rate found at all, return 400 `{ "error": "Delivery not available for this address" }`.
>
> Calculate `total = subtotal + delivery_fee`. Create `Order` (channel='online', tenant_id, marketplace_customer_id, delivery_address_id, delivery_fee, total) and `OrderItem` rows. Deduct product stock in a single DB transaction.
>
> If `payment_method == 'mobile_money'`: call `PaymentService.initialize_transaction(amount=total, email=customer.email, metadata={order_id})`. Return 200 `{ order_id, payment_url, total }`.
>
> If `payment_method == 'cash_on_delivery'`: set order `status='confirmed'`. Return 200 `{ order_id, total }`.
>
> Register blueprint in `app.py`.

---

## A-7 · Rename Config + API Key Prefix

> **Why:** All MedDeliv API keys should use the `mdeliv_live_` prefix instead of `hpos_live_`.

**IDE Prompt — A-7:**

> In `settings/config.py`, change `API_KEY_PREFIX` from `"hpos_live_"` to `"mdeliv_live_"`. Change `APP_NAME` to `"MedDeliv"`. Update `.env.example` accordingly. Update any seed scripts or smoke tests that reference the old prefix. This only affects **newly generated** keys — do not attempt to re-hash existing keys in the database.

---

---

# PHASE B — ADMIN FRONTEND REBRAND

## B-1 · Rename App Identity

**IDE Prompt — B-1:**

> In the `medDeliv-frontend` codebase, do a global find-and-replace for the following strings in all `.tsx`, `.ts`, and `.html` files:
>
> - `"HeadlessPOS"` → `"MedDeliv"`
> - `"headlesspos"` → `"meddeliv"`
> - `"hpos_live_"` → `"mdeliv_live_"`
>
> Also update `index.html`: set `<title>MedDeliv — Pharmacy Management</title>` and update the meta description to `"MedDeliv pharmacy management portal — POS, inventory, and online orders for Ghanaian pharmacies"`.
>
> Update `src/store/authStore.ts`: change any `APP_NAME` constant to `"MedDeliv"`.
>
> Update `vite.config.ts` if it has a name or title reference.

---

## B-2 · Product Form — Pharmacy Fields

**IDE Prompt — B-2:**

> Open `src/components/inventory/ProductForm.tsx`. Add the following new form fields after the existing price/quantity fields:
>
> 1. **Generic Name** — text input, label `"Generic Name (INN)"`, placeholder `"e.g. Paracetamol"`
> 2. **Brand Name** — text input, label `"Brand / Trade Name"`, placeholder `"e.g. Panadol"`
> 3. **Dosage Form** — `<select>` with options: Tablet, Capsule, Syrup, Injection, Cream, Drops, Inhaler, Suppository, Patch, Other
> 4. **Strength** — text input, label `"Strength"`, placeholder `"e.g. 500mg, 250mg/5ml"`
> 5. **Drug Category** — `<select>` with options matching the `DrugCategory` enum from A-1
> 6. **NAFDAC / FDA Number** — text input, label `"NAFDAC/FDA Reg. No."`, placeholder `"A4-0058"`
> 7. **Manufacturer** — text input, label `"Manufacturer"`
> 8. **Requires Prescription** — toggle/checkbox, label `"Requires Prescription (Rx)"`, helper text `"Customers must upload a valid prescription to purchase this item"`
>
> All new fields are optional. Update the form submit handler to include them in the API payload. Update the TypeScript `Product` type in `src/types/product.ts` to include the new fields.

---

## B-3 · Prescription Management Page

**IDE Prompt — B-3:**

> Create `src/pages/ecommerce/Prescriptions.tsx`.
>
> **Top filter bar:** Status toggle buttons — "Pending", "Approved", "Rejected" (default: Pending). A date range picker.
>
> **Main content:** A `DataTable` with columns: Customer Name, Order ID (clickable link), Prescription Image (thumbnail — click to open full-size), Submitted At, Status badge. For rows with `status='pending'`, show two action buttons: green "Approve" and red "Reject".
>
> "Approve" opens a confirm dialog. On confirm: calls `POST /api/v1/tenant/prescriptions/:id/approve`.
>
> "Reject" opens a modal with a textarea for rejection reason. On submit: calls `POST /api/v1/tenant/prescriptions/:id/reject` with `{ notes: "reason" }`.
>
> Show a numeric badge in the sidebar nav next to "Prescriptions" for the count of pending items — fetch from the API on mount.
>
> Add route `/ecommerce/prescriptions` to `src/App.tsx` and add a nav item to the Ecommerce section in `src/components/navigation/Sidebar.tsx`.

---

## B-4 · Pharmacy Profile Settings

**IDE Prompt — B-4:**

> Open `src/pages/settings/BusinessProfile.tsx`. Add a new section below the existing fields titled **"Pharmacy Settings"**. Include:
>
> 1. **Pharmacy Council License No.** — text input → `pharmacy_license_number`
> 2. **Accepts Online Prescriptions** — toggle → `accepts_rx_orders`
> 3. **Delivery Enabled** — toggle → `delivery_enabled`
> 4. **Delivery Radius (km)** — number input (only visible when `delivery_enabled=true`) → `delivery_radius_km`
> 5. **Short Description** — textarea (max 500 chars) → `short_description`
> 6. **Universities Served** — multi-select checkboxes. Fetch list from `GET /api/v1/public/universities` on mount. Saves as JSON array of UUIDs → `university_ids`
> 7. **Operating Hours** — a 7-row table (Mon–Sun). Each row has: a day label, two time inputs (Open / Close), and an "Open today" toggle. Serialise to JSON before saving → `operating_hours`
>
> Add **Logo** and **Cover Image** upload buttons (Cloudinary). Show image previews after upload. These map to `logo` and `cover_image` on the tenant.

---

## B-5 · Rename UI Labels Throughout

**IDE Prompt — B-5:**

> In `medDeliv-frontend`, update the following visible UI text only (not variable names, not file names, not API calls — JSX display text only):
>
> | Old text | New text |
> |----------|----------|
> | Sidebar "Products" (inventory section) | "Medications" |
> | Sidebar "Customers" (ecommerce section) | "Patients" |
> | Page title on Products.tsx | "Medications" |
> | Page title on Customers.tsx | "Patients & Customers" |
> | DataTable column "Product Name" | "Medication Name" |
> | Toast "Product created" | "Medication added" |
> | Toast "Product updated" | "Medication updated" |
> | Overview stat card "Total Products" | "Total Medications" |
> | Product form field label "Category" | "Drug Category" |

---

---

# PHASE C — CONSUMER STOREFRONT

> **Context:** The consumer storefront is a **brand-new React app** (`medDeliv-storefront/`). It is NOT the same as `medDeliv-frontend` (which is for pharmacy staff). This is what patients and students see when they visit meddeliv.com to order medicines.

---

## C-0 · Clone and Reconfigure Storefront Project

**IDE Prompt — C-0:**

> Clone the `medDeliv-frontend/` repository directory into a new folder named `medDeliv-storefront/` at the same level to reuse standard layout structures, styling files, dependencies, and Tailwind setup:
>
> ```powershell
> Copy-Item -Recurse -Path "medDeliv-frontend" -Destination "medDeliv-storefront" -Exclude "node_modules", "dist", ".git"
> cd medDeliv-storefront
> npm install
> ```
>
> After cloning, clean up and reconfigure:
> - Delete all tenant admin and POS specific pages (`src/pages/inventory/*`, `src/pages/sales/*`, `src/pages/expenses/*`, `src/pages/analytics/*`, etc.) to clear out pages we won't need for the storefront.
> - Retain common infrastructure (`vite.config.ts`, `tailwind.config.js`, global styles, authentication client, axios setup, base helper functions).
> - Configure `.env.local`:
>   ```
>   VITE_API_URL=http://localhost:5000
>   VITE_APP_NAME=MedDeliv
>   ```
> - Set up a minimal `src/App.tsx` containing React Router v6 with no storefront pages built yet. Confirm when the folder cloning and initial file cleanup is complete.

---

## C-1 · API Client + Zustand Stores

**IDE Prompt — C-1:**

> Build `src/api/client.ts` — an Axios instance pointing to `VITE_API_URL`. Request interceptor: attach `Authorization: Bearer {token}` from `authStore` if a token exists. Attach `X-API-Key` from `pharmacyStore.currentPharmacy.api_key_prefix` only when a pharmacy is in context (for pharmacy-scoped storefront calls like checkout). Response interceptor: on 401, call `authStore.logout()` and redirect to `/login`.
>
> Build these Zustand stores:
>
> **`src/store/authStore.ts`** (persist to localStorage): state = `token`, `customer` (id, first_name, last_name, email, phone), `isAuthenticated`, `guestDetails` (first_name, last_name, email, phone). Actions: `login(token, customer)`, `logout()`, `setGuestDetails(details)`, `clearGuestDetails()`. This is a **platform-wide MarketplaceCustomer** account — not tied to any specific pharmacy.
>
> **`src/store/locationStore.ts`** (persist to localStorage): state = `selectedCampus` (id, name, city, slug). Actions: `setCampus(campus)`, `clearCampus()`. Holds the current university selected by the user for product recommendations and matching.
>
> **`src/store/pharmacyStore.ts`** (persist to sessionStorage — cleared on tab close): state = `currentPharmacy` (id, slug, business_name, logo, api_key_prefix). Set when the customer browses a specific pharmacy's storefront. Actions: `setPharmacy(pharmacy)`, `clearPharmacy()`.
>
> **`src/store/cartStore.ts`** (persist to localStorage — MVP decision): state = `items[]` (product_id, name, price, quantity, pharmacy_slug, requires_rx, image_url), `pharmacySlug`, `pharmacyName`. Actions: `addItem(item)`, `removeItem(productId)`, `updateQuantity(productId, qty)`, `clearCart()`. **Business rule in `addItem`:** if `item.pharmacy_slug !== state.pharmacySlug` and `state.items.length > 0`, do NOT add the item — instead return `{ conflict: true, existingPharmacy: state.pharmacyName }` so the UI can ask "Clear cart and start a new order from [Pharmacy Name]?" before calling `clearCart()` then `addItem()` again.
>
> Build API modules:
>
> - `src/api/auth.ts`: `registerMarketplaceCustomer(data)`, `loginMarketplaceCustomer(email, password)`, `getMyProfile()`, `updateMyProfile(data)`, `changePassword(data)`
> - `src/api/marketplace.ts`: `getPharmacies(params)`, `getPharmacy(slug)`, `getPharmacyProducts(slug, params)`, `searchProducts(params)`, `getUniversities()`, `getHalls(universityId)`, `getDeliveryRates()`
> - `src/api/orders.ts`: `checkout(data)`, `getMyOrders(params)`, `getOrderDetail(id)`
> - `src/api/prescriptions.ts`: `uploadPrescription(file)`, `getMyPrescriptions()`
> - `src/api/addresses.ts`: `getAddresses()`, `createAddress(data)`, `updateAddress(id, data)`, `deleteAddress(id)`

---

## C-2 · App Routing + Protected Routes

**IDE Prompt — C-2:**

> Build `src/App.tsx` with React Router v6.
>
> **Public routes (no auth / guest-allowed):**
>
> | Path | Component |
> |------|-----------|
> | `/` | `Home` |
> | `/pharmacies` | `PharmacyList` |
> | `/pharmacies/:slug` | `PharmacyStorefront` |
> | `/pharmacies/:slug/products/:productId` | `ProductDetail` |
> | `/search` | `SearchResults` |
> | `/login` | `Login` |
> | `/register` | `Register` |
> | `/for-pharmacies` | `ForPharmacies` |
> | `/cart` | `Cart` |
> | `/checkout` | `Checkout` |
>
> **Protected routes (customer auth required):**
>
> | Path | Component |
> |------|-----------|
> | `/orders` | `MyOrders` |
> | `/orders/:id` | `OrderDetail` |
> | `/profile` | `Profile` |
> | `/prescriptions` | `MyPrescriptions` |
>
> Wrap public routes in `MarketplaceLayout` (using a sidebar desktop design and mobile bottom nav). Wrap `/cart` and `/checkout` in `CheckoutLayout` (minimal header with progression bar). Wrap protected routes in a `ProtectedRoute` component that redirects to `/login` if `authStore.isAuthenticated` is false, preserving the intended destination in location state.

---

## C-3 · Home Page + Pharmacy List

**IDE Prompt — C-3:**

> Build `src/pages/Home.tsx`:
>
> **Hero section:** Premium, clean, full-bleed forest green gradient container. Displays a high-contrast heading using the display font `Sora`. Headline: `"Your Campus Pharmacy, Delivered"`. Subheadline: `"Order medicines from verified pharmacies near your campus. Delivered to your hall."`. Includes a floating search bar that routes to `/search?q=...` and displays the currently selected campus.
>
> **Campus Location Selector Popup:** A premium, animated modal that pops up on first mount if `selectedCampus` in `locationStore` is empty. Options inside the modal:
> 1. "Use GPS Location" button: Requests browser location permissions. Computes coordinates and auto-selects the nearest active Ghanaian university.
> 2. Searchable University List: UG (Legon), KNUST, UCC, UDS, Ashesi. Allow manual click to select and save.
> 3. IP Geolocation fallback recommendation.
> When location is chosen, store it in `locationStore` and close the modal.
>
> **Featured Pharmacies section:** A horizontally scrollable row of `PharmacyCard` components. Each card: logo, pharmacy name, rating (star display), short description, "Open Now" or "Closed" badge (compare current time against `operating_hours` JSON). Clicking a card navigates to `/pharmacies/:slug`.
>
> **Drug Category quick links:** A row of rounded pill buttons for each `DrugCategory` value. Clicking routes to `/search?drug_category=...`.
>
> **How It Works section:** A three-step illustration row — "1. Find your pharmacy", "2. Choose your medicines", "3. Get delivered to your hall."
>
> Build `src/pages/PharmacyList.tsx`:
>
> Top search bar. Left sidebar filters: University selector (checkboxes), "Delivery available" toggle, Drug category filter. Main grid of `PharmacyCard` components. Calls `GET /api/v1/public/pharmacies` with filter params. Pagination at bottom.

---

## C-4 · Pharmacy Storefront + Product Detail

**IDE Prompt — C-4:**

> Build `src/pages/PharmacyStorefront.tsx`:
>
> **Header banner:** Cover image (full width). Pharmacy logo overlaid (circular). Pharmacy name, rating, delivery badge (e.g. `"Delivers to UG · GHS 10 fee"`). Operating hours in a collapsible accordion.
>
> **Filter sidebar / top bar:** Drug category checkboxes, "Prescription items" toggle, price range slider.
>
> **Product grid:** `ProductCard` components in a responsive grid. Each card shows: medication name, generic name as subtitle, `DosageForm` badge (e.g. `"Tablet"`), strength, price, stock badge (`"In Stock"` green / `"Low Stock"` amber / `"Out of Stock"` grey), `"Rx"` amber badge if `requires_rx=true`. "Add to Cart" button — disabled and replaced with `"Notify Me"` if out of stock.
>
> Calls `GET /api/v1/public/pharmacies/:slug/products`.
>
> Build `src/pages/ProductDetail.tsx`:
>
> Full product info: name, generic name, brand name, dosage form + strength, manufacturer, NAFDAC number, full description, images, price, current stock level, pharmacy info sidebar (logo, name, rating, link to pharmacy page). Quantity selector. "Add to Cart" button.
>
> If `requires_rx=true`, show a prominent amber banner: `"⚕ Prescription Required — you'll upload your prescription at checkout."`

---

## C-5 · Cart + Multi-Step Checkout

**IDE Prompt — C-5:**

> Build `src/pages/Cart.tsx`. Reads from `cartStore`. Show pharmacy name at the top (all items in cart must be from one pharmacy). List items with image, name, strength, quantity stepper (calls `updateQuantity`), line total, remove button. Show subtotal. "Proceed to Checkout" button (public route — routes directly to checkout flow). If cart is empty, show empty state with "Browse Pharmacies" link.
>
> Build `src/pages/Checkout.tsx` as a multi-step form with a `CheckoutStepper` progress indicator at the top.
>
> **Step 1 — Contact Info (For Guest Checkouts):** If the customer is not logged in (`isAuthenticated === false`), display fields for first name, last name, email, and phone number, saving this input to `guestDetails`. If already logged in, show their account contact information.
>
> **Step 2 — Delivery Address:** If logged in, list saved addresses from `GET /api/v1/storefront/addresses` and allow selection. If guest or creating new, show a "Delivery Details" form (university dropdown preselected with `selectedCampus`, hall dropdown, room number).
>
> **Step 3 — Prescription Upload** *(only shown if any cart item has `requires_rx=true`)*: List Rx items. Drag-and-drop file uploader for each prescription image. Info banner: `"Your prescription will be verified by the pharmacy. Your order status will show 'Awaiting Prescription Approval'."` Upload via `POST /api/v1/storefront/prescriptions`.
>
> **Step 4 — Payment:** Two options: **Mobile Money (MoMo)** (with phone number input) and **Cash on Delivery**. Show order summary: items list, delivery fee (fetched from `GET /api/v1/public/delivery-rates` and matched to the selected delivery address's university), and total.
>
> **Step 5 — Confirmation:** Call `POST /api/v1/storefront/checkout`. On success: call `cartStore.clearCart()`, show success screen with order details and estimated delivery time. For guests, display a card prompting: `"Create an account to save these details and track future orders!"` with a password input and action button to convert the guest details into a registered user.

---

## C-6 · Orders + Profile Pages

**IDE Prompt — C-6:**

> Build `src/pages/MyOrders.tsx`. Calls `GET /api/v1/storefront/orders`. Shows a list/table with: Order ID (short display), Date, Pharmacy name, Item count summary, Total, Status badge (Pending Rx / Confirmed / Preparing / Out for Delivery / Delivered / Cancelled). Clicking a row goes to `/orders/:id`.
>
> Build `src/pages/OrderDetail.tsx`. Full detail: item list with images and quantities, pharmacy contact info, delivery address, payment method, prescription status section (if applicable — shows approved/rejected and reason). A visual status timeline.
>
> Build `src/pages/Profile.tsx`. Sections: Personal Info (name, email, phone — editable), Saved Addresses (list with add/edit/delete), Change Password, Delete Account.
>
> Build `src/pages/MyPrescriptions.tsx`. List of the customer's uploaded prescriptions. Columns: Image thumbnail, Linked order, Pharmacy, Submitted date, Status badge. If rejected, show rejection reason inline.

---

## C-7 · Consumer Auth Pages

**IDE Prompt — C-7:**

> Build `src/pages/Login.tsx`. Clean, minimal design. Fields: email + password. "Forgot password" link. "Don't have an account? Register" link. On submit: calls `POST /api/v1/auth/customer/login`. On success: store token in `authStore`, redirect to the `next` location from router state or `/`.
>
> Build `src/pages/Register.tsx`. Fields: First name, Last name, Email, Phone number, Password, Confirm password. Optional: University selector. "Already have an account? Login" link. On submit: calls `POST /api/v1/auth/customer/register`. On success: auto-login and redirect to `/`.
>
> Include Guest Checkout options: explicitly add a `"Checkout as Guest"` link if arriving from the checkout flow.
>
> **Note on auth scope:** The customer login/register should NOT require a specific pharmacy context (no `X-API-Key` header needed for auth endpoints). A MedDeliv customer account is platform-wide. The `X-API-Key` is only needed for pharmacy-specific storefront endpoints (checkout, address saving, etc.).

---

## C-8 · Design System + Global Styles

**IDE Prompt — C-8:**

> Set up `src/index.css` with a MedDeliv design system using Tailwind custom tokens.
>
> **Color palette (extend in `tailwind.config.js`):**
>
> ```js
> colors: {
>   primary:    { DEFAULT: '#1B4332', light: '#40916C', dark: '#081C15' },
>   accent:     { DEFAULT: '#52B788', light: '#B7E4C7' },
>   rx:         '#F59E0B',   // amber — prescription warning colour
>   background: '#F9FAFB',
>   surface:    '#FFFFFF',
>   muted:      '#6B7280',
> }
> ```
>
> **Typography:** Import `Inter` and `Sora` from Google Fonts in `index.html`. Set `font-family: 'Inter', sans-serif` as the base. Use `Sora` for hero headings and display text via a `.font-display` utility class.
>
> **CSS variables** in `:root`: `--radius: 12px`, `--shadow-card: 0 2px 8px rgba(0,0,0,0.08)`.
>
> Build these base UI components:
>
> - `src/components/ui/Button.tsx` — variants: `primary` (dark green fill), `outline` (green border), `ghost`
> - `src/components/ui/Badge.tsx` — variants: `green`, `amber`, `red`, `blue`, `grey`
> - `src/components/ui/RxBadge.tsx` — compact amber pill showing `"Rx"` for prescription items
> - `src/components/ui/ProductCard.tsx` — medication card as described in C-4
> - `src/components/ui/PharmacyCard.tsx` — pharmacy listing card as described in C-3

---

## C-9 · MarketplaceLayout + Navigation

**IDE Prompt — C-9:**

> Build `src/layouts/MarketplaceLayout.tsx` — the shell for all consumer-facing pages.
>
> **Desktop top nav:**
> - Left: MedDeliv logo + "Campus Pharmacy" wordmark
> - Center: Search input (routes to `/search`)
> - Right: University pill selector, Cart icon with item-count badge, Login button or user avatar dropdown (if authenticated)
>
> **Mobile:** Condensed header with logo + cart icon. Sticky bottom navigation bar with 5 icons: Home (`/`), Pharmacies (`/pharmacies`), Search (`/search`), Orders (`/orders`), Profile (`/profile`).
>
> **Footer:** Three columns — About MedDeliv, Quick Links (Browse Pharmacies, Search Medications, How It Works), Contact (email, WhatsApp support number). Bottom bar with copyright. Include `"Partner with us →"` link to `/for-pharmacies`.
>
> Build `src/layouts/CheckoutLayout.tsx` — minimal. MedDeliv logo only. `CheckoutStepper` progress bar at the top. No footer.
>
> Build `src/layouts/AuthLayout.tsx` — centred card on a green gradient background.

---

## C-10 · Cross-Pharmacy Search

**IDE Prompt — C-10:**

> Build `src/pages/SearchResults.tsx`.
>
> Reads the `q` and `drug_category` query params from the URL. Calls `GET /api/v1/public/products/search` with the params.
>
> **Left sidebar filters:** Drug category checkboxes, University filter (to narrow by pharmacies serving that campus), "In stock only" toggle, "Prescription items" toggle, Price range slider.
>
> **Sorting dropdown:** Relevance, Price: Low to High, Price: High to Low.
>
> **Result card (cross-pharmacy):** Differs from `ProductCard` used in a single pharmacy storefront. Include: medication name + generic name, dosage form + strength, price, Rx badge, pharmacy logo + name (clicking pharmacy name goes to `/pharmacies/:slug`), "Add to Cart" button.
>
> Show a "No results" empty state with suggestions: `"Try searching for the generic name"` and `"Browse all pharmacies"`.

---

## C-11 · "For Pharmacies" Landing + Lead Form

**IDE Prompt — C-11:**

> Build `src/pages/ForPharmacies.tsx` — a marketing landing page for pharmacy owners.
>
> **Hero:** Headline `"Grow your pharmacy with MedDeliv"`. Subheadline `"Reach students across Ghanaian university campuses. Sell online, manage your POS, get paid via Paystack."`. Primary CTA button: `"Get Started"`.
>
> **Features section:** Three benefit cards — "POS Management", "Online Orders & Delivery", "Campus Reach".
>
> **Pricing section:** Three plan cards matching the `TenantPlan` enum: POS Only, Ecommerce Only, Full Suite. Simple feature comparison per plan.
>
> **Lead capture form:** Pharmacy name, Contact name, Phone, Email, city, which university campuses they're near (multi-select from the universities list). On submit: `POST /api/v1/public/pharmacy-interest`. Show a success message: `"Thanks! We'll be in touch within 24 hours."`
>
> **Backend:** Add `POST /api/v1/public/pharmacy-interest` to `routes/public/marketplace.py`. Create a simple `PharmacyInterest` model (no auth required) with: business_name, contact_name, phone, email, city, university_ids (TEXT), date_submitted. Add `GET /api/v1/platform/pharmacy-interest` (platform_admin_required) so the admin dashboard can view submitted leads.

---

---

# EXECUTION ORDER

Follow this sequence. Each step should be independently testable before moving to the next.

| # | Phase | Task | Dependencies |
|---|-------|------|--------------|
| 1 | A | A-1: Pharmacy product fields | Existing Product model |
| 2 | A | A-4: Pharmacy tenant extensions | Existing Tenant model |
| 3 | A | A-7: Rename config (prefix + APP_NAME) | None |
| 4 | A | A-3: Campus delivery models | None |
| 5 | A | A-2: Prescription model + routes | A-1 done first |
| 6 | A | A-5: Public marketplace routes | A-4 done first |
| 7 | A | A-6: Storefront checkout | A-2, A-3, A-5 done |
| 8 | B | B-1: Frontend rebrand (text only) | None |
| 9 | B | B-5: Label updates | B-1 |
| 10 | B | B-2: Product form pharmacy fields | A-1 API live |
| 11 | B | B-4: Pharmacy profile settings | A-4 API live |
| 12 | B | B-3: Prescription management page | A-2 API live |
| 13 | C | C-0: Scaffold storefront project | None |
| 14 | C | C-8: Design system + global styles | C-0 |
| 15 | C | C-1: API client + stores | C-0 |
| 16 | C | C-2: App routing | C-1 |
| 17 | C | C-9: Layouts + navigation | C-8, C-2 |
| 18 | C | C-3: Home page + pharmacy list | C-9, A-5 API live |
| 19 | C | C-7: Auth pages | C-1 |
| 20 | C | C-4: Pharmacy storefront + product detail | C-3 |
| 21 | C | C-5: Cart + checkout | C-4, A-6 API live |
| 22 | C | C-6: Orders + profile | C-5 |
| 23 | C | C-10: Cross-pharmacy search | C-3 |
| 24 | C | C-11: For Pharmacies landing | C-9 |

---

## ✅ Confirmed Design Decisions

> All decisions locked in — no open questions remaining.

| # | Decision | Confirmed Answer |
|---|----------|-----------------|
| 1 | Customer auth scope | **`MarketplaceCustomer` model** — platform-wide accounts, not tenant-scoped |
| 2 | Cart persistence | **localStorage only** for MVP |
| 3 | Delivery fee management | **MedDeliv platform admin** sets rates via `DeliveryRate` model — NOT per-pharmacy |
| 4 | Launch universities | **UG, KNUST, UCC, UDS, Ashesi** |
| 5 | MVP payment methods | **Cash on Delivery + Mobile Money (MoMo)** — card is Phase 2 |

---

## Backend Note: `MarketplaceCustomer` Model

The existing `Customer` model in `models/customers.py` is **tenant-scoped** (has `tenant_id`). MedDeliv needs a separate platform-wide model.

**Add to `models/marketplace.py` (new file):**

```python
class MarketplaceCustomer(db.Model):
    __tablename__ = "marketplace_customers"
    id            = Column(UUID, primary_key=True, default=uuid.uuid4, index=True)
    email         = Column(String(150), unique=True, nullable=False, index=True)
    phone         = Column(String(20), nullable=True)
    hPassword     = Column(String(255), nullable=False)
    first_name    = Column(String(80), nullable=False)
    last_name     = Column(String(80), nullable=False)
    profile_image = Column(String(255), nullable=True)
    is_active     = Column(Boolean, nullable=False, default=True)
    is_verified   = Column(Boolean, nullable=False, default=False)
    last_login    = Column(DateTime(timezone=True), nullable=True)
    date_created  = Column(DateTime(timezone=True), server_default=func.now())
    date_updated  = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
```

**Auth endpoints** (`routes/auth/marketplace_customer.py`):
```
POST /api/v1/auth/marketplace/register  → creates MarketplaceCustomer
POST /api/v1/auth/marketplace/login     → returns JWT with scope='marketplace_customer'
GET  /api/v1/auth/marketplace/me        → returns profile (marketplace_customer_required)
```

**New JWT scope** — add to `security/auth.py`:
```python
def marketplace_customer_required(f):
    # checks scope='marketplace_customer', sets g.current_marketplace_customer
```

This scope has NO `tenant_id` — it is platform-wide. The tenant context comes from `X-API-Key` header on subsequent storefront requests.

---

*Guide prepared June 2026. Codebase at time of writing: medDeliv-server (Flask + PostgreSQL + SQLAlchemy), medDeliv-frontend (React + TypeScript + Tailwind + Zustand), medDeliv-storefront (new — to be created).*
