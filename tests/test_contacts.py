"""Tests for RBI's contact database upload (item 83):  hailsys/queries/emailaddr.py (the shared address
splitter, item 316) and hailsys/queries/contactimport.py.

    docker compose --profile test run --rm -T test python -m unittest tests.test_contacts

The parser tests need nothing.  The staging tests (slice 3) run in a transaction that is always rolled back,
as hail_app.  The admin page tests (slice 4) replace the staging and commit functions, so no test writes
to the real tables.

What they pin:  a cell is split only when it is nothing but whole addresses, and a run-together or truncated
address is left whole for a person to fix;  the file must carry Id, Email and Type and no repeated heading;
every split row carries the record's other columns;  RBI's own domain, a non-address, a blank and a repeat are
kept and marked rejected, with RBI's address not stored;  a record with no Id or the wrong number of columns is
refused;  a warning typed into a name or the notes is flagged and nothing else is;  Priority Account becomes a
boolean.  Staged:  one upload makes a contact batch and a service_client permission batch;  the preview counts
new and already-held Ids, the types, the flagged records and the permission half as the Permission list does;
the commit adds both or neither, once;  RBI's address is a contact with no address and no permission;  an Id
sent again takes its newest upload;  discard and the day-old sweep remove both batches, never an added one.
The Contacts tab:  counts by type and the last upload come from the newest upload of each record;  a search
matches address, name or company in any case, takes `%` and `_` literally, refuses fewer than 3 characters,
and shows each address's permission and do-not-contact state;  the pages are admin only.
"""

import csv
import io
import os
import unittest
import contextlib
import uuid
from datetime import date, datetime, timedelta, timezone
from unittest import mock

MISSING = None
try:
    from hailsys.queries import contactimport, emailaddr
except ImportError as exc:      # the module is skipped rather than failing to import (item 273)
    MISSING = exc.name


HEADER = ["Id", "File As Name", "Full Name", "First Name", "Last Name", "First Name 2", "Last Name 2",
          "Organization", "Type", "Email", "Account Mgr", "Priority Account", "Notes"]


def record(id="1", email="a@example.test", type="Customer", first="Pat", last="Jones", full=None,
           organization="", account_mgr="", priority="FALSE", notes=""):
    """One line of the in-house export, as a list in HEADER's order."""
    full = full if full is not None else f"{first} {last}".strip()
    return [id, f"{last}, {first}", full, first, last, "", "", organization, type, email, account_mgr,
            priority, notes]


def export(*records, header=HEADER, bom=True):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")     # the in-house export's line ending
    writer.writerow(header)
    writer.writerows(records)
    return (("﻿" if bom else "") + out.getvalue()).encode("utf-8")


@unittest.skipIf(MISSING, f"missing dependency: {MISSING}")
class SplitAddressesTest(unittest.TestCase):
    def test_a_blank_cell_has_no_addresses(self):
        for cell in ("", "   ", None):
            with self.subTest(cell=cell):
                self.assertEqual(emailaddr.split_addresses(cell), [])

    def test_one_address_is_returned_stripped(self):
        self.assertEqual(emailaddr.split_addresses("  a@example.test "), ["a@example.test"])

    def test_a_cell_of_whole_addresses_is_split_on_any_separator(self):
        for cell in ("a@x.test; b@y.test", "a@x.test,b@y.test", "a@x.test & b@y.test", "a@x.test b@y.test",
                     "a@x.test;  b@y.test"):
            with self.subTest(cell=cell):
                self.assertEqual(emailaddr.split_addresses(cell), ["a@x.test", "b@y.test"])

    def test_three_and_four_addresses(self):
        self.assertEqual(emailaddr.split_addresses("a@x.test; b@y.test; c@z.test"),
                         ["a@x.test", "b@y.test", "c@z.test"])
        self.assertEqual(len(emailaddr.split_addresses("a@x.test;b@x.test;c@x.test;d@x.test")), 4)

    def test_a_trailing_separator_is_dropped(self):
        self.assertEqual(emailaddr.split_addresses("a@x.test;"), ["a@x.test"])

    def test_a_name_in_angle_brackets_is_reduced_to_the_address(self):
        self.assertEqual(emailaddr.split_addresses("Pat Jones <a@x.test>"), ["a@x.test"])
        self.assertEqual(emailaddr.split_addresses("Pat<a@x.test>"), ["a@x.test"])

    def test_a_run_together_or_truncated_address_leaves_the_cell_whole(self):
        # Guessing where one address ends could make a believable wrong one:  a person fixes these.
        for cell in ("a@x.comb@y.com", "a@x.test; b@y", "a@x.test b@y,com", "a@x.test; b@word word.com",
                     "name@xx@domain.com", "a@x.com b@y.com (Pat)"):
            with self.subTest(cell=cell):
                self.assertEqual(emailaddr.split_addresses(cell), [cell])

    def test_a_single_non_address_is_returned_for_the_caller_to_reject(self):
        self.assertEqual(emailaddr.split_addresses("nobody"), ["nobody"])

    def test_the_address_test_is_the_one_the_other_uploads_use(self):
        self.assertTrue(emailaddr.ADDRESS.fullmatch("a.b+c@sub.example.test"))
        for bad in ("a@b", "a b@c.test", "a@b@c.test", "<a@b.test>"):
            with self.subTest(bad=bad):
                self.assertIsNone(emailaddr.ADDRESS.fullmatch(bad))


