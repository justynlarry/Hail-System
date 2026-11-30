"""RBI's contact database upload (item 83; decision log 2026-11-30):  read the in-house export.

One upload fills two things:  the contacts table, which keeps every record as RBI typed it, and the
service_client permission list, which takes each usable address once.  This module only reads the file;
staging, the preview and the commit are at the bottom.

Each line becomes one row per address (a cell holding several is split, item 316), with the record's other
columns copied onto every row.  A row's `rejected` says why its address does not go on the permission list;
the record is still kept as a contact.  `flagged` marks a record a person should look at, a warning typed
into a name or the notes;  it never acts on its own:  adding someone to dnc_list stays a person's decision.
"""

import csv
import io
import re
import secrets

from hailsys.queries import permission
from hailsys.queries.emailaddr import ADDRESS, split_addresses

# RBI's own domain stands in for "no email given" on records whose owner had none or would not give one
# (developer, 2026-11-30).  A fixed rule, not a setting:  there is no case for letting it in.
RBI_DOMAINS = ("roofbrokersinc.com",)

# The headings the file must have, as the export spells them.
REQUIRED = ("Id", "Email", "Type")

# Normalised heading -> the staged column it fills.  A missing one leaves the column None.
_OPTIONAL = {
    "file as name": "file_as_name",
    "full name": "full_name",
    "first name": "first_name",
    "last name": "last_name",
    "organization": "organization",
    "account mgr": "account_mgr",
    "notes": "notes",
}

# Warnings the office types into names and notes:  "DO NOT USE", "DO NOT BID TO THIS LADY ANYMORE",
# "NO MORE BIDS".  Narrow on purpose:  a bare "dont" would flag the records named "Dont Know".
_WARNING = re.compile(r"\bdo\s+not\b|\bno\s+more\s+bids\b|\bdnc\b"
                      r"|\bdon'?t\s+(use|bid|send|contact|call|email)\b", re.IGNORECASE)
_NAME_FIELDS = ("file_as_name", "full_name", "first_name", "last_name", "organization")


def _heading(text):
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _boolean(text):
    value = (text or "").strip().lower()
    return True if value == "true" else False if value == "false" else None


def _is_rbi(email):
    email = email.lower()
    return any(email == d or email.endswith("@" + d) or email.endswith("." + d) for d in RBI_DOMAINS)


def _flagged(record):
    where = []
    if any(record[f] and _WARNING.search(record[f]) for f in _NAME_FIELDS):
        where.append("the name")
    if record["notes"] and _WARNING.search(record["notes"]):
        where.append("the notes")
    return "warning typed in " + " and ".join(where) if where else None


def parse_upload(raw_bytes):
    """(rows, error).  error is a string when the FILE is unusable (not UTF-8, a heading missing or
    repeated);  a bad line is kept and marked rejected.  Each row has the columns of contact_import_rows."""
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], "That file isn't UTF-8 text.  Export it as a CSV and try again."

    # Read by position, not with DictReader:  a repeated heading would silently lose a column.
    reader = csv.reader(io.StringIO(text))
    headings = [_heading(h) for h in next(reader, [])]
    repeated = sorted({h for h in headings if h and headings.count(h) > 1})
    if repeated:
        return [], f"The heading {', '.join(repeated)} appears more than once.  Export the file again."
    missing = [h for h in REQUIRED if _heading(h) not in headings]
    if missing:
        return [], ("Missing column(s): " + ", ".join(missing)
                    + ".  Expected the in-house contact export, with Id, Email and Type.")
    position = {h: i for i, h in enumerate(headings)}

    def get(values, heading):
        i = position.get(heading)
        if i is None or i >= len(values):
            return None
        return values[i].strip() or None

    rows, seen = [], set()
    for line_no, values in enumerate(reader, start=2):
        if not any(v.strip() for v in values):
            continue
        record = {"line_no": line_no, "source_id": get(values, "id"), "contact_type": get(values, "type"),
                  "priority_account": _boolean(get(values, "priority account"))}
        for heading, column in _OPTIONAL.items():
            record[column] = get(values, heading)
        record["flagged"] = _flagged(record)
        single = dict(record, part_no=1, part_count=1)

        # Loud, not guessed:  a line whose fields don't line up with the headings can't be trusted.
        if len(values) != len(headings):
            rows.append(dict(single, source_id=None, email_raw=None,
                             rejected=f"has {len(values)} columns, the heading has {len(headings)}"))
            continue
        if record["source_id"] is None:
            rows.append(dict(single, email_raw=get(values, "email"), rejected="no Id"))
            continue

        addresses = split_addresses(get(values, "email"))
        if not addresses:
            rows.append(dict(single, email_raw=None, rejected="no email address"))
            continue
        for part_no, email in enumerate(addresses, start=1):
            rejected = None
            if _is_rbi(email):
                email, rejected = None, "RBI's own address"
            elif not ADDRESS.fullmatch(email):
                rejected = "not an email address"
            elif email.lower() in seen:
                rejected = "already earlier in this file"
            else:
                seen.add(email.lower())
            rows.append(dict(record, part_no=part_no, part_count=len(addresses), email_raw=email,
                             rejected=rejected))
    return rows, None


