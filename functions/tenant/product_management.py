"""
Product Management Functions
Business logic for store product operations
"""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
import logging
import uuid

from flask import current_app

from helpers.extensions.database import db
from models.operations import Product, ProductStatus, Category
from models.store import Store, StoreStatus
from helpers.custom.file_upload import FileUploadService

logger = logging.getLogger(__name__)


class ProductManager:
    """Handles product CRUD and management"""
    
    MAX_IMAGES_PER_PRODUCT = 5
    
    @staticmethod
    def create_product(
        store: Store,
        name: str,
        description: str,
        price: Decimal,
        quantity: int,
        category: str,
        images: Optional[List] = None,
        tags: Optional[List[str]] = None,
        status: Optional[ProductStatus] = None,
    ) -> Product:
        """
        Create a new product
        
        Args:
            store: Store object
            name: Product name
            description: Product description
            price: Product price in GHS
            quantity: Available quantity
            category: Category enum value string
            images: List of image files
            tags: Search tags
            
        Returns:
            Product object
        """
        # Validate store is active
        if bool(store.status != StoreStatus.ACTIVE):
            raise ValueError("Store must be active to add products")
        
        # Validate category
        try:
            product_category = Category(category)
        except ValueError:
            raise ValueError("Invalid category")
        
        # Validate price
        if price <= 0:
            raise ValueError("Price must be greater than 0")
        
        # Process images
        image_urls = []
        if images:
            for i, image in enumerate(images[:ProductManager.MAX_IMAGES_PER_PRODUCT]):
                result = FileUploadService.upload_image(image, folder="products")
                if result["success"]:
                    image_urls.append(result["url"])
                else:
                    logger.warning(f"Failed to upload image {i}: {result.get('error')}")
        
        product = Product(
            storeID=store.id,
            name=name,
            slug=name.lower().replace(" ", "-"),
            description=description,
            price=price,
            quantity=quantity,
            category=product_category,
            images=image_urls,
            tags=tags or [],
            status=status if status else ProductStatus.ACTIVE
        )
        
        db.session.add(product)
        
        logger.info(f"Product '{name}' created for store {store.storeName}")
        
        return product
    
    @staticmethod
    def update_product(
        product: Product,
        **kwargs
    ) -> Product:
        """
        Update product details
        
        Args:
            product: Product to update
            **kwargs: Fields to update
            
        Returns:
            Updated Product
        """
        allowed_fields = [
            'name', 'description', 'price', 'quantity',
            'tags', 'status'
        ]
        
        for field, value in kwargs.items():
            if field in allowed_fields and value is not None:
                if field == 'price' and value <= 0:
                    raise ValueError("Price must be greater than 0")
                if field == 'quantity' and value < 0:
                    raise ValueError("Quantity cannot be negative")
                setattr(product, field, value)
        
        logger.info(f"Product {product.id} updated")
        
        return product
    
    @staticmethod
    def add_product_images(product: Product, images: List) -> List[str]:
        """
        Add images to a product
        
        Args:
            product: Product object
            images: List of image files
            
        Returns:
            List of new image URLs
        """
        current_images: list = list(product.images) if product.images is not None else []  # type: ignore[arg-type]
        current_count = len(current_images)
        available_slots = ProductManager.MAX_IMAGES_PER_PRODUCT - current_count
        
        if available_slots <= 0:
            raise ValueError(f"Maximum {ProductManager.MAX_IMAGES_PER_PRODUCT} images allowed")
        
        new_urls = []
        for image in images[:available_slots]:
            result = FileUploadService.upload_image(image, folder="products")
            if result["success"]:
                new_urls.append(result["url"])
        
        product.images = current_images + new_urls  # type: ignore[assignment]
        
        return new_urls
    
    @staticmethod
    def remove_product_image(product: Product, image_url: str) -> bool:
        """Remove an image from product"""
        current_images: list = list(product.images) if product.images is not None else []  # type: ignore[arg-type]
        if image_url in current_images:
            product.images = [url for url in current_images if url != image_url]  # type: ignore[assignment]
            return True
        return False
    
    @staticmethod
    def update_stock(product: Product, quantity: int, operation: str = "set") -> Product:
        """
        Update product stock
        
        Args:
            product: Product object
            quantity: Stock quantity
            operation: 'set', 'add', 'subtract'
            
        Returns:
            Updated Product
        """
        if operation == "set":
            if quantity < 0:
                raise ValueError("Quantity cannot be negative")
            product.quantity = quantity  # type: ignore[assignment]
        elif operation == "add":
            product.quantity += quantity  # type: ignore[assignment, operator]
        elif operation == "subtract":
            if int(str(product.quantity)) < quantity:
                raise ValueError("Insufficient stock")
            product.quantity -= quantity  # type: ignore[assignment, operator]
        else:
            raise ValueError("Invalid operation")
        
        # Auto-update status based on stock
        if bool(product.quantity == 0) and bool(product.status == ProductStatus.ACTIVE):
            product.status = ProductStatus.SOLD_OUT  # type: ignore[assignment]
        elif bool(product.quantity > 0) and bool(product.status == ProductStatus.SOLD_OUT):  # type: ignore[operator]
            product.status = ProductStatus.ACTIVE  # type: ignore[assignment]
        
        return product
    
    @staticmethod
    def deactivate_product(product: Product, reason: Optional[str] = None) -> Product:
        """Deactivate a product"""
        product.status = ProductStatus.PAUSED  # type: ignore[assignment]
        
        logger.info(f"Product {product.id} deactivated")
        
        return product
    
    @staticmethod
    def bulk_update_stock(store: Store, updates: List[Dict]) -> Dict:
        """
        Bulk update stock for multiple products
        
        Args:
            store: Store object
            updates: List of {productID, quantity, operation}
            
        Returns:
            Dict with results
        """
        results = {"updated": 0, "failed": 0, "errors": []}
        
        for update in updates:
            try:
                product = Product.query.filter_by(
                    id=update["productID"],
                    storeID=store.id
                ).first()
                
                if not product:
                    results["failed"] += 1
                    results["errors"].append({
                        "productID": update["productID"],
                        "error": "Product not found"
                    })
                    continue
                
                ProductManager.update_stock(
                    product,
                    update["quantity"],
                    update.get("operation", "set")
                )
                results["updated"] += 1
                
            except Exception as e:
                results["failed"] += 1
                results["errors"].append({
                    "productID": update.get("productID"),
                    "error": str(e)
                })
        
        return results
    
    @staticmethod
    def get_product_summary(product: Product) -> Dict:
        """Get product details summary"""
        return {
            "id": str(product.id),
            "name": product.name,
            "description": product.description,
            "price": float(str(product.price)),
            "quantity": product.quantity,
            "status": product.status.value if product.status is not None else None,
            "images": product.images or [],
            "category": product.category.value if product.category is not None else None,
            "tags": product.tags,
            "rating": float(str(product.rating)) if product.rating is not None else None,
            "reviewCount": product.reviewCount or 0,
            "soldCount": product.soldCount or 0,
            "dateCreated": product.dateCreated.isoformat() if product.dateCreated is not None else None
        }
    
    @staticmethod
    def search_products(
        query: Optional[str] = None,
        category_id: Optional[str] = None,
        store_id: Optional[str] = None,
        min_price: Optional[Decimal] = None,
        max_price: Optional[Decimal] = None,
        condition: Optional[str] = None,
        in_stock_only: bool = True,
        page: int = 1,
        per_page: int = 20
    ) -> Tuple[List[Product], int]:
        """
        Search products with filters
        
        Returns:
            Tuple of (products list, total count)
        """
        filters = [Product.status == ProductStatus.ACTIVE]
        
        if query:
            search_filter = Product.name.ilike(f"%{query}%") | \
                          Product.description.ilike(f"%{query}%")
            filters.append(search_filter)
        
        if category_id:
            try:
                cat_enum = Category(category_id)
                filters.append(Product.category == cat_enum)  # type: ignore[arg-type]
            except ValueError:
                pass
        
        if store_id:
            filters.append(Product.storeID == store_id)
        
        if min_price is not None:
            filters.append(Product.price >= min_price)
        
        if max_price is not None:
            filters.append(Product.price <= max_price)
        
        if condition:
            pass  # condition field not in model
        
        if in_stock_only:
            filters.append(Product.quantity > 0)
        
        query_obj = Product.query.filter(*filters)
        total = query_obj.count()
        
        products = query_obj.order_by(Product.dateCreated.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        ).items
        
        return products, total