@unittest.skipIf(MISSING, f"missing dependency: {MISSING}")
class ParseHeadingsTest(unittest.TestCase):
    def test_the_export_as_it_comes_is_read(self):
        rows, err = contactimport.parse_upload(export(record()))
        self.assertIsNone(err)
        self.assertEqual(len(rows), 1)

    def test_a_byte_order_mark_is_optional(self):
        rows, err = contactimport.parse_upload(export(record(), bom=False))
        self.assertEqual((len(rows), err), (1, None))

    def test_a_non_utf8_file_is_refused(self):
        rows, err = contactimport.parse_upload(b"\xff\xfe\x00bad")
        self.assertEqual(rows, [])
        self.assertIn("UTF-8", err)

    def test_id_email_and_type_are_required(self):
        for drop in ("Id", "Email", "Type"):
            with self.subTest(drop=drop):
                header = [h for h in HEADER if h != drop]
                rows, err = contactimport.parse_upload(export(header=header))
                self.assertEqual(rows, [])
                self.assertIn("Missing column", err)
                self.assertIn(drop, err)

    def test_a_damaged_first_heading_is_refused_not_guessed(self):
        # A spreadsheet that mangles the byte order mark leaves "???Id" (seen 2026-11-30).
        rows, err = contactimport.parse_upload(export(header=["???Id"] + HEADER[1:], bom=False))
        self.assertEqual(rows, [])
        self.assertIn("Id", err)

    def test_headings_match_in_any_case_and_spacing(self):
        header = [" id ", "FILE AS NAME", "full  name", "first name", "last name", "first name 2",
                  "last name 2", "organization", "TYPE", "email", "account mgr", "priority account", "notes"]
        rows, err = contactimport.parse_upload(export(record(), header=header))
        self.assertIsNone(err)
        self.assertEqual(rows[0]["source_id"], "1")
        self.assertEqual(rows[0]["full_name"], "Pat Jones")

    def test_a_repeated_heading_is_refused(self):
        rows, err = contactimport.parse_upload(export(header=HEADER + ["Email"]))
        self.assertEqual(rows, [])
        self.assertIn("more than once", err)

    def test_the_email_part_column_of_a_split_file_is_ignored(self):
        rows, err = contactimport.parse_upload(export(record() + ["2 of 2"], header=HEADER + ["Email Part"]))
        self.assertIsNone(err)
        self.assertEqual((rows[0]["part_no"], rows[0]["part_count"]), (1, 1))

    def test_optional_columns_may_be_missing(self):
        header = ["Id", "Type", "Email"]
        rows, err = contactimport.parse_upload(export(["7", "Customer", "a@example.test"], header=header))
        self.assertIsNone(err)
        self.assertEqual(rows[0]["source_id"], "7")
        self.assertIsNone(rows[0]["full_name"])
        self.assertIsNone(rows[0]["priority_account"])


