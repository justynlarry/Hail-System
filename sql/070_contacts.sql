-- RBI's contact database (item 83; decision log 2026-11-30).
--
--  contacts                one row per record and address in an uploaded export of the in-house contact
--      database:  RBI's Id, names, organization, Type, account manager, priority flag, notes.  A cell
--      holding several addresses becomes one row per address (part_no of part_count).  Append-only:
--      each upload adds rows and never changes old ones, so an older export's view of a record is kept.
--      Type is kept as RBI typed it and plays no part in sending:  who may be emailed is still
--      send_permission and dnc_list, joined on email_norm.
--  contacts_current        for each Id, its rows from the newest committed upload holding it.  Monthly
--      uploads carry only new records, picked by date, so the windows can overlap and an Id can
--      arrive twice;  the newest wins.  Records are never deleted in the in-house system.
--  contact_import_batches / contact_import_rows    staging for one upload, previewed before it is added.
--      Each contact batch is paired with a service_client batch in permission_import_*, created by the
--      same upload and committed in the same transaction.  ON DELETE CASCADE from the permission batch:
--      permission.py already sweeps unfinished batches older than a day, and that sweep takes the
--      contact batch with it.  A committed batch is never cascaded away, because contacts references
--      it without a cascade.
--  permission_import_rows.part_no      a file line can now stage several addresses (item 316), so the
--      line number alone no longer identifies a row.
--
-- Reverse with:
--   DROP VIEW contacts_current;  DROP TABLE contacts;  DROP FUNCTION contacts_guard();
--   DROP TABLE contact_import_rows;  DROP TABLE contact_import_batches;
--   DELETE FROM permission_import_rows WHERE part_no > 1;
--   ALTER TABLE permission_import_rows DROP CONSTRAINT permission_import_rows_pkey,
--       ADD CONSTRAINT permission_import_rows_pkey PRIMARY KEY (batch_id, line_no);
--   ALTER TABLE permission_import_rows DROP COLUMN part_no;

BEGIN;

ALTER TABLE permission_import_rows
    ADD COLUMN part_no SMALLINT NOT NULL DEFAULT 1
    CONSTRAINT permission_import_rows_part_no_positive CHECK (part_no >= 1);

ALTER TABLE permission_import_rows
    DROP CONSTRAINT permission_import_rows_pkey,
    ADD CONSTRAINT permission_import_rows_pkey PRIMARY KEY (batch_id, line_no, part_no);

CREATE TABLE contact_import_batches (
    batch_id            BIGINT      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    token               TEXT        NOT NULL UNIQUE,
    permission_batch_id BIGINT      NOT NULL UNIQUE
                        REFERENCES permission_import_batches (batch_id) ON DELETE CASCADE,
    filename            TEXT        NOT NULL,
    as_of               DATE        NOT NULL,
    note                TEXT
                        CONSTRAINT contact_import_note_length CHECK (note IS NULL OR length(note) <= 200),
    uploaded_by         BIGINT      NOT NULL REFERENCES users (emp_id),
    uploaded_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    committed_at        TIMESTAMPTZ,
    row_count           INTEGER     NOT NULL
                        CONSTRAINT contact_import_row_count_nonneg CHECK (row_count >= 0)
);

CREATE TABLE contact_import_rows (
    batch_id            BIGINT   NOT NULL REFERENCES contact_import_batches (batch_id) ON DELETE CASCADE,
    line_no             INTEGER  NOT NULL,
    part_no             SMALLINT NOT NULL DEFAULT 1,
    part_count          SMALLINT NOT NULL DEFAULT 1,
    -- NULL only on a row the parser refused outright (no Id);  such a row is never added.
    source_id           TEXT,
    file_as_name        TEXT,
    full_name           TEXT,
    first_name          TEXT,
    last_name           TEXT,
    organization        TEXT,
    contact_type        TEXT,
    email_raw           TEXT,
    account_mgr         TEXT,
    priority_account    BOOLEAN,
    notes               TEXT,
    -- Why this address is not added to the permission list;  NULL when it is.
    rejected            TEXT,
    -- Why a person should look at this record (a warning typed into a name or the notes).
    -- Shown on the preview only:  it never acts on its own.
    flagged             TEXT,
    PRIMARY KEY (batch_id, line_no, part_no),
    CONSTRAINT contact_import_rows_part_range CHECK (part_no BETWEEN 1 AND part_count)
);

CREATE TABLE contacts (
    contact_id          BIGINT      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id            BIGINT      NOT NULL REFERENCES contact_import_batches (batch_id),
    line_no             INTEGER     NOT NULL,
    part_no             SMALLINT    NOT NULL,
    part_count          SMALLINT    NOT NULL,
    -- A CHECK passes on NULL (item 259), so NOT NULL carries the requirement and the CHECK the content.
    source_id           TEXT        NOT NULL
                        CONSTRAINT contacts_source_id_not_blank CHECK (btrim(source_id) <> ''),
    file_as_name        TEXT,
    full_name           TEXT,
    first_name          TEXT,
    last_name           TEXT,
    organization        TEXT,
    contact_type        TEXT,
    -- NULL when the record has no usable address, including RBI's own domain standing in for none.
    email_raw           TEXT,
    email_norm          TEXT        GENERATED ALWAYS AS (lower(trim(email_raw))) STORED,
    account_mgr         TEXT,
    priority_account    BOOLEAN,
    notes               TEXT,
    added_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT contacts_one_per_staged_row UNIQUE (batch_id, line_no, part_no),
    CONSTRAINT contacts_part_range CHECK (part_no BETWEEN 1 AND part_count)
);

COMMENT ON TABLE contacts IS
    'Item 83:  RBI''s in-house contact database, one row per record and address per upload.  '
    'Append-only.  Read contacts_current for the newest view of each record.  contact_type is RBI''s '
    'Type as typed and is not a send rule:  permission is send_permission and dnc_list.';

CREATE INDEX contacts_source_id ON contacts (source_id);
CREATE INDEX contacts_email_norm ON contacts (email_norm) WHERE email_norm IS NOT NULL;
CREATE INDEX contacts_contact_type ON contacts (contact_type);
CREATE INDEX contacts_batch_id ON contacts (batch_id);

CREATE FUNCTION contacts_guard() RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'contacts is append-only: row % cannot be changed or deleted', OLD.contact_id
        USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_contacts_guard
    BEFORE UPDATE OR DELETE ON contacts
    FOR EACH ROW
    EXECUTE FUNCTION contacts_guard();

-- rank(), not row_number():  every address of a record in its newest batch is current, not just one.
CREATE VIEW contacts_current AS
SELECT contact_id, batch_id, line_no, part_no, part_count, source_id, file_as_name, full_name,
       first_name, last_name, organization, contact_type, email_raw, email_norm, account_mgr,
       priority_account, notes, added_at
FROM (
    SELECT c.*,
           rank() OVER (PARTITION BY c.source_id
                        ORDER BY b.committed_at DESC, c.batch_id DESC) AS newest
    FROM contacts c
    JOIN contact_import_batches b ON b.batch_id = c.batch_id
    WHERE b.committed_at IS NOT NULL
) ranked
WHERE newest = 1;

GRANT SELECT, INSERT, UPDATE, DELETE ON contact_import_batches TO hail_app;
GRANT SELECT, INSERT, DELETE ON contact_import_rows TO hail_app;
GRANT SELECT, INSERT ON contacts TO hail_app;
REVOKE UPDATE, DELETE, TRUNCATE ON contacts FROM hail_app;
GRANT SELECT ON contacts_current TO hail_app;

COMMIT;
