"""
Campuzon Database Seeder
Seeds the database with initial/sample data for development and testing
"""
from __future__ import annotations
import sys
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from helpers.extensions.database import db
from security.auth import PasswordSecurity
from models.users import Institution, Hall, User, HallType, UserRole
from models.admin import Admin, AdminRole, SystemSetting
from models.store import Store, StoreStatus, Account, AccountType, Subscription, SubscriptionPlan
from models.operations import Product, Category, ProductStatus, Wallet


def seed_institutions():
    """Seed Ghanaian universities"""
    institutions_data = [
        {"name": "University of Ghana", "shortName": "UG", "region": "Greater Accra", "city": "Accra"},
        {"name": "Kwame Nkrumah University of Science and Technology", "shortName": "KNUST", "region": "Ashanti", "city": "Kumasi"},
        {"name": "University of Cape Coast", "shortName": "UCC", "region": "Central", "city": "Cape Coast"},
        {"name": "University of Education, Winneba", "shortName": "UEW", "region": "Central", "city": "Winneba"},
        {"name": "Ghana Institute of Management and Public Administration", "shortName": "GIMPA", "region": "Greater Accra", "city": "Accra"},
        {"name": "Ashesi University", "shortName": "Ashesi", "region": "Eastern", "city": "Berekuso"},
        {"name": "University for Development Studies", "shortName": "UDS", "region": "Northern", "city": "Tamale"},
        {"name": "University of Mines and Technology", "shortName": "UMaT", "region": "Western", "city": "Tarkwa"},
        {"name": "Central University", "shortName": "CU", "region": "Greater Accra", "city": "Accra"},
        {"name": "Academic City University College", "shortName": "ACUC", "region": "Greater Accra", "city": "Accra"},
    ]
    
    institutions = []
    for data in institutions_data:
        existing = Institution.query.filter_by(name=data["name"]).first()
        if not existing:
            institution = Institution(**data)
            db.session.add(institution)
            institutions.append(institution)
            print(f"  ✓ Created institution: {data['name']}")
        else:
            institutions.append(existing)
            print(f"  - Institution exists: {data['name']}")
    
    db.session.commit()
    return institutions


def seed_halls(institutions):
    """Seed halls for institutions"""
    halls_mapping = {
        "University of Ghana": [
            ("Legon Hall", HallType.MIXED), 
            ("Akuafo Hall", HallType.MIXED), 
            ("Mensah Sarbah Hall", HallType.MIXED), 
            ("Volta Hall", HallType.FEMALE),
            ("Commonwealth Hall", HallType.MALE), 
            ("Jean Nelson Aka Hall", HallType.MIXED), 
            ("Alexander Kwapong Hall", HallType.MIXED),
            ("Hilla Limann Hall", HallType.MIXED), 
            ("Elizabeth Frances Sey Hall", HallType.MIXED), 
            ("Pentagon Hostel", HallType.MIXED),
            ("Diamond Hall", HallType.MIXED)
        ],
        "Kwame Nkrumah University of Science and Technology": [
            ("Unity Hall", HallType.MALE), 
            ("University Hall", HallType.MALE), 
            ("Independence Hall", HallType.MALE), 
            ("Queens Hall", HallType.FEMALE),
            ("Republic Hall", HallType.MALE), 
            ("Africa Hall", HallType.MIXED), 
            ("Engineering Hall", HallType.MALE)
        ],
        "University of Cape Coast": [
            ("Oguaa Hall", HallType.MALE), 
            ("Casely Hayford Hall", HallType.MALE), 
            ("Adehye Hall", HallType.FEMALE), 
            ("Atlantic Hall", HallType.MIXED),
            ("Valco Hall", HallType.MIXED), 
            ("SRC Hostel", HallType.MIXED)
        ],
        "Ashesi University": [
            ("Nutor House", HallType.MIXED), 
            ("Okpoti House", HallType.MIXED), 
            ("Nii Noi Nortey House", HallType.MIXED), 
            ("Patrick Awuah House", HallType.MIXED)
        ]
    }
    
    halls = []
    for institution in institutions:
        hall_data = halls_mapping.get(institution.name, [("Main Hall", HallType.MIXED), ("Block A", HallType.MIXED), ("Block B", HallType.MIXED)])
        for hall_name, hall_type in hall_data:
            existing = Hall.query.filter_by(name=hall_name, institutionID=institution.id).first()
            if not existing:
                hall = Hall(
                    name=hall_name,
                    institutionID=institution.id,
                    hallType=hall_type,
                    isActive=True
                )
                db.session.add(hall)
                halls.append(hall)
                print(f"    ✓ Created hall: {hall_name} ({institution.shortName}) - {hall_type.value}")
            else:
                halls.append(existing)
    
    db.session.commit()
    return halls


