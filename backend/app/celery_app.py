"""Celery application. Tasks run inside a Flask app context; set CELERY_ALWAYS_EAGER=true to run them inline (dev/tests)."""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.config import Config

celery = Celery("crm", broker=Config.REDIS_URL, backend=Config.REDIS_URL, include=["app.jobs.tasks"])
celery.conf.update(
    task_always_eager=Config.CELERY_ALWAYS_EAGER, task_serializer="json", result_expires=3600, timezone="UTC", task_acks_late=True,
    worker_prefetch_multiplier=1, task_time_limit=300,
    beat_schedule={
        "billing-lifecycle": {"task": "jobs.billing_lifecycle", "schedule": crontab(minute="*/10")},
        "resume-automations": {"task": "jobs.resume_automations", "schedule": crontab(minute="*")},
        "send-welcome-messages": {"task": "jobs.send_welcome_messages", "schedule": crontab(minute="*")},
        "send-wa-campaigns": {"task": "jobs.send_wa_campaigns", "schedule": crontab(minute="*")},
        "send-scheduled-emails": {"task": "jobs.send_scheduled_emails", "schedule": crontab(minute="*")},
        "first-call-clocks": {"task": "jobs.check_first_calls", "schedule": crontab(minute="*")},
        "first-call-summaries": {"task": "jobs.send_first_call_summaries", "schedule": crontab(minute="*/15")},
        "rental-expiry": {"task": "jobs.check_rentals", "schedule": crontab(minute=20, hour="*")},
        "reminders": {"task": "jobs.send_reminders", "schedule": crontab(minute="*/5")},
        "daily-plan": {"task": "jobs.daily_plan", "schedule": crontab(minute="*/15")},
        "visit-feedback-reminders": {"task": "jobs.visit_feedback_reminders", "schedule": crontab(minute=40, hour="*")},
        "scheduled-reports": {"task": "jobs.send_scheduled_reports", "schedule": crontab(minute=5, hour="*")},
        "release-expired-holds": {"task": "jobs.release_expired_holds", "schedule": crontab(minute="*/10")},
        "sync-99acres": {"task": "jobs.sync_99acres", "schedule": crontab(minute="*/15")},
        "sync-marketing-feeds": {"task": "jobs.sync_marketing_feeds", "schedule": crontab(minute=40, hour="*")},
        "housekeeping": {"task": "jobs.housekeeping", "schedule": crontab(minute=30, hour=3)},
        "training-workspaces": {"task": "jobs.cleanup_training_workspaces", "schedule": crontab(minute=45, hour=3)},
        "server-alerts": {"task": "jobs.ops_alerts", "schedule": crontab(minute="*/5")},
    },
)
