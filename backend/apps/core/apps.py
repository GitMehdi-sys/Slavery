from django.apps import AppConfig
import threading
import os

class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.core'

    def ready(self):
        # Start watchdog thread in server runtime (prevent running during migrations/commands)
        # RUN_MAIN is set by Django runserver auto-reloader to indicate the actual worker process
        if os.environ.get('RUN_MAIN') == 'true' or 'daphne' in os.environ.get('_', '') or 'gunicorn' in os.environ.get('_', ''):
            from .state import start_watchdog
            start_watchdog()