# ---- Staging, preview, commit, discard (slice 3) ------------------------------------------------
#
# One upload stages two batches:  a contact batch and an ordinary service_client batch in the permission
# tables, linked by contact_import_batches.permission_batch_id.  The preview shows both and the commit adds
# both in one transaction, so the contacts and the permission list can't disagree about a file.  The
# permission half goes through permission.py unchanged:  the gate sees an ordinary permission upload.

MAX_NOTE = 200

_CONTACT_COLUMNS = ("line_no", "part_no", "part_count", "source_id", "file_as_name", "full_name",
                    "first_name", "last_name", "organization", "contact_type", "email_raw", "account_mgr",
                    "priority_account", "notes", "rejected", "flagged")

# An unfinished preview older than a day is cleared.  Deleting the permission batch cascades to its
# contact batch and both batches' rows (sql/070);  permission.stage runs the same sweep.
_SWEEP_SQL = """
DELETE FROM permission_import_batches
WHERE committed_at IS NULL
    AND uploaded_at < now() - interval '1 day'
"""

_INSERT_PERMISSION_BATCH_SQL = """
INSERT INTO permission_import_batches (token, filename, basis, as_of, note, uploaded_by, row_count)
VALUES (%(token)s, %(filename)s, 'service_client', %(as_of)s, %(note)s, %(uploaded_by)s, %(row_count)s)
RETURNING batch_id
"""

_INSERT_CONTACT_BATCH_SQL = """
INSERT INTO contact_import_batches (token, permission_batch_id, filename, as_of, note, uploaded_by, row_count)
VALUES (%(token)s, %(permission_batch_id)s, %(filename)s, %(as_of)s, %(note)s, %(uploaded_by)s, %(row_count)s)
RETURNING batch_id
"""


def _name(row):
    """The name the permission list shows for a row:  the full name, else first and last, else file-as."""
    if row["full_name"]:
        return row["full_name"]
    joined = " ".join(p for p in (row["first_name"], row["last_name"]) if p)
    return joined or row["file_as_name"]


def stage(conn, *, rows, filename, uploaded_by, as_of, note=None):
    """The token of a new, uncommitted contact batch and its permission batch.  ValueError for a long note.

    The rows go in with COPY:  a full export is about 61,000 rows, and one INSERT each takes minutes."""
    note = (note or "").strip() or None
    if note is not None and len(note) > MAX_NOTE:
        raise ValueError(f"the note is longer than {MAX_NOTE} characters")
    token = secrets.token_urlsafe(16)
    with conn.cursor() as cur:
        cur.execute(_SWEEP_SQL)
        cur.execute(_INSERT_PERMISSION_BATCH_SQL, {
            "token": secrets.token_urlsafe(16), "filename": filename, "as_of": as_of, "note": note,
            "uploaded_by": uploaded_by, "row_count": len(rows)})
        permission_batch_id = cur.fetchone()["batch_id"]
        cur.execute(_INSERT_CONTACT_BATCH_SQL, {
            "token": token, "permission_batch_id": permission_batch_id, "filename": filename,
            "as_of": as_of, "note": note, "uploaded_by": uploaded_by, "row_count": len(rows)})
        batch_id = cur.fetchone()["batch_id"]

        with cur.copy("COPY contact_import_rows (batch_id, " + ", ".join(_CONTACT_COLUMNS)
                      + ") FROM STDIN") as copy:
            for r in rows:
                copy.write_row((batch_id,) + tuple(r[c] for c in _CONTACT_COLUMNS))
        # The same rows, as the permission upload would stage them, with the same reasons.
        with cur.copy("COPY permission_import_rows (batch_id, line_no, part_no, email_raw, name, rejected) "
                      "FROM STDIN") as copy:
            for r in rows:
                copy.write_row((permission_batch_id, r["line_no"], r["part_no"], r["email_raw"], _name(r),
                                r["rejected"]))
    return token


_BATCH_SQL = """
SELECT b.batch_id, b.token, b.permission_batch_id, b.filename, b.as_of, b.note, b.uploaded_at,
       b.committed_at, b.row_count, u.user_name
FROM contact_import_batches b
JOIN users u ON u.emp_id = b.uploaded_by
WHERE b.token = %(token)s
"""

