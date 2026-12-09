from celery import Celery
from celery.signals import worker_process_init

from agentic_data_analyst.config import settings

celery_app = Celery(
    "agentic_data_analyst",
    broker=settings.redis_url,
    include=[
        "agentic_data_analyst.analysis_tasks",
        "agentic_data_analyst.recovery_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    broker_connection_timeout=5,
    broker_transport_options={
        "socket_connect_timeout": 5,
        "socket_timeout": 5,
    },
    worker_prefetch_multiplier=1,
    task_soft_time_limit=120,
    task_time_limit=150,
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "cleanup-expired-guests": {
            "task": "guests.cleanup",
            "schedule": float(settings.guest_cleanup_seconds),
        },
        "recover-analyses-every-minute": {
            "task": "analyses.recover",
            "schedule": 60.0,
            "options": {
                "expires": 55,
            },
        },
    },
)


@worker_process_init.connect
def reset_child_pool(**kwargs):
    from agentic_data_analyst.db import engine

    # Each prefork child must open its own PostgreSQL sockets.
    engine.dispose(close=False)
