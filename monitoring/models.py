from django.db import models
from django.utils import timezone


class Extraction(models.Model):
    """Enregistrement de chaque extraction horaire."""

    class Status(models.TextChoices):
        SUCCESS = 'SUCCESS', 'Succès'
        RUNNING = 'RUNNING', 'En cours'
        ERROR = 'ERROR', 'Erreur'

    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    clients_count = models.IntegerField(default=0)
    duration_seconds = models.FloatField(default=0.0)
    error_message = models.TextField(blank=True)

    class Meta:
        ordering = ['-started_at']
        verbose_name = 'Extraction'
        verbose_name_plural = 'Extractions'

    def __str__(self):
        return f"Extraction {self.started_at.strftime('%d/%m/%Y %H:%M')} — {self.clients_count} client(s)"

    @property
    def next_extraction_delta(self):
        from django.conf import settings
        from datetime import timedelta
        if self.finished_at:
            return self.finished_at + timedelta(minutes=settings.EXTRACTION_INTERVAL_MINUTES)
        return None


class BlockedClient(models.Model):
    """Client bloqué ayant totalement remboursé détecté lors d'une extraction."""

    extraction = models.ForeignKey(
        Extraction, on_delete=models.CASCADE, related_name='blocked_clients'
    )
    msisdn = models.CharField(max_length=20, verbose_name='MSISDN')
    full_name = models.CharField(max_length=200, verbose_name='Nom complet')
    tango_id = models.CharField(max_length=30, blank=True, verbose_name='Tango ID')
    subscriber_id = models.CharField(max_length=60, verbose_name='ID Subscriber')
    total_loans = models.IntegerField(default=0, verbose_name='Nb prêts')
    total_due = models.FloatField(verbose_name='Total dû (FCFA)')
    total_repaid = models.FloatField(verbose_name='Total remboursé (FCFA)')
    surplus = models.FloatField(default=0.0, verbose_name='Surplus (FCFA)')
    blocked_on = models.DateTimeField(verbose_name='Date blocage')
    latest_duedate = models.DateTimeField(null=True, blank=True, verbose_name='Dernière échéance')

    class Meta:
        ordering = ['blocked_on']
        verbose_name = 'Client bloqué remboursé'
        verbose_name_plural = 'Clients bloqués remboursés'

    def __str__(self):
        return f"{self.msisdn} — {self.full_name}"

    @property
    def days_blocked(self):
        from django.utils import timezone
        delta = timezone.now() - self.blocked_on
        return delta.days
