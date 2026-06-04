import os
import re

FILES = ['products.py', 'orders.py', 'dashboard.py', 'settings.py', 'wallet.py']
IN_DIR = 'routes/store'
OUT_DIR = 'routes/tenant'

for fname in FILES:
    if not os.path.exists(os.path.join(IN_DIR, fname)):
        print(f"Skipping {fname}, does not exist.")
        continue
    with open(os.path.join(IN_DIR, fname), 'r', encoding='utf-8') as f:
        content = f.read()

    # 1. Blueprint names and prefixes
    bp_name = fname.replace('.py', '')
    content = content.replace(f"store_{bp_name}_bp", f"tenant_{bp_name}_bp")
    content = content.replace(f"Blueprint('store_{bp_name}'", f"Blueprint('tenant_{bp_name}'")
    content = content.replace(f"/api/v1/store", f"/api/v1/tenant")

    # 2. Imports and decorators
    content = content.replace("from security.auth import store_owner_required", "from security.auth import staff_required")
    content = content.replace("from security.auth import jwt_required, store_owner_required", "from security.auth import jwt_required, staff_required")
    content = content.replace("@store_owner_required", "@staff_required()")
    
    # Also add Tenant import if Store is imported
    if "from models.store import" in content and "from models.tenants import" not in content:
        content = content.replace("from models.store import ", "from models.tenants import Tenant\nfrom models.store import ")
    
    # 3. User -> Staff & Tenant
    content = content.replace("user = g.current_user", "staff = g.current_staff\n        tenant = g.current_tenant")
    
    # 4. storeID -> tenant_id in queries
    content = content.replace("storeID=store.id", "tenant_id=tenant.id")
    content = content.replace("storeID=", "tenant_id=")
    content = content.replace("storeID == ", "tenant_id == ")
    content = content.replace("storeId", "tenantId")
    
    # 5. Handle store = Store.query...
    content = re.sub(r'store = Store\.query\.filter_by\(ownerID=user\.id\)\.first\(\)', '', content)
    # We don't need the 'if not store:' check because staff_required ensures tenant exists, 
    # but to avoid syntax errors from removing it, we can just replace 'if not store:' with 'if not tenant:' 
    content = content.replace("if not store:", "if not tenant:")
    
    # Replace references to store object with tenant
    content = re.sub(r'\bstore\.', 'tenant.', content)
    
    # Fix store.storeName -> tenant.name
    content = content.replace("tenant.storeName", "tenant.name")
    
    # Fix store_name -> tenant_name
    content = content.replace("store_name", "tenant_name")
    
    # Fix Store.query -> Tenant.query
    content = content.replace("Store.query", "Tenant.query")
    content = content.replace("StoreStatus", "TenantStatus")

    # Fix Store( -> Tenant(
    content = content.replace("Store(", "Tenant(")
    
    with open(os.path.join(OUT_DIR, fname), 'w', encoding='utf-8') as f:
        f.write(content)

print("Migration script executed.")
