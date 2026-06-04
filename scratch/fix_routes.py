import os
import re

FILES = ['products.py', 'orders.py', 'dashboard.py', 'settings.py', 'wallet.py']
DIR = 'routes/tenant'

for fname in FILES:
    filepath = os.path.join(DIR, fname)
    if not os.path.exists(filepath):
        continue
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    # Fix tenant.name -> tenant.business_name
    content = content.replace("tenant.name", "tenant.business_name")
    
    # Fix store_name -> business_name in dashboard.py (if any)
    content = content.replace("store_name", "business_name")
    
    # Fix tenant.status != TenantStatus.ACTIVE -> not tenant.is_active
    content = content.replace("tenant.status != TenantStatus.ACTIVE", "not tenant.is_active")
    content = content.replace("tenant.status", "tenant.is_active")
    
    # Fix tenant.productCount
    content = re.sub(r'tenant\.productCount \+= 1', '', content)
    content = content.replace("tenant.productCount", "Product.query.filter_by(tenant_id=tenant.id).count()")
    
    # Fix store_name in Create Store logic
    content = content.replace("tenantName", "business_name")
    content = content.replace("tenant.storeName", "tenant.business_name")
    content = content.replace("tenant.storeSlug", "tenant.slug")

    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(content)

print("Fixes applied.")
