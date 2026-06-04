"""
Comprehensive Step 7 audit fixer:
1. Remove routes/platform/admin/ (old admin routes no longer needed — new platform routes are at platform level)
2. Fix tenant/settings.py — remove hall/institution references, fix Store.query calls
3. Fix tenant/dashboard.py — strip out legacy create_store endpoint, fix imports
4. Fix tenant/orders.py — remove hall.name references
"""
import os
import re
import shutil

BASE = r'.'

# ────────────────────────────────────────────────
# 1. Remove routes/platform/admin/ (old files - obsolete)
# ────────────────────────────────────────────────
admin_subdir = os.path.join(BASE, 'routes', 'platform', 'admin')
if os.path.exists(admin_subdir):
    shutil.rmtree(admin_subdir)
    print("Removed routes/platform/admin/ (legacy)")

# ────────────────────────────────────────────────
# 2. Fix tenant/settings.py
# ────────────────────────────────────────────────
settings_path = os.path.join(BASE, 'routes', 'tenant', 'settings.py')
with open(settings_path, 'r', encoding='utf-8') as f:
    content = f.read()

# Remove from models.store import ...
content = re.sub(
    r'from models\.store import Store, TenantStatus, Subscription, SubscriptionPlan, Account, AccountType\r?\n',
    'from models.store import Subscription, SubscriptionPlan, Account, AccountType\n',
    content
)

# Remove hall/institution refs in get_settings() response
content = content.replace(
    '"institutionName": tenant.institution.name if tenant.institution else None,\n                "hallName": tenant.hall.name if tenant.hall else None',
    '"address": getattr(tenant, "address", None)'
)

# Fix update_location route — remove entire Hall lookup, replace with simple address update
old_location = '''        from models.users import Hall
        
        if 'hallId' in data:
            if data['hallId']:
                hall = Hall.query.filter_by(id=data['hallId']).first()
                if not hall:
                    return jsonify({
                        "error": {
                            "status": "NOT_FOUND",
                            "message": "Hall not found",
                            "code": 404
                        }
                    }), 404
                
                tenant.hallID = hall.id
                tenant.institutionID = hall.institutionID
            else:
                tenant.hallID = None
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Location updated",
                "code": 200,
                "data": {
                    "institutionId": str(tenant.institutionID) if tenant.institutionID else None,
                    "hallId": str(tenant.hallID) if tenant.hallID else None,
                    "institutionName": tenant.institution.name if tenant.institution else None,
                    "hallName": tenant.hall.name if tenant.hall else None
                }
            }
        }), 200'''

new_location = '''        if 'address' in data:
            tenant.address = data['address']
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Location updated",
                "code": 200,
                "data": {
                    "address": getattr(tenant, "address", None)
                }
            }
        }), 200'''

content = content.replace(old_location, new_location)

# Fix second hallName reference in get_settings response
content = content.replace(
    '"hallName": tenant.hall.name if tenant.hall else None',
    '"address": getattr(tenant, "address", None)'
)

with open(settings_path, 'w', encoding='utf-8') as f:
    f.write(content)
print("Fixed routes/tenant/settings.py")

# ────────────────────────────────────────────────
# 3. Fix tenant/orders.py — remove hall.name refs
# ────────────────────────────────────────────────
orders_path = os.path.join(BASE, 'routes', 'tenant', 'orders.py')
with open(orders_path, 'r', encoding='utf-8') as f:
    content = f.read()

# Remove hall.name references (replace with delivery address)
content = content.replace(
    '"hallName": order.user.hall.name if order.user and order.user.hall else None,',
    '"deliveryAddress": order.deliveryAddress,'
)

with open(orders_path, 'w', encoding='utf-8') as f:
    f.write(content)
print("Fixed routes/tenant/orders.py")

# ────────────────────────────────────────────────
# 4. Fix tenant/dashboard.py — remove legacy create_store, fix imports
# ────────────────────────────────────────────────
dashboard_path = os.path.join(BASE, 'routes', 'tenant', 'dashboard.py')
with open(dashboard_path, 'r', encoding='utf-8') as f:
    content = f.read()

# Fix imports: remove models.store and models.users imports, jwt_required
content = content.replace(
    'from security.auth import jwt_required, staff_required',
    'from security.auth import staff_required'
)
content = content.replace(
    'from models.store import Store, TenantStatus, Account, Subscription\n',
    'from models.store import Subscription\n'
)
content = content.replace(
    'from models.users import User\n',
    ''
)
content = content.replace(
    'from models.chat import Conversation\n',
    ''
)

# Remove the create_store route — tenant creation is now platform admin only
# Find and remove the entire @jwt_required create_store route
create_store_pattern = re.compile(
    r"@tenant_dashboard_bp\.route\('/create'.*?(?=\n@tenant_dashboard_bp\.route|\Z)",
    re.DOTALL
)
content = create_store_pattern.sub('', content)

with open(dashboard_path, 'w', encoding='utf-8') as f:
    f.write(content)
print("Fixed routes/tenant/dashboard.py")

print("\nAll Step 7 audit fixes applied.")
