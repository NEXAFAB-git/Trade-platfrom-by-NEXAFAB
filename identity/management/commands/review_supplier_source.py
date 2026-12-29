from __future__ import annotations

from urllib.parse import urlsplit

from django.core.management.base import BaseCommand,CommandError
from django.db import connection,transaction


class Command(BaseCommand):
    help="Record an operator's data-use review for an external supplier source."

    def add_arguments(self,parser):
        parser.add_argument("--code",required=True)
        parser.add_argument("--data-use-status",required=True,choices=[
            "not_reviewed","internal_use_only","contact_permitted",
            "redistribution_authorized","restricted"
        ])
        parser.add_argument("--notes",required=True)
        parser.add_argument("--terms-evidence-url")
        parser.add_argument("--reviewed-by",default="platform-operator")

    def handle(self,*args,**options):
        code=options["code"].strip()
        status=options["data_use_status"]
        notes=options["notes"].strip()
        evidence=(options.get("terms_evidence_url") or "").strip() or None
        reviewer=options["reviewed_by"].strip()
        if not code or not notes or len(notes)>2000:
            raise CommandError("A source code and review notes (maximum 2000 characters) are required.")
        if not reviewer or len(reviewer)>100:
            raise CommandError("--reviewed-by must be 1-100 characters.")
        if status in {"contact_permitted","redistribution_authorized"} and not evidence:
            raise CommandError("Contact or redistribution approval requires --terms-evidence-url.")
        if evidence:
            parsed=urlsplit(evidence)
            if parsed.scheme not in {"http","https"} or not parsed.hostname or parsed.username or parsed.password:
                raise CommandError("--terms-evidence-url must be a valid HTTP or HTTPS URL.")
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE impex_supplier_source_registry
                       SET data_use_status=%s,terms_evidence_url=%s,terms_reviewed_at=now(),
                           terms_reviewed_by=%s,
                           source_notes=concat_ws(E'\\n',NULLIF(source_notes,''),%s),
                           updated_at=now()
                       WHERE code=%s RETURNING name""",
                    [status,evidence,reviewer,notes,code])
                row=cursor.fetchone()
                if not row:
                    raise CommandError(f"Unknown supplier source code: {code}")
        self.stdout.write(self.style.SUCCESS(
            f"Reviewed {row[0]}: data_use_status={status}, reviewed_by={reviewer}"
        ))
