from django.contrib import admin
from .models import Extraction, BlockedClient


class BlockedClientInline(admin.TabularInline):
    model = BlockedClient
    extra = 0
    readonly_fields = ['msisdn', 'full_name', 'tango_id', 'total_due', 'total_repaid', 'surplus', 'blocked_on', 'days_blocked']
    fields = ['msisdn', 'full_name', 'total_due', 'total_repaid', 'surplus', 'blocked_on']

    def days_blocked(self, obj):
        return f"{obj.days_blocked} jour(s)"
    days_blocked.short_description = "Jours bloqué"


@admin.register(Extraction)
class ExtractionAdmin(admin.ModelAdmin):
    list_display = ['started_at', 'status', 'clients_count', 'duration_seconds', 'finished_at']
    list_filter = ['status']
    readonly_fields = ['started_at', 'finished_at', 'status', 'clients_count', 'duration_seconds', 'error_message']
    inlines = [BlockedClientInline]


@admin.register(BlockedClient)
class BlockedClientAdmin(admin.ModelAdmin):
    list_display = ['msisdn', 'full_name', 'total_due', 'total_repaid', 'surplus', 'blocked_on', 'days_blocked_display']
    list_filter = ['extraction']
    search_fields = ['msisdn', 'full_name', 'tango_id']
    readonly_fields = ['extraction', 'msisdn', 'full_name', 'tango_id', 'subscriber_id',
                       'total_loans', 'total_due', 'total_repaid', 'surplus', 'blocked_on', 'latest_duedate']

    def days_blocked_display(self, obj):
        return f"{obj.days_blocked} j"
    days_blocked_display.short_description = "Bloqué depuis"
