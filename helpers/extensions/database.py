"""
Campuzon Database Extensions
Enhanced database setup with connection pooling and utilities
"""
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import event
from sqlalchemy.engine import Engine
import logging

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base class for all models"""
    pass


# Initialize SQLAlchemy with custom base
db = SQLAlchemy(model_class=Base)


def init_db(app):
    """Initialize database with app context"""
    db.init_app(app)
    
    # Enable query logging in debug mode
    if app.debug:
        @event.listens_for(Engine, "before_cursor_execute")
        def receive_before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
            logger.debug(f"Query: {statement}")
            logger.debug(f"Parameters: {parameters}")
    
    return db


def create_all_tables(app):
    """Create all database tables"""
    with app.app_context():
        db.create_all()
        logger.info("All database tables created successfully")


def drop_all_tables(app):
    """Drop all database tables (use with caution)"""
    with app.app_context():
        db.drop_all()
        logger.warning("All database tables dropped")


class DatabaseMixin:
    """Mixin class with common database operations"""
    
    def save(self):
        """Save the current instance to database"""
        db.session.add(self)
        db.session.commit()
        return self
    
    def delete(self):
        """Delete the current instance from database"""
        db.session.delete(self)
        db.session.commit()
    
    def update(self, **kwargs):
        """Update instance attributes and save"""
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)
        db.session.commit()
        return self
    
    @classmethod
    def get_by_id(cls, id):
        """Get instance by ID"""
        return cls.query.get(id)
    
    @classmethod
    def get_all(cls, limit=None, offset=None):
        """Get all instances with optional pagination"""
        query = cls.query
        if offset:
            query = query.offset(offset)
        if limit:
            query = query.limit(limit)
        return query.all()
    
    @classmethod
    def count(cls):
        """Count total instances"""
        return cls.query.count()


def paginate_query(query, page: int = 1, per_page: int = 20, max_per_page: int = 100):
    """
    Paginate a SQLAlchemy query
    Returns dict with items and pagination metadata
    """
    per_page = min(per_page, max_per_page)
    page = max(1, page)
    
    total = query.count()
    items = query.offset((page - 1) * per_page).limit(per_page).all()
    
    return {
        "items": items,
        "pagination": {
            "page": page,
            "perPage": per_page,
            "total": total,
            "pages": (total + per_page - 1) // per_page,
            "hasNext": page * per_page < total,
            "hasPrev": page > 1
        }
    }

