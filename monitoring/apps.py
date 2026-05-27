from django.apps import AppConfig


class MonitoringConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'monitoring'
    verbose_name = 'Monitoring OMBOOST'

    def ready(self):
        import sys
        # Ne pas démarrer le scheduler pendant les commandes manage.py
        if 'manage.py' in sys.argv[0] and any(
            cmd in sys.argv
            for cmd in ['migrate', 'makemigrations', 'collectstatic', 'shell', 'test', 'check']
        ):
            return
        # Éviter le double démarrage dans les reloaders
        if 'runserver' in sys.argv and '--noreload' not in sys.argv:
            import os
            if os.environ.get('RUN_MAIN') != 'true':
                return
        from monitoring.scheduler import start_scheduler
        start_scheduler()
