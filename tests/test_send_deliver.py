"""Tests for hailsys/email/deliver.py (Phase B), on the real database with a fake Constant Contact.

    docker compose run --rm --no-deps -v ./tests:/app/tests:ro web \
        python -m unittest tests.test_send_deliver

Queues the real 2026-09-22 storm's emails (send.queue_batch), then delivers them through a fake
that stands in for the campaigns module: it records every call and can be told to fail or crash.
sent_emails and send_log are append-only, so the test connection is wrapped in NoCommit: commit()
and rollback() do nothing and tearDown rolls the whole transaction back.  Nothing is committed
and Constant Contact is never called.  Skips without a database or without the storm data.
"""

import os
import sys
import unittest

from tests.permission_fixtures import permit_all_realtors
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    import psycopg
    from psycopg.rows import dict_row
    from hailsys.constantcontact import campaigns, statuses
    from hailsys.constantcontact.api import ApiError
    from hailsys.email import deliver, render, send
    from hailsys.queries import sendlist, sendstatus
    MISSING = None
except ImportError as exc:
    MISSING = str(exc)

UTC = timezone.utc
DAY = date(2026, 9, 22)
NOW = datetime(2026, 9, 30, 12, 0, tzinfo=UTC)
SENDER = {"from_name": "RBI", "from_email": "from@example.com", "reply_to": "from@example.com"}
HAPPY = ["create_list", "create_contact", "create_campaign", "update_campaign",
         "schedule", "wait_until_done", "delete_list"]


class Crash(Exception):
    """Not an ApiError: stands for a killed process or a database error."""


class NoCommit:
    """The test connection: commit() and rollback() do nothing, everything else is passed on."""
    def __init__(self, conn):
        self._conn = conn

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def commit(self):
        pass

    def rollback(self):
        pass


class FakeCC:
    """Stands in for the campaigns module.  `hooks` maps a call name to an exception to raise or
    a function to run (before the call answers)."""
    # Looked up when called, not when the class is defined:  on a host without the app's packages the
    # module is skipped rather than failing to import (item 273).
    @staticmethod
    def is_unknown_outcome(*args, **kw):
        return campaigns.is_unknown_outcome(*args, **kw)
    @staticmethod
    def stops_batch(*args, **kw):
        return campaigns.stops_batch(*args, **kw)
    @staticmethod
    def campaign_fields(*args, **kw):
        return campaigns.campaign_fields(*args, **kw)

    def __init__(self, contacts=None):
        self.calls = []
        self.hooks = {}
        self.contacts = contacts or {}
        self.status = "DRAFT"
        self.n = 0

    def _do(self, name):
        self.calls.append(name)
        hook = self.hooks.get(name)
        if isinstance(hook, BaseException):
            raise hook
        if hook:
            hook()

    def _id(self, prefix):
        self.n += 1
        return f"{prefix}{self.n}"

    def find_contact(self, email):
        self._do("find_contact")
        return self.contacts.get(email)

    def create_list(self, name):
        self._do("create_list")
        return self._id("L")

    def create_contact(self, email, first_name, list_id):
        self._do("create_contact")
        return self._id("C")

    def add_to_list(self, contact_id, list_id):
        self._do("add_to_list")

    def create_campaign(self, name, fields):
        self._do("create_campaign")
        return {"campaign_id": self._id("camp"), "activity_id": self._id("act")}

    def update_campaign(self, activity_id, fields, list_id):
        self._do("update_campaign")

    def campaign_status(self, activity_id):
        self._do("campaign_status")
        return self.status

    def schedule(self, activity_id):
        self._do("schedule")

    def wait_until_done(self, activity_id):
        self._do("wait_until_done")

    def delete_list(self, list_id):
        self._do("delete_list")


