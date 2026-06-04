import os
import glob
import re

platform_dir = 'routes/platform'
files = glob.glob(os.path.join(platform_dir, '*.py'))

for file in files:
    with open(file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Blueprint names
    content = content.replace("Blueprint('admin_", "Blueprint('platform_")
    content = content.replace('Blueprint("admin_', 'Blueprint("platform_')
    
    # URL prefixes
    content = content.replace("url_prefix='/api/v1/admin", "url_prefix='/api/v1/platform")
    content = content.replace('url_prefix="/api/v1/admin', 'url_prefix="/api/v1/platform')
    
    # Imports
    content = content.replace('from security.auth import admin_required', 'from security.auth import platform_admin_required')
    content = content.replace('@admin_required', '@platform_admin_required')
    
    # Variable renames
    content = content.replace('g.current_admin', 'g.current_platform_admin')
    
    # Blueprint variable names
    content = re.sub(r'admin_(\w+)_bp', r'platform_\1_bp', content)
    
    with open(file, 'w', encoding='utf-8') as f:
        f.write(content)

print("Updated blueprints in routes/platform")
