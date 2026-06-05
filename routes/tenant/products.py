"""
Store Products Routes
Product CRUD for store owners
"""
from __future__ import annotations
from typing import Any
from flask import Blueprint, request, jsonify, g
from datetime import datetime, timedelta, timezone
from sqlalchemy import func
import logging
from decimal import Decimal

from helpers.custom.file_upload import FileUploadService
from helpers.extensions.database import db
from helpers.extensions.cache import cache
from helpers.custom.utils import validate_uuid, generate_slug, sanitize_input
from security.auth import staff_required
from models.tenants import Tenant

from models.operations import Product, ProductStatus, Category, DosageForm, DrugCategory
from functions.tenant.product_management import ProductManager

logger = logging.getLogger(__name__)

tenant_products_bp = Blueprint('tenant_products', __name__, url_prefix='/api/v1/tenant/products')


@tenant_products_bp.route('', methods=['GET'])
@staff_required()
def get_products():
    """Get store products with filtering"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        page = request.args.get('page', 1, type=int)
        per_page = min(request.args.get('per_page', 20, type=int), 100)
        status = request.args.get('status')
        category = request.args.get('category')
        search = request.args.get('search')
        sort = request.args.get('sort', 'newest')
        
        query = Product.query.filter_by(tenant_id=tenant.id)
        
        # Filter by status
        if status:
            try:
                query = query.filter_by(status=ProductStatus(status))
            except ValueError:
                pass
        
        # Filter by category
        if category:
            try:
                query = query.filter_by(category=Category(category))
            except ValueError:
                pass
        
        # Search
        if search:
            search_term = f"%{search}%"
            query = query.filter(
                db.or_(
                    Product.name.ilike(search_term),
                    Product.description.ilike(search_term)
                )
            )
        
        # Sorting
        if sort == 'newest':
            query = query.order_by(Product.dateCreated.desc())
        elif sort == 'oldest':
            query = query.order_by(Product.dateCreated.asc())
        elif sort == 'price_high':
            query = query.order_by(Product.price.desc())
        elif sort == 'price_low':
            query = query.order_by(Product.price.asc())
        elif sort == 'name':
            query = query.order_by(Product.name.asc())
        elif sort == 'stock':
            query = query.order_by(Product.quantity.asc())
        else:
            query = query.order_by(Product.dateCreated.desc())
        
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "products": [p.to_dict(include_store=False) for p in pagination.items],
                    "pagination": {
                        "page": pagination.page,
                        "perPage": pagination.per_page,
                        "total": pagination.total,
                        "pages": pagination.pages,
                        "hasNext": pagination.has_next,
                        "hasPrev": pagination.has_prev
                    }
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get store products error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('/<product_id>', methods=['GET'])
@staff_required()
def get_product(product_id: str):
    """Get single product"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        product = Product.query.filter_by(
            id=product_id,
            tenant_id=tenant.id
        ).first()
        
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found",
                    "code": 404
                }
            }), 404
        
        product_data = product.to_dict(include_store=False)
        
        # Include sales stats
        from models.operations import OrderItem, Order, OrderStatus
        sold_count = db.session.query(
            func.sum(OrderItem.quantity)
        ).join(Order).filter(
            OrderItem.productID == product.id,
            Order.status.in_([OrderStatus.DELIVERED, OrderStatus.COMPLETED])
        ).scalar() or 0
        
        product_data["stats"] = {
            "sold": int(sold_count),
            "views": product.viewCount
        }
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "product": product_data
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Get product error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('', methods=['POST'])
@staff_required()
def create_product():
    """Create a new product with image upload"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        # Handle multipart form data (for file uploads)
        if request.content_type and 'multipart/form-data' in request.content_type:
            data: dict[str, Any] = request.form.to_dict()
            # Handle tags as JSON string if provided
            if 'tags' in data and isinstance(data['tags'], str):
                import json
                try:
                    data['tags'] = json.loads(data['tags'])
                except:
                    data['tags'] = []
            # Handle specifications as JSON string if provided
            if 'specifications' in data and isinstance(data['specifications'], str):
                import json
                try:
                    data['specifications'] = json.loads(data['specifications'])
                except:
                    data['specifications'] = {}
        else:
            data = request.get_json() or {}
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Check store status
        if not tenant.is_active:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Your store is not active. Please wait for approval.",
                    "code": 403
                }
            }), 403
        
        # Check subscription
        subscription = Subscription.query.filter_by(tenant_id=tenant.id, isActive=True).first()
        if not subscription:
            return jsonify({
                "error": {
                    "status": "SUBSCRIPTION_REQUIRED",
                    "message": "No active subscription found. Please subscribe to a plan to add products.",
                    "code": 403
                }
            }), 403
        
        # Check if subscription has expired
        if subscription.expiresAt and subscription.expiresAt < datetime.now(timezone.utc):
            # Deactivate the expired subscription
            subscription.isActive = False
            db.session.commit()
            return jsonify({
                "error": {
                    "status": "SUBSCRIPTION_EXPIRED",
                    "message": "Your subscription has expired. Please renew your subscription to continue adding products.",
                    "code": 403
                }
            }), 403
        
        # Check product limit (-1 means unlimited for ENTERPRISE plan)
        if subscription.productLimit != -1 and Product.query.filter_by(tenant_id=tenant.id).count() >= subscription.productLimit:
            return jsonify({
                "error": {
                    "status": "LIMIT_REACHED",
                    "message": f"Product limit reached ({subscription.productLimit} products). Please upgrade your subscription to add more products.",
                    "code": 403
                }
            }), 403
        
        # Validate required fields (excluding file - checked separately)
        required_fields = ['name', 'price', 'quantity', 'category']
        for field in required_fields:
            if field not in data or data.get(field) is None or data.get(field) == '':
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": f"{field} is required",
                        "code": 400
                    }
                }), 400
        
        if 'file' not in request.files:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Product image is required",
                    "code": 400
                }
            }), 400
        
        files = request.files.getlist('file')
        
        # Validate price
        try:
            price = float(data['price'])
            if price <= 0:
                raise ValueError("Price must be positive")
        except (ValueError, TypeError):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid price",
                    "code": 400
                }
            }), 400
        
        # Validate quantity
        try:
            quantity = int(data['quantity'])
            if quantity < 0:
                raise ValueError("Quantity must be non-negative")
        except (ValueError, TypeError):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid quantity",
                    "code": 400
                }
            }), 400
        
        # Validate category
        try:
            category = Category(data['category'])
        except ValueError:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid category",
                    "code": 400
                }
            }), 400
        
        # Generate slug
        name = sanitize_input(data['name'].strip())
        slug = generate_slug(name, max_length=20)
        
        uploaded_urls = []
        for file in files:
            upload_result = FileUploadService.upload_image(
                file,
                folder=f"{tenant.business_name}-products"
            )
            
            if upload_result["success"]:
                uploaded_urls.append(upload_result["url"])
            else:
                return jsonify({
                    "error": {
                        "status": "UPLOAD_ERROR",
                        "message": upload_result["error"],
                        "code": 400
                    }
                }), 400
        
        if not uploaded_urls:
            return jsonify({
                "error": {
                    "status": "UPLOAD_ERROR",
                    "message": "Failed to upload any images",
                    "code": 400
                }
            }), 400

        # Determine status
        status = ProductStatus.SOLD_OUT if quantity <= 0 else ProductStatus.ACTIVE
        if 'status' in data:
            try:
                status = ProductStatus(data['status'])
            except ValueError:
                pass

        # dosage_form
        dosage_form_val = data.get('dosage_form')
        dosage_form = None
        if dosage_form_val:
            try:
                dosage_form = DosageForm(dosage_form_val)
            except ValueError:
                pass

        # drug_category
        drug_category_val = data.get('drug_category')
        drug_category = None
        if drug_category_val:
            try:
                drug_category = DrugCategory(drug_category_val)
            except ValueError:
                pass

        # Create product
        product = Product(
            tenant_id=tenant.id,
            name=name[:200],
            slug=slug,
            description=sanitize_input(data.get('description', ''))[:2000] if data.get('description') else None,
            price=price,
            comparePrice=float(data['comparePrice']) if data.get('comparePrice') else None,
            quantity=quantity,
            category=category,
            tags=data.get('tags', [])[:10] if data.get('tags') else [],
            images=uploaded_urls,
            thumbnail=uploaded_urls[0] if uploaded_urls else None,
            status=status,
            isFeatured=str(data.get('is_featured', 'false')).lower() == 'true',
            dosage_form=dosage_form,
            drug_category=drug_category,
            strength=sanitize_input(data.get('strength', ''))[:50] if data.get('strength') else None,
            requires_rx=str(data.get('requires_rx', 'false')).lower() == 'true',
            manufacturer=sanitize_input(data.get('manufacturer', ''))[:150] if data.get('manufacturer') else None,
            nafdac_number=sanitize_input(data.get('nafdac_number', ''))[:50] if data.get('nafdac_number') else None,
            generic_name=sanitize_input(data.get('generic_name', ''))[:200] if data.get('generic_name') else None,
            brand_name=sanitize_input(data.get('brand_name', ''))[:200] if data.get('brand_name') else None
        )
        
        db.session.add(product)
        
        
        db.session.commit()
        
        # Invalidate product cache
        cache.delete_many([
            f"store_products:{tenant.id}",
            "featured_products",
            f"category_products:{category.value}"
        ])
        
        return jsonify({
            "success": {
                "status": "CREATED",
                "message": "Product created successfully",
                "code": 201,
                "data": {
                    "product": product.to_dict(include_store=False)
                }
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Create product error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('/<product_id>', methods=['PUT'])
@staff_required()
def update_product(product_id: str):
    """Update a product"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        product = Product.query.filter_by(
            id=product_id,
            tenant_id=tenant.id
        ).first()
        
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found",
                    "code": 404
                }
            }), 404
        
        # Update fields
        if 'name' in data:
            product.name = sanitize_input(data['name'].strip())[:200]
        
        if 'description' in data:
            product.description = sanitize_input(data['description'])[:2000] if data['description'] else None
        
        if 'price' in data:
            try:
                price = float(data['price'])
                if price <= 0:
                    raise ValueError("Price must be positive")
                product.price = price
            except (ValueError, TypeError):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Invalid price",
                        "code": 400
                    }
                }), 400
        
        if 'discountPrice' in data:
            if data['discountPrice'] is None:
                product.discountPrice = None
            else:
                try:
                    product.discountPrice = float(data['discountPrice'])
                except (ValueError, TypeError):
                    return jsonify({
                        "error": {
                            "status": "VALIDATION_ERROR",
                            "message": "Invalid discount price",
                            "code": 400
                        }
                    }), 400
        
        if 'quantity' in data:
            try:
                quantity = int(data['quantity'])
                if quantity < 0:
                    raise ValueError("Quantity must be non-negative")
                product.quantity = quantity
                
                # Update status based on quantity
                if quantity == 0 and product.status == ProductStatus.ACTIVE:
                    product.status = ProductStatus.SOLD_OUT
                elif quantity > 0 and product.status == ProductStatus.SOLD_OUT:
                    product.status = ProductStatus.ACTIVE
            except (ValueError, TypeError):
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Invalid quantity",
                        "code": 400
                    }
                }), 400
        
        if 'category' in data:
            try:
                product.category = Category(data['category'])
            except ValueError:
                return jsonify({
                    "error": {
                        "status": "VALIDATION_ERROR",
                        "message": "Invalid category",
                        "code": 400
                    }
                }), 400
        
        if 'tags' in data:
            product.tags = data['tags'][:10] if data['tags'] else []
        
        if 'images' in data:
            product.images = data['images'][:6] if data['images'] else []
        
        if 'specifications' in data:
            product.specifications = data['specifications']

        if 'status' in data:
            try:
                product.status = ProductStatus(data['status'])
            except ValueError:
                pass
                
        if 'thumbnail' in data:
            product.thumbnail = data['thumbnail']
            
        if 'isFeatured' in data:
            product.isFeatured = str(data['isFeatured']).lower() == 'true'

        if 'dosage_form' in data:
            dosage_form_val = data['dosage_form']
            if not dosage_form_val:
                product.dosage_form = None
            else:
                try:
                    product.dosage_form = DosageForm(dosage_form_val)
                except ValueError:
                    pass

        if 'drug_category' in data:
            drug_category_val = data['drug_category']
            if not drug_category_val:
                product.drug_category = None
            else:
                try:
                    product.drug_category = DrugCategory(drug_category_val)
                except ValueError:
                    pass

        if 'strength' in data:
            product.strength = sanitize_input(data['strength'])[:50] if data['strength'] else None

        if 'requires_rx' in data:
            product.requires_rx = str(data['requires_rx']).lower() == 'true'

        if 'manufacturer' in data:
            product.manufacturer = sanitize_input(data['manufacturer'])[:150] if data['manufacturer'] else None

        if 'nafdac_number' in data:
            product.nafdac_number = sanitize_input(data['nafdac_number'])[:50] if data['nafdac_number'] else None

        if 'generic_name' in data:
            product.generic_name = sanitize_input(data['generic_name'])[:200] if data['generic_name'] else None

        if 'brand_name' in data:
            product.brand_name = sanitize_input(data['brand_name'])[:200] if data['brand_name'] else None
        
        product.dateUpdated = datetime.now(timezone.utc)
        db.session.commit()
        
        # Invalidate cache
        cache.delete_many([
            f"product:{product_id}",
            f"store_products:{tenant.id}"
        ])
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Product updated successfully",
                "code": 200,
                "data": {
                    "product": product.to_dict(include_store=False)
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Update product error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('/<product_id>/status', methods=['PATCH'])
@staff_required()
def update_product_status(product_id: str):
    """Update product status"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        product = Product.query.filter_by(
            id=product_id,
            tenant_id=tenant.id
        ).first()
        
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found",
                    "code": 404
                }
            }), 404
        
        new_status = data.get('status')
        
        # Store owners can only change between ACTIVE and PAUSED
        allowed_statuses = [ProductStatus.ACTIVE.value, ProductStatus.PAUSED.value]
        if new_status not in allowed_statuses:
            return jsonify({
                "error": {
                    "status": "FORBIDDEN",
                    "message": "Invalid status change",
                    "code": 403
                }
            }), 403
        
        # Can't activate if out of stock
        if new_status == ProductStatus.ACTIVE.value and product.quantity == 0:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Cannot activate product with 0 stock",
                    "code": 400
                }
            }), 400
        
        product.status = ProductStatus(new_status)
        product.dateUpdated = datetime.now(timezone.utc)
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Product status updated",
                "code": 200,
                "data": {
                    "status": product.status.value
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Update product status error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


# Cost to feature a product beyond subscription limit (in GHS)
FEATURE_PRODUCT_COST = 10.00


@tenant_products_bp.route('/<product_id>/feature', methods=['PATCH'])
@staff_required()
def toggle_featured(product_id: str):
    """Toggle product featured status (subscription-gated, or pay GHS 10 per product)"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        product = Product.query.filter_by(
            id=product_id,
            tenant_id=tenant.id
        ).first()
        
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found",
                    "code": 404
                }
            }), 404
        
        # If trying to feature (not unfeature), check subscription limits
        if not product.isFeatured:
            # Check subscription
            subscription = Subscription.query.filter_by(tenant_id=tenant.id, isActive=True).first()
            
            if not subscription:
                return jsonify({
                    "error": {
                        "status": "SUBSCRIPTION_REQUIRED",
                        "message": "No active subscription found",
                        "code": 403
                    }
                }), 403
            
            # Check if subscription expired
            if subscription.expiresAt and subscription.expiresAt < datetime.now(timezone.utc):
                subscription.isActive = False
                db.session.commit()
                return jsonify({
                    "error": {
                        "status": "SUBSCRIPTION_EXPIRED",
                        "message": "Your subscription has expired",
                        "code": 403
                    }
                }), 403
            
            # Get featured limit from subscription
            featured_limit = subscription.featuredProductLimit
            
            # Count current featured products
            current_featured = Product.query.filter_by(
                tenant_id=tenant.id,
                isFeatured=True
            ).count()
            
            # Check if within free limit or needs payment
            needs_payment = (featured_limit == 0) or (current_featured >= featured_limit)
            
            if needs_payment:
                # Return response indicating payment is required
                return jsonify({
                    "error": {
                        "status": "PAYMENT_REQUIRED",
                        "message": f"You've reached your featured product limit ({featured_limit}). Pay GHS {FEATURE_PRODUCT_COST:.2f} to feature this product.",
                        "code": 402,
                        "data": {
                            "productId": str(product.id),
                            "productName": product.name,
                            "cost": FEATURE_PRODUCT_COST,
                            "currency": "GHS",
                            "currentFeatured": current_featured,
                            "limit": featured_limit
                        }
                    }
                }), 402
        
        # Toggle featured status (only reaches here for unfeaturing or within limit)
        product.isFeatured = not product.isFeatured
        product.dateUpdated = datetime.now(timezone.utc)
        
        # Set featured expiry if featuring (30 days from now)
        if product.isFeatured:
            product.featuredAt = datetime.now(timezone.utc)
            product.featuredExpiresAt = datetime.now(timezone.utc) + timedelta(days=30)
        else:
            # Clear featured dates when unfeaturing
            product.featuredAt = None
            product.featuredExpiresAt = None
        
        db.session.commit()
        
        # Invalidate cache
        cache.delete_many([
            f"product:{product_id}",
            f"store_products:{tenant.id}",
            "featured_products"
        ])
        
        action = "featured" if product.isFeatured else "unfeatured"
        return jsonify({
            "success": {
                "status": "OK",
                "message": f"Product {action} successfully",
                "code": 200,
                "data": {
                    "productId": str(product.id),
                    "isFeatured": product.isFeatured
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Toggle featured error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('/<product_id>/feature/pay', methods=['POST'])
@staff_required()
def pay_to_feature(product_id: str):
    """Initiate payment to feature a product (GHS 10)"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json() or {}
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Check subscription is active
        subscription = Subscription.query.filter_by(tenant_id=tenant.id, isActive=True).first()
        if not subscription:
            return jsonify({
                "error": {
                    "status": "SUBSCRIPTION_REQUIRED",
                    "message": "No active subscription found",
                    "code": 403
                }
            }), 403
        
        if subscription.expiresAt and subscription.expiresAt < datetime.now(timezone.utc):
            subscription.isActive = False
            db.session.commit()
            return jsonify({
                "error": {
                    "status": "SUBSCRIPTION_EXPIRED",
                    "message": "Your subscription has expired",
                    "code": 403
                }
            }), 403
        
        product = Product.query.filter_by(
            id=product_id,
            tenant_id=tenant.id
        ).first()
        
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found",
                    "code": 404
                }
            }), 404
        
        if product.isFeatured:
            return jsonify({
                "error": {
                    "status": "ALREADY_FEATURED",
                    "message": "Product is already featured",
                    "code": 400
                }
            }), 400
        
        # Initialize payment
        from helpers.custom.payment_service import PaymentService
        
        payment_result = PaymentService.initialize_transaction(
            email=user.email,
            amount=FEATURE_PRODUCT_COST,
            callback_url=data.get("callbackUrl", ""),
            reference=f"FEAT-{product_id}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
            metadata={
                "type": "feature_product",
                "tenantId": str(tenant.id),
                "productId": str(product.id),
                "productName": product.name
            }
        )
        
        if not payment_result["success"]:
            return jsonify({
                "error": {
                    "status": "PAYMENT_ERROR",
                    "message": payment_result.get("error", "Payment initialization failed"),
                    "code": 400
                }
            }), 400
        
        return jsonify({
            "success": {
                "status": "OK",
                "code": 200,
                "data": {
                    "authorizationUrl": payment_result["authorization_url"],
                    "reference": payment_result["reference"],
                    "amount": FEATURE_PRODUCT_COST,
                    "currency": "GHS",
                    "productId": str(product.id),
                    "productName": product.name
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Pay to feature error: {e}")
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('/<product_id>/feature/verify', methods=['POST'])
@staff_required()
def verify_feature_payment(product_id: str):
    """Verify payment and feature the product"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        reference = data.get('reference')
        if not reference:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "reference is required",
                    "code": 400
                }
            }), 400
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        product = Product.query.filter_by(
            id=product_id,
            tenant_id=tenant.id
        ).first()
        
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found",
                    "code": 404
                }
            }), 404
        
        if product.isFeatured:
            return jsonify({
                "error": {
                    "status": "ALREADY_FEATURED",
                    "message": "Product is already featured",
                    "code": 400
                }
            }), 400
        
        # Verify payment
        from helpers.custom.payment_service import PaymentService
        
        verify_result = PaymentService.verify_transaction(reference)
        
        if not verify_result["success"]:
            return jsonify({
                "error": {
                    "status": "PAYMENT_ERROR",
                    "message": verify_result.get("error", "Payment verification failed"),
                    "code": 400
                }
            }), 400
        
        # Validate metadata
        metadata = verify_result.get("metadata", {})
        if metadata.get("productId") != str(product.id) or metadata.get("tenantId") != str(tenant.id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Payment reference does not match this product",
                    "code": 400
                }
            }), 400
        
        # Feature the product (with 30-day expiry for paid features)
        product.isFeatured = True
        product.featuredAt = datetime.now(timezone.utc)
        product.featuredExpiresAt = datetime.now(timezone.utc) + timedelta(days=30)
        product.dateUpdated = datetime.now(timezone.utc)
        
        # Record revenue
        from models.operations import PlatformRevenue, RevenueType
        
        feature_revenue = PlatformRevenue(**{
            "type":RevenueType.FEATURED_LISTING,
            "amount":FEATURE_PRODUCT_COST,
            "storeID":tenant.id,
            "description":f"Featured product: {product.name}"
        }   
        )
        db.session.add(feature_revenue)
        
        db.session.commit()
        
        # Invalidate cache
        cache.delete_many([
            f"product:{product_id}",
            f"store_products:{tenant.id}",
            "featured_products"
        ])
        
        logger.info(f"Product {product_id} featured via payment by store {tenant.id}")
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Product featured successfully",
                "code": 200,
                "data": {
                    "productId": str(product.id),
                    "productName": product.name,
                    "isFeatured": True
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Verify feature payment error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('/<product_id>', methods=['DELETE'])
@staff_required()
def delete_product(product_id: str):
    """Delete a product"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        product = Product.query.filter_by(
            id=product_id,
            tenant_id=tenant.id
        ).first()
        
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found",
                    "code": 404
                }
            }), 404
        
        # Check if product has pending orders
        from models.operations import OrderItem, Order, OrderStatus
        pending_order_count = db.session.query(OrderItem).join(Order).filter(
            OrderItem.productID == product.id,
            Order.status.in_([
                OrderStatus.PENDING,
                OrderStatus.PAID,
                OrderStatus.PROCESSING,
                OrderStatus.SHIPPED
            ])
        ).count()
        
        if pending_order_count > 0:
            return jsonify({
                "error": {
                    "status": "CONFLICT",
                    "message": "Cannot delete product with pending orders",
                    "code": 409
                }
            }), 409
        
        db.session.delete(product)
        db.session.commit()
        
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Product deleted successfully",
                "code": 200
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Delete product error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('/<product_id>/images', methods=['POST'])
@staff_required()
def upload_product_images(product_id: str):
    """Upload product images"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        product = Product.query.filter_by(
            id=product_id,
            tenant_id=tenant.id
        ).first()
        
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found",
                    "code": 404
                }
            }), 404
        
        if 'files' not in request.files:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "No files provided",
                    "code": 400
                }
            }), 400
        
        files = request.files.getlist('files')
        
        # Check max images
        current_count = len(product.images or [])
        if current_count + len(files) > 6:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": f"Maximum 6 images allowed. You have {current_count} and trying to add {len(files)}.",
                    "code": 400
                }
            }), 400
        
        from helpers.custom.file_upload import FileUploadService
        
        uploaded_urls = []
        for file in files:
            result = FileUploadService.upload_image(file, folder=f"{tenant.business_name}-Products")
            if result["success"]:
                uploaded_urls.append(result["url"])
        
        if not uploaded_urls:
            return jsonify({
                "error": {
                    "status": "UPLOAD_ERROR",
                    "message": "Failed to upload images",
                    "code": 400
                }
            }), 400
        
        # Add to product images
        current_images = product.images or []
        current_images.extend(uploaded_urls)
        product.images = current_images
        product.dateUpdated = datetime.now(timezone.utc)
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": f"{len(uploaded_urls)} images uploaded",
                "code": 200,
                "data": {
                    "uploadedUrls": uploaded_urls,
                    "allImages": product.images
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Upload product images error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('/<product_id>/images', methods=['DELETE'])
@staff_required()
def remove_product_image(product_id: str):
    """Remove a product image"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        if not validate_uuid(product_id):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid product ID",
                    "code": 400
                }
            }), 400
        
        image_url = data.get('imageUrl')
        if not image_url:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "imageUrl is required",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        product = Product.query.filter_by(
            id=product_id,
            tenant_id=tenant.id
        ).first()
        
        if not product:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Product not found",
                    "code": 404
                }
            }), 404
        
        current_images = product.images or []
        
        if image_url not in current_images:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Image not found in product",
                    "code": 404
                }
            }), 404
        
        current_images.remove(image_url)
        product.images = current_images
        product.dateUpdated = datetime.now(timezone.utc)
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": "Image removed",
                "code": 200,
                "data": {
                    "images": product.images
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Remove product image error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('/bulk', methods=['POST'])
@staff_required()
def bulk_create_products():
    """Bulk create products from CSV import"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        products_data = data.get('products', [])
        
        if not products_data or not isinstance(products_data, list):
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "products list is required",
                    "code": 400
                }
            }), 400
            
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
            
        results = {"created": 0, "failed": 0, "errors": []}
        
        for item in products_data:
            try:
                # Basic validation
                name = item.get('name')
                price = item.get('price')
                quantity = item.get('quantity')
                category = item.get('category')
                
                if not all([name, price, category]) or quantity is None:
                    results["failed"] += 1
                    results["errors"].append({
                        "name": name or "Unknown",
                        "error": "Missing required fields"
                    })
                    continue
                    
                ProductManager.create_product(
                    store=store,
                    name=name,
                    description=item.get('description', ''),
                    price=Decimal(str(price)),
                    quantity=int(quantity),
                    category=category,
                    tags=item.get('tags', []),
                    status=ProductStatus.DRAFT
                )
                results["created"] += 1
            except Exception as e:
                results["failed"] += 1
                results["errors"].append({
                    "name": item.get('name', 'Unknown'),
                    "error": str(e)
                })
                
        db.session.commit()
        
        return jsonify({
            "message": "Bulk creation completed",
            "data": results
        }), 201
        
    except Exception as e:
        logger.error(f"Bulk create products error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('/bulk-update', methods=['PATCH'])
@staff_required()
def bulk_update_products():
    """Bulk update product status"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        product_ids = data.get('productIds', [])
        action = data.get('action')  # 'activate', 'deactivate', 'delete'
        
        if not product_ids or not action:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "productIds and action are required",
                    "code": 400
                }
            }), 400
        
        if action not in ['activate', 'deactivate', 'delete']:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "Invalid action",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        # Get products
        products = Product.query.filter(
            Product.id.in_(product_ids),
            Product.tenant_id == tenant.id
        ).all()
        
        updated_count = 0
        
        for product in products:
            if action == 'activate' and product.quantity > 0:
                product.status = ProductStatus.ACTIVE
                updated_count += 1
            elif action == 'deactivate':
                product.status = ProductStatus.PAUSED
                updated_count += 1
            elif action == 'delete':
                product.status = ProductStatus.DELETED
                updated_count += 1
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": f"{updated_count} products updated",
                "code": 200,
                "data": {
                    "updatedCount": updated_count
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Bulk update products error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500


@tenant_products_bp.route('/stock-update', methods=['PATCH'])
@staff_required()
def bulk_stock_update():
    """Bulk update product stock"""
    try:
        staff = g.current_staff
        tenant = g.current_tenant
        data = request.get_json()
        
        updates = data.get('updates', [])  # [{ productId, quantity }]
        
        if not updates:
            return jsonify({
                "error": {
                    "status": "VALIDATION_ERROR",
                    "message": "updates array is required",
                    "code": 400
                }
            }), 400
        
        
        if not tenant:
            return jsonify({
                "error": {
                    "status": "NOT_FOUND",
                    "message": "Store not found",
                    "code": 404
                }
            }), 404
        
        updated_count = 0
        
        for update in updates:
            product_id = update.get('productId')
            quantity = update.get('quantity')
            
            if not product_id or quantity is None:
                continue
            
            try:
                quantity = int(quantity)
                if quantity < 0:
                    continue
            except (ValueError, TypeError):
                continue
            
            product = Product.query.filter_by(
                id=product_id,
                tenant_id=tenant.id
            ).first()
            
            if product:
                product.quantity = quantity
                
                # Auto-update status
                if quantity == 0 and product.status == ProductStatus.ACTIVE:
                    product.status = ProductStatus.SOLD_OUT
                elif quantity > 0 and product.status == ProductStatus.SOLD_OUT:
                    product.status = ProductStatus.ACTIVE
                
                updated_count += 1
        
        db.session.commit()
        
        return jsonify({
            "success": {
                "status": "OK",
                "message": f"{updated_count} products updated",
                "code": 200,
                "data": {
                    "updatedCount": updated_count
                }
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Bulk stock update error: {e}")
        db.session.rollback()
        return jsonify({
            "error": {
                "status": "SERVER_ERROR",
                "message": "An error occurred",
                "code": 500
            }
        }), 500
