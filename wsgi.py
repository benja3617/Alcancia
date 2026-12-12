"""Punto de entrada para servidores de producción (PythonAnywhere, gunicorn…).

En tu computador usa  python -m backend.servidor  (modo desarrollo).
Al publicar, el servidor importa `app` desde aquí. Ver docs/publicar.md.
"""

from backend.servidor import app  # noqa: F401
