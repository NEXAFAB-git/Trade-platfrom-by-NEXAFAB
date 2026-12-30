from __future__ import annotations

import logging
import signal
import time

from django.core.management import call_command
from django.core.management.base import BaseCommand,CommandError


logger=logging.getLogger(__name__)


class Command(BaseCommand):
    help="Continuously deliver queued IMPEX authentication emails with graceful shutdown."

    def add_arguments(self,parser):
        parser.add_argument("--poll-interval",type=int,default=5)
        parser.add_argument("--batch-limit",type=int,default=100)
        parser.add_argument("--once",action="store_true",
                            help="Process one batch and exit (useful for scheduled jobs and tests).")

    def handle(self,*args,**options):
        poll_interval=options["poll_interval"]
        batch_limit=options["batch_limit"]
        if not 1<=poll_interval<=300:
            raise CommandError("--poll-interval must be between 1 and 300 seconds.")
        if not 1<=batch_limit<=1000:
            raise CommandError("--batch-limit must be between 1 and 1000.")
        stopping=False

        def request_stop(signum,frame):
            nonlocal stopping
            stopping=True
            logger.info("Email outbox worker received shutdown signal",extra={"signal":signum})

        previous_term=signal.signal(signal.SIGTERM,request_stop)
        previous_int=signal.signal(signal.SIGINT,request_stop)
        logger.info("Email outbox worker started",extra={
            "poll_interval":poll_interval,"batch_limit":batch_limit
        })
        try:
            while not stopping:
                call_command("process_email_outbox",limit=batch_limit)
                if options["once"] or stopping:
                    break
                time.sleep(poll_interval)
        finally:
            signal.signal(signal.SIGTERM,previous_term)
            signal.signal(signal.SIGINT,previous_int)
            logger.info("Email outbox worker stopped")