@unittest.skipIf(MISSING, f"missing dependency: {MISSING}")
class ParseRowsTest(unittest.TestCase):
    def parse(self, *records):
        rows, err = contactimport.parse_upload(export(*records))
        self.assertIsNone(err)
        return rows

    def test_the_record_columns_are_staged(self):
        row = self.parse(record(id="1441151", type="Real Estate Agent", organization="Remax",
                                account_mgr="RBI - Office", priority="TRUE", notes="Golf buddy"))[0]
        self.assertEqual(row["line_no"], 2)
        self.assertEqual(row["source_id"], "1441151")
        self.assertEqual(row["file_as_name"], "Jones, Pat")
        self.assertEqual((row["first_name"], row["last_name"]), ("Pat", "Jones"))
        self.assertEqual(row["organization"], "Remax")
        self.assertEqual(row["contact_type"], "Real Estate Agent")
        self.assertEqual(row["account_mgr"], "RBI - Office")
        self.assertIs(row["priority_account"], True)
        self.assertEqual(row["notes"], "Golf buddy")
        self.assertEqual(row["email_raw"], "a@example.test")
        self.assertIsNone(row["rejected"])
        self.assertIsNone(row["flagged"])

    def test_blank_columns_are_none_not_empty_strings(self):
        row = self.parse(record(organization="  ", account_mgr="", notes=""))[0]
        self.assertIsNone(row["organization"])
        self.assertIsNone(row["account_mgr"])
        self.assertIsNone(row["notes"])

    def test_priority_account_is_a_boolean_or_none(self):
        rows = self.parse(record(id="1", email="a@x.test", priority="TRUE"),
                          record(id="2", email="b@x.test", priority="false"),
                          record(id="3", email="c@x.test", priority=""),
                          record(id="4", email="d@x.test", priority="maybe"))
        self.assertEqual([r["priority_account"] for r in rows], [True, False, None, None])

    def test_a_cell_of_several_addresses_becomes_one_row_each_with_the_record_copied(self):
        rows = self.parse(record(id="9", email="a@x.test; b@y.test", type="Customer", notes="LM"))
        self.assertEqual([(r["part_no"], r["part_count"], r["email_raw"]) for r in rows],
                         [(1, 2, "a@x.test"), (2, 2, "b@y.test")])
        for r in rows:
            self.assertEqual((r["line_no"], r["source_id"], r["contact_type"], r["notes"]),
                             (2, "9", "Customer", "LM"))
            self.assertIsNone(r["rejected"])

    def test_a_record_with_no_address_is_kept_and_rejected(self):
        rows = self.parse(record(email=""))
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["source_id"], rows[0]["email_raw"], rows[0]["rejected"]),
                         ("1", None, "no email address"))

    def test_a_non_address_is_kept_as_typed_and_rejected(self):
        row = self.parse(record(email="a@x.comb@y.com"))[0]
        self.assertEqual((row["email_raw"], row["rejected"]), ("a@x.comb@y.com", "not an email address"))

    def test_rbi_s_own_domain_is_rejected_and_not_stored(self):
        for email in ("office@roofbrokersinc.com", "Office@RoofBrokersInc.COM", "roofbrokersinc.com",
                      "x@mail.roofbrokersinc.com"):
            with self.subTest(email=email):
                row = self.parse(record(email=email))[0]
                self.assertEqual((row["source_id"], row["email_raw"], row["rejected"]),
                                 ("1", None, "RBI's own address"))

    def test_an_address_that_only_mentions_rbi_is_not_rbi_s(self):
        row = self.parse(record(email="roofbrokersinc@isp.test"))[0]
        self.assertIsNone(row["rejected"])

    def test_rbi_s_address_in_a_split_cell_rejects_only_that_part(self):
        rows = self.parse(record(email="pat@x.test; office@roofbrokersinc.com"))
        self.assertEqual([(r["email_raw"], r["rejected"]) for r in rows],
                         [("pat@x.test", None), (None, "RBI's own address")])

    def test_a_repeated_address_is_rejected_in_any_case_across_records_and_within_a_cell(self):
        rows = self.parse(record(id="1", email="a@x.test"),
                          record(id="2", email="A@X.test", type="Real Estate Agent"),
                          record(id="3", email="b@x.test; b@x.test"))
        self.assertEqual([(r["source_id"], r["rejected"]) for r in rows],
                         [("1", None), ("2", "already earlier in this file"),
                          ("3", None), ("3", "already earlier in this file")])

    def test_a_rejected_address_does_not_count_as_seen(self):
        rows = self.parse(record(id="1", email="office@roofbrokersinc.com"),
                          record(id="2", email="office@roofbrokersinc.com"))
        self.assertEqual([r["rejected"] for r in rows], ["RBI's own address", "RBI's own address"])

    def test_a_record_with_no_id_is_refused(self):
        row = self.parse(record(id="  "))[0]
        self.assertIsNone(row["source_id"])
        self.assertEqual(row["rejected"], "no Id")

    def test_a_line_with_the_wrong_number_of_columns_is_refused(self):
        rows = self.parse(record()[:-2], record(id="2", email="b@x.test") + ["extra"])
        for r in rows:
            self.assertIsNone(r["source_id"])
            self.assertIn("columns", r["rejected"])

    def test_line_numbers_count_from_the_heading(self):
        rows = self.parse(record(id="1", email="a@x.test"), record(id="2", email="b@x.test"))
        self.assertEqual([r["line_no"] for r in rows], [2, 3])


