"""
Tâche d'extraction horaire : identifie les clients bloqués totalement remboursés.
Planifiée par APScheduler via monitoring/scheduler.py.
"""
import logging
import time
from datetime import datetime

from django.utils import timezone

from monitoring.models import Extraction, BlockedClient
from monitoring.services.oracle_service import extract_blocked_repaid_clients

logger = logging.getLogger('monitoring')


def run_extraction():
    """
    Exécute l'extraction et persiste les résultats en base locale.
    Retourne l'objet Extraction créé.
    """
    extraction = Extraction.objects.create(
        started_at=timezone.now(),
        status=Extraction.Status.RUNNING,
    )
    logger.info("[Extraction #%d] Démarrage", extraction.pk)
    t0 = time.monotonic()

    try:
        clients = extract_blocked_repaid_clients()

        bulk = []
        for c in clients:
            blocked_on = c.get('blocked_on')
            if isinstance(blocked_on, datetime) and timezone.is_naive(blocked_on):
                blocked_on = timezone.make_aware(blocked_on)

            latest_duedate = c.get('latest_duedate')
            if isinstance(latest_duedate, datetime) and timezone.is_naive(latest_duedate):
                latest_duedate = timezone.make_aware(latest_duedate)

            bulk.append(BlockedClient(
                extraction=extraction,
                msisdn=str(c.get('msisdn') or ''),
                full_name=str(c.get('full_name') or '').strip(),
                tango_id=str(c.get('tango_id') or ''),
                subscriber_id=str(c.get('subscriber_id') or ''),
                total_loans=int(c.get('total_loans') or 0),
                total_due=float(c.get('sum_due_with_penalty') or 0),
                total_repaid=float(c.get('sum_repaid') or 0),
                surplus=float(c.get('surplus') or 0),
                blocked_on=blocked_on or timezone.now(),
                latest_duedate=latest_duedate,
            ))

        BlockedClient.objects.bulk_create(bulk)

        extraction.clients_count = len(bulk)
        extraction.status = Extraction.Status.SUCCESS
        extraction.finished_at = timezone.now()
        extraction.duration_seconds = round(time.monotonic() - t0, 2)
        extraction.save()

        logger.info(
            "[Extraction #%d] Terminée en %.2fs — %d client(s) bloqué(s) remboursé(s)",
            extraction.pk, extraction.duration_seconds, extraction.clients_count,
        )

    except Exception as exc:
        extraction.status = Extraction.Status.ERROR
        extraction.error_message = str(exc)
        extraction.finished_at = timezone.now()
        extraction.duration_seconds = round(time.monotonic() - t0, 2)
        extraction.save()
        logger.error("[Extraction #%d] ERREUR : %s", extraction.pk, exc, exc_info=True)

    return extraction
