from __future__ import annotations

import json
from datetime import timedelta

from cryptography.fernet import Fernet
from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone


class Command(BaseCommand):
    help = "Deliver queued IMPEX authentication emails with retry and backoff."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        if not settings.IMPEX_EMAIL_ENCRYPTION_KEY:
            raise CommandError("IMPEX_EMAIL_ENCRYPTION_KEY is required.")
        cipher = Fernet(settings.IMPEX_EMAIL_ENCRYPTION_KEY.encode("ascii"))
        delivered = 0
        for _ in range(max(1, options["limit"])):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        """SELECT id, recipient, payload_ciphertext, attempt_count
                           FROM impex_email_outbox
                           WHERE ((status = 'pending' AND next_attempt_at <= now())
                             OR (status = 'processing' AND locked_at < now() - interval '5 minutes'))
                           ORDER BY created_at
                           FOR UPDATE SKIP LOCKED LIMIT 1"""
                    )
                    row = cursor.fetchone()
                    if not row:
                        break
                    outbox_id, recipient, encrypted, attempts = row
                    cursor.execute(
                        """UPDATE impex_email_outbox
                           SET status = 'processing', locked_at = now(), updated_at = now()
                           WHERE id = %s""",
                        [outbox_id],
                    )
            try:
                payload = json.loads(cipher.decrypt(bytes(encrypted)).decode("utf-8"))
                sent = send_mail(
                    payload["subject"], payload["body"], settings.DEFAULT_FROM_EMAIL,
                    [recipient], fail_silently=False,
                )
                if sent != 1:
                    raise RuntimeError("Email backend did not confirm delivery.")
                with connection.cursor() as cursor:
                    cursor.execute(
                        """UPDATE impex_email_outbox
                           SET status = 'sent', sent_at = now(), locked_at = NULL,
                               last_error = NULL, updated_at = now()
                           WHERE id = %s""",
                        [outbox_id],
                    )
                delivered += 1
            except Exception as exc:
                next_attempt = attempts + 1
                terminal = next_attempt >= 8
                delay = min(3600, 2 ** min(next_attempt, 12))
                with connection.cursor() as cursor:
                    cursor.execute(
                        """UPDATE impex_email_outbox
                           SET status = %s, attempt_count = %s, locked_at = NULL,
                               next_attempt_at = now() + (%s * interval '1 second'),
                               last_error = %s, updated_at = now()
                           WHERE id = %s""",
                        ["failed" if terminal else "pending", next_attempt, delay, str(exc)[:1000], outbox_id],
                    )
                self.stderr.write(f"Email {outbox_id} failed (attempt {next_attempt}): {exc}")
        self.stdout.write(self.style.SUCCESS(f"Delivered {delivered} authentication email(s)."))