@unittest.skipIf(MISSING, f"missing dependency: {MISSING}")
class FlaggedTest(unittest.TestCase):
    def flagged(self, **fields):
        rows, err = contactimport.parse_upload(export(record(**fields)))
        self.assertIsNone(err)
        return rows[0]["flagged"]

    def test_warnings_typed_into_a_name_are_flagged(self):
        # The shapes found in the 2026-11-30 export.
        for full in ("Melissa DO NOT BID TO THIS LADY ANYMORE Thornton",
                     "Christopher - DO NOT CONTRACT WITH WITH THIS GUY Medina",
                     "DO NOT USEVladmeir Milstein", "Ann or John-DO NOT USE Roy", "Jake(NO MORE BIDS) Jahn"):
            with self.subTest(full=full):
                self.assertIn("name", self.flagged(full=full) or "")

    def test_a_warning_in_the_last_name_or_organization_is_flagged(self):
        self.assertIn("name", self.flagged(last="DO NOT USE Smith") or "")
        self.assertIn("name", self.flagged(organization="DNC") or "")

    def test_a_warning_in_the_notes_is_flagged(self):
        flag = self.flagged(notes="Do not send bids or do inspections for her anymore.")
        self.assertIn("notes", flag or "")
        self.assertNotIn("name", flag)

    def test_both_places_are_named(self):
        flag = self.flagged(full="DO NOT USE Pat", notes="do not call")
        self.assertIn("name", flag)
        self.assertIn("notes", flag)

    def test_ordinary_names_and_notes_are_not_flagged(self):
        for fields in ({"first": "Dont", "last": "Know"}, {"first": "Christopher"}, {"last": "Badger"},
                       {"notes": "referred to Kari by a neighbour"}, {"notes": "LM to get this"},
                       {"first": "Irene", "last": "Warning"}):
            with self.subTest(fields=fields):
                self.assertIsNone(self.flagged(**fields))

    def test_the_flag_is_on_every_row_of_a_split_record(self):
        rows, _ = contactimport.parse_upload(export(record(email="a@x.test; b@x.test", full="DO NOT USE Pat")))
        self.assertTrue(all(r["flagged"] for r in rows))