def seed_admins():
    """Seed admin users"""
    admins_data = [
        {
            "email": "superadmin@campuzon.com",
            "firstName": "Super",
            "lastName": "Admin",
            "role": AdminRole.SUPER_ADMIN.value,
            "isSuperAdmin": True,
            "password": "Admin@123456"
        },
        {
            "email": "admin@campuzon.com",
            "firstName": "System",
            "lastName": "Admin",
            "role": AdminRole.ADMIN.value,
            "isSuperAdmin": False,
            "password": "Admin@123456"
        },
        {
            "email": "support@campuzon.com",
            "firstName": "Support",
            "lastName": "Team",
            "role": AdminRole.SUPPORT.value,
            "isSuperAdmin": False,
            "password": "Support@123456"
        },
        {
            "email": "moderator@campuzon.com",
            "firstName": "Content",
            "lastName": "Moderator",
            "role": AdminRole.MODERATOR.value,
            "isSuperAdmin": False,
            "password": "Mod@123456"
        }
    ]
    
    admins = []
    for data in admins_data:
        existing = Admin.query.filter_by(email=data["email"]).first()
        if not existing:
            admin = Admin(
                email=data["email"],
                firstName=data["firstName"],
                lastName=data["lastName"],
                hPassword=PasswordSecurity.hash_password(data["password"]),
                role=data["role"],
                isSuperAdmin=data["isSuperAdmin"],
                isActive=True,
                twoFactorEnabled=False  # Disabled for testing
            )
            db.session.add(admin)
            admins.append(admin)
            print(f"  ✓ Created admin: {data['email']}")
        else:
            # Update existing admin to disable 2FA for testing
            existing.twoFactorEnabled = False
            admins.append(existing)
            print(f"  - Admin exists: {data['email']} (2FA disabled)")
    
    db.session.commit()
    return admins


