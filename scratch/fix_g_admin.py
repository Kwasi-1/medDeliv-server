import os
import re

auth_path = 'security/auth.py'
with open(auth_path, 'r', encoding='utf-8') as f:
    content = f.read()

content = content.replace('g.current_admin = admin', 'g.current_platform_admin = admin')

with open(auth_path, 'w', encoding='utf-8') as f:
    f.write(content)

print("Updated g.current_platform_admin in security/auth.py")