@unittest.skipIf(MISSING, f"missing dependency: {MISSING}")
@unittest.skipUnless(os.environ.get("PGHOST"), "no database (PGHOST unset)")
class DeliverTest(unittest.TestCase):
    def setUp(self):
        raw = psycopg.connect(row_factory=dict_row)
        self.addCleanup(raw.close)
        self.addCleanup(raw.rollback)
        self.conn = NoCommit(raw)
        self.user = raw.execute("SELECT emp_id FROM users WHERE role = 'system'").fetchone()["emp_id"]
        permit_all_realtors(raw)
        found = sendlist.build_send_list(raw, [DAY], now=NOW)["realtors"]
        if len(found) < 3:
            self.skipTest("the 2026-09-22 storm data is not in this database")
        self.realtors = found[:2]
        self.emails = [r["email"] for r in self.realtors]
        self.settings = render.EmailSettings(
            logo_url="https://files.example.com/logo.png",
            badge_cra_url="https://files.example.com/cra.jpg",
            badge_bbb_url="https://files.example.com/bbb.png",
            contact_email="office@example.com",
            schedule_url="https://www.example.com/Orders/Create")
        self.run_id = self.new_sync_run()
        self.cc = FakeCC()
        patcher = mock.patch.object(deliver.budget, "exhausted", return_value=False)
        self.exhausted = patcher.start()
        self.addCleanup(patcher.stop)

    # ---- helpers ----

    def new_sync_run(self):
        return self.conn.execute(
            "INSERT INTO cc_sync_runs (started_at, finished_at, status, triggered_by) "
            "VALUES (%s, %s, 'ok', %s) RETURNING run_id",
            (NOW - timedelta(minutes=1), NOW, self.user)).fetchone()["run_id"]

    def queue(self, contacts=None):
        contacts = contacts if contacts is not None else {e: None for e in self.emails}
        out = send.queue_batch(
            self.conn, user_id=self.user, storm_days=[DAY], email_settings=self.settings,
            now=NOW, sync_run_id=self.run_id, allowed_emails=self.emails, contacts=contacts)
        self.batch_id = out["batch_id"]
        self.email_ids = out["email_ids"]
        return out

    def deliver(self, index=0):
        return deliver.deliver_email(self.conn, self.email_ids[index], sender=SENDER, cc=self.cc)

    def email(self, index=0):
        return self.conn.execute("SELECT * FROM sent_emails WHERE email_id = %s",
                                 (self.email_ids[index],)).fetchone()

    def log_status(self, index=0):
        rows = self.conn.execute("SELECT send_status, error_detail, sent_at, provider_message_id "
                                 "FROM send_log WHERE email_id = %s",
                                 (self.email_ids[index],)).fetchall()
        self.assertTrue(rows)
        return rows

    def statuses(self, index=0):
        return {r["send_status"] for r in self.log_status(index)}

    def add_to_dnc(self, address):
        self.conn.execute("INSERT INTO dnc_list (email_raw, added_by, source) "
                          "VALUES (%s, %s, 'manual')", (address, self.user))

    # ---- the normal path ----

    def test_the_normal_path_in_order_and_recorded(self):
        self.queue()
        self.assertEqual(self.deliver(), "sent")
        self.assertEqual(self.cc.calls, HAPPY)
        row = self.email()
        for column in ("cc_list_id", "cc_contact_id", "cc_campaign_id", "cc_activity_id",
                       "scheduled_at", "list_deleted_at"):
            self.assertIsNotNone(row[column], column)
        self.assertIsNone(row["error_detail"])
        for log in self.log_status():
            self.assertEqual(log["send_status"], "sent")
            self.assertIsNotNone(log["sent_at"])
            self.assertEqual(log["provider_message_id"], row["cc_activity_id"])

    def test_an_existing_contact_is_added_not_created(self):
        self.queue({self.emails[0]: {"contact_id": "c-1", "permission": "explicit"},
                    self.emails[1]: None})
        self.assertEqual(self.deliver(), "sent")
        self.assertIn("add_to_list", self.cc.calls)
        self.assertNotIn("create_contact", self.cc.calls)
        self.assertEqual(self.email()["cc_contact_id"], "c-1")

    def test_a_finished_email_is_skipped_and_nothing_is_called(self):
        self.queue()
        self.deliver()
        self.cc.calls.clear()
        self.assertEqual(self.deliver(), "skipped")
        self.assertEqual(self.cc.calls, [])

    # ---- the DNC list ----

    def test_an_address_on_the_dnc_list_at_send_time_calls_nothing(self):
        self.queue()
        self.add_to_dnc(self.emails[0])
        self.assertEqual(self.deliver(), "failed")
        self.assertEqual(self.cc.calls, [])
        self.assertIn("DNC", self.email()["error_detail"])
        self.assertEqual(self.statuses(), {"failed"})

    def test_an_address_whose_permission_was_removed_after_queueing_calls_nothing(self):
        # Item 189:  deliver checks send_permission again before the first call, as it does dnc_list.
        self.queue()
        self.conn.execute("UPDATE send_permission SET removed_at = now(), removed_by = %s "
                          "WHERE email_norm = lower(trim(%s)) AND removed_at IS NULL", (self.user, self.emails[0]))
        self.assertEqual(self.deliver(), "failed")
        self.assertEqual(self.cc.calls, [])
        self.assertIn("no recorded permission", self.email()["error_detail"])
        self.assertEqual(self.statuses(), {"failed"})

    def test_an_address_added_just_before_scheduling_is_never_scheduled(self):
        self.queue()
        self.cc.hooks["update_campaign"] = lambda: self.add_to_dnc(self.emails[0])
        self.assertEqual(self.deliver(), "failed")
        self.assertNotIn("schedule", self.cc.calls)
        self.assertEqual(self.statuses(), {"failed"})

    # ---- failures ----

    def test_a_clean_refusal_before_scheduling_fails_the_email(self):
        self.queue()
        self.cc.hooks["create_campaign"] = ApiError("refused", status=422)
        self.assertEqual(self.deliver(), "failed")
        self.assertNotIn("schedule", self.cc.calls)
        self.assertEqual(self.statuses(), {"failed"})

    def test_an_unknown_outcome_before_scheduling_is_only_a_stray_draft(self):
        self.queue()
        self.cc.hooks["create_campaign"] = ApiError("no answer")
        self.assertEqual(self.deliver(), "failed")
        self.assertIn("stray draft", self.email()["error_detail"])
        self.assertNotIn("schedule", self.cc.calls)

    def test_an_unknown_outcome_at_the_schedule_call_needs_review(self):
        self.queue()
        self.cc.hooks["schedule"] = ApiError("server error", status=503)
        self.assertEqual(self.deliver(), "needs_review")
        self.assertTrue(self.email()["error_detail"].startswith("needs review"))
        self.assertEqual(self.statuses(), {"queued"})          # still counted as emailed
        self.assertNotIn("delete_list", self.cc.calls)
        self.cc.calls.clear()
        self.assertEqual(self.deliver(), "skipped")            # never retried automatically
        self.assertEqual(self.cc.calls, [])

    def test_a_clean_refusal_at_the_schedule_call_fails_the_email(self):
        self.queue()
        self.cc.hooks["schedule"] = ApiError("refused", status=422)
        self.assertEqual(self.deliver(), "failed")
        self.assertEqual(self.statuses(), {"failed"})

    def test_not_reaching_done_needs_review(self):
        self.queue()
        self.cc.hooks["wait_until_done"] = ApiError("did not reach DONE in time")
        self.assertEqual(self.deliver(), "needs_review")
        self.assertIsNotNone(self.email()["scheduled_at"])
        self.assertEqual(self.statuses(), {"queued"})

    def test_a_contact_who_unsubscribed_is_not_added(self):
        self.queue()
        self.cc.hooks["create_contact"] = ApiError("exists", status=409)
        self.cc.contacts[self.emails[0]] = {"contact_id": "c-9", "permission": "unsubscribed"}
        self.assertEqual(self.deliver(), "failed")
        self.assertNotIn("create_campaign", self.cc.calls)
        self.assertIn("unsubscribed", self.email()["error_detail"])

    def test_a_contact_who_appeared_meanwhile_is_read_and_used(self):
        self.queue()
        self.cc.hooks["create_contact"] = ApiError("exists", status=409)
        self.cc.contacts[self.emails[0]] = {"contact_id": "c-9", "permission": "implicit"}
        self.assertEqual(self.deliver(), "sent")
        self.assertIn("add_to_list", self.cc.calls)
        self.assertEqual(self.email()["cc_contact_id"], "c-9")

    def test_credentials_or_quota_stop_the_batch(self):
        self.queue()
        self.cc.hooks["create_list"] = ApiError("denied", status=401)
        with self.assertRaises(deliver.BatchStopped):
            self.deliver()
        self.assertEqual(self.statuses(), {"failed"})

    # ---- crash and resume ----

    def test_a_crash_before_scheduling_resumes_without_a_second_campaign(self):
        self.queue()
        self.cc.hooks["update_campaign"] = Crash("killed")
        with self.assertRaises(Crash):
            self.deliver()
        self.assertIsNotNone(self.email()["cc_activity_id"])
        self.assertIsNone(self.email()["scheduled_at"])
        self.cc.hooks.clear()
        self.assertEqual(self.deliver(), "sent")
        self.assertEqual(self.cc.calls.count("create_campaign"), 1)
        self.assertEqual(self.cc.calls.count("create_list"), 1)
        self.assertEqual(self.cc.calls.count("schedule"), 1)

    def test_a_crash_right_after_scheduling_never_schedules_twice(self):
        self.queue()

        def scheduled_then_killed():
            self.cc.status = "SCHEDULED"
            raise Crash("killed")

        self.cc.hooks["schedule"] = scheduled_then_killed
        with self.assertRaises(Crash):
            self.deliver()
        self.assertIsNone(self.email()["scheduled_at"])
        self.cc.hooks.clear()
        self.assertEqual(self.deliver(), "sent")
        self.assertEqual(self.cc.calls.count("schedule"), 1)
        self.assertIsNotNone(self.email()["scheduled_at"])

    # ---- the whole batch ----

    def test_a_batch_delivers_every_email(self):
        self.queue()
        counts = self.batch()
        self.assertEqual(counts["sent"], 2)
        self.assertEqual(self.cc.calls.count("schedule"), 2)

    def batch(self, **kw):
        with self.patched():
            return deliver.deliver_batch(self.batch_id, sender=SENDER, cc=self.cc, **kw)

    def patched(self):
        @contextmanager
        def fake():
            yield self.conn
        return mock.patch.object(deliver, "get_connection", fake)

    def test_max_emails_leaves_the_rest_queued_for_an_explicit_later_run(self):
        self.queue()
        first = self.batch(max_emails=1)
        self.assertEqual((first["sent"], first["remaining"]), (1, 1))
        self.assertEqual(self.statuses(1), {"queued"})
        second = self.batch(max_emails=1)
        self.assertEqual((second["sent"], second["remaining"]), (1, 0))
        self.assertEqual(self.cc.calls.count("schedule"), 2)         # each exactly once

    def test_a_stopping_error_leaves_the_rest_untouched(self):
        self.queue()
        self.cc.hooks["create_list"] = ApiError("denied", status=403)
        counts = self.batch()
        self.assertTrue(counts["stopped"])
        self.assertEqual(counts["remaining"], 1)
        self.assertEqual(self.statuses(1), {"queued"})

    def test_a_batch_being_delivered_elsewhere_is_refused(self):
        self.queue()
        other = psycopg.connect()
        self.addCleanup(other.close)
        other.execute("SELECT pg_advisory_lock(hashtext(%s))", (f"deliver:{self.batch_id}",))
        with self.assertRaises(deliver.BatchBusy):
            self.batch()
        self.assertEqual(self.cc.calls, [])

    # ---- the cap counts what was queued, parked or sent, not what failed ----

    def test_the_cap_counts_queued_and_parked_emails_but_not_failed_ones(self):
        self.queue()
        self.cc.hooks["schedule"] = ApiError("server error", status=503)
        self.assertEqual(self.deliver(0), "needs_review")                 # parked
        self.cc.hooks.clear()
        self.cc.hooks["create_campaign"] = ApiError("refused", status=422)
        self.assertEqual(self.deliver(1), "failed")
        params = {"days": [DAY], "tz": sendlist.DISPLAY_TZ.key, "since": NOW - timedelta(days=14)}
        capped = {}
        for hit in self.conn.execute(sendlist._HITS_SQL, params).fetchall():
            capped[hit["realtor_id"]] = hit["in_cap"]
        self.assertTrue(capped[self.realtors[0]["realtor_id"]])
        self.assertFalse(capped[self.realtors[1]["realtor_id"]])

    # ---- how the history pages read each outcome ----

    def state(self, index=0):
        found = sendstatus.fetch_batch(self.conn, self.batch_id)
        return {e["email_id"]: e for e in found["emails"]}[self.email_ids[index]]

    def test_status_of_a_sent_email(self):
        self.queue()
        self.deliver()
        e = self.state()
        self.assertEqual(e["state"], "sent")
        self.assertIsNotNone(e["sent_at"])

    def test_status_of_a_refused_email_is_failed_with_a_reason(self):
        self.queue()
        self.cc.hooks["create_campaign"] = ApiError("refused", status=422)
        self.deliver()
        e = self.state()
        self.assertEqual(e["state"], "failed")
        self.assertIsNotNone(e["email_error"])

    def test_status_of_a_parked_email_is_needs_review_with_its_activity_id(self):
        self.queue()
        self.cc.hooks["schedule"] = ApiError("server error", status=503)
        self.deliver()
        e = self.state()
        self.assertEqual(e["state"], "needs_review")
        self.assertIsNotNone(e["cc_activity_id"])

    def test_status_of_an_untouched_email_is_queued(self):
        self.queue()
        self.assertEqual(self.state()["state"], "queued")

    def test_status_after_a_crash_before_scheduling_is_in_progress(self):
        self.queue()
        self.cc.hooks["update_campaign"] = Crash("killed")
        with self.assertRaises(Crash):
            self.deliver()
        self.assertEqual(self.state()["state"], "in_progress")

    def test_batch_counts_add_up_and_the_list_agrees(self):
        self.queue()
        self.batch(max_emails=1)
        found = sendstatus.fetch_batch(self.conn, self.batch_id)
        self.assertEqual(found["counts"], {"sent": 1, "bounced": 0, "failed": 0,
                                           "needs_review": 0, "in_progress": 0, "queued": 1})
        listed = {str(b["batch_id"]): b for b in sendstatus.fetch_batches(self.conn)}
        row = listed[str(self.batch_id)]
        self.assertEqual((row["emails"], row["sent"], row["queued"]), (2, 1, 1))

    def test_an_unknown_batch_has_no_status(self):
        self.assertIsNone(sendstatus.fetch_batch(self.conn, uuid.uuid4()))

    # ---- the bounce check ----

    def run_check(self, records=None, fail=None):
        """Run the bounce check on this transaction.  `records` maps an activity id to the
        bounce records the fake report returns; anything else gets an empty report."""
        def fetch(activity_id):
            if fail:
                raise fail
            return (records or {}).get(activity_id, [])
        return statuses._run(self.conn, self.user, fetch)

    def bounce(self, code, index=0, address=None):
        email = self.email(index)
        rec = {"email_address": address or email["recipient_email"], "bounce_code": code}
        return {email["cc_activity_id"]: [rec]}

    def sent_status(self, index=0):
        return self.conn.execute("SELECT send_status, error_detail FROM send_log "
                                 "WHERE email_id = %s", (self.email_ids[index],)).fetchone()

    def dnc_rows(self, index=0):
        return self.conn.execute("SELECT source FROM dnc_list WHERE email_norm = lower(%s)",
                                 (self.email(index)["recipient_email"],)).fetchall()

    def test_a_hard_bounce_marks_the_email_and_suppresses_the_address(self):
        self.queue()
        self.deliver()
        result = self.run_check(self.bounce("B"))
        self.assertEqual((result["bounced"], result["suppressed"]), (1, 1))
        row = self.sent_status()
        self.assertEqual(row["send_status"], "bounced")
        self.assertIn("code B", row["error_detail"])
        self.assertEqual([r["source"] for r in self.dnc_rows()], ["hard_bounce"])

    def test_a_soft_bounce_marks_the_email_but_does_not_suppress(self):
        self.queue()
        self.deliver()
        result = self.run_check(self.bounce("F"))
        self.assertEqual((result["bounced"], result["suppressed"]), (1, 0))
        self.assertEqual(self.sent_status()["send_status"], "bounced")
        self.assertEqual(self.dnc_rows(), [])

    def test_a_vacation_reply_is_not_a_bounce(self):
        self.queue()
        self.deliver()
        result = self.run_check(self.bounce("V"))
        self.assertEqual(result["bounced"], 0)
        self.assertEqual(self.sent_status()["send_status"], "sent")

    def test_a_record_for_another_address_is_ignored(self):
        self.queue()
        self.deliver()
        self.run_check(self.bounce("B", address="someone.else@example.com"))
        self.assertEqual(self.sent_status()["send_status"], "sent")
        self.assertEqual(self.dnc_rows(), [])

    def test_a_second_check_changes_nothing(self):
        self.queue()
        self.deliver()
        self.run_check(self.bounce("B"))
        again = self.run_check(self.bounce("B"))
        self.assertEqual((again["bounced"], again["suppressed"]), (0, 0))
        self.assertEqual(len(self.dnc_rows()), 1)

    def test_an_address_already_on_the_dnc_list_is_left_alone(self):
        self.queue()
        self.deliver()
        self.conn.execute("INSERT INTO dnc_list (email_raw, added_by, source, reason) "
                          "VALUES (%s, %s, 'manual', 'test')",
                          (self.email()["recipient_email"], self.user))
        result = self.run_check(self.bounce("B"))
        self.assertEqual((result["bounced"], result["suppressed"]), (1, 0))
        self.assertEqual([r["source"] for r in self.dnc_rows()], ["manual"])

    def test_a_removed_suppression_is_suppressed_again_by_a_hard_bounce(self):
        # Item 311:  the removed row used to block the insert, so the address stayed sendable.
        self.queue()
        self.deliver()
        self.conn.execute("INSERT INTO dnc_list (email_raw, added_by, source, reason, removed_at, removed_by) "
                          "VALUES (%s, %s, 'manual', 'test', now(), %s)",
                          (self.email()["recipient_email"], self.user, self.user))
        result = self.run_check(self.bounce("B"))
        self.assertEqual((result["bounced"], result["suppressed"]), (1, 1))
        rows = self.conn.execute("SELECT source, removed_at IS NULL AS active FROM dnc_list "
                                 "WHERE email_norm = lower(%s) ORDER BY dnc_id",
                                 (self.email()["recipient_email"],)).fetchall()
        self.assertEqual([(r["source"], r["active"]) for r in rows],
                         [("manual", False), ("hard_bounce", True)])

    def test_an_unknown_code_is_recorded_as_other(self):
        self.queue()
        self.deliver()
        self.run_check(self.bounce("Q"))
        self.assertIn("code X", self.sent_status()["error_detail"])

    def test_a_failed_fetch_marks_the_run_failed_and_changes_nothing(self):
        self.queue()
        self.deliver()
        with self.assertRaises(ApiError):
            self.run_check(fail=ApiError("boom"))
        run = self.conn.execute("SELECT status, error_detail FROM cc_status_runs "
                                "ORDER BY run_id DESC LIMIT 1").fetchone()
        self.assertEqual(run["status"], "failed")
        self.assertIn("ApiError", run["error_detail"])
        self.assertEqual(self.sent_status()["send_status"], "sent")

    def test_a_successful_check_is_logged(self):
        self.queue()
        self.deliver()
        result = self.run_check()
        self.assertGreaterEqual(result["checked"], 1)
        self.assertEqual(statuses.last_success(self.conn)["run_id"], result["run_id"])

    def test_a_bounced_email_reads_as_bounced_in_the_history(self):
        self.queue()
        self.deliver()
        self.run_check(self.bounce("B"))
        e = self.state()
        self.assertEqual(e["state"], "bounced")
        self.assertIn("code B", e["bounce_detail"])
        found = sendstatus.fetch_batch(self.conn, self.batch_id)
        self.assertEqual(found["counts"]["bounced"], 1)
        self.assertEqual(found["counts"]["sent"], 0)

    # ---- the whole click ----

    def run_send(self, sync, **kw):
        with self.patched():
            return deliver.run_send(
                user_id=self.user, storm_days=[DAY], email_settings=self.settings, sender=SENDER,
                allowed_emails=self.emails, now=NOW, sync=sync, cc=self.cc, **kw)

    def test_a_failed_sync_writes_and_sends_nothing(self):
        before = self.conn.execute("SELECT count(*) AS n FROM sent_emails").fetchone()["n"]

        def broken(*, triggered_by):
            raise RuntimeError("sync failed")

        with self.assertRaises(RuntimeError):
            self.run_send(broken)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM sent_emails").fetchone()["n"],
                         before)
        self.assertEqual(self.cc.calls, [])

    def test_a_whole_click_syncs_first_then_queues_and_delivers(self):
        order = []

        def sync(*, triggered_by):
            order.append(("sync", triggered_by))
            self.assertEqual(self.cc.calls, [])
            return {"run_id": self.run_id}

        out = self.run_send(sync)
        self.assertEqual(order, [("sync", self.user)])
        self.assertEqual(out["emails"], 2)
        self.assertEqual(out["delivery"]["sent"], 2)
        self.assertEqual(self.cc.calls[:2], ["find_contact", "find_contact"])   # the pre-check

    def test_the_chosen_template_reaches_the_queue(self):
        name = f"test-{uuid.uuid4()}"
        template_id = deliver.templatestore.ensure_current(
            self.conn, created_by=self.user, name=name,
            subject_src="Hail near {{ total }} of your listings",
            body_src="<p>MARKER-ZX {{ agent_first_name }}</p>[[trackingImage]]")

        def sync(*, triggered_by):
            return {"run_id": self.run_id}

        out = self.run_send(sync, template_name=name)
        rows = self.conn.execute(
            "SELECT template_id, html_body FROM sent_emails WHERE batch_id = %s",
            (out["batch_id"],)).fetchall()
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row["template_id"], template_id)
            self.assertIn("MARKER-ZX", row["html_body"])

    # ---- a send that is step 1 of a drip campaign (item 204, 6.2a) ----

    CAMPAIGN = {"name": "test-run-send",
                "steps": [{"gap_days": 7, "template_name": "hail_alert"},
                          {"gap_days": 14, "template_name": "hail_alert"}]}

    def synced(self, *, triggered_by):
        return {"run_id": self.run_id}

    # ---- the send sandbox (item 317) ----

    def sandbox(self, *addresses):
        """Turn the sandbox on with these addresses, inside the test's transaction."""
        self.conn.execute("SELECT set_config('app.current_emp_id', %s, true)", (str(self.user),))
        self.conn.execute("UPDATE settings SET send_sandbox = true, sandbox_addresses = %s WHERE id = 1",
                          (list(addresses),))

    def test_with_the_sandbox_on_a_click_reaches_only_its_addresses(self):
        self.sandbox(self.emails[0].upper())
        out = self.run_send(self.synced)
        self.assertEqual((out["emails"], out["delivery"]["sent"]), (1, 1))
        self.assertEqual(self.cc.calls.count("find_contact"), 1)    # the other was never looked up
        sent = self.conn.execute("SELECT recipient_email FROM sent_emails WHERE batch_id = %s::uuid",
                                 (out["batch_id"],)).fetchall()
        self.assertEqual([r["recipient_email"] for r in sent], [self.emails[0]])

    def test_with_the_sandbox_on_and_empty_a_click_sends_nothing(self):
        self.sandbox()
        out = self.run_send(self.synced)
        self.assertEqual((out["emails"], out["batch_id"]), (0, None))
        self.assertEqual(self.cc.calls, [])

    def test_a_sandbox_switched_on_after_queueing_fails_the_email_before_any_call(self):
        self.queue()
        self.sandbox(self.emails[1])
        self.assertEqual(self.deliver(0), "failed")
        self.assertEqual(self.cc.calls, [])
        self.assertEqual(self.email(0)["error_detail"], "outside the send sandbox at send time")
        self.assertEqual(self.statuses(0), {"failed"})

    def campaigns_for(self, batch_id):
        return self.conn.execute(
            "SELECT campaign_id, name, created_by FROM drip_campaigns "
            "WHERE first_batch_id = %s::uuid", (batch_id,)).fetchall()

    def test_a_send_with_a_campaign_makes_the_campaign_for_its_batch(self):
        out = self.run_send(self.synced, campaign=self.CAMPAIGN)
        made = self.campaigns_for(out["batch_id"])
        self.assertEqual([(c["campaign_id"], c["name"], c["created_by"]) for c in made],
                         [(out["campaign_id"], "test-run-send", self.user)])
        steps = self.conn.execute("SELECT step_no, gap_days FROM drip_steps WHERE campaign_id = %s "
                                  "ORDER BY step_no", (out["campaign_id"],)).fetchall()
        self.assertEqual([(s["step_no"], s["gap_days"]) for s in steps], [(1, 7), (2, 14)])
        recipients = {r["recipient_email"] for r in self.conn.execute(
            "SELECT recipient_email FROM drip_recipients WHERE campaign_id = %s",
            (out["campaign_id"],)).fetchall()}
        self.assertEqual(recipients, set(self.emails))

    def test_a_send_without_a_campaign_makes_none(self):
        before = self.conn.execute("SELECT count(*) AS n FROM drip_campaigns").fetchone()["n"]
        out = self.run_send(self.synced)
        self.assertNotIn("campaign_id", out)
        self.assertEqual(self.conn.execute("SELECT count(*) AS n FROM drip_campaigns")
                         .fetchone()["n"], before)

    def test_the_campaign_is_made_after_the_queue_and_committed_before_anything_is_delivered(self):
        events = []
        real = deliver.dripstart.create_campaign

        def create(*a, **k):
            events.append("create")
            return real(*a, **k)

        with mock.patch.object(deliver.dripstart, "create_campaign", side_effect=create), \
                mock.patch.object(NoCommit, "commit", lambda s: events.append("commit")), \
                mock.patch.object(deliver, "deliver_batch",
                                  side_effect=lambda *a, **k: events.append("deliver") or {}):
            self.run_send(self.synced, campaign=self.CAMPAIGN)
        self.assertEqual(events[events.index("create"):], ["create", "commit", "deliver"])

    def test_the_campaign_gets_the_user_the_batch_and_the_plan(self):
        with mock.patch.object(deliver.dripstart, "create_campaign", return_value=42) as create:
            out = self.run_send(self.synced, campaign=self.CAMPAIGN)
        kw = create.call_args.kwargs
        self.assertEqual((kw["user_id"], kw["batch_id"], kw["name"], kw["steps"]),
                         (self.user, out["batch_id"], "test-run-send", self.CAMPAIGN["steps"]))
        self.assertEqual(out["campaign_id"], 42)

    def test_a_campaign_that_cannot_be_made_stops_the_send_before_the_commit(self):
        events = []
        with mock.patch.object(deliver.dripstart, "create_campaign",
                               side_effect=lambda *a, **k: events.append("create") or 1 / 0), \
                mock.patch.object(NoCommit, "commit", lambda s: events.append("commit")), \
                mock.patch.object(deliver, "deliver_batch",
                                  side_effect=lambda *a, **k: events.append("deliver") or {}):
            with self.assertRaises(ZeroDivisionError):
                self.run_send(self.synced, campaign=self.CAMPAIGN)
        self.assertEqual(events[events.index("create"):], ["create"])
        self.assertNotIn("schedule", self.cc.calls)

    def test_nothing_queued_makes_no_campaign(self):
        with self.patched(), mock.patch.object(deliver.dripstart, "create_campaign") as create:
            out = deliver.run_send(
                user_id=self.user, storm_days=[DAY], email_settings=self.settings, sender=SENDER,
                allowed_emails=["nobody@example.invalid"], now=NOW, sync=self.synced,
                cc=self.cc, campaign=self.CAMPAIGN)
        self.assertIsNone(out["batch_id"])
        create.assert_not_called()
        self.assertNotIn("campaign_id", out)

    def test_lookup_contacts_maps_each_address(self):
        self.cc.contacts[self.emails[0]] = {"contact_id": "c-1", "permission": "implicit"}
        got = deliver.lookup_contacts(self.emails, cc=self.cc)
        self.assertEqual(got, {self.emails[0]: {"contact_id": "c-1", "permission": "implicit"},
                               self.emails[1]: None})

    # ---- resuming a batch that was left partly queued (item 180, 5d) ----

    def resume(self, sync=None, now=None, **kw):
        def ok(*, triggered_by):
            return {"run_id": self.run_id}
        with self.patched():
            return deliver.run_resume(user_id=self.user, batch_id=self.batch_id, sender=SENDER,
                                      sync=sync or ok, cc=self.cc, now=now, **kw)

    def age(self, days):
        """A `now` that is `days` after the batch was queued (its oldest email)."""
        oldest = self.conn.execute("SELECT min(created_at) AS t FROM sent_emails "
                                   "WHERE batch_id = %s", (self.batch_id,)).fetchone()["t"]
        return oldest + timedelta(days=days)

    def test_a_resume_syncs_first_then_delivers_what_is_still_queued(self):
        self.queue()
        first = self.batch(max_emails=1)
        self.assertEqual((first["sent"], first["remaining"]), (1, 1))
        calls_before = len(self.cc.calls)
        seen = []

        def sync(*, triggered_by):
            seen.append((triggered_by, len(self.cc.calls)))
            return {"run_id": self.run_id}

        counts = self.resume(sync=sync, now=self.age(1))
        self.assertEqual(seen, [(self.user, calls_before)])      # synced, before any new call
        self.assertEqual(counts["sent"], 1)
        self.assertEqual(self.cc.calls.count("schedule"), 2)      # each email exactly once
        self.assertEqual(self.statuses(1), {"sent"})

    def test_a_resume_whose_sync_fails_sends_nothing(self):
        self.queue()

        def broken(*, triggered_by):
            raise RuntimeError("sync failed")

        with self.assertRaises(RuntimeError):
            self.resume(sync=broken, now=self.age(1))
        self.assertEqual(self.cc.calls, [])
        self.assertEqual(self.statuses(0), {"queued"})

    def test_a_batch_past_the_window_is_refused_before_anything_is_called(self):
        self.queue()
        sync = mock.Mock()
        with self.assertRaises(deliver.BatchTooOld):
            self.resume(sync=sync, now=self.age(deliver.RESUME_MAX_DAYS + 1))
        sync.assert_not_called()
        self.assertEqual(self.cc.calls, [])
        self.assertEqual(self.statuses(0), {"queued"})

    def test_a_batch_exactly_at_the_window_is_still_resumed(self):
        self.queue()
        counts = self.resume(now=self.age(deliver.RESUME_MAX_DAYS))
        self.assertEqual(counts["sent"], 2)

    def test_a_batch_with_nothing_queued_is_refused(self):
        self.queue()
        self.batch()
        self.cc.calls.clear()
        sync = mock.Mock()
        with self.assertRaises(deliver.NothingToResume):
            self.resume(sync=sync, now=self.age(1))
        sync.assert_not_called()
        self.assertEqual(self.cc.calls, [])

    def test_an_unknown_batch_has_nothing_to_resume(self):
        with self.patched():
            with self.assertRaises(deliver.NothingToResume):
                deliver.check_resumable(uuid.uuid4(), now=NOW)

    def test_a_parked_email_is_never_resumed(self):
        self.queue()
        self.cc.hooks["wait_until_done"] = ApiError("did not reach DONE in time")
        self.assertEqual(self.deliver(0), "needs_review")
        del self.cc.hooks["wait_until_done"]
        self.cc.calls.clear()
        counts = self.resume(now=self.age(1))
        self.assertEqual(counts["sent"], 1)                       # only the other email
        self.assertEqual(self.cc.calls.count("schedule"), 1)
        self.assertEqual(self.statuses(0), {"queued"})            # still parked, untouched
        self.assertEqual(self.statuses(1), {"sent"})

    def test_a_crashed_email_is_resumed_without_a_second_campaign(self):
        self.queue()
        self.cc.hooks["update_campaign"] = Crash()
        with self.assertRaises(Crash):
            self.deliver(0)
        del self.cc.hooks["update_campaign"]
        self.cc.calls.clear()
        counts = self.resume(now=self.age(1))
        self.assertEqual(counts["sent"], 2)
        self.assertNotIn("create_campaign", self.cc.calls[:self.cc.calls.index("schedule")])


    # ---- discard (item 199): only emails nothing was ever recorded for ----

    def discard(self, now=NOW):
        with self.patched():
            return deliver.discard_queued(self.batch_id, user_id=self.user, now=now)

    def untouched(self):
        with self.patched():
            return deliver.count_untouched(self.batch_id)

    def eligible(self):
        found = sendlist.build_send_list(self.conn, [DAY], now=NOW)["realtors"]
        return {r["email"] for r in found}

    def test_a_discard_fails_the_untouched_emails_with_a_reason(self):
        self.queue()
        self.assertEqual(self.untouched(), 2)
        self.assertEqual(self.discard(), 2)
        for i in (0, 1):
            self.assertEqual(self.statuses(i), {"failed"})
            for log in self.log_status(i):
                self.assertIn("Discarded by user", log["error_detail"])
            self.assertIn("2026-09-30", self.email(i)["error_detail"])
        self.assertEqual(self.untouched(), 0)

    def test_a_discard_makes_the_matches_eligible_for_a_new_send(self):
        self.queue()
        self.assertFalse(set(self.emails) & self.eligible())
        self.discard()
        self.assertTrue(set(self.emails) <= self.eligible())

    def test_a_discard_calls_nothing_and_a_second_one_discards_nothing(self):
        self.queue()
        self.discard()
        self.assertEqual(self.discard(), 0)
        self.assertEqual(self.cc.calls, [])

    def test_a_discarded_batch_has_nothing_to_resume(self):
        self.queue()
        self.discard()
        with self.assertRaises(deliver.NothingToResume):
            self.resume(now=self.age(1))

    def test_a_discard_leaves_a_sent_email_alone(self):
        self.queue()
        self.deliver(0)
        self.assertEqual(self.discard(), 1)
        self.assertEqual(self.statuses(0), {"sent"})
        self.assertEqual(self.statuses(1), {"failed"})

    def test_a_discard_leaves_a_parked_email_alone(self):
        self.queue()
        self.cc.hooks["wait_until_done"] = ApiError("did not reach DONE in time")
        self.assertEqual(self.deliver(0), "needs_review")
        self.assertEqual(self.discard(), 1)
        self.assertEqual(self.statuses(0), {"queued"})            # still counted as emailed
        self.assertEqual(self.statuses(1), {"failed"})

    def test_a_discard_leaves_an_in_progress_email_alone(self):
        # A crash after the list was made: the schedule call may or may not have happened.
        # Marking it failed could email the agent twice, so only a resume may decide.
        self.queue()
        self.cc.hooks["update_campaign"] = Crash("killed")
        with self.assertRaises(Crash):
            self.deliver(0)
        self.assertEqual(self.untouched(), 1)
        self.assertEqual(self.discard(), 1)
        self.assertEqual(self.statuses(0), {"queued"})
        self.assertIsNone(self.email(0)["error_detail"])
        self.assertEqual(self.statuses(1), {"failed"})

    def test_a_discard_of_an_unknown_batch_discards_nothing(self):
        with self.patched():
            self.assertEqual(
                deliver.discard_queued(uuid.uuid4(), user_id=self.user, now=NOW), 0)

    def test_a_batch_being_delivered_elsewhere_is_not_discarded(self):
        self.queue()
        other = psycopg.connect()
        self.addCleanup(other.close)
        other.execute("SELECT pg_advisory_lock(hashtext(%s))", (f"deliver:{self.batch_id}",))
        with self.assertRaises(deliver.BatchBusy):
            self.discard()
        self.assertEqual(self.statuses(0), {"queued"})
        self.assertEqual(self.statuses(1), {"queued"})

    def protected_by(self, **trace):
        """Set one trace in Constant Contact on the first email.  A real crash sets several
        at once, which would hide a condition that was dropped, so each is tried alone."""
        self.queue()
        (column, value), = trace.items()
        self.conn.execute(f"UPDATE sent_emails SET {column} = %s WHERE email_id = %s",
                          (value, self.email_ids[0]))
        self.assertEqual(self.untouched(), 1)
        self.assertEqual(self.discard(), 1)
        self.assertEqual(self.statuses(0), {"queued"})
        self.assertEqual(self.statuses(1), {"failed"})

    # scheduled_at and list_deleted_at can't be tried alone: sql/037 requires an activity id
    # and a list id before either can be set, so those two are always covered by these.
    def test_a_list_alone_protects_an_email(self):
        self.protected_by(cc_list_id="L1")

    def test_a_campaign_alone_protects_an_email(self):
        self.protected_by(cc_campaign_id="camp1")

    def test_an_activity_alone_protects_an_email(self):
        self.protected_by(cc_activity_id="act1")

    def test_an_error_alone_protects_an_email(self):
        self.protected_by(error_detail="something went wrong")

    def test_an_email_with_no_queued_row_is_not_touched(self):
        self.queue()
        self.conn.execute("UPDATE send_log SET send_status = 'failed' WHERE email_id = %s",
                          (self.email_ids[0],))
        self.assertEqual(self.untouched(), 1)
        self.assertEqual(self.discard(), 1)
        self.assertIsNone(self.email(0)["error_detail"])

    # ---- the key_emailed flag in the real SQL (item 55) ----

    HALLAM_WINNER, HALLAM_TWIN = "andwgmz01@gmail.com", "edersoto1@yahoo.com"

    def emails_on_list(self):
        found = sendlist.build_send_list(self.conn, [DAY], now=NOW)
        return {r["email"] for r in found["realtors"]}, found

    def queue_hallam_winner(self):
        before, _ = self.emails_on_list()
        if self.HALLAM_WINNER not in before or self.HALLAM_TWIN in before:
            self.skipTest("the 1104 Hallam Ave pair is not in this database as expected")
        out = send.queue_batch(
            self.conn, user_id=self.user, storm_days=[DAY], email_settings=self.settings,
            now=NOW, sync_run_id=self.run_id, allowed_emails={self.HALLAM_WINNER},
            contacts={self.HALLAM_WINNER: None})
        self.batch_id = out["batch_id"]
        return before

    def test_a_house_emailed_through_one_listing_is_not_emailed_through_its_twin(self):
        before = self.queue_hallam_winner()
        after, found = self.emails_on_list()
        self.assertEqual(after, before - {self.HALLAM_WINNER})       # nobody else lost
        self.assertGreaterEqual(found["excluded"]["duplicate_address"]["realtors"], 1)

    def test_a_failed_send_does_not_cover_its_house(self):
        before = self.queue_hallam_winner()
        self.conn.execute("UPDATE send_log SET send_status = 'failed' "
                          "WHERE email_id IN (SELECT email_id FROM sent_emails "
                          "                   WHERE batch_id = %s)", (self.batch_id,))
        after, _ = self.emails_on_list()
        self.assertEqual(after, before)

    # ---- the daily call budget (item 191) ----

    def test_a_spent_budget_stops_the_batch_before_any_call(self):
        self.queue()
        self.exhausted.return_value = True
        counts = self.batch()
        self.assertTrue(counts["budget_stop"])
        self.assertEqual((counts["sent"], counts["remaining"]), (0, 2))
        self.assertEqual(self.cc.calls, [])
        self.assertEqual(self.statuses(0), {"queued"})
        self.assertEqual(self.statuses(1), {"queued"})

    def test_a_budget_that_runs_out_midway_leaves_the_rest_queued(self):
        self.queue()
        self.exhausted.side_effect = [False, True]
        counts = self.batch()
        self.assertTrue(counts["budget_stop"])
        self.assertEqual((counts["sent"], counts["remaining"]), (1, 1))
        self.assertEqual(self.statuses(0), {"sent"})
        self.assertEqual(self.statuses(1), {"queued"})

    def test_a_batch_with_budget_left_is_not_stopped(self):
        self.queue()
        counts = self.batch()
        self.assertFalse(counts["budget_stop"])
        self.assertEqual(counts["sent"], 2)

    def test_the_email_cap_is_reported_before_the_budget(self):
        self.queue()
        self.exhausted.return_value = True
        counts = self.batch(max_emails=0)
        self.assertFalse(counts["budget_stop"])
        self.assertEqual(counts["remaining"], 2)
        self.exhausted.assert_not_called()

    def test_what_a_spent_budget_left_queued_can_be_resumed_later(self):
        self.queue()
        self.exhausted.return_value = True
        self.batch()
        self.exhausted.return_value = False
        counts = self.resume(now=self.age(1))
        self.assertEqual(counts["sent"], 2)


