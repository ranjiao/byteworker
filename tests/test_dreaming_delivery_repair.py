"""Synthetic identity-repair, recovery, and concurrent delivery contracts."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from dreaming_delivery_lark import deliver_lark_bot_summary
from dreaming_reports import (
    RECIPIENT_APP_HINT, RECIPIENT_APP_MISMATCH, check_delivery_recovery,
    enqueue_delivery, repair_delivery_recipient,
)
from dreaming_scheduler import configure
from dreaming_state import DreamingError, load_state_unlocked, save_state_unlocked, state_lock

NOW = datetime(2026, 8, 5, tzinfo=timezone.utc)


class DeliveryRepairTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.kb = Path(self.temporary.name) / "kb"
        with state_lock(self.kb):
            save_state_unlocked(self.kb, load_state_unlocked(self.kb, NOW))
        artifacts = self.kb / "state/dreaming/reports/daily-2026-08-04/artifacts"
        artifacts.mkdir(parents=True)
        (artifacts / "summary.txt").write_text("合成摘要甲。合成摘要乙。", encoding="utf-8")
        self.outbox_id = self.enqueue("ou_old")

    def enqueue(self, recipient):
        return enqueue_delivery(
            self.kb, kind="daily", period="2026-08-04",
            report_path="reports/daily/2026-08-04.md", commit="synthetic-run",
            channel="lark_bot", artifact="summary", recipient_id=recipient, now=NOW,
        )["outbox_id"]

    def item(self):
        with state_lock(self.kb):
            return load_state_unlocked(self.kb, NOW)["outbox"][self.outbox_id]

    def send(self):
        return deliver_lark_bot_summary(self.kb, outbox_id=self.outbox_id, now=NOW)

    def repair(self, recipient="ou_new"):
        return repair_delivery_recipient(
            self.kb, outbox_id=self.outbox_id, recipient_id=recipient, now=NOW,
        )

    @staticmethod
    def rejected(code=99992361):
        return mock.Mock(returncode=1, stdout="", stderr=json.dumps({
            "ok": False, "error": {"code": code, "message": "private provider detail"},
        }))

    @staticmethod
    def accepted():
        return mock.Mock(returncode=0, stdout=json.dumps({
            "ok": True, "data": {"message_id": "om_synthetic"},
        }), stderr="")

    @mock.patch("dreaming_delivery_lark.subprocess.run")
    def test_cross_app_config_repair_delivery_and_replay(self, send):
        send.return_value = self.rejected()
        with self.assertRaises(DreamingError) as caught:
            self.send()
        self.assertEqual(RECIPIENT_APP_MISMATCH, caught.exception.code)
        self.assertEqual(RECIPIENT_APP_HINT, caught.exception.hint)
        self.assertEqual({"provider_code": 99992361}, caught.exception.details)
        original = self.item()
        self.assertEqual("pending", original["status"])
        self.assertEqual(99992361, original["last_provider_error_code"])
        self.assertNotIn("private provider detail", json.dumps(original))

        configure(
            self.kb, timezone_name="Asia/Shanghai", lark_recipient_id="ou_new",
            lark_recipient_key="synthetic.user", now=NOW,
        )
        self.assertEqual("ou_old", self.item()["recipient_id"])
        with self.assertRaises(DreamingError):
            self.send()
        self.assertEqual(1, send.call_count)
        self.assertFalse(self.repair("ou_old")["changed"])
        self.assertTrue(self.repair("ou_old")["recipient_repair_required"])
        other = self.enqueue("ou_other")
        recovery = check_delivery_recovery(self.kb, now=NOW)
        self.assertEqual([other], recovery["retryable_outbox_ids"])
        self.assertEqual(self.outbox_id, recovery["blocked"][0]["outbox_id"])
        self.assertEqual(RECIPIENT_APP_HINT, recovery["blocked"][0]["hint"])

        self.assertTrue(self.repair()["changed"])
        self.assertFalse(self.repair()["changed"])
        repaired = self.item()
        for field in ("kind", "period", "commit", "report_path", "created_at", "last_attempt_at"):
            self.assertEqual(original[field], repaired[field])
        self.assertNotIn("last_provider_error_code", repaired)
        self.assertNotIn("last_error_code", repaired)
        send.return_value = self.accepted()
        delivered = self.send()
        self.assertEqual("om_synthetic", delivered["delivery_id"])
        argv = send.call_args.args[0]
        self.assertEqual("ou_new", argv[argv.index("--user-id") + 1])
        self.assertEqual(self.outbox_id, argv[argv.index("--idempotency-key") + 1])
        self.assertEqual("delivered", self.item()["status"])
        self.assertEqual("om_synthetic", self.send()["delivery_id"])
        self.assertEqual(2, send.call_count)
        self.assertEqual([other], check_delivery_recovery(self.kb, now=NOW)["retryable_outbox_ids"])

    @mock.patch("dreaming_delivery_lark.subprocess.run")
    def test_string_provider_code_and_legacy_error_are_blocked(self, send):
        send.return_value = self.rejected("99992361")
        with self.assertRaises(DreamingError):
            self.send()
        with state_lock(self.kb):
            state = load_state_unlocked(self.kb, NOW)
            state["outbox"][self.outbox_id]["last_error_code"] = "DREAMING_DELIVERY_FAILED"
            save_state_unlocked(self.kb, state)
        self.assertEqual([], check_delivery_recovery(self.kb, now=NOW)["retryable_outbox_ids"])
        with self.assertRaises(DreamingError):
            self.send()
        self.assertEqual(1, send.call_count)

    @mock.patch("dreaming_delivery_lark.subprocess.run")
    def test_other_provider_error_remains_retryable(self, send):
        send.return_value = self.rejected(230001)
        with self.assertRaises(DreamingError) as caught:
            self.send()
        self.assertEqual("DREAMING_DELIVERY_FAILED", caught.exception.code)
        self.assertEqual(230001, self.item()["last_provider_error_code"])
        self.assertEqual([self.outbox_id], check_delivery_recovery(self.kb, now=NOW)["retryable_outbox_ids"])
        send.return_value = self.accepted()
        self.assertEqual("delivered", self.send()["status"])

    def test_repair_rejects_missing_invalid_and_non_pending_entries(self):
        with self.assertRaises(DreamingError):
            self.repair("")
        with self.assertRaises(DreamingError):
            repair_delivery_recipient(self.kb, outbox_id="OUT-missing", recipient_id="ou_new")
        for fields in (
            {"status": "delivered", "delivery_id": "om_existing"},
            {"status": "skipped"}, {"channel": "host"}, {"artifact": "html"},
        ):
            with self.subTest(fields=fields):
                with state_lock(self.kb):
                    state = load_state_unlocked(self.kb, NOW)
                    state["outbox"][self.outbox_id].update(
                        status="pending", channel="lark_bot", artifact="summary",
                    )
                    state["outbox"][self.outbox_id].update(fields)
                    save_state_unlocked(self.kb, state)
                with self.assertRaises(DreamingError):
                    self.repair()
                self.assertEqual("ou_old", self.item()["recipient_id"])
                self.assertEqual([], check_delivery_recovery(self.kb)["retryable_outbox_ids"])

    @mock.patch("dreaming_delivery_lark.subprocess.run")
    def test_send_serializes_competing_send_and_recipient_repair(self, send):
        started, release, contender_started, contender_done = (
            threading.Event() for _ in range(4)
        )
        results, errors = [], []

        def provider(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return self.accepted()

        def first():
            try:
                results.append(self.send())
            except Exception as exc:
                errors.append(exc)

        def contender():
            contender_started.set()
            try:
                results.append(self.send())
                self.repair()
            except DreamingError as exc:
                errors.append(exc.code)
            finally:
                contender_done.set()

        send.side_effect = provider
        threads = [threading.Thread(target=first), threading.Thread(target=contender)]
        threads[0].start()
        try:
            self.assertTrue(started.wait(5))
            threads[1].start()
            self.assertTrue(contender_started.wait(5))
            self.assertFalse(contender_done.wait(0.1))
        finally:
            release.set()
            for thread in threads:
                if thread.ident:
                    thread.join(5)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(1, send.call_count)
        self.assertEqual(["DREAMING_DELIVERY_INVALID"], errors)
        self.assertEqual(["om_synthetic", "om_synthetic"], [r["delivery_id"] for r in results])
        self.assertEqual("ou_old", self.item()["recipient_id"])

    @mock.patch("dreaming_delivery_lark.subprocess.run")
    def test_repair_waits_for_rejection_and_clears_its_error_atomically(self, send):
        started, release, repairing, repaired = (threading.Event() for _ in range(4))
        errors = []

        def provider(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return self.rejected()

        def deliver():
            try:
                self.send()
            except DreamingError as exc:
                errors.append(exc.code)

        def repair():
            repairing.set()
            try:
                self.repair()
            except Exception as exc:
                errors.append(exc)
            finally:
                repaired.set()

        send.side_effect = provider
        sender, maintainer = threading.Thread(target=deliver), threading.Thread(target=repair)
        sender.start()
        try:
            self.assertTrue(started.wait(5))
            maintainer.start()
            self.assertTrue(repairing.wait(5))
            self.assertFalse(repaired.wait(0.1))
        finally:
            release.set()
            sender.join(5)
            if maintainer.ident:
                maintainer.join(5)
        self.assertFalse(sender.is_alive())
        self.assertFalse(maintainer.is_alive())
        self.assertEqual([RECIPIENT_APP_MISMATCH], errors)
        self.assertEqual("ou_new", self.item()["recipient_id"])
        self.assertNotIn("last_error_code", self.item())
        self.assertNotIn("last_provider_error_code", self.item())
        self.assertEqual([self.outbox_id], check_delivery_recovery(self.kb)["retryable_outbox_ids"])

    def test_cli_repair_uses_same_username_resolver_and_preserves_outbox(self):
        fake = Path(self.temporary.name) / "lark-cli"
        fake.write_text(
            "#!/usr/bin/env python3\n"
            "import json,sys\n"
            "assert sys.argv[1:3] == ['contact','+search-user']\n"
            "print(json.dumps({'ok':True,'data':{'users':["
            "{'open_id':'ou_new','username':'synthetic.user'}],'has_more':False}}))\n",
            encoding="utf-8",
        )
        fake.chmod(0o755)
        environment = {**os.environ, "BYTEWORKER_LARK_CLI_BIN": str(fake)}
        for operation, args in (
            ("repair-recipient", ["--outbox-id", self.outbox_id, "--recipient", "synthetic.user"]),
            ("delivery-check", []),
        ):
            completed = subprocess.run(
                [sys.executable, str(ROOT / "bin/dreaming.py"), "report", operation,
                 "--kb", str(self.kb), *args],
                env=environment, capture_output=True, text=True, check=False,
            )
            self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
            receipt = json.loads(completed.stdout)
            if operation == "repair-recipient":
                self.assertEqual(self.outbox_id, receipt["outbox_id"])
            else:
                self.assertEqual([self.outbox_id], receipt["retryable_outbox_ids"])
        self.assertEqual("ou_new", self.item()["recipient_id"])


if __name__ == "__main__":
    unittest.main()
