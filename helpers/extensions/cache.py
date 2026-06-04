"""
Redis Cache Extension
For caching, sessions, and real-time features
"""
import redis
import json
import ssl
from functools import wraps
from typing import Optional, Any
import logging
from flask import jsonify, Response

logger = logging.getLogger(__name__)


class RedisCache:
    """Redis cache manager with connection pooling"""
    
    def __init__(self, app=None):
        self.redis = None
        self.default_ttl = 3600  # 1 hour default
        if app is not None:
            self.init_app(app)
    
    def init_app(self, app):
        """Initialize Redis with Flask app"""
        redis_url = app.config.get("REDIS_URL", "redis://localhost:6379/0")
        
        try:
            # Create connection pool with timeout settings for remote connections
            pool = redis.ConnectionPool.from_url(
                redis_url,
                max_connections=20,
                decode_responses=True,
                socket_timeout=10,
                socket_connect_timeout=10,
                retry_on_timeout=True
            )
            
            self.redis = redis.Redis(connection_pool=pool)
            
            # Test connection
            self.redis.ping()
            logger.info("Redis connection established successfully")
            
        except redis.ConnectionError as e:
            logger.error(f"Redis connection failed: {e}")
            self.redis = None
        except Exception as e:
            logger.error(f"Redis initialization error: {e}")
            self.redis = None
    
    def get(self, key: str) -> Optional[Any]:
        """Get value from cache"""
        if not self.redis:
            return None
        
        try:
            value = self.redis.get(key)
            if value:
                try:
                    return json.loads(value)
                except json.JSONDecodeError:
                    return value
            return None
        except redis.RedisError as e:
            logger.error(f"Redis get error: {e}")
            return None
    
    def set(self, key: str, value: Any, ttl: int) -> bool:
        """Set value in cache"""
        if not self.redis:
            return False
        
        try:
            if isinstance(value, (dict, list, tuple)):
                value = json.dumps(value)
            
            ttl = ttl or self.default_ttl
            self.redis.setex(key, ttl, value)
            return True
        except redis.RedisError as e:
            logger.error(f"Redis set error: {e}")
            return False
    
    def delete(self, key: str) -> bool:
        """Delete key from cache"""
        if not self.redis:
            return False
        
        try:
            self.redis.delete(key)
            return True
        except redis.RedisError as e:
            logger.error(f"Redis delete error: {e}")
            return False
    
    def delete_many(self, keys: list) -> int:
        """Delete multiple keys from cache"""
        if not self.redis or not keys:
            return 0
        
        try:
            return self.redis.delete(*keys)
        except redis.RedisError as e:
            logger.error(f"Redis delete_many error: {e}")
            return 0
    
    def delete_pattern(self, pattern: str) -> int:
        """Delete all keys matching pattern"""
        if not self.redis:
            return 0
        
        try:
            keys = self.redis.keys(pattern)
            if keys:
                return self.redis.delete(*keys)
            return 0
        except redis.RedisError as e:
            logger.error(f"Redis delete pattern error: {e}")
            return 0
    
    def exists(self, key: str) -> bool:
        """Check if key exists"""
        if not self.redis:
            return False
        
        try:
            return bool(self.redis.exists(key))
        except redis.RedisError as e:
            logger.error(f"Redis exists error: {e}")
            return False
    
    def incr(self, key: str, amount: int = 1) -> Optional[int]:
        """Increment key value"""
        if not self.redis:
            return None
        
        try:
            return self.redis.incrby(key, amount)
        except redis.RedisError as e:
            logger.error(f"Redis incr error: {e}")
            return None
    
    def expire(self, key: str, ttl: int) -> bool:
        """Set expiration on key"""
        if not self.redis:
            return False
        
        try:
            return self.redis.expire(key, ttl)
        except redis.RedisError as e:
            logger.error(f"Redis expire error: {e}")
            return False


# Global cache instance
cache = RedisCache()


def cached(ttl: int = 3600, key_prefix: str = ""):
    """
    Decorator to cache function results
    Usage: @cached(ttl=300, key_prefix="products")
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Build cache key
            key_parts = [key_prefix or func.__name__]
            key_parts.extend(str(arg) for arg in args)
            key_parts.extend(f"{k}:{v}" for k, v in sorted(kwargs.items()))
            cache_key = ":".join(key_parts)
            
            # Try to get from cache
            cached_value = cache.get(cache_key)
            if cached_value is not None:
                if isinstance(cached_value, dict) and cached_value.get("__cached_response__"):
                    return jsonify(cached_value.get("json", {})), int(cached_value.get("status", 200))
                return cached_value
            
            # Execute function and cache result
            result = func(*args, **kwargs)

            # Flask routes often return (Response, status). Cache JSON payload + status.
            if isinstance(result, tuple) and len(result) >= 2 and isinstance(result[0], Response):
                response_obj = result[0]
                response_status = result[1]
                response_json = response_obj.get_json(silent=True)
                if response_json is not None:
                    cache.set(
                        cache_key,
                        {
                            "__cached_response__": True,
                            "json": response_json,
                            "status": int(response_status),
                        },
                        ttl,
                    )
                return result

            if isinstance(result, Response):
                response_json = result.get_json(silent=True)
                if response_json is not None:
                    cache.set(
                        cache_key,
                        {
                            "__cached_response__": True,
                            "json": response_json,
                            "status": int(result.status_code or 200),
                        },
                        ttl,
                    )
                return result

            cache.set(cache_key, result, ttl)
            return result
        
        return wrapper
    return decorator


def invalidate_cache(pattern: str):
    """Invalidate all cache keys matching pattern"""
    cache.delete_pattern(pattern)
