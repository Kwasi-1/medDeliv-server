"""
File Upload Service
Handles file uploads with validation and Cloudinary cloud storage
"""
from __future__ import annotations
import os
import uuid
import cloudinary
import cloudinary.uploader
from typing import Optional, Tuple, List, Dict, Any
from werkzeug.utils import secure_filename
from werkzeug.datastructures import FileStorage
from flask import current_app
import logging

logger = logging.getLogger(__name__)


class FileUploadError(Exception):
    """Custom exception for file upload errors"""
    pass


class FileUploadService:
    """
    Handle file uploads with validation and Cloudinary cloud storage.
    
    Cloudinary API: https://cloudinary.com/documentation/image_upload_api_reference
    - Uploads images and returns secure_url for storage in database
    """
    
    ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
    ALLOWED_DOCUMENT_EXTENSIONS = {'pdf', 'doc', 'docx'}
    MAX_IMAGE_SIZE = 15 * 1024 * 1024  # 15MB
    MAX_DOCUMENT_SIZE = 30 * 1024 * 1024  # 30MB
    
    _configured = False
    
    @classmethod
    def _configure_cloudinary(cls):
        """Configure Cloudinary with credentials from config"""
        if cls._configured:
            return
            
        cloud_name = current_app.config.get("CLOUDINARY_CLOUD_NAME")
        api_key = current_app.config.get("CLOUDINARY_API_KEY")
        api_secret = current_app.config.get("CLOUDINARY_API_SECRET")
        
        if not all([cloud_name, api_key, api_secret]):
            raise FileUploadError("Cloudinary credentials not configured")
        
        cloudinary.config(
            cloud_name=cloud_name,
            api_key=api_key,
            api_secret=api_secret,
            secure=True
        )
        cls._configured = True
    
    @classmethod
    def allowed_file(cls, filename: str, allowed_extensions: Optional[set] = None) -> bool:
        """Check if file extension is allowed"""
        if not allowed_extensions:
            allowed_extensions = cls.ALLOWED_IMAGE_EXTENSIONS
        
        return '.' in filename and \
            filename.rsplit('.', 1)[1].lower() in allowed_extensions
    
    @classmethod
    def validate_image(cls, file: FileStorage) -> Tuple[bool, str]:
        """Validate an image file"""
        if not file or not file.filename:
            return False, "No file provided"
        
        if not cls.allowed_file(file.filename, cls.ALLOWED_IMAGE_EXTENSIONS):
            return False, f"Invalid file type. Allowed: {', '.join(cls.ALLOWED_IMAGE_EXTENSIONS)}"
        
        # Check file size
        file.seek(0, 2)
        size = file.tell()
        file.seek(0)
        
        if size > cls.MAX_IMAGE_SIZE:
            return False, f"File too large. Maximum size: {cls.MAX_IMAGE_SIZE // (1024*1024)}MB"
        
        # Verify it's actually an image by checking magic bytes
        header = file.read(12)
        file.seek(0)
        
        image_signatures = [
            b'\x89PNG',  # PNG
            b'\xff\xd8\xff',  # JPEG
            b'GIF87a', b'GIF89a',  # GIF
            b'RIFF',  # WebP (RIFF....WEBP)
        ]
        
        is_image = any(header.startswith(sig) for sig in image_signatures)
        if not is_image and header[8:12] != b'WEBP':
            return False, "Invalid image file"
        
        return True, ""
    
    @classmethod
    def generate_filename(cls, original_filename: str, prefix: str = "") -> str:
        """Generate a unique filename while preserving extension"""
        ext = original_filename.rsplit('.', 1)[1].lower() if '.' in original_filename else ''
        unique_id = uuid.uuid4().hex[:12]
        
        if prefix:
            return f"{prefix}_{unique_id}.{ext}"
        return f"{unique_id}.{ext}"
    
    @classmethod
    def upload_image(
        cls,
        file: FileStorage,
        folder: str = "general"
    ) -> Dict[str, Any]:
        """
        Upload image to Cloudinary and return the secure URL.
        
        Args:
            file: The image file to upload
            folder: Folder/category for organization (products, profiles, stores, chat)
        
        Returns:
            Dict with success status and either url or error message
            {
                "success": True,
                "url": "https://res.cloudinary.com/xxx/image/upload/v123/folder/image.jpg",
                "public_id": "folder/image_id"
            }
            or
            {
                "success": False,
                "error": "Error message"
            }
        """
        try:
            # Validate the image first
            is_valid, error = cls.validate_image(file)
            if not is_valid:
                return {"success": False, "error": error}
            
            # Configure Cloudinary
            cls._configure_cloudinary()
            
            # Prepare the file for upload
            filename = secure_filename(file.filename or "upload")
            public_id = f"campuzon/{folder}/{uuid.uuid4().hex[:12]}"
            
            # Upload to Cloudinary
            result = cloudinary.uploader.upload(
                file,
                public_id=public_id,
                folder=None,  # Already included in public_id
                resource_type="image",
                overwrite=True,
                transformation=[
                    {"quality": "auto:good"},
                    {"fetch_format": "auto"}
                ]
            )
            
            if result and result.get('secure_url'):
                logger.info(f"Image uploaded to Cloudinary: {result['secure_url']}")
                return {
                    "success": True,
                    "url": result['secure_url'],
                    "public_id": result.get('public_id')
                }
            
            logger.error(f"Cloudinary upload failed: No URL returned")
            return {"success": False, "error": "Upload failed - no URL returned"}
            
        except FileUploadError as e:
            logger.error(f"File upload config error: {e}")
            return {"success": False, "error": str(e)}
        except Exception as e:
            logger.error(f"Image upload error: {e}")
            return {"success": False, "error": "Failed to upload image"}
    
    @classmethod
    def upload_multiple_images(
        cls,
        files: List[FileStorage],
        folder: str = "general",
        max_files: int = 10
    ) -> Dict[str, Any]:
        """
        Upload multiple images to Cloudinary.
        
        Args:
            files: List of image files to upload
            folder: Folder/category for organization
            max_files: Maximum number of files to upload
        
        Returns:
            Dict with per-file results, uploaded URLs, and errors
        """
        if len(files) > max_files:
            return {
                "success": False,
                "error": f"Too many files. Maximum allowed: {max_files}, received: {len(files)}",
                "urls": [],
                "results": [],
                "uploaded_count": 0,
                "failed_count": 0
            }
        
        # Pre-validate all files before uploading any
        validation_errors = []
        for i, file in enumerate(files):
            is_valid, error = cls.validate_image(file)
            if not is_valid:
                validation_errors.append({
                    "index": i,
                    "filename": file.filename or f"file_{i+1}",
                    "error": error
                })
        
        if validation_errors:
            return {
                "success": False,
                "error": "Some files failed validation. No files were uploaded.",
                "urls": [],
                "results": [],
                "validation_errors": validation_errors,
                "uploaded_count": 0,
                "failed_count": len(validation_errors)
            }
        
        # All files valid — upload them
        uploaded_urls = []
        results = []
        errors = []
        
        for i, file in enumerate(files):
            result = cls.upload_image(file, folder)
            filename = file.filename or f"file_{i+1}"
            
            if result["success"]:
                uploaded_urls.append(result["url"])
                results.append({
                    "index": i,
                    "filename": filename,
                    "success": True,
                    "url": result["url"],
                    "public_id": result.get("public_id")
                })
            else:
                errors.append({
                    "index": i,
                    "filename": filename,
                    "error": result["error"]
                })
                results.append({
                    "index": i,
                    "filename": filename,
                    "success": False,
                    "error": result["error"]
                })
        
        all_succeeded = len(errors) == 0
        
        return {
            "success": all_succeeded,
            "urls": uploaded_urls,
            "results": results,
            "errors": errors,
            "uploaded_count": len(uploaded_urls),
            "failed_count": len(errors)
        }
    
    @classmethod
    def delete_image(cls, public_id: str) -> bool:
        """Delete an image from Cloudinary"""
        try:
            cls._configure_cloudinary()
            result = cloudinary.uploader.destroy(public_id)
            if result.get('result') == 'ok':
                logger.info(f"Image deleted from Cloudinary: {public_id}")
                return True
            return False
        except Exception as e:
            logger.error(f"Cloudinary delete error: {e}")
            return False
    
    @classmethod
    def save_file(
        cls,
        file: FileStorage,
        subfolder: str = "uploads",
        prefix: str = ""
    ) -> Tuple[bool, str]:
        """
        Save file to local storage (fallback for non-image files).
        For images, use upload_image() instead.
        Returns (success, file_path or error_message)
        """
        try:
            # Generate filename
            filename = cls.generate_filename(file.filename or "upload", prefix)
            
            # Create directory if needed
            upload_folder = current_app.config.get("UPLOAD_FOLDER", "uploads")
            save_path = os.path.join(upload_folder, subfolder)
            os.makedirs(save_path, exist_ok=True)
            
            # Save file
            full_path = os.path.join(save_path, filename)
            file.save(full_path)
            
            # Return relative path for storage in DB
            relative_path = f"{subfolder}/{filename}"
            logger.info(f"File saved locally: {relative_path}")
            
            return True, relative_path
            
        except Exception as e:
            logger.error(f"File save error: {e}")
            return False, "Failed to save file"
    
    @classmethod
    def delete_file(cls, file_path: str) -> bool:
        """Delete a local file from storage"""
        try:
            upload_folder = current_app.config.get("UPLOAD_FOLDER", "uploads")
            full_path = os.path.join(upload_folder, file_path)
            
            if os.path.exists(full_path):
                os.remove(full_path)
                logger.info(f"File deleted: {file_path}")
                return True
            return False
            
        except Exception as e:
            logger.error(f"File delete error: {e}")
            return False
