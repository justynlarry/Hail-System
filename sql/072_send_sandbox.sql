-- The send sandbox (item 317).
--
--  settings.send_sandbox        while true, a send may reach only the addresses in sandbox_addresses.
--      On by default, on both machines:  hail-dev holds RBI's real contact list since 2026-11-30
--      (item 83), so the permission list no longer limits its sends to the rehearsal addresses, and
--      production starts closed until someone deliberately turns it off before the first real send
--      (docs/deploy.md §11).  An operator's switch, so a setting, logged to settings_history.
--  settings.sandbox_addresses   the addresses a sandboxed send may reach (the developer's test
--      addresses).  Compared lowercased and trimmed, as every email column is.  Empty while the
--      sandbox is on means no send reaches anyone.
--  sent_emails_sandbox          BEFORE INSERT on sent_emails, beside sent_emails_require_permission
--      (sql/066):  while the sandbox is on, a row for any other address is refused.  The send pages and
--      the engine leave those addresses out first;  this is the rule that holds whatever the code does.
--      Test sends (email_test_sends) go to the clicking admin and are not sends, so are not checked.
--
-- Reverse with:
--   DROP TRIGGER sent_emails_sandbox ON sent_emails;  DROP FUNCTION sent_emails_sandbox();
--   restore log_settings_change() and trg_log_settings_change from sql/069;
--   ALTER TABLE settings_history DROP COLUMN send_sandbox, DROP COLUMN sandbox_addresses;
--   ALTER TABLE settings DROP COLUMN send_sandbox, DROP COLUMN sandbox_addresses;

BEGIN;

ALTER TABLE settings
    ADD COLUMN send_sandbox BOOLEAN NOT NULL DEFAULT true,
    ADD COLUMN sandbox_addresses TEXT[] NOT NULL DEFAULT '{}'
    -- A NULL element would never match and reads as a mistake;  a CHECK passes on NULL (item 259),
    -- so the test is written to be false for one.
    CONSTRAINT settings_sandbox_addresses_no_nulls
        CHECK (array_position(sandbox_addresses, NULL) IS NULL);

COMMENT ON COLUMN settings.send_sandbox IS
    'While true, sent_emails accepts only recipients in sandbox_addresses (item 317).  Turned off on '
    'production as the last step before the first real send.';
COMMENT ON COLUMN settings.sandbox_addresses IS
    'The addresses a send may reach while send_sandbox is on.  Compared with lower(trim()).';

ALTER TABLE settings_history
    ADD COLUMN send_sandbox BOOLEAN,
    ADD COLUMN sandbox_addresses TEXT[];

COMMENT ON COLUMN settings_history.send_sandbox IS
    'NULL on rows written before 072, not backfilled.';

CREATE OR REPLACE FUNCTION log_settings_change() RETURNS TRIGGER AS $$
DECLARE
    emp_id BIGINT;
BEGIN
    emp_id := current_setting('app.current_emp_id')::BIGINT;

    INSERT INTO settings_history
        (changed_by, default_zip_radius_miles, default_match_radius_miles,
        rentcast_billing_day, rentcast_monthly_quota, listing_freshness_days,
        match_max_age_days, email_cap_days,
        contact_email, schedule_url, from_name, from_email, reply_to,
        drip_max_followups, drip_max_gap_days, storm_states,
        zone_observer_wording_approved, session_max_hours,
        jurisdiction_near_boundary_m, send_sandbox, sandbox_addresses)
    VALUES
        (emp_id, NEW.default_zip_radius_miles, NEW.default_match_radius_miles,
        NEW.rentcast_billing_day, NEW.rentcast_monthly_quota, NEW.listing_freshness_days,
        NEW.match_max_age_days, NEW.email_cap_days,
        NEW.contact_email, NEW.schedule_url, NEW.from_name, NEW.from_email, NEW.reply_to,
        NEW.drip_max_followups, NEW.drip_max_gap_days, NEW.storm_states,
        NEW.zone_observer_wording_approved, NEW.session_max_hours,
        NEW.jurisdiction_near_boundary_m, NEW.send_sandbox, NEW.sandbox_addresses);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- The OF list and the WHEN clause belong to the trigger, not the function.
DROP TRIGGER trg_log_settings_change ON settings;
CREATE TRIGGER trg_log_settings_change
    AFTER UPDATE OF default_zip_radius_miles, default_match_radius_miles,
    rentcast_billing_day, rentcast_monthly_quota,
    listing_freshness_days, match_max_age_days, email_cap_days,
    contact_email, schedule_url, from_name, from_email, reply_to,
    drip_max_followups, drip_max_gap_days, storm_states, zone_observer_wording_approved,
    session_max_hours, jurisdiction_near_boundary_m, send_sandbox, sandbox_addresses
    ON settings
    FOR EACH ROW
    WHEN (OLD.default_zip_radius_miles      IS DISTINCT FROM NEW.default_zip_radius_miles
        OR OLD.default_match_radius_miles   IS DISTINCT FROM NEW.default_match_radius_miles
        OR OLD.rentcast_billing_day         IS DISTINCT FROM NEW.rentcast_billing_day
        OR OLD.rentcast_monthly_quota       IS DISTINCT FROM NEW.rentcast_monthly_quota
        OR OLD.listing_freshness_days       IS DISTINCT FROM NEW.listing_freshness_days
        OR OLD.match_max_age_days           IS DISTINCT FROM NEW.match_max_age_days
        OR OLD.email_cap_days               IS DISTINCT FROM NEW.email_cap_days
        OR OLD.contact_email                IS DISTINCT FROM NEW.contact_email
        OR OLD.schedule_url                 IS DISTINCT FROM NEW.schedule_url
        OR OLD.from_name                    IS DISTINCT FROM NEW.from_name
        OR OLD.from_email                   IS DISTINCT FROM NEW.from_email
        OR OLD.reply_to                     IS DISTINCT FROM NEW.reply_to
        OR OLD.drip_max_followups           IS DISTINCT FROM NEW.drip_max_followups
        OR OLD.drip_max_gap_days            IS DISTINCT FROM NEW.drip_max_gap_days
        OR OLD.storm_states                 IS DISTINCT FROM NEW.storm_states
        OR OLD.zone_observer_wording_approved
                                            IS DISTINCT FROM NEW.zone_observer_wording_approved
        OR OLD.session_max_hours            IS DISTINCT FROM NEW.session_max_hours
        OR OLD.jurisdiction_near_boundary_m IS DISTINCT FROM NEW.jurisdiction_near_boundary_m
        OR OLD.send_sandbox                 IS DISTINCT FROM NEW.send_sandbox
        OR OLD.sandbox_addresses            IS DISTINCT FROM NEW.sandbox_addresses)
    EXECUTE FUNCTION log_settings_change();

-- Fires on every insert into sent_emails (a send, a resume's queue, a drip follow-up).
CREATE FUNCTION sent_emails_sandbox() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM settings s
               WHERE s.id = 1 AND s.send_sandbox
                 AND NOT EXISTS (SELECT 1 FROM unnest(s.sandbox_addresses) AS a(addr)
                                 WHERE lower(trim(a.addr)) = lower(trim(NEW.recipient_email)))) THEN
        RAISE EXCEPTION 'the send sandbox is on and % is not one of its addresses (item 317): see Admin, Email',
            NEW.recipient_email
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER sent_emails_sandbox
BEFORE INSERT ON sent_emails
FOR EACH ROW EXECUTE FUNCTION sent_emails_sandbox();

COMMIT;
