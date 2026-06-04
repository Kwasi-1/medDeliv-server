"""
APScheduler Configuration
Background job scheduler for periodic tasks like subscription expiry checks
"""
from __future__ import annotations
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.executors.pool import ThreadPoolExecutor
import logging
import atexit

logger = logging.getLogger(__name__)

# Global scheduler instance
scheduler = None


def init_scheduler(app):
    """Initialize the APScheduler with Flask app context"""
    global scheduler
    
    if scheduler is not None:
        logger.info("Scheduler already initialized")
        return scheduler
    
    # Check if scheduler is enabled in config
    if not app.config.get('SCHEDULER_ENABLED', True):
        logger.info("Scheduler disabled in configuration")
        return None
    
    jobstores = {
        'default': MemoryJobStore()
    }
    
    executors = {
        'default': ThreadPoolExecutor(max_workers=3)
    }
    
    job_defaults = {
        'coalesce': True,  # Combine multiple missed executions into one
        'max_instances': 1,  # Only one instance of each job can run at a time
        'misfire_grace_time': 60 * 60  # 1 hour grace time for missed jobs
    }
    
    scheduler = BackgroundScheduler(
        jobstores=jobstores,
        executors=executors,
        job_defaults=job_defaults,
        timezone='UTC'
    )
    
    # Add jobs with app context
    def run_with_context(func):
        """Wrapper to run jobs within Flask app context"""
        def wrapper():
            with app.app_context():
                try:
                    func()
                except Exception as e:
                    logger.error(f"Scheduler job error: {e}")
        return wrapper
    
    # Import tasks
    from helpers.custom.tasks import (
        check_and_expire_subscriptions,
        check_and_expire_featured_products,
        send_subscription_expiry_reminders
    )
    
    # Schedule jobs
    # Run subscription expiry check every hour
    scheduler.add_job(
        run_with_context(check_and_expire_subscriptions),
        'interval',
        hours=1,
        id='check_subscription_expiry',
        name='Check and expire subscriptions',
        replace_existing=True
    )
    
    # Run featured product expiry check every hour
    scheduler.add_job(
        run_with_context(check_and_expire_featured_products),
        'interval',
        hours=1,
        id='check_featured_expiry',
        name='Check and expire featured products',
        replace_existing=True
    )
    
    # Run subscription expiry reminders daily at 9 AM UTC
    scheduler.add_job(
        run_with_context(send_subscription_expiry_reminders),
        'cron',
        hour=9,
        minute=0,
        id='subscription_expiry_reminders',
        name='Send subscription expiry reminders',
        replace_existing=True
    )
    
    # Start the scheduler
    scheduler.start()
    logger.info("APScheduler started with background jobs")
    
    # Ensure scheduler shuts down gracefully
    atexit.register(lambda: shutdown_scheduler())
    
    return scheduler


def shutdown_scheduler():
    """Shutdown the scheduler gracefully"""
    global scheduler
    if scheduler and scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("APScheduler shut down")


def get_scheduler():
    """Get the current scheduler instance"""
    return scheduler


def get_scheduled_jobs():
    """Get list of all scheduled jobs"""
    if scheduler is None:
        return []
    
    jobs = []
    for job in scheduler.get_jobs():
        jobs.append({
            'id': job.id,
            'name': job.name,
            'next_run': job.next_run_time.isoformat() if job.next_run_time else None,
            'trigger': str(job.trigger)
        })
    return jobs


def run_job_now(job_id: str):
    """Manually trigger a job to run immediately"""
    if scheduler is None:
        return {"error": "Scheduler not initialized"}
    
    job = scheduler.get_job(job_id)
    if job is None:
        return {"error": f"Job '{job_id}' not found"}
    
    # Run the job immediately
    job.modify(next_run_time=None)
    scheduler.modify_job(job_id, next_run_time=None)
    
    return {"success": f"Job '{job_id}' triggered"}