def seed_users(institutions, halls):
    """Seed sample users"""
    # Get the first institution and its halls
    ug = next((i for i in institutions if i.shortName == "UG"), institutions[0])
    ug_halls = [h for h in halls if h.institutionID == ug.id]
    
    knust = next((i for i in institutions if i.shortName == "KNUST"), institutions[0])
    knust_halls = [h for h in halls if h.institutionID == knust.id]
    
    users_data = [
        {
            "firstName": "Kofi",
            "lastName": "Mensah",
            "displayName": "Kofi M.",
            "email": "kofi.mensah@example.com",
            "phoneNumber": "+233201234567",
            "password": "Test@123456",
            "institutionID": ug.id,
            "hallID": ug_halls[0].id if ug_halls else None,
            "role": UserRole.SELLER,
            "isOwner": True,
            "isVerified": True,
            "emailVerified": True,
            "phoneVerified": True
        },
        {
            "firstName": "Ama",
            "lastName": "Asante",
            "displayName": "Ama A.",
            "email": "ama.asante@example.com",
            "phoneNumber": "+233209876543",
            "password": "Test@123456",
            "institutionID": ug.id,
            "hallID": ug_halls[1].id if len(ug_halls) > 1 else None,
            "role": UserRole.SELLER,
            "isOwner": True,
            "isVerified": True,
            "emailVerified": True,
            "phoneVerified": True
        },
        {
            "firstName": "Kwame",
            "lastName": "Boateng",
            "displayName": "Kwame B.",
            "email": "kwame.boateng@example.com",
            "phoneNumber": "+233245556666",
            "password": "Test@123456",
            "institutionID": knust.id,
            "hallID": knust_halls[0].id if knust_halls else None,
            "role": UserRole.STUDENT,
            "isOwner": False,
            "isVerified": True,
            "emailVerified": True,
            "phoneVerified": True
        },
        {
            "firstName": "Efua",
            "lastName": "Owusu",
            "displayName": "Efua O.",
            "email": "efua.owusu@example.com",
            "phoneNumber": "+233277778888",
            "password": "Test@123456",
            "institutionID": knust.id,
            "hallID": knust_halls[1].id if len(knust_halls) > 1 else None,
            "role": UserRole.SELLER,
            "isOwner": True,
            "isVerified": True,
            "emailVerified": True,
            "phoneVerified": True
        },
        {
            "firstName": "Yaw",
            "lastName": "Adjei",
            "displayName": "Yaw A.",
            "email": "yaw.adjei@example.com",
            "phoneNumber": "+233233334444",
            "password": "Test@123456",
            "institutionID": ug.id,
            "hallID": None,
            "role": UserRole.STUDENT,
            "isOwner": False,
            "isVerified": False,
            "emailVerified": False,
            "phoneVerified": False
        }
    ]
    
    users = []
    for data in users_data:
        existing = User.query.filter_by(email=data["email"]).first()
        if not existing:
            user = User(
                firstName=data["firstName"],
                lastName=data["lastName"],
                displayName=data["displayName"],
                email=data["email"],
                phoneNumber=data["phoneNumber"],
                hPassword=PasswordSecurity.hash_password(data["password"]),
                institutionID=data["institutionID"],
                hallID=data["hallID"],
                role=data["role"],
                isOwner=data["isOwner"],
                isActive=True,
                isVerified=data["isVerified"],
                emailVerified=data["emailVerified"],
                phoneVerified=data["phoneVerified"]
            )
            db.session.add(user)
            users.append(user)
            print(f"  ✓ Created user: {data['email']} ({data['role'].value})")
        else:
            users.append(existing)
            print(f"  - User exists: {data['email']}")
    
    db.session.commit()
    return users


def seed_stores(users, institutions, halls, admins):
    """Seed sample stores"""
    # Get users who are store owners
    owner_users = [u for u in users if u.isOwner]
    
    if len(owner_users) < 1:
        print("  ⚠ No owner users found, skipping store creation")
        return []
    
    admin = admins[0] if admins else None
    
    stores_data = [
        {
            "ownerID": owner_users[0].id,
            "storeName": "TechHub Campus",
            "storeSlug": "techhub-campus",
            "description": "Your one-stop shop for all tech accessories on campus. Chargers, earphones, phone cases, and more!",
            "email": owner_users[0].email,
            "phoneNumber": owner_users[0].phoneNumber,
            "institutionID": owner_users[0].institutionID,
            "hallID": owner_users[0].hallID,
            "status": StoreStatus.ACTIVE,
            "isVerified": True
        },
        {
            "ownerID": owner_users[1].id if len(owner_users) > 1 else owner_users[0].id,
            "storeName": "Campus Bites",
            "storeSlug": "campus-bites",
            "description": "Delicious snacks, drinks, and groceries delivered to your hall. Open 24/7!",
            "email": owner_users[1].email if len(owner_users) > 1 else owner_users[0].email,
            "phoneNumber": owner_users[1].phoneNumber if len(owner_users) > 1 else owner_users[0].phoneNumber,
            "institutionID": owner_users[1].institutionID if len(owner_users) > 1 else owner_users[0].institutionID,
            "hallID": owner_users[1].hallID if len(owner_users) > 1 else owner_users[0].hallID,
            "status": StoreStatus.ACTIVE,
            "isVerified": True
        },
        {
            "ownerID": owner_users[2].id if len(owner_users) > 2 else owner_users[0].id,
            "storeName": "Style Avenue",
            "storeSlug": "style-avenue",
            "description": "Trendy fashion and accessories for the modern student. Affordable prices, quality products.",
            "email": owner_users[2].email if len(owner_users) > 2 else owner_users[0].email,
            "phoneNumber": owner_users[2].phoneNumber if len(owner_users) > 2 else owner_users[0].phoneNumber,
            "institutionID": owner_users[2].institutionID if len(owner_users) > 2 else owner_users[0].institutionID,
            "hallID": None,
            "status": StoreStatus.ACTIVE,
            "isVerified": False
        }
    ]
    
    stores = []
    for data in stores_data:
        existing = Store.query.filter_by(storeSlug=data["storeSlug"]).first()
        if not existing:
            store = Store(
                ownerID=data["ownerID"],
                storeName=data["storeName"],
                storeSlug=data["storeSlug"],
                description=data["description"],
                email=data["email"],
                phoneNumber=data["phoneNumber"],
                institutionID=data["institutionID"],
                hallID=data["hallID"],
                status=data["status"],
                isVerified=data["isVerified"],
                productCount=0,
                approvedAt=datetime.now(timezone.utc) if data["status"] == StoreStatus.ACTIVE else None,
                approvedBy=admin.id if admin and data["status"] == StoreStatus.ACTIVE else None
            )
            db.session.add(store)
            stores.append(store)
            print(f"  ✓ Created store: {data['storeName']}")
        else:
            stores.append(existing)
            print(f"  - Store exists: {data['storeName']}")
    
    db.session.commit()
    return stores