@unittest.skipIf(MISSING, f"missing dependency: {MISSING}")
class WorstCodeTest(unittest.TestCase):
    def rec(self, code, address="a@example.com"):
        return {"email_address": address, "bounce_code": code}

    def test_nothing_to_record(self):
        self.assertIsNone(statuses.worst_code([], "a@example.com"))

    def test_only_vacation_replies_is_nothing(self):
        self.assertIsNone(statuses.worst_code([self.rec("V")], "a@example.com"))

    def test_a_hard_code_wins_over_a_soft_one_in_any_order(self):
        for records in ([self.rec("F"), self.rec("S")], [self.rec("S"), self.rec("F")]):
            self.assertEqual(statuses.worst_code(records, "a@example.com"), "S")

    def test_the_address_match_ignores_case_and_spaces(self):
        self.assertEqual(statuses.worst_code([self.rec("D", " A@Example.COM ")],
                                             "a@example.com"), "D")

    def test_other_addresses_are_ignored(self):
        self.assertIsNone(statuses.worst_code([self.rec("B", "b@example.com")], "a@example.com"))

    def test_an_unknown_or_missing_code_counts_as_other(self):
        self.assertEqual(statuses.worst_code([self.rec("Q")], "a@example.com"), "X")
        self.assertEqual(statuses.worst_code([self.rec(None)], "a@example.com"), "X")


if __name__ == "__main__":
    unittest.main()