# records:  the lines with an Id.  refused:  lines the parser could not take (no Id, wrong column count),
# counted once each.  new_ids / held_ids:  against every committed upload, so a monthly file whose date
# window overlaps the last one shows the overlap as held, not new.
_CONTACT_SUMMARY_SQL = """
WITH ids AS (
    SELECT DISTINCT source_id FROM contact_import_rows
    WHERE batch_id = %(batch_id)s AND source_id IS NOT NULL
)
SELECT
    (SELECT count(*) FROM contact_import_rows WHERE batch_id = %(batch_id)s)               AS rows,
    (SELECT count(*) FROM ids)                                                              AS records,
    (SELECT count(DISTINCT line_no) FROM contact_import_rows
       WHERE batch_id = %(batch_id)s AND source_id IS NULL)                                 AS refused,
    (SELECT count(*) FROM ids
       WHERE NOT EXISTS (SELECT 1 FROM contacts c WHERE c.source_id = ids.source_id))       AS new_ids,
    (SELECT count(*) FROM ids
       WHERE EXISTS (SELECT 1 FROM contacts c WHERE c.source_id = ids.source_id))           AS held_ids,
    (SELECT count(DISTINCT line_no) FROM contact_import_rows
       WHERE batch_id = %(batch_id)s AND flagged IS NOT NULL)                               AS flagged
"""

_TYPES_SQL = """
SELECT coalesce(contact_type, '(none)') AS contact_type, count(DISTINCT source_id) AS records
FROM contact_import_rows
WHERE batch_id = %(batch_id)s AND source_id IS NOT NULL
GROUP BY 1
ORDER BY 2 DESC, 1
"""

# One line per flagged record, its addresses together.  Every one is shown:  there are few, and each is a
# person deciding whether someone goes on dnc_list.
_FLAGGED_SQL = """
SELECT line_no, min(source_id) AS source_id, min(full_name) AS full_name, min(contact_type) AS contact_type,
       string_agg(email_raw, ', ' ORDER BY part_no) AS emails, min(notes) AS notes, min(flagged) AS flagged
FROM contact_import_rows
WHERE batch_id = %(batch_id)s AND flagged IS NOT NULL
GROUP BY line_no
ORDER BY line_no
"""


_REASONS_SQL = """
SELECT rejected AS reason, count(*) AS n
FROM permission_import_rows
WHERE batch_id = %(batch_id)s AND rejected IS NOT NULL
GROUP BY rejected
ORDER BY n DESC, rejected
"""

# The rejected rows a person might fix.  A record with no address is most of a full export (17,424 on
# 2026-11-30) and is counted above, so listing it would push the fixable ones off the page.
_REJECTS_SQL = """
SELECT line_no, part_no, email_raw, rejected
FROM permission_import_rows
WHERE batch_id = %(batch_id)s AND rejected IS NOT NULL AND rejected <> 'no email address'
ORDER BY line_no, part_no
LIMIT 100
"""


def fetch_batch(conn, token):
    with conn.cursor() as cur:
        cur.execute(_BATCH_SQL, {"token": token})
        return cur.fetchone()


def fetch_preview(conn, batch):
    """A dict for the preview page:  the contact summary, the records by type, the flagged records, the
    permission half as the Permission list preview counts it (summary, sample), the rejections by reason,
    and the first rejected rows other than "no email address"."""
    with conn.cursor() as cur:
        cur.execute(_CONTACT_SUMMARY_SQL, {"batch_id": batch["batch_id"]})
        contacts = cur.fetchone()
        cur.execute(_TYPES_SQL, {"batch_id": batch["batch_id"]})
        types = cur.fetchall()
        cur.execute(_FLAGGED_SQL, {"batch_id": batch["batch_id"]})
        flagged = cur.fetchall()
        cur.execute(_REASONS_SQL, {"batch_id": batch["permission_batch_id"]})
        reasons = cur.fetchall()
        cur.execute(_REJECTS_SQL, {"batch_id": batch["permission_batch_id"]})
        rejects = cur.fetchall()
    summary, sample, _ = permission.fetch_preview(conn, batch["permission_batch_id"])
    return {"contacts": contacts, "types": types, "flagged": flagged,
            "permission": summary, "sample": sample, "reasons": reasons, "rejects": rejects}


# Marks the batch first, and only if it is still open:  two clicks on Add can't add the file twice.
_MARK_COMMITTED_SQL = """
UPDATE contact_import_batches SET committed_at = now()
WHERE batch_id = %(batch_id)s AND committed_at IS NULL
RETURNING permission_batch_id
"""

# A refused line (no Id) is never added.  RBI's own address was already staged as NULL.
_COMMIT_CONTACTS_SQL = """
INSERT INTO contacts (batch_id, line_no, part_no, part_count, source_id, file_as_name, full_name,
                      first_name, last_name, organization, contact_type, email_raw, account_mgr,
                      priority_account, notes)
SELECT batch_id, line_no, part_no, part_count, source_id, file_as_name, full_name,
       first_name, last_name, organization, contact_type, email_raw, account_mgr,
       priority_account, notes
FROM contact_import_rows
WHERE batch_id = %(batch_id)s AND source_id IS NOT NULL
"""


