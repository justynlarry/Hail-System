-- Item 316, the DNC half:  a cell of an uploaded DNC file holding several addresses becomes one staged
-- row per address, as the permission upload does since sql/070.  Before this the upload checked only for
-- an '@', so "a@x.com; b@y.com" was staged, and added to dnc_list, as one string that matches neither
-- address at send time.  part_no numbers the addresses of a line, so the line alone no longer identifies
-- a row.
--
-- Reverse with:
--   DELETE FROM dnc_import_rows WHERE part_no > 1;
--   ALTER TABLE dnc_import_rows DROP CONSTRAINT dnc_import_rows_pkey,
--       ADD CONSTRAINT dnc_import_rows_pkey PRIMARY KEY (batch_id, line_no);
--   ALTER TABLE dnc_import_rows DROP COLUMN part_no;

BEGIN;

ALTER TABLE dnc_import_rows
    ADD COLUMN part_no SMALLINT NOT NULL DEFAULT 1
    CONSTRAINT dnc_import_rows_part_no_positive CHECK (part_no >= 1);

ALTER TABLE dnc_import_rows
    DROP CONSTRAINT dnc_import_rows_pkey,
    ADD CONSTRAINT dnc_import_rows_pkey PRIMARY KEY (batch_id, line_no, part_no);

COMMIT;
