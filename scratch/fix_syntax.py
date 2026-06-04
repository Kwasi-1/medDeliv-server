import os
import re

dashboard_path = 'routes/tenant/dashboard.py'
with open(dashboard_path, 'r', encoding='utf-8') as f:
    content = f.read()

# Replace the broken syntax in create_store
content = re.sub(r'existing_\s*if existing_store:', 'existing_store = None\n        if existing_store:', content)

with open(dashboard_path, 'w', encoding='utf-8') as f:
    f.write(content)

settings_path = 'routes/tenant/settings.py'
with open(settings_path, 'r', encoding='utf-8') as f:
    content = f.read()

# Replace the broken syntax in settings
content = re.sub(r'if not store or str\(tenant\.id\) != store_id:', 'if str(tenant.id) != store_id:', content)
# Replace user.email with staff.email
content = content.replace("user.email", "staff.email")
# Replace user.id with staff.id
content = content.replace("user.id", "staff.id")
# Fix store.autoResponderEnabled -> tenant.autoResponderEnabled
content = content.replace("store.autoResponderEnabled", "tenant.autoResponderEnabled")
content = content.replace("store.autoResponderName", "tenant.autoResponderName")
content = content.replace("store.autoResponderConfig", "tenant.autoResponderConfig")

with open(settings_path, 'w', encoding='utf-8') as f:
    f.write(content)

print("Fixes applied.")