def commit_batch(conn, *, batch_id, added_by):
    """(contacts added, addresses added to the permission list), in the caller's transaction.
    ValueError when the batch was already added or is gone."""
    with conn.cursor() as cur:
        cur.execute(_MARK_COMMITTED_SQL, {"batch_id": batch_id})
        marked = cur.fetchone()
        if marked is None:
            raise ValueError("that upload was already added, or has expired")
        cur.execute(_COMMIT_CONTACTS_SQL, {"batch_id": batch_id})
        contacts_added = cur.rowcount
    permission_added = permission.commit_batch(conn, batch_id=marked["permission_batch_id"], added_by=added_by)
    return contacts_added, permission_added


def discard_batch(conn, batch_id):
    """Delete an unfinished upload:  removing its permission batch cascades to the contact batch and the
    rows of both.  An upload already added is left alone."""
    with conn.cursor() as cur:
        cur.execute("""
            DELETE FROM permission_import_batches p
            USING contact_import_batches c
            WHERE c.batch_id = %(batch_id)s AND p.batch_id = c.permission_batch_id
                AND c.committed_at IS NULL
        """, {"batch_id": batch_id})


# ------ The Contacts tab (slice 4):  what is held, and a search ----------------------------------------

# Records (Ids) and addresses by RBI's Type, from the newest upload of each record.
_COUNTS_SQL = """
SELECT coalesce(contact_type, '(none)') AS contact_type,
       count(DISTINCT source_id) AS records,
       count(email_norm) AS addresses
FROM contacts_current
GROUP BY 1
ORDER BY 2 DESC, 1
"""

_LAST_UPLOAD_SQL = """
SELECT b.filename, b.as_of, b.note, b.committed_at, b.row_count, u.user_name
FROM contact_import_batches b
JOIN users u ON u.emp_id = b.uploaded_by
WHERE b.committed_at IS NOT NULL
ORDER BY b.committed_at DESC, b.batch_id DESC
LIMIT 1
"""

SEARCH_MIN = 3
SEARCH_LIMIT = 100

# Permission and DNC are looked up live, by address, the same tests the send list uses:  an active
# send_permission row on any basis, and an active dnc_list row.  A record with no address has neither.
_SEARCH_SQL = """
SELECT c.source_id, c.part_no, c.part_count,
       coalesce(c.full_name, nullif(concat_ws(' ', c.first_name, c.last_name), ''), c.file_as_name) AS name,
       c.organization, c.contact_type, c.email_raw, c.account_mgr, c.priority_account, c.notes,
       EXISTS (SELECT 1 FROM send_permission p
               WHERE p.email_norm = c.email_norm AND p.removed_at IS NULL)    AS permitted,
       EXISTS (SELECT 1 FROM dnc_list d
               WHERE d.email_norm = c.email_norm AND d.removed_at IS NULL)    AS on_dnc
FROM contacts_current c
WHERE c.email_norm LIKE %(pattern)s
   OR concat_ws(' ', c.full_name, c.first_name, c.last_name, c.file_as_name, c.organization)
      ILIKE %(pattern)s
ORDER BY c.source_id, c.part_no
LIMIT %(limit)s
"""


def _like_pattern(text):
    """`%text%` with LIKE's own wildcards taken literally:  a typed `_` or `%` matches only itself."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def counts(conn):
    """[{contact_type, records, addresses}] from the newest upload of each record, most records first."""
    with conn.cursor() as cur:
        cur.execute(_COUNTS_SQL)
        return cur.fetchall()


def last_upload(conn):
    """The newest added upload, or None when nothing has been added."""
    with conn.cursor() as cur:
        cur.execute(_LAST_UPLOAD_SQL)
        return cur.fetchone()


def search(conn, text):
    """(rows, more):  contacts whose address, name or organization holds `text` (any case), one row per
    address, at most SEARCH_LIMIT;  `more` is True when there were others.  ValueError under SEARCH_MIN
    characters:  two letters match most of 59,000 records."""
    text = (text or "").strip()
    if len(text) < SEARCH_MIN:
        raise ValueError(f"type at least {SEARCH_MIN} characters")
    with conn.cursor() as cur:
        # The address is matched lowercased, as email_norm is stored.
        cur.execute(_SEARCH_SQL, {"pattern": _like_pattern(text.lower()), "limit": SEARCH_LIMIT + 1})
        rows = cur.fetchall()
    return rows[:SEARCH_LIMIT], len(rows) > SEARCH_LIMIT
