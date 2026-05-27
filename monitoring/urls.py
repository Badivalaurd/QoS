from django.urls import path
from . import views

app_name = 'monitoring'

urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('api/latest/', views.api_latest_extraction, name='api_latest'),
    path('api/history/', views.api_extractions_history, name='api_history'),
    path('api/trigger/', views.api_trigger_extraction, name='api_trigger'),
    path('api/oracle-status/', views.api_oracle_status, name='api_oracle_status'),
]