def seed_products(stores):
    """Seed sample products"""
    if not stores:
        print("  ⚠ No stores found, skipping product creation")
        return []
    
    products_data = [
        # TechHub Campus products
        {
            "storeID": stores[0].id,
            "name": "USB-C Fast Charger",
            "slug": "usb-c-fast-charger",
            "description": "65W USB-C fast charger compatible with laptops, phones, and tablets. Perfect for students on the go.",
            "price": Decimal("85.00"),
            "comparePrice": Decimal("120.00"),
            "quantity": 25,
            "category": Category.ELECTRONICS,
            "tags": ["charger", "usb-c", "fast-charging", "laptop"],
            "images": ["https://picsum.photos/seed/charger/400/400"],
            "status": ProductStatus.ACTIVE,
            "isFeatured": True  # Featured product
        },
        {
            "storeID": stores[0].id,
            "name": "Wireless Earbuds Pro",
            "slug": "wireless-earbuds-pro",
            "description": "High-quality wireless earbuds with noise cancellation. 24-hour battery life with charging case.",
            "price": Decimal("150.00"),
            "comparePrice": Decimal("200.00"),
            "quantity": 15,
            "category": Category.ELECTRONICS,
            "tags": ["earbuds", "wireless", "noise-cancellation"],
            "images": ["https://picsum.photos/seed/earbuds/400/400"],
            "status": ProductStatus.ACTIVE,
            "isFeatured": True  # Featured product
        },
        {
            "storeID": stores[0].id,
            "name": "Phone Case - Clear",
            "slug": "phone-case-clear",
            "description": "Crystal clear phone case for various models. Shock-resistant and slim design.",
            "price": Decimal("25.00"),
            "quantity": 50,
            "category": Category.ELECTRONICS,
            "tags": ["phone-case", "accessories"],
            "images": ["https://picsum.photos/seed/case/400/400"],
            "status": ProductStatus.ACTIVE
        },
        # Campus Bites products
        {
            "storeID": stores[1].id if len(stores) > 1 else stores[0].id,
            "name": "Instant Noodles Pack (5)",
            "slug": "instant-noodles-pack-5",
            "description": "Pack of 5 instant noodles. Perfect for late-night study sessions.",
            "price": Decimal("15.00"),
            "quantity": 100,
            "category": Category.FOOD,
            "tags": ["noodles", "instant", "snacks"],
            "images": ["https://picsum.photos/seed/noodles/400/400"],
            "status": ProductStatus.ACTIVE,
            "isFeatured": True  # Featured product for Basic plan store
        },
        {
            "storeID": stores[1].id if len(stores) > 1 else stores[0].id,
            "name": "Energy Drink Pack (6)",
            "slug": "energy-drink-pack-6",
            "description": "Stay energized during exams! Pack of 6 energy drinks.",
            "price": Decimal("45.00"),
            "comparePrice": Decimal("54.00"),
            "quantity": 30,
            "category": Category.GROCERIES,
            "tags": ["drinks", "energy", "beverages"],
            "images": ["https://picsum.photos/seed/energy/400/400"],
            "status": ProductStatus.ACTIVE
        },
        {
            "storeID": stores[1].id if len(stores) > 1 else stores[0].id,
            "name": "Biscuit Variety Box",
            "slug": "biscuit-variety-box",
            "description": "Assorted biscuits and cookies. Great for sharing with friends.",
            "price": Decimal("30.00"),
            "quantity": 40,
            "category": Category.FOOD,
            "tags": ["biscuits", "snacks", "cookies"],
            "images": ["https://picsum.photos/seed/biscuits/400/400"],
            "status": ProductStatus.ACTIVE
        },
        # Style Avenue products
        {
            "storeID": stores[2].id if len(stores) > 2 else stores[0].id,
            "name": "Campus Hoodie - Black",
            "slug": "campus-hoodie-black",
            "description": "Comfortable cotton blend hoodie. Perfect for lectures and hangouts.",
            "price": Decimal("120.00"),
            "comparePrice": Decimal("150.00"),
            "quantity": 20,
            "category": Category.FASHION,
            "tags": ["hoodie", "fashion", "clothing"],
            "images": ["https://picsum.photos/seed/hoodie/400/400"],
            "status": ProductStatus.ACTIVE
        },
        {
            "storeID": stores[2].id if len(stores) > 2 else stores[0].id,
            "name": "Student Backpack",
            "slug": "student-backpack",
            "description": "Durable backpack with laptop compartment. Multiple pockets for organization.",
            "price": Decimal("95.00"),
            "quantity": 15,
            "category": Category.FASHION,
            "tags": ["backpack", "bags", "school"],
            "images": ["https://picsum.photos/seed/backpack/400/400"],
            "status": ProductStatus.ACTIVE
        },
        {
            "storeID": stores[2].id if len(stores) > 2 else stores[0].id,
            "name": "Trendy Sunglasses",
            "slug": "trendy-sunglasses",
            "description": "UV-protected sunglasses. Multiple styles available.",
            "price": Decimal("40.00"),
            "quantity": 35,
            "category": Category.FASHION,
            "tags": ["sunglasses", "accessories", "fashion"],
            "images": ["https://picsum.photos/seed/sunglasses/400/400"],
            "status": ProductStatus.ACTIVE
        },
        # Books and Stationery
        {
            "storeID": stores[0].id,
            "name": "A4 Notebook Bundle (3)",
            "slug": "a4-notebook-bundle-3",
            "description": "Pack of 3 high-quality A4 notebooks. 200 pages each.",
            "price": Decimal("35.00"),
            "quantity": 60,
            "category": Category.STATIONERY,
            "tags": ["notebook", "stationery", "school"],
            "images": ["https://picsum.photos/seed/notebook/400/400"],
            "status": ProductStatus.ACTIVE
        }
    ]
    
    products = []
    store_product_counts = {}  # Track product counts per store
    
    for data in products_data:
        existing = Product.query.filter_by(slug=data["slug"], storeID=data["storeID"]).first()
        if not existing:
            is_featured = data.get("isFeatured", False)
            
            product = Product(
                storeID=data["storeID"],
                name=data["name"],
                slug=data["slug"],
                description=data["description"],
                price=data["price"],
                comparePrice=data.get("comparePrice"),
                quantity=data["quantity"],
                category=data["category"],
                tags=data.get("tags", []),
                images=data.get("images", []),
                thumbnail=data.get("images", [""])[0] if data.get("images") else None,
                status=data["status"],
                isActive=True,
                isFeatured=is_featured,
                featuredAt=datetime.now(timezone.utc) if is_featured else None,
                featuredExpiresAt=datetime.now(timezone.utc) + timedelta(days=30) if is_featured else None
            )
            db.session.add(product)
            products.append(product)
            
            # Track product count per store
            store_id = str(data["storeID"])
            store_product_counts[store_id] = store_product_counts.get(store_id, 0) + 1
            
            featured_str = " " if is_featured else ""
            print(f"  ✓ Created product: {data['name']}{featured_str}")
        else:
            products.append(existing)
            print(f"  - Product exists: {data['name']}")
    
    # Update store product counts
    for store in stores:
        store_id = str(store.id)
        if store_id in store_product_counts:
            store.productCount = store_product_counts[store_id]
    
    db.session.commit()
    return products


