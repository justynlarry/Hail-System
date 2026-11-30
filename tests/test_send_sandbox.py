"""Tests for the send sandbox (item 317):  hailsys/email/sandbox.py, the trigger sent_emails_sandbox
(sql/072), the admin page's sandbox form and the notice on the send pages.

    docker compose --profile test run --rm -T test python -m unittest tests.test_send_sandbox

The parsing tests need nothing.  The database tests run in a transaction that is always rolled back.  The
page tests replace sandbox.save, so no test changes the real switch.  The engine's side (run_send narrows
the list, deliver.py looks again) is tested with the rest of the engine in tests/test_send_deliver.py.

What they pin:  the typed list is split, lowercased, kept once and checked, at most MAX_ADDRESSES;  the
sandbox narrows an address list and leaves it alone when off;  while on, the database refuses a sent_emails
row for any address not listed, in any case, and refuses everyone when the list is empty;  off, it refuses
none;  a change is logged to settings_history;  the form is admin only and a missing tick means off;  and
the send pages say when the sandbox is on.
"""

import contextlib
import os
import unittest
import uuid
from datetime import datetime, timezone
from unittest import mock

MISSING = None
try:
    from hailsys.email import sandbox
except ImportError as exc:      # the module is skipped rather than failing to import (item 273)
    MISSING = exc.name


@unittest.skipIf(MISSING, f"missing dependency: {MISSING}")
class ParseAndNarrowTest(unittest.TestCase):
    def test_the_list_is_split_lowercased_kept_once_and_in_order(self):
        self.assertEqual(sandbox.parse_addresses(" B@Example.test\na@example.test, b@example.test; c@example.test "),
                         ["b@example.test", "a@example.test", "c@example.test"])

    def test_an_empty_list_is_allowed(self):
        for text in ("", "  \n ", None):
            with self.subTest(text=text):
                self.assertEqual(sandbox.parse_addresses(text), [])

    def test_a_piece_that_is_not_an_address_is_refused(self):
        for text in ("a@example.test nobody", "a@localhost", "a@example.testb@example.test"):
            with self.subTest(text=text), self.assertRaises(sandbox.SandboxError):
                sandbox.parse_addresses(text)

    def test_more_than_the_limit_is_refused(self):
        many = " ".join(f"a{n}@example.test" for n in range(sandbox.MAX_ADDRESSES))
        self.assertEqual(len(sandbox.parse_addresses(many)), sandbox.MAX_ADDRESSES)
        with self.assertRaises(sandbox.SandboxError):
            sandbox.parse_addresses(many + " extra@example.test")

    def test_narrow(self):
        self.assertEqual(sandbox.narrow(None, None), None)
        self.assertEqual(sandbox.narrow({"a"}, None), {"a"})
        self.assertEqual(sandbox.narrow(None, {"a", "b"}), {"a", "b"})
        self.assertEqual(sandbox.narrow({"a", "c"}, {"a", "b"}), {"a"})
        self.assertEqual(sandbox.narrow({"c"}, set()), set())


@unittest.skipIf(MISSING, f"missing dependency: {MISSING}")
@unittest.skipUnless(os.environ.get("PGHOST"), "no database (PGHOST unset)")
class DatabaseSandboxTest(unittest.TestCase):
    """The trigger on sent_emails:  the rule that holds whatever the code above it does."""

    def setUp(self):
        import psycopg
        from psycopg.rows import dict_row
        from tests.permission_fixtures import permit
        self.psycopg = psycopg
        self.conn = psycopg.connect(row_factory=dict_row)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.rollback)
        self.user = self.conn.execute("SELECT emp_id FROM users WHERE role = 'system'").fetchone()["emp_id"]
        found = self.conn.execute(
            "SELECT (SELECT realtor_id FROM realtors ORDER BY realtor_id LIMIT 1) AS realtor, "
            "(SELECT max(template_id) FROM email_templates) AS template, "
            "(SELECT max(run_id) FROM cc_sync_runs) AS sync").fetchone()
        if None in found.values():
            self.skipTest("the database has no realtor, template or sync run to build on")
        self.found = found
        tag = uuid.uuid4().hex[:8]
        self.inside, self.outside = f"in-{tag}@example.test", f"out-{tag}@example.test"
        permit(self.conn, self.inside, self.outside)        # permission is not what is tested here

    def set(self, on, *addresses):
        sandbox.save(self.conn, self.user, on=on, addresses=addresses)

    def insert(self, email):
        self.conn.execute(
            "INSERT INTO sent_emails (batch_id, realtor_id, recipient_email, template_id, sync_run_id, "
            "permission_asserted, created_by, subject, html_body) "
            "VALUES (gen_random_uuid(), %s, %s, %s, %s, 'none', %s, 's', '<p>b</p>')",
            (self.found["realtor"], email, self.found["template"], self.found["sync"], self.user))

    def test_while_on_an_address_not_listed_is_refused(self):
        self.set(True, self.inside)
        with self.assertRaises(self.psycopg.errors.CheckViolation) as caught:
            self.insert(self.outside)
        self.assertIn("send sandbox is on", str(caught.exception))

    def test_while_on_a_listed_address_is_accepted_in_any_case(self):
        self.set(True, self.inside)
        self.insert("  " + self.inside.upper() + " ")

    def test_while_on_with_no_addresses_everyone_is_refused(self):
        self.set(True)
        with self.assertRaises(self.psycopg.errors.CheckViolation):
            self.insert(self.inside)

    def test_while_off_nobody_is_refused_by_the_sandbox(self):
        self.set(False, self.inside)
        self.insert(self.outside)

    def test_the_state_and_outside_read_the_switch(self):
        self.set(True, self.inside.upper())
        self.assertEqual(sandbox.state(self.conn), {"on": True, "addresses": [self.inside]})
        self.assertEqual(sandbox.allowed(self.conn), {self.inside})
        self.assertEqual((sandbox.outside(self.conn, self.inside), sandbox.outside(self.conn, self.outside)),
                         (False, True))
        self.set(False, self.inside)
        self.assertIsNone(sandbox.allowed(self.conn))
        self.assertFalse(sandbox.outside(self.conn, self.outside))

    def test_a_change_is_logged_to_settings_history(self):
        self.set(True, self.inside)
        row = self.conn.execute("SELECT changed_by, send_sandbox, sandbox_addresses FROM settings_history "
                                "ORDER BY history_id DESC LIMIT 1").fetchone()
        self.assertEqual((row["changed_by"], row["send_sandbox"], row["sandbox_addresses"]),
                         (self.user, True, [self.inside]))

    def test_a_null_address_is_refused(self):
        self.conn.execute("SELECT set_config('app.current_emp_id', %s, true)", (str(self.user),))
        with self.assertRaises(self.psycopg.errors.CheckViolation):
            self.conn.execute("UPDATE settings SET sandbox_addresses = ARRAY[NULL]::text[] WHERE id = 1")


