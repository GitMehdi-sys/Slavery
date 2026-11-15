"""
server.py — Central server launcher for distributed CCTV system.
Migrated to Django 5.x/6.x + Django REST Framework + Channels (ASGI).

Run:
    python central/server.py
or:
    cd backend && python manage.py runserver 0.0.0.0:8000
"""

import sys
import os
from pathlib import Path

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend_dir))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')

def main():
    print("=" * 60)
    print("  🚀 CCTV Central Server — Django + DRF + Channels")
    print("=" * 60)
    print("[Server] Initializing Django application...")

    try:
        import django
        django.setup()

        # Run database migrations automatically
        from django.core.management import call_command
        print("[Server] Running database migrations...")
        call_command('migrate', interactive=False)

        # Run via Daphne for full HTTP + WebSocket support
        from daphne.cli import CommandLineInterface
        host = os.environ.get('SERVER_HOST', '0.0.0.0')
        port = os.environ.get('SERVER_PORT', '8000')

        print(f"[Server] Starting ASGI server on http://{host}:{port}")
        print(f"[Server] Dashboard Web UI: http://localhost:{port}/dashboard")
        print(f"[Server] OpenAPI API Docs: http://localhost:{port}/api/docs/")
        print(f"[Server] WebSockets:       ws://localhost:{port}/ws/dashboard/")
        print("=" * 60)

        sys.argv = ['daphne', '-b', host, '-p', str(port), 'config.asgi:application']
        CommandLineInterface().run(sys.argv[1:])

    except ImportError:
        # Fallback to standard Django development server
        from django.core.management import execute_from_command_line
        print("[Server] Daphne not found, starting Django runserver...")
        execute_from_command_line(['manage.py', 'runserver', '0.0.0.0:8000'])

if __name__ == '__main__':
    main()
