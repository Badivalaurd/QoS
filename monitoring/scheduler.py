"""
Planificateur APScheduler : lance l'extraction toutes les N minutes.
Démarre automatiquement au lancement de Django (via MonitoringConfig.ready).
"""
import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from django.conf import settings
from django_apscheduler.jobstores import DjangoJobStore

logger = logging.getLogger('monitoring')

_scheduler = None


def start_scheduler():
    global _scheduler
    if _scheduler is not None:
        return

    from monitoring.tasks import run_extraction

    interval = getattr(settings, 'EXTRACTION_INTERVAL_MINUTES', 60)

    _scheduler = BackgroundScheduler(timezone=settings.TIME_ZONE)
    _scheduler.add_jobstore(DjangoJobStore(), 'default')

    _scheduler.add_job(
        run_extraction,
        trigger=IntervalTrigger(minutes=interval),
        id='omboost_extraction',
        name='Extraction clients bloqués remboursés',
        replace_existing=True,
        max_instances=1,
        misfire_grace_time=300,
    )

    _scheduler.start()
    logger.info("Planificateur démarré — extraction toutes les %d minute(s)", interval)


def get_scheduler():
    return _scheduler
