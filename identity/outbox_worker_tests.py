from __future__ import annotations

import unittest
from unittest.mock import patch

from django.core.management.base import CommandError

from .management.commands.run_email_outbox_worker import Command


class EmailOutboxWorkerTests(unittest.TestCase):
    def test_once_processes_one_batch_and_restores_signal_handlers(self):
        command=Command()
        with patch("identity.management.commands.run_email_outbox_worker.call_command") as deliver, \
             patch("identity.management.commands.run_email_outbox_worker.signal.signal") as register:
            command.handle(poll_interval=5,batch_limit=25,once=True)
        deliver.assert_called_once_with("process_email_outbox",limit=25)
        self.assertEqual(register.call_count,4)

    def test_invalid_poll_interval_is_rejected(self):
        with self.assertRaises(CommandError):
            Command().handle(poll_interval=0,batch_limit=100,once=True)

    def test_invalid_batch_limit_is_rejected(self):
        with self.assertRaises(CommandError):
            Command().handle(poll_interval=5,batch_limit=1001,once=True)


if __name__=="__main__":
    unittest.main()