@unittest.skipIf(MISSING, f"missing dependency: {MISSING}")
@unittest.skipUnless(os.environ.get("PGHOST"), "no database (PGHOST unset)")
class StageCommitTest(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg.rows import dict_row
        self.conn = psycopg.connect(row_factory=dict_row)
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.rollback)
        self.emp = self.conn.execute("SELECT min(emp_id) AS e FROM users WHERE role = 'admin'").fetchone()["e"]
        if self.emp is None:
            self.skipTest("no admin user in this database")
        self.tag = uuid.uuid4().hex[:8]

    def rid(self, n):
        return f"t{self.tag}-{n}"

    def addr(self, name):
        return f"{name}-{self.tag}@example.test"

    def stage(self, *records, note=None, as_of=date(2026, 11, 30)):
        rows, err = contactimport.parse_upload(export(*records))
        self.assertIsNone(err)
        token = contactimport.stage(self.conn, rows=rows, filename="contacts.csv", uploaded_by=self.emp,
                                    as_of=as_of, note=note)
        return contactimport.fetch_batch(self.conn, token)

    def commit(self, batch):
        return contactimport.commit_batch(self.conn, batch_id=batch["batch_id"], added_by=self.emp)

    def one(self, sql, *params):
        return self.conn.execute(sql, params).fetchone()

    def count(self, sql, *params):
        return self.one(sql, *params)["n"]

    def permitted(self, name):
        return self.count("SELECT count(*) AS n FROM send_permission WHERE email_norm = %s AND removed_at IS NULL",
                          self.addr(name).lower())

    def test_a_long_note_is_refused(self):
        with self.assertRaises(ValueError):
            self.stage(record(id=self.rid(1), email=self.addr("a")), note="x" * (contactimport.MAX_NOTE + 1))

    def test_one_upload_stages_a_contact_batch_and_a_permission_batch(self):
        batch = self.stage(record(id=self.rid(1), email=self.addr("a") + "; " + self.addr("b")), note="Nov")
        self.assertIsNone(batch["committed_at"])
        perm = self.one("SELECT basis, as_of, note, filename, committed_at FROM permission_import_batches "
                        "WHERE batch_id = %s", batch["permission_batch_id"])
        self.assertEqual((perm["basis"], perm["as_of"], perm["note"], perm["filename"], perm["committed_at"]),
                         ("service_client", date(2026, 11, 30), "Nov", "contacts.csv", None))
        staged = self.conn.execute("SELECT line_no, part_no, email_raw, name FROM permission_import_rows "
                                   "WHERE batch_id = %s ORDER BY part_no", (batch["permission_batch_id"],)).fetchall()
        self.assertEqual([(r["line_no"], r["part_no"], r["email_raw"], r["name"]) for r in staged],
                         [(2, 1, self.addr("a"), "Pat Jones"), (2, 2, self.addr("b"), "Pat Jones")])
        self.assertEqual(self.count("SELECT count(*) AS n FROM contact_import_rows WHERE batch_id = %s",
                                    batch["batch_id"]), 2)
        self.assertEqual(self.permitted("a"), 0)      # nothing is added before the commit

    def test_the_preview_counts_what_the_commit_will_do(self):
        self.commit(self.stage(record(id=self.rid(1), email=self.addr("old"))))
        batch = self.stage(
            record(id=self.rid(1), email=self.addr("old"), type="Real Estate Agent"),
            record(id=self.rid(2), email=self.addr("new"), type="Customer"),
            record(id=self.rid(3), email="nobody", type="Customer", full="DO NOT USE Pat"),
            record(id="  ", email=self.addr("noid")))
        preview = contactimport.fetch_preview(self.conn, batch)
        c = preview["contacts"]
        self.assertEqual((c["rows"], c["records"], c["refused"], c["new_ids"], c["held_ids"], c["flagged"]),
                         (4, 3, 1, 2, 1, 1))
        self.assertEqual({t["contact_type"]: t["records"] for t in preview["types"]},
                         {"Customer": 2, "Real Estate Agent": 1})
        self.assertEqual([(f["source_id"], f["emails"], f["flagged"]) for f in preview["flagged"]],
                         [(self.rid(3), "nobody", "warning typed in the name")])
        p = preview["permission"]
        self.assertEqual((p["to_add"], p["already_listed"], p["rejected"]), (1, 1, 2))
        self.assertEqual([r["email_raw"] for r in preview["sample"]], [self.addr("new")])
        self.assertEqual(sorted(r["rejected"] for r in preview["rejects"]), ["no Id", "not an email address"])
        self.assertEqual({r["reason"]: r["n"] for r in preview["reasons"]},
                         {"no Id": 1, "not an email address": 1})

    def test_a_record_with_no_address_is_counted_but_not_listed_as_a_reject(self):
        preview = contactimport.fetch_preview(self.conn, self.stage(record(id=self.rid(1), email=""),
                                                                    record(id=self.rid(2), email="nobody")))
        self.assertEqual({r["reason"]: r["n"] for r in preview["reasons"]},
                         {"no email address": 1, "not an email address": 1})
        self.assertEqual([r["rejected"] for r in preview["rejects"]], ["not an email address"])

    def test_counts_and_the_last_upload_come_from_the_newest_upload_of_each_record(self):
        before = {t["contact_type"]: t for t in contactimport.counts(self.conn)}
        self.commit(self.stage(record(id=self.rid(1), email=self.addr("a"), type=f"Agent {self.tag}"),
                               record(id=self.rid(2), email=self.addr("b") + "; " + self.addr("c"),
                                      type=f"Agent {self.tag}"),
                               record(id=self.rid(3), email="", type=f"Owner {self.tag}")))
        self.commit(self.stage(record(id=self.rid(3), email=self.addr("d"), type=f"Agent {self.tag}"),
                               note="second"))
        after = {t["contact_type"]: t for t in contactimport.counts(self.conn)}
        self.assertNotIn(f"Agent {self.tag}", before)
        self.assertEqual((after[f"Agent {self.tag}"]["records"], after[f"Agent {self.tag}"]["addresses"]), (3, 4))
        self.assertNotIn(f"Owner {self.tag}", after)
        last = contactimport.last_upload(self.conn)
        self.assertEqual((last["filename"], last["note"], last["row_count"]), ("contacts.csv", "second", 1))

    def test_a_search_matches_address_name_or_company_in_any_case(self):
        self.commit(self.stage(
            record(id=self.rid(1), email=self.addr("pat"), full=f"Pat Q{self.tag}"),
            record(id=self.rid(2), email=self.addr("kim"), first="Kim", last="Lee", organization=f"Acme{self.tag}"),
            record(id=self.rid(3), email=self.addr("x") + "; " + self.addr("y"))))
        def ids(text):
            rows, more = contactimport.search(self.conn, text)
            self.assertFalse(more)
            return [(r["source_id"], r["part_no"]) for r in rows]
        self.assertEqual(ids(f"Q{self.tag}".upper()), [(self.rid(1), 1)])
        self.assertEqual(ids(f"acme{self.tag}"), [(self.rid(2), 1)])
        self.assertEqual(ids(self.addr("kim").upper()), [(self.rid(2), 1)])
        self.assertEqual(ids(f"-{self.tag}@"), [(self.rid(1), 1), (self.rid(2), 1), (self.rid(3), 1), (self.rid(3), 2)])
        self.assertEqual(contactimport.search(self.conn, self.addr("kim"))[0][0]["name"], "Kim Lee")

    def test_a_search_takes_like_wildcards_literally_and_needs_three_characters(self):
        self.commit(self.stage(record(id=self.rid(1), email=self.addr("ab"))))
        self.assertEqual(contactimport.search(self.conn, f"a_-{self.tag}")[0], [])
        self.assertEqual(contactimport.search(self.conn, f"%{self.tag}%")[0], [])
        for text in ("", "  ", "ab", " ab "):
            with self.subTest(text=text), self.assertRaises(ValueError):
                contactimport.search(self.conn, text)

    def test_a_search_shows_permission_and_do_not_contact_as_they_are_now(self):
        self.commit(self.stage(record(id=self.rid(1), email=self.addr("ok")),
                               record(id=self.rid(2), email=self.addr("dnc")),
                               record(id=self.rid(3), email="", full=f"No Address {self.tag}")))
        self.conn.execute("INSERT INTO dnc_list (email_raw, added_by, source, reason) "
                          "VALUES (%s, %s, 'manual', 'test')", (self.addr("dnc"), self.emp))
        self.conn.execute("UPDATE send_permission SET removed_at = now(), removed_by = %s WHERE email_norm = %s",
                          (self.emp, self.addr("ok").lower()))
        rows, _ = contactimport.search(self.conn, self.tag)
        got = {r["source_id"]: (r["permitted"], r["on_dnc"]) for r in rows}
        self.assertEqual(got, {self.rid(1): (False, False), self.rid(2): (True, True),
                               self.rid(3): (False, False)})

    def test_the_commit_adds_the_contacts_and_the_permission_list_together(self):
        batch = self.stage(record(id=self.rid(1), email=self.addr("a") + "; " + self.addr("b"),
                                  type="Customer", account_mgr="RBI - Office", priority="TRUE", notes="LM"),
                           record(id=self.rid(2), email="", type="Owner"))
        self.assertEqual(self.commit(batch), (3, 2))
        rows = self.conn.execute("SELECT source_id, part_no, part_count, email_norm, contact_type, account_mgr, "
                                 "priority_account, notes FROM contacts_current WHERE source_id IN (%s, %s) "
                                 "ORDER BY source_id, part_no", (self.rid(1), self.rid(2))).fetchall()
        self.assertEqual([(r["source_id"], r["part_no"], r["part_count"], r["email_norm"]) for r in rows],
                         [(self.rid(1), 1, 2, self.addr("a")), (self.rid(1), 2, 2, self.addr("b")),
                          (self.rid(2), 1, 1, None)])
        self.assertEqual((rows[0]["contact_type"], rows[0]["account_mgr"], rows[0]["priority_account"],
                          rows[0]["notes"]), ("Customer", "RBI - Office", True, "LM"))
        self.assertEqual((self.permitted("a"), self.permitted("b")), (1, 1))
        perm = self.one("SELECT basis, as_of, detail FROM send_permission WHERE email_norm = %s",
                        self.addr("a").lower())
        self.assertEqual((perm["basis"], perm["as_of"], perm["detail"]),
                         ("service_client", date(2026, 11, 30), "Uploaded contacts.csv"))
        for table in ("contact_import_batches", "permission_import_batches"):
            key = batch["batch_id"] if table == "contact_import_batches" else batch["permission_batch_id"]
            self.assertIsNotNone(self.one(f"SELECT committed_at FROM {table} WHERE batch_id = %s",
                                          key)["committed_at"])

    def test_rbi_s_address_is_a_contact_with_no_address_and_no_permission(self):
        self.commit(self.stage(record(id=self.rid(1), email="office@roofbrokersinc.com")))
        row = self.one("SELECT email_raw FROM contacts WHERE source_id = %s", self.rid(1))
        self.assertIsNone(row["email_raw"])
        self.assertEqual(self.count("SELECT count(*) AS n FROM send_permission p JOIN permission_import_batches b "
                                    "ON b.batch_id = p.batch_id WHERE b.filename = 'contacts.csv' "
                                    "AND p.email_norm LIKE '%%roofbrokersinc.com'"), 0)

    def test_a_record_with_no_id_is_never_added(self):
        batch = self.stage(record(id="", email=self.addr("a")))
        self.assertEqual(self.commit(batch), (0, 0))

    def test_an_upload_is_added_only_once(self):
        batch = self.stage(record(id=self.rid(1), email=self.addr("a")))
        self.commit(batch)
        with self.assertRaises(ValueError):
            self.commit(batch)
        self.assertEqual(self.count("SELECT count(*) AS n FROM contacts WHERE source_id = %s", self.rid(1)), 1)

    def test_a_failure_in_the_permission_half_adds_no_contacts(self):
        batch = self.stage(record(id=self.rid(1), email=self.addr("a")))
        with mock.patch.object(contactimport.permission, "commit_batch", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                with self.conn.transaction():        # what the page's connection does on an error
                    self.commit(batch)
        self.assertEqual(self.count("SELECT count(*) AS n FROM contacts WHERE source_id = %s", self.rid(1)), 0)
        self.assertIsNone(contactimport.fetch_batch(self.conn, batch["token"])["committed_at"])

    def test_an_id_sent_again_takes_its_newest_upload(self):
        self.commit(self.stage(record(id=self.rid(1), email=self.addr("old"), type="Customer")))
        later = self.stage(record(id=self.rid(1), email=self.addr("new"), type="Real Estate Agent"))
        self.assertEqual(contactimport.fetch_preview(self.conn, later)["contacts"]["held_ids"], 1)
        self.commit(later)
        current = self.conn.execute("SELECT email_norm, contact_type FROM contacts_current WHERE source_id = %s",
                                    (self.rid(1),)).fetchall()
        self.assertEqual([(r["email_norm"], r["contact_type"]) for r in current],
                         [(self.addr("new"), "Real Estate Agent")])
        self.assertEqual(self.count("SELECT count(*) AS n FROM contacts WHERE source_id = %s", self.rid(1)), 2)
        # Permission is only ever added:  the old address keeps its row.
        self.assertEqual((self.permitted("old"), self.permitted("new")), (1, 1))

    def test_discard_removes_both_batches_and_their_rows(self):
        batch = self.stage(record(id=self.rid(1), email=self.addr("a")))
        contactimport.discard_batch(self.conn, batch["batch_id"])
        self.assertIsNone(contactimport.fetch_batch(self.conn, batch["token"]))
        for table in ("permission_import_batches", "permission_import_rows"):
            self.assertEqual(self.count(f"SELECT count(*) AS n FROM {table} WHERE batch_id = %s",
                                        batch["permission_batch_id"]), 0)
        self.assertEqual(self.count("SELECT count(*) AS n FROM contact_import_rows WHERE batch_id = %s",
                                    batch["batch_id"]), 0)

    def test_discard_leaves_an_added_upload_alone(self):
        batch = self.stage(record(id=self.rid(1), email=self.addr("a")))
        self.commit(batch)
        contactimport.discard_batch(self.conn, batch["batch_id"])
        self.assertIsNotNone(contactimport.fetch_batch(self.conn, batch["token"]))
        self.assertEqual(self.permitted("a"), 1)

    def test_a_day_old_unfinished_upload_is_swept_by_the_next(self):
        old = self.stage(record(id=self.rid(1), email=self.addr("a")))
        self.conn.execute("UPDATE permission_import_batches SET uploaded_at = %s WHERE batch_id = %s",
                          (date.today() - timedelta(days=2), old["permission_batch_id"]))
        self.stage(record(id=self.rid(2), email=self.addr("b")))
        self.assertIsNone(contactimport.fetch_batch(self.conn, old["token"]))

    def test_a_full_export_stages_quickly(self):
        # About the size of the 2026-11-30 export.  COPY keeps this to seconds;  one INSERT a row was minutes.
        import time
        records = [record(id=self.rid(n), email=self.addr(f"r{n}")) for n in range(60000)]
        started = time.monotonic()
        batch = self.stage(*records)
        self.assertLess(time.monotonic() - started, 60)
        self.assertEqual(contactimport.fetch_preview(self.conn, batch)["permission"]["to_add"], 60000)



@unittest.skipIf(MISSING, f"missing dependency: {MISSING}")
@unittest.skipUnless(os.environ.get("PGHOST"), "no database (PGHOST unset)")
class ContactsPagesTest(unittest.TestCase):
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
        mod = admin_web.contactimport
        self.stage = stack.enter_context(mock.patch.object(mod, "stage", return_value="tok"))
        self.commit = stack.enter_context(mock.patch.object(mod, "commit_batch", return_value=(3, 2)))
        self.discard = stack.enter_context(mock.patch.object(mod, "discard_batch"))
        self.search = stack.enter_context(mock.patch.object(mod, "search", return_value=([], False)))
        self.batch = {"batch_id": 7, "token": "tok", "permission_batch_id": 8, "filename": "contacts.csv",
                      "as_of": date(2026, 11, 30), "note": None, "committed_at": None, "row_count": 3,
                      "uploaded_at": datetime.now(timezone.utc), "user_name": "someone"}
        stack.enter_context(mock.patch.object(mod, "fetch_batch", return_value=self.batch))
        stack.enter_context(mock.patch.object(mod, "fetch_preview", return_value={
            "contacts": {"rows": 3, "records": 2, "refused": 0, "new_ids": 2, "held_ids": 0, "flagged": 1},
            "types": [{"contact_type": "Customer", "records": 2}],
            "flagged": [{"line_no": 3, "source_id": "9", "full_name": "DO NOT USE Pat", "contact_type": "Customer",
                         "emails": "pat@example.test", "notes": "", "flagged": "warning typed in the name"}],
            "permission": {"to_add": 2, "already_listed": 0, "rejected": 1, "on_dnc": 1},
            "sample": [], "reasons": [{"reason": "no email address", "n": 1}], "rejects": []}))

    def client_as(self, role="admin"):
        if role not in self.users:
            self.skipTest(f"no active {role} user in this database")
        client = self.app.test_client()
        with client.session_transaction() as s:
            s.update(emp_id=self.users[role], role=role, user_name="test",
                     issued_at=datetime.now(timezone.utc).isoformat())
        return client

    def upload(self, role="admin", follow=True, **over):
        data = {"file": (io.BytesIO(export(record(id="1", email="a@example.test"),
                                           record(id="2", email="b@example.test"))), "contacts.csv"),
                "as_of": "2026-11-30", "note": " November "}
        data.update(over)
        data = {k: v for k, v in data.items() if v is not None}
        return self.client_as(role).post("/admin/contacts/upload", data=data,
                                         content_type="multipart/form-data", follow_redirects=follow)

    def test_the_admin_page_has_the_contacts_tab(self):
        html = self.client_as().get("/admin/").get_data(as_text=True)
        self.assertIn('id="contacts"', html)
        self.assertIn('action="/admin/contacts/upload"', html)
        self.assertIn('action="/admin/contacts/search"', html)

    def test_an_upload_is_staged_with_its_date_and_note_and_goes_to_the_preview(self):
        resp = self.upload(follow=False)
        self.assertTrue(resp.headers["Location"].endswith("/admin/contacts/preview/tok"))
        kw = self.stage.call_args.kwargs
        self.assertEqual((kw["filename"], kw["as_of"], kw["note"], kw["uploaded_by"]),
                         ("contacts.csv", date(2026, 11, 30), "November", self.users["admin"]))
        self.assertEqual([r["source_id"] for r in kw["rows"]], ["1", "2"])

    def test_a_bad_file_date_or_note_is_refused_and_nothing_is_staged(self):
        no_type = io.BytesIO(b"Id,Email\n1,a@example.test\n")
        for over, words in (({"as_of": ""}, "Give the date the export was made."),
                            ({"note": "x" * 201}, "The note is longer than"),
                            ({"file": None}, "Choose a .csv file first."),
                            ({"file": (no_type, "contacts.csv")}, "Type")):
            with self.subTest(over=over):
                self.assertIn(words, self.upload(**over).get_data(as_text=True))
        self.stage.assert_not_called()

    def test_only_an_admin_may_upload_preview_commit_discard_or_search(self):
        for role in ("sender", "viewer"):
            if role in self.users:
                with self.subTest(role=role):
                    self.assertEqual(self.upload(role=role, follow=False).status_code, 403)
                    client = self.client_as(role)
                    self.assertEqual(client.get("/admin/contacts/preview/tok").status_code, 403)
                    self.assertEqual(client.post("/admin/contacts/commit/tok").status_code, 403)
                    self.assertEqual(client.post("/admin/contacts/discard/tok").status_code, 403)
                    self.assertEqual(client.get("/admin/contacts/search?q=pat").status_code, 403)
        self.stage.assert_not_called()
        self.commit.assert_not_called()
        self.discard.assert_not_called()
        self.search.assert_not_called()

    def test_the_preview_shows_both_halves_the_reasons_and_the_flagged_records(self):
        html = self.client_as().get("/admin/contacts/preview/tok").get_data(as_text=True)
        for words in ("2</strong> records", "1 no email address", "on the do-not-contact list",
                      "DO NOT USE Pat", "warning typed in the name", "Add 2 records and 2 addresses"):
            self.assertIn(words, html)

    def test_the_commit_adds_and_says_how_many(self):
        html = self.client_as().post("/admin/contacts/commit/tok", follow_redirects=True).get_data(as_text=True)
        self.assertEqual(self.commit.call_args.kwargs, {"batch_id": 7, "added_by": self.users["admin"]})
        self.assertIn("Added 3 contact rows and 2 addresses to the permission list from contacts.csv.", html)

    def test_a_committed_batch_is_not_committed_twice(self):
        self.batch["committed_at"] = datetime.now(timezone.utc)
        html = self.client_as().post("/admin/contacts/commit/tok", follow_redirects=True).get_data(as_text=True)
        self.assertIn("That file was already imported.", html)
        self.commit.assert_not_called()

    def test_a_second_click_that_loses_the_race_is_told_so(self):
        self.commit.side_effect = ValueError("that upload was already added, or has expired")
        html = self.client_as().post("/admin/contacts/commit/tok", follow_redirects=True).get_data(as_text=True)
        self.assertIn("That file was already imported.", html)

    def test_discard_removes_only_an_unfinished_upload(self):
        self.client_as().post("/admin/contacts/discard/tok")
        self.discard.assert_called_once()
        self.discard.reset_mock()
        self.batch["committed_at"] = datetime.now(timezone.utc)
        self.client_as().post("/admin/contacts/discard/tok")
        self.discard.assert_not_called()

    def test_the_search_page_shows_each_address_with_its_state(self):
        self.search.return_value = ([
            {"source_id": "9", "part_no": 2, "part_count": 2, "name": "Pat Jones", "organization": "Acme",
             "contact_type": "Customer", "email_raw": "pat@example.test", "account_mgr": "RBI - Office",
             "priority_account": True, "notes": "LM", "permitted": True, "on_dnc": True}], True)
        html = self.client_as().get("/admin/contacts/search?q=+pat+").get_data(as_text=True)
        self.search.assert_called_once()
        self.assertEqual(self.search.call_args.args[1], "pat")
        for words in ("9 (2 of 2)", "Pat Jones", "pat@example.test", "RBI - Office", "<strong>Yes</strong>",
                      "the first 100"):
            self.assertIn(words, html)

    def test_a_short_search_is_refused_and_an_empty_one_shows_only_the_form(self):
        self.search.side_effect = ValueError("type at least 3 characters")
        self.assertIn("Type at least 3 characters.",
                      self.client_as().get("/admin/contacts/search?q=ab").get_data(as_text=True))
        self.search.reset_mock()
        self.assertEqual(self.client_as().get("/admin/contacts/search").status_code, 200)
        self.search.assert_not_called()


if __name__ == "__main__":
    unittest.main()