def seed_system_settings():
    """Seed system settings"""
    settings_data = [
        {"key": "platform_name", "value": "Campuzon", "valueType": "string", "description": "Platform display name", "isPublic": True},
        {"key": "platform_tagline", "value": "Campus Commerce Made Easy", "valueType": "string", "description": "Platform tagline", "isPublic": True},
        {"key": "support_email", "value": "support@campuzon.com", "valueType": "string", "description": "Support email address", "isPublic": True},
        {"key": "min_order_amount", "value": "5.00", "valueType": "decimal", "description": "Minimum order amount", "isPublic": True},
        {"key": "platform_fee_percentage", "value": "5", "valueType": "integer", "description": "Platform fee percentage", "isPublic": False},
        {"key": "escrow_hold_days", "value": "3", "valueType": "integer", "description": "Days to hold funds in escrow after delivery", "isPublic": False},
        {"key": "max_dispute_days", "value": "7", "valueType": "integer", "description": "Days allowed to raise dispute after delivery", "isPublic": True},
        {"key": "maintenance_mode", "value": "false", "valueType": "boolean", "description": "Enable maintenance mode", "isPublic": False},
    ]
    
    for data in settings_data:
        existing = SystemSetting.query.filter_by(key=data["key"]).first()
        if not existing:
            setting = SystemSetting(**data)
            db.session.add(setting)
            print(f"  ✓ Created setting: {data['key']}")
        else:
            print(f"  - Setting exists: {data['key']}")
    
    db.session.commit()


