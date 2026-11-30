# Changelog

One section per release, newest first (parking-lot item 289).  A release is a git tag on `main`, made with
`scripts/release.sh`; production runs a tag, never `main` (`docs/deploy.md`).  Numbers are
`vMAJOR.MINOR.PATCH`:  PATCH for fixes only, MINOR for anything new or changed that people will notice (a page, a
setting, a migration), MAJOR for a milestone (`v1.0.0` is the pilot, Phase 6).  The detail lives in
`docs/parking-lot.md` and `docs/decision-log.md`; this names the items.  The repository is public:  nothing here
names a person, an address or a secret.

## v0.13.0

### Added
- RBI's contact database (item 83, `sql/070`):  the admin page's new Contacts tab uploads the in-house contact export,
  previews it, and adds every record to an append-only contacts table, keeping each record's type, account manager,
  priority and notes, while the same upload adds each usable address to the permission list as a service client.  A
  search by address, name or company shows each address's permission and do-not-contact state.  Type is kept, not a
  send rule.  RBI's own domain is rejected; records with a warning typed into a name or the notes are listed on the
  preview for a person to look at.
- The send sandbox (item 317, `sql/072`):  while it is on, the database refuses an email to any address not on its
  short list, set on the admin page's Email tab and logged to the settings history; the send pages say when it is on.
  On by default:  production stays unable to email anyone until it is turned off, the last step before the first real
  send.

### Fixed
- A cell holding several addresses (`a@x.com; b@y.com`) is one address each in the permission list upload and the
  do-not-contact upload (`sql/071`), where before the permission upload rejected it and the do-not-contact upload
  stored it as one string that blocked neither (item 316).  A run-together cell is rejected whole for a person to fix.

## v0.12.0

### Added
- Territory: the day rows under a city (the + button) list each hail size reported that day, smallest first.
  Hail rows only.

## v0.11.0

### Added
- Address Search shows the jurisdiction for the address it found:  the city it falls in (or "Unincorporated"), the
  county, the nearest city or county line, and a warning when it is close to one.  The near-boundary distance is a
  setting on the admin page.  Admins can record the printed jurisdiction book's answer beside it, in an append-only
  log (`sql/069`).  The trial runs on `hail-dev` only:  production has no city boundaries, so it shows "City
  boundaries aren't loaded" and offers no check (item 190, step 1).
- Address Search has a map beside the results, laid out like Territory:  the house, the match radius, the reports
  coloured by hail size, the city and county lines near it, and the radar and hail-likelihood layers for a day picked
  from the days that touched it.  Read only (item 313).

### Fixed
- The admin Settings tab's box headings sit inside their boxes instead of on the top edge (item 312).

## v0.10.0

### Changed
- One active suppression per address, not one row per address:  `sql/068` replaces the UNIQUE constraint on
  `dnc_list.email_norm` with a unique index over active rows.  An address removed from the do-not-contact list can
  now be suppressed again by an upload, a typed entry or a hard bounce, where before the removed row silently blocked
  it; the upload preview counts it as to add, not already listed.  The unsubscribe sync still leaves an address an
  admin removed alone and reports it as a conflict.  `scripts/dnc_copy.sh` follows the new index and stays safe to
  re-run (item 311).

### Fixed
- The host test run no longer fails on `test_version`'s footer tests, which now skip without Flask (item 310).

## v0.9.1

### Fixed
- `scripts/migrate.sh` no longer refuses a brand-new database:  the table PostGIS installs (`spatial_ref_sys`) was
  counted as a hand-built table, so the first `--apply` on `rbi-hail01` stopped before running anything.
  `tests/migrate_check.sh` now starts from a database like a real new one (item 305).

## v0.9.0

Tagged 2026-11-05, the first release, for the first deploy to `rbi-hail01`.  It is everything built on `hail-dev`
through Phase 5c.

### In it
- **Storm data:** the nightly IEM storm-report ingest and archive (Phase 1), zip codes derived on read; NOAA MRMS
  radar layers and NWS warnings (Phase 5b); the CoCoRaHS ingest and the hail-likelihood zones (Phase 5c).
- **Web app:** Storm Days, Territory (map with radar, likelihood and storm-coloured reports), Address Search,
  Activity & Exports, the match page; accounts and roles (Phase 4); the Admin page in tabs.
- **Listings:** RentCast pulls, by storm report or from the hail zones, always a person's click, logged and counted
  against the monthly quota (Phases 3 and 5c).
- **Email:** the Constant Contact send path (preview, review, send, batches, bounce check), the do-not-contact list
  checked at send time, sends by report or by hail-zone level, drip follow-ups, and the template editor (items 202 to
  204, 294).  Rehearsed on test addresses only; no real recipient until items 183, 189 and 96 are settled.
- **Sign-in:** the session cookie is Secure and SameSite=Lax; a sign-in lasts "Sign out after" hours (admin page,
  default 12); five wrong passwords for a name in 15 minutes refuse it for up to 15 minutes; every attempt is
  logged in `login_attempts` (item 299).
- **Operations:** migrations by `scripts/migrate.sh` (item 277), `scripts/status.sh`, versioned static files
  (item 296), the release stamp in the footer (item 289), every package pinned (item 300), and `status.sh images`
  flagging a running container on an old image (item 302), and `migrate.sh` refusing a misnamed migration file by
  name (item 303), and an error page in place of the bare "Internal Server Error" (item 301).
