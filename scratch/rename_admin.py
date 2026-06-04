import os
import re

with open('models/platform.py', 'r', encoding='utf-8') as f:
    content = f.read()

content = content.replace('class Admin', 'class PlatformAdmin')
content = content.replace('AdminRole', 'PlatformAdminRole')
content = content.replace('AdminStatus', 'PlatformAdminStatus')
content = content.replace('admin_id', 'platform_admin_id')
content = content.replace('adminID', 'platformAdminID')

with open('models/platform.py', 'w', encoding='utf-8') as f:
    f.write(content)

with open('security/auth.py', 'r', encoding='utf-8') as f:
    content = f.read()

content = content.replace('from models.admin import Admin', 'from models.platform import PlatformAdmin')
content = content.replace('admin = Admin.', 'admin = PlatformAdmin.')

with open('security/auth.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("Updated models/platform.py and security/auth.py")