def seed_subscriptions(stores):
    """Seed store subscriptions with proper limits based on plan"""
    if not stores:
        return
    
    # Plan configurations
    plan_configs = {
        SubscriptionPlan.FREE: {
            "productLimit": 5,
            "featuredProductLimit": 0,
            "duration_days": 30  # 30-day free trial
        },
        SubscriptionPlan.BASIC: {
            "productLimit": 25,
            "featuredProductLimit": 1,
            "duration_days": 30
        },
        SubscriptionPlan.PREMIUM: {
            "productLimit": 60,
            "featuredProductLimit": 5,
            "duration_days": 30
        },
        SubscriptionPlan.ENTERPRISE: {
            "productLimit": -1,  # Unlimited
            "featuredProductLimit": 20,
            "duration_days": 30
        }
    }
    
    for i, store in enumerate(stores):
        existing = Subscription.query.filter_by(storeID=store.id, isActive=True).first()
        if existing:
            # Renew if expired or about to expire
            if existing.expiresAt and existing.expiresAt <= datetime.now(timezone.utc):
                config = plan_configs.get(existing.plan, plan_configs[SubscriptionPlan.FREE])
                existing.startsAt = datetime.now(timezone.utc)
                existing.expiresAt = datetime.now(timezone.utc) + timedelta(days=config["duration_days"])
                print(f" Renewed expired {existing.plan.value} subscription for: {store.storeName}")
            else:
                print(f" Active subscription exists for: {store.storeName}")
        else:
            # Assign different plans to different stores for testing
            if i == 0:
                plan = SubscriptionPlan.PREMIUM  # First store gets premium
            elif i == 1:
                plan = SubscriptionPlan.BASIC   # Second store gets basic
            else:
                plan = SubscriptionPlan.FREE    # Others get free trial
            
            config = plan_configs[plan]
            
            subscription = Subscription(
                storeID=store.id,
                plan=plan,
                isActive=True,
                productLimit=config["productLimit"],
                featuredProductLimit=config["featuredProductLimit"],
                startsAt=datetime.now(timezone.utc),
                expiresAt=datetime.now(timezone.utc) + timedelta(days=config["duration_days"])
            )
            db.session.add(subscription)
            print(f" Created {plan.value} subscription for: {store.storeName} (Products: {config['productLimit']}, Featured: {config['featuredProductLimit']})")
    
    db.session.commit()