@unittest.skipIf(MISSING, f"missing dependency: {MISSING}")
@unittest.skipUnless(os.environ.get("PGHOST"), "no database (PGHOST unset)")
class SandboxPagesTest(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg.rows import dict_row
        from hailsys.web import admin as admin_web, create_app
        with mock.patch("hailsys.web.jobs.sweep_stale_pulls"):
            self.app = create_app()
        self.app.config["WTF_CSRF_ENABLED"] = False
        with psycopg.connect(row_factory=dict_row) as conn:
            self.users = {}
            for r in conn.execute("SELECT emp_id, role FROM users WHERE is_active "
                                  "AND role IN ('admin', 'sender', 'viewer') ORDER BY emp_id"):
                self.users.setdefault(r["role"], r["emp_id"])
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.save = stack.enter_context(mock.patch.object(admin_web.sandbox, "save"))

    def client_as(self, role="admin"):
        if role not in self.users:
            self.skipTest(f"no active {role} user in this database")
        client = self.app.test_client()
        with client.session_transaction() as s:
            s.update(emp_id=self.users[role], role=role, user_name="test",
                     issued_at=datetime.now(timezone.utc).isoformat())
        return client

    def post(self, role="admin", **data):
        return self.client_as(role).post("/admin/sandbox", data=data, follow_redirects=True)

    def test_the_email_tab_has_the_sandbox_form(self):
        html = self.client_as().get("/admin/").get_data(as_text=True)
        self.assertIn('id="sandbox"', html)
        self.assertIn('action="/admin/sandbox"', html)

    def test_a_save_passes_the_switch_the_list_and_who(self):
        html = self.post(on="1", addresses="A@Example.test\nb@example.test").get_data(as_text=True)
        self.save.assert_called_once()
        args, kw = self.save.call_args
        self.assertEqual((args[1], kw), (self.users["admin"],
                                         {"on": True, "addresses": ["a@example.test", "b@example.test"]}))
        self.assertIn("sends reach only 2 addresses", html)

    def test_a_missing_tick_means_off_and_says_sends_are_open(self):
        html = self.post(addresses="a@example.test").get_data(as_text=True)
        self.assertEqual(self.save.call_args.kwargs["on"], False)
        self.assertIn("Send sandbox off", html)

    def test_a_bad_address_is_refused_and_nothing_is_saved(self):
        html = self.post(on="1", addresses="a@example.test nobody").get_data(as_text=True)
        self.assertIn("nobody is not an email address.", html)
        self.save.assert_not_called()

    def test_only_an_admin_may_change_it(self):
        for role in ("sender", "viewer"):
            if role in self.users:
                with self.subTest(role=role):
                    resp = self.client_as(role).post("/admin/sandbox", data={"addresses": ""})
                    self.assertEqual(resp.status_code, 403)
        self.save.assert_not_called()

    def test_the_send_page_says_when_the_sandbox_is_on(self):
        from hailsys.web import auth
        real = auth.fetch_settings

        def with_sandbox(on, addresses):
            def fetch(conn):
                return dict(real(conn), send_sandbox=on, sandbox_addresses=addresses)
            return mock.patch.object(auth, "fetch_settings", fetch)

        with with_sandbox(True, ["me+t8@example.test"]):
            html = self.client_as().get("/send/").get_data(as_text=True)
        self.assertIn("Send sandbox on.", html)
        self.assertIn("me+t8@example.test", html)
        with with_sandbox(True, []):
            self.assertIn("nothing will be sent", self.client_as().get("/send/").get_data(as_text=True))
        with with_sandbox(False, []):
            self.assertNotIn("Send sandbox on.", self.client_as().get("/send/").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
