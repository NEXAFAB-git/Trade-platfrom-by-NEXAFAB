from __future__ import annotations

import logging

from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET

logger=logging.getLogger(__name__)


@require_GET
def live(request):
    """Process liveness only; deliberately does not depend on external services."""
    return JsonResponse({"status":"ok","service":"impex-api"})


@require_GET
def ready(request):
    """Readiness requires a reachable PostgreSQL database and an applied schema ledger."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regclass('public.impex_schema_migrations')")
            if not cursor.fetchone()[0]:
                return JsonResponse({"status":"not_ready","reason":"schema_not_applied"},status=503)
            cursor.execute(
                """SELECT version FROM impex_schema_migrations
                   ORDER BY version DESC LIMIT 1""")
            row=cursor.fetchone()
            if not row:
                return JsonResponse({"status":"not_ready","reason":"schema_not_applied"},status=503)
            schema_version=row[0]
    except DatabaseError:
        logger.exception("IMPEX readiness database check failed")
        return JsonResponse({"status":"not_ready","reason":"database_unavailable"},status=503)
    return JsonResponse({
        "status":"ready","service":"impex-api","schema_version":schema_version
    })