def seed_wallets(stores):
    """Seed wallets for stores"""
    if not stores:
        return
    
    for store in stores:
        existing = Wallet.query.filter_by(storeID=store.id).first()
        if not existing:
            wallet = Wallet(
                storeID=store.id,
                balance=Decimal("0.00"),
                pendingBalance=Decimal("0.00"),
                totalEarnings=Decimal("0.00"),
                totalWithdrawn=Decimal("0.00"),
                totalCommission=Decimal("0.00"),
                minWithdrawal=Decimal("50.00"),
                dailyWithdrawalLimit=Decimal("5000.00"),
                isActive=True,
                isFrozen=False
            )
            db.session.add(wallet)
            print(f" Created wallet for: {store.storeName}")
    
    db.session.commit()


def run_seed():
    """Main seeding function"""
    app = create_app()
    
    with app.app_context():
        print("\n" + "="*50)
        print("CAMPUZON DATABASE SEEDER")
        print("="*50 + "\n")
        
        print("Seeding Institutions...")
        institutions = seed_institutions()
        
        print("\nSeeding Halls...")
        halls = seed_halls(institutions)
        
        print("\nSeeding Admins...")
        admins = seed_admins()
        
        print("\nSeeding Users...")
        users = seed_users(institutions, halls)
        
        print("\nSeeding Stores...")
        stores = seed_stores(users, institutions, halls, admins)
        
        print("\nSeeding Products...")
        products = seed_products(stores)
        
        print("\nSeeding Subscriptions...")
        seed_subscriptions(stores)
        
        print("\nSeeding Wallets...")
        seed_wallets(stores)
        
        print("\nSeeding System Settings...")
        seed_system_settings()
        
        print("\n" + "="*50)
        print("DATABASE SEEDING COMPLETE!")
        print("="*50)
        
        # Print summary
        print("\nSummary:")
        print(f"   Institutions: {len(institutions)}")
        print(f"   Halls: {len(halls)}")
        print(f"   Admins: {len(admins)}")
        print(f"   Users: {len(users)}")
        print(f"   Stores: {len(stores)}")
        print(f"   Products: {len(products)}")
        
        # Count featured products
        featured_count = sum(1 for p in products if hasattr(p, 'isFeatured') and p.isFeatured)
        print(f"   Featured Products: {featured_count}")
        
        print("\nSubscription Plans:")
        print("   TechHub Campus: PREMIUM (60 products, 5 featured)")
        print("   Campus Bites: BASIC (25 products, 1 featured)")
        print("   Style Avenue: FREE (5 products, 0 featured) - 30 day trial")
        
        print("\nTest Credentials:")
        print("   Admin Login:")
        print("     Email: superadmin@campuzon.com")
        print("     Password: Admin@123456")
        print("\n   Store Owner (TechHub - Premium):")
        print("     Email: kofi.mensah@example.com")
        print("     Password: Test@123456")
        print("\n   Store Owner (Campus Bites - Basic):")
        print("     Email: ama.asante@example.com")
        print("     Password: Test@123456")
        print("\n   Store Owner (Style Avenue - Free):")
        print("     Email: efua.owusu@example.com")
        print("     Password: Test@123456")
        print("\n   Buyer (No Store):")
        print("     Email: kwame.boateng@example.com")
        print("     Password: Test@123456")
        print("")


if __name__ == "__main__":
    run_seed()
