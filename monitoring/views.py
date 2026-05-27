import logging
from datetime import timedelta

from django.conf import settings
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from .models import Extraction, BlockedClient
from .services.oracle_service import test_oracle_connection

logger = logging.getLogger('monitoring')


def dashboard(request):
    """Vue principale : tableau de bord de surveillance."""
    latest = Extraction.objects.filter(status=Extraction.Status.SUCCESS).first()
    recent_extractions = Extraction.objects.all()[:10]

    interval = settings.EXTRACTION_INTERVAL_MINUTES
    next_extraction = None
    if latest and latest.finished_at:
        next_extraction = latest.finished_at + timedelta(minutes=interval)

    oracle_ok, oracle_error = test_oracle_connection()

    context = {
        'latest': latest,
        'recent_extractions': recent_extractions,
        'interval_minutes': interval,
        'next_extraction': next_extraction,
        'oracle_ok': oracle_ok,
        'oracle_error': oracle_error,
        'total_ever_found': BlockedClient.objects.values('msisdn').distinct().count(),
    }
    return render(request, 'monitoring/dashboard.html', context)


@require_GET
def api_latest_extraction(request):
    """
    Endpoint JSON interrogé toutes les minutes par le frontend.
    Retourne les données de la dernière extraction réussie.
    """
    latest = Extraction.objects.filter(status=Extraction.Status.SUCCESS).first()
    interval = settings.EXTRACTION_INTERVAL_MINUTES

    if not latest:
        return JsonResponse({
            'extraction_id': None,
            'clients_count': 0,
            'finished_at': None,
            'next_extraction_at': None,
            'clients': [],
        })

    next_at = None
    if latest.finished_at:
        next_at = (latest.finished_at + timedelta(minutes=interval)).isoformat()

    clients = list(
        latest.blocked_clients.values(
            'msisdn', 'full_name', 'tango_id',
            'total_loans', 'total_due', 'total_repaid',
            'surplus', 'blocked_on', 'latest_duedate',
        ).order_by('blocked_on')
    )

    for c in clients:
        if c['blocked_on']:
            c['blocked_on'] = c['blocked_on'].isoformat()
        if c['latest_duedate']:
            c['latest_duedate'] = c['latest_duedate'].isoformat()

    return JsonResponse({
        'extraction_id': latest.pk,
        'clients_count': latest.clients_count,
        'finished_at': latest.finished_at.isoformat() if latest.finished_at else None,
        'next_extraction_at': next_at,
        'clients': clients,
    })


@require_GET
def api_extractions_history(request):
    """Historique des 20 dernières extractions."""
    extractions = Extraction.objects.all()[:20]
    data = [
        {
            'id': e.pk,
            'started_at': e.started_at.isoformat(),
            'finished_at': e.finished_at.isoformat() if e.finished_at else None,
            'status': e.status,
            'clients_count': e.clients_count,
            'duration_seconds': e.duration_seconds,
            'error_message': e.error_message,
        }
        for e in extractions
    ]
    return JsonResponse({'extractions': data})


@csrf_exempt
@require_POST
def api_trigger_extraction(request):
    """Déclenche une extraction manuelle immédiate."""
    from .tasks import run_extraction
    logger.info("Extraction manuelle déclenchée via l'interface")
    try:
        extraction = run_extraction()
        return JsonResponse({
            'ok': True,
            'extraction_id': extraction.pk,
            'clients_count': extraction.clients_count,
            'status': extraction.status,
            'error_message': extraction.error_message,
        })
    except Exception as exc:
        logger.error("Erreur extraction manuelle : %s", exc)
        return JsonResponse({'ok': False, 'error': str(exc)}, status=500)


@require_GET
def api_oracle_status(request):
    """Vérifie l'état de la connexion Oracle."""
    ok, error = test_oracle_connection()
    return JsonResponse({'connected': ok, 'error': error})
