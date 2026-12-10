# Hail-System — parking lot, carried into Phase 2

Open items deferred rather than dropped. Each carries the reasoning, because
several were argued through at length and the conclusion alone does not survive
the argument being forgotten.

Written 2026-09-11, at the close of Phase 1. Repo is at commit `9d48760` plus
whatever Phase 1's final commits added. Committed to the repository 2026-09-14;
before that it was carried between working sessions by hand, which is the
problem this file now exists to remove.

**Status and layout (2026-10-28, parking-lot sweep; replaces the 2026-09-30 note, item 213).** Every item carries a
`**Status:**` line, and **the status line is the authority, not the section an item sits in.** Statuses in use:
`open`; `open (watch)` (no work attached, a trigger to notice); `open (parked)` (gated on something named);
`accepted` (a decision to live with it, with a **When**); `deferred`; `resolved`; `resolved (residuals)` (shipped,
with named leftover work); `closed` (overtaken by the design, or by decision, with the reference); `merged into <n>`;
`dropped`. (The note that item 202 still read `built` is out of date: it was resolved 2026-10-29.)

Where items sit: items up to 153 are grouped as they stood on 2026-09-30 (Open, Watch list, the parked permits
workstream, the two unnumbered notes, Closed), though some have been resolved in place since. Items filed later are
in two blocks of their own, in filing order and of any status: 154 to 239 after the Watch list, and 240 on after
the Closed section. Items are never moved or renumbered. Items 128 and 131 were informational and moved to
`docs/decision-log.md` (2026-09-30 entries); their numbers are left vacant.

To list what is open: `grep -n '^\*\*Status:\*\* open' docs/parking-lot.md` (add `accepted` and `deferred` for
everything with a trigger still live).

---

## Read these first

**`docs/decision-log.md` is the authority.** `docs/hail-consolidated.md` and
`docs/data-sources.md` are derived summaries and have drifted in *both*
directions — `data-sources.md` once lagged four days behind a settled decision,
and `hail-consolidated.md` §7 once described a code fix that had not been
written. When they disagree with the log, the log wins.

This cost more time than anything else in Phase 1: a finding was re-derived
from scratch because it was read out of `data-sources.md` rather than the log,
where it had been recorded four days earlier.

---

## Open — items needing work

*Counted 2026-11-13 across the whole file, by status line (310 items): 19 `open`, 26 `open (watch)`, 24 `open (parked)`, 16 `accepted`, 1 `deferred`; 187 `resolved`, 21 `resolved (residuals)`, 5 `closed`, 2 `merged`, 9 `dropped`. This block holds only items up to 153; later items are in the two "Filed" blocks.*

## 3. The base image is on an EOL operating system

**Status:** resolved 2026-10-30

`postgis/postgis:16-3.4` is built on Debian bullseye, which went EOL
2026-09-07. The day after, the loader build began failing on expired apt
`Release` metadata; `apt-get -o Acquire::Check-Valid-Until=false update` is the
workaround now in `docker/loader.Dockerfile`.

This is standing, not a one-off. Every `postgis/postgis` tag checked — `16-3.4`,
`16-3.5`, `17-3.5` — is still bullseye-based, so there is no clean fix by
changing tags. The pinned client package (`postgis=3.5.2+dfsg-1.pgdg110+1`,
`pgdg110` = Debian 11) has to be bumped in the same move whenever upstream
rebases.

Risk is narrow but real: the container has no published ports and sits on an
internal Docker network reachable only by two other containers, so the attack
surface is the Postgres protocol from inside `hailnet`, not the Debian
userland. Options are the alpine variant, building from `postgres:16-bookworm`
plus the PostGIS extension, or waiting for upstream.

**When:** before RBI deployment. Not acceptable to ship to a box on a company
network and forget.

**Gate, 2026-09-30:** recheck when the production machine is set up; its hardware is still pending receipt. Not a Phase 5 fix. Verified 2026-09-30 that the running `postgis` container still reports Debian 11 (bullseye) and that `docker/loader.Dockerfile` still carries the workaround. The `web`, `app` and `ingest` images are `python:3.12-slim` and are not affected; the registry was not checked for a newer upstream tag.

**Update 2026-10-02.** A from-scratch `loader` build (`--no-cache`) has not been
run since the base's EOL date. The 2026-10-02 `docker compose build loader` hit
the layer cache throughout, so whether the `Check-Valid-Until=false` workaround
still builds against the current bullseye repos is untested. Expect to find out
when the production box builds the image; a failure there is this item's risk
arriving, not a new one.

**Gate, 2026-10-28 (sweep).** The production hardware arrived and passed acceptance 2026-10-20; the
VM `rbi-hail01` is created but not started, with no Docker on it (CLAUDE.md). Recheck when it gets
Docker. Verified the same day: the `postgis` container still reports Debian 11 (bullseye), and
`docker/loader.Dockerfile:18-22` still carries the `Check-Valid-Until=false` workaround and the
`pgdg110` pin. The **When** is unchanged.

**Update 2026-10-30.** "No clean fix" no longer holds. `postgis/postgis:16-3.6` (built 2026-10-26) is on Debian 13
trixie, PostgreSQL 16.15, PostGIS 3.6.4; `16-3.5` is still bullseye. Tested in a throwaway on a copy of `hail-dev`:
schema identical through 063, both suites pass, 25,384 `address_key` values identical, 150 days of likelihood zones the
same to rounding. Plan: move before the production database is created. `hail-dev` needs a backup, the extension upgrade
and a `REINDEX` (glibc collation 2.31). **When:** before `rbi-hail01`'s database is created.

**Resolved 2026-10-30.** `hail-dev` moved to `postgis/postgis:16-3.6` in place: cold backup of the volume, then
`postgis_extensions_upgrade()`, `REINDEX`, and the collation version refreshed from 2.31 to 2.41. The `Check-Valid-Until`
workaround is gone and the client pin is `3.6.4+dfsg-2.pgdg13+1`. Afterwards: schema identical to a fresh build through 063,
both test suites pass, row counts unchanged. The production VM starts on `16-3.6`. Decision log 2026-10-30.

## 9. The absence query has no schedule and nowhere to alert

**Status:** resolved (residuals) 2026-10-02

Ingest health is an **absence** query, not a status query:

```sql
SELECT max(finished_at) FROM ingest_runs
 WHERE run_mode = 'nightly' AND run_status = 'complete';
```

Older than ~30 hours is the alert. A status column cannot express this: a
crashed run leaves `running` forever and reads as healthy-in-progress, and a
run that never fired leaves no row at all.

`OnFailure=` catches a run that failed. **Nothing catches a run that never
fired**, which is the failure the system cannot report about itself. The
systemd units deliberately omit `OnFailure=` because there is nothing to notify
yet.

Also note the alert condition on skips was **inverted** from an earlier draft:
`rows_skipped > 0` fires during normal operation — the unquoted-comma CITY rows
recur — so it would be muted. The condition worth alerting on is a sustained or
sudden rise.

**When:** when there is a notifier. Irin is the intended destination; nothing
is wired up and no alert fires today.

**Resolved (residuals) 2026-10-02.** The absence query is built and shown.
`ingest.fetch_health()` takes the age of the last completed nightly
(`max(finished_at)` where `run_mode = 'nightly'` and `run_status = 'complete'`)
against `INGEST_STALE_AFTER` (30 hours, `tuning.py`), and `_ingest_health.html`
on the Recent Storm Days page reads "Ingest OK", "Ingest STALE: no nightly has
completed in N hours", or "no nightly run has ever completed". **Residual:**
nothing pushes it. Someone has to open the page, and a dead box shows no banner
at all. **When:** revisit once there is a notifier (Irin was the intended
destination). The note above about the inverted skip condition still stands.

**Update 2026-11-06.** `rbi-hail01` now runs the nightly jobs, and still nothing pushes a failed or missing run: the
Storm Days banner and `scripts/status.sh` (which exits non-zero) need someone to look. Irin was the intended
destination, but its future is uncertain. The developer may set up a small VM to monitor the RBI machines internally.
Whatever monitors them should run `scripts/status.sh` on `rbi-hail01` (or an equivalent check) and alert on a non-zero
exit, so a dead VM or a job that never fired is noticed. **When:** with the monitoring decision, and before the pilot
(Phase 6), whose done-when is a month without intervention.

## 11. Hail size names for email templates

**Status:** dropped 2026-10-28 (developer decision, parking-lot sweep)

StormerSite renders hail as *"Golf Ball"*, *"Half Dollar"*, *"Ping Pong"*
alongside the inch measurement. An agent reads 1.75″ fine; a homeowner says
"golf ball sized."

`report_types.mag_unit` already distinguishes inches from mph, so the mapping
has somewhere to live. The email wording rule stands: the message claims a
**report**, never damage.

**When:** Phase 5, when templates are written.

**Dropped 2026-10-28.** The templates were written (`ef4eeb2`) and show hail in inches only:
`hail_size` comes from `hail_label` (`hailsys/email/render.py:131`), which goes through
`hailsys.formatting.magnitude` (see item 16). Asked in the sweep whether to add the names, the
developer said no.

## 15. Does the frequency cap have a hard floor?

**Status:** accepted 2026-11-02

Decided in principle: a short window nobody can click past, plus a soft
warning above it. The actual numbers are unset, and the hard floor needs
enforcing in the database rather than the application, or it is not really a
floor.

**Depends on item 14** — the settings table is where the window value would
live.

**When:** Phase 5, when sending is built. *(`database-schema.md`, open
question 5)*

**Input from item 121, 2026-10-02.** Measured against the real data, sending per
storm over six weeks of HAIL sums to 5,628 agent-sends against 3,259 distinct
agents if consolidated: about 42% fewer. The cap should be designed around
windows of agents, not per-storm counts, and a consolidated email still has to
name the storm day(s) it refers to (the un-addressed half of item 106).

**Checked 2026-10-13.** The numbers are no longer unset: `email_cap_days` is a setting (14) on the
Admin page with its change history, and the send list drops a realtor emailed in that window
(`within_cap`), with a visible override on the send screen. That is the soft half. The hard half
is not built: the override is an application choice, and nothing in the database refuses a second
email to a realtor inside the window. **Still open** for that reason. **When:** before the override
is used on a real send, or if a duplicate email is ever reported.

**Accepted 2026-11-02 (developer):** no hard floor beyond `email_cap_days` (14) and its visible override on the send
screen. **When:** before someone other than the developer sends.

## 16. Merge field vocabulary — where is it stored?

**Status:** resolved 2026-10-08 (decided: in code, not a table)

Established that the merge-field list for email templates should be reference
data, not a hardcoded list, but it is not yet designed. Likely a small table:
placeholder name, source expression, whether it's required.

**When:** Phase 5, when templates are written — same phase as item 11 (hail
size names), which needs the same table. *(`database-schema.md`, open
question 6)*

**Resolved 2026-10-08 (`ef4eeb2`).** The vocabulary is `ALLOWED_VARS` in `hailsys/email/render.py`.
A template is checked against it when it is saved (`validate_template`), which rejects any
placeholder not on the list, so a typo cannot reach a recipient. A table was not needed:
every placeholder is tied to code that supplies its value, so a row without code behind it
would be a placeholder that cannot be filled. A placeholder is added by changing that list
and the code together. (Item 11, hail-size names, did not need the table either; hail size
goes through `hailsys.formatting.magnitude`.)

## 19. Does outreach ever fall back to the office email when an agent has none?

**Status:** resolved 2026-10-02 (decided: no)

`listingAgent.email` is frequently missing; `office_email_norm` and
`list_office_email_norm` exist so a batch can be pre-flighted against
`dnc_list` either way. Whether we would ever *send* to an office address is
unsettled.

Suppression already handles this correctly — the check runs against the
address actually used, not against a person, so a suppressed `info@` inbox is
safe by construction. **The frequency cap does not:** fifteen agents at one
brokerage with no email of their own all resolve to a single `info@` inbox,
each with its own `realtor_id`, so a per-realtor cap counts fifteen separate
sends and the shared inbox receives fifteen emails from one batch — and a
shared inbox is the least tolerant recipient on a list.

If this is ever built, two things change: the cap needs a per-address window
alongside the per-realtor one, and `send_log` needs to record whether the
recipient was a person or an office. Without that column, `realtor_id`
quietly stops meaning "who we emailed" and starts meaning "who this was
about" — a different fact under the same name.

**When:** Phase 5, when sending is built. *(`database-schema.md`, open
question 9)*

**Resolved 2026-10-02: decided, no.** Outreach never falls back to an office
address. A realtor with no email of their own gets no email. The only address
used is the agent's own listed email, even if that is a shared inbox the agent
chose to list. So the per-address frequency window and the person-or-office
column in `send_log` that this item described are not needed. Checked
2026-10-02: no email is shared by more than one `realtors` row (9,163 rows, all
with an email), so the shared-inbox cap problem is absent from the data today.
**Not enforced anywhere yet:** the Phase 5 send path must use the agent address
only and never an office one. `office_email_norm` stays in use for the
suppression flag only. Revisit if the decision changes.

## 26. PDF export with table and map

**Status:** open (parked) — gated on Phase 6

Depends on how the map got built; the three options are a headless-browser
print, a server-side static map render, or a `@media print` stylesheet.

**When:** after the map.

**Re-gated 2026-09-30:** PDF export is a Phase 6 item. No PDF code exists (checked 2026-09-30; the only hit is Leaflet's own `@media print`).

## 27. CSV header labels

**Status:** dropped 2026-10-02

`"Closest Report (mi)"` / `"Farthest Report (mi)"` (0 = inside the zip),
`mag_unit` folded into the magnitude values, timestamps as
`MM-DD-YYYY HH:MM:SS`. Applies to both the CLI and web exports, since they
share `ZIPS_COLUMNS`.

**Scope grown, 2026-09-26.** This item's text describes only the original
zip export. There are now five: the zip export, per-storm matched listings,
the bulk matched-listings export, the realtor list, and whatever `sql/024`/
`025`'s work eventually surfaces in a properties-facing export — all
sharing the same raw-column-name convention (`report_text`,
`max_magnitude`, `agent_dnc`, and so on). Fixing this is a wider job now
than when it was filed against one export.

**When:** before the PDF.

**Dropped 2026-10-02.** The developer reviewed the CSV headers and decided they
are fine as they are. Nothing was changed: the raw column names
(`report_text`, `max_magnitude`, `agent_dnc` and so on) stay across all the
exports. Revisit only if someone outside the developer starts reading the files
and the names get in the way, or when the PDF (item 26) is built and needs
display labels.

## 29. Extract the repeated filter parsing

**Status:** resolved 2026-09-18

Five routes now duplicate the `days`/`type`/`actionable` parsing block.

**When:** next time a route needs it.

**Found resolved 2026-10-02.** The description was stale. `854f5bc`
(2026-09-18) added `_window_from_args()` and `_actionable_from_args()`, each now
called from 8 places in `views.py`. What is left is the one-line
`request.args.get("type") or None` read (11 sites), accepted: extracting a
single `.get()` saves nothing. `storm_matches()` (`views.py:299`) reads
`actionable` itself because its default differs (on until the form is
submitted), so it is not a duplicate. Found by the 2026-10-02 sweep (item 154).

## 30. Bind-mount `hailsys/` into the `app` service

**Status:** resolved 2026-10-02

So one-off checks reflect the working tree rather than the last build. Cost
us time twice.

**When:** soon; dev-only.

**Findings, 2026-10-02.** Checked before changing anything. (1) Nothing runs
`app` unattended: both systemd units run `ingest`, and the only references to
`app` are `docs/command-ref.md` and `scripts/verify_zip_distances.py`'s
docstring, so it is safe to make `app` read the working tree; `ingest` must stay
baked (its timers should run a known artifact, `command-ref.md`). (2) **The
existing `./hailsys/web/static:/app/hailsys/web/static` mount (`9c566a0`,
2026-09-16) is read-write on purpose:** `scripts/build_coverage_geojson.py` and
`scripts/build_colorado_counties_geojson.py` write their GeoJSON into
`hailsys/web/static/` through `app`. A new `./hailsys:/app/hailsys:ro` mount
would make those writes fail unless that more specific read-write mount stays in
place, so it has to be kept, not replaced. (3) `scripts/` is baked into `app` too
and `verify_zip_distances.py` already works around it with `-v`; mounting
`./scripts:/app/scripts:ro` as well makes that workaround unnecessary. Proposed
and not yet applied: add the two read-only mounts to `app` and keep the static
one.

**Resolved 2026-10-02.** `app` now mounts `./hailsys:/app/hailsys:ro` and
`./scripts:/app/scripts:ro`, and keeps its read-write
`./hailsys/web/static` mount on top (the GeoJSON builders write there).
**Verified** with code written after the `app` image was built (2026-09-29):
`hailsys.web.jobs.PullInProgress` and `hailsys.rentcast.pull.create_pull` are
both visible through `app`, and a `touch` and `rm` in `hailsys/web/static`
succeeds. A first check ("does `jobs.py` exist") would have passed on the baked
image too, and a first edit left out the `hailsys` line; both were caught by
testing for a symbol that only the working tree has. `ingest` is unchanged and
still baked, on purpose. Not applied to the production box.

## 32. `StrictUndefined` in the Jinja environment

**Status:** resolved 2026-10-02

Missing template variables currently render blank rather than raising,
which has produced two silently-wrong pages.

**When:** soon.

**Resolved 2026-10-02.** `create_app()` sets
`app.jinja_env.undefined = StrictUndefined`. Every page was loaded with the
setting on and none raised `UndefinedError`; a March storm was pulled
end to end. Which two pages were silently wrong before is not recorded.

**Regressions found after resolving, fixed the same day.** The first
walk-through loaded every page, but only in one state each, and `StrictUndefined`
fails on a path, not a page. Three misses followed:
- `base.html` tested `session.emp_id`, undefined for a visitor with no session,
  so `/login` returned a 500 when signed out. Fixed with `session.get('emp_id')`.
- `/admin/` returned a 500 on every plain GET: `_render_admin()` passed
  `form={}` and the add-user form reads five keys from it. Fixed with
  `EMPTY_USER_FORM` in `admin.py`.
- `/search` with no address returned a 500: the blank-form render in
  `search.py` omitted `raw` and `outcome`. Fixed by passing `raw=""` and
  `outcome=None`.

The common shape is a variable that one code path never passes. A page-by-page
click-through does not find it; each form needs its GET, its error-POST and its
empty state, and signed-out pages need their own pass. Whenever the template
environment gets stricter, check those states, not just the pages.

## 34. A favicon

**Status:** resolved 2026-10-02

To stop the 404 on every page load.

**When:** whenever.

**Resolved 2026-10-02.** `base.html` links the existing RBi logo
(`static/images/RBi Logo - Black with Blue Highlights.png`, 1243x599) as the
icon, so every page that extends it stops requesting `/favicon.ico`. The logo is
about 2:1 and a favicon is square, so it scales down small; a square export
would read better in the tab, but no such asset exists. Not filed as an item.

## 43. Test scripts attribute to `emp_id 1` (system) by accident

**Status:** resolved 2026-10-02

`scripts/test_match.py`, `scripts/test_rentcast_pull.py` default `--emp-id
1` in their own usage examples — the bootstrap system account, not a real
operator. Harmless for a one-off manual check, but worth making a
deliberate choice (a dedicated test user, or a required flag with no
default) rather than a convenient accident that could get copied into
something that matters.

**When:** cleanup.

**Partly resolved 2026-09-23.** `scripts/test_match.py`'s usage example now
uses `--emp-id 2` and says why 1 is wrong. `--emp-id` was already a required
flag with no default there. `scripts/test_rentcast_pull.py` was not checked.

**Still partly open, 2026-09-24.** `scripts/test_rentcast_pull.py`'s usage
example still shows `--emp-id 1`. The flag itself is required with no
default, so this is the example text only. `test_match.py`'s example was
fixed 2026-09-23.

**Resolved 2026-10-02.** `scripts/test_rentcast_pull.py`'s usage example now
uses `--emp-id 2` and carries the same note as `test_match.py`. Both scripts
require the flag with no default, and both examples name a real operator. No
guard refuses `--emp-id 1`: nothing has been attributed to it since 2026-09-18,
and a required flag was the item's own bar. Past rows are not rewritten:
`emp_id 1` holds 4 `api_pulls` (all 2026-09-18) and 3,353
`storm_listing_matches`. Where those matches came from is not recorded.

## 45. Rebuild step belongs in the verification loop

**Status:** resolved 2026-10-02

Companion to the already-filed "Nothing rebuilds automatically" entry
(2026-09-18): that entry names the failure mode, this item is the standing
todo to make a build-and-recreate step a checklist item — or a script —
rather than something that has to be remembered fresh each audit.

**When:** process improvement, no deadline.

**Update 2026-10-02.** The documentation half exists: `docs/command-ref.md`,
*Which services see your edits*, and the conventions line in `CLAUDE.md`. No
script or checklist step does the rebuild yet, which is what this item asks for.

**Findings, 2026-10-02.** Measured how stale the baked images are. Built:
`ingest` 2026-09-24 20:13Z, `app` 2026-09-29, `web` 2026-09-30, `loader`
2026-09-09. About 40 files under `hailsys/` and `scripts/` have changed since the
`ingest` build, almost all web files `ingest` never imports. Of the ones it does
import (`hailsys/iem/*`, `hailsys/logconfig.py`, `scripts/iem_*.py`), the only
change is a comment in `logconfig.py` (`b99749e`); `tuning.py` gained a constant
`ingest` does not use (`0a2052d`). **So the nightly timer is behind the tree but
running functionally current code**, which is the case `command-ref.md` calls
deliberate and is why this was never a bug until it was checked. The check that
produced that answer was done by hand, with `git log --since=<image build time>`
over `ingest`'s import paths. Once item 30 is done, `app` stops needing rebuilds
and `ingest` is the only service whose baked code can drift; `web` and `app` need
a rebuild only when `requirements.txt` or a Dockerfile changes. Proposed, not yet
built: have `scripts/status.sh` print, per image, whether anything its code or
build depends on has changed since it was built, so staleness is visible without
anyone remembering to look.

**Resolved 2026-10-02.** `scripts/status.sh images` (also part of `all`, and it
never affects the exit status) prints, per image, when it was built and whether
commits made since, or uncommitted edits, touch anything it depends on, naming
the files. `ingest` depends on its import closure (`hailsys/iem/`,
`hailsys/logconfig.py`, `scripts/iem_*.py`, `requirements.txt`, its Dockerfile),
`web` and `app` on `requirements.txt` and `docker/app.Dockerfile` only (item 30
made their code live), `loader` on its Dockerfile. First run: `ingest` STALE for
`hailsys/logconfig.py` (a comment, so harmless), `app` and `web` OK, `loader`
STALE for its Dockerfile, which is a false positive: that edit was built at
20:16Z and committed at 22:01Z (item 101), and the check compares commit times.
`docs/command-ref.md` and `CLAUDE.md` now say only `ingest` runs baked code.
**A doc error found on the way:** `command-ref.md` said `ingest` imports
`db.py` and `tuning.py` and so goes stale on any change in the package; loading
both scripts shows it imports only `hailsys.iem.common`, `hailsys.iem.parse` and
`hailsys.logconfig`. Corrected. **Residual:** the ingest path list is a copy of
that closure and goes stale if ingest gains an import; the script's comment
carries the command to re-derive it.

## 51. Concurrent pulls by two users on one storm — duplicate spend

**Status:** resolved (residuals) 2026-10-02

Nothing stops two people clicking Pull on the same storm day within
seconds of each other; both would spend real RentCast calls for the same
zips. Low risk at five known users, but a real gap if headcount grows.

Since 2026-09-25 the storm list's Status cell doesn't offer "Pull again"
while a pull is running, which removes the easiest way to do this from that
page. The server still doesn't refuse a second pull, and two people can still
click Pull within seconds of each other.

**When:** low priority at current headcount.

**Resolved (residuals) 2026-10-02.** `sql/033` adds a unique partial index,
`api_pulls_one_running_per_storm` on `(storm_date, report_text)` where
`api_status = 'running'`, so the database refuses a second running pull for a
storm however the race falls. The pull's `api_pulls` row is now created in the
request (`create_pull()` in `rentcast/pull.py`, called from `start_pull()` in
`web/jobs.py`) before the thread starts, so a second click gets an immediate
message ("already running, started by NAME at HH:MM. Nothing was pulled.") and
spends nothing. Stale `running` rows for the storm (older than
`PULL_STALE_AFTER`) are cancelled in the same transaction first, so a pull whose
thread died cannot block its storm. If a pull thread crashes before `run_pull`
sets a final status, the row is marked `failed`. See `docs/decision-log.md`,
"One running pull per storm, enforced by a unique index".

**Verified:** `sql/guard_test.sql` passes 24 of 24 (the 18 existing checks plus
6 for the index: a second running row for the same storm is refused, another
type or a finished row is fine, cancelling frees the storm). With a fake
`running` row for 2026-10-02 HAIL on `hail-dev`, the confirm page was submitted;
afterwards no second `api_pulls` row and no `api_call_log` rows existed for the
storm and the web log had no errors.

**Residuals:** (1) the happy path through the new code, a real pull's thread
starting and `pull_id` handed to `run_pull`, has not been run end to end; the
next real pull is its test, watch `docker compose logs -f web` and expect
exactly one `api_pulls` row reaching `complete`. (2) The "already running" flash
was not observed by the person who ran the check. (3) Manual-zip pulls
(`storm_date NULL`) are outside the rule; only `scripts/test_rentcast_pull.py`
makes them. (4) A pull running longer than `PULL_STALE_AFTER` (10 minutes) could
be cancelled by a second click; a normal pull is far shorter. (5) Not applied to
the production box. Related: item 102.

## 53. Zero test coverage under `hailsys/web/`

**Status:** resolved 2026-11-02

Of the 100 test cases in `tests/`, 88 cover `hailsys/iem/` and the ingest
scripts, and 12 (`tests/test_formatting.py`, 2026-09-22) cover
`hailsys/formatting.py`, the magnitude formatter. That is the first test file
for code the web app calls, but it sits outside `hailsys/web/`: nothing
exercises views, auth, the query modules the web app calls, or the filter's
registration in `create_app()`. Two of an earlier phase's own bugs
(`storm_matches()` passing the wrong keyword name, `login()` reading
`last_login_at` before it was selected) are exactly the shape a test would
have caught before a live check did.

**When:** open since Phase 2; no deadline set.

**Update 2026-10-02.** The suite is now 128 tests: `test_iem_parse` 48,
`test_iem_common` 23, `test_workstate` 19, `test_iem_backfill` 14,
`test_formatting` 12, `test_iem_ingest` 7, `test_activity_csv` 5. Two new files
touch code the web app calls (`queries/workstate.py`, `queries/activity.py`),
still none under `hailsys/web/`: views, auth and admin are unexercised. The gap
has now cost more than the two bugs above: switching Jinja to `StrictUndefined`
(item 32) surfaced three 500s no test could see (`/login` signed out, `/admin/`
on a plain GET, `/search` with no address), found by hand after the change.

**Checked 2026-10-13.** The suite is 493 tests. The send screens are covered by
`test_send_screen` (70), `test_send_jobs` (19) and `test_cc_sync_route` (11, `POST /cc/sync` and
`GET /cc/`), which sign in by writing the session and stub every route that could write. Still
with no test that reaches them: `/admin`, `/pull` and `/match`, `/search`, `/exports`,
`/territory`, `/activity`, `/account` and the storm pages. `/login` is touched only as a
signed-out redirect. Not closed, because the older half of the gap is the one that has already
cost bugs. **When:** before any of those screens is changed again.

**Measured 2026-10-28 (sweep).** The 19 test modules that drive the app through Flask's test client
were run under a scratch wrapper that records the URL rule of every request (Flask's `request_started`
signal; no product code touched): 683 tests, 13 errors (the `hail_admin`-only modules, item 241).
**53 of the app's 81 routes are reached by at least one request** (reached includes a request that was
refused or redirected). The 28 never reached: `/login`, `/logout`, `/account/password`, `/activity`,
`/activity.csv`, `/exports`, `/exports/matches.csv`, `/exports/realtors.csv`, `/export.csv`, `/search/`,
`/pull`, `/match`, `/storms/banner`, `/storms/matches`, `/storms/matches.csv`, `/storms/state`,
`/storms/zips`, `/admin/users` and its five actions (`boot`, `deactivate`, `password`, `reactivate`,
`role`), `/admin/boot-all`, `/admin/dnc/discard/<token>`, `/cc/connect`, `/cc/callback` and `/cc/refresh`.
`/admin`, `/territory`, `/pull/estimate` and the map routes, unreached on 2026-10-13, are now reached. A
smoke test (sign in as each role, GET each unreached GET route, check for no 500 and the right refusals)
would cover about half the list; it was proposed and not written. The **When** above stands.

**Resolved 2026-11-02.** Re-measured: the suite still reached 53 of 81 routes, the same 28 missing as on 2026-10-28.
`tests/test_web_smoke.py` (7 tests) reaches the 28: each page signed out, then as viewer, sender and admin, with the
right status and content type; each action refused for a missing CSRF token, signed out and for every role that may not
use it; login with a wrong password and logout run whole. Nothing is written (row counts are checked) and nothing outside
is called. Measured again afterwards: 81 of 81 routes reached, 2,668 tests passed. What is left is item 286.

## 55. Duplicate properties from RentCast address variants — one lot, two emails

**Status:** resolved (residuals) 2026-10-13 (`3df2ae5`). Residuals: Part 2 (unit plus shared agent) deferred; the `key_emailed` same-day condition untested, accepted (see the last status paragraph). Status line reworded 2026-10-28 (sweep); it read "built 2026-10-13, one gap accepted", which is not in the header's vocabulary.

RentCast's `id` is derived from the address string, so a formatting change
upstream mints a new id for the same building (`docs/data-sources.md`). Two
`properties` rows for one lot can each carry a listing and an agent, produce
two matches, and lead to two emails about one property, possibly to two
different people. *(At the time this was filed, an exact check on
lower-cased `address_1`, `address_2` and zip found no duplicates in the 508
properties then in the table — since superseded, see below: absence there
was never evidence, exact match can't see "St" versus "Street", and at
16,407 properties the duplicates are real.)* Needs a dedupe rule — likely
address normalization or coordinate proximity plus unit — decided before
the first send.

**When:** Phase 5, before any email goes out.

**Measured 2026-09-24: 186 candidate pairs.**
```sql
SELECT count(*) FROM properties a JOIN properties b
  ON a.rentcast_id < b.rentcast_id
 AND ST_DWithin(a.geom::geography, b.geom::geography, 25)
WHERE a.year_built IS NOT DISTINCT FROM b.year_built;
```
**Distance is not what tells them apart.** 17 Clover Cir and 17 W Clover Cir
are a real duplicate at about 5.5 m apart: same agent, same year, $2,500 apart.
Distinct apartments sit 2.2 m apart. Proximity is only a pre-filter; the test
is **address normalization**:
- **Directional position:** N Wordsworth / Wordsworth N.
- **Suffix conflicts:** Superior Dr / Superior St at one point.
- **City aliases:** Security Widefield / Colorado Springs.
- **Truncation:** Drummond S.

**Apt and Unit stay distinguishing.** **Lot** is a duplicate when a no-Lot
record exists at the same address, and distinguishing when every record has
one: 205 N Murray Blvd has 13 legitimate lots at a single point. Still Phase 5,
before sending: an agent must not get two emails about one house. Related:
item 100, where shared points are *not* duplicates.

**The address-normalization key is built and live, 2026-09-28** (`sql/024_
address_key.sql`, `905895b`). `properties.address_key` via PostGIS's
`address_standardizer`: house number, directional (prefix or suffix
collapsed to one slot, position made irrelevant per the finding above),
street name, suffix, unit, zip — city deliberately excluded, exactly because
of the "Security Widefield / Colorado Springs" case already found here.
Backfilled: 16,237 of 16,407 properties keyed, 170 `NULL` at the time (287 of 25,219 as of 2026-09-30) (no house
number — vacant land, `TBD` roads, and rural addresses with a road number
after a comma that don't parse one either). Verified: every stored value
matches a fresh call, zero mismatches across the full table; `hail_app` can
call the function itself (needed a grant on `address_standardizer`'s
`us_lex`/`us_gaz`/`us_rules` lookup tables, missing in the first version of
the migration, added after review before being relied on).

**It's already finding real duplicates: 21 `address_key` groups, 42
properties.** Sampled and confirmed genuine — the same street address under
two different RentCast-supplied city labels, the exact pattern this item
already flagged:
```
10720 Briarglen Cir, Highlands Ranch, CO 80130
10720 Briarglen Cir, Littleton, CO 80130

1104 Hallam Ave, Colorado Springs, CO 80911
1104 Hallam Ave, Security Widefield, CO 80911
```
This is narrower than the 186 candidate pairs from the proximity check
above — exact-match on the normalized key, not a distance threshold, so it
won't catch two records that are the same house but where the standardizer
parses one input differently due to noise. Not compared against the 186
directly yet.

**Re-measured 2026-09-26, current figures, replacing the stale ones
above: 21 duplicate groups, 42 properties, every group a clean pair** (the
508-property, zero-duplicate finding at the top of this item was accurate
when filed and is now superseded — 16,407 properties, not 508). Every
group inspected by hand; **three causes, confirmed, not guessed:**
- **Directional position** — `4518 N Wordsworth Cir` / `4518 Wordsworth Cir N`.
- **City disagreement within one zip** — the large majority of the 21
  (Highlands Ranch/Littleton, Colorado Springs/Security Widefield,
  Brighton/Thornton, Denver/Lakewood, Denver/Wheat Ridge, Arvada/Golden,
  Castle Pines/Castle Rock, and more), all the same RentCast
  municipal-boundary variance the key was built to route around.
  `8557 Highway, 86, Kiowa` / `8557 State Hwy, 86, Kiowa` was recorded
  here as the same cause one level down — a name/suffix spelling
  difference the standardizer resolves to the same parsed street.
  **Correction, 2026-09-29: this characterization was wrong, resolved by
  re-checking after `027` ran.** The pair's pre-fix key (`8557||86||80117`)
  is gone from the table, confirming `027` fixed it — but the pair still
  collides under its corrected key, `8557||86|||80117`. There's no street
  name here for the standardizer to resolve two spellings of:
  `address_standardizer` drops "Highway"/"State Hwy" entirely for a rural
  route address, leaving only the house number and the bare route number.
  Not a coalesce artifact and not a spelling match — a fourth, distinct
  cause (see below).
- **A stray leading colon on one record** — `: 6637 E 149th Ave, Thornton,
  CO 80602` versus `6637 E 149th Ave, Thornton, CO 80602`, otherwise
  identical. A RentCast data artifact, not an address-format issue. Still
  present, unaffected by `027` (decision log, 2026-09-29) — still
  unexplained.

**Re-measured 2026-09-29, after `027` ran: 50 duplicate groups, 100
properties.** `properties` itself grew from 16,407 to 25,219 rows over the
same period, so a larger duplicate count is expected on its own; the 50
have not been diffed group-by-group against the earlier 21 to confirm all
of them are still intact inside it. All 50 inspected, not sampled — four
causes now, the fourth new:
- **39** city-label disagreement within one zip (as above).
- **7** directional position, same city both times (as above).
- **3** — **new cause: rural highway/route addressing.** The Kiowa pair
  above, plus two more in Peyton (`10985 E Hwy, 24` / `10985 E Us Hwy, 24`
  and `21295 E Hwy, 24` / `21295 E Us Hwy, 24`) — confirms this is a real,
  recurring pattern, not a Kiowa-only quirk.
- **1** the stray-leading-colon record, still the same pair from
  2026-09-26.

**A fourth, currently dormant risk, checked and recorded, not guessed:**
31 of 16,407 addresses carry both a prefix and a suffix directional
(`1280 W Oxford Ave S`, real Centennial/Littleton/Englewood street names,
not errors) — `address_key`'s `coalesce(predir, sufdir)` keeps the prefix
and drops the suffix for these. Checked whether this has caused an
incorrect merge: **it hasn't** — none of the 31 currently share a key with
a different address. See `docs/decision-log.md`, "Address identity: parsed
components, not string cleaning."

**Dedup stays at send time, per the original design.** `storm_listing_
matches` points at `listings`, not `properties` — a match is already keyed
to a specific listing by the time it exists, so deduplicating properties
earlier (at match time) would mean rewriting what a match points at, not
just filtering what's shown. The 21 existing pairs are **deliberately left
unmerged** for now — `address_key` exists precisely so a future send-time
step can collapse them into one email, not so today's pull or match
pipeline treats them as one property already.

**Still not done:** nothing reads `address_key` yet. It exists and is
populated, but the matcher, the match page, and the CSV exports still treat
every `properties` row as distinct — an agent can still get two emails about
one house today. Also open: whether Lot 13-at-one-point stays correctly
undeduplicated once this key is actually wired into anything (its own
`unit` field, not `address_key` alone, is what has to keep those distinct).

**Partly resolved, 2026-09-29 (decision log, "Item 55: send-time dedup,
scoped to what the data supports"): Part 1 decided, Part 2 deferred.**
Send-time grouping by exact `address_key` (one email per key, a
`DISTINCT ON`) is the agreed design — measured on the current 50
duplicate groups / 25,219 properties and one real storm (656 matched
properties, 654 distinct keys). Still not wired into the matcher, match
page, or exports — "still not done" above still holds. The broader
unit-plus-shared-agent case (126 groups) is designed but deliberately not
built; revisit only if a duplicate email is actually reported. No suffix
merging, ever — decided, not deferred, because a same-zip suffix
disagreement could be a genuine distinct street.

**Status, 2026-10-13: built, one gap accepted.** Send-time dedup (Part 1) is in
`hailsys/queries/sendlist.py`; the matcher, the match page and the CSV exports still treat every
`properties` row as distinct, by design (dedup stays at send time, above). Part 2 (unit plus
shared agent, 126 groups) stays deferred. What was built:
- **One event per house per Denver storm day.** Hits that share an `address_key` on one day are
  one event, whichever listing row they came through; their `match_ids` merge, so every match
  still gets its own `send_log` row. The event shows the address of the best-ranked listing
  (most recently seen, then lower `listing_id`). A NULL key never merges (287 of 25,362
  properties have none).
- **One agent per house.** Of the agents still eligible for one house on one day, only the
  best-ranked is emailed; the others are counted as `duplicate_address`. This runs after every
  other rule, so an agent another rule would have dropped (DNC, cap, and later the eligibility
  gate of item 189) cannot take the house away from one who can be emailed.
- **A house already emailed that day is dropped** (`key_emailed` in the SQL, also
  `duplicate_address`, checked after `already_emailed` and before the DNC rule), so the losing
  agent is not picked up by the next send. Failed sends do not count.
- **Measured 2026-10-13** on 50 duplicate groups (104 listing rows): 22 had no live matched
  listing on both sides, 22 were one agent on both rows (one email listing the same house twice
  before), 6 were two agents. On the real 2026-09-22 storm: one match dropped (`1104 Hallam
  Ave`, `andwgmz01@gmail.com` kept over `edersoto1@yahoo.com`, a same-day tie broken by the
  lower `listing_id`) and one merge (`4518 N Wordsworth Cir`, one agent, two listings). The
  list builds in 0.06 s (`properties_address_key_idx` exists).
- **Tests:** 19 new (17 on made-up rows, 2 on the real SQL: queue the Hallam winner in a rolled
  back transaction and check the twin is not picked up, and that a failed send does not cover
  its house); 15 mutations run, 14 caught.

**Accepted gap:** the same-day condition inside the `key_emailed` SQL is not covered (a mutation
dropping it passes), because proving it needs the same house on two storm days with a send in
between. **When:** the first duplicate email is reported, or any change to that SQL.

**Known limits:** a winner dropped later, at queue time (`unsubscribed_in_cc`, an unrenderable
email), leaves that house without an email in that send. The tie-break is arbitrary but stable.
No suffix merging, ever (decided above).

## 61. Force a password change on next login after an admin reset

**Status:** deferred 2026-09-30 — revisit at system completion

An admin reset sets a password the admin now knows. Nothing makes the user
replace it. A `must_change_password` flag, set by the reset and cleared by
`/account/password`, with the login redirecting there while it's set, would
close that.

**When:** Phase 4, if wanted.

**Prior decision, 2026-09-23: declined for now.** See `docs/decision-log.md`, "No forced
password change after an admin reset, for now". Reconsider before staff
accounts exist (Phase 7).

**Deferred, 2026-09-30.** Not dropped: the developer intends to revisit it at
system completion. (The 2026-09-23 marker on this item read "declined", which
overstated it.)

**When (2026-10-28, sweep; replaces "Phase 4, if wanted"):** at system completion, before staff accounts
exist (Phase 7). Staff can already change their own password: `/account/password`
(`hailsys/web/views.py:1059`) is `login_required`, so it is open to every role, and the header links it from
the user's name (`base.html:53`).

## 63. A reachable path to `hail-dev` for anyone but the developer

**Status:** resolved 2026-10-02

`web` publishes to `127.0.0.1:8000` only (decision-log 2026-09-14), so nothing
off the host reaches it without `tailscale serve` or a tunnel in front of it.
Needed before anyone else logs in — including the viewer test in item 58 if
it's run from another machine.

**When:** Phase 6, or sooner.

**2026-09-30:** no one else is on the tailnet (developer). `tailscale serve` on `hail-dev` fronts the app at `https://hail-dev.tail74972c.ts.net`, tailnet only, proxying `127.0.0.1:8000`. Item 110 (the Cloudflare tunnel) is the next step.

**Resolved 2026-10-02.** The path exists: item 110 (resolved 2026-09-30) put
`dev.roofbrokersinc-weather.com` behind a Cloudflare Tunnel with Access
(one-time PIN), `cloudflared` is up (45 hours at last check), and the developer
confirms outside users can now reach the app. This item sat parked as "gated on
110" for two days after 110 closed; found by the 2026-10-02 sweep (item 154).

## 64. Emailed password-reset link

**Status:** open (re-triggered 2026-10-28)

Today a forgotten password means an admin resets it by hand from `/admin`. A
self-service emailed link needs a sending path.

**When:** Phase 5, once sending exists.

**Re-triggered 2026-10-28 (sweep, developer's choice).** Sending exists, but only as Constant Contact bulk
campaigns (three API calls a send, the CAN-SPAM footer), which do not fit a one-off message to a staff member.
Staff can already change their own password at `/account/password` (`hailsys/web/views.py:1059`, open to every
role, linked from the user's name in the header). **When:** with staff accounts (Phase 7), alongside item 61; it
needs a transactional sending path.

## 83. In-house realtor and contacts database

**Status:** resolved 2026-11-30 — the contacts table waived in 2026-11-30 (decision log), built, and loaded on both
machines the same day (`hail-dev`, then `rbi-hail01` in `v0.13.0`). Each later monthly upload is routine
(`docs/deploy.md` §7), not this item. Was: open; then planned, not built.

A searchable store of known realtors, beyond what `realtors` holds from
RentCast pulls, with a different email template for agents RBI already
knows. **Open question:** what system holds these contacts now.

**Partly answered, 2026-09-28.** It's a CSV export, `Final Realtor Database-
09-25.csv`, 4,187 unique contacts. **Per the developer, it's not an email
list at all** — it's RBI's record of clients who signed up for RBI's
roofing service at some point over the last 12+ years, and an updated copy
is coming. That explains why it barely overlaps with Constant Contact (item
122): it's a different kind of relationship (service/referral), not a
newsletter subscription. 675 of the 4,187 (16.1%) already appear in the
hail system's own `realtors` table, but none of the 675 are corroborated as
current recipients by either Constant Contact or the DNC list — see item
122. **"Signed up for our service" answered, 2026-09-28:** the realtor
called RBI directly and requested an inspection, of a property they
represent or their own roof. A voluntary, recipient-initiated engagement —
a clean fit for Constant Contact's own "implied consent via existing
business relationship" standard (decision log, "What 'signed up for our
service' means, and always including the CAN-SPAM footer regardless"). What
it does *not* do: exempt the storm-alert message itself from being
"commercial" under CAN-SPAM (item 120 still applies in full, by decision).
Still open: whether/how a "different template for known agents" distinction
gets built.

**When:** before item 189 (the eligibility gate needs this import).

**Checked 2026-10-29 (parking-lot sweep follow-up).** Still waiting on RBI's updated list; no date. Items 126,
138 and 189 wait on the import. The "different template for known agents" half is overtaken by the warm-pool
audience (decision log 2026-10-07): every recipient is warm-pool.

**Received 2026-11-30: RBI's full contact database** (`reference/Full_RBI_DB_11_30_2026csv.csv`, gitignored; the doubled
"csv" is in the file's name). It is the whole contact export, not the 4,187-contact realtor file above: 59,520 rows,
columns `Id, File As Name, Full Name, First Name, Last Name, First Name 2, Last Name 2 (both always empty), Organization,
Type, Email, Account Mgr, Priority Account, Notes`; no dates and no addresses. `Type` is Customer 48,332, Real Estate
Agent 6,077, Owner 2,191, Homeowner 1,662, Broker/Owner 423, and about 800 others (Insurance Agent 294, Lender, Contractor,
Company...). 42,096 rows have an email; 38,930 distinct addresses once lowercased and the two-address cells split (item
316). Against `hail-dev` on 2026-11-30: 329 are active in `dnc_list`; 1,697 of the 9,213 RentCast listing-agent emails
(18.4%) are in it, 1,644 not suppressed. **`Type` is unreliable for agents:** 796 of those 1,697 appear as `Customer`, and
476 carry no agent-type label on any row, so the developer's plan is to dedup on email alone and ignore `Type` (the
Permission list upload already does). Noise: 282 rows use one of 11 `@roofbrokersinc.com` addresses as a stand-in, and
122 rows share one `coloradocertifiedroofing.com` address. Open for the developer: whether every `Type` (insurance agents,
lenders, contractors, companies) meets the "asked RBI for service" basis. The upload keeps only address and name, so
`Account Mgr`, `Priority Account` and `Notes` are not carried. A quote export (`reference/Full_Quote_Export_11_30_2026.csv`)
arrived the same day with a header and no rows; it needs re-running.

**Build plan, 2026-11-30 (waived in, decision log 2026-11-30).** Not built; the developer keys the code, slice by slice,
and Claude reads each back. One upload creates two linked staging batches, a contacts batch and an ordinary
`service_client` batch in the existing permission tables; the preview shows both and Add commits both in one
transaction. `send_permission` and the gate are unchanged. `Type` is not a send rule.

1. **`sql/070_contacts.sql`.** `contact_import_batches` (as `permission_import_batches`, plus `permission_batch_id`);
   `contact_import_rows` (every source column, `line_no`, `part_no`/`part_count` for a split cell, `rejected`,
   `flagged`); `contacts`, one row per record and address (`source_id` = RBI's `Id`, the names, `organization`,
   `contact_type`, `email_raw`, generated `email_norm`, `part_no`/`part_count`, `account_mgr`, `priority_account`,
   `notes`), append-only by trigger; the view `contacts_current` (for each `source_id`, its rows from the newest
   committed batch holding it). Also `permission_import_rows` gains `part_no`, in its primary key, so one file line can
   stage several addresses (needed by item 316's fix too).
2. **The parser** (`hailsys/queries/contactimport.py`). Requires the headings `Id`, `Email`, `Type`; ignores an `Email
   Part` column. A shared splitter (one row per address when a cell is nothing but whole addresses, on `;`, `,`, `&`,
   spaces), which the Permission list upload also takes up (item 316). For the permission list it rejects: blank, not
   an address, earlier in the file, and **RBI's own domain**, a fixed rule in code (developer, 2026-11-30: "pointless
   for it to be in there"), which also stores the record with no address. **Flags** for review, no action, records whose
   name, organization or notes hold "DO NOT", "NO MORE BIDS" and the like. Stages with `COPY`.
3. **Stage, preview, commit, discard.** Preview: records and addresses, how many `Id`s are new and how many are already
   held; the permission summary as now (to add, already listed, on DNC); rejects; flagged. Commit adds contacts and
   calls `permission.commit_batch` in one transaction. Discard deletes both batches.
4. **Admin "Contacts" tab** (admin-only): upload (file, export date, note), the last upload, counts by type, search by
   address or name showing type, account manager, priority, notes, and permission and DNC state. The Permission list tab
   stays for the Constant Contact subscriber export and removing one address.
5. **Tests** (`tests/test_contacts.py`): splitter cases, refused headings, the RBI domain, duplicates, commit both or
   neither, discard, `contacts_current` with a new-records-only upload, the append-only trigger, non-admin 403; the
   existing permission tests still pass.
6. **Docs:** `database-schema.md`, `deploy.md` §7, a line in `CLAUDE.md`.
7. **Load on `hail-dev`:** the split file; the preview should show 38,958 addresses accepted (the 2026-11-30 dry run).

**Progress.** Slice 1 (`sql/070_contacts.sql`) keyed and applied on `hail-dev` 2026-11-30 (`recorded 70, pending 0`);
checked in a rolled-back transaction: `contacts_current` takes every address of the newest batch, the guard refuses an
update, the blank-`Id` and part-range checks refuse, deleting a permission batch cascades an uncommitted contact batch and
is refused for a committed one; `tests.test_permission` 26 OK. Not on `rbi-hail01` (it comes in a release).
Slice 2 (the parser: `hailsys/queries/emailaddr.py`, `contactimport.parse_upload`) keyed by the developer 2026-11-30.
Slice 3 (stage, preview, commit, discard in `contactimport.py`; `permission.py` on the shared splitter) keyed by Claude
at the developer's request the same day. Tests by Claude: `tests/test_contacts.py` (51) and 3 more in
`tests/test_permission.py`; full suite 2,922 OK, 390 skipped. The parser on the cleaned file: 38,964 addresses accepted
(6 more than the morning's dry run: a trailing `;` is now dropped), 11 records flagged.
Slice 4 (the admin page's Contacts tab: upload, preview, Add, Discard, counts by type, the last upload, a search by
address, name or company showing permission and DNC state; `hailsys/web/admin.py`, `contacts_preview.html`,
`contacts_search.html`) keyed by Claude at the developer's request 2026-11-30; 16 more tests in `tests/test_contacts.py`
(non-admins get 403 on every route); full suite 2,938 OK, 390 skipped. One change from the plan: the preview counts the
rejections by reason and lists up to 100 of those other than "no email address" (17,424 in the full export would fill
the list). **Loaded on `hail-dev` 2026-11-30** by the developer, through the tab, the preview as predicted: one batch;
61,038 contact rows, 59,244 records, 43,614 rows with an address; 38,963 addresses added to `send_permission` as
`service_client` (the 38,964th was already there from `sql/dev_permission_seed.sql`, file line 27,424), so 38,977
service clients in all; 344 distinct contact addresses are on `dnc_list` (kept, never emailed; first given as 489, which
counted rows, repeated and rejected addresses included). Slice 5 (docs) the same day.
**Loaded on `rbi-hail01` 2026-11-30** with `v0.13.0`, by the developer, through the Contacts tab. A first try staged the
same file on the Permission list tab (38,964 to add, no contact batch); it was discarded unadded and the file uploaded on
the Contacts tab. Checked over SSH: one contact batch and one permission batch, both committed, none open; 61,038 contact
rows, 59,244 records, 43,614 rows with an address; 38,964 `service_client` permissions; 344 contact addresses on
`dnc_list` (783 active); no RBI-domain address; records by type the same as `hail-dev`. 578 RentCast agents on
`rbi-hail01` now pass the permission check; the send sandbox (item 317, on, no addresses) keeps production from emailing
any of them, and it has no Constant Contact connection (item 183).

**Answers (developer, 2026-11-30):** monthly uploads hold **only new records**, picked by date in the in-house system,
so an `Id` sent twice (the date windows overlap) takes its newest batch. A change to an old record (a new address, a new
type) does not arrive by a creation-date filter; if it matters, a full export now and then refreshes everything.
Records are never deleted in the in-house system, so a missing record needs no handling.

**Where things are, 2026-11-30:** the cleaned export is `reference/Full_RBI_DB_11_30_2026_split.csv` on `hail-dev`
only (gitignored; how it was cleaned is in item 316). Nothing is loaded on either machine: `hail-dev`'s `send_permission`
holds only the 14 rehearsal realtors. The load goes to `hail-dev` first; `rbi-hail01` follows once the developer has
checked it (`docs/deploy.md` §7), and needs the file copied over as the DNC file was, then deleted.
**Update, end of 2026-11-30:** both machines are loaded, and both exports (the original and the cleaned file) were
deleted from `hail-dev`'s `reference/`; a search of both machines found no other copy (the production upload was made
from the developer's workstation, whose copy in its `/tmp` the developer deletes). Neither file was ever in git. The
276 records whose only address was RBI's own (282 rows, removed from the cleaned file) are not in `contacts`: the
in-house system is now their only home, and a re-export brings them back if they are ever wanted.

**Decided 2026-11-30 (developer):** `Notes` is stored. The two "no longer work with" contacts go on `dnc_list`: Id
1441151 and Id 1483791 (their addresses), added by hand on the admin page's DNC
form on both `hail-dev` and `rbi-hail01` (production's list was copied once, 2026-11-05, and does not follow `hail-dev`).
**On `hail-dev` 2026-11-30** (typed on the admin page, recorded as source `legacy_import`, "An old list"; active 770);
and on `rbi-hail01` the same day (same source; active 770, checked over SSH). Both machines match. Their warnings are also typed into the name fields, and 5 more records carry one there
("DO NOT USE", "NO MORE BIDS"): Ids 1451039/1451040, 1420866, 1462577, 1445806 with an address, 1447311 and 1431654
without. Whether "DO NOT USE" means "do not contact" or "dead record" is the developer's call; open.
**Resolved 2026-11-30 (developer):** the 4 with an address go on `dnc_list`: the addresses of Ids 1451039/1451040 (one address),
1420866, 1462577 and 1445806, typed
on the admin page on both machines (source `legacy_import`); checked: 774 active on `hail-dev` and on `rbi-hail01`, the
same six added today on each. 1447311 and 1431654 have no address, so need nothing.
**Also 2026-11-30 (developer):** 9 addresses that look like RBI's own were added to `dnc_list` on both machines (typed on
the admin page): one old RBI address at an ISP, three misspellings of RBI's domain, two at a similar domain, and three
that contain "roofbrokers" in the name. Checked: 783 active on `hail-dev` and on `rbi-hail01`, the same 9 on each. Each
was one contact record; the contacts rows stay (append-only) and the do-not-contact list now blocks them.

**Background (2026-11-30):**
- **`Notes`** (232 records). Mostly office working notes (who referred the client, "LM", "call or
  mail results", "Golf buddy", a spouse's name, initials and a date). Three kinds bear on email: 10 say the email on the
  record is someone else's (the agent, the property manager, a son for an estate), which fits the developer's reading
  that agents were entered as customers; 2 record that RBI should no longer work with the person (one said they would
  never use the company again), which is a judgment the permission list cannot see; 2 restrict which address reports go to.

## 84. Historical hail aggregation — which areas were hit hardest over n years

**Status:** open (parked) — gated on Phase 6

A query over existing `iem_data` and `report_zip_distances`, not a new
ingest. Overlaps `/territory` (decision log 2026-09-16, *Territory browse is
its own page*), which already groups a date range by city or zip with
report counts. What is new is ranking over many years, for example by
distinct storm days rather than raw report count, which the ~0.7%
natural-key dedup and busy single days would otherwise skew. Probably a
view of `/territory` or a map layer rather than its own page.

**When:** Phase 6. (Reworded 2026-10-28, sweep: it read "after Phase 4, alongside the map (item 22)"; Phase 4 has closed, and the status line already gates this on Phase 6.)

**Scoped 2026-09-30, Phase 6:** wanted is a multi-year storm history (when, where, how bad), not the matched listings. It reads `iem_data` (with `report_zip_distances` for zips) only, so item 49's 400-day clamp, which exists to bound matched-listing export size, need not apply to it. As things stand the clamp applies to every explicit date range, `/territory` included, so this needs its own route or an exemption.

## 85. Pull estimate shows "last pulled" times in UTC

**Status:** resolved 2026-10-02

`pull_estimate.html`'s "Pulled in the last 7 days" table formats
`z.last_pulled.strftime('%Y-%m-%d %H:%M')` with no conversion. `CLAUDE.md`
says to convert to `America/Denver` at display, and the storm list's
"last pulled" date already does (`.astimezone(display_tz)`). Needs the same
conversion, plus `display_tz` passed from `pull_estimate()`.

**When:** small; next pass over the pull estimate.

**Resolved 2026-10-02.** `pull_estimate()` passes `display_tz=DISPLAY_TZ`
and `pull_estimate.html` converts with `.astimezone(display_tz)`. Checked on
`/pull/estimate`: times show in local time.

## 87. Confirm RentCast's billing-period timezone

**Status:** accepted 2026-11-09: no unlogged calls since 2026-10-12; the reset timezone left unknown

`quota.fetch_usage` rolls the period over at midnight Denver time. Whether
RentCast rolls over on UTC or Denver time is unconfirmed. Near a boundary,
up to seven hours of calls could land in the wrong month's count.

**When:** before the quota figure is compared against a real invoice.

**Count half resolved 2026-09-24.** See `docs/decision-log.md`, "RentCast's
billing boundary timezone is unknown; our dashboard is the check". RentCast's
docs don't state it. Our period runs from Denver midnight on the billing day,
and the checks are /admin against RentCast's dashboard, plus their 85% email.

**Boundary half still open.** The count comparison can be made now, but all 19
logged calls fall between 2026-09-18 and 09-23, inside the period that started
the 9th, so nothing yet sits on either side of a rollover. Re-check after
2026-10-09, and watch for RentCast's 85% email as a second signal.

**When:** after the 2026-10-09 rollover.

**Developer note, 2026-09-30:** the recorded count is off because some pulls happened before usage tracking was set up. Tracking is correct now, and it will be checked against RentCast's own figure at the next billing cycle (rollover 2026-10-09).

**Counts disagree, 2026-10-29.** The developer read RentCast's dashboard: **39 requests used** this period.
`/admin` shows **13**. Our logs agree with each other: `api_call_log` has 13 calls since Denver midnight
2026-10-09 (pull 152, 12 calls on 10-09; pull 1228, 1 call on 10-27), matching `api_pulls.actual_api_calls`;
`drip_listing_checks` has none. `client.search_sale_listings` counts every page and every retry, so paging hides
nothing. Known unlogged calls: `scripts/rentcast_by_id_probe.py` writes no log by design (its docstring), at most
3 ids a run; the shell history shows two runs on 2026-10-16, so at most 6. The test suite is not the source: the
eight RentCast-related test modules were rerun with outbound HTTP and HTTPS refused and recorded (308 tests, OK,
0 attempts). **About 20 to 23 calls are unaccounted for**, all outside what `hail-dev` records: RentCast's
dashboard playground, the key used elsewhere, or RentCast counting a different window.

**When:** now, before `/admin`'s quota figure is trusted for warn-and-allow. First step: the dates RentCast's
39 covers and its per-day usage, set against the per-day counts above.

**Per-day counts, 2026-10-29 (RentCast dashboard, read by the developer).** 10-09: 18, 10-10: 6, 10-11: 6,
10-12: 6, 10-16: 3, 10-27: 1, which is 40 (the earlier reading was 39). Our log for the same days: 12 (pull 152), 0, 0,
0, 0, 1 (pull 1228). The 3 on 10-16 are the by-id probe, run once. **24 calls on 9 to 12 October (6 a day) are
unexplained:** no timer, cron job, Claude session or test on `hail-dev` made them, and the developer is the only
holder of the key and used it nowhere else. The period does start on the 9th; whether it resets at UTC or Denver
midnight is still unknown (every call this period was mid-day). **Decision 2026-10-29:** do not rotate the key yet.

**When:** after the 2026-11-09 rollover, read RentCast's per-day counts again. If calls appear on days with no
`api_call_log` rows, rotate the key.

**2026-11-03:** RentCast shows 41 used, against 17 we can account for (15 logged pull calls, 2 probe calls on 2026-10-16).
Still the same 24 unexplained; none since the item was filed. The dashboard's two "errors" are our two 404 lookups by id
(the 2026-10-16 probe, the 2026-11-03 drip rehearsal), which are not billed.

**Update 2026-11-09 (after the rollover).** The dashboard shows 0 of 1,000 on 11-09, so the period starts on the 9th.
Last period's days since filing match our logs: 10-27: 1 (pull 1228), 11-03: 3 (pull 3153's 2 calls and the drip
rehearsal's lookup by id, `drip_listing_checks` 784, a 404), 11-06: 26 (`rbi-hail01` pulls 1 and 2, the first
production calls). No calls on days without our rows, so the key is not rotated. **Correction to 2026-11-03:** a 404
lookup by id is billed. The 11-03 figure counts the drip 404, and our side records it as one call; `quota.py` counts
`drip_listing_checks` with `api_call_log`, so `/admin`'s figure is right. Both machines' calls count against the one key
(`deploy.md`). Still unknown: the 24 calls of 10-09 to 10-12, and whether the period resets at UTC or Denver midnight
(every call so far was midday). **When:** rotate the key if the dashboard shows calls on a day with no `api_call_log` or
`drip_listing_checks` row; settle the timezone if a month's usage comes near the quota by the 8th, with one call made
between 17:00 and 18:00 Denver.

## 95. No test for the `R` = RAIN / HEAVY RAIN composite key

**Status:** resolved 2026-10-02

CLAUDE.md lists "IEM `TYPECODE` is not unique" as a known trap, and the parser
does key on `(report_type, report_text)` tuples. But no test in `tests/`
exercises two rows sharing a `TYPECODE` with different `TYPETEXT`, so a
regression back to keying on `TYPECODE` alone would pass the suite. Every
other trap in that list has a test.

**When:** next time the parser is touched.

**Resolved 2026-10-02.** The item's premise was partly wrong: a pair test
already existed (`TestReportTypePair`, with `S`/`SNOW` and `S`/`HEAVY SNOW` in
its fixture). What was missing: the accepted pair was never checked in the
returned record, no test mixed members of different codes, and the fixture was
hand-written rather than tied to the real table. `TestSharedTypecodes` in
`tests/test_iem_parse.py` builds its valid set from `planning/report_types.csv`
and covers all nine shared codes (`2`, `5`, `6`, `7`, `I`, `J`, `R`, `s`, `S`).
It asserts each pair is accepted with both halves kept, `(R, SNOW)` rejects, and
`s` and `S` are different codes. A guard test fails if the seed stops
containing the `R` pair, so the others cannot pass vacuously. Not covered: the
seed CSV drifting from the live `report_types` table.

## 96. Has RBI answered the DNS ask?

**Status:** open; reframed 2026-10-12: decide the sending domain (see the last paragraph)

`phases.md` runs "the domain and email-sending setup" alongside every phase
from day one, because DNS changes at a small company can sit in an inbox for
weeks, and asks for "DNS access and existing subscription status" in
Phase 0. Nothing in the repo records the answer. Phase 5's first send needs a
sending subdomain with SPF, DKIM and DMARC.

**Narrowed considerably, 2026-09-28, from public WHOIS and DNS lookups — no
access to RBI's DNS needed.** See `docs/decision-log.md`, "RBI's domain, its
live mail setup, and the sending-subdomain plan." The domain is
`roofbrokersinc.com`; DNS is hosted directly at GoDaddy; RBI's live business
email is Microsoft 365 (MX and a hard-fail SPF both point at
`spf.protection.outlook.com`), which this project must never touch.
`send.roofbrokersinc.com` is confirmed free (no `A`/`CNAME`/`TXT`);
`mail.roofbrokersinc.com` is not (a live `A` record already answers). The
root domain's DMARC (`p=none`) won't block a new subdomain. **Direct, current
evidence of the prior Mailchimp use:** a live Mailchimp DKIM key still
resolves at `k2._domainkey.roofbrokersinc.com`, never cleaned up — confirms
Mailchimp was set up on the root domain itself, matching the "led to
blacklisting" note below. `justyn@roofbrokersinc.com` does not exist as a
mailbox.

**The one-shot ask is now a single, concrete request, not a checklist.**
Create a Cloudflare account, add `send.roofbrokersinc.com` itself as its own
Cloudflare zone, and Cloudflare hands back two nameservers. The entire ask of
RBI's contact becomes: *"please add these two NS records for
`send.roofbrokersinc.com`."* Everything downstream — SPF, DKIM for whatever
provider gets chosen, a DMARC record for the subdomain, and MX + Email
Routing to forward `justyn@send.roofbrokersinc.com` to Gmail with no
Microsoft 365 or Outlook involved — becomes self-service from there, with no
further requests. Also worth asking while the conversation is happening: the
Mailchimp history (bounces, complaints, blacklist notices, if known), and
what an unidentified root TXT verification token is for.

**When:** now: Phase 5 is current, and this is the item most likely to be
waiting on someone else.

**Status, 2026-09-30:** open. The ask to RBI is in progress and this is gated on their answer. Checked the same day with `dig`: no NS, TXT or A record exists for `send.roofbrokersinc.com`, so the delegation has not been added yet.

**Constant Contact, 2026-10-06.** Open questions that decide the wording of the
ask: (1) whether Constant Contact accepts `send.roofbrokersinc.com` for
self-authentication (its docs say "domain" throughout; ask support before
building on it); (2) whether RBI's own Constant Contact account is
self-authenticated at all. No `ctct1`/`ctct2`/`100`/`200`/`300` CNAMEs exist on
the root, so its mail may be going out as `@shared1.ccsend.com`; check the
From address and headers of one recent RBI send. Also: only one domain can be
self-authenticated per Constant Contact account. If RBI's existing account is
used instead of our own, that choice is hard to reverse.

**Evidence from the dev domain, 2026-10-06 (item 170).** A trial account
self-authenticated `roofbrokersinc-weather.com`, a root domain whose zone we
control, with the two `ctct1`/`ctct2` CNAMEs, and sent as that domain with the
From unchanged and DMARC passing on DKIM. So the mechanism works end to end for a
root domain. Still unconfirmed: whether Constant Contact accepts a **subdomain**
such as `send.roofbrokersinc.com` for self-authentication. The ask to Constant
Contact support stands.

**Reframed 2026-10-12, from the developer.** The production computer's sending domain will be
different from the company's domain (`roofbrokersinc.com`), and which domain it will be is not
decided. So this item is no longer only "waiting on RBI's answer": the first job is to decide
the sending domain. The `send.roofbrokersinc.com` plan and the one-shot NS ask above were
written for the company's domain and stand only if that domain is used. Whatever is chosen
still needs SPF, DKIM and DMARC, the Constant Contact self-authentication question, and the
single-domain-per-account limit above. Development carries on meanwhile on the dev domain
(`roofbrokersinc-weather.com`, item 170). **When:** before the production server sends
anything; the choice also decides what the DNS ask to RBI says, or whether there is one.

## 100. New-construction properties share a subdivision point

**Status:** dropped 2026-10-02

RentCast geocodes some brand-new houses to a single subdivision point rather
than to the lot:
- 1843 Wildland Hts, 1876 Wildland Hts and 2115 Zipline Vw share one point.
- 4536 Hawk Haven Vw and 4913 Havenward Vw share another.

All were built in 2026. They are distinct houses, so this isn't a dedup case
(item 55). It affects **distance accuracy**: any distance to these is to the
subdivision point, not to the house. **Today it changes no match:** checked
2026-09-24, all five are listed as New Construction, which the matcher
excludes (decision log 2026-09-18). It would matter if one is resold, or
relisted as Standard, before RentCast re-geocodes it to the lot.

**When:** Phase 5, alongside item 55's address work.

**Dropped 2026-10-02.** The developer closed this: no email goes to new
construction, and nothing showed that a resale would keep the wrong point. Asked
whether the data supports the concern, so it was measured the same day against
the 25,219 `properties` rows. **Findings:**
- 190 points are shared by different street addresses (761 properties; unit
  suffixes stripped by a rough regex, so approximate).
- 221 of those properties are New Construction, and none has a match, so the
  matcher exclusion holds.
- The pattern is **not limited to new construction**, which the item assumed.
  Standard single-family homes share points too (73 properties, 36 matched
  listings; one group is 31 properties on one point, built 1969). Condos,
  townhouses and manufactured-home parks share points as well, about 300
  matched listings, probably because they are complexes. A resale therefore does
  not by itself bring a correct coordinate.
- **Why it is still dropped:** the error is about the size of the subdivision,
  against a 5-mile radius, so a match changes only for a storm report near the
  radius edge.

**When:** revisit if emails quote `nearest_miles` (item 136), or if any feature
starts depending on distances to the house.

## 101. Rebuild the `loader` image before its next use

**Status:** resolved 2026-10-02

The `loader` image was built 2026-09-09, the same day
`docker/loader.Dockerfile` last changed (`7a731b4`, the bullseye EOL
placeholder). Whether that build picked up the change isn't known. *(Answered 2026-10-02: it did. `docker history` shows the image's `apt-get`
layer, created 2026-09-09 20:16:21Z, already carries the
`-o Acquire::Check-Valid-Until=false` flag. The commit is stamped 22:01 UTC, so
the file was edited and built before it was committed. An earlier note here that
the build predated the change was wrong: a commit time is not an edit time.)* Rebuild
with `docker compose build loader` before the next migration or reference
load. See `docs/command-ref.md`, *Which services see your edits*; the
`iem_weekly_replay` timer's staleness is covered there too.

**When:** before the loader is next used.

**Resolved 2026-10-02.** Nothing to rebuild. `docker compose build loader` on
2026-10-02 reused every cached layer, and the image has `shp2pgsql` 3.5.2 and
`postgis 3.5.2+dfsg-1.pgdg110+1`, the pinned version. Not tested: a build from
scratch (`--no-cache`), so whether the EOL workaround still builds against the
current bullseye repos is unknown. That risk belongs to item 3, the base image.

## 102. `_throttle` isn't thread-safe

**Status:** open (watch) — accepted 2026-10-02, revisit on the trigger below

`hailsys/rentcast/client.py`'s `_throttle` keeps its last-request time in a
module global with no lock. Pulls run in background threads, so two pulls at
once could each stay under 20 requests/second and together exceed it. RentCast
would answer with 429s, which the client retries. So the cost is time, and
possibly extra calls counted, not data. Low risk while one person pulls at a
time. Related to item 51 (concurrent pulls on one storm).

**When:** with item 51.

**Update 2026-10-02.** Two things to know before fixing this. `web` runs
`gunicorn --workers 2`, which is two processes, each with its own copy of
`_last_request_time`; a `threading.Lock` would fix two pulls inside one worker
and nothing across the two workers, so the full fix needs shared state (for
example a Postgres advisory lock, at a database round trip per request). And
item 51's fix (one running pull per storm) removes the most likely trigger, two
people on one storm; two different storms pulled at the same time can still
overlap, at up to about 40 requests a second, and RentCast would answer with
429s that the client retries.

**Accepted 2026-10-02.** Measured against the 38 completed pulls in `api_pulls`:
the fastest ran at 2.5 requests/second, the average is 1.18, and the largest
was 94 calls. RentCast's limit is 20/second, and the throttle's 50 ms floor
never binds because each request takes about half a second. Reaching the limit
would need about eight pulls in flight at the fastest rate seen, which five users
and item 51's one-running-pull-per-storm rule rule out. All 525 logged zips ended
in 200. **No retry of any kind is recorded:** the 9 zips with more than one call
are all zip 80134 with 531 to 533 listings, two pages of up to 500, so pagination
accounts for every extra call (`calls_made` counts retries too, so a retried zip
would show a count its listings do not explain). The web log, which only reaches
back to 2026-09-30 15:24 UTC and holds 3 pulls, has no `rentcast_retry` line.
Not known: whether RentCast bills a 429. Not fixed: a `threading.Lock` would
cover one gunicorn worker of the two (`web` runs `--workers 2`), and an advisory
lock adds a database round trip to every RentCast call to guard a case that has
not occurred.

**When:** revisit if (a) the number of people who can pull grows enough that
several pulls could overlap, (b) anything starts fetching zips concurrently
within a pull, which would multiply the per-pull rate, or (c) a
`rentcast_retry status=429` line appears in the web log (`docker compose logs web
| grep "status=429"`), or `calls_made` exceeds what a zip's listing count
explains.

**Re-checked 2026-10-28 (sweep).** None of the three triggers has fired. `_last_request_time` is still a lock-free
module global (`hailsys/rentcast/client.py:79-96`) and `web` still runs `--workers 2`. The web log (back to
2026-10-14) has no `rentcast_retry` line; `api_call_log` has 538 calls, no zip with a non-200 status, and no zip
whose `calls_made` exceeds what its listings explain (one call per 500); the largest pull is still 94 calls.
**Discrepancy, unexplained:** the 2026-10-02 paragraph above counts "38 completed pulls in `api_pulls`", but
`api_pulls` holds 35 `complete` pulls started on or before 2026-10-02 (plus 5 `failed` and 1 `cancelled`), and no
code in `hailsys/`, `scripts/`, `tests/` or `sql/` deletes from `api_pulls`. The conclusion does not depend on
the exact count.

## 105. `postgis` has no log rotation

**Status:** resolved 2026-10-01

Checked 2026-09-24: `postgis`'s container log is `json-file` with no
`max-size` or `max-file`, so it grows without limit. It is the only other
long-running container; `app`, `ingest` and `loader` run with `--rm`. Adding
the same `logging:` block as `web` means recreating the database container
(`docker compose up -d postgis`), which is a brief outage, so plan it rather
than doing it mid-use.

**When:** before production deployment.

**Resolved 2026-10-01, found closed 2026-10-02.** `4e51bdd` added the same
`logging:` block `web` has (`json-file`, `max-size: 20m`, `max-file: 5`) to the
`postgis` service. Verified 2026-10-02: `docker-compose.yml:32-36` has it, and
`docker inspect` on the running container reports the same `LogConfig`, so it
is live, not just in the file. The item stayed open because the fix went in
with an unrelated commit and nothing updated the parking lot. Not checked on
the production box.

## 106. The match page gets long, and no row says which report it matched

**Status:** dropped 2026-10-02

One storm's page can hold hundreds of listings. 2026-08-26 TSTM WND GST had a
single report and matched 949 listings, every listing within 5 miles of it
from the 12-zip pull. Rows are grouped by agent and show only the nearest
distance and the worst magnitude, so on a storm with several reports nothing
says which report a listing was matched to.

Originally described as "lists every match ever made, ungrouped". Checked
2026-09-24: the page is scoped to one storm day and type (its heading says
which), and is grouped by agent. Its length on a one-report storm with a big
pull is what made it look unbounded.

**When:** Phase 5, before the first real batch is worked from the match page.
Related to item 92 (no CSV export on this page).

**Partly resolved 2026-09-24** (`d1b08c5`, `28a0195`). Length: the page is
condensed and every agent group's columns line up (decision log, "Match page
and activity panel: aligned columns, condensed, two columns"), so a long page
scans faster; the row count is unchanged. The page's matches can also be
downloaded as a spreadsheet (item 92). **Not addressed: which report a listing
matched.** The page and `/storms/matches.csv` both show the nearest distance
and the worst magnitude across the storm day and type. The bulk export's
grain, one row per listing per storm day and type, says which storm, not which
report. That half stays open here.

**Considered and declined, so this doesn't read as unfinished:** a
storm-date/type column on each row (the page heading already names both —
one storm, one type per page, so a per-row repeat would be redundant, not
informative); collapsing rows by agent, sorting agents by listing count,
and adding on-page filters (all three declined together — unclear anyone
works this page on screen rather than exporting it, so building
scan-and-filter tooling for a use pattern that may not exist wasn't worth
it).

**When (the declined items specifically):** if someone actually works this
page on screen rather than exporting it.

**Dropped 2026-10-02.** The developer closed this: how the page will actually be
used is unknown until people work it, and that is better learned than guessed.
Nothing was changed. The un-addressed half stays as stated above: nothing says
which report a listing matched, only the nearest distance and the worst
magnitude across the storm day and type. **When:** after the first real batch is
worked from the match page, or if someone asks which report a listing matched;
and when item 121's consolidated sends are designed, since an email that names
the storm day(s) it refers to needs that attribution.

## 107. CSV export missing on the activity page

**Status:** resolved 2026-10-02

Split from item 92, 2026-09-24. Phase 2's outline says "CSV export on every
list." The storm list and territory have one (`/export.csv`), and the matched
listings now do (`/storms/matches.csv`, `/exports`); `/activity` doesn't. The
matched listings were the list Phase 5 acts on and the likeliest one someone
would want in a spreadsheet; `/activity` is the list that is still without one.

**When:** unphased.

**Resolved 2026-10-02.** `/activity.csv` (`activity_csv()` in `views.py`),
linked from `/activity` only, not the dashboard, whose feed is truncated. One
flat file with a `kind` column (`new_storm`, `pull`, `match_run`); a column that
does not apply to a kind is blank. `activity.feed_rows()` does the flattening
and the Denver conversion, and the route goes through `_csv_response`, so
`csv_safe` applies and the web still has one CSV writer. A first login (no
earlier login to measure from) returns a header-only file, accepted: it matches
the page's "no activity yet". The file includes staff names, as the page does.
`tests/test_activity_csv.py` (5 tests, stdlib, no Flask or database) covers
`feed_rows()`.

## 111. Tap targets under 44px

**Status:** dropped 2026-10-02

The 2026-09-25 pass raised the storm-days Status cell's actions
(`.pull-link`, `.inline-action button`, `.action-disabled`) to about 44px
under 40rem, and form controls to 16px so iOS doesn't zoom on focus. What is
still smaller, estimated from the CSS and not measured: the nav links at
phone width (about 38px), the pagination links (about 34px), the admin
`.row-actions` buttons (about 29px), the `.filters` Apply button and Download
link, and the `+` expand button (24px, which meets WCAG 2.2's 24px minimum but
not 44px).

**When:** if anyone works from a phone; before Phase 6 exposes the app.

**Dropped 2026-10-02.** The developer checked the app on a phone and judged it
fine for what it is used for. The sizes listed here are CSS estimates and were
never measured, so some may still be under 44px; nothing was changed.
**When:** if a user reports difficulty tapping on a phone, or before the Phase 6
pilot users start.

## 114. The responsive pass has not been recorded as checked

**Status:** resolved 2026-10-02 (limited)

The 2026-09-24 and 2026-09-25 responsiveness passes (decision log, "CSS
responsiveness pass") were written with no browser available: the agent's
environment had none, and `hail-dev` has no headless browser either. The
developer reported looking at the result in a browser afterwards. Which pages,
widths and devices, and what was seen, were not reported into this record, so
**no specific check is recorded as passed.** To confirm, at 360, 768 and
1024px and on a real iPhone:

- Storm days: no page-level horizontal scrollbar; the table scrolls inside its
  box; the Status cell's actions are separate taps.
- Territory city view: stacks at 768px; the table scrolls in its box; a row
  still expands; the map draws at full width when stacked.
- Territory zip view, `/activity`, the flash box and the activity panel: inset
  by the same gutter as the filter bar.
- Match page: the shadow shows beside the body rows and disappears at the scroll
  end.
- Admin: settings rows stack below 768px; users and history tables scroll in
  their own boxes.
- Filters on storm days, territory and exports: each label stays with its
  control when the bar wraps, including the date inputs on iOS.
- iOS Safari: focusing a filter, date or password input doesn't zoom the page.
- Login: still centred, and the page doesn't scroll when the keyboard opens
  (`100dvh`, which only shows on a real phone).

**When:** before Phase 6 exposes the app.

**Resolved 2026-10-02, limited.** The developer checked the app on a phone and
it looks right. Which pages, widths and browser were not recorded, so the
checklist above was not walked and no specific point on it is recorded as
passed. Accepted on that basis. **When:** same trigger as item 111.

## 119. Mainstream email-sending providers all prohibit this use case

**Status:** closed by decision 2026-10-06; qualified 2026-10-07: valid only for the warm pools, not yet enforced (item 179)

Fetched the current AUP/ToS directly from SendGrid, Postmark, Mailgun,
Resend, and Amazon SES, 2026-09-28: every one prohibits sending to a
recipient who hasn't opted in, with no B2B or professional-contact
exception. See `docs/decision-log.md`, "Mainstream email-sending providers
all prohibit this use case; a different category might not." This is the
same wall the prior Mailchimp attempt hit (item 96), under a different name.
A different category — cold-outreach/sales-engagement platforms (Instantly,
Smartlead, lemlist, Apollo), built around CAN-SPAM's opt-out model rather
than requiring prior consent — might fit, but it's unconfirmed whether any
of them offer a plain single-email API suitable for this codebase, versus
requiring their own campaign-builder UI and a pool of rotated, warmed-up
mailboxes.

**When:** before a provider is chosen for Phase 5 — get the exact use case
in writing from whichever one it is, first.

**Self-hosting reassessed, 2026-09-28, against the smaller warm audience
(item 122) — not decided, still weighed.** See `docs/decision-log.md`,
"Self-hosting reassessed against the smaller, warmer audience (no decision
made)." A concrete build estimate (VPS, Postfix, DKIM/SPF/DMARC on
`send.roofbrokersinc.com`, `smtplib`) and its genuine advantage over
Constant Contact (the DNC check can run in the same transaction as the
send) are recorded there.

**Closed 2026-10-06 by decision, not by evidence.** Constant Contact is the Phase 5
provider; see `docs/decision-log.md`, "Constant Contact chosen as the Phase 5
provider". The item's own trigger (the use case in writing from the provider) has
not happened. Constant Contact's terms for this use case are unconfirmed, and the
dev trial is the test. If the trial or RBI's account hits a policy wall, this item
reopens.

**Qualified 2026-10-07.** Constant Contact's own policy bars scraped and
public-directory addresses (item 179), and the 2026-09-28 decision log scoped
Constant Contact to the warm pools only (the Constant Contact-active realtors and
the service-request clients). The 2026-10-06 closure did not carry that scope. It
holds for those pools; it does not cover listing agents who are in `realtors` only
because RentCast returned them. Fully closed when the pools are imported with a
recorded basis per realtor and sending is gated on it.

## 120. Email templates need CAN-SPAM's footer requirements built in

**Status:** resolved (residuals) 2026-10-13 (`ef4eeb2`). Residual: the postal address, tracked as item 183's third bullet. Status reworded 2026-10-28 (sweep); it read "mostly met (checked 2026-10-13); the postal address rests on item 183", and its **When** pointed at item 16, resolved 2026-10-08.

Checked actual draft outreach copy ("...Our inspections are free...")
against `15 U.S.C. § 7702` and `16 CFR § 316.3`, 2026-09-28: it reads as a
"commercial electronic mail message," not an exempted "transactional or
relationship message" (it fits none of that definition's five categories).
See `docs/decision-log.md`, "Is this a 'commercial' email under CAN-SPAM?
Yes, and here's what that requires." CAN-SPAM is an opt-out law, so this
doesn't block sending — it requires four things in every message: a
non-deceptive subject line, a clear ad notice if not obvious from context, a
valid physical postal address for RBI, and a working opt-out honored within
10 business days. None of this exists in `email_templates` or item 16's
still-undesigned merge-field vocabulary.

**When:** item 16, when the merge-field vocabulary and templates are
designed — this is a concrete requirement for that design, not a separate
task.

**Checked 2026-10-13, against the template that exists now** (`hailsys/email/templates/hail_alert.html`,
`email_templates` has its first row since the 2026-10-09 rehearsal):
- **Non-deceptive subject:** met. The subject names the storm and the listing address.
- **Advertisement notice:** met. The footer reads "This is an advertisement."
- **Working opt-out:** met on the rehearsals: Constant Contact adds the Unsubscribe link and a
  one-click `List-Unsubscribe` header (seen in the received messages), and the unsubscribe sync
  brings opt-outs into `dnc_list` before every send.
- **Valid postal address:** not ours to build. Constant Contact adds it from the account
  profile (the trial's was seen in the footer). Whether it is RBI's, and where it is edited, is
  an open check on the paid account (item 183).

## 121. Real send volume, measured: consolidating across storms is a real lever, throttling a personal account isn't

**Status:** resolved 2026-10-02

Measured against the real database, 2026-09-28, HAIL only, 2026-08-13
through 2026-09-22: one storm alone (2026-08-13) touched 1,415 distinct
agents; per-storm sending over the six-week window sums to 5,628 agent-sends,
against 3,259 distinct agents if consolidated — about a 42% reduction, from
1,594 listings genuinely recurring across more than one storm (not
duplicate data — the period was an active one). See `docs/decision-log.md`,
"How much HAIL-storm listing/agent overlap exists, and what consolidating
sends would save."

**Every one of these numbers dwarfs a personal account's daily limits**
(500/day Gmail, ~300/day Outlook.com) many times over, on the single
smallest storm in the data, let alone the whole window. **Throttling a
personal account to stay "well below" that threshold was considered and
rejected** — the published caps aren't the flagging threshold, a personal
account has no bounce/complaint visibility, the backlog math doesn't close
(82 days to clear just this one past window at a conservative 40/day, while
new storms keep arriving), and slowing down doesn't cure a category
prohibition that every provider's AUP (item 119) states as "no unsolicited
bulk email," not "no more than N per day." See `docs/decision-log.md`,
"Throttled sending from a personal account: considered and rejected."

**What's real:** consolidating an agent's sends across storms in a period,
on top of a genuine warmup schedule (`phases.md`) once a real provider is in
place, not instead of one. This needs a send design that still names which
specific storm day(s) a consolidated email refers to (item 106; the "claims
a report, never damage" rule in `CLAUDE.md`), and it needs the frequency cap
(items 15, 19) built around windows of agents, not per-storm counts.

**When:** item 15/19, when the send queue and frequency cap are designed —
this is a concrete input to that design, not a separate task.

**Resolved 2026-10-02.** The developer decided: nothing is sent from a personal
account, a provider is used. That settles the throttling question. What this
item found that is still live (consolidating an agent's sends across storms, and
building the frequency cap around windows of agents) is carried into item 15
and not lost. Which provider is still open (item 119).

## 126. Realtor deduplication rule — decided, not built; supersedes the 2026-09-01 decision

**Status:** resolved 2026-12-01 — decided, nothing to build: exact email only, the 2026-09-01 rule reinstated (decision
log 2026-12-01, "Realtor dedup: exact email only; DNC per address"). Was: open, unblocked 2026-11-30; before that open
(parked), gated on item 83.

**Supersedes** `docs/decision-log.md`, "No realtor deduplication beyond
exact normalized email" (2026-09-01). The rule: dedupe on matching
normalized email, and on matching name plus phone, keeping the most recent
record. Not implemented — `realtors` still has 7,082 rows on the old,
no-dedup basis.

**Open sub-questions, not yet answered:**
- **Link, don't delete.** `listings.realtor_id`, `send_log.realtor_id` and
  `dnc_list.realtor_id` all point at `realtors` rows; merging two rows
  means repointing three FKs' worth of history, not removing a row.
- **Phone match scope** — the agent's own phone only, or the office phone
  too (a shared office line would over-merge distinct agents).
- **How DNC applies across a merged group** — if one of the pre-merge
  identities was suppressed, does the merged identity inherit that, and
  does merging ever need to *split* a suppression back out.

**When:** after the RBI realtor import (item 83) lands — merging now,
against the pre-import data, would just need redoing.

**Re-checked 2026-10-28 (sweep):** still not built; `realtors` now has 9,203 rows (7,082 above).

**Unblocked 2026-12-01:** item 83 is loaded on both machines, so the trigger above has fired. `realtors` has 9,213
rows and 9,213 distinct addresses on `hail-dev` (the exact-email rule already holds by `email_norm`); the name-plus-phone
half and the three sub-questions are what remain.

**Decided 2026-12-01 (developer).** The name-plus-phone half is dropped; the rule is exact normalized email, which
`realtors_email_norm_uq` already enforces.
- **Link, don't delete:** nothing is merged or deleted unless the address is the same; an agent's other addresses are
  kept as separate rows, for reach.
- **Phone match scope:** does not arise, with no phone matching.
- **DNC across a merged group:** there are no merged groups; `dnc_list` blocks the address on it only. A spoken
  "stop emailing me" is handled by adding every known address for the person by hand.

## 129. The Constant Contact export may be missing ~9 months of unsubscribes

**Status:** accepted 2026-10-28 (developer). RBI's newsletter account is separate from the hail system's
(decision 2026-10-07), so its unsubscribes reach `dnc_list` by hand: Constant Contact emails each
unsubscribe to the developer, who uploads them through `/admin`. The newsletter goes out about every one
to two months. The developer confirmed the unsubscribe list (719, newest 2025-09-16) is current; the
export was filtered by list (an unsubscribe in Constant Contact is account-wide, so a status-filtered
export is the stronger check if ever in doubt). The 2025-10-20 export staged on 2026-10-02 adds nothing
(all 691 already held). No send gate was built (decision log 2026-10-28, options A and B considered).
**First use, 2026-10-28:** `unsubs_10_28_26.csv`, 8 addresses from the notification emails, uploaded and
committed (batch 6). The file needed the export's exact column names (`Email address`, `Email status`,
`Created At`); the non-breaking spaces copied with the addresses were stripped by the parser. One address
was mistyped while editing the file (`alexfchisolm`): the right one (`alexfchisholm`) was added by hand
as `dnc_id` 4664 and the typo, 4663, marked removed by the developer. 768 active suppressions.

**When:** revisit if the notification emails stop, if someone other than the developer runs sends, or if
the newsletter starts going out much more often.

`rbi-constant-contact-dnc-list-09-28-2026.csv`'s newest recorded unsubscribe
is 2025-12-13, but the export itself was pulled 2026-09-28 and Constant
Contact is still RBI's active marketing vendor — so either nobody has
unsubscribed from anything RBI sent in the last nine months, or the export
was date-filtered somewhere upstream and is quietly missing that whole
window. Ask RBI's marketing contact whether the export was filtered by
date, and if so, pull an unfiltered one before relying on this list.

**When:** before the first send.

**Checked 2026-10-02.** `do not contact file constant contact.csv` (received
that day) holds the same 719 addresses as the 2026-09-28 export: 719 of 719 in
common, none new to `dnc_list`, newest recorded unsubscribe 2025-09-16. The
2025-12-13 date in this item is from the Airtable list, not Constant Contact.
This does not show the export was filtered: the file has no unsubscribes in
2021 or 2024 and one in 2025, so a quiet nine months is plausible. It does not
show completeness either, since two pulls returning the same set only shows the
tool is consistent. Not known: whether Constant Contact tracks other
suppression statuses this export omits. **Next:** ask RBI to read the total
count, newest date and any other suppression statuses from the Constant Contact
UI. Close when that matches 719 / 2025-09-16, or import what differs.

**Related, 2026-10-06.** Someone who unsubscribes through Constant Contact's own
footer lands in Constant Contact's suppression list, not in `dnc_list`. With
Constant Contact as the provider (decision log 2026-10-06) nothing copies those
back. Needs a pull of Constant Contact's suppressions into `dnc_list` (a sync,
user-initiated or scheduled, never a send path). Settle the design with this
item's export question: both are about whether `dnc_list` matches Constant
Contact's.

**Update 2026-10-07:** the spike showed the sync is more than housekeeping; see item
182.

## 130. `dnc_list.realtor_id` isn't maintained automatically

**Status:** resolved 2026-11-02

The DNC import's commit SQL never sets `realtor_id` — today's 108 linked
rows came from a one-time manual backfill (`UPDATE 108`), run once against
the realtors that existed at the time. A realtor added to the hail system
*after* their suppression was recorded stays unlinked, silently — the
suppression itself still works (`dnc_list.email_norm` is the enforcement
key, `realtor_id` is documented as "convenience only, never a requirement"
in `database-schema.md`), but anything that reports "which of our known
realtors are suppressed" by joining on `realtor_id` rather than email would
undercount. Decide between a periodic backfill job and setting it on
every `realtors` insert.

**When:** with the send path — whichever report or check first needs
`realtor_id` to be trustworthy.

**Measured 2026-09-30:** 118 `dnc_list` emails match a `realtors` row, but only 108 have `realtor_id` set. The 10-row gap is this item's undercount, already occurring.

**Re-checked 2026-10-28 (sweep).** The two Constant Contact sync paths now link the realtor at insert
(`hailsys/constantcontact/unsubs.py:53`, `statuses.py:68`); the admin import (`hailsys/queries/dncimport.py`) does
not, and a realtor added after the suppression still stays unlinked. 120 active `dnc_list` emails match a
`realtors` row, 108 are linked: the gap is 12. No code reads `dnc_list.realtor_id`: the send path was built
without needing it. **When:** when anything reads `dnc_list.realtor_id`.

**Resolved 2026-11-02.** Linked on insert, in the database (`sql/064`): a BEFORE INSERT trigger on `dnc_list` fills
`realtor_id` from the realtor with the same address when none is given, and an AFTER INSERT trigger on `realtors` links
the suppressions with the new realtor's address. Updates are not covered: nothing changes `agent_email` after insert. The
migration linked the 12 unlinked rows, 108 to 120, and none is left. `tests/test_dnc_realtor_link.py` (7, run as
`hail_app`) pins it, including a check that every suppression of a known realtor is linked.

## 133. The DNC upload has no `MAX_CONTENT_LENGTH`

**Status:** resolved 2026-10-02

`dnc_upload` reads the whole file into memory (`upload.read()`) with
nothing capping its size. Fine at hundreds of rows; worth a limit before
someone uploads something much larger by mistake.

**When:** if a large file ever actually arrives.

**Resolved 2026-10-02.** `create_app()` sets `MAX_CONTENT_LENGTH` to 10 MB
(about 70,000 rows against today's ~760). It is app-wide, not in the view:
`CSRFProtect` parses `request.form` before the view runs, so a per-view limit
would come too late. Every POST is capped; the others are tiny. Over the limit,
Werkzeug raises 413 before the view and a handler shows the `csrf_error.html`
page with an upload-too-large message. Tested: a normal file previews, a file
over 10 MB gets the 413 page. A first version had the key misspelled
(`MAX_CONTENT_LENTGTH`); Flask accepts any config key, so it ran with no limit
and no error. Caught in review, not by a test.

## 134. No way to un-suppress through the UI

**Status:** accepted 2026-11-09 for the pilot (developer): removal stays by hand at the database

`dnc_list.removed_at`/`removed_by` exist specifically for this and are
already documented as the reversal path (`database-schema.md`), but
nothing in the admin UI writes them — reversing a mistaken suppression
today means doing it by hand at the database.

**When:** if someone is suppressed by mistake and needs to be un-suppressed.

**2026-10-28.** Done by hand once: a mistyped address from the first newsletter upload
(`alexfchisolm`, `dnc_id` 4663) was marked removed by the developer, and the right one added
(4664). That was a typo, not a person, so the trigger is not met. Item 269 built typed entry
and left this screen out by the developer's choice; this item is the record for it.

**Accepted 2026-11-09 for the pilot (developer).** Removals should be rare and nearly all typos, so they stay a hand
edit at the database (set `removed_at` and `removed_by`), as on 2026-10-28. Item 311 (a removed row blocks
re-suppressing the address) is to be fixed before any address other than a typo is removed. When a screen is built, it
should offer removal only for `manual`, `newsletter`, `legacy_import` and perhaps `hard_bounce` rows: an `unsubscribe` or
`complaint` is the person's own request, and Constant Contact would not send to them anyway. **When:** a real person is
suppressed by mistake and needs to be un-suppressed, or removals by hand become frequent; item 311 first.

## 135. The email copy is a first draft, not final

**Status:** open

See `docs/decision-log.md`, "Email copy and merge fields: first draft, not
final." Images, the testimonials block, and the offer list from the old
Mailchimp newsletter are expected additions — the current draft is short
on purpose (the trust material competes with the storm-specific hook if
placed above the fold), but "short by design" and "short because it isn't
finished yet" need to stay distinguishable, and right now this is mostly
the second one.

**When:** before the first real send.

**Update 2026-10-08 (`ef4eeb2`).** The first real template is in the repo
(`hailsys/email/templates/hail_alert.html` and `hail_alert_subject.txt`): logo, a storm data
panel, a table of listings (one or several storms, one or several listings), the schedule button
and a second link for existing customers, the "Most of These Are Small" band, a testimonial, the
CRA and BBB badges, and a one-line advertisement notice. Constant Contact adds the postal address,
Unsubscribe and Update Profile itself. It has been test-sent to a Gmail inbox and looks right.
Still open: marketing sign-off on the factual claims (80% certifiable as-is, "most hail repairs
come in under the insurance deductible", the $35 five-year certification, the attributed Yelp
quote), and the badge and logo images, which are hosted in the dev trial's Constant Contact
Library and need re-uploading to the production account (the URLs are settings).

**Update 2026-11-04 (developer):** not a one-time sign-off: marketing supplies the copy each time an email is to go out. `docs/deploy.md` §11 now asks for this send's copy from marketing.

## 136. Open question: should `nearest_miles` always appear in the email?

**Status:** accepted 2026-10-29: always shown, for now

"Hail was reported 4.8 miles from your listing" is a much weaker hook than
"0.3 miles," and may undercut the message rather than strengthen it for
the far end of the match radius. Options: always show it, only show it
under some distance threshold, or drop it from the copy entirely and rely
on the fact that a report happened at all. Not decided.

**When:** revisit with item 135's copy sign-off.

**Decided 2026-10-29 (developer).** Always shown, for now. It is today's behaviour: `hail_alert.html` shows it
in the preheader, the panel and each row, and a block-built template's "Nearest report" row is fixed
(`hailsys/email/blocks.py`).

## 138. Re-run the RentCast/DNC/in-house comparison once the updated in-house realtor list arrives

**Status:** resolved 2026-12-01 (re-run on `hail-dev` against item 83's contact load; the Constant Contact third moves
to item 189)

The comparisons in items 55/83/122 were run against `realtors` at 7,082
rows and `Final Realtor Database-09-25.csv`. As of 2026-09-29, `realtors`
has grown to 9,163 (this year's hail dates were added), and a fresh
in-house realtor export is still pending — the file on hand is still the
09-25 one. Checked against the current data as an interim reference point,
**not recorded as a finding, since the in-house list it's half-built on is
about to be superseded:**
- 118 of 9,163 RentCast realtors are on the current DNC list (up from 83 of
  7,082 — the DNC list itself didn't change, the larger realtor pool
  caught more matches).
- 780 RentCast realtors also appear in the (still-old) in-house list, of
  which 4 are already suppressed — up from 675 of 7,082 last time, for the
  same reason.

**When:** as soon as the updated in-house realtor list is available —
re-run all three comparisons (item 122's pattern) against current data,
not these interim numbers.

**Re-run 2026-12-01, `hail-dev`, read only** (distinct lowercased addresses; DNC means active entries). The in-house
side is now RBI's full contact database (item 83: 59,244 records, 39,021 addresses in `contacts_current`), not the
4,187-contact realtor file, so "in-house" counts are not like for like with the 2026-09 figures.

| Measure | 2026-09-28/29 | 2026-12-01 |
|---|---|---|
| RentCast agent addresses (`realtors`) | 7,082, then 9,163 | 9,213 |
| In-house addresses | 4,187 | 39,021 |
| Active DNC entries | 719 | 783 |
| Agents on DNC | 83, then 118 | 121 (1.3%) |
| Agents also in-house | 675, then 780 | 1,698 (18.4%) |
| ...of those, on DNC | 0, then 4 | 54 |
| In-house addresses on DNC | 0 | 344 |
| Agents on the permission list and not on DNC | (no list) | 1,657 |

The 1,657 are the agents a report send could reach on `hail-dev` once the send sandbox (item 317) is off. The third
comparison, against Constant Contact, is not re-run: the only export on hand is the two-year-old one (item 122); it
waits on the current subscriber export, uploaded under item 189 (`docs/deploy.md` §7).

## 140. Match page: mark, don't hide, listings past the freshness threshold

**Status:** resolved 2026-11-04 (item 201 match-page pass)

Once a listing-freshness threshold exists (decision log, item 55 area —
threshold work in progress as of 2026-09-29, `sql/028`), the match page
needs to decide what to do with a listing older than it. Marking is
preferred over hiding: a stale listing is still evidence the storm hit
that address, and hiding rows would make the page's count disagree with
what the export contains.

**When:** with the send path, once the freshness setting itself lands.

**Re-triggered 2026-10-28 (sweep).** Both conditions above have been met and this is still not built:
`listing_freshness_days` is used only by the send lists (`hailsys/web/send.py`, `sendzone.py`, `drip.py`), and
the match page does not mark a listing past it. **When:** with the planned site redesign, item 201 (with items 108, 112).

**Resolved 2026-11-04.** Each listing the send list would leave out keeps its row, dimmed, with a tag ("Not seen
recently · last seen <date>" or "No longer active") and a summary line with the count and the advice to pull again. The
rule is one function, `sendlist.listing_reason`, used by the send list's `_reason` and by the match page, so the two cannot
disagree; `matches.fetch_match_detail` returns `list_status` and `list_last_seen` for it. On `hail-dev`, 2026-09-22 HAIL
shows 773 of 773 tagged, as the send preview reports. `tests/test_match_page.py`.

## 143. Structured address input for search

**Status:** open (parked) — gated on `address_searches` showing the need

`/search` takes one free-text line. Census also offers `/locations/address`
with street, city, state and zip as separate fields. Worth building only if the
log shows `no_match` rows that are really a missing city or state. Check:
`SELECT outcome, count(*) FROM address_searches GROUP BY 1`, then read the
`no_match` rows.

**When:** after the search page has been used for a few weeks.

**Checked 2026-10-28 (sweep).** The weeks have passed and the log does not show the need: `address_searches` holds 14
searches (2026-10-01 to 2026-10-13), 12 `matched`, 2 `unparseable`, no `no_match`. **When:** if `no_match` rows appear.

## 144. Fuzzy suggestions for mistyped addresses

**Status:** open (parked) — gated on `address_searches` showing typo misses

`address_key()` standardizes structure, not spelling, so a typo in the street
name is a `no_match`. `fuzzystrmatch` is installed; `pg_trgm` is **not**
(extensions installed 2026-10-01: `address_standardizer`,
`address_standardizer_data_us`, `fuzzystrmatch`, `postgis`,
`postgis_tiger_geocoder`, `postgis_topology`), so trigram suggestions mean
installing it, which needs a yes first. Candidates would come from
`properties` and `geocode_cache`, since Census has no suggest endpoint.

**When:** only if the `no_match` log is mostly typos.

## 145. A local TIGER load, as a swap behind `geocode.py`

**Status:** open (parked) — gated on Census limits or uptime becoming a problem

The better end state, per `docs/decision-log.md` "Address search: Census
Geocoder, keyed through `address_key()`": no external dependency or rate limit,
and the same TIGER data. Not done because the container lacks the tools, the
generated loader script needs rewriting and uses an older vintage (`rd22`,
`TIGER_RD18`), and it would be repeated on the production box. If it happens,
`geocode.geocode()`'s return shape is the interface to keep. It would also need
`postgis_tiger_geocoder`, which is still installed (item 94, dropped with the
extension left in place).

**When:** if `service_error` becomes routine, or Census throttles us.

---

## Watch list — triggers only, no work attached

*30 items, all `open (watch)`. Nothing to do unless the named trigger is observed.*

## 2. `nws_issuer` is NOT NULL and unguarded

**Status:** open (watch)

`iem_data.nws_issuer` is `NOT NULL`, but `parse_row` in `hailsys/iem/parse.py` (moved from `iem_parse.py` in `d70b74d`) returns
`_clean(row["WFO"])`, which is `None` for an empty WFO field. No reject reason
covers it, so such a row would raise `IntegrityError` mid-batch and end the run.

Never observed in 22 years of archive. Left unpatched **deliberately** rather
than guessed at — adding a sixth reject reason for a case that has never
occurred would weaken the closed-enumeration argument that keeps
skip-and-continue from drifting into swallowing whatever goes wrong.

**When:** if a run ever fails naming `nws_issuer`.

**Checked 2026-10-28 (sweep).** Still true: the column is `NOT NULL`, the field is read at
`hailsys/iem/parse.py:230`, and a TODO at `hailsys/iem/common.py:79` points here. None of the 77
`ingest_runs` has failed, and none names `nws_issuer`.

## 8. `WALL CLOUD` and `ICE STORM` are not in `report_types`

**Status:** open (watch)

Two real IEM type pairs absent from the curated 37: `('X', 'WALL CLOUD')` from
2010-08-04 and `('5', 'ICE STORM')` from 2006-12-20. Both rejected as
`unknown_report_type` during the 2003–2015 backfill — the first time that
reason fired against real data.

Two rows in 22 years, both outside coverage, neither roof-relevant. `raw_row`
holds them verbatim so nothing is lost.

The choice is to add them to `report_types` with `roof_relevant = FALSE` (an
`INSERT`, plus a replay of that window to admit the rows), or leave them
rejected. A *recurring* version — a pair appearing in nightly data — would be a
seed gap to fix rather than a parser bug.

**When:** decide if a third unknown type ever appears.

## 12. Is a "storm" a first-class entity, or just a query?

**Status:** open (watch)

The UI concept is *"Hail — August 24 — 14 neighborhoods."* That groups many
individual reports into one event. Currently that grouping is a query
(`GROUP BY date, report_text`), not a table.

A real `storm_events` table would let someone name an event, attach a campaign
to it, and report on it as a unit. `send_log` would reference the event as
well as the match. The cost is a clustering rule — what makes two reports part
of the same storm? Same day? Same day and type? Spatial proximity?

Deferring is safe as long as the query-based grouping stays consistent. But if
it becomes a table later, matches made before it exists have no event to
belong to — a backfill problem created by waiting, not avoided by it.

**When:** Phase 2, if the storm browser needs to name or campaign against an
event rather than only group by query. *(`database-schema.md`, open question 1)*

**Re-triggered 2026-10-28 (sweep).** Phase 2 closed without the table: no `storm_events` table
exists. The working unit is the Denver storm day: `storm_listing_matches.storm_date` (`sql/057`)
and one likelihood map per storm day (Phase 5c). Stays a watch item. **When:** if a campaign
(item 204) or a report needs to name an event that is not exactly one Denver storm day.

## 18. Retention policy for `raw_payload`

**Status:** open (watch)

The `JSONB` of every RentCast response is cheap at current volume but grows
without bound. No policy set — probably fine indefinitely, worth revisiting if
`listings` gets large.

**When:** revisit only if `listings` size or storage becomes a real cost. A
trigger item, not a deadline. *(`database-schema.md`, open question 8)*

## 31. Derive column lists from `cur.description`

**Status:** open (watch)

Rather than maintaining them alongside the SQL. `ZIPS_COLUMNS` and
`ZIPS_SQL` have drifted twice, and the symptom is a blank cell, not an
error.

**When:** when a third projection drifts.

## 33. `REPORT_POINTS_SQL`'s `LIMIT` keeps the lowest `iem_id`, not the most recent reports

**Status:** resolved 2026-11-02

Because `DISTINCT ON` pins the `ORDER BY`.

**When:** if the map ever hits the 2000 cap.

**Trigger met, measured 2026-10-28 (sweep).** `POINTS_SQL_LIMIT = 2000` (`hailsys/web/views.py:37`),
and the cap is reachable through the normal UI. With "all types" and the radius setting, the
365-day preset holds **4,856** reports today, so the map shows 2,000 and silently drops 2,856, and
the ones dropped are the newest. The worst 400-day window (`MAX_RANGE_DAYS`) holds 10,075. HAIL
alone peaks at 689 in any 400-day window, so the default view (HAIL, 30 days) is unaffected.
Nothing on the page says the map is capped.

The fix is product code (for the developer to key in): order by time in an outer query so that the
2,000 kept are the most recent, and show "showing 2,000 of N" on the map.

**When:** before the Territory page is used with "all types" over 90+ days, at the latest before Phase 6.

**Resolved 2026-11-02.** The `DISTINCT ON` now sits in an inner query; the outer query keeps the newest by `utc_datetime`
and counts the full total before the `LIMIT` (`count(*) OVER ()`). `/map/points.geojson` carries `total` and `limit`, and
`map.js` says "Showing the newest N of M reports" above the map when capped. The cap stays at 2,000. Measured before the
fix: "all types, 365 days" showed 2,000 of 5,005 reports, none after 2026-01-26; after, 10-27-2026 back to 03-15-2026.
Only all types with Actionable Only off reaches the cap (actionable, one year: 838). Tests: `tests/test_report_points.py`
(6). Browser check of the note: done 2026-11-02.

## 35. Reverse direction of the radar analysis — signatures with no report

**Status:** closed 2026-10-28, overtaken by the Phase 5b radar-indicated layer and the findings panel (items 206, 251)

Needs event clustering; five overlapping radars re-detecting every ~5
minutes make raw counts meaningless.

**When:** only if the forward result raises a question it can answer.

**Closed 2026-10-28 (sweep), overtaken.** Phase 5b built the reverse direction another way. The
radar-indicated layer (`hailsys/radar/zones.py:124`, `55eddd7`; decision log 2026-10-14) is radar
hail with no report within 5 km. It comes from one MRMS `MESH_Max_1440min` grid a day, so the
re-detection problem above, five radars seeing the same cell every scan, does not arise and no
clustering rule is needed. The findings panel (item 251) counts reports against the layers.

## 38. Per-event-type radius — needs wind analysis first

**Status:** open (watch)

Split out of item 13, which item 13's resolution note didn't settle. Hail
cores are narrow, straight-line wind is broad, and a downburst is very
local, so one radius for every event type is a simplification. When there
is evidence, this belongs as a column on `report_types` next to
`roof_relevant` and `min_magnitude` — same kind of per-type judgment,
already version-controlled, queryable from SQL.

**When:** when there's wind analysis to base a number on. *(`tuning.py`'s own
comment already points here.)*

**Added 2026-10-20 (owner's direction):** the focus is hail. No wind analysis is planned for now, so this
item stays a watch item and nothing is built toward it. Radar work (items 205, 206, Phase 5b) covers hail only.

## 41. Index on `report_zip_distances (zcta5)` — for address lookup

**Status:** open (watch)

The table's only index today is the `(iem_id, zcta5)` primary key, which
serves the `d.iem_id = i.iem_id` join `storms.py` runs. A `zcta5`-first
index would serve a different access pattern — "every report near this one
zip" — which nothing queries yet but item 23's address-lookup tool would.

**When:** when item 23 is built.

**Updated 2026-10-01:** item 23's tool shipped, but it queries `iem_data.geom`
(GiST) directly, not `report_zip_distances`, so this index is still not needed.

**Re-triggered 2026-10-28 (sweep).** Still not needed: the primary key is the only index, and the only
code that reads the table is `hailsys/queries/storms.py` (by `iem_id`); the two scripts that touch it
build and verify it. **When:** when a query reads `report_zip_distances` by `zcta5` first.

## 42. A complete pull where every zip failed still counts as pulled

**Status:** resolved 2026-11-02

`run_pull` marks `api_status = 'complete'` once it's iterated every zip,
regardless of how many individual zips returned a non-200 and zero
listings. A pull that technically finished but got nothing back reads the
same as one that worked.

**When:** edge case; revisit if it's observed for real rather than reasoned
about.

**Resolved 2026-11-02.** `run_pull` counts the zips RentCast failed to answer; if that is every zip, the pull ends
`failed` and logs `event=pull_all_zips_failed`. A zip answered with no listings (an empty zip or a 404) counts as
answered. A pull where only some zips failed stays `complete`, and `api_call_log` keeps each zip's status. The storm list
already leaves out `failed` pulls, and the banner already shows a failed phase. The automatic match still runs after
such a pull, which is harmless (it matches listings already held). Tests: two in `tests/test_pull_jobs.py`; the "every
zip failed" one fails on the old code (checked).

## 44. A pull job produces two feed lines

**Status:** open (watch)

`hailsys/web/jobs.py`'s `_pull_and_match` runs `match_storm` right after
`run_pull`, so one click surfaces as a pull line and a separate match-run
line in the activity feed. Accurate — both things happened — but reads as
more activity than one decision produced.

**When:** acceptable for now; revisit if the feed gets noisy.

## 52. Re-check for NULL property coordinates as more zips are pulled

**Status:** open (watch)

`properties.geom` is generated from `list_latitude`/`list_longitude`; a row
missing either produces a NULL `geom`, silently dropping that property from
any spatial join. Worth a periodic check as more zips get pulled and the
`properties` table grows past its Phase-3 size.

**Re-checked 2026-09-26 — figure was stale.** Still zero, but against
16,407 properties, not the 1,964 this item originally cited. No property
has a NULL `list_latitude`/`list_longitude` or a NULL `geom` today.

**When:** periodic, as pull volume grows.

**Re-checked 2026-09-30:** still zero NULL `geom`, now against 25,219 properties (16,407 on 2026-09-26, 1,964 when filed).

**Re-checked 2026-10-28 (sweep):** still zero NULL `geom` and zero NULL `list_latitude`/`list_longitude`, against 25,384 properties.

## 54. Missing agent email — watch it as a rate

**Status:** open (watch)

`listingAgent.email` is frequently missing (`docs/data-sources.md`), and a
listing with none gets no `realtor_id`, so it has nobody to send to. Measured
2026-09-22: the 2026-09-21 pull returned 231 new listings and **40 (17%)** had
no agent email. Across all 508 listings it is 49 (9.6%), and it varies a lot by
zip — 80014 9 of 277, 80103 8 of 40, 80105 4 of 45, 80135 0 of 68, 80136
28 of 78 (36%). Of the 49, 30 carry an office email, which is the question
item 19 leaves open. One pull is a small sample; track the rate as more zips
are pulled before treating 17% as typical.

**When:** watch as pulls accumulate; it decides how much outreach is
reachable at all, so settle it before Phase 5.

**Re-measured 2026-09-30:** 3,927 of 26,093 listings (15.0%) have no `realtor_id`. The 9.6% figure above (49 of 508 listings) is what it was when filed.

**Re-measured 2026-10-28 (sweep):** 3,970 of 26,320 listings (15.1%) have no `realtor_id`. The "settle it before
Phase 5" above has passed without a decision being needed: under the warm-pool audience (decision log 2026-10-07),
who may be emailed is decided by item 189's recorded basis, not by whether RentCast returned an email, so this rate
now limits reach less than it did. **When:** re-measure at each parking-lot sweep.

## 56. Backfill progress and ETA should count reports, not ID range

**Status:** open (watch)

`scripts/backfill_zip_distances.py` batches by `iem_id` range and reports
progress and ETA as a fraction of that range. `iem_id` runs 1 to 398,134 for
177,515 reports — the range is 2.2 times the row count (presumably ids
consumed by inserts that did not land), and nothing guarantees the ids are
evenly spread over time. So the logged percent complete and ETA are measured
against ids that do not exist. Count the reports still needing rows up front
and report progress against that.

**When:** only if the script runs again — a ceiling change or a TIGER reload
(`scripts/verify_zip_distances.py` covers the check afterward).

## 108. Match-page column widths are positional

**Status:** resolved 2026-11-04 (item 201 match-page pass)

`style.css` sizes the matched-listings columns with
`.agent-group th:nth-child(n), td:nth-child(n)` rules, one per column, nine
today (Address, Zip, Type, Built, Price, Nearest, Max, Reports, MLS), and they
sum to 71rem. Nothing ties the numbers to the headings in `matches.html`. Add,
remove or reorder a column there and every width after it lands on the wrong
column, with no error: the table still renders, just with an address-wide Zip
column and a narrow Address.

**When:** if those columns change.

**2026-10-28 (sweep):** waits on the planned site redesign, item 201 (developer's decision). **When:** with item 201, or if these columns change first.

**Resolved 2026-11-04.** The widths are set by column class (`.match-table .col-addr` ... `.col-mls`) on each `th` and
`td` in `matches.html`, not by `nth-child`, so a column added, removed or moved takes its width with it.

## 109. The match page on a phone: one column at a time

**Status:** resolved 2026-11-04 (item 201 match-page pass)

The nine fixed columns total 71rem, and `table-layout: fixed` can't shrink
below that, so on a phone each agent group scrolls sideways inside its own
`.table-scroll`. The Address column alone (22rem) is wider than a 360px
phone's content area (about 19.5rem), so it shows one column at a time. The
right-edge shadow on `.table-scroll` is there so the scroll is discoverable.

**Considered and declined 2026-09-24: stacked cards under 40rem** (each row a
block of label/value pairs, from `data-label` attributes on the cells).
That page is desktop scan-and-compare work, and cards would give up the
side-by-side comparison it exists for. Smaller options if it comes up: one
shared scroll container for all agent groups, so a phone scrolls sideways once
and not once per agent; or a narrower Address column with a sticky first
column, which would change the widths in item 108.

**When:** if anyone actually works it on a phone.

**Resolved 2026-11-04.** Under 48rem the Address column is 12rem and `position: sticky` on the left, over the other
columns as they scroll sideways (the smaller option above; cards stay declined). The developer checked it in the browser.

## 112. The territory layout on tablets and landscape phones

**Status:** resolved 2026-11-04 (item 201 pass)

- **Landscape phone:** under 48rem the territory map stacks below the table at
  `height: 50vh; min-height: 14rem`. On a phone in landscape that is nearly
  the whole visible height, and a one-finger drag on a Leaflet map pans the map
  instead of scrolling the page, so the page can get stuck on the map.
- **Tablet landscape (about 1024px):** the split stays side by side and the
  nine-column table gets about 45% of the width, so it scrolls sideways inside
  its box. Stacking at a wider breakpoint would fix that, and would stack some
  desktop windows too.

**When:** if anyone uses the territory page on a tablet or phone.

**2026-10-28 (sweep):** waits on the planned site redesign, item 201 (developer's decision). **When:** with item 201, or if these columns change first.

**Resolved 2026-11-04 (developer's yes; checked by the developer).** Landscape phone:  on a touch screen `map.js`
turns Leaflet's one-finger dragging off, so a drag scrolls the page, and adds a "Move map" control that switches it on and
off (pinch-to-zoom always works; with a mouse there is no button and no change); on a short screen
(`max-height: 34rem`) the stacked map is capped at 22rem. Tablet landscape:  the table and map stack below 64rem
(1024px) instead of 48rem, so the table has the full width; a desktop window that narrow stacks too. `tests/js/map_check.js`
covers the control.

## 113. Small CSS leftovers

**Status:** resolved 2026-11-04 (item 201 pass; one point accepted)

- The `.table-scroll` shadow is drawn as a background, which cells with their
  own background paint over, so it doesn't show behind a table's header row.
- `.admin-form` caps the settings form at 24rem even on a desktop, so its
  table is cramped there too. The label-above-value stacking only applies
  under 48rem.
- `td.addr { min-width: 12rem }` no longer does anything on the match page,
  because `table-layout: fixed` ignores it. It is not dead everywhere:
  `.table-scroll td.addr` would apply to any other table with an `addr` cell.
- `h1 ~ table` is now unmatched by any template. The corrected rule is kept as
  a guard for a future page.

**When:** if any of them gets in the way.

**Re-checked 2026-10-28 (sweep).** All four are still there (`style.css:643-656`, `:661`, `:802`, `:340` and `:345`).
**When:** with the planned site redesign, item 201 (developer, 2026-10-28; same as items 108 and 112).

**Resolved 2026-11-04.** Re-checked against today's CSS: (1) the header row of a `.table-scroll` now has a slightly
see-through background (`color-mix(in srgb, var(--panel) 85%, transparent)`, with the solid colour first for browsers
without it), so the right-edge scroll shadow shows behind it too; (2) the settings form is no longer capped:  the Admin tabs
give it `admin-form wide` (item 201, 2026-11-03); (3) `.table-scroll td.addr` and the match page's `addr` class are
removed, the width now set by `.col-addr` (item 108); (4) **accepted:** `h1 ~ table` still matches no page and stays as the
documented guard for a future one.  **When (4):** if a page puts a table straight under its heading, check the rule then.
A scan of every class in `style.css` against the templates, scripts and Python found nothing else unused (`storm-N` and
`usage-*` are built in `map.js` and `_usage_bar.html`).

## 115. Nothing writes `'cancelled'` except the sweep

**Status:** open (watch)

`api_pulls.api_status` allows `'cancelled'` (`sql/008`), and until 2026-09-25
nothing wrote it. Now only `sweep_stale_pulls()` does, for a pull whose
process was lost (item 47). There is no user-facing cancel: once a pull is
running, nobody can stop it, and its cost is spent as it goes. So `'cancelled'`
in `api_pulls` currently means "lost", never "someone chose to stop it". If a
cancel is ever built, it either needs its own status or a column that says
which kind of cancel this was.

**When:** if a cancel affordance is ever wanted.

## 117. An all-types pull can't be recorded

**Status:** resolved 2026-10-02 (`0b3d7a3`; found resolved in the 2026-10-28 sweep)

`api_pulls` has a `storm_link_paired` CHECK: `storm_date` and `report_text` are
both set or both NULL. `pull_start` accepts a missing `type`
(`report_text = ... or None`), so a `POST /pull` without one would insert a
storm date with no report type, fail the constraint in the pull thread, and
log `event=pull_job_failed`. The banner would then say it lost track of the
pull after about 15 seconds. The Pull links always send a type and `/match`
requires one, so nothing in the UI reaches it; found 2026-09-25 while
diagnosing item 116.

**When:** if a pull of every type is ever wanted, or `/pull` is reachable from
anywhere else.

**Resolved 2026-10-02, recorded 2026-10-28 (sweep).** `0b3d7a3` (item 51's commit) added
`if report_text is None: abort(400)` to `pull_start` (`hailsys/web/views.py:853-855`), so a `POST /pull`
without a type is refused before any `api_pulls` row or thread exists; the failure above can no longer
happen. The zone pull (`/pull/zones/start`) sets a type as well (pull 1228: HAIL). An all-types pull is
still not a feature; if one is ever wanted, `storm_link_paired` (`sql/013`) is the constraint to change.

## 118. The live pull banner: limits

**Status:** open (watch)

The banner under the storm-list heading replaced the "Pull started" flash
(decision log, "A live banner under the heading replaces the \"Pull started\"
flash"). **Confirmed working end to end by the developer in the browser,
2026-09-27:** this was the display they had been trying to fix all along, and
it now updates on its own from "Pulling…" through to the finished message,
with no refresh. What it still doesn't do:
- **It shows only the pull the user just started.** Another user's running pull
  appears in the Status cells and the Activity page, not in the banner.
- **It is one-shot.** Any reload of the storm list clears it, a marker older
  than 10 minutes is ignored, and leaving the page and coming back before the
  pull finishes loses it (the Status cell still shows the state).
- **It polls up to 200 times** (10 minutes), then stops.
- **A re-pull of an already matched storm ends with "0 new matches"**, because
  `matches_created` counts new rows only.

**When:** the rest, if it bothers anyone.

## 123. 11 non-Land properties have no house number and can't be deduplicated by address

**Status:** open (watch)

`address_key` is `NULL` for 170 properties (item 55). 159 are `property_type
= 'Land'`, already excluded from matching by `_MATCH_SQL` — vacant land has
no roof, so this doesn't matter for outreach. **11 are not Land** (9 Single
Family, 1 Condo, 1 Manufactured) — real, matchable properties with an
address RentCast gave with no leading house number (a rural road-and-number
format, or a literal `Tbd` placeholder), so none of the dedup work in item
55 can ever apply to them, even after it's wired in.

**When:** known gap, revisit if one of the 11 is ever actually matched and
emailed about.

**Re-measured 2026-09-30:** 23 non-Land properties have a NULL `address_key` (11 when filed), out of 287 NULL keys overall.

**Re-measured 2026-10-28 (sweep):** still 23 non-Land, out of 290 NULL keys and 25,384 properties. 14 of the 23 have a report match;
none has ever been emailed (no `send_log` row reaches a NULL-key property), so the trigger has not fired.

## 125. `address_key`'s `house_num` can hold a range, not just a number

**Status:** open (watch)

`3440-3450 W 55th Pl` (one of the 21 duplicate groups, item 55) standardizes
to `house_num = '3440 3450'` — a range, not a single number. Nothing
downstream currently assumes `house_num` is a single integer-like value, so
this isn't breaking anything today, but it's a shape the key can take that
isn't obvious from the column's own name.

**When:** if it ever breaks a comparison or a parse.

## 137. `agent_first_name` (splitting `agent_name` on the first space) has known failure modes

**Status:** open (watch)

Fails on titles (`"Dr. Susan Clark"` gives `"Dr."`) and on people who go by
two given names. Checked against the current data (item 16's decision-log
entry): 3 single-word names exist today, all of which render as the whole
name and read fine as a greeting — no titles or two-given-name cases found
in the current 7,082. Not a problem yet, but the in-house realtor import
(item 83) is expected to be messier than RentCast's data, and that's where
this is more likely to actually bite.

**When:** if the in-house realtor import makes this worse.

**Re-checked 2026-10-28 (sweep), partly addressed.** `render.first_name` (`hailsys/email/render.py:101`, `ef4eeb2`)
returns no name, so the email opens "Hello.", for a single word, a comma, a digit, a company word, or a first word
that fails `[A-Za-z][A-Za-z'-]{1,24}`, which a dotted title ("Dr.") does. Across 9,203 realtors: no title-prefixed
name, 3 single-word names. Still not handled: an undotted title ("Dr Susan Clark" gives "Dr") and two given names.
The trigger stands.

## 141. RentCast street names sometimes carry an embedded comma

**Status:** open (watch)

A meaningful share of `property_address` values put a comma inside what
should be one continuous street name before RentCast's own city/state/zip
commas — `13456 Via, Varra`, `County Road, 22`, the highway addresses
already covered under item 55 (`8557 Highway, 86`). RentCast's own
`address_1`/`address_2` split breaks at that comma too, so the street name
lands partly in each field. Degrades `address_key` and any other parsing
built on the raw string. Reported at roughly 1,721 addresses (6.9%) of the
current table; **that count is as reported, not independently reproduced
this session** — two different reproduction attempts landed at 24.2% (too
broad, catches the ordinary Unit/Apt comma) and 1.66% (too
narrow), neither matching. The phenomenon itself is confirmed real via
direct examples; the precise count needs its exact method double-checked
before it's cited elsewhere.

**When:** known limitation, not currently blocking anything.

## 142. One property has house number 0

**Status:** open (watch)

`0 County Rd, 102 Lot 3, Elbert, CO 80106` — confirmed, a single row,
`address_key` `0||102||LOT 3|80106`. Not investigated further; noted in
case it ever causes a downstream surprise (a `0` house number failing a
truthiness check somewhere, for instance).

**When:** note only.

## 146. `geocode_cache` rows never expire

**Status:** open (watch)

Census address data changes slowly and `hail_app` cannot update or delete cache
rows, so a re-geocoded or renumbered address keeps its old point until someone
with admin access removes the row. Watch for a search whose point is visibly
wrong.

**When:** note only, until a wrong cached point is reported.

## 147. The Census request rate is self-imposed

**Status:** open (watch)

`RATE_LIMIT_PER_SECOND = 2` in `hailsys/geocode.py` is a conservative guess;
Census publishes no limit we could verify. Only cache misses reach the network.
Raise it only on evidence, and watch for HTTP 429 in the web log.

**When:** a run of 429s, or bulk geocoding is ever wanted.

## 148. `BENCHMARK = "Public_AR_Current"` is a versioned name

**Status:** open (watch)

Census retires benchmark names over time. A sudden rise in `service_error` or
`no_match` in `address_searches` is the signal. Check
`https://geocoding.geo.census.gov/geocoder/benchmarks` before changing it.

**When:** that rise.

## 153. Agent email and phone are visible to viewers

**Status:** open (watch) — accepted 2026-10-01, revisit on the trigger below

`MATCHES_COLUMNS` includes `agent_email` and `agent_phone`; `/storms/matches.csv`
and `/exports/matches.csv` are `login_required`, viewers included; and
`/storms/matches` renders both fields under each agent heading
(`matches.html:50-51`). Only the realtor list (`/exports/realtors.csv`) is
`sender`/`admin`. That split was deliberate on 2026-09-24 (decision log, "Who can
download what", matching Phase 4's done-when that a viewer can browse and
export).

**Accepted 2026-10-01, not resolved.** RBI is a small office, anyone who would
hold a viewer account already has this data by other means, and restricting it
later is a small change: column filtering on the exports plus a role check on the
one template block.

**The realtor export's `sender`/`admin` restriction is about bulk extraction, not
about the contacts themselves.** One file with every agent's email and phone is a
different exposure from reading them a storm at a time. Do not "fix" the
inconsistency by loosening the realtor export, or by tightening the rest without
reading this.

**When (revisit trigger):** a viewer account is issued to anyone outside RBI: a
contractor, a part-time hire, a partner agency. The premise above then no longer
holds. Identified in review and not filed at the time (decision log, "Review
findings: decisions, and a gap in the review loop").

---

## Filed 2026-10-02 to 2026-10-21 (items 154 to 239), any status

*In filing order, roughly (181 to 188 come after 225). Read each item's status line; this block mixes open, resolved and closed items. Heading added 2026-10-28 (item 213).*

## 154. Fixes land in commits that don't close their parking-lot item

**Status:** open

Item 105 (`postgis` log rotation) was fixed in `4e51bdd` on 2026-10-01 inside an
unrelated commit, and stayed open until a sweep on 2026-10-02. Item 29 (filter
parsing) was mostly fixed by `854f5bc` on 2026-09-18 and was still open two
weeks later. "Findings get filed" covers problems found; nothing covers a fix
that lands without updating its item.

**When:** at each phase close, and before Phase 6. Run the sweep: for each open
item, check its named files, functions and symptoms against the repo and git
history.

**Sweep 2026-10-28 (Phase 5 to 5c, before Phase 6; decision log 2026-10-28, "Parking-lot sweep").** Every item not
already resolved, closed or dropped, plus the `accepted` ones, was checked against the repo and the database (read
only), in eight batches with the developer's yes before each set of edits. **120 checked: 17 resolved, 2 merged,
4 closed, 1 dropped, 88 still open (many with a corrected trigger or a re-check line), 8 waiting on the developer**
(83, 87, 96, 135, 136, 202, 209, 222). Item 213 was resolved at the end; this item stays open, since it is the sweep.
- **Found done but still open:** 117, 177, 218 and 227 (each fixed in a commit that did not close it, this item's
  pattern), and 55, 120, 180, 181, 182, 191, 199, 203 and 210 (built, with a status line outside the vocabulary).
- **Closed:** 35, 205 and 206 overtaken by Phases 5b and 5c; 215 by decision. Merged: 179 into 189, 200 into 196.
  Dropped: 11.
- **Fixed in the sweep, tests only:** 171 (`test_cc_tokens.py` skips without `cryptography`), 214
  (`test_log_guards.py`: the 039 and 059 guards), 228 (`test_rentcast_zip.py`), 229 (the cap-override test in
  `test_send_queue.py`), 263 (the `__pycache__` skip). Each mutation-checked where it guards a behaviour. No product
  code changed.
- **Filed:** 271 (resolved), 272 (schema docs behind by 19 migrations), 273 (the host test run ends with 24 errors),
  275 (the zip search logs error bodies); item 188 widened (the setup doc would load the dev seed files on production).
- **Triggers that had passed without anyone noticing:** 33 (the map cap, reachable today), 167, 214, 222, 228, 229,
  241, 245. Most were "the next edit to X" triggers: the edit happened and the item was not read. Worth checking, at
  the next sweep, whether a trigger of that kind can name a file a grep can find.

**When:** at each phase close, and before Phase 6.

**Sweep 2026-11-09 (since the 2026-10-28 sweep; the production deploy, 173 non-doc files changed).** A delta sweep, not a
full one: items 9, 183, 96, 189, 233 and 235 left out by the developer. **17 items checked in three batches:** (A) the 12
open items that name a file changed since `3f13fc0`, found with `git diff --name-only 3f13fc0 HEAD` against each item's
named files; (B) the open items whose **When:** names the deploy, a release, a backup, a restore or a rehearsal (6, two
overlapping A); (C) the open items filed since 10-28 (279; 274 and 280 already covered).
- **Found done but still open:** 289 (release versions, done 2026-11-05, closed 2026-11-09 in `b55bbe3` just before the
  sweep), and in 201 the Storm Days line read "not built" though `f262f18` built it.
- **Triggers updated:** 280 (a pull cannot reach the memory problem, since `upsert_listings` writes one statement per
  listing; production's 4,147-listing pull was fine; the `pg_dump` restore half stands), 230 (the drip rehearsal ran on
  made-up listings, so its trigger passed untested).
- **Unchanged:** 41, 102, 136, 194, 198, 217, 220, 226, 232, 238, 240, 274, 279, 309.
- Also this session, outside the sweep: 87 accepted (the RentCast counts since filing match our logs).

**For the next sweep:** start from batch A's method, `git diff --name-only <the last sweep's commit> HEAD` against the
files each open item names, which catches "the next edit to X" triggers. The base for the next sweep is this sweep's
commit.

## 155. The pull estimate offers "Pull 0 zips"

**Status:** resolved 2026-10-02

Seen 2026-10-02 on `/pull/estimate` for 2026-10-02 HAIL, a storm with no zips in
coverage: "0 zips, about 0 RentCast requests" with an enabled "Pull 0 zips"
button. A click would record an `api_pulls` row for nothing, and workstate would
then read the storm as pulled. No money is spent.

**When:** with the next pass over the pull estimate.

**Resolved 2026-10-02**, the same session it was found. `pull_estimate.html`
shows "No zips in coverage for this storm, so there is nothing to pull" instead
of the button when `zip_count` is 0, and `pull_start()` refuses a zero-zip POST
with a flash, so a hand-built request is covered too. Committed in `0b3d7a3`
with the item 51 work. **Verified:** the page shows the note and no button
(developer, reloaded on `hail-dev`); a zero-zip POST through Flask's test client
as an admin returned a 302 to `/` with the "no zips to pull" flash, left
`pull_watch` unset, and `api_pulls` stayed at 40 rows.

## 156. Four light-mode colour pairs are below WCAG AA contrast

**Status:** resolved 2026-11-04 (item 201 pass)

Found 2026-10-02 while adding dark mode, by computing contrast ratios for the
text and background pairs in `style.css`. These four were already below 4.5:1
(the AA minimum for body text) in the original light colours; dark mode did not
cause them and meets 4.5 for every pair.

| Pair | Ratio |
|---|---|
| link / accent text (`--accent` `#2b7cd3`) on the page background | 4.26 |
| the same on `--panel` (filter bars, admin panels) | 3.94 |
| the "stale" badge (`#64748b` on `#f1f5f9`) | 4.34 |
| white text on the blue filled buttons (`--accent-fill` `#2b7cd3`) | 4.26 |

Candidate fix, checked numerically and not applied: light-mode `--accent` and
`--accent-fill` `#1f6fc4` (5.09 on white, 4.70 on panel, 5.09 as a button
background under white text) and the stale badge text `#566376` (5.57). That
darkens the blues slightly in light mode, so it is a visible change. The
`--accent-fill-hover` value would need the same check.

**When:** whenever, or before Phase 6 if anyone outside the developer reads the
app in light mode.

**Re-triggered 2026-10-28 (sweep).** The colours are unchanged (`style.css:8`, `:9`, `:38`). **When:** with the
planned site redesign, item 201 (developer, 2026-10-28), at the latest before Phase 6.

**Resolved 2026-11-04 (developer's yes).** Light mode `--accent` and `--accent-fill` are `#1f6fc4` (5.09:1 on white and
as a button under white text, 4.70 on `--panel`, 4.86 on `--panel-2`) and `--b-stale-fg` is `#566376` (5.57); the hover
`#2268b4` (5.66) is unchanged and still darker. Every text pair in `style.css`, including the ones added on 2026-11-03/04
(status tiles, usage bar, chips, tag markers, warning tags, formatted boxes), was measured in both themes:  all are now at
or above 4.5:1. Dark mode was already compliant and is unchanged.

## 157. `database-schema.md` was behind `sql/029`–`033`

**Status:** resolved 2026-10-05

Found 2026-10-05 in a docs review. The schema doc, last touched 2026-09-29, did
not mention `sql/029`/`030` (append-only triggers on `send_log` and
`email_templates`), `031` (`geocode_cache`, `address_searches`), `032` (role
search_path) or `033` (one running pull per storm). It still said append-only was
"application code only" and open question 10 was deferred, and its table count
("Twenty-one") was already wrong: `sql/` has 27 `CREATE TABLE`s.

**When:** before Phase 5 send work, so the doc matches the database that work
will rely on.

**Resolved 2026-10-05**, commit `3a595aa`: both guard triggers, the address
search section, the search_path note and the `033` index are written up, question
10 is marked resolved, and the count is 27 (counted from `sql/`, not a live
database). Not checked against the running schema.

## 158. Docs drift: `CLAUDE.md` schema path, `phases.md` Phase 4 date

**Status:** resolved 2026-10-05

Found 2026-10-05. `CLAUDE.md` said to read `database-schema.md`, which is
`docs/database-schema.md` (no copy at the root). `phases.md` said Phase 4 closed
2026-09-23; it closed 2026-09-24 (first marked closed 09-23, then held open a
day).

**When:** with the next docs pass.

**Resolved 2026-10-05**, commit `3a595aa`.

## 159. Dark mode (`2a86732`) had no documentation

**Status:** resolved 2026-10-05

Found 2026-10-05. The commit added `theme.js`, theme variables and a header
switch; no doc mentioned it.

**When:** with the next docs pass.

**Resolved 2026-10-05**, commit `3a595aa`: decision-log entry "Dark mode:
per-browser, follows the OS by default". `command-ref.md`, the README and
`hail-consolidated.md` were not changed.

## 160. `db-schema-diagram.md` and `hail-consolidated.md` lag the migrations

**Status:** resolved 2026-10-05

Found 2026-10-05. `db-schema-diagram.md` stopped at `sql/023`; a grep found
nothing for `029`–`033` in it and nothing for `029`, `030`, `031` or `033` in
`hail-consolidated.md`. Read against the SQL the same day: everything the
diagram drew was correct, but it lacked `dnc_import_batches`, `dnc_import_rows`,
`geocode_cache`, `address_searches`, `properties.address_key`,
`listing_freshness_days`, the guard triggers and the `sql/033` index, and said a
trigger fired on 4 columns that now fires on 5. The consolidated brief counted 23
tables (27 in `sql/`), said append-only was still open (question 10), said the
DNC import had not happened, and its `sql/` layout stopped at `023`.

**When:** before Phase 5 send work, together with item 129.

**Resolved 2026-10-05.** `191a7e0`: the diagram draws `sql/024`–`033`, and the
consolidated brief's wrong statements were corrected. `a4071a9`: the brief was
re-synced through 2026-10-05 (§2 Phase 5 groundwork, §5, §6, §7, §8, §9, §10,
§11). **Not re-checked:** `schema-review.md` is still written against
`001`–`023`, and `docs/phases.md`'s Phase 5 checklist still says the legacy DNC
import is not done (see item 161).

## 161. `docs/phases.md` Phase 5 section still said the legacy DNC import was not done

**Status:** resolved 2026-10-05

Found 2026-10-05 while re-syncing the consolidated brief. The Phase 5 starting
point said "The legacy DNC lists are not yet imported", and its "Not started"
list and checklist still carried the DNC import, while the same section's
progress notes recorded it done on 2026-09-28/29. Its progress also omitted
`sql/029`/`030` (append-only triggers), address search, the Cloudflare Tunnel
and `sql/033`.

**When:** with the next docs pass, before Phase 5 send work.

**Resolved 2026-10-05.** The starting point, the progress list, the "Not started"
list and the DNC checklist line are corrected, and the missing work is added.
The commit is the one that carries this entry; see `git log -- docs/phases.md`.

## 162. `docs/schema-review.md` covers `sql/001`–`023`, not `024`–`033`

**Status:** resolved 2026-10-05

Found 2026-10-05 while re-syncing the diagram and the consolidated brief. The
review prompt says "001 through 023" (line 14), lists what each of those files
does (through `023`), and says `018`–`023` are all wrapped in a transaction.
Ten migrations have landed since: `024`/`025`/`027` (`address_key`), `026` (DNC
import staging), `028` (listing freshness), `029`/`030` (append-only triggers,
which carry the project's most load-bearing rule), `031` (address search), `032`
(role `search_path`) and `033` (one running pull per storm). A re-run of the
prompt as written would skip all of them, including the two guard functions.

**When:** before Phase 5 send work, and before the first migration after `033`.

**Resolved 2026-10-05.** The prompt now covers `sql/001`–`033`, describes each
new migration, expects 27 tables, runs `guard_test.sql` separately (the build
loop is `sql/[0-9]*.sql`), and checks the append-only triggers, the five-column
settings history, `address_key`, the DNC staging tables, the `033` index and the
role search path. **Not run at that time.** The review was run on 2026-10-05 in a
throwaway container the same day; its findings are items 164–167.

## 163. The schema-review build instructions would have overwritten the real roles

**Status:** resolved 2026-10-05

Found 2026-10-05 while rewriting `docs/schema-review.md`. Its build step created a
scratch *database* and ran every `sql/*.sql` file into it. Roles are cluster-wide,
not per-database: `sql/010` ends with `ALTER ROLE ... PASSWORD`, and `sql/032` runs
`ALTER ROLE ... SET search_path`. Run inside the real cluster, with the prompt's
`HAIL_INGEST_PASSWORD=scratch HAIL_APP_PASSWORD=scratch`, it would have reset the
real `hail_ingest` and `hail_app` passwords to `scratch` and broken the web app
and the nightly ingest. Nothing was run that way; it was found by reading.

**When:** before anyone next runs the review prompt.

**Resolved 2026-10-05**, commit `5bcae52`: §1 now says to build in a throwaway
cluster or container, never against the running `hail-dev` or production cluster,
and the build loop skips `guard_test.sql`. Not tested: the throwaway-container
route was written from reading, not run.

## 164. `sql/guard_test.sql` fails on an empty build

**Status:** resolved (residuals) 2026-10-05

Found 2026-10-05 running the schema review in a throwaway `postgis/postgis:16-3.4`
container. The test takes its rows from the first `users`, `realtors` and
`storm_listing_matches` rows, so on a fresh build it stops at its first insert
(`realtor_id` not null). That is its stated design, but nothing told the
reviewer, and `schema-review.md` said to run it right after the build. Seeded
with one row each (plus a report type, an `iem_data` row, a property and a
listing), it passed 24 of 24.

**When:** if the schema is ever built in CI, or by anyone else, make the test seed
its own rows.

**Resolved 2026-10-05**, commit "Docs: schema review run; ..." (`git log --
docs/schema-review.md`): `schema-review.md` §1 now carries the seed statements
and says the test fails on an empty database. **Residual:** the test itself is
unchanged and still not self-seeding.

## 165. `schema-review.md` had three wrong statements

**Status:** resolved 2026-10-05

Found 2026-10-05 by running it. It said to expect 27 tables (a build has 30 in
`public` plus `spatial_ref_sys`: the 27 and `us_gaz`, `us_lex`, `us_rules` from
`address_standardizer_data_us`); that the guard test reported 18 of 18 (24 now,
with `033`); and, in §3, that duplicate constraint names across tables are a
database-wide problem, which is true of index names but not `CHECK` constraints
(`finished_has_timestamp` is on `match_runs` and `ingest_runs`,
`removal_is_complete` on three tables).

**When:** with the next docs pass.

**Resolved 2026-10-05**, the same commit as item 164.

## 166. `settings.listing_freshness_days` was undocumented in `database-schema.md`

**Status:** resolved 2026-10-05

Found 2026-10-05 by comparing every column in the built schema to the doc. `sql/028`
added the column to `settings` and `settings_history` and widened the history
trigger to five columns; `database-schema.md` described four. It was missed when
the doc was updated for `029`–`033` earlier the same day, because the check was a
grep for those migration numbers. It was the only undocumented column in the
built schema; the reverse direction (documented columns the DDL lacks) was only
checked at table level.

**When:** with the next docs pass.

**Resolved 2026-10-05**, the same commit as item 164: both tables' sections and
the trigger definition describe the fifth column.

## 167. Four foreign keys carry Postgres's default names

**Status:** open

Found 2026-10-05. The convention is `fk_{table}_{target}`; these were declared
inline and got generated names: `settings_history_changed_by_fkey` (`sql/020`),
`match_runs_emp_id_fkey` (`sql/022`), `dnc_import_batches_uploaded_by_fkey` and
`dnc_import_rows_batch_id_fkey` (`sql/026`). Harmless to behaviour. The admin
route maps some CHECK names to messages, but nothing was found that maps these
FK names.

**Decision:** leave as applied. A rename is a new migration for a cosmetic gain,
the same call already made for `match_runs_storm_idx` (`schema-review.md` §2).

**When:** with the next migration that touches one of these four tables, or the
next time the FK naming convention is enforced across the schema.

**Re-checked 2026-10-28 (sweep).** Two more inline-declared keys carry generated names:
`email_images_created_by_fkey` and `email_images_updated_by_fkey` (`sql/042`), so six of ours (`layer_topology_id_fkey`
belongs to PostGIS's topology extension). The first trigger above has fired eight times without a rename:
`sql/023`, `028`, `038`, `042`, `045`, `050` and `060` altered `settings_history`, and `061` altered
`dnc_import_batches`. The "leave as applied" decision held each time. **When:** the next time the FK naming
convention is enforced across the schema.

**Re-checked 2026-11-06 (document review).** `sql/066` declared five more inline (`permission_import_batches_uploaded_by_fkey`,
`permission_import_rows_batch_id_fkey`, `send_permission_batch_id_fkey`, `send_permission_added_by_fkey`,
`send_permission_removed_by_fkey`): eleven of ours now. "Leave as applied" still holds. A new table's keys should be named
(`CONSTRAINT fk_{table}_{target}`) when written, since this is the third migration to add some.

## 168. Constant Contact tokens: encryption at rest, and tokens never in logs

**Status:** resolved 2026-10-06 (`5e4983b`)

The Constant Contact OAuth2 grant (decision log 2026-10-06) is the first live
credential stored in the database; every secret so far lives in `.env`. A dump,
backup or stray SELECT would otherwise hold something that acts on RBI's account
(access token about 24 hours, refresh token 180 days unused). Decided: encrypt in
Python before insert, key from `.env`; pgcrypto rejected because the key would sit
in query text and item 99 means logging is unconfigured. Needs the `cryptography`
package (approved 2026-10-06, not yet installed). Rule that goes with it: a token
never appears in a log line or an exception message, including a failed refresh.
Needs a test.

**When:** before `sql/034` and the Constant Contact module are written.

**Resolved 2026-10-06.** `hailsys/constantcontact/tokens.py` encrypts with Fernet
before insert, key `HAIL_TOKEN_KEY` from `.env` (`web` only), `cryptography==50.0.2`
installed. A token never reaches a log line or an exception: every message is fixed
text, `from None` drops the cause, `Grant` and `Issued` hide their token fields from
`repr()`, and only a short `error` code is taken from an error response. Tests
(`tests/test_cc_tokens.py`, `tests/test_cc_oauth.py`) fail if any of that regresses.
Checked live: the stored columns are ciphertext, and no token string appears in the
web logs.

## 169. Rotating refresh tokens need serializing

**Status:** resolved 2026-10-06 (`5e4983b`), one residual

Each refresh invalidates the previous token, so two concurrent refreshes (two web
requests) lose the grant, and recovery is re-running the authorization by hand.
Plan: `pg_advisory_xact_lock`, re-read the latest token row, refresh only if still
expired, insert, commit, and only then use the new token. Persist-then-use is the
whole discipline; the lock is the part it does not cover. Note that item 51 chose
an index over an advisory lock for pulls because the index gave the guarantee;
here no index can, since the failure is on Constant Contact's side.

**When:** with the refresh path in the Constant Contact module.

**Resolved 2026-10-06.** `oauth.get_access_token` takes `pg_advisory_xact_lock`,
re-reads the latest row, refreshes only if still stale, inserts, commits, and only
then returns the token; if the provider answered but the insert fails it logs
CRITICAL and says to reconnect. A test pins the order lock, call, save, commit.
Checked live: two refreshes 34 seconds apart gave rows 82 and 83, each with a new
access and refresh token, so the stored refresh token works for the next refresh.

**Residual:** the lock has not been exercised by two requests refreshing at the
same moment. **When:** before the first send, or when a second process can refresh.

## 170. Does Constant Contact set Reply-To on a rewritten From?

**Status:** resolved 2026-10-06, scoped to a self-authenticated domain on a trial account

Without self-authentication Constant Contact rewrites the visible From to
`@shared1.ccsend.com` (paid) or `@shared2.ccsend.com` (trial). Unknown whether
replies still reach the verified address. A campaign that expects replies needs
this answered. Trial limit: about 100 sends total, length stated as 14 or 30 days
(confirm at signup).

**When:** the trial header test: one send to yourself, read the raw headers.

**Partly answered, 2026-10-06.** A test email went out through Constant Contact and
was replied to. The reply's headers: `From: justynlarry@gmail.com` (the recipient
replying), `To: justyn@roofbrokersinc-weather.com`, and `In-Reply-To` and
`References` naming a `...@synd.ccsend.com` Message-ID, so it answers a Constant
Contact message. A reply goes to the original's `Reply-To` if it has one and to its
`From` otherwise, so the original named `justyn@roofbrokersinc-weather.com` in one
of the two. That address is on a Cloudflare zone with Email Routing, and the
reply's `X-Forwarded-For: justyn@roofbrokersinc-weather.com rbi.justyn@gmail.com`
shows it forwarded to and delivered at `rbi.justyn@gmail.com`. So replies do reach
the verified address.

**What this does not settle:** which of `From` or `Reply-To` carried it, and
whether the original was signed by our domain or by `ccsend.com`. The DKIM and SPF
results in the pasted headers are Cloudflare re-signing the forwarded *reply*, not
Constant Contact's signature on the original. `roofbrokersinc-weather.com` is the
dev domain, not `roofbrokersinc.com` or `send.roofbrokersinc.com`, so it says
nothing yet about RBI's sending identity (item 96).

**When:** read the raw headers of the original message in the receiving inbox
(`From`, `Reply-To`, `DKIM-Signature` `d=`, `Authentication-Results`); that closes
this item.

**Resolved 2026-10-06, from the original message's raw headers.**
`From: "Roof Brokers, Inc." <justyn@roofbrokersinc-weather.com>` and
`Reply-To: justyn@roofbrokersinc-weather.com`: the From was not rewritten and
Reply-To was set explicitly to the same address, so a reply reaches the sender
(it went to that address and was forwarded to the Gmail inbox). Two DKIM signatures
passed: `d=roofbrokersinc-weather.com` selector `ctct1` (aligned with the From, so
DMARC passed) and `d=auth7.ccsend.com`. SPF passed for `in.constantcontact.com`,
which is not the From domain, so DMARC passed on DKIM alone, consistent with
Constant Contact not supporting SPF alignment. The DNS agrees: `ctct1` and `ctct2`
`_domainkey` CNAMEs on `roofbrokersinc-weather.com` point at
`100._domainkey.dkim1.ccsend.com` and `200._domainkey.dkim2.ccsend.com`, the two
self-authentication records.

**Scope, so this is not over-read.** The account is a free trial; production will
be paid, and paid behaviour is not tested. The domain was self-authenticated, so
this does not show what a rewrite looks like. The earlier claim that an
unauthenticated sender is rewritten to `@shared2.ccsend.com` (trial) or
`@shared1.ccsend.com` (paid) was conditional and is not contradicted; it is just
untested. It was a campaign sent from the UI (`X-Campaign-Activity-ID`), so it
says nothing about per-recipient API sends. A trial account can self-authenticate
a domain.

## 171. `tests/test_cc_tokens.py` fails under the host Python

**Status:** resolved 2026-10-28 (parking-lot sweep; uncommitted at the time of writing)

Found 2026-10-06. The file imports `cryptography` at the top, and the host Python
does not have it (the package is in the `web` and `app` images only), so
`python3 -m unittest discover -s tests`, the run `README.md` documents, now ends
with an error instead of passing. `tests/test_cc_tokens_db.py` avoids this with a
try/except around its imports and skips when the package or the database is
missing. The pure test should do the same. Until then the container run
(`docker compose run --rm --no-deps -v ./tests:/app/tests:ro web python -m
unittest tests.test_cc_tokens`) is the one that works, and README's test
instructions and its "100 cases" count are stale for both new files.

**When:** with the next edit to `tests/test_cc_tokens.py`, and before anyone
relies on the host run as the whole suite.

**Resolved 2026-10-28 (sweep).** `tests/test_cc_tokens.py` now guards its imports like `test_cc_tokens_db.py`
(`MISSING`, and `@unittest.skipIf` on its three classes). Host run of the file: 8 skipped, no error. In `web`:
8 run, all pass. README's test section updated to match.

**What this did not fix.** The host run as a whole still ends with errors: on 2026-10-28,
`python3 -m unittest discover -s tests` ran 2,350 tests, skipped 1,842, and had **24 errors**. 8 modules fail
to import (`test_levelreport`, `test_report_levels`, `test_send_deliver`, `test_send_zone_screen`,
`test_templatelist_kind`, `test_testsend`, `test_zone_render`, `test_zone_send_queue`; no `jinja2`, no
`psycopg`), `test_zonewording` has 15 errors and `test_systemd_units` 1 (`psycopg.rows`; "'psycopg' is not a
package", so some earlier module appears to put a stand-in for `psycopg` into `sys.modules`). Proposed
as a new item in the same sweep, not filed here.

## 172. `scripts/status.sh images` reports an image stale when the file changed before the build

**Status:** resolved 2026-11-02

Found 2026-10-06. After `requirements.txt` was edited (17:29:08Z) and `web` and
`app` rebuilt from it (image created 17:29:22Z), `status.sh images` still printed
`STALE: requirements.txt` for both, and the installed package matched the file.
The cause is in `cmd_images`: it lists every uncommitted file plus every commit
newer than the image, and cannot tell an edit made before the build from one made
after it. A file changed and then built from stays "stale" until committed, and
committing it after the build keeps it listed, because the commit is newer than
the image. The output is a false positive, not a missed change, so it errs safe,
but it trains the reader to ignore the line it exists to show.

**Considered:** comparing each file's mtime to the image's creation time for
uncommitted files, and the commit time for committed ones, instead of listing
them all.

**When:** the next time `status.sh images` is read and the answer matters, for
instance before trusting `ingest` for a nightly run after a change.

**Seen again 2026-10-28.** `status.sh images` printed `app` and `web` (built
2026-10-06 17:29Z) as `STALE: requirements.txt`, and `loader` as stale for
`docker/loader.Dockerfile` (item 101's case). Both `app` and `web` import
`cryptography 50.0.2`, the package that `requirements.txt` change added
(committed `5e4983b`, 2026-10-06 23:47Z, after the build), so the flag was false
again. `ingest`, the image the check matters for, read correctly: stale on four
likelihood files, then `OK` after its rebuild. A duplicate (proposed as item 268)
was caught before filing.

**Seen again 2026-10-29, on `ingest`.** `zones.py` was flagged although the image held the committed file byte for
byte: edited at 22:25Z, the image built at 22:31Z, the commit made at 22:38Z (`59267c0`). After the item 276 rebuild,
`load.py` is flagged the same way. `ingest` is the image the check matters for, so a false flag there costs a pointless
rebuild, or teaches you to ignore it.

**Resolved 2026-11-02.** `cmd_images` compares each file's modified time with the build time instead of listing every
commit since the build, and takes the build time from when the tag last moved (`LastTagTime`), because a rebuild that is
all cache keeps the old `Created`. Checked: an edit after the build, a deleted file and a new untracked file are listed;
an edit built and then committed is not. Afterwards `ingest` and `loader` read OK; `app` and `web` were truly behind
`docker/app.Dockerfile` (item 222, 10-29), and a cached rebuild cleared them: all four OK. Known limit, in the script's
comment: a file copied in with an older modified time is missed.

## 173. Constant Contact's auth server rejects Python's default User-Agent

**Status:** resolved 2026-10-06 (`5e4983b`)

Found 2026-10-06 on the first Connect click: the token exchange failed with
`Constant Contact refused the request (403, unknown)` and no `error` field. Tested
with dummy credentials: `Python-urllib/3.x`, urllib's default agent, got a 403 HTML
page from Cloudflare, which sits in front of `authz.constantcontact.com`; the same
request with a custom `User-Agent` reached the OAuth server and got a 401 JSON
`invalid_client`. The real credentials were never checked, so the failure looked
like a credentials problem and was not one. Fixed with `USER_AGENT` in
`hailsys/constantcontact/oauth.py`, sent on the token and account requests, and a
test that fails if either request goes without it. The agent states who we are; it
does not imitate a browser.

**Related finding in the same response:** the error JSON is Okta-shaped
(`errorCode`, `errorSummary`), not `error`. `_error_code` reads both now (item 174).

**When:** the next outside API integration. A bare 403 from a provider behind
Cloudflare is worth a User-Agent check before the credentials.

## 174. `_error_code` accepts only lowercase letters and underscores

**Status:** resolved 2026-11-02

Found 2026-10-06. `hailsys/constantcontact/oauth.py` line 84 matches
`r"[a-z_]{1,40}"`, so an error code with a capital or a digit (Okta's own
`E0000011` style) is logged as `unknown`. The match is deliberately narrow so
nothing but a short code can reach the log; the fix is to widen it to
`r"[A-Za-z0-9_]{1,40}"`, which still excludes spaces and punctuation. Not yet
made; the current tests use lowercase codes and pass either way.

**When:** the next edit to `oauth.py`, or the first time a real error shows up
as `unknown`.

**Resolved 2026-11-02.** The pattern is `[A-Za-z0-9_]{1,40}`: an Okta-style code such as `E0000011` is read, and spaces
and punctuation still read as `unknown`. `tests/test_cc_oauth.py` has `test_an_error_code_with_capitals_and_digits_is_read`,
which fails on the old pattern (checked).

## 175. The connection bar cannot see a revoked or lapsed grant

**Status:** accepted 2026-10-06

The green/red bar on the Admin and Storm Days pages (`hailsys/queries/ccstate.py`)
reads the database only, by design: a page load must cost nothing and must not
fail because Constant Contact is down. So it shows "connected" whenever a token
row exists, and keeps showing it after a grant is revoked on Constant Contact's
side or its refresh token lapses, until a refresh fails. How long an unused
refresh token lives is not in the documentation read (`server_flow.html`); the
180 days used earlier in this project is unverified.

**Accepted** because nothing sends yet, and a failed refresh is not silent: it
logs an error (critical if the provider answered but the new token could not be
saved) and an admin gets the message on `/cc/`.

**When:** before the first real send. Find out what a dead grant looks like, check
the refresh-token lifetime with Constant Contact, and decide whether the bar
should warn on the age of the last issue.

## 176. `.env` was world-readable, and one empty `HAIL_TOKEN_KEY=` line was written

**Status:** resolved 2026-10-06 (no commit: `.env` is untracked)

Found 2026-10-06 while adding the Constant Contact settings. `.env` had mode `644`
and holds the database passwords, the Flask secret, the RentCast key and now the
Constant Contact secret and the token encryption key. Set to `600`. Separately,
`echo "HAIL_TOKEN_KEY=$(docker compose run ...)" >> .env` ran with the inner
command failing, which expands to nothing, so `echo` appended an empty
`HAIL_TOKEN_KEY=` line anyway. Removed with `sed`. The generator now runs through
`docker run` on the built image (compose refuses to start while a required
variable is missing, which the new variable was) and writes only if the key came
back non-empty; the command is in `.env.example`.

**When:** the production OptiPlex needs the same: `.env` at `600`, and the key
backed up outside the box (losing it means re-authorizing by hand).

## 177. The schema docs do not know about `oauth_tokens`

**Status:** resolved 2026-10-14 (`081dc39`, `8d6bff3`)

`sql/034` (2026-10-06) made 32 tables. `docs/database-schema.md`,
`docs/schema-review.md` (covers `sql/001`-`033`) and `docs/db-schema-diagram.md` do
not mention it, nor its trigger and its grant shape (SELECT, INSERT, DELETE for
`hail_app`; nothing for `hail_ingest`). The same lag as items 160 and 162.

**When:** as one pass over the three docs, with the next migration or before the
next schema review.

**Widened 2026-10-07.** Since this item was filed the schema has gained `cc_sync_runs`
(`sql/035`), `cc_sync_conflicts` (`sql/036`) and `sent_emails` (`sql/037`), and
`send_log` has a new `email_id` column with its own frozen-column trigger. That is five
new or changed objects the three schema docs do not mention. Do it as one pass.

**Resolved 2026-10-14 (`081dc39`, `8d6bff3`; found resolved in the 2026-10-28 sweep).** `docs/database-schema.md`
documents `oauth_tokens` with its trigger and grants (`#### oauth_tokens`), `docs/schema-review.md` lists `sql/034`
to `037`, and `docs/db-schema-diagram.md` has `oauth_tokens`, the two `cc_sync_*` tables, `sent_emails` and
`email_id` (item 212's pass). The same lag has since recurred for `sql/043` to `061`: item 272.

## 178. The test email had an unsubscribe link in the body but no `List-Unsubscribe` header

**Status:** resolved 2026-10-07 for API-sent campaigns; one difference unexplained

Found 2026-10-06 reading the raw headers of a Constant Contact test message
(item 170). The body carries an unsubscribe link (reported by the sender); the
headers carry no `List-Unsubscribe` or `List-Unsubscribe-Post`, and the DKIM
`h=` list does not sign them either. The body link meets CAN-SPAM's opt-out
requirement (item 120). The header is a separate thing: it is what lets Gmail and
Yahoo show their own unsubscribe button, and their bulk-sender rules ask for the
one-click form at high volume. A test message to one recipient may simply not get
it; real campaign sends were not checked, and per-recipient API sends were not
tried at all.

**When:** before the first real send. Send a campaign to a Gmail inbox with a
second recipient and read the headers again, and check how an API send behaves.

**Resolved 2026-10-07 for campaigns sent through the API.** The raw headers of the
spike's real send (activity `b12ac1a0-...`, delivered to Gmail) carry
`List-Unsubscribe: <https://audience.constantcontact.com/preferences/unsubscribe?...>`
and `List-Unsubscribe-Post: List-Unsubscribe=One-Click`, and both DKIM signatures
(`d=roofbrokersinc-weather.com` selector `ctct1`, and `d=auth7.ccsend.com`) list them
in `h=`. SPF passed for `in.constantcontact.com` and DMARC passed on the aligned DKIM.
The earlier UI-sent test message had neither header; why is not known. The body
footer (address, Unsubscribe, Update Profile) is added by Constant Contact.

## 179. Constant Contact's permission policy: sends must be gated to a recorded basis

**Status:** merged into 189 (2026-10-28, parking-lot sweep)

Found 2026-10-06 reading Constant Contact's email permission policy
(`knowledgebase.constantcontact.com`, article 5305; re-read the page itself, this is
from a fetched summary). Acceptable permission is express opt-in, or implied
permission "through a client or customer relationship" (business cards, a sale, an
inquiry, membership). Barred: addresses "obtained by surfing the internet or
'scraping' web pages", and any "distribution list or mailing list", including
"public directories". A violation "may result in the termination of your account".
Cold B2B outreach to named individuals is not addressed either way.

Listing agents that RentCast returns are third-party data with no relationship to
RBI, so most of `realtors` is outside the policy. The decision log (2026-09-28)
already scoped Constant Contact to the warm pools: about 339 Constant Contact-active
realtors, and about 675 realtors who called RBI for an inspection. The owner states
that the people to be emailed are currently opted in. Not yet checkable here:
`realtors` has no column for the basis, the client list is not imported, and the
Constant Contact export on file is a two-year-old snapshot, all "Implied", none
"Confirmed". A violation on RBI's existing account could cost RBI its newsletter
account, which is why the hail system uses a separate account.

**Decided 2026-10-07:** the audience is restricted to realtors from RBI's in-house
database and the Constant Contact list; the hail system stays on its own Constant
Contact account (the dev trial today).

**When:** before the first send. Needs a consent-basis column or table (`sql/035`),
the imports (item 129's fresh export, and the in-house database, item 83), and a
send list built only from realtors that have a basis and are not in `dnc_list`.

**Merged into item 189, 2026-10-28 (sweep).** This item's **When** (a consent basis, the imports, and a send list
built only from realtors with a basis) is the eligibility gate that item 189 plans and builds; 189 is the one CLAUDE.md
names as a blocker. The policy research above stays here as 189's background. Note: the `sql/035` named in the **When**
became `cc_sync_runs`; the basis table has no migration yet.

## 180. Send design: one email per realtor per send, listing every affected property

**Status:** resolved (residuals) 2026-10-13. Residuals: the eligibility gate (item 189) and the production box, which has none of it. Status reworded 2026-10-28 (sweep); it read "built and rehearsed on `hail-dev` (checked 2026-10-13); open only for…"

Constant Contact has no single-recipient send: the API is contacts, lists and
campaigns (`POST /emails`, `PUT /emails/activities/{id}` with `contact_list_ids`,
`POST .../schedules` with `"scheduled_date": "0"`). Limits: 4 requests per second and
10,000 per day. Design: one campaign per realtor per send action, HTML rendered here
and carrying every matched property for that realtor (distance, hail size, date), so
an agent with three affected listings gets one email, not three, which also covers
the duplicate-email gap noted in `docs/phases.md`. `send_log` keeps one row per
match; the rows of one email share one `provider_message_id`.

**Order of operations per recipient:** build the list excluding `dnc_list` and
realtors without a basis; insert the `send_log` rows `queued` and commit; re-check
`dnc_list` immediately before the call; create the campaign; store the activity id
in `provider_message_id` BEFORE scheduling; schedule. A crash after scheduling then
leaves an id to reconcile against Constant Contact, and a rerun must never create a
second campaign for rows that already carry one. Runs in a background thread with a
progress banner like pulls; the send itself is a human click, never a timer.

**When:** after the spike (item 181) and the eligibility work (item 179).

**Decided 2026-10-07, after the spike.** Addressing one realtor: one list per send,
deleted once the campaign reports `DONE` (option A; a shared queue list was
rejected because it forces strictly serial sends). Per realtor: `GET` the contact
by address; not found: `POST /contacts` with the send list (`implicit` or `explicit`
by the recorded basis, item 179); `unsubscribed`: write to `dnc_list` and skip;
found and active: bulk add to the send list and poll the activity until `completed`;
create the campaign (take the `primary_email` activity by role), attach the list,
store the activity id, schedule, poll to `DONE`, then delete the list (also
asynchronous). Roughly 8 to 10 calls per realtor: about 1,000 a day at the 10,000
call limit.

**The record is ours.** `send_log` keeps one row per match with the address used and
the Constant Contact activity id, whatever happens to the list or the campaign.
**Decided 2026-10-07:** an append-only table of the rendered subject and HTML, with
the campaign, activity, contact and list ids, one row per email, linked to its
`send_log` rows, because Constant Contact will not return the HTML and a sent
campaign can be deleted on its side. Not yet designed (columns, how `send_log`
points at it, and the guard); that is its own migration.

**Built 2026-10-07 (`bb443a7`): `sent_emails` (`sql/037`).** One row per email: the exact
subject and HTML as rendered; `batch_id` (one send click, the progress banner counts by
it); `sync_run_id` (the unsubscribe sync that cleared the send); `permission_asserted`
(`implicit`, `explicit`, or `none` for an existing active contact, i.e. what we told
Constant Contact); the Constant Contact ids (contact, list, campaign, activity) and the
progress markers (`scheduled_at`, `list_deleted_at`) write-once; the activity and campaign
ids unique, so a rerun cannot create a second campaign; one email per realtor per batch.
`send_log` gained `email_id` (NOT NULL, foreign key; frozen by a second small trigger so
the audited `send_log_guard()` of `sql/029` is untouched). Still to build: the send
engine that fills it in the order above, and the template rendering.

**Decided 2026-10-07: several storms in one email, which matches are eligible, a cap.**
- **Scope.** The send screen lets a sender tick more than one storm day, with a choice to
  combine them into one email per realtor or to send one email per storm. A human ticks what
  goes out; there is no automatic grouping by date window.
- **Events.** A listing carries a list of hail events (date, size, distance). One storm is the
  case of one event per listing. `send_log` already has one row per match (one storm report
  against one listing), so an email covering two storms for a listing is two rows sharing one
  `email_id`; no schema change.
- **Eligible matches.** A match is eligible if it has no `send_log` row other than a failed
  one (failed sends can be retried) AND its storm is no older than **30 days**
  (`match_max_age_days`, a setting).
- **Per-realtor cap.** No more than one email to a realtor in **14 days** (`email_cap_days`, a
  setting), with a visible override. A capped realtor's matches stay unsent and go in the next
  eligible email; nothing is lost.
- **Wording.** The email states facts (the reports, dates, sizes). It does not claim that
  repeated storms make damage more likely; the copy already says a weather report is not a
  finding of damage.
- Both numbers live in the `settings` table, so they appear on the Admin page with the change
  history already built for the radii and the quota.

**Renderer built 2026-10-08 (`ef4eeb2`):** `hailsys/email/render.py` produces the subject and HTML
that go into `sent_emails`. Still to build: the query that turns "eligible matches" into the
renderer's input, eligibility (item 179), the send engine that fills `sent_emails` and `send_log`,
and the send screen.

**Built 2026-10-08:** the send-list query (`hailsys/queries/sendlist.py`, `33a1c4d`, rules and
counts per rule, one event per listing per Denver day), the `stale_listing` rule (item 187,
`943650d`), and the two settings (`sql/038`, `3b91ae4`).

**Send engine decisions, 2026-10-08.** Each email has its own content, so each gets its own
list and campaign: about 10 calls per email (read contact, create if absent, create list, add
and poll, create campaign, update, schedule, poll, delete list). A 437-email day is about 4,400
calls and 25 minutes; a 1,400-realtor day exceeds Constant Contact's 10,000 calls a day.
- **Background thread**, as the RentCast pulls do; progress is read from `sent_emails` by
  `batch_id`.
- **An unknown outcome** (a timeout after a campaign POST): stop that email, mark it "needs
  review", never retry automatically.
- **Auth or quota errors stop the whole batch;** any other failure stops only that email. A
  failed unsubscribe sync stops everything before a row is written.
- **Daily call budget: send what fits and queue the rest.** The rows stay `queued` in
  `sent_emails` and `send_log`; a person resumes them with an explicit click on a later day
  (nothing resumes by itself). Needs a count of today's calls, which does not exist yet, and
  the reset time of Constant Contact's daily limit is unverified (item 183).
- Build order: template store (`email_templates` is empty and `sent_emails.template_id` is NOT
  NULL), CC campaign calls, engine with a fake CC, rehearsal on the dev trial, send screen,
  status sync.

**Phase A built 2026-10-08 (`hailsys/email/send.py`, `queue_batch`).** Writes `sent_emails` and
one `send_log` row per match as `queued`; never commits, never calls Constant Contact; refuses
unless an unsubscribe sync finished OK within 15 minutes; `allowed_emails` is a required
argument, so until item 189 exists a caller must name the recipients.
**Finding while building it:** `sent_emails.permission_asserted` is frozen at insert and NOT
NULL, but whether we assert `implicit` (new contact) or `none` (existing contact) is only known
after asking Constant Contact. So Phase B starts with a read-only pre-check (one `GET` per
recipient) whose answers are passed to `queue_batch`; it also stores `cc_contact_id` for
existing contacts early and skips anyone already unsubscribed in Constant Contact, even if our
DNC list has not caught up.

**Phase B built 2026-10-09 (`20a6e66`, `hailsys/email/deliver.py`)** and **rehearsed on
`hail-dev` 2026-10-09 (`44a846a`).** `scripts/rehearse_send.py --send 1` made the first real send:
one email to `rbi.justyn+t2@gmail.com` for the dev-only seed rows of `sql/dev_rehearsal_seed.sql`
(2026-09-19 storm). Result: `sent_emails` 1 row (`scheduled_at` to `list_deleted_at` about 17
seconds), `send_log` 1 row `sent` with the activity id, `cc_sync_runs` 418 `ok` just before, list
deleted. The message arrived; headers show DKIM (both `roofbrokersinc-weather.com` and Constant
Contact's domain), SPF and DMARC passing, and a one-click `List-Unsubscribe`. The positive
address was an existing subscribed contact, so `permission_asserted` was `none`; the
create-a-new-contact path (`implicit`) has not been run against the real API, only against the
fake. The run also wrote the first `email_templates` row. Not yet done: the send screen (piece 5).
The rehearsal rows are permanent on `hail-dev` and nowhere else; the production box has none of
the Phase B code, the compose variables or the seed.

**Send screen (piece 5) built 2026-10-09** (`e2d9fab` preview, `3d72711` confirm and start,
`5645f90` history; `/send`, admin only; a mandatory allow-list; one global advisory lock
`send:run`; `hailsys/web/sendjobs.py` is the only door to the engine). The **UI send was
rehearsed the same day** with `sql/dev_rehearsal_seed_2.sql` (realtor `rbi.justyn+t3@gmail.com`,
dev only): `sent_emails` 883 `sent`, the activity id in the stored row matches
`X-Campaign-Activity-ID` in the received message, DKIM, SPF and DMARC pass, one-click
`List-Unsubscribe` present. Items 194 (sender choice in the UI) and 196 (pre-queue failures
leave no trace) came out of it.

**Status sync (piece 6) built 2026-10-09 (`53f8d56`)**: `sql/039_cc_status_runs.sql` (applied to
`hail-dev` only), `hailsys/constantcontact/statuses.py`, a **Check for bounces** button on
`/send/batches` (POST `/send/check`, admin only, read-only toward Constant Contact), and a
Bounced state in the history pages. It rechecks every email still `sent` within 14 days, one GET
per email. Code meanings, from Constant Contact's bounces report guide (not from a live
bounce): **B** and **S** address does not exist (also written to `dnc_list` as `hard_bounce`);
**D**, **F**, **X**, **Z** recorded as `bounced` only; **V** vacation autoreply is *delivered*,
so not a bounce; an unknown code is stored as X. **Known limits:** (1) **no complaints
endpoint was found**, so `complained` is never written automatically (`Z`, blocked, is the
nearest signal); (2) ~~the shape of a non-empty bounces response is unverified~~ **verified
2026-10-12** (see below); (3) one GET per email
runs inside the click, which is fine at rehearsal volume and counts against item 191's call
budget at real volume.

**Bounce rehearsal run 2026-10-12** (`sql/dev_rehearsal_seed_3.sql`, batch
`1f9452e5-a6e4-49a4-b171-09fd9cb263fd`, email 1808, to the made-up address
`rbi-bounce-test-7f3k9q@gmail.com`, `hail-dev` only). It exercised the create-a-new-contact path
against the real API for the first time (`permission_asserted` `implicit`). The bounce was reported
about 7 minutes after sending and the check recorded it (`cc_status_runs` 132, `send_log` `bounced`).
The raw record carries `email_address` and `bounce_code` as the parser expects, plus `contact_id`,
`campaign_activity_id`, `tracking_activity_type`, `first_name`, `current_email_address` and
`created_time` (all ignored), and `_links` is `null`. **The code was X**, a real X and not the
parser's fallback, for a mailbox that does not exist, so the B/S guess in the guide was wrong for
this case and nothing reached `dnc_list`: item 198.

**Resume (piece 5d) built 2026-10-12.** A **Resume queued emails** button on `/send/batch/<id>`
(POST `/send/batch/<id>/resume`, admin only, with the count guard that `/send/start` has). It runs
`deliver.run_resume` in a background thread under the same `send:run` lock: `check_resumable`
first, which refuses a batch with nothing queued or whose oldest queued email is more than 7 days
old (`RESUME_MAX_DAYS`); then the unsubscribe sync, so anyone who unsubscribed since queueing
reaches `dnc_list` before the per-email check; then `deliver_batch`. Both `queued` and
`in_progress` emails are resumed; `needs_review` never is. 28 tests; five mutation checks, all
caught. **Known limits:** (1) a failed sync on resume leaves only a log line and a failed
`cc_sync_runs` row, no trace on the history page (the same class as item 196); (2) the daily call
budget is still manual, since the person clicking chooses the number (item 183); (3) a queued
email past 7 days has no way out, because a "discard the rest" action has not been built and
queued rows block their matches from any new send (item 199).

**Rehearsed against the real API 2026-10-12** (`sql/dev_rehearsal_seed_4.sql`, batch
`6f593ef4-afe9-4d98-84d2-c80a6a19af9d`, `hail-dev` only): `--send 1` of two emails sent `+t4` and
left `+t5` queued; **Resume queued emails** in the browser then sent `+t5`, after unsubscribe sync
run 1604, with its own campaign and no second campaign for `+t4`. Both messages arrived, Constant
Contact's `sends` reports show both, and the `bounces` reports are empty. The running `web`
container had to be restarted to pick up the new route.

**Checked 2026-10-13: the three known limits of 5d above are superseded.**
- The daily call budget is no longer manual: every attempt is counted and the engine stops at the
  limit (item 191). The status sync's one GET per email is counted too.
- A queued email past the resume window can now be discarded (item 199, rehearsed 2026-10-13).
- A failed sync on resume still leaves only a log line and a failed `cc_sync_runs` row: filed as
  item 200.
Also built since: one email per house, deduped on `address_key` (item 55).

Still open on this item: the eligibility gate (item 189), and the production box.

## 189. No eligibility gate: nothing yet stops an email to an address outside the warm pools

**Status:** open (parked) — gated on the final service-client and Constant Contact subscriber lists being uploaded on
the production box (`docs/deploy.md` §7). The gate was built on `hail-dev` 2026-11-04 (decision log 2026-11-04). Was:
open (parked 2026-10-08, by developer decision).

Constant Contact's permission policy bans scraped and public-directory addresses (item 119,
closed only for warm pools). The send list does not yet check that a realtor is a service
client or a Constant Contact subscriber, so a real send would email any listing agent with a
non-DNC address. The planned fix is a basis table keyed by `email_norm` (`service_client` /
`cc_subscriber`, with source batch, as-of date and detail), loaded by an admin upload like the
DNC import, and the engine refusing any recipient without a row. Blocked on the fresh
Constant Contact export (item 129) and a usable in-house client list. Today 7 of the 440
Sept 22 realtors are in the client file; the Constant Contact pool adds more.

**When:** before the send screen is usable for anything but our own test addresses. The engine
is built and rehearsed on test addresses only until then.

**The allow-list goes away with the gate (developer, 2026-10-13).** The mandatory allow-list on
the send form is a stand-in for this item: it exists because nothing else says who may be emailed.
When the gate exists, the form drops the allow-list and the preview becomes the list: the
realtors that pass every rule, including having a recorded basis. With no row in the basis table
no one is eligible, so an empty table sends nothing. `queue_batch`'s required `allowed_emails`
argument goes at the same time.

**Requirement from item 55 (2026-10-13):** the gate must be a per-hit rule inside
`sendlist._reason`, not a check after the list is built. The one-agent-per-house dedup runs
after every per-hit rule, so with the gate in `_reason` it prefers the agent who is in our own
database. A gate applied later could remove the winner and leave the house with no email.

**Re-checked 2026-10-28 (sweep).** Still not built. One blocker has moved: item 129 was accepted 2026-10-28 (the
newsletter account's unsubscribes are uploaded by hand). Still blocking: the in-house client list (item 83, waiting on
RBI) and a source for the Constant Contact subscriber pool. Item 179 (Constant Contact's permission policy, the
reason for this gate) was merged into this item the same day; read it for the background.

**Built 2026-11-04 (`hail-dev` only).** `sql/066` (`send_permission`, `permission_import_batches`, `permission_import_rows`,
the trigger `sent_emails_require_permission`, and `no_permission` as a drip stop reason); `hailsys/queries/permission.py`;
the admin Permission list tab (upload with a basis and an as-of date, preview, add, discard, remove an address);
`no_permission` in `sendlist`, `zonesend` and `dripfollowup`, a re-check in `deliver.py`, and a tag on the match page.
**The allow-list was kept, optional (developer, 2026-11-04)**, not dropped as planned on 2026-10-13: empty means
everyone the list kept, and `queue_batch`/`run_send` take `None` for that. `sql/dev_permission_seed.sql` (dev only)
grants the 14 rehearsal realtors. Tests: `tests/test_permission.py`, plus `tests/permission_fixtures.py` for the tests
that write `sent_emails`. Left: the final lists on production.

## 190. Address search as an office tool: jurisdiction, permit issuer and adopted codes

**Status:** open — step 1 (the jurisdiction trial) waived in 2026-11-13 (decision log); steps 2 and 3 wait on its
result. Was: open (parked 2026-10-08, by developer decision: the email work comes first).

**The use.** Staff now look an address up in printed books to learn which jurisdiction it is in,
who issues its permit, and which building codes that jurisdiction enforces. The books are out
of date and miss newer builds. `/search` already geocodes (item 124) and the boundary tables
are loaded, but nothing reads `municipal_boundaries` or `county_boundaries` yet (checked
2026-10-08), so `/search` states no jurisdiction.

**What is known and what is not** (see `docs/data-sources.md` §5 and decision log 2026-09-23):
- Jurisdiction by point-in-polygon is the strong part: DOLA boundaries current, known-answer
  points correct (Civic Center Park, Aurora Municipal Center, Highlands Ranch = Douglas).
- **Newer builds are the open risk.** The Census Geocoder matches street ranges, which lag for new
  subdivisions, and its points are interpolated to about a block. A house too new for the books
  may be too new for Census. Not tested. RentCast properties we already hold carry their own
  coordinates and could be looked up directly.
- **Permit issuer is only partly known:** 50 of 82 issuers have an official who-issues page; 32
  are unverified (item 98), PPRBD covers several El Paso towns, Pueblo may be a second regional
  issuer. Showing an unchecked department name would be a confident-looking error.
- **Adopted building codes are not researched at all.** Which edition of the IRC/IBC, and which
  local amendments, each of the roughly 82 issuers enforces has not been gathered, and codes
  change on adoption cycles. This is a data-collection and upkeep job (a table keyed by issuer
  with the edition, adoption date, source URL and a verified-on date), not something derivable
  from the boundary data. Nothing may be shown to staff as a code requirement without a
  source and a verified-on date.

**Plan when picked up:**
1. Read-only trial first (item 78's idea with our own known answers): about 20 addresses staff
   know, including new builds and ones near a city line; count geocoder and polygon misses.
2. If acceptable: build the jurisdiction lookup, the near-boundary warning (item 77) and the
   correction table (item 75, Hudson at minimum).
3. Issuer and code columns appear only for issuers that have been verified (items 97, 98); the
   rest read "not verified". Answers state their data date ("boundaries as of the last DOLA
   load").

**Related:** items 23 and 124 (geocoding), 70–82 (permits and jurisdiction), 97, 98.

**When:** after the Phase 5 email work; Phase 6 with address search. Start with the trial
(step 1); it decides whether the rest is worth building.

**Update 2026-11-13 (developer).** Step 1 is waived in as a jurisdiction panel and check log on the existing Address
Search page, run on `hail-dev` against the developer's new RBI orders (about three days a week, checked against the
printed book), not a fixed set of 20 addresses (decision log 2026-11-13). No issuer or code columns. **When:** steps 2
and 3, once the trial has at least 50 checks and is read against the pass bar in that entry.

**Built on `hail-dev` 2026-11-13/14:** `sql/069` (`jurisdiction_checks`, the near-boundary setting),
`hailsys/queries/jurisdiction.py`, the panel and check form on `/search` (`c644e7b`, `2ff82ce`, `c2a7477`;
waived in by `eb58f46`).
In release `v0.11.0` (2026-11-17), so the code and the empty `jurisdiction_checks` table are on `rbi-hail01` too; the
trial is run on `hail-dev` only, and production has no city boundaries, so it can record no check (decision log
2026-11-13, addendum 2026-11-17). The trial starts after the DOLA reload (`docs/command-ref.md`, "Jurisdiction trial").

## 191. No count of Constant Contact calls per day; `max_emails` is a stand-in

**Status:** resolved (residuals) 2026-10-13 (`e56b1be`). Residuals (see "Still open" below): the reset time of the daily limit (item 183), the real calls per email after the first real send, and the production box. Status reworded 2026-10-28 (sweep); it read "built 2026-10-13 …; the reset time of the daily limit is still unverified (item 183)"

An email costs about 10 calls (item 180) and Constant Contact allows 10,000 a day, so a
1,400-realtor day cannot finish. `deliver_batch(max_emails=N)` stops after N emails and leaves
the rest `queued` for an explicit later run, but N is a number a person types, not a count of
calls made today. Nothing records calls, and the reset time of the daily limit is unverified
(item 183).

**When:** before a send larger than about 900 emails (9,000 calls), and before the send screen
offers a "send all" button. Until then the screen must pass a `max_emails` it has checked by hand.

**Built 2026-10-13.**
- **Count.** `api.request` records every HTTP attempt in `cc_api_calls` (`sql/040`; method and
  the first path segment only, never an id; append-only, `hail_app` has INSERT and SELECT only)
  *before* making it. Retries, 429s and status polls are included. If the insert fails the call
  is not made, which is safe because nothing was sent; recording after would risk failing
  after a campaign POST succeeded. `hailsys/constantcontact/budget.py` holds `DAILY_LIMIT`
  (10,000), `HEADROOM` (200), `used()`, `remaining()` and `exhausted()`.
- **Window.** The last 24 hours, not a calendar day: the reset time is unverified, and a rolling
  count is never lower than any calendar-day count, so it can be too cautious (the second
  morning) but cannot overshoot.
- **Engine.** `deliver._deliver_all` stops starting new emails once `used >= limit - headroom`
  and returns `budget_stop: True` with the number left; they stay `queued` for the resume button
  on a later day. The email cap (`max_emails`) is checked first. A 429 from Constant Contact
  still stops the batch as before.
- **Screens.** `/send/`, the confirm page and a batch page with queued emails show "calls in the
  last 24 hours: N of 10000, about M more usable". The confirm page also warns (it does not
  block) when the estimate exceeds what is usable. The figures reach the screens through
  `sendjobs.calls_budget()`, so the screens still never import the engine.
- **Tests:** 31 new (6 in `test_cc_api`, 9 in `test_cc_budget`, 5 in `test_send_deliver`, 8 in
  `test_send_screen`, 3 in `test_send_jobs`). Every test that could reach `request` stubs the
  recorder, because the table cannot be cleaned. 24 mutations run, 24 caught (13 on the count
  and the engine, 11 on the screens; one confirm-page gap, the figure itself, was found and
  closed with a test).

**Still open:**
- **The reset time** of Constant Contact's daily limit (item 183). When it is known, change
  `WINDOW` in `budget.py` to a calendar day in the right timezone.
- **`CALLS_PER_EMAIL = 10` is a floor.** The polls in `wait_for_activity` and `wait_until_done`
  each count, so a slow activity costs more. The real figure per email can now be read from
  `cc_api_calls` after the first real send; revisit the estimate then.
- **Counting starts at `sql/040`.** Calls made before it was applied are not in the table.
- **Not on the production OptiPlex:** `sql/040` is applied on `hail-dev` only, like the rest of
  the Phase B code and `sql/039`.
- **No "send all" button exists,** so the trigger "before the send screen offers one" still
  stands; the budget stop makes it safe to add.

## 192. The send screen needs a sender identity in `.env` (`CC_FROM_NAME`, `CC_FROM_EMAIL`)

**Status:** resolved on `hail-dev` 2026-10-09 (`44a846a`); **not applied to the production box.**
The three `CC_*` sender variables and the five `EMAIL_*` variables are in the `web` service's
`environment:` block of `docker-compose.yml` (non-secrets live there, not in `.env`), read by
`deliver.sender_from_env()` and `render.EmailSettings.from_env()`; both load in the running
container and the rehearsal send used them. The From address worked as a verified sender on the
dev trial account. Making the sender a UI choice is item 194. **Superseded 2026-10-14:** these
values are now in the database (`settings`, `email_images`) and edited on the admin page; the
environment variables and `sender_from_env()` / `from_env()` are gone (item 203 piece 1, decision log
2026-10-14). Original finding below.

(found 2026-10-09)

`deliver_email` takes `sender` = `{from_name, from_email, reply_to}` and passes it to
`campaign_fields`. Nothing reads it from configuration yet, and the From address must be a
verified sender in the Constant Contact account (item 183). Neither variable is in `.env` on
`hail-dev` or on the production box.

**When:** when the send screen is built (piece 4, the dev-trial rehearsal needs it first).

## 194. The sender identity is hard-coded in `docker-compose.yml`; a user should be able to choose it in the UI

**Status:** open, **partly done 2026-10-14**: the sender (`from_name`, `from_email`, `reply_to`) and the
`EMAIL_*` values are no longer in `docker-compose.yml`; they are in `settings`, edited by an admin on the
admin page with changes in `settings_history` (item 203 piece 1). Still open: a **choice** of sender per
user or per send, and recording the sender with the send. Original text below.

Item 192 put `CC_FROM_NAME`, `CC_FROM_EMAIL` and `CC_REPLY_TO` (and the `EMAIL_*` asset URLs and
contact address) in the `web` service's `environment:` block, which is where the repo keeps
non-secrets. That is fine for the rehearsal and the pilot, but one fixed From address is not the
long-term shape: a user who wants a campaign to go out from their own address should be able to
pick it from the UI. Probably a drop-down on the send screen filled from the `users` table (a
sender name, From and reply-to address per user, or a list of allowed senders an admin
maintains). `deliver_email` already takes `sender` as an argument, so the engine does not
change; only where the dict comes from does.

**Constraints to settle when it is built:**
- Constant Contact only sends from a **verified** sender address on the account (item 183), so a
  user's address cannot be offered until it is verified there. An admin-maintained list of
  verified senders is safer than every user's email.
- The chosen sender must be recorded with the send (today `sent_emails` stores the rendered
  subject and HTML but not the From address), because `sent_emails` is the record of what was
  sent and a from-address that lives only in a form field is lost.
- Changes to the list should go through `settings_history` or similar, like the other settings.

**When:** before more than one person sends, or when someone other than the developer asks to send
from their own address. Until then `sender_from_env()` in `hailsys/email/deliver.py` is the source.

**Corrected 2026-10-28 (sweep):** `sender_from_env()` no longer exists. The sender comes from `settings`
(item 203 piece 1, see the status line) and is passed to `deliver_email(..., sender=...)`. `sent_emails` still has no
From column, so the second constraint above still stands.

## 193. Phase B was keyed in with slips that would have failed on the first send

**Status:** resolved 2026-10-09 (caught before commit by diffing against the verified copy and
running the tests)

`hailsys/email/deliver.py` as first keyed in had: `cc_activity_ide` in `_ID_COLUMNS` (every
activity-id save would fail the assert); `_mark` ending in a bare `conn.execute` with no
commit; `found["permissoin"]` (KeyError); two dropped lines in `_put_contact_on_list` (no
`add_to_list` after a 409, no contact id stored after a create); `conn.execute(+_EMAIL_SQL, …)`
(TypeError on every call); outcome `"need_review"` for `"needs_review"` (KeyError in the batch
counter); and `run_send` missing the send-list and `lookup_contacts` block (NameError). The
`in_cap` edit in `sendlist.py` was also not yet in. All fixed; 79 tests pass.

**Lesson:** the test suite finds these, and the diff against the scratchpad copy found them
first. Key in, `py_compile`, run the suites, before anything is committed.

## 195. A mutation check committed two false rows to `cc_sync_runs` on `hail-dev`

**Status:** resolved 2026-10-09 (rows removed by the developer through the loader; table and guard
verified afterwards)

While proving the `/send` preview's "writes nothing" test, Claude mutated a throwaway copy so the
preview committed an `INSERT INTO cc_sync_runs`, and ran it with the copy mounted over the real
`web` container. The container's database is the real `hail-dev` one, so the test's requests
committed **runs 459 and 460**: `status = ok`, `fetched = 0`, `watermark` NULL,
`triggered_by` the system user, 2026-10-09 19:12:49 UTC. The test did catch the mutation.

**Effect while they existed:** the Admin Constant Contact page would have shown run 460 as the
last good sync, and the send gate (an `ok` sync within 15 minutes) would have been satisfied for
15 minutes by a sync that never ran. The next real sync's watermark would have moved 6 minutes
later, which the 1-day overlap in `unsubs.OVERLAP` absorbs. No send was made in that window.

**Removed** by a single transaction as the loader's superuser: disable `trg_cc_sync_runs_guard`,
delete exactly run ids 459 and 460 (only if they matched the false-row signature), re-enable the
trigger, and abort unless 9 rows remained. Verified after: 9 rows, latest `ok` run is 418 (the
real rehearsal sync), trigger enabled (`O`), and a superuser `DELETE` of run 418 is still refused.
This was an exception to the table's "never deleted" rule, made for rows that were never a real
sync; it is recorded here and not as a precedent.

**Lesson:** a mutation check whose mutation *writes* must run inside a transaction that is rolled
back, or against a scratch database, never against `hail-dev` through the app's own connection.
`cc_sync_runs`, `sent_emails`, `send_log` and `email_templates` are append-only, so a mistake there
cannot be undone with a normal `DELETE`.

**When:** none, resolved. Revisit if a test harness for the web app gets its own database.

## 196. A send that fails before it queues anything leaves no trace except a log line

**Status:** resolved 2026-11-02

`sendjobs._run` runs `deliver.run_send` in a background thread and catches any exception, logging
`event=send_job_failed`. If the failure comes before `queue_batch` commits (the unsubscribe sync
raising, a refusal for a stale sync, a recipient lookup failing), no `sent_emails` row exists, so
the history pages (`/send/batches`, `/send/batch/<id>`) have nothing to show. The sync case is
softened by showing the latest `cc_sync_runs` row on the history page; any other early failure is
visible only in the `web` container log. A person who clicks Send now and sees an empty history has
no way to tell "nothing was eligible" from "it failed".

**Fix when needed:** a small `send_runs` table written by the thread (started, finished, status,
fixed error text, batch id once it exists), like `cc_sync_runs`, and shown on the history page.

**When:** before anyone other than the developer sends from the UI, or the first time a send
fails silently in practice, whichever is first.

**2026-10-28 (sweep):** item 200 (a failed unsubscribe sync on a resume leaves only a log line) was merged into this
item: the same gap for the resume job. A `send_runs` table should cover both jobs. Still no such table.

**Resolved 2026-11-02.** `send_runs` (`sql/065`): one row per send or resume job, inserted `running` and closed once as
`complete`, `nothing_to_send`, `busy`, `failed` (the exception's class name, never its message) or `abandoned`, under a
guard trigger like `drip_step_runs`'. `sendjobs._run` and `_run_resume` write it on the connection that holds the lock;
a `busy` job writes its row already closed. `/send/batches` shows the last 10 jobs above the batches. Item 200's case, a
failed sync on a resume, is a `failed` resume row. Tests: 11 in `test_send_jobs.py` (the writers on a rolled-back
connection; the job tests replace them, since `send_runs` rows cannot be deleted), 3 in `test_send_screen.py`.

## 197. A mutation check let a GET reach the real bounce check and write `cc_status_runs` on `hail-dev`

**Status:** resolved 2026-10-10 (test fixed; the row was kept by decision)

While mutation-testing the new `/send/check` route (piece 6), Claude changed the route to accept
GET. `test_the_check_is_post_only` sent `GET /send/check` without stubbing
`statuses.run_check`, so under the mutation the request ran a real bounce check on `hail-dev`:
**`cc_status_runs` run 86**, `ok`, checked 2, bounced 0, `triggered_by` 2, 2026-10-09 23:31 UTC,
and two read-only GETs to Constant Contact. Nothing else changed: `send_log` rows 584 and 883
still `sent`, no `hard_bounce` rows in `dnc_list`, other row counts the same. The test did catch
the mutation. It is the same class as item 195: Claude checked the route tests for unstubbed
writers beforehand and wrongly judged them all stubbed.

**Row 86 is kept.** Unlike the false rows of item 195 it is a true record of a check that ran and
found nothing, and deleting from an append-only log needs the guard trigger disabled. It was not
a human click; this entry is the explanation.

**Fixed:** `test_the_check_is_post_only` now patches `statuses.run_check` and asserts it is not
called, so a wrongly allowed GET cannot reach the real check. Claude now lists every route and
function a mutation can reach, and confirms each is stubbed, before running it.

**When:** none, resolved. Revisit with item 195: if the web tests get their own database, both
stop being possible.

## 198. A nonexistent mailbox bounced as code X, so it was not suppressed

**Status:** open (found 2026-10-12)

Bounce rehearsal, email 1808 (item 180): Constant Contact reported `bounce_code` X (not B or S)
about 7 minutes after the send to `rbi-bounce-test-7f3k9q@gmail.com`, a made-up Gmail address.
`statuses.py` writes `hard_bounce` to `dnc_list` only for B and S, so X left `send_log` `bounced`
and `dnc_list` untouched (0 rows). One data point: it is not known whether X is how Gmail's
rejection is always reported, or what other providers return.

**What the send list does with a bounced row** (read in `hailsys/queries/sendlist.py`, 2026-10-12):
`send_status <> 'failed'` counts as sent, so `bounced` blocks that same *match* for good
(`already_emailed`) and blocks that *realtor* for the 14-day cap (`within_cap`). Nothing else.
After 14 days a new match for the same address (a new storm, or another of the agent's listings)
is eligible again, and gets emailed and bounces again. The immediate pre-send `dnc_list` check in
the engine is also `dnc_list` only (not re-read this session).

**When:** accepted for now (developer decision, 2026-10-12): not enough data to design a rule.
Revisit after the first real send, once the bounce check has run on it. Look at which codes come
back, and whether any bounced address is eligible for a second email. Settle it before a second
send goes out.

## 199. A queued email past the resume window has no way out

**Status:** resolved (residuals) 2026-10-13 (`2f6f371`). Residual: an `in_progress` email is never discarded (the known limit below, with its own **When**). Status reworded 2026-10-28 (sweep); it read "built and rehearsed 2026-10-13 …; the `in_progress` limit below is open"

`deliver.check_resumable` refuses a batch whose oldest queued email is more than 7 days old.
Queued `send_log` rows count as emailed in `sendlist` (`send_status <> 'failed'`), so those
matches are blocked from every new send, and the realtor stays inside the 14-day cap until the
rows age out. Nothing on the history page turns them into `failed`. A discard action would do
what `deliver._fail` does for a refused email: mark the remaining `queued` rows `failed` with a
reason, which makes the matches eligible again.

**When:** before the first real send, or the first time a send is left partly queued, whichever
comes first. A person would click it, never a timer, and it needs its own guard, test and
admin-only route.

**Built 2026-10-13.** `deliver.discard_queued` / `count_untouched`, `sendjobs.discard_queued`
(takes the global `send:run` lock, so it can't overlap a send or resume) and
`POST /send/batch/<id>/discard` (admin only, CSRF, a required confirm box, and an `expected`
count that must still match). The button sits on the batch page under the resume form.
- **Allowed at any time, not only past the 7-day window.** It only touches emails that are
  provably untouched, so a window adds a rule and no safety.
- **Provably untouched** means state `queued` with no `cc_list_id`, `cc_campaign_id`,
  `cc_activity_id`, `scheduled_at`, `list_deleted_at` or `error_detail`. One statement marks
  both `sent_emails.error_detail` and the `send_log` rows `failed` ("Discarded by user N on
  DATE"), so the matches are eligible for a new send.
- 31 tests; 16 mutations run, 14 caught. The two that can't be: dropping the `scheduled_at` /
  `list_deleted_at` conditions (the `sql/037` CHECK constraints already require an activity id
  and a list id first) and dropping the explicit unlock (closing the connection frees the lock).

**Rehearsed 2026-10-13 on dev.** `sql/dev_rehearsal_seed_5.sql` (+t6, +t7, TEST-REHEARSAL-7/8) and
`rehearse_send.py --send 0` queued batch `6d7912e1-...` (2 emails, nothing scheduled: one
Constant Contact read for the sync and contact lookups, no writes there). After a `web` restart,
the discard form showed on the batch page; ticking the box and clicking Discard set both
`send_log` rows and both `sent_emails.error_detail` to "Discarded by user 2 on 2026-10-13" in
one update, status `failed`, no Constant Contact id touched, and the send preview listed both
realtors as eligible again. The refusal paths (stale count, send running) are covered by tests
only, not clicked.

**Zone send rehearsed 2026-10-28 on dev** (Phase 5c step 4 piece 6): `sql/dev_rehearsal_seed_zone.sql` (+t8, +t9, `TEST-ZONE-REHEARSAL-1` and `-2`, inside the 2026-10-12 One source zone; dev only, never on production). Batch `b43eb251`, `sent_emails` 47505 and 47506, both sent. The rows are permanent on `hail-dev`. Decision log 2026-10-28.

**Known limit, open:** an `in_progress` email (a list or campaign exists, the schedule call
unknown) is never discarded. Marking it `failed` could make its matches eligible again and
email the agent twice. Past the window the resume refuses it too, so it stays stuck until
someone checks Constant Contact by hand. **When:** the first time a real send leaves one stuck;
the fix would be a look at the campaign's status in Constant Contact before deciding.

## 200. A failed unsubscribe sync on a resume leaves only a log line

**Status:** merged into 196 (2026-10-28, parking-lot sweep)

`sendjobs._run_resume` runs `deliver.run_resume`, which syncs unsubscribes before it sends
anything and raises if the sync fails. Nothing has been sent in that case, which is the safe
outcome. But the only trace is the log line `event=resume_job_failed` and a `failed` row in
`cc_sync_runs`; the batch page still shows the emails queued and says nothing. A person who
clicked Resume sees "Resume started", and then nothing happens. The same class as item 196
(a send that fails before it queues anything).

**When:** with item 196, when the history page gets a way to show a job that failed before
it started. Until then the person has to look at the log.

**Merged into item 196, 2026-10-28 (sweep).** The same gap (a background job that fails before it writes anything
leaves only a log line), and its **When** was already "with item 196".

## 201. Web UI cosmetic pass: make each page more user-friendly and better looking

**Status:** resolved 2026-11-09 (developer): the page-by-page pass is done (filed 2026-10-13, by developer request)

The developer will go through the pages one at a time and list what to change. No page has been
reviewed yet, so there is no list. Related small items already filed: 108 (match-page column
widths), 109 (the match page on a phone), 112 (the territory layout on tablets), 113 (CSS
leftovers) and 156 (four light-mode colour pairs below WCAG AA).

**When:** after the send-screen work of the 2026-10-13 discussion (template list, template
builder, drip campaigns) has settled, so a page that is about to change is not polished twice.

**Update 2026-10-28 (sweep).** The redesign is planned (developer, 2026-10-28), and these items now wait on it: 108
(match-page column widths), 112 (territory on tablets), 113 (CSS leftovers), 140 (mark stale listings on the match
page) and 156 (light-mode contrast). Of the three pieces named in the **When**, the template list (item 202) and the
template builder (item 203) are done and the drip campaigns (item 204) are parked, so the trigger has mostly come.

**Update 2026-11-03 (the page-by-page pass starts).** The developer is going through the pages in order: Storm Days,
Admin, Territory, Address Search (fine for now), Activity and Exports (to be merged into one page), Send. Campaigns,
Exports and Send get more work once they are in real use. This pass is a new round of the item and will not close it.
Each page's agreed changes are listed here as they are agreed.

- **Storm Days (agreed and built 2026-11-03, `f262f18`):** Constant Contact, Ingest and Radar as three equal solid tiles in one row
  (green OK, red stale or disconnected, grey for radar not yet run). Directly under them, a RentCast usage bar in the same
  style: green up to 75% of the monthly quota, yellow above 75% up to 90%, red above 90% (and "N over" past 100%). The cut-offs
  are fixed in code, not admin settings, because they change how the bar looks, not what the system allows. The same bar
  replaces the grey usage line on Confirm pull and Pull from zones. The ingest and radar detail expanders sit on one line
  under the bar. Also: a one-line explanation of the table, a hint saying what "Actionable Only" means, and Download CSV as a
  button. The activity feed stays at the top (developer). The admin page's Constant Contact bar stays a full-width bar.
- **Admin (agreed and built 2026-11-03):** six tabs (Users, Settings, Hail zones, Email, Do-not-contact, History),
  built by `admin.js` from the page's sections; without the script the sections stack as before. The open tab is
  remembered for the browser tab, so a save comes back to it; a `#fragment` or a re-rendered page (a hail-zone trial, a
  refused Add user form) opens its own tab. Each tab has a one-line explanation; Settings is one form in three boxes (Map
  and matching, RentCast, Email limits) with help text on zip radius and listing freshness; Sessions moved into Users;
  boxes in a row share one height, except on Hail zones. Deactivate and "Sign out all users" (now red) ask before they
  submit. The do-not-contact choice is headed "Reason for removal", with the radio buttons beside their text.
- **Territory (agreed and built 2026-11-03):** report circles and dots coloured by storm (one local date and report
  type), the ten newest storms in ten fixed colours and older ones grey, with a "Storms on the map" legend under the map;
  a legend click fades the other storms. The colour had been the report source, with no legend; the source is now in each
  dot's tooltip. Also the Storm Days intro, Actionable Only note and Download CSV button, "City"/"Zip code" in Group By,
  and a plain empty-state message.
- **Activity and Exports (agreed and built 2026-11-03):** one nav entry, "Activity & Exports", and a two-tab bar on
  both pages; they stay two routes (`/activity`, `/exports`), so links and bookmarks still work. Exports: the two
  downloads as side-by-side boxes with buttons, "Do-not-contact addresses: Leave out / Include, marked", "Press Apply to
  count" (not "pull", which means a paid RentCast call), the snapshot note as a warning box, and the realtor button
  greyed for viewers (item 292). Activity: a button for Download CSV, and no "Back to storm days".
- **Match page (agreed and built 2026-11-04):** an intro line; the send list's "won't be emailed" listings tagged and dimmed,
  never hidden (item 140); widths by column class (item 108); the address pinned on a narrow screen (item 109); clearer column
  names ("Largest hail" on a HAIL page, "Largest reported" otherwise); the listing count beside each agent; Download CSV
  as a button at the top; for admins, "Send to these realtors" (opens Send with the day previewed); "zips" (item 297).
- **Send (agreed and built 2026-11-03):** opens on hail zones (`mode=reports` for the report page; developer's edit to
  `send.py`), with the mode as a two-way toggle. Both pages are six numbered steps that are always on the page (what
  the email is about, storm days, template, preview, who would get it, review), a step that cannot be used yet greyed
  with its reason; the greyed review step has no form, so it cannot be submitted. An empty storm-day list explains the
  age limit and what to do; the left-out table has a "What to do" column; Preview jumps to the results; the report
  template list is four columns. The on-screen previews drop Constant Contact's `[[trackingImage]]` tag (the email
  keeps it). Both Review pages: an explanation, the details in one box, the send button as the main button, and "Back
  to the preview". The zone page now carries the follow-up reminder and the call count (item 293).

**Resolved 2026-11-09 (developer).** The 2026-11-03/04 pass covered Storm Days, Admin, Territory, Activity and Exports,
Send and the match page; Address Search was judged fine as it is. The items that waited on it (108, 112, 113, 140, 156)
were all resolved 2026-11-04. The note that Campaigns, Exports and Send get more work once they are in real use is not
carried forward as an open item: a change found then is filed as its own item.

## 202. Template list, and a template choice on the send page

**Status:** resolved 2026-10-29 (built 2026-10-13, `c831d2d`, `4c53973`; browser check passed 2026-10-29)

Today there is one template: `hail_alert`, the file in `hailsys/email/templates/`.
`queue_batch` always calls `templatestore.ensure_current`, and the send page shows that one
sample, which is clunky once there are several. Wanted:
- **A list of rows:** name, description, subject, report type, version, created by and date,
  last used, and how many sends used it; 10 to a page, with next and previous.
- **A template choice** on the send form, carried through `run_send`, `queue_batch` and the
  engine as a `template_id` (today the engine has no such argument).
- **A `description` column** on `email_templates`. The guard of `sql/030` freezes every other
  column, so the migration replaces the guard to leave `description` editable the way
  `is_active` is.

**When:** before the first real send. (Was "first of the 202 to 204 group"; 203 and 204 are built.)

**Built 2026-10-13.**
- **Migration `sql/041`:** `email_templates.description` (300 characters at most). It can be
  edited **only until the template has been used in an email**; the guard of `sql/030` was
  replaced to refuse a change once a `sent_emails` row refers to the template (a queued, sent or
  discarded email counts as use). The built-in's description was set in the migration. A new
  version copies its predecessor's description. `sql/guard_test.sql` passes 29 of 29.
- **The engine takes a template.** `templatestore.load` gives the built-in from its files (no
  row is written by a preview; `ensure_current` still saves it when a send is queued) and any
  other name from its active row. `template_name` flows from the send form through
  `start_send`, `run_send` and `queue_batch`; an unknown or retired name is refused before
  anything is written.
- **The list is on the send page,** in the same form as the storm days, so one Preview picks
  both: a radio per template, with name, description, rendered subject, version, creator and
  date, last used and sends; 10 to a page (`templatelist.PAGE_SIZE`, a constant, not a setting).
  Previous and Next are submit buttons in the form, so the ticked days and the choice survive a
  page change; the choice is also carried in a hidden field for when it is on another page. A
  radio click wins over the carried value. Each row expands to its own sample, rendered with the
  first realtor on the list or, before a preview, stand-in storm data. An unknown name falls back
  to the built-in with a message; a fresh database still offers the built-in. The built-in is
  flagged when its files differ from its saved version.
- **The description editor:** a text box and Save on each row of a template nobody has used, in
  a separate POST form (a GET form cannot hold it), admin only. The chosen template, the days and
  the page survive the save.
- **The choice goes through review, confirm and start** (a hidden field; confirm shows the name
  and description), and a refused form sends the choice back to the page.
- **Tests:** 64 new (2 on the description copy, 5 on `load`, 7 on `set_description`, 4 on
  `queue_batch`, 1 on `run_send`, 10 on the list query, 9 on the description route, 26 on the
  send page and its form); 46 mutations run on the new code, 45 caught, and the 1 left is an equivalent mutant (the
  route's own `commit()`, which leaving the `with` block already does). Gaps the first runs found
  in my own tests were closed, not accepted.

**Not built (as agreed):** a "show retired" toggle (later); a version guard (a template changing
between the preview and the start), which waits for item 203, since nothing can create a new
version from the UI before then.

**Checked 2026-10-29.** The browser check has not been done yet (developer). Still pending.

**Resolved 2026-10-29: browser check passed (developer).** On `/send`, report mode, as admin: the list showed the
report templates only (not `hail_alert_zone`) with their details; each row's sample opened; a new template chosen with
2026-09-19 carried through preview to the confirm page, which named it and its description (stopped there, nothing
started); the unused template's description editor saved and kept the ticked day and the choice. Previous/Next not
exercised (it needs 11 or more templates; the tests cover it). To have an eligible day, `match_max_age_days` was set to
45 and back to 30 (`settings_history`, 21:15 and 21:21 UTC) and `sql/dev_rehearsal_seed_2.sql` refreshed the `+t3`
test listing; none of the 2026-09-19 real matches passed the freshness rule, so no real realtor was listed. No sends
and no test sends. The check left template 31033 `202_Check` active (retire it in `/templates` if it should not be
offered).


## 203. A template builder in the web UI, and email images managed from the UI

**Status:** resolved (residuals) 2026-10-16 (`7bb85d1`, the last of pieces 1 to 6). Residuals: items 217, 220 and 225, each filed. Status reworded 2026-10-28 (sweep); it began "open. **Piece 1 done 2026-10-14** …" and listed every piece; that history is kept in the decision log entries of 2026-10-14 to 2026-10-16.

Staff should be able to create a template in the UI, with an image that is already in Constant
Contact, bold, italic and coloured text, and the other parts of the current template.
**Decided 2026-10-13: a block builder.** A template is an ordered list of blocks that the system
renders into the same email-safe table HTML as today; a person never writes markup. Rejected:
a free-HTML rich-text editor (its output breaks in Outlook and Gmail, loses the conditionals in
`hail_alert.html`, and invites template injection) and Constant Contact's own editor (it will
not return the HTML, and `sent_emails` must hold the exact HTML, item 180).
- **Blocks for v1:** image, heading, text paragraph, button, divider, the storm data panel and
  the listings table (both system-rendered), badges, and the footer.
- **Rich text inside a paragraph:** bold, italic, a colour from a palette and links, converted
  server-side to inline-styled spans from an allow-list; anything else is stripped.
- **Locked blocks:** the advertisement notice and the contact line cannot be removed (item
  120). Constant Contact adds the unsubscribe and the postal address.
- **Versions:** editing saves a new version that supersedes the old one, as `email_templates`
  already requires. The sandboxed renderer and its fixed variable list (`ALLOWED_VARS`) stay
  the authority; the builder generates the template, so no one writes template syntax.
- **Images:** a named-image table (`email_images`: unique name, https URL, alt text, who and
  when, retired not deleted; free-hosting domains refused as the renderer already does) with an
  "Email images" section on the admin page. No Constant Contact calls; a picker that lists the
  Constant Contact library can come later on an explicit button, since each call counts against
  item 191's budget. The same admin section takes the other values that are environment
  variables today (`EMAIL_*`: the logo, the badges, the contact email, the schedule URL).
- **A "send me a test" button** using Constant Contact's test-send endpoint (the spike found it
  answers 204 and does not move the trial counter).
- **Out of v1:** drag and drop, free layout, styling beyond the palette, image upload.
- **Audience:** admin only.
- **Pieces, in order:** (1) `email_images` and its admin section; (2) the block model and
  renderer, seeded with the current template; (3) storage and versioning; (4) the editor form
  and preview; (5) the rich-text sanitizer (the security-sensitive part: many XSS tests);
  (6) the test send.
- **Changed 2026-10-15:** the core of piece 5 (the inline markup converter and its allow-list) moved
  into piece 2, because the current template needs inline formatting (bold navy, a styled link) for
  the block-built version to render identically. Piece 5 is now the editor's side of it (formatting
  help, error display; done 2026-10-16). The palette has seven colours (`slate` was added: the "since 1992" line and
  the secondary link use it).
- **Known limit:** email-client rendering cannot be tested here beyond sending test messages;
  the constrained blocks are what keep it safe.

Related: 120 (the footer), 194 (the sender identity, same idea), item 16's merge-field
vocabulary (`ALLOWED_VARS` is it).

**When:** after 202. Piece (1) can start at once, since it is standalone.

## 204. Drip campaigns: an initial email, then follow-ups

**Status:** resolved 2026-11-03 (all seven pieces; Level 2 not built, see below)
2026-10-16**, Level 1. **Piece 1 (the RentCast probe) done 2026-10-16**; the check method changed
as a result (below). **Pieces 2 and 3 done 2026-10-16** (`sql/045`, `sql/046`, the by-id client, the check log writer, the quota sum, the cheaper-method choice). **Piece 4 done 2026-10-19** (`hailsys/queries/dripfollowup.py`, `queue_batch(send_list=...)`). **Piece 5 done 2026-10-19** (`sql/047`, `hailsys/rentcast/dripstep.py`, `hailsys/email/dripstep.py`, `sendjobs.start_drip_step`). **Piece 6 done 2026-10-20** (commits `313df2e` to `8021288`; `/campaigns`, the follow-up part of the `/send` confirm page, the due banner). Piece 7 (these docs and a dev rehearsal) is next. **No campaign has been run yet**: nothing in `sent_emails` came from one.

**The ask:** an initial email about a storm, then N follow-ups with a chosen number of days
between each (1 to 2, 2 to 3, 3 to 4). Each follow-up must re-check, with RentCast, that the
listing is still active, so a sold property's agent is not emailed. The developer expects the
RentCast call count to stay flat or fall over a campaign.

**Decided 2026-10-13: Level 1 first, and it must be truly one click.**
- **Level 1.** A campaign stores its steps, gaps and a template per step, and its recipients
  are fixed at step 1 (so there is no allow-list to type). When a step is due, a banner says so
  ("Follow-up 2 is due for up to N recipients"); one button runs the whole step in a background
  job: a fresh RentCast check, the unsubscribe sync, the send list, queue, send, within item
  191's call budget. **Level 1 keeps both `CLAUDE.md` rules intact** (nothing sends
  automatically; no automatic RentCast call), because a person's click starts every step.
- **Level 2** (a daily job runs due steps itself) only on need. It would supersede two
  non-negotiable rules in `CLAUDE.md` by a written decision, behind a settings switch
  (`auto_followups`, default off), with a global kill switch, a per-campaign pause, a step and
  volume cap, failure-closed behaviour (no fresh RentCast check means no send) and an automatic
  resume across days. **Not before items 189 and 129**: repeat mail to an unvetted list, or to
  someone who unsubscribed in the possibly missing nine months, is worse than one mail.

**Each step re-checks before sending:** the unsubscribe sync and the DNC list, that the listing
was seen within the freshness window (the existing `stale_listing` rule), no bounce, and the call
budget. The 14-day cap has to apply between campaigns, not within one.

**Open questions:**
- **RentCast.** A pull is per zip, so a shrinking recipient list does not shrink the cost
  proportionally. Whether RentCast offers a cheaper lookup per listing is not checked; read its
  documentation and `hailsys/rentcast/client.py` before promising "flat or falling".
- **The new chain.** The click must run pull, then send, as one background job; pulls and sends
  are separate jobs today.
- **Volume.** About 10 calls per email: 440 recipients across 3 steps is about 13,200 calls, more
  than one day, so a step can span two days. In Level 1 the person resumes on the second day.
- **Data model.** Something like `drip_campaigns` plus steps linked to each step's `batch_id`.

**Plan, 2026-10-16 (Level 1).**

*Found while planning.* RentCast documents a lookup by id, `GET /v1/listings/sale/{id}`, returning
`status`, `lastSeenDate` and `removedDate`; the id is the one stored as `rentcast_id`. Its page says
nothing about billing, so one call per request is assumed. A zip pull costs one call per zip per 500
listings however short the recipient list; a by-id check costs one call per listing, so it is cheaper
only while the recipients are few. `send_log` has no unique key on `match_id` (the "already emailed"
rule is in `sendlist.py`), so a second send for a match is allowed by the schema and a follow-up needs
its own list builder, with the 14-day cap exempting the campaign's own earlier steps. RentCast usage
is summed from `api_call_log`, which needs a `pull_id` and a zip, and the pull estimate reads the same
table, so by-id checks logged there would make a zip look recently pulled.

*Decided with the developer 2026-10-16.*
- **The check (changed 2026-10-16, after the probe):** the cheaper of two methods, chosen by the system
  and shown with both costs before the click. *By id* (one call per distinct listing) when the listings
  to check are fewer than the zips involved; otherwise a *zip pull* (status Active, today's code, logged
  to `api_pulls` and `api_call_log` with no storm date, so the one-running-pull-per-storm index does not
  apply; no matching is run). A listing counts as active only if RentCast says Active with no
  `removedDate` and `lastSeenDate` is inside the freshness window (a zip pull: it came back in the
  Active results); a failed, unreadable or 404 check, or a failed zip, excludes the listing (nothing is
  sent on a guess); a RentCast auth failure ends the job before any send. *(The first decision was by id
  only; see the probe results.)*
- **Its log:** a separate append-only table, `drip_listing_checks`, for by-id calls only; the quota sums
  it with `api_call_log`.
- **Tables (`sql/045` adds the two settings; `sql/046` the tables):** `drip_campaigns` (only `status` changes: active, paused, cancelled,
  complete), `drip_steps` (frozen after creation except `batch_id`, set once), `drip_recipients`
  (the step-1 list, never grows; `stopped_at` and a reason: unsubscribed, bounced, no_active_listings,
  manual, replied), `drip_listing_checks`, and `drip_step_pulls` (the zip pulls a step spent calls on). A campaign's matches are the `send_log` rows of its
  step-1 batch. Guard tests in `sql/guard_test.sql`.
- **Limits are admin settings**, in `settings` with changes in `settings_history`, bounds in the
  database as for the radii: most follow-ups per campaign (default 3, 0 to 10; 0 turns campaigns off)
  and longest gap in days (default 7, 1 to 30). A change affects campaigns started afterwards.
- **Starting:** an optional "Make this a campaign" part on the existing `/send` confirm screen: number
  of follow-ups, a gap and a template for each. Step 1 sends as today.
- **A step is due** on the previous step's last send date (Denver) plus the gap, and never expires; the
  screen says how late it is. A banner on `/send` is display only. The step screen shows, with no
  RentCast call on page load, the listings to be checked (about that many calls), the quota (warn and
  allow), the expected emails and the Constant Contact budget; one button, "Check listings and send",
  runs the chain under `sendjobs`' lock: check, unsubscribe sync, follow-up list, contacts lookup,
  `queue_batch`, `deliver`, setting `drip_steps.batch_id` in the queue's transaction. A job that dies
  before the queue can be re-run (the calls are logged); after it, the existing Resume takes over.
- **Replies are invisible to the system** (they go to `settings.reply_to`, forwarded to Gmail).
  Level 1: a per-recipient "Stop for this recipient" on the campaign page, and a paste box that stops
  many addresses at once. Stopping follow-ups does not add anyone to `dnc_list`. Reading a mailbox is
  item 226.
- **Rules kept:** every step starts with a click; RentCast calls happen only in that click's job and
  are logged; the suppression checks are the existing ones; the 14-day cap applies between campaigns.

*Pieces.* (1) a read-only probe of the by-id endpoint, three calls (done); (2) `sql/045`, `sql/046` and guards (done);
(3) `get_sale_listing`, the check log, the quota sum and the cheaper-method choice (done); (4) the follow-up
list builder (done); (5) the chained job (done); (6) screens (done); (7) docs and a dev rehearsal.

*Piece 4 decisions, 2026-10-19* (developer: all as recommended).
- **Cap:** applies only to emails outside this campaign (another send or campaign inside the cap window
  holds the recipient back from that step; the campaign's own steps do not count). The step has an override
  like `/send`, off by default. A held-back recipient misses that step and stays in the campaign.
- **Storm age:** `match_max_age_days` is not applied to follow-ups; the listing rules guard the content.
- **Stopping:** the job, not the builder, writes the stop. `bounced` and `unsubscribed` for those recipients;
  `no_active_listings` only when every listing is definitely dead (inactive or not found) and none is
  unconfirmed or held back. A check error only skips the recipient for that step.
- **Dead listings:** a listing found inactive or not found in an earlier step is not checked again and stays
  out (fewer calls).
- **Agent changed (item 227):** the listing is dropped; see that item.
- **A zip pull cannot be judged by `list_last_seen`.** That column is RentCast's `lastSeenDate`, not our pull
  time: against our first-pull times it trails by up to 65 hours (99% within 38) across 26,289 listings, so
  no window separates a sold listing (absent from the pull, row unchanged) from a live one at a 1 to 3 day
  gap. Instead the job (piece 5) writes one `drip_listing_checks` row per listing after a zip pull:
  returned listings are classified by `dripcheck.classify` (0 calls, the pull's calls are in
  `api_call_log`), and listings the pull did not return are outcome `not_found`, 0 calls, detail "not returned
  by the zip pull". The builder reads only that table, so both methods feed one rule set. The job must
  also refuse to send if the pull was incomplete (a zip that failed would make its listings look absent).

*Piece 5 as built, 2026-10-19* (developer: all as recommended).
- **`drip_step_runs` (`sql/047`).** One row per attempt to run a step: inserted `running`, updated once to
  `complete`, `nothing_to_send`, `failed` or `abandoned`, with the method, calls, emails and a reason of 300
  characters at most that never holds response text. The database allows a run only on an active campaign
  and an unsent step, one `running` row per step, and sets both timestamps. A finished row never changes.
- **`run_step` order** (`hailsys/email/dripstep.py`): pre-flight (campaign active, next unsent step,
  template active, RentCast key set; nothing spent or written), unsubscribe sync, run row, re-check, rebuild
  the list, then one transaction (`queue_batch(send_list=...)`, step marked sent, stops written, campaign
  `complete` on the last step), close the run row, deliver. The run row is closed before delivery, so a
  crash during delivery leaves nothing `running`; Resume takes over. The sync is run again before queueing
  if the re-check took more than 10 minutes (`queue_batch` refuses a sync older than 15).
- **Re-check** (`hailsys/rentcast/dripstep.py`): a definite answer under 24 hours old is reused; ten failed
  by-id lookups in a row end the step (a fixed limit, not a setting); an auth or malformed-request failure
  ends it at once; a failed zip in a pull marks only its own listings `error` and the step goes on. A
  listing with no zip on file can only be checked by id, so it forces that method.
- **Nobody left to email:** nothing is queued, the stops are written, the run ends `nothing_to_send`, and
  the campaign is left for a person to cancel.
- **`sendjobs.start_drip_step`** takes the same `send:run` lock as sends and resumes, so a step and a send
  never overlap; the pre-flight runs before the thread starts so the route can explain a refusal.
- **Known limits.** A failed unsubscribe sync now closes the run row `failed` ("the unsubscribe sync failed
  (ExceptionName)") before re-raising (piece 6.1; it used to leave no record). A zip pull asks for Active
  listings only, so a listing that went inactive is not returned and is recorded `not_found`, not
  `inactive`; both are excluded, only the logged word differs.

*Piece 6 as built, 2026-10-20* (developer: all six decisions as recommended).
- **Start (D1).** The "Follow-ups (optional)" part of the `/send` confirm page (`dripstart.parse_plan`,
  `hailsys/web/send.py`). The campaign is created inside the step-1 queue transaction
  (`deliver.run_send(campaign=...)`), so a failed send leaves no campaign and a campaign always has a first
  batch. The name is required (1 to 100), prefilled "Storm <date(s)>".
- **Screens** (`hailsys/web/drip.py`, admin only; reads in `hailsys/queries/dripscreen.py`, changes in
  `hailsys/email/dripactions.py`): `/campaigns` (list, next follow-up and how late), `/campaigns/<id>` (steps
  with due dates, run history, recipients, pause / resume / cancel, stop one, paste box),
  `/campaigns/<id>/step/<n>` (the preview and the button), and a banner on `/send` listing due follow-ups.
  Opening any page calls neither RentCast nor Constant Contact.
- **The click (D2, D3).** "Check listings and send" posts the numbers the preview showed (listings to check,
  emails at most) and the start refuses if either changed. The pre-flight refuses while the previous step's
  batch has untouched queued emails (item 231). The run row is written before the sync, so a failed sync is
  on the campaign page.
- **One rule for the method.** `rentcast.dripstep.plan_method` picks by-id or zip pull (a listing with no zip
  forces by-id); the preview and `run_step` both call it, so the screen cannot disagree with the job.
- **Due date.** The Denver date of the latest delivery in the previous step's batch (the first batch for
  follow-up 1) plus `gap_days`. A step with an undelivered predecessor has no due date. It never expires; the
  page says how many days late.
- **Stopping (D5).** Per recipient and by paste box, with a required reason: `replied` or `manual`
  (`stopped_by` is the person). Neither adds anyone to `dnc_list`. A stopped recipient stays stopped; a
  cancelled or complete campaign refuses further stops.
- **Pause / resume / cancel (D4).** Active to paused, paused to active, either to cancelled (final, with a
  confirm). Pausing or cancelling while a step runs makes that step's queue transaction fail on the
  `drip_steps` trigger ("campaign is not active"), which rolls back the whole queue and closes the run
  `failed`. This follows from the trigger and has not been exercised in a test. Cancelling does not touch
  queued emails of earlier steps: resume or discard them from the batch page.
- **Not built.** (1) The cap override from the piece 4 decision: the follow-up screen always applies
  `email_cap_days`. `run_step` accepts `override_cap`; only the box is missing. *When:* add it the first
  time a person needs to reach someone emailed inside the window. (2) No per-send test addresses on a
  follow-up: the recipients are the campaign's list, so a rehearsal uses a campaign made from test addresses.
- **Checks.** 1,447 tests at the end of piece 6; each sub-step mutation-checked (the web layer about 55
  mutations).

*Running a campaign (operator note).*
1. On `/send`, pick the storm days, the template and the addresses as for any send. In "Follow-ups
   (optional)" tick "Make this a campaign", name it, and fill the rows in order (a gap in days and a template
   for each follow-up). The limits are on the admin page (`drip_max_followups`, `drip_max_gap_days`). Send.
2. Resume or discard any queued remainder of that send from its batch page; a follow-up is refused while the
   previous step has untouched queued emails.
3. When a follow-up is due, `/send` shows a banner and `/campaigns` shows it with how late it is. Open the
   step, read the preview (listings to check, RentCast calls, emails at most), set "Send at most" and press
   "Check listings and send". It runs in the background; the campaign page shows the run.
4. When someone replies, stop them on the campaign page (reason `replied`), one at a time or by pasting
   addresses. A reply is not an unsubscribe: it does not add anyone to the do-not-contact list.
5. Pause if you need time; cancel to end it. Nothing is sent without a click.

*Probe results, 2026-10-16* (`scripts/rentcast_by_id_probe.py`, three calls, RentCast dashboard
36 to 38 of 1,000).
- A listing last seen that morning: 200, `status` Active, `removedDate` null, `lastSeenDate` that day
  (our row had 2026-10-09).
- A listing our database still held as Active, last seen 2026-09-16: 200, `status` **Inactive**,
  `removedDate` 2026-09-17. A removed listing is a normal answer, not an error.
- A made-up id: **404**, body `error`, `message`, `status`. The by-id function must keep this distinct
  from "no listing" (the zip client turns a 404 into an empty list).
- Billing: the two 200s moved the dashboard by 1 each and the 404 by 0 (the count may lag; treat "a 404
  is free" as likely, not certain).
- The response has `history`, `listingAgent` and `listingOffice` (item 227); the only header of note was
  a trace id, so no rate-limit or usage headers.
- Our database holds only `Active` listings (26,297), never refreshed by anything but a pull.

*Why the method changed.* By id is one call per listing. Matched listings per storm day (test rows
excluded): 7,317 (84 zips), 3,618 (40), 2,596 (30), 1,975 (20 zips, 1,415 agents), 1,392 (15). A
by-id check of the 1,975 would be about 1,975 calls against a plan of 1,000 a month; re-pulling its 20
zips costs about 20 to 40 (past pulls: 94 zips, 94 calls; 45 zips, 45 calls). By id wins only when
there are fewer listings than zips.

*Not verified.* Whether a 404 is really free; whether a zip pull inside a campaign step finishes in a
useful time for the largest storms; the Constant Contact calls per email (this item says about 10; it decides how many follow-ups fit in a
day); whether any trigger blocks a second `send_log` row for a match (the guard tests in piece 2).

**When:** the dev rehearsal (piece 7) before the first production campaign, using only the developer's
own test addresses (it spends a few real RentCast calls and sends through Constant Contact). Level 2 still
not before 189 and 129.

**Related:** items 189, 191, 203, 226, 227.

**Piece 7, rehearsed 2026-11-03 on `hail-dev`, test addresses only.** Campaign A (7382, on the screens, real RentCast):
step 1 sent to `+t10` and `+t11`; `+t11` stopped as `replied`; follow-up 1 checked `+t10`'s test listing by id, RentCast
answered 404 (`not_found`, logged as 1 call), `+t10` was stopped `no_active_listings`, and the run ended `nothing_to_send`.
Campaign B (7383): step 1 on the screens, then both follow-ups with `scripts/rehearse_drip.py`, which runs the real job
with only RentCast's lookup answered locally (0 calls): each follow-up checked 2 listings `active` and sent 2 emails
through Constant Contact, and the campaign ended `complete`. Seed: `sql/dev_rehearsal_seed_drip.sql` (dev only).
`match_max_age_days` was 45 for the rehearsal and is back to 30. Not seen: the due banner (A's follow-up 2 falls due
2026-11-04). Settled 2026-11-03: a 404 is not billed. RentCast's count rose by exactly the day's 2 pull calls, not 3,
and it lists the probe's and the rehearsal's 404s as its 2 errors. Level 2 (steps run by a daily job) stays unbuilt: it would need a written
decision against two non-negotiable rules, and not before items 189 and 129.

## 226. Read replies from a dedicated Gmail inbox to stop follow-ups

**Status:** open (proposal, filed 2026-10-16; not decided)

Replies to the campaign emails go to `settings.reply_to`, forwarded to a Gmail account. Level 1 of the
drip campaigns (item 204) cannot see them, so a recipient who replies "not interested" is stopped only
by hand (a Stop button and a paste box). The idea: a Gmail account created for production that handles
only this reply-to address, read by the system through the Gmail API, stopping follow-ups to anyone who
writes back.

Parked because it is large: Google OAuth, a new dependency and mailbox permissions. A dedicated account
removes the worry about reading mixed mail. Still to design: out-of-office replies and forwards must
not be treated as a reply that matters; and a reply is not an unsubscribe, so what it should do to
`dnc_list` is a separate decision.

**When:** campaigns are in real use and stopping by hand is a burden, or the production reply-to address
is created (item 96), whichever comes first.

**Related:** items 204, 96, 129.

## 227. A follow-up goes to the original agent even if the listing's agent changed

**Status:** resolved 2026-10-19 (`7f31e6e`; found resolved in the 2026-10-28 sweep)

RentCast's lookup by id returns `listingAgent` and `listingOffice` for the listing as it stands now.
A drip follow-up (item 204) is addressed to the realtor of the step-1 email. If the listing was taken
over by another agent between steps, the follow-up still goes to the first one, who may no longer have
the listing. `listings.realtor_id` is set at the last pull, so a follow-up that re-checks by zip pull
would refresh it and one that checks by id would not. The probe printed the field names only; whether
`listingAgent` carries an email, and how it maps to `realtors`, is not checked.

**Decided 2026-10-16 (developer): drop the listing.** If the listing's current agent is not the address
the step-1 email went to, the listing is left out of that recipient's follow-up; reminding a former
listing agent of a listing they lost is worse than saying nothing. If it was their only listing, they get
no follow-up. Not moved to the new agent.
- **By id:** built in `dripcheck.classify` (piece 4.0). It compares `listingAgent.email` in the answer, trimmed
  and lower-cased, with the recipient's address. Another agent is outcome `inactive` (`rc_status` stays
  `Active`, the detail says why and holds no address); an answer that does not name the agent is `error`
  and the listing is left out.
- **By zip pull:** the pull refreshes `listings.list_agent_email`, so the follow-up list builder (piece 4)
  must compare `list_agent_email_norm` with the recipient's address and drop the listing on a difference
  or a missing address. Not built yet.

**When:** the zip-pull half is done when the list builder (piece 4 of item 204) is. Close this item then.

**Related:** items 204, 55.

**Resolved 2026-10-19, recorded 2026-10-28 (sweep).** The zip-pull half was built another way than planned above:
rather than the list builder comparing `list_agent_email_norm`, the drip step classifies every listing a zip pull
returns with the same `dripcheck.classify(..., agent_email=<the step-1 recipient>)` as a by-id lookup
(`hailsys/rentcast/dripstep.py:176`, `7f31e6e`, item 204 piece 5), so another agent makes the listing `inactive`
and it is dropped on both paths. Tested in `tests/test_drip_check.py` (another agent, case and spaces, an answer that
does not name the agent, the address compared is the one given).


## 228. The RentCast zip client has no unit tests

**Status:** resolved 2026-10-28 (parking-lot sweep; `tests/test_rentcast_zip.py`, uncommitted at the time of writing)

`get_sale_listing` has 20 tests (`tests/test_rentcast_by_id.py`: retries and the cap, 404, auth, unreadable
answers, nothing from a response body in a log). The older zip search in `hailsys/rentcast/client.py`
(paging, retries, the 404-to-empty-list rule, the abort paths that feed `api_call_log`) has none; it was
verified by real pulls. A change to the shared pieces (`_throttle`, the error classes, back-off) is
covered on the by-id side only.

**When:** before the next change to `client.py` that touches the zip search or the shared error classes,
or when item 204's piece 5 makes a zip pull part of a chained job.

**Related:** items 204, 88.

**Resolved 2026-10-28 (sweep).** The trigger had passed: item 204's piece 5 made a zip pull part of the drip step
(`7f31e6e`, 2026-10-19), and the zip search was still stubbed out in every test that touched it (`test_pull_jobs.py`,
`test_drip_step.py`). `tests/test_rentcast_zip.py` (14 tests, no network, no database, runs on the host too) fakes
`urlopen` like `test_rentcast_by_id.py` and pins: the query (zip, status, a 500 page, offset, `daysOld` only when given,
the key in a header); paging (a short page ends it, a full one asks for the next, an empty page after a full one ends
it); a 404 is an empty zip; 429/500/503/504 and an unreachable host retried with doubling back-off up to `MAX_RETRIES`;
401/403 and 400/405 at once; an unexpected status, an answer that is not a list, and an unreadable answer raise without
a retry; an error on a later page carries the earlier calls; a missing key makes no request. Five mutations of
`client.py` (a 404 raising, a full page ending the paging, earlier calls not counted, `daysOld` always sent, no
doubling back-off), each run from a copy mounted into a throwaway container: all five caught.

**Noticed, not changed:** unlike the by-id lookup, the zip search logs RentCast's error body (`body=%r` on the auth,
validation, retry-exhausted and unexpected-status lines). Nothing secret has been seen in one; the by-id code keeps
bodies out of logs on purpose.

## 229. Nothing tests that the cap override turns the cap off

**Status:** resolved 2026-10-28 (parking-lot sweep; a test in `tests/test_send_queue.py`, uncommitted at the time of writing)

Replacing `cap_days=None if override_cap else cap_days` in `queue_batch` with `cap_days=cap_days` fails
no test. `tests/test_send_queue.py` checks only that the override leaves `already_emailed` in force, and
`tests/test_send_screen.py` only that the argument is passed through. A change that made the override do
nothing would go unnoticed. The test needs a realtor emailed inside the cap window on a different storm,
which is more fixture than the check was worth that day.

**When:** the next change to `queue_batch` or the cap rule, or the item 189 eligibility work.

**Resolved 2026-10-28 (sweep).** The trigger had passed: `224fd5e` (2026-10-28, zone mode) changed `queue_batch`.
`test_the_cap_override_turns_the_cap_off` writes an earlier email to one realtor on a match that is not on the
2026-09-22 storm (no realtor on that day's list is on another storm day's list in the window, checked read-only, so the
earlier email is inserted rather than queued), then queues the storm for that realtor: without the override the realtor
is held back as `within_cap`; with it, one email is queued. Rolled back like the rest of the file. Mutation-checked: with
`cap_days=None if override_cap else cap_days` replaced by `cap_days=cap_days` (a copy mounted into a throwaway
container), this test fails and no other; the file passes 28 of 28 on the real code.

## 230. A by-id lookup may return a relisted house's newer listing

**Status:** open (watch; found 2026-10-19, planning item 204 piece 4)

RentCast's `id` is a property id and a relisted house reuses it (`CLAUDE.md`, data traps). The drip check
looks a listing up by that id, so after a relisting it may answer with the newer listing (new list date,
possibly a new agent) rather than the one we emailed about. The agent comparison (item 227) catches the
common case; nothing compares list dates, and the probe did not test a relisted property.

**When:** if a follow-up ever names a house whose listing changed, or when piece 7's dev rehearsal can
include a property known to have been relisted.

**Related:** items 204, 227.

**Re-checked 2026-11-09 (sweep).** Piece 7's rehearsal ran 2026-11-03 on made-up listings (`TEST-REHEARSAL-DRIP-10`,
`-12`, `-13`; `drip_listing_checks` 784 to 788), so no relisted property was looked up; that trigger passed untested.
**When:** if a follow-up ever names a house whose listing changed.

## 231. Drip follow-up counts queued emails as emailed

**Status:** resolved 2026-10-20 in `7a58a05` (found 2026-10-19, planning item 204 piece 6)

`dripfollowup._HITS_SQL` joins `send_log` with `send_status <> 'failed'`, so a step-1 email still `queued`
(for instance with `max_emails` at its default of 5, most of a large batch stays queued) is treated as sent,
and its recipient would get a follow-up to an email never delivered. The same holds for any later step's batch.

**Fix, built 2026-10-20 (piece 6.1):** `dripstep.preflight` refuses while the previous step's batch (the first
batch, for step 1) still has `queued` emails: "N emails of the first send are still queued: resume or discard
them first". Only untouched emails count (`error_detail IS NULL`, the test `_deliver_all` uses). A
`needs_review` email is parked with its `send_log` rows still `queued` and neither Resume nor Discard touches
it, so counting it would block a campaign for good; the builder treats it as emailed. Tested on real rows in a
rolled-back transaction (`QueuedBeforeQueryTest`).

**When:** done.

**Related:** items 204, 180.

## 232. The backup host's disk is old: 66,811 power-on hours

**Status:** open (watch; accepted 2026-10-20)

**Evidence:** `scripts/hw-acceptance-test.sh` on `pbs-prod01` (Dell OptiPlex 3020, 500 GB HDD,
`/dev/sda`), 2026-10-19: 14 passed, 1 warning, 0 failures. The warning fires when an HDD passes
`HDD_HOURS_WARN=35000` (line 69, checked at line 504). This disk is at about 7.6 years. The sector checks
(pending, offline-uncorrectable, reallocated) raised nothing. The script's "healthy now" wording is fixed
text in the warning, not a separate verdict; the SMART and sector results are what support it.

**Decision:** accepted as the backup target, not as primary storage. The backup is the only copy of
`pve-prod01`'s VM, so a failed disk means no backup, not lost data.

**When:** before the first production send, check that a backup has completed and a restore has been tried.
Also rerun the acceptance test (or `smartctl -a`) on `pbs-prod01` every six months, and replace the disk or
add a second backup target at once if reallocated or pending sectors appear.

**Related:** decision log 2026-10-20.

**Update 2026-11-04 (developer):** dealt with when the production VM is set up.

**Update 2026-11-06.** The check this item asks for before the first send is done: a backup of VM 101 completed and a
test restore of it was booted and checked (item 233). The six-monthly `smartctl -a` on `pbs-prod01` stays, so the item
stays open as a watch.

## 233. Backups: single-disk datastore, retention, encryption, consistency, restore test

**Status:** open (filed 2026-10-20)

**Evidence:** datastore `prod` is on the root filesystem of `pbs-prod01`'s single 500 GB disk (decision log
2026-10-20): if it fills, the OS fills, and there is no redundancy. No retention, prune or garbage-collection
schedule is set. Backups are not yet encrypted client-side. VM 101 has only had an empty test backup.

**To do:**
- Add a second 500 GB HDD, reinstall PBS on a ZFS mirror, move the datastore off root. The earlier
  OptiPlex-plus-second-SSD plan is out.
- Set retention, prune and GC.
- Decide the client-side encryption key before backups leave the site (item 235).
- Postgres-consistent backups: guest-agent filesystem freeze, or a `pg_dump` hook.
- After the OS install: install `qemu-guest-agent`, enable `fstrim.timer`, then test-restore VM 101 to VMID
  9100 with the network disconnected. The restore target must support x86-64-v3.

**When:** before the first production send (as item 232 already says), and before backups go offsite.

**Related:** items 232, 235; decision log 2026-10-20.

**Update 2026-11-04 (developer):** dealt with when the production VM is set up.

**Update 2026-11-06.** Done: `qemu-guest-agent` installed and enabled in VM 101's options, `fstrim.timer` enabled; VM
101 backed up daily at 04:00 and 22:30 Denver time, prune daily at midnight keeping the last 14 (a week at two a day,
developer: a week is enough), garbage collection Saturdays 18:15; a snapshot-mode backup restored as VMID 9100 with the
network disconnected, booted, both containers up, `migrate.sh` `recorded 67, pending 0`, and the IEM, radar,
likelihood and suppression counts matched production; 9100 deleted. Still open: the second disk and ZFS mirror (the
reinstall erases the datastore, so repeat the restore test after it), the client-side encryption key (item 235), and
whether to add a `pg_dump` hook as a second, logical copy.

## 234. Irin alerts for PBS disk usage and backup job failures are unconfirmed

**Status:** resolved 2026-10-29

**Evidence:** `CLAUDE.md` records Irin enrollment as not confirmed; nothing records alerts for `pbs-prod01`'s
disk or for backup job failures.

**When:** confirm a test alert arrives, before the first production send; with item 233's single-disk datastore, a full disk must alert.

**Related:** items 9, 233, 236.

**Update 2026-10-29.** The developer has set up the Irin alerts. They are on the hosts, which `hail-dev` cannot
see, so nothing here confirms them. Resolved once a test alert is seen to arrive.

**Resolved 2026-10-29.** The developer confirms Irin is running and a test alert arrived. Checked on the hosts by
the developer; `hail-dev` cannot see them. `CLAUDE.md` updated to match.

**Note 2026-11-06:** Irin's future is uncertain (item 9). If it goes, the PBS disk and backup-failure alerts it provides
need a new home.

## 235. Offsite sync is not built

**Status:** open (filed 2026-10-20)

**Evidence:** no sync user/token, Remote or sync job exists.

**To do:** create a sync user and token with `DatastoreReader`; add the Remote and the sync job on the home PBS;
decide which home PBS pulls and confirm it is untagged (tagged machines cannot reach shared nodes); settle the
encryption key first (item 233).

**When:** after item 233's retention and key decisions.

**Related:** items 233, 237; decision log 2026-10-20 (Tailscale entries).

## 236. PVE email notifications do not arrive

**Status:** resolved 2026-11-09 (filed 2026-10-20)

**Evidence:** the backup notification sent through the `mail-to-root` target on 2026-10-20 never arrived.

**To do:** a real SMTP notification target, then a test send.

**When:** before relying on any backup or job-failure notice (item 234).

**Related:** items 234, 233.

**Update 2026-11-04 (developer):** looked at after item 189 is settled.

**Update 2026-11-06.** Waiting on the developer's choice of mailbox for host alerts (the dedicated Gmail account in
`deploy.md` §0 is one option). The setup, once chosen:
- `pve-prod01`: Datacenter → Notifications → an SMTP target (`smtp.gmail.com`:587, STARTTLS, app password),
  `default-matcher` pointed at it, Test.
- `pbs-prod01`: the same under Configuration → Notifications.

**When:** once the mailbox is chosen, and before relying on any backup or job-failure notice.

**Resolved 2026-11-09.** The developer's Gmail for now (developer: easy to change later, by editing the target or
adding a new one and repointing the matcher). On each host, an SMTP target (`smtp.gmail.com`:587, STARTTLS) with its
own app password, so one host's can be revoked alone; the default matcher points at it. Both targets' Test
messages arrived, and a backup run by hand sent a notice that arrived. Checked by the developer on the hosts;
`hail-dev` cannot see them. Item 9 (nothing pushes a failed nightly job on `rbi-hail01`) is separate and still open.

## 237. Production hosts: hardening and housekeeping

**Status:** resolved 2026-11-09 (filed 2026-10-20); internal DNS accepted, not built

**To do:**
- Disable Tailscale key expiry on `pbs-prod01` and `pve-prod01`.
- Remove the stale `rbi-hail01` node from the personal tailnet before the new VM ever joins Tailscale
  (MagicDNS name collision).
- Confirm Tailscale SSH is off on `pve-prod01`.
- Harden sshd on both hosts: keys only, no root password login.
- Internal DNS for `rbi.internal`; then switch PVE's PBS storage from the IP to the name.
- Tell RBI about Tailscale on the machines on their LAN.

**When:** before the production VM is started or joins Tailscale; the RBI notice before anything is racked
at their office.

**Related:** decision log 2026-10-20.

**Checked 2026-11-06 from `hail-dev`.**
- The stale personal-tailnet `rbi-hail01` node is gone.
- Tailscale SSH is off on `rbi-hail01` (`"RunSSH": false`).
- Key expiry is still on for all three machines (`pve-prod01` and `pbs-prod01` expire 2027-04-18, `rbi-hail01`
  2027-05-04; `tailscale status --json` from `hail-dev`).
- Both hosts still offer password sign-in (`publickey,password`, from an SSH probe with no credentials);
  `rbi-hail01` offers keys only.
- Tailscale SSH on `pve-prod01` was not visible from here.

The "When" (before the VM started) has passed. **When:** now, and before staff reach the system (`docs/deploy.md` §8).

**Update 2026-11-06 (later).** Key expiry disabled on all three machines by the developer (`tailscale status --json` from
`hail-dev` shows no `KeyExpiry` for any); Tailscale SSH confirmed off on `pve-prod01` (`"RunSSH": false`). **Left:** the
sshd hardening on both hosts, deferred by the developer until they are at the office, with the hosts' own keyboard and
screen as the fallback against a lockout (not over a weekend, remotely); internal DNS; the notice to RBI.
**When:** the next office visit.

**Update 2026-11-09.** sshd hardened on `pve-prod01` and `pbs-prod01`: root sign-in by key only, passwords and
keyboard-interactive off (`/etc/ssh/sshd_config.d/10-hardening.conf`), after a key was added from the developer's
workstation and proven with `PreferredAuthentications=publickey`. A probe from `hail-dev` with no credentials shows
`publickey` only on both. The web interfaces (ports 8006 and 8007) still take the root password; that is PAM, not sshd.
**Left:** internal DNS for `rbi.internal` (then PVE's PBS storage by name, not IP), and the notice to RBI about Tailscale
on their LAN. **When:** the DNS once it is known who runs RBI's office DNS; the notice now, since the machines are at the
office.

**Update 2026-11-09 (later).** The notice to RBI about Tailscale on their LAN is marked done by the developer. **Left:**
internal DNS only.

**Internal DNS accepted 2026-11-09.** The `rbi.internal` names stay labels in the docs; nothing resolves them, and PVE
reaches its PBS storage by IP (192.168.16.21). The three machines have static IPs, and the storage checks PBS by its
pinned certificate fingerprint, not its name, so the IP is no weaker. The cost is a hand edit of the PVE storage entry if
PBS's IP changes. Over Tailscale the MagicDNS names already resolve. **When:** revisit if a machine's IP changes, a fourth
machine joins, or something needs to reach these hosts by name on the LAN; then `/etc/hosts` entries, or entries on RBI's
router if someone there runs it.

## 238. Multi-market readiness: what is hard-coded for RBI, Colorado and Denver

**Status:** open (filed 2026-10-20, by developer direction; not urgent)

The developer wants anything specific to RBI or Denver to work like a toggle, so a license or a SaaS
offering stays possible (decision log 2026-10-20, point 5). Checked 2026-10-20 against the code and the
database. **Already generic:** `coverage_zips` is data and `load_coverage.sh` takes the zip list as an
argument (decision log 2026-09-09); `zcta_boundaries` holds all 33,791 national ZCTAs; the report-to-zip
distances, pulls, matching, geocoding, drip campaigns and the email engine work for any zips; MRMS and NWS
warnings cover the whole country.

**Hard-coded today:**
1. **Storm ingest state.** `IEM_STATE = "CO"` in `hailsys/iem/common.py`, and `assert_single_state` raises on
   any other state. Another market needs the state(s) as a setting, plus a backfill.
2. **The time zone.** `DISPLAY_TZ = ZoneInfo("America/Denver")` in `hailsys/tuning.py` and `'America/Denver'`
   in SQL strings (`storms.py`, `activity.py`, `workstate.py`, `exports.py`, `ingest.py`, `search.py`,
   `scripts/`). The storm day is the Denver calendar day. One market per install is fine; two markets in one
   install need a time zone per market.
3. **The map.** `map.js` sets the view to Denver; `static/coverage.geojson` and `colorado_counties.geojson`
   are Colorado's (`scripts/build_coverage_geojson.py` regenerates the first).
4. **Tuning evidence.** Radii, per-type `min_magnitude` and the 1.00 in cutoff were derived from Colorado
   data (`tuning.py`'s own header says so), and MESH reads high against reports here. Another region needs
   its own calibration; the Phase 5b parameter sets are built so it can have one.
5. **Brand and content.** "Roof Brokers has certified roofs for Denver Metro real estate agents" in the
   built-in template and `blocks.py`; sender, images and addresses are already settings (item 203).
6. **List defaults.** `DEFAULT_REPORT_TEXT = "HAIL"` in `hailsys/web/views.py`: Storm Days, Territory and the map's
   points open on HAIL (developer, 2026-10-22; "All" is still a choice). A market with no `HAIL` report type would
   open on empty pages. Move it into settings with the rest.
7. **The cold season.** `COLD_SEASON_MONTHS = (10, 11, 12, 1, 2, 3)` in `hailsys/queries/findings.py` (added 2026-10-23,
   slice 6): the months in which radar hail with no report anywhere that day is flagged on the findings panel as more likely a
   radar artefact than hail. October to March is Front Range reasoning (developer, 2026-10-23); another market's hail season,
   and its winter radar artefacts, differ. Move it into settings, per market, with the rest.
8. **`storm_states` now feeds two jobs.** The radar warnings (Phase 5b) and, since 2026-10-23, the CoCoRaHS ingest
   (`hailsys/cocorahs/ingest.py`, `states()`), read `settings.storm_states`. A new state needs a CoCoRaHS backfill
   (`scripts/cocorahs_ingest.py backfill`) as well as the radar warnings backfill. The IEM report ingest still
   uses the `IEM_STATE` constant (point 1). The CoCoRaHS export is public and keyless, so a new state costs requests, not money.

**Rule for new work:** no new constant of this kind (decision log 2026-10-20). Phase 5b takes the time zone,
state and bounds from settings and data.

**When:** before a second market, a second state, or a license or SaaS conversation, whichever comes first.
Items 1 to 3 are the work; item 2 is the largest.

**Rechecked 2026-10-29** (multi-market assessment). Points 1 to 8 still hold. Found since:
- **A. A new Denver literal after the rule.** `sql/057_match_basis.sql:36,75` backfills `storm_date` with
  `AT TIME ZONE 'America/Denver'`. Harmless on a fresh install (the table is empty), but it is the one new
  hard-code since the 2026-10-20 rule. Remaining SQL literals: `storms.py`, `activity.py`, `workstate.py`,
  `exports.py`, `ingest.py`, `search.py`, `scripts/status.sh`, `scripts/export_storm_zips.py`,
  `scripts/verify_zip_distances.py` and the `dev_rehearsal_seed*.sql` files; `DISPLAY_TZ` is used in 23 files.
- **B. Brand is wider than point 5 says.** Also `hailsys/email/templates/hail_alert_zone.html` (added 2026-10-28:
  the "Why Realtors Use Roof Brokers" testimonial and "Denver Metro … since 1992"), the logo and alt text in
  `hailsys/web/templates/base.html`, `USER_AGENT` in `hailsys/constantcontact/oauth.py:44`, the
  "RBI newsletter unsubscribes" label in `hailsys/queries/dncimport.py:19` and `dnc_preview.html`, and "RBI's inbox"
  in `send_levels.html` and `hailsys/queries/levelreport.py`.
- **C. A second `DEFAULT_REPORT_TEXT`.** `hailsys/likelihood/build.py:30` defines its own `"HAIL"` beside
  `views.py:35`. Not market-specific in itself (`HAIL` is a national NWS type and the likelihood is hail only,
  item 254), but point 6's move has two copies to reconcile.
- **D. Tests assume Colorado.** 70 lines under `tests/` mention Denver or Colorado; which would fail on another
  market's install is not checked.
- **E. Scope of this item: one install per customer.** `settings` is a singleton (`CHECK (id=1)`, `sql/018`), no
  table carries a market or customer key, and the radar and likelihood parameter sets are global ("newest row in
  use"). That fits the licensed-running-system model (decision log 2026-09-01). Multi-tenant SaaS (several
  customers in one database) would also need a customer key through settings, sends, suppression, parameter sets
  and the append-only guards: a redesign, not more settings. Which model is meant is not yet decided anywhere.

**Rechecked 2026-11-04** (production-readiness audit, read only). Points 1 to 8 and A to E still hold: `IEM_STATE`
(`hailsys/iem/common.py:36`), `DISPLAY_TZ` (`hailsys/tuning.py:89`), the brand text in both built-in templates and
`blocks.py:759-785`, `base.html:11-19`, `oauth.py:44`, `dncimport.py:19`, `dnc_preview.html:7`, `levelreport.py:6` and
`send_levels.html:72`. Found since:
- **F. The permission list (item 189, built 2026-11-04) is labelled for RBI.** "RBI service clients" in
  `hailsys/queries/permission.py:15`, the comment at `hailsys/web/admin.py:623`, and `admin.html:398,407`.
- **G. RBI's identity is in the schema, not only in settings.** `sql/042_email_images_and_settings.sql:45-53` gives
  `settings.contact_email`, `from_email` and `reply_to` the column default `justyn@roofbrokersinc-weather.com`,
  `schedule_url` RBI's order page and `from_name` "Roof Brokers, Inc."; lines 37-40 seed `email_images` (logo, CRA and
  BBB badges) from RBI's Constant Contact file host. A fresh install for another company sends as RBI until the admin
  page is changed. A migration is never edited once applied, so the fix is a new migration (neutral defaults) or a
  deploy step that must be done before any send.
- **H. Fixed RBI content in the built-in template beyond point 5:** the button address
  `roofbrokersinc.com/Account/LoginRegister`, the Birdeye reviews address and the phone (303) 750-1900 (a block setting
  since item 203, but its default; `blocks.py:239,290`, `blockform.py:154`), in `hail_alert.html:183,280,326` and
  `hail_alert_zone.html:176,273,328`.
- **I. Tests pin RBI's text.** `tests/test_email_blocks.py:563-594,820`, `test_email_render.py:24,96,229`,
  `test_emailconfig.py:156`, `test_levelreport.py:276`, `test_zone_render.py:27`. A rebrand changes them with the
  templates (the golden test is meant to catch exactly that).
- **J. The developer's personal addresses are in the public repo.** `rbi.justyn…@gmail.com` in 9 tracked files (the
  `sql/dev_*seed*.sql` files, `scripts/rehearse_send.py:16-19`, `scripts/rehearse_drip.py:31`), against
  `CHANGELOG.md`'s "nothing here names a person". A privacy point as well as a branding one; dev-only files.
- **K. Cosmetic:** `system@rbi.invalid` (`sql/002_users.sql:40`), `scripts/cc_spike.py:42,191`,
  `scripts/hw-acceptance-test.sh:5`, the example hostname in `cloudflared/config.example.yml:4`, `config/README.md:17`.

**Point J accepted 2026-11-06 (developer).** The developer's test addresses (`rbi.justyn+tN@gmail.com`) and Tailscale
login stay in the tracked files and history; they are already public and the developer is fine with that. No history
rewrite. **When:** revisit if this repo is set up for another company (their rehearsals need their own addresses, and
the guards in `rehearse_send.py:16` and `rehearse_drip.py:31` only allow these), or if the test inbox changes. Point G
(RBI's sender defaults in `sql/042`) stays open.

**Discussed 2026-12-10 (developer and Claude; nothing decided).** The developer wants a generic system that advances
with RBI's, run on the old VM on the Proxmox cluster (shut down). The approach suggested was not to fork:
`Hail-System` becomes the generic product, and RBI's material (templates, logo and badges, coverage zips, sender
defaults, dev seeds) moves to a separate RBI pack repo laid over a release tag at deploy, which is also item 274's file
boundary. Each customer gets its own install (point E), not multi-tenant SaaS. Suggested order: a `release.sh` guard that
refuses RBI or Denver strings outside the pack; settings for points 1, 2, 3, 6 and 7; a new migration for G; the brand
move (5, B, F, H); tests on a fictional brand (I); then the old VM rebuilt from `docs/deploy.md` (it may hold RBI data)
with a demo pack, ideally for another state. Still to decide: the model (point E) and a decision-log waiver, since this
work is outside the phases.

**Related:** items 203, 216, 274; decision log 2026-09-01, 2026-09-09, 2026-10-20.


## 239. The analysis MESH decoder cannot read 8-bit files, and S3 resets connections

**Status:** resolved 2026-10-21 (found in Phase 5b slice 0; fixed in slice 1, `c5e346a`)

`docs/analysis/storm-shape-mesh-2026-10/storm_shape/mesh/mesh_lib.py` asserts `nbits == 16` and unfilters PNG
rows assuming 2-byte samples. The `MESH_Max_60min` file stamped 2023-05-10 16:00 UTC is packed at 8 bits and
stopped the slice 0 window check with `AssertionError`. Every 1440-minute file inspected was 16-bit, but
nothing guarantees that a quiet day is. S3 also reset the connection three times in about 100 requests, which
ended the first slice 0 run.

**Fixed:** `hailsys/radar/mesh.py` reads the bit depth from the PNG and the packing section, handles all five PNG
filters at either depth, and raises `MeshError` instead of asserting; `hailsys/radar/fetch.py` retries with
backoff and writes to a `.part` file before renaming. Tests: `tests/test_radar_mesh.py`,
`tests/test_radar_fetch.py`, with a golden test against the analysis decoder on the 2026-06-09 06:00 UTC file.
`mesh_lib.py` itself is left as it was (analysis code).

**Not done:** a real 8-bit file has not been decoded end to end against a reference. The 2023-05-10 date can be
checked once a nightly or backfill run has fetched it.

**Related:** items 205, 211; decision log 2026-10-21; `phases.md` Phase 5b.

## 205. Likelihood tiers: rank outreach by radar swath and distance instead of one circle

**Status:** closed 2026-10-28, overtaken by the Phase 5c likelihood levels and sends by level

**Evidence:** decision log 2026-10-13, *Findings, not a decision: report-based circles against
radar hail (MRMS MESH), 60 storms*, and `docs/analysis/storm-shape-mesh-2026-10/mesh60/summary.md`.
- Today's circles hold about 56–67% of radar hail area, and only about 14% of circle area has
  radar hail.
- 90% of actionable hail reports sit on radar hail.

**The proposal.** Rank instead of cut off:
- **Tier 1:** inside the swath at a high value, near a report.
- **Tier 2:** inside the swath at a lower value, or near a report where radar is weak.
- **Tier 3:** inside today's 5-mile circle with no radar hail. Reached last.

Every house the circle reaches today stays reachable. Radar decides the order and adds the swath
beyond the circle. The cutoff is a setting, with an admin page access point. Inspections set the
boundaries.

**Size, by area, from the 60 storms (houses not counted).**
- 70% of circle area has no MESH ≥ 0.75 in, so it would be Tier 3.
- The swath beyond the circles adds +16% at 1.00 in and +29% at 0.75 in.

**Blocks adoption.** Detail is in the decision-log entry.
1. Tiering on radar *value* conflicts with decision log 2026-09-16 (radar size is not a severity
   signal). That entry has to be superseded on evidence, or the tiers have to use swath presence and
   distance only.
2. Reaching beyond the circle changes the product's claim from "reported" to "estimated". The
   *Radar-derived hail size* entry under *Not on the roadmap* requires its own decision-log entry for
   that.
3. The send unit is a realtor email listing several properties (2026-10-07), so realtors need an
   ordering rule.
4. "Where radar is weak" is undefined; there is no foothills evidence yet.
5. There is no inspection data.

Correction to the original framing: the early volume limit is our own warm-up plan (`phases.md`).
The only provider limit in code is Constant Contact's 10,000 API calls a day (`budget.py`).

**When:** the first inspection results exist, or before any send ranking or radar-based reach is
built, whichever comes first. Not before Phase 5 sending works on the circle as it is.

**Related:** items 35, 191; decision log 2026-09-16, 2026-10-07, 2026-10-13; *Not on the roadmap:
Radar-derived hail size (NOAA MRMS / MESH)*.

**Added 2026-10-14.** Three points.
- **Open question: a softer email for the outer tier?** Tier 3 houses are inside the circle with no
  radar hail. They may deserve different wording from Tier 1, or no email until the inner tiers
  are done. Undecided. It touches the template choice (items 202, 203) and the claim question in
  blocker 2.
- **Send order under warm-up throttling.** This is the use the tiers are for: while the warm-up
  limits how many emails go out, the tiers decide who is reached first. It applies only if the
  tiers are adopted.
- **Related:** item 206 changes the footprint itself (radar core, margin, circle as fallback);
  this item only ranks. They can be combined, and 206's core, margin and circle would be these tiers.

**Closed 2026-10-28 (sweep), overtaken.** Phase 5c built the ranking this item proposed, as levels rather than
tiers: Agree, One source and Context, from the radar layers and the distance to the nearest hail report (decision log
2026-10-23, "Design: one hail-likelihood map per storm day, one pull from it"). Sends select by level and outcomes are
reported by level (step 4, `/send/levels`). The "softer email for the outer tier" question is now the choice of template
by level (`hail_alert_zone` is a draft; nothing zone-derived reaches a real recipient yet).

## 206. Radar-shaped storm areas: a radar core plus a margin, with the circle as the fallback

**Status:** closed 2026-10-28, overtaken by the Phase 5b radar layers and the Phase 5c zone pull and matches

**Evidence:** decision log 2026-10-13, *Findings, not a decision: report-based circles against
radar hail (MRMS MESH), 60 storms*; analysis files in `docs/analysis/storm-shape-mesh-2026-10/`
(in the repo; CSVs and download caches are not, see its README; a full copy is on the workstation at
`~/hail-analysis-archive-2026-10-13/`).
- **Reports are good markers.** 485 of 536 actionable hail reports (90%) have MESH at or above
  1.00 in within 5 km.
- **The circle is the wrong shape.** It holds about 56% of the radar hail area pooled (median 67% per
  storm), and a median of only 14% of each circle's area has radar hail. Real swaths are narrow
  strips along the storm's path, a few km wide against a 16 km circle diameter.

**The proposal.** Replace the per-report circle as the storm's footprint with:
- **Core:** the MRMS MESH swath for the storm window, keeping only patches within a few km of a
  filed report. (A swath with no report near it is not used: nobody has said hail fell there.)
- **Margin:** a buffer around the core, "a little larger, just in case".
- **Fallback:** today's circle, only where radar cannot help: before the archives start (Iowa State
  2019-08-20; NOAA AWS 2020-10-14, the MRMS version 12 date), during outages, and in the mountains.

**Next step:** prototype on the 60 storms already processed. Report the same measures the 60-storm
study used (coverage, precision, area) for core plus margin against the circle. No matcher change.

**Limits already known.**
- **Mountains are untested.** None of the 60 storms is centred west of longitude -105.06, and only 29
  actionable hail reports lie west of -105.1. The one far-west case, the S0025 west piece, had 0 of 13
  reports confirmed by MESH.
- **MESH is uncalibrated** and read high against reports here (median 1.76 in against 1.25 in
  reported). The core threshold and margin width are placeholders until items 207 and 208 exist.
- **The product's claim changes** from "reported" to "estimated". The same blocker as item 205, point 2.
- **Value-based cutoffs conflict with decision log 2026-09-16.** The core should use presence of
  radar hail, not its value, unless that entry is superseded on evidence.

**When:** the prototype can be picked up at any time. **No matcher change** until it has a
decision-log entry, and not before the inspection data (items 207, 208) can set the threshold and
margin. Phase 5 sending works on the circle as it is.

**Related:** items 205, 207, 208, 210; decision log 2026-09-16 and 2026-10-13.

**Addendum 2026-10-14: prototype run on the 60 storms.** Analysis only; no matcher change. Evidence
is in `docs/analysis/radar-areas-2026-10/` (`summary.md`, `validation_by_source.txt`, maps).
Placeholders throughout:
- core = MESH ≥ 1.00 in patches with an actionable report within 5 km (presence, not value);
- margin = 3 km;
- outer = the warning polygons (decision log 2026-10-14).

*Tiers, checked against independent ground reports* (not used by MESH or the reports). These are
large-hail (≥ 1 in) points per 100 km², and the large-hail share of all ground points in the tier:

| Tier | Area km² | mPING + CoCoRaHS: per 100 km² / share | CoCoRaHS only: per 100 km² / share |
|---|---|---|---|
| Core | 15,743 | 0.94 / 52% | 0.159 / 60% |
| Margin (3 km) | 19,334 | 0.58 / 34% | 0.114 / 33% |
| Outer (warnings) | 137,748 | 0.05 / 13% | 0.012 / 20% |
| Rest of the 30 km domain | 202,054 | 0.004 / 6% | 0.002 / 10% |

- **The ranking holds with CoCoRaHS alone, so the validation does not depend on mPING's
  research-licensed data (item 215).** The CoCoRaHS sample is small: 232 points, 67 of them ≥ 1 in.
- **Margin width:** with a 1 km margin, CoCoRaHS-only density is higher in the margin than the core
  (8 points), but the size share still ranks correctly.
- **Core coverage:** core plus margin (35,077 km²) hold 78% of the independent large-hail points.
- **Today's circles:** they hold 95%, partly by co-location, since ground reporters cluster where the
  reports are. 58% of circle area lies outside core and margin, which measures item 205's Tier 3.
- **Narrow margin:** density falls fast past 1–3 km (per 100 km²: 0.91 at 1 km, 0.58 at 3 km, 0.42
  at 5 km), so the margin should be narrow.

*Decided 2026-10-14 (developer): unanchored swaths become their own tier.* The 17.5% of MESH
≥ 1 in area with no report within 5 km is kept as a separate tier, provisionally worded "radar-indicated
hail in your area". The claim wording follows item 205, point 2. It is refined once inspection data
exists (item 208).
- At a 3 km margin the tier is 3,285 km², with 0 large-hail ground points (7 small mPING points;
  no CoCoRaHS).
- Only 0.2% of today's circle area falls in it.
- **Ground reports cannot validate it,** because nobody reported there; inspections can.

*Fallback shape: the circle, stretched along the HRRR direction when widening.* This replaces "plain
circle" as the fallback for pre-2020 storms and radar gaps.
- At equal area, a capsule along the HRRR right-mover does not beat the circle: 57% vs 56% of MESH
  hail. It does beat a perpendicular control (48%), on 38 of 52 storms.
- When outreach goes wider, stretching each circle ± L along the HRRR right-mover gains 20–25% more
  MESH hail per km² added than enlarging the radius: 82 / 70 / 57 vs 69 / 57 / 46 km² per 1,000 km²
  at L = 4 / 8 / 16 km. That is close to the fitted direction (84 / 72 / 59).
- With L = 8 km, recall rises from 56% to 72%.
- The pre-2020 benefit is inferred, not tested: there is no MESH before 2020-10-14.

**Closed 2026-10-28 (sweep), overtaken.** The core, margin and radar-indicated layers were built in Phase 5b
(`55eddd7`, `hailsys/radar/zones.py`), and pulls and matches from them in Phase 5c steps 2b and 3 (`sql/057` to `059`).
The circle stays as the report path. **Not adopted:** the fallback capsule stretched along the HRRR direction; if it is
wanted, it is a new item.

## 207. Inspection export from RBI

**Status:** open (requested from RBI, confirmed by the developer 2026-10-20; **delivery date unknown**; filed 2026-10-14)

RBI has done about 20 to 30 inspections a day since 2014, each rated low, moderate, high or severe.
That is the ground truth that everything in items 205 and 206 is waiting for.

**What the export must contain.**
- **Every inspection, including the no-damage ones.** Without the zeros, damage rates cannot be
  computed. **Why this matters most (owner, 2026-10-22; developer, 2026-10-23):** two houses next door to each other can
  get the same storm, one roof totalled and the other undamaged. No weather source resolves that (MESH is a 1 km grid,
  and hail swaths are patchy at the scale of a block), so the likelihood levels can only rank areas and can never
  predict a roof. A file of jobs won or damage found alone would make every level look better than it is; the
  no-damage inspections are what let the damage rate per level be measured honestly. Ask RBI for them explicitly,
  and for the roof's age and material where recorded (RentCast `year_built` is the only national roof-age proxy).
- **The inspector's estimate of the damage's age.** Older damage can be wrongly attributed to a newer
  storm, and the damage-age estimate is the only guard against it.
- The address (exact, not a zip), the inspection date and the rating.

**Fallback if the damage-age estimate is missing:** use only inspections that have exactly one
qualifying storm before them. How "qualifying" is defined is still to be settled. This is a cut,
not a correction, and it will drop part of the data.

**Ask RBI before the export is pulled.** Do not request or pull it first. The file holds addresses
and homeowner information: **keep it out of git**. The remote is public, which is why every `*.csv`
is ignored repo-wide.

**When:** ask RBI before the export is pulled, and before any threshold or margin is set (items 206,
208).

**Related:** items 205, 206, 208, 209.

## 208. Inspection calibration: set the radar core threshold and margin width from damage rates

**Status:** open (parked on item 207)

Once the export in item 207 exists: join each inspection to the storm that most likely caused it, then
choose the MESH threshold for the core and the margin width (items 205, 206) from observed damage
rates, instead of the placeholders (1.00 in and 0.75 in lines, an unspecified margin). Questions to
answer:
- How does the damage rate (moderate or worse) fall off with the MESH value and with distance from the
  swath?
- Is the circle's outer part (Tier 3) worth reaching at all?
- Does the relationship differ in the foothills?
- **The "radar-indicated hail" tier (item 206 addendum, decided 2026-10-14):** what damage rate do
  unreported MESH swaths carry, and does it justify the tier, its place in the order and its wording?
  Ground reports cannot answer this: nobody reported there.
- **The warning-polygon outer tier and the HRRR-stretched fallback:** do they pay off in damage rates,
  or only in radar hail? Inspections outside core and margin, but inside a warning polygon or the
  stretched capsule, answer it.

**When:** the export arrives. Not before.

**Related:** items 205, 206, 207; decision log 2026-10-13, point 6; decision log 2026-10-14.

## 209. Structured inspection capture going forward

**Status:** open (parked): raised with RBI (developer, confirmed 2026-10-29); waiting on their answer

Whatever the old export looks like, new inspections should be recorded so they can be used:
- A fixed severity scale (the same four levels, always).
- The exact address and the inspection date.
- **No-damage inspections kept**, not dropped.
- The inspector's damage-age estimate.

This is a request to RBI about how they record, not something this system can force. It also costs
nothing now and makes item 208 repeatable later.

**When:** when RBI answers. (Was "raise with RBI now, with item 207"; done.)

**Related:** items 207, 208.

## 210. Extra weather sources for the storm footprint

**Status:** resolved (residuals) 2026-10-23. Two sources were adopted after the assessment: NWS warning polygons (the Phase 5b outer layer, `sql/050`) and CoCoRaHS (the Phase 5c ingest, `sql/053`). Residuals: rotation tracks, RadarQualityIndex and the small-hail test ("Still open" below). Status reworded 2026-10-28 (sweep); it read "assessed 2026-10-14 … nothing adopted".

**Result, per source** (detail in `docs/analysis/weather-sources-2026-10/summary.md`):
1. **NWS warning polygons:** an outer bound (98% of MESH hail inside) and a storm-level severity tag;
   not a shape (Jaccard 0.09). From 2004, hail tags from 2010-04; live. The outer tier in item 206's
   prototype.
2. **MRMS rotation tracks, POSH, SHI:** SHI and POSH are MESH in another form and add nothing.
   Rotation tracks are partly independent (velocity, not reflectivity) and **not tested in Part B**.
   RadarQualityIndex (not in the original list) is the candidate for the mountains question; also
   not tested.
3. **CoCoRaHS:** 79% agreement; 6 large-hail points that reports and MESH both missed across 60 storms;
   thinner in 2025–2026 in that sample (not over the full year: 496 and 251 points in the box in 2025 and
   2026; decision log 2026-10-23).
   **Terms read 2026-10-22** (data usage policy, https://www.cocorahs.org/Content.aspx?page=datausagepolicy,
   read through a fetch tool; the developer to read it once in full): data freely available to governments,
   academia, the private sector and the public; Creative Commons Attribution 4.0; the source to be
   acknowledged when displayed; provided "as is". So CoCoRaHS may be used beyond the internal check, with
   attribution on any map or page that shows it. Six-year precision study: decision log 2026-10-23.
4. **mPING:** 90% agreement; 3 missed points, 7 confirmations beyond the circles. **Research licence
   only** (item 215).
5. **NCEI Storm Events:** a 99% duplicate of our IEM hail reports; no value.
6. **HRRR winds (and Denver soundings to 2022-07-09):** direction to a median of 19–23° with the
   right-mover. The basis for item 206's fallback capsule.
7. **Commercial hail maps:** out of scope, not assessed.

**Still open:** rotation tracks; RadarQualityIndex for the mountains; a 1 km small-hail test for
lowering confidence; terms of use for the other sources (CoCoRaHS read 2026-10-22, above; mPING is
research only, item 215).

**When:** reopen for any of the open points above if item 206's prototype or item 208's calibration
needs it.

**Related:** items 7, 205, 206, 208, 215; decision log 2026-10-14.

**When (2026-10-28, sweep; item 206 is closed):** if item 208's calibration needs one of the open points above.

## 211. The 60-minute MESH check: 27 cells are unexplained

**Status:** open (filed 2026-10-14)

A 60-minute maximum built from 30 Iowa State two-minute files (2026-06-08, 21:02 to 22:00 UTC) matched
NOAA's `MESH_Max_60min` file on 249 of 276 cells at or above 0.75 in. The largest difference was 5 mm,
and both had 76 cells at or above 1.00 in. **It is not a decoder problem:** the hand-written decoder and
pygrib agree on every cell (0 of 225,000, and 0 of 402,290 in the 60-storm run). The likely cause is
a difference in time window or file stamp between the two products. **Untested:** `validate_window.py`
(in `storm_shape/mesh/`) was written for this and never run to completion, and the 60-storm run could
not confirm that a file stamped H covers exactly the hour before it.

**Why it matters:** the 60-storm study (item 205's evidence) uses hourly `MESH_Max_60min` files.

**Update 2026-10-21 (Phase 5b slice 0):** NOAA's own products agree with each other. On 2026-06-08 the
`MESH_Max_1440min` file equals the maximum of the 24 hourly `MESH_Max_60min` files ending at its stamp on every
cell, so the stamp marks the END of the window (decision log 2026-10-21). That supports the likely cause above
(a window or stamp difference against the Iowa State two-minute build) but does not test it: the 27 cells remain
unexplained. Evidence: `docs/analysis/mesh-window-2026-10/`.

**When:** before the 60-minute product sets a threshold or a window for any decision, or whenever
`mesh60` is rerun.

**Related:** items 205, 206; `docs/analysis/storm-shape-mesh-2026-10/mesh60/summary.md`.

## 212. Documents drifted behind the Constant Contact send-path build

**Status:** resolved 2026-10-14 (found and checked 2026-10-14, after the user asked whether all `.md` files were up to date)

Nothing updates the documents when a migration or a feature lands (item 154 is the same
problem for parking-lot items). The send path was built between 2026-10-05 and 2026-10-13 and most
documents last moved on or before 2026-10-05.

**Fixed 2026-10-14** (`CLAUDE.md` and `database-schema.md` in `081dc39`; the rest in the commit after it).
- `CLAUDE.md`: the Phase 5 paragraph said "No sending code", "`send_log` and `email_templates` are
  empty" and 759 suppressions. Rewritten (the send path, 760 suppressions, 7 rehearsal `sent_emails` rows to test
  addresses); `sent_emails` added to the append-only rule.
- `docs/database-schema.md`: lacked six of the 36 tables (`sent_emails`, `cc_sync_runs`, `cc_sync_conflicts`,
  `cc_status_runs`, `cc_api_calls`, `oauth_tokens`) and `send_log.email_id`, `email_templates.description`,
  `settings.match_max_age_days` and `email_cap_days`. Added.
- `README.md`: said "no sending path exists yet", "100" tests, and that `app` bakes its code into the image (only
  `ingest` does). Corrected, with the test-run instructions (item 171).
- `docs/phases.md`: the Phase 5 section stopped at 2026-10-05; progress to 2026-10-13 added, the old "Not started"
  list marked as of 2026-10-05, and the checklist annotated built, partly built or not built. The MESH note under
  "Not on the roadmap" now cites the 2026-10-13 findings.
- `docs/data-sources.md`: section 4 said the provider was TBD. Rewritten for Constant Contact; section 7 (MRMS
  MESH) added.
- `docs/db-schema-diagram.md`: a send-path section added (`sent_emails` and the Constant Contact tables).
- `docs/schema-review.md`: migrations now listed through 041; table counts and guard-test coverage updated; 034 to
  041 marked as not yet reviewed.
- `docs/hail-consolidated.md`: synced to 2026-10-14 (36 tables, the send path, decisions, traps, sources, file
  layout through `sql/041`). Sections 4, 9 and 12 to 13 were not re-checked.

**Checked and current enough:** `docs/command-ref.md`, `docs/server-setup.md`, `config/README.md`, the
analysis READMEs.

**An idea, not decided:** a test that fails when a table in the database is not named in
`database-schema.md`, like the `tests/test_workstate.py` checks (item 48).

**When:** done; the recurring risk is the idea above, or a sweep after each phase.

**Related:** items 154, 180, 191, 199, 202; decision log 2026-10-06 to 2026-10-13.

## 213. The parking lot's layout does not match its own header

**Status:** resolved 2026-10-28 (parking-lot sweep; header rewritten, two headings added, the permits heading moved to its items)

The header says items are grouped by status: Open, Watch list, the permits workstream, then Closed. In
fact:
- The block under "Open" holds 19 resolved items (16, 19 and 29 among them), 4 dropped, 1 built and 1 closed by decision,
  and the count line under it (49) counted headings, not the statuses it names.
- Items filed after 153 (154 to 212) sit after the permits section, mixing open, built and resolved items.
- The Watch list says "30 items, all `open (watch)`" and has 30, but item 102, also `open (watch)`, sits in the Open block.

The count line was corrected on 2026-10-14 to count by status across the whole file (50, with 213 and 214);
the layout was not touched, and item numbers never change.

**When:** the next parking-lot pass: regroup by status, or change the header to say what the layout is.

**Related:** items 154, 212.

**Resolved 2026-10-28 (sweep), by changing the header and three headings, not by moving items.** A regroup by status
would have moved about 270 items, a very large diff with nothing gained that the status line does not already give.
Found worse than filed: items 154 to 239 sat under the "Deferred workstream: permits" heading, about 2,600 lines above
the permit items, so everything between read as permits work; items 240 on sat after Closed; and four statuses outside
the header's list were in use (`accepted`, `closed`, `merged`, `built`). Done: the header now says the status line is
the authority, lists the statuses in use and where items sit, and gives the grep; the stale count line (63, 2026-10-19)
is replaced with the 2026-10-28 counts; the permits heading and its intro now sit directly above item 70; and two
headings mark the later blocks, "Filed 2026-10-02 to 2026-10-21 (items 154 to 239), any status" and "Filed from
2026-10-21 (items 240 on), any status". Checked that each block holds exactly those numbers. Item numbers and the
headings of items are unchanged, so no reference breaks.


## 214. `sql/guard_test.sql` does not test the guards in `sql/039` and `sql/040`

**Status:** resolved 2026-10-28 (parking-lot sweep; `tests/test_log_guards.py`, uncommitted at the time of writing)

`guard_test.sql` covers `029`, `030`, `033` to `037`, the description rule in `041`, `042` (images and email settings) and `043` (`blocks`). It has no check for
`cc_status_runs_guard()` (`039`: refuses `DELETE`, any change to a finished run, and any change to the identifying
columns of a running one) or `cc_api_calls_guard()` (`040`: refuses every update and delete), and the grant
revocations on both tables are not tested either. The two guards are the same pattern as the tested ones
(`cc_sync_runs`, `cc_sync_conflicts`), so the risk is low, but an untested guard is an unverified claim.

**When:** with the next edit to `guard_test.sql`, and before `039` and `040` are applied to the production box.

**Related:** items 180, 191, 212; `docs/schema-review.md`.

**Resolved 2026-10-28 (sweep), in a different shape from the one filed.** Checked every guard function in
`sql/[0-9]*.sql` against `guard_test.sql` and the Python tests. The trigger above had passed: `guard_test.sql` was edited
five times from 2026-10-21 (`c5e346a` to `b632183`) without 039 or 040. And the gap was not what was filed:
- `cc_api_calls_guard()` (040) **was** tested, in Python: `tests/test_cc_budget.py:90-95`.
- `cc_status_runs_guard()` (039) was tested nowhere.
- `pull_zips_append_only_guard()` (059), filed nowhere, was tested nowhere either.
- The likelihood guards (054, 056) are tested in `tests/test_likelihood_schema.py`; every other guard is in `guard_test.sql`.

`tests/test_log_guards.py` (7 tests) now covers 039 and 059: a running bounce-check run records its outcome; a finished
one cannot change; a running one keeps its id, start time and person; no run can be deleted; `pull_zips` refuses every
update and delete; and `hail_app` cannot delete from either table, update `pull_zips` or truncate either. It runs as
`hail_admin` (the command is in its docstring) in a transaction that is always rolled back; nothing references either
table, so a `restrict_violation` can only be the guard's. Ran 7, all pass; under the standard command (`hail_app`) and
on the host it skips, the pattern of item 241.

**Still true:** before `039`, `040` and `059` are applied on the production box, run this file there with the rest of the
admin-only tests (item 188's setup step).


## 215. mPING is research-licence only; ask before any product use

**Status:** closed 2026-10-28 (developer decision): mPING adds nothing the system does not already have, and its research-only licence rules out product use

mPING's API registration offers one licence type, "Research". The licence text was not read.
This system's use would be commercial (RBI's outreach). The 2026-10-14 assessment used mPING as
research only, and its raw points are kept out of git (`docs/analysis/weather-sources-2026-10/`
README). The maps in that folder and in `docs/analysis/radar-areas-2026-10/` were regenerated without
mPING on 2026-10-14: mPING is used for internal validation only.

The key is in `.env` as `MPING_API_KEY` and `MPING_USER_NAME`. `.env.example` does not list them.

**When:** before mPING enters any product code path, ask mPING (their Contact page) whether
commercial use is allowed, and on what terms. If it is research only, mPING stays a research input.

**Related:** items 7, 210; decision log 2026-10-14.

**Closed 2026-10-28 (sweep, developer decision).** mPING's points add nothing the system lacks (IEM reports,
CoCoRaHS and MESH cover the same ground; item 210's 2026-10-14 assessment), and the research-only licence means it could
not be used in the product anyway. Nothing in product code reads it. The key is still in `.env` (`MPING_API_KEY`,
`MPING_USER_NAME`); it can be removed by hand.

## 216. The territory map draws a fixed 5-mile circle, not the configured radius

**Status:** resolved 2026-10-22 (Phase 5b slice 5; filed 2026-10-14)

`hailsys/web/static/map.js:85` draws every report's circle with a hard-coded `radius: 8046.72` (5 miles).
Both radii are admin settings (`settings.default_zip_radius_miles` and `default_match_radius_miles`,
`sql/020`, each up to 10 miles, match ≤ zip):
- the page fetches its points with `zip_radius_miles` (`views.py`, `map_points`);
- the matcher uses `match_radius_miles` (`matcher.py:100`).

Today all three agree at 5.0, so nothing is wrong yet. **If an admin changes either radius, the map
still shows 5-mile circles**, and a staff member reading the map is told the wrong reach. The code
comment on that line says a pixel-sized marker "would be a lie about how far 5 miles is"; the
hard-coded radius is the same lie in a different form.

**Fix (applied 2026-10-22):** the Territory view sends `match_radius_m` (from `settings.default_match_radius_miles`) as
`data-match-radius-m` on the map, and `map.js` draws every circle from it; with no number it draws none and logs an
error. No hard-coded radius is left in the page. Tests: `tests/test_radar_map_web.py` (a changed setting changes the
attribute) and `tests/js/map_check.js` (the radius used is the one sent, none guessed, no `8046` in the source).

**When:** the next edit to `map.js` (the radar layers planned after Phase 5 will touch it), or before
anyone changes a radius on the admin page, whichever comes first.

**Related:** `sql/020`; decision log 2026-10-13 (UI access point rule).

## 217. The footer phone and the built-in template's links are template content, not settings

**Status:** accepted 2026-10-15

In the block builder (item 203, pieces 2 and 3) the footer's phone number is a setting of the footer
block (default `(303) 750-1900`), so it is not hard-coded in code. The other fixed text of the
built-in template (the `Account/LoginRegister` button address and the birdeye "See more reviews"
address) now lives in the seed `HAIL_ALERT_BLOCKS`
(`hailsys/email/blocks.py`) as block settings. None of these is an admin-page setting.

Accepted: a template author edits them per template in the editor (piece 4). A site-wide change
(RBI's phone or review page moves) means editing each template, saved as a new version.

**When:** a second template needs a different value, or RBI changes the phone or either link: then
decide whether they become `settings` columns with an admin-page access point.

**Related:** item 203; decision log 2026-10-15.

## 218. A broken image address fails a render with a generic error

**Status:** resolved 2026-10-15 (`d780949`; found resolved in the 2026-10-28 sweep)

A block template names images by name (`images['logo']['url']`). `save_blocks` refuses a name that is
missing or retired, and an image in use by an active template cannot be retired (piece 3), so a
missing image should not reach a send. What can still happen: the render fails with only the class
name (`render.render` reports "template could not be rendered (UndefinedError)" on purpose, because
the message can quote context values), so the cause is not visible.

**When:** piece 4's preview: show the real cause (which image name is unavailable) in the preview,
which does not send, rather than the generic message.

**Related:** items 203, 202; `hailsys/email/render.py`.

**Resolved 2026-10-15, recorded 2026-10-28 (sweep).** The preview names the cause, as the **When** asked:
`_missing_images` in `hailsys/email/preview.py:17-25` reports "The image <name> is not available. Add it under Email
images on the admin page, or it has been retired." Tested in `tests/test_emailtpl.py:384` and
`tests/test_emailconfig.py:80`. At send time the render still reports only the class name, on purpose (see above).

## 219. Saving a template and retiring an image in the same instant can slip past the guard

**Status:** accepted 2026-10-15

`save_blocks` checks that its images are active, and `set_image_active` checks that no active block
template uses the image, but neither holds a lock across the other. If an admin saves a template that
uses an image while another admin retires it, both checks can pass, and the template then names a
retired image. The failure is loud, not silent: every email of that template fails to render and is
skipped as "unrenderable" (ids only), and the template's preview shows the error.

Closing it: `save_blocks` takes `FOR SHARE` on the image rows it uses, and `set_image_active` takes
`FOR UPDATE` on the image row before its template check.

**When:** more than two people edit templates and images at once, or a template ever fails to render
because of a retired image.

**Related:** items 203, 218.

## 220. Move the built-in `hail_alert` from its files onto blocks

**Status:** open (filed 2026-10-15)

The built-in template still renders from `hailsys/email/templates/hail_alert.html` and
`hail_alert_subject.txt`, and `ensure_current` saves it on the first send. `HAIL_ALERT_BLOCKS`
builds the same email, and the golden test (`tests/test_email_blocks.py`) requires identical
output in four situations. Leaving the file-based path alone kept the rehearsed send path
unchanged while the builder was built.

**When:** after the first production send, once the editor has been used for a real template.
Then retire the files: the built-in becomes a saved block template, and `load_files`,
`TEMPLATE_NAME`'s special case and the "file_changed" badge go.

**Related:** items 202, 203; decision log 2026-10-15.

## 221. The template editor needs a cosmetic pass

**Status:** resolved 2026-10-16 for the first pass (`7bb85d1`); filed 2026-10-15, after the developer's
click-through of piece 4: "everything seems to work in the UI, it'll need to be cleaned up a bit
cosmetically, but it's a good start". The developer called it "really 'programmer friendly' not user
friendly" and asked for the preview beside the form.

Piece 4 was built for function, with the site's existing styles and a handful of new classes
(`.tpl-*` in `style.css`). Known roughness:
- the editor is one long page of plain fields: 17 blocks of the built-in template stack with no way
  to fold them;
- labels and help text are bare, and the system blocks (headline, greeting, storm panel, listings)
  are only marked by a dashed border and a note;
- Save appears only at the foot of the blocks and after the preview;
- the preview sits below the form, so a change is made in one place and seen in another;
- the list page has two small text links (Edit, Retire) and no sorting.

**Resolved 2026-10-16 (first pass).** Two columns, the form on the left and the preview on the right,
sticky and stacking below 1100 px; a sticky action bar with one Save, Show preview and the test send;
a collapsible formatting guide; the storm blocks and the divider as one-line rows; a summary in each
block's heading; small settings side by side; button-styled links on the list page. Not done: folding
blocks, sorting the list.

**When (the rest):** the developer said he would use the editor and give more feedback; revisit then,
and before the editor is shown to anyone but the developer.

**Related:** item 203; decision log 2026-10-15 (piece 4), 2026-10-16 (piece 5).

## 222. The editor's JavaScript is checked in a container, not in the normal test run

**Status:** resolved 2026-10-29

The host and the `web` image have no Node. `hailsys/web/static/templates.js` is therefore not run by
`python -m unittest discover`. Its behaviour is checked by `tests/js/templates_check.js` (57 checks
against a fake page), run in a throwaway `node:22-alpine` container:
`docker run --rm -v ./hailsys/web/static:/s:ro -v ./tests/js:/t:ro node:22-alpine node /t/templates_check.js`.
The Python suite checks only that the script's ids, selectors and header match the page and the server.
A change to `templates.js` that is not followed by the container run is unchecked.

**When:** `templates.js` is 198 lines after the toolbar (2026-10-16). Before it grows past about 200,
decide whether to split it (the toolbar is separable) or to add a Node step to the normal test run.

**When:** if the script grows past about 200 lines or a second script appears, add Node to a test image
and run the JS check from the normal suite.

**Related:** items 203, 221; decision log 2026-10-15 (piece 4).

**Resolved 2026-10-29.** The trigger was met: a second script appeared (`tests/js/map_check.js`, 2026-10-22).
Node is in a test image now, not in the server's. `docker/app.Dockerfile` has two stages, `app` (what `web` and
`app` build, `target: app` in `docker-compose.yml`) and `test` (`app` plus Debian's `nodejs`, v20.19.2). A `test`
service under the `test` profile builds the `test` stage, with `web`'s environment and read-only mounts of
`hailsys`, `scripts`, `tests`, `systemd` and `planning`. Both checks take the static folder as an optional
argument (default `/s`, so the `docker run` commands still work). `tests/test_js_checks.py` runs every
`tests/js/*_check.js` and fails on a non-zero exit; without Node it skips and says where to run it. Checked:
65 and 57 checks pass both ways, a wrong folder fails the check, the host skips. First full run: 2,623 tests, 120
skipped, 256 errors, all item 241's. Commands: `README.md` (Tests) and `docs/command-ref.md` (Running the tests).

## 223. The test send's hourly limit can be passed by two clicks in the same instant

**Status:** accepted 2026-10-15

`testsend.send_test` counts an admin's tests in the last hour, commits (so no transaction stays open
across the Constant Contact calls), and only then makes them. Two requests at the same instant can both
read a count of four and both go on, so six tests are possible instead of five. Closing it needs a lock
held across the check and the log row, which would mean holding a transaction open over HTTP calls.
Accepted: the recipient is always the clicker's own address, so the cap guards against a stuck button
or a loop, not against abuse of someone else's inbox.

**When:** if the cap ever protects anything other than the admin's own inbox (for instance, if a typed
recipient is ever allowed), or the call budget is found to be spent by test sends.

**Related:** item 203; decision log 2026-10-15 (piece 6).

## 224. An old git stash is the only record of two backfill fixes

**Status:** resolved 2026-10-30

`git stash list` holds `stash@{0}: On main: pre-merge 2026-09-09: dup backfill fixes + test typo fix`:
changes to `scripts/iem_backfill.py` (about 20 lines) and `tests/test_iem_parse.py` (one line). Nothing
in the parking lot or the decision log mentions it, and a stash is not part of the repository's
history. It was noticed on 2026-10-15 and mentioned in chat twice before this entry, which is not a
record. Whether the fixes were later made another way is not known.

**When:** at the next work on the IEM ingest or backfill: read `git stash show -p stash@{0}`, apply the
parts still wanted as a commit, then drop the stash.

**Related:** `scripts/iem_backfill.py`, `tests/test_iem_parse.py`.

**Resolved 2026-10-30.** The stash held nothing unique: its `scripts/iem_backfill.py` is identical to commit `f6c25f5` and
its `tests/test_iem_parse.py` to `3cf6848`, both 2026-09-09. None of the old misspellings remain in `scripts/`, `hailsys/` or
`tests/`. Stash dropped; nothing applied.

## 225. The editor's formatting toolbar needs JavaScript

**Status:** accepted 2026-10-16

The B, I, Colour, Link and Insert field controls above the rich text boxes are hidden until
`templates.js` adds the class `js` to the form (`.tpl-toolbar` is `display: none` without it). With
JavaScript off, or if the script fails to load, the editor still works: the boxes take the typed tags
and the guide above the form lists them. Only the buttons are missing. Also, the toolbar edits the box
at the browser's last cursor position, so a box that was never clicked takes the edit at its start.

**When:** if anyone who edits templates turns out to use the editor without JavaScript, or the cursor
position proves confusing in use.

**Related:** items 203, 221, 222; decision log 2026-10-16.

## 181. Constant Contact behaviours to verify before the send design is locked

**Status:** resolved (residuals) 2026-10-07. Residual: the paid-account checks, item 183. Status reworded 2026-10-28 (sweep); it read "spike done 2026-10-07; paid-account checks remain (item 183)"

Not established by the documentation read on 2026-10-06 (one page returned a 404):
- does the unsubscribe footer get added to custom-code HTML sent through the API,
  or must the HTML carry the tag (and does the API send carry a `List-Unsubscribe`
  header, item 178)
- what happens when a contact who previously unsubscribed is added or re-added
- limits on the number of campaigns, and whether API-created campaigns can be
  removed (each realtor-send is its own campaign)
- that a custom-code (format 5) activity is accepted on a trial account
- that `from_email` and `reply_to_email` must be verified, and the error when not
- how many API calls one recipient really costs
- the trial's send cap (about 100) and length (14 or 30 days)
- what differs on a paid account, which production will be

**When:** the spike, build step 0: a throwaway script sends a few messages to
addresses we own, and the answers are recorded here. Repeat on the production
account once it exists.

**Answers from the spike, 2026-10-07** (`scripts/cc_spike.py`, dev trial; the account
address `justyn@roofbrokersinc-weather.com` is CONFIRMED with roles DEFAULT_FROM and
REPLY_TO):
- `POST /emails` with `format_type` 5 HTML is accepted with no unsubscribe tag and no
  physical address, and answers 200 with TWO activities, `primary_email` and
  `permalink`. Select by `role`, never by position.
- `PUT /emails/activities/{id}` with `format_type`, `from_name`, `from_email`,
  `reply_to_email`, `subject`, `html_content` and `contact_list_ids` returns 200.
  `GET` on an activity does not return `html_content`: keep what we rendered.
- `POST .../schedules` with `"scheduled_date": "0"` answers 201 `[]`; the status was
  `DONE` within moments for a list of one.
- Constant Contact adds the footer itself to custom HTML: the account's physical
  address, Unsubscribe, Update Profile, and a "Trusted Email from Constant Contact"
  badge (trial; check the paid account).
- `POST .../tests` answers 204; test sends and drafts did not move the trial counter.
  One real recipient used one send (99 to 98).
- One realtor-send took about 6 calls. Documented limits: 1,000 lists per account,
  50 lists per contact, 4 requests per second, 10,000 per day.
- `POST /contacts/sign_up_form` creates a contact with `permission_to_send:
  "explicit"` on its own; see item 182.

**Still open:** `POST /contacts` (permission values, behaviour on an unsubscribed
address); adding an existing active contact to a list; deleting lists and campaigns;
our own plain-text part (read the full `text/plain` of a delivered message; the
first paste was truncated); personalization tag syntax; whether a list containing an
unsubscribed contact is skipped at send time; `GET /contacts?status=unsubscribed`
pagination and an `updated_after` filter (for item 182's sync); paid-account
differences.

**Spike results, final (2026-10-07).** Adds to the answers above:
- **Adding a person.** `POST /contacts` creates only: 201 for a new address, 409
  ("Email already exists for contact <id>") for an existing one, including an
  unsubscribed one, which stays unsubscribed. It accepts `permission_to_send:
  "implicit"` and records it as such (`opt_in_source: "Account"`), and the 201 includes
  `list_memberships`, so create and join are one call. `sign_up_form` stamps `explicit`
  and re-subscribes (item 182).
- **Existing active contact.** `POST /activities/add_list_memberships` with
  `{"source": {"contact_ids": [...]}, "list_ids": [...]}` answers 201; it is a bulk
  activity (`GET /activities/{id}`, `state` `initialized` then `completed`). Done in the
  same second for one contact; the docs say 30 seconds to 15+ minutes at volume. It
  does not touch `permission_to_send`.
- **Implicit contacts are delivered**, with the same aligned DKIM, DMARC pass and
  one-click `List-Unsubscribe` as explicit ones. The plain-text part is generated and
  complete (the table is flattened to one line). `[[trackingImage]]` becomes a
  per-contact pixel; the unsubscribe link and headers carry the contact id
  (`X-CTCT-ID`) and the activity id (`X-Campaign-Activity-ID`).
- **Unsubscribe feed.** `GET /contacts?status=unsubscribed&limit=N` lists them (address,
  `opt_out_date`, `opt_out_source`); `updated_after` works (a time after the opt-out
  returns none). It filters on the contact's `updated_at`, so use an overlap.
- **Per-send reports.** `GET /reports/email_reports/{activity}/tracking/bounces` (codes
  B, D, F, S, V, X, Z) and `.../tracking/optouts` (an event log, minute resolution, one
  entry per click) work for `primary_email` activities.
- **Deletes.** `DELETE /emails/{campaign_id}` answers 204 for a draft AND for a sent
  campaign. `DELETE /contact_lists/{id}` answers 202 with an activity (asynchronous);
  the contacts remain. Constant Contact is therefore not our record of what was sent.

## 182. Constant Contact's API re-subscribes an unsubscribed contact: read before write

**Status:** resolved 2026-10-12 (`2884880`, `497d9a7`; route tests 2026-10-12). The optional nightly timer is dropped as not needed while every send syncs first. Status reworded 2026-10-28 (sweep); it read "built and wired (checked 2026-10-12); only the optional nightly timer is not built"

Observed in the spike. After a contact clicked Unsubscribe, `GET /contacts` showed
`permission_to_send: "unsubscribed"` with `opt_out_source`, `opt_out_date` and no list
memberships. A later `POST /contacts/sign_up_form` for the same address answered `200
"updated"` and the contact was `explicit` again, on the list, with a new `opt_in_date`;
nothing asked the person. Constant Contact's documentation says the same ("even if a
contact is currently unsubscribed, POST /contacts/sign_up_form may set the contact's
email permission policy as having given you explicit permission") and warns that opting
a contact back in without their own action violates anti-spam and telemarketing law.
`sign_up_form` also stamps `explicit` on every new contact it creates, which is an
attestation by us (item 179).

**Rules:**
1. Never call `sign_up_form` for an address without first reading its state. If it is
   `unsubscribed`, do not add it; record it in `dnc_list`.
2. Prefer `POST /contacts` for new contacts: the docs say it returns 409 when the address
   already exists. Its `permission_to_send` values and its behaviour for an unsubscribed
   address are not documented; test them (item 181).
3. Pull Constant Contact's unsubscribes into `dnc_list` BEFORE building a send list or
   adding anyone. Read-only toward Constant Contact; the only write is `dnc_list`.
   Run it on demand at send time (mandatory, inside the click) and from an admin button.
   A nightly timer in front of that is optional and only narrows the window further.
4. Refuse a send when the last successful sync is older than a set limit.

**When:** before the first send, with item 129's fresh export; the sync is a build step
of its own.

**Decided and built 2026-10-07 (`2884880`).** `hailsys/constantcontact/unsubs.py` and
`sql/035` (`cc_sync_runs`). Answers to the open design questions: an address that is
unsubscribed in Constant Contact but whose `dnc_list` row an admin removed is a
**conflict**: counted, reported, never undone (the read-before-write rule still blocks
that person); the sync runs **inside every send click and a failure stops the send**, so
rule 4's age limit is replaced by that; `added_at` takes Constant Contact's opt-out date,
as the DNC importer does with its source's date. Incremental pulls use the last good run's
start minus one day. Still to do: the Admin button and last-good-sync line, the call from
the send path, and the optional nightly timer with its own `hail_sync` role (item 168).

**Checked 2026-10-12: all but the timer is built and in use.** The **Sync unsubscribes now**
button, the last-good-sync line, the latest failed run and the conflicts table are on the
Constant Contact page (`/cc/`, `hailsys/web/cc.py`, admin only). `run_send` and `run_resume` both
sync first and stop on failure; `queue_batch` refuses unless the sync finished OK just before; a
contact unsubscribed in Constant Contact is skipped at queue time and again at delivery. The one
gap found was that `POST /cc/sync` had no tests; `tests/test_cc_sync_route.py` (11 tests, the sync
always stubbed; four mutation checks, all caught) now covers it. The optional nightly timer and its
`hail_sync` role are **not built, and not needed** while every send syncs first.

## 183. Constant Contact behaviours to verify on the paid production account

**Status:** open

The spike ran on the free trial (item 181). What may differ on the paid account that
production will use, to check when it exists and repeat the relevant probes there:
- the "Trusted Email from Constant Contact" badge in the footer (trial: present)
- API and send limits (trial: about 100 recipients in total)
- the physical address in the footer comes from the account profile; confirm it is
  RBI's and where it is edited
- paging of `GET /contacts?status=unsubscribed` beyond one page (not exercised)
- bulk-activity and list-delete timing at real volume (docs: 30 seconds to 15+ minutes)
- that the CNAME self-authentication and the `ctct1` DKIM alignment carry over to the
  production sending domain (item 96)
- the plan's contact cap and monthly send limit, against the real contact count (see "Plan tier" below)
- whether API and OAuth access, and the 10,000-calls-a-day limit the send engine stops at
  (item 191), are the same on the plan chosen; the reset time of that limit is still unverified
- whether unsubscribed contacts count toward the plan's contact cap (we hold 760 suppressions)

**Plan tier (considered 2026-10-15, not yet chosen).** Constant Contact is used here as a
delivery pipe through the API: the template builder (item 203), eligibility, suppression
(`dnc_list`) and sending (`/send`) all live in this system, so the plan's editor, automation,
segmentation, social, SMS, ads and events features go unused, and nothing may send
automatically. Lite (about $10.20/month: 5,000-contact cap, sends of 5 times the contacts per
month, 2 users) covers one developer and one sender. The deciding number is contacts. Item 121
measured 3,259 distinct agents over a six-week HAIL window (1,415 from one storm), so a busy
season could pass Lite's 5,000 cap. Standard (about $29.75/month) has no cap. The prices and
limits above come from Constant Contact's pricing page as pasted on 2026-10-15; they are not
verified against the account. Start on Lite only if the contact count the send path actually
creates in Constant Contact stays under 5,000; otherwise start on Standard.

**When:** when the production account is created, before the first production send. Choose the
plan after counting contacts, and confirm the API and call-limit bullets above before paying.

**Update 2026-11-04 (developer):** waits on the sending domain (item 96); the paid account is set up once the domain is decided.

## 184. A one-character typo in the API throttle hung a request; no test ran its arithmetic

**Status:** resolved 2026-10-07 (`497d9a7`)

Found 2026-10-07 on the first click of "Sync unsubscribes now": the request took 30
seconds, gunicorn killed the worker ("WORKER TIMEOUT"), Cloudflare showed an Internal
Server Error, and the run row was left `running` with nothing fetched. Cause, in
`hailsys/constantcontact/api.py`: `wait = MIN_INTERVAL = (time.monotonic() -
_last_request)`, where the second `=` should have been `-`. `_last_request` starts at
0.0 and `time.monotonic()` is the host's uptime (688,711 seconds, about 8 days), so the
first request tried to sleep for the uptime. The tests had patched `MIN_INTERVAL` to 0
and `sleep` out, so the throttle's arithmetic never ran; the same gap hid a dropped
`raise` for an unexpected success status in `request()`. Both are fixed, with
`ThrottleTest` (three cases with a faked clock) and a 206 test. Also found in the same
pass: `unsubs._record` returned `None` for an ordinary already-present address after an
indentation slip, which the new database test caught.

**The lesson recorded:** a test that mocks away the thing it names does not test it.
The run table did its job: the orphaned `running` rows were closed as abandoned by the
next run, and no `dnc_list` row was half-written.

**When:** nothing open. Applies to any new helper that sleeps, retries or reads a clock.

## 185. The sync runs inside the web request; its failure log carries the exception text

**Status:** accepted 2026-10-07

`POST /cc/sync` runs the whole sync in the request. gunicorn kills a worker at 30
seconds; a first full pull at the dev size takes about a second, and production's
roughly 600 unsubscribed contacts is two pages of 500, so it should stay well inside
that, but this has not been measured at production size. A killed request leaves the
run `running`, which the next run closes as abandoned and which holds no lock (the
advisory lock dies with the connection). Separately, an unexpected exception in the route
is logged with `logger.exception`, which writes the exception's message. Nothing we
raise carries a token (messages are fixed text), but a library error could in principle
carry data. Accepted: full tracebacks for truly unexpected failures are worth more than
the risk, and the route shows the admin only a generic message.

**When:** if a sync ever takes more than about 20 seconds, or when the nightly worker
exists (item 168), move the run to a background thread with a progress line, as pulls do.

## 186. A test email whose link pointed at an `azurewebsites.net` preview host was not delivered

**Status:** resolved by decision 2026-10-07 (circumstantial: one trial)

Found 2026-10-07 while adding a "Schedule a new inspection" link to the email template. A
test send identical to one that had arrived, except for a new link to
`roofbrokersinc-preview.azurewebsites.net/Orders/Create`, was accepted by Constant Contact
(204) but never reached the inbox. The same email with that link pointed at
`www.roofbrokersinc.com` ("test B") arrived. `azurewebsites.net` is a free hosting domain that
spammers use heavily, so filters, Constant Contact's or Gmail's, treat links to it with
suspicion. It is one trial with one difference between the two messages; which system dropped
the first was not determined. The production site serves the same page
(`www.roofbrokersinc.com/Orders/Create` redirects to the login page and returns to Orders/Create
after sign-in).

**Rule:** no `azurewebsites.net` (or other free-hosting) links in outgoing mail. The template takes
the link as a setting (`schedule_url`); the value is `https://www.roofbrokersinc.com/Orders/Create`
in dev and production alike. A 204 from a test send means accepted, not delivered.

**When:** before the first real send, send one message containing every link in the final
template to a Gmail inbox and confirm it arrives.

**Update 2026-10-15.** The editor's test send (item 203, piece 6) now does this in one click. A test of
the built-in template's content reached a Gmail inbox the same day (accepted by Constant Contact at
22:10 UTC, in the inbox, not spam). **Links, 2026-10-16:** the developer followed the links in that message and reported that they work.
Repeat the test send for any new template, and send one with its final links, before the first real send.

## 187. The send list ignored `listing_freshness_days`; a send needs a fresh RentCast pull first

**Status:** resolved 2026-10-08 (`943650d`, the `stale_listing` rule; checked 2026-10-13). A real send
still needs a fresh RentCast pull for the storm first, by design; the send screen counts the
dropped listings under "RentCast has not seen the listing recently (pull again)"

Found 2026-10-08 while adding the eligibility settings (`sql/038`). `sendlist.py` (commit
`33a1c4d`) kept every listing with `list_status = 'Active'`. That column stays `Active`
indefinitely for a sold listing (`sql/028`'s own comment), so it does not say the listing is
still on the market. `settings.listing_freshness_days` (7) exists for this and nothing read it
for sending (item 140 is the match-page half). The rule is `stale_listing`: a listing whose
`list_last_seen` is NULL or older than that many Denver days before the send is dropped,
counted after `inactive_listing`.

**Consequence found with it:** on 2026-10-08 the 656 listings matched to the 2026-09-22 storm
were last seen between 09-21 and 09-29 (591 on 09-29). With a 7-day threshold **all of them
are stale**. That is the intended design (pull, then send within a week), but it means a real
send needs a new RentCast pull for the storm first, which costs requests (item 50 quota), and
the send screen must say "N listings dropped as stale; pull again to refresh them" rather than
show an empty list with no reason.

**When:** with the send screen; the rule itself is built first.

## 188. `sql/038` (storm age limit, email cap) is applied to `hail-dev` only

**Status:** resolved 2026-10-29

`match_max_age_days` (30) and `email_cap_days` (14) were added to `settings` and
`settings_history` on 2026-10-08, with the settings trigger re-created (`sql/038`, commit
`3b91ae4`). Applied to `hail-dev`. The production OptiPlex is not racked and has none of the
Constant Contact migrations either (034–037). The schema docs do not describe 038's columns
(item 177).

**When:** with the production build; apply 034–038 in order and run `sql/guard_test.sql`.

**Widened 2026-10-28 (parking-lot sweep).** The scope is the whole schema, not 034–038: production is now
`rbi-hail01` on the HP ProDesk (`pve-prod01`; decision log 2026-10-20, which also says to read "OptiPlex" in older
entries as the production box), and it has no database at all. **And the setup doc would load the dev test rows.**
`docs/server-setup.md:131-137` says "Apply every file in `sql/`, in numeric order … continue through the
highest-numbered file in `sql/`", but `sql/` also holds seven files that are not migrations: six dev-only seeds
(`dev_rehearsal_seed.sql`, `_2` to `_5`, `_zone`), each inserting realtors with the developer's `+t` test addresses and
fake listings and matches and each headed "Never run on production", and `guard_test.sql` (rolls itself back,
harmless). Read literally, or turned into a `for f in sql/*.sql` loop, the steps apply the seeds too, and once a send
runs those rows are tied to the append-only `send_log`. `docs/schema-review.md` already says `sql/[0-9]*.sql`;
`server-setup.md` does not.

**Fix (docs):** in `server-setup.md`, say "apply `sql/[0-9]*.sql` in order", name the files that are left out, and add a
`sql/guard_test.sql` run after the last migration. **When:** before `rbi-hail01` gets a database.

**Resolved 2026-10-29.** The production build applies every migration with `scripts/migrate.sh --apply` (item 277),
which covers the original `034` to `038` gap and the widened whole-schema scope, and records each file.
`docs/server-setup.md` (Database Migrations) now says so, and names the files in `sql/` that are not migrations and are
never applied on production (`guard_test.sql`, the six `dev_rehearsal_seed*.sql`); the script's `NNN_name.sql` rule
leaves them out as well. **The fix above is corrected on one point:** `guard_test.sql` is not run on production. It
takes its rows from existing users, realtors, matches and a suppression, so it stops at its first insert on an empty
database, and those rows are what must not go there. Instead `server-setup.md` says to run it on a throwaway build of the
same files and diff that schema with production's (`docs/schema-review.md` §1).


## Deferred workstream: permits

*Items 70–82, 97 and 98, all gated on item 70 ("until the system is running"); item 74 is resolved and sits in the Closed section. 14 items here. A future workstream, not a backlog.*

## 70. Permits as a source — corroboration first, roof age later

**Status:** open (parked) — until the system is running

Open-data roofing permits exist for Aurora, unincorporated Adams and
unincorporated Douglas, and each surges after a known hail day
(`docs/data-sources.md` §5). First use is internal corroboration: ranking,
confidence and what the UI shows a sender. "No roof permit on record since
<date>" comes later, if ever, and only where the jurisdiction's records go
back that far. Never "your roof is X years old" (decision log 2026-09-23,
the claim rule). Items 71–84 are the prerequisites and follow-ons.

**Commercial aggregators (noted 2026-10-08; PermitStack read from its public pages, not tested).**
**Shovels** is from research outside the 2026-09-23 session and not re-verified: free tier 1 year
of history, 10 results per query, no downloads; Basic $599/month for full history; updates on the
1st and 15th; its jurisdiction CSV was a dead end. Coverage of our 82 issuers, roofing
identification and terms were never checked. **PermitStack** (permit-stack.com; permitstack.com is
an unrelated California firm), read 2026-10-08 from its home and coverage pages: REST API with SDKs
and bulk city CSVs; claims 110M+ permits, nightly refresh; each permit auto-classified into one of
20 categories (roofing is one); fields seen are `permit_number`, `category`, address,
`estimated_value`, lat/lon, full-text search of descriptions, contractor (phone/email on
Developer, $79/month, and up); **no material field shown**. Plans: Free 100 requests/day and the
last 30 days only; Indie $29; Developer $79 (10,000/day, 50,000-row CSV); Business $149; bulk city
CSVs $39-$349 one-time. Redistribution or bulk delivery needs a custom Enterprise plan; terms text
not read. Colorado coverage (28 rows, data through 2026-10-07): PPRBD, Denver, Boulder, Douglas,
Arvada, Westminster, Aurora, Centennial (access blocked), Parker, Adams, Weld, Fort Collins;
Lakewood and Thornton absent; Longmont and Larimer thin. It overlaps the open-data sources already
graded; its additions are the grade-C cities (Denver, Arvada, Westminster, Weld) and perhaps
coordinates for PPRBD. Neither aggregator is chosen or ruled out.

**What our own open data says about the roof** (scan of the 2026-09-23 snapshots, read-only):
Douglas `DESCRIPTION` is a material category on 90% of 75,703 roofing permits (composition 65,767;
tile/slate 1,157; metal 1,100; built-up 286; membrane 209; wood 63), `JOB_VALUATION` on 72,965,
`SCOPE_OF_WORK` empty. Aurora's free-text description names a material or method on 35,057 of
36,634 (often with squares, e.g. "REROOF WITH EPDM 220 SQS"), `valuation` on 36,628. Adams'
description names a material on about 9,075 of 16,672 (some say Class 4 impact shingles), no
valuation. Free text is typed by contractors and unchecked, so it needs parsing and is
incomplete; the claim rule still applies (permits never become "your roof is X years old").

**PermitStack tested on its free tier, 2026-10-08** (about 18 of 100 daily requests; results in
`data/research/permitstack_trial_2026-10-08/`, gitignored: `jurisdiction_summary.csv` and
`sample_roofing_records.csv`, 500 records). Sample = 50 roofing permits per jurisdiction from the
last 30 days (page size is capped at 50).
- **Terms (section 4):** commercial use allowed ("any lawful purpose"); results may be stored and
  cached indefinitely; no attribution; barred are reselling the data as a dataset or competing
  API and bulk-downloading the whole database; exports never carry owner names or mailing
  addresses. Nothing on outreach either way (ask support@permit-stack.com if it matters).
- **Fields:** permit number, status, address, `description_raw`, `estimated_value`, filed, issued
  and completed dates, `contractor_name`, lat/lon with `location_source`. **No material field:**
  `enrichment.materials` was empty on every record (450 records, 54 with an enrichment object at
  all). Material exists only as description text.
- **Per jurisdiction (description / value / contractor / lat-lon of 50; roofing permits in all
  history):** Douglas 50/50/0/50 (material category on all 50; 75,787); Centennial 50/50/0/50
  (material words on 37; 51,505); Parker 50/0/0/47 (26; 4,521); Adams 50/0/0/21 (19; 16,459);
  Westminster 50/0/50/45 (11; 38,678); Arvada 50/50/50/50 (10; 45,317); Boulder 50/0/48/50 (2,
  "Roofing Replacement Permit"; 28,382); **PPRBD 50/50/49/50 (6; 373,187), coordinates derived,
  description only "REROOF"**; Denver 1/1/0/50 (bare address and filing date; 51,383); Fort
  Collins 0/0/49/48 (26,732). Weld has 0 roofing permits classified, Colorado Springs 0, Larimer
  2; Lakewood and Thornton are not covered.
- **Free tier shows the last 30 days only** (403 `feature_locked` for older dates; Indie $29/month
  unlocks history). Rate limit 30 requests/minute, 100/day. `state=` is ignored by the
  jurisdictions list (995 rows nationwide, 27 in Colorado).
- **Judgement:** no better than our open data for material; its value is coverage. It adds PPRBD
  with coordinates (the free PPRBD export had none), Centennial, Arvada, Westminster and Parker.
  Douglas, Centennial and Parker carry the most material text.

**Denver tested for later fill-in (2026-10-09, 3 requests):** 50 roofing records each from 14 Sep,
24-26 Sep and 6-7 Oct are equally bare. Status advances (15 of the 50 sampled from 14 Sep are FINAL), but
description, value and contractor stay empty on `ROOFSIDE` permits. The two records with a
description were not reroofs (a pergola, roof framing repair) and matched the roofing category
only by type. So the gap is in what Denver publishes, not in timing; PermitStack cannot add what
the source lacks. Only the last 30 days could be tested.

**Still unverified:** history depth and whether older records carry richer descriptions (needs a
paid month, Indie $29), contractor contact details (Developer, $79), and Shovels (not tested).

**A per-address lookup: the routes to a permit (discussed 2026-11-24; options, not a decision).** The idea: a user
enters an address, the system answers from the bulk pulls where it holds them, and otherwise asks the jurisdiction.
Grades are from `docs/data-sources.md` §5, "Viability of all 82 issuers".
1. **Local, from bulk pulls.** The 3 A and 7 B issuers, about 44% of coverage area. Cheap and fast; most are ArcGIS, so
   one client with a field map per issuer covers them (not PPRBD or Parker).
2. **Live query of the jurisdiction.** Easy for ArcGIS sources (they take a per-address query), but those are the ones
   already held in bulk. The 59 C issuers are on portals built for people (Accela, SAFEbuilt, eTRAKiT, OpenGov and a
   dozen others), so a live query means a scraper per platform: it breaks when a vendor changes a page, some portals use
   logins, CAPTCHAs or session state, and their terms often bar automated access (item 72). **Middle ground:** for a C
   issuer, show the issuer's name and a link to its portal search and let a person look. An honest "not held, look
   here", and nothing to break.
3. **Paid.** PermitStack's per-address API ($29-79/month; terms allow commercial use and caching) adds Arvada,
   Westminster, Centennial, Parker and PPRBD with coordinates; not Lakewood or Thornton, and Denver's records are bare.
   PPRBD's own bulk files are $19.95/month. Shovels ($599/month) untested. None covers the big unincorporated counties
   well.
4. **CORA requests.** A history snapshot per jurisdiction, repeated to stay current. Slow, possibly with fees, one
   request per jurisdiction: worth it for a few that matter most, not for 59.

**Suggested if picked up:** 1 for A and B, PermitStack for the C cities it covers, the link-out for the rest; no
scrapers. Item 73 (RBI's business map) comes first: if RBI's work is mostly PPRBD, Aurora and Douglas, the C gap matters
far less than 55% of area suggests. **Before building:** it is parked (this item), so it needs its own decision-log
entry, as item 190 step 1 had; and the use needs naming first. For outreach the claim rule limits permits to internal
confidence; for the office (item 190's use: who issues, what is on file) the jurisdictions that matter and the freshness
needed may differ.

**When:** parked until the system is running. If permits are pursued, the cheapest next test is one
Indie month to check history depth for PPRBD, Arvada, Westminster and Centennial, and to see
whether older Denver records have descriptions. Check Shovels the same way.

## 71. Records (CORA) request to Aurora for full roofing-permit history

**Status:** open (parked) — gated on item 70 ("until the system is running")

Aurora's open-data permits start 2021-09-24, which looks like a rolling five
years. A raw snapshot was taken 2026-09-23 (`data/raw/permits/aurora/`) so
nothing more drops off unseen, but anything older than the window needs a
Colorado Open Records Act request. Whether the window really rolls is still
unconfirmed: re-check the earliest `InDate` on a later day.

**When:** only if roof age (item 70's later half) is pursued.

## 72. Commercial-use terms for permit data

**Status:** open (parked) — gated on item 70 ("until the system is running")

Aurora publishes a disclaimer with an indemnity clause and no licence grant.
Adams and Douglas publish no terms at all. Whether RBI may use permit data
commercially is a question for RBI's attorney, or for each jurisdiction.

**When:** before permit data appears in anything agents see.

## 73. RBI's business map, to set the permit-adapter order

**Status:** open (parked) — gated on item 70 ("until the system is running")

The top-three ranking used in the 2026-09-23 research counted stored
`properties`, which reflects which 5 zips had been pulled, not where RBI
works. By area, unincorporated El Paso, Weld and Adams lead. The build order
should follow where RBI actually wins work.

**When:** before any permit adapter is built.

## 75. Correction and override table for jurisdiction

**Status:** open (parked) — gated on item 70 ("until the system is running")

Three known cases where the polygon answer is not the whole answer:
- The Hudson source error `03782` → `37820` (decision log 2026-09-23).
- Municipalities that contract their building department out to the county
  or a regional office.
- El Paso, which may have a regional building issuer (unverified).

A table applied on read keeps each correction visible and attributable, and
survives a reload. A fix inside the loader would be silently re-applied, or
silently lost.

**When:** before address search states jurisdictions.

## 76. DOLA boundary lag and refresh cadence

**Status:** open (parked) — gated on item 70 ("until the system is running")

DOLA republishes nightly, but that only dates the publish. How far behind
the real annexations it runs is measurable from the newest `cl_re_date` in
the 1,911-row `Municipal_Boundary` layer. Settle how often
`fetch_municipal.py` + `load_municipal.sh` should run.

**When:** before address search states jurisdictions.

## 77. Near-boundary confidence flag

**Status:** open (parked) — gated on item 70

Flag an address whose point sits close to a municipal boundary:
`ST_Distance` on geography to the nearest boundary, starting at a ~30 m
threshold and tuned against real misses (item 78). Geocoded points and
boundaries each carry error, and an answer 10 m from a line should say so.

**When:** with address search. **Depended on item 23** (geocoding), which
resolved 2026-10-01: `/search` geocodes through Census, so the point exists.

## 78. Jurisdiction accuracy test against the permit datasets

**Status:** open (parked) — gated on item 70

The downloaded permit datasets say which department issued each permit, so
they serve as ground truth. Run our address → point → jurisdiction path
over their addresses and count disagreements. This is also what tunes item
77's threshold.

**When:** with address search. **Depended on item 23** (geocoding), which
resolved 2026-10-01. The points are interpolated along the street, accurate to
roughly a block (decision log, "Address search").

## 79. County assessor parcels as a geocoding-free upgrade

**Status:** open (parked) — gated on items 77 and 78

A parcel polygon places an address in a jurisdiction without an
interpolated point. Whether the counties publish parcels openly has not been
checked. `Colorado_Public_Parcels` on gis.colorado.gov exists but was not
examined.

**When:** only if near-boundary misses (items 77, 78) prove common.

## 80. Adams keyword precision; Douglas missing coordinates

**Status:** open (parked) — gated on item 70 ("until the system is running")

**Adams:** after 2016, roofing is mostly identified by keywords in
`Description` with a blank `TypeOfWork`. That filter (16,368 hits) has not
been checked for false matches. **Douglas:** 51% of roofing permits have no
`LOCATION` and need address matching before any spatial use.

**When:** with those adapters.

## 81. Denver: RESCON vs. ROOFSIDE, and the 2017 known answer

**Status:** open (parked) — gated on item 70 ("until the system is running")

Not examined 2026-09-23 because Denver was not in the top three. Open
question: are reroofs in the RESCON layer, or under a separate ROOFSIDE
type? The known-answer test is 18,475 roof permits in 2017, 54.6% above
2016 (`docs/data-sources.md` §5).

**Answered 2026-09-24 (viability research, `data/research/permit_viability_2026-09-24/results.csv`; recorded here
2026-11-24, item 315):** reroofs are **not** in RESCON. No RESCON permit number contains `ROOF`, its `CLASS` has no
roofing value, and it holds about 7,300 permits a year (7,300 in 2017) against the 18,475 roof permits of 2017. Reroofs
are a separate Roofing/Siding quick permit in Denver's Accela portal, not published as open data, so Denver is grade C
(per-address portal; bulk means a CORA request). The known answer cannot be tested from open data. PermitStack's Denver
roofing records (51,383) are bare, address and filing date only, on samples from 14 Sep, 24-26 Sep and 6-7 Oct 2026
(item 70, 2026-10-09), so it cannot fill the gap either. **Still unverified:** the exact Accela type name (ROOFSIDE is
inferred from permit numbers) and whether Accela allows a search by type or date.

**When:** if Denver enters the build order (item 73); the next step then is a CORA request or an Accela search test.

## 82. The annexation layer as boundary-change history

**Status:** open (parked) — gated on item 70 ("until the system is running")

DOLA's 1,911-row `Municipal_Boundary` layer keeps each annexation with its
ordinance number and `cl_re_date`. That answers "when did this land join the
city," which matters if a permit predates an annexation and was issued by
the county.

**When:** only if permit history needs that question answered.

## 97. Does the Pikes Peak Regional Building Department publish permit data?

**Status:** open (parked) — gated on item 70 ("until the system is running")

PPRBD issues permits for 74% of currently stored properties (item 74), so it is
the permit source that would matter most if permits are ever built (item 70).
Whether it publishes permits as open data, in what format, with what history,
coordinates and terms, and how roofing is identified, has **not been checked**.
Its own permit search (pprbd.org) is the place to start.

**When:** parked with the permits work (item 70); first, if permits are
pursued, since it covers the most properties.

## 98. 32 permit issuers have no who-issues source

**Status:** open (parked) — gated on item 70 ("until the system is running")

The 2026-09-24 jurisdiction count (item 74) found official pages for 50 of 82
issuers. The other 32 were not looked up before web search rate-limited:
- **Cities:** Denver, Lakewood, Arvada, Thornton, Westminster, Commerce City,
  Northglenn, Broomfield, Boulder, Longmont, Lafayette, Louisville, Fort
  Collins, Loveland, Greeley, Castle Rock, Parker, Centennial, Lone Tree,
  Littleton, Englewood, Golden and Wheat Ridge.
- **Smaller towns:** Frederick, Wellington, Edgewater and Lakeside. No page from
  Lakeside itself was found.
- **Counties:** Larimer, Boulder, Gilpin, Pueblo and Fremont. Pueblo may be
  served by the Pueblo Regional Building Department, which would be a second
  regional issuer. Unconfirmed.

Most are large cities that almost certainly run their own departments, so the
issuer count is unlikely to change. But each needs its own official page before
an adapter is built for it. Colorado DFPC's statewide building-department list
could settle many at once, but it returned 403 to both the fetch tool and curl.

**When:** parked with the permits work (item 70); per issuer, before that
issuer's adapter.

---

## Also worth carrying

**Confidence tiers are 85% "high" by volume.** COCORAHS and TRAINED SPOTTER
alone are 53% of the archive. The tier is a property of the *reporter*, and its
meaning depends on event type — an automated station measures wind and
precipitation well and does not size hail at all. So the tier is a **filter,
not a headline**: a UI should show source names and let a human read them.

**Most hail days are thin.** 382 of 1,468 Denver-local hail days (26%) carry
exactly one report. A confidence label that leans on report count will read
"thin" more often than not, and needs a single-report tier that reads honestly.

**The natural key deduplicates ~0.7% of reports** that differ only in fields
outside it — on 2021-01-14, ten pairs differing only by a stray period in
`REMARK`, all one office re-transmitting a product. Correct behaviour, but it
means a "3 reports" label counts stored rows rather than reports IEM received.
Conservative direction, and clustered on event days rather than uniform.

---

## Not on the roadmap

Ideas recorded so they are findable, not because they are owed. Nothing here
has a **When:** — each has a **trigger** instead, and absent that trigger the
right amount of work to do on it is none.

### Radar-derived hail size (NOAA MRMS / MESH)

NOAA publishes MRMS MESH — a gridded estimate of maximum hail size — free,
with an archive going back years. It would answer the sparse-coverage problem
directly: 382 of 1,468 Denver-local hail days carry exactly one report, and
the HAIL distribution skews to the eastern plains rather than the Front Range
metro. A grid has no such gaps, because it does not depend on someone being
outside and choosing to call it in.

**Why it is not a near-term item, beyond the data volume.** National grids
every two minutes is heavy, and heavier than anything this system currently
touches — but the cost that matters is not storage. **MESH is a radar-derived
estimate, not a report**, and this project's central claim is that a report
was filed. "Hail of this size was reported near this listing" survives a
homeowner, an agent, or an attorney asking where the number came from; "our
radar model estimated 1.75 inches over your roof" is a different sentence
making a different promise, and it is the sentence a contractor-built system
would reach for. Adopting MESH is therefore a change to the product's claim
first and an ingest problem second. It would need its own decision-log entry
on that point alone, and the tiered confidence label would need somewhere
honest to put an estimate alongside human reports without the two blurring.

Two things to verify rather than trust if the trigger ever fires: how far back
the archive actually runs (operational MRMS is much younger than the LSR
archive, and older coverage comes from a separate reanalysis), and the file
format, which is GRIB2 and would mean a new dependency in a project whose
entire runtime is currently `psycopg`.

**Trigger:** sparse coverage turning out to be a real operational limit in the
pilot — storms RBI knows happened that the browse cannot show — rather than a
known property of the data we have already accounted for. Phase 6 at the
earliest.

---

## Closed

*58 items: `resolved`, `resolved (residuals)`, `dropped`. Kept, not deleted, because the reasoning is the point. Collapsed; expand to read.*

<details>
<summary>Closed items (resolved and dropped)</summary>

## 4. `county` has case variants and no normalized column

**Status:** resolved 2026-09-14 65f5e36

`iem_data.county` is free text: `EL PASO` has 10,299 rows and `El Paso` has
2,549, and **64 county groups differ only by case**. `iem_data` carries a
generated `report_source_norm` for exactly this problem on the source field,
but nothing equivalent for county.

Browse-by-county (open question 4) has to `upper()` both sides or it splits
every county in two and silently halves the counts.

Three county sources exist and would need reconciling: `nws_geo_code` (UGC,
null before mid-2022, but unambiguous where present), `iem_data.county` (this
one), and `properties.county_fips` (Census). UGC is the stable one — `COC041`
cannot be miscased.

Adding a `county_norm` generated column is a schema change to a post-backfill
file, so it is an additive migration, not an edit to `004_weather.sql`.

**When:** Phase 2, when browse-by-county is built.

**Resolved 2026-09-14.** See `docs/decision-log.md`, "County comes from TIGER
county polygons" — `tl_2025_us_county` is loaded as `county_boundaries` and
county is derived spatially, by the same path as the ZCTA load. That entry
supersedes the `county_norm` proposal here: it fixes the pre-2022 UGC gap and
the report-location-versus-affected-zip mismatch, neither of which a
normalized column would have touched. Kept here rather than deleted, per this
file's own rule that the reasoning is worth more than the conclusion.

## 5. Workable hail days swing 10–42 per year

**Status:** dropped 2026-09-30

Within `coverage_zips`, at ≥1.00″, within 5 miles: **542 distinct hail days
across 22 years**, averaging ~25/year but ranging from 10 (2022) to 42 (2023).

**This is a capacity question, not a cost question.** The monthly RentCast
ceiling was explicitly reframed: a heavy hail year is a good year for RBI, and
the per-send cost is negligible against the volume of business a hail season
produces. So the ceiling is a **runaway-bug tripwire**, not a budget
constraint. Do not re-litigate it as a budget question.

What it does affect is throughput — a 2023 means four times the outreach volume
of a 2022, through the same small number of people, with a frequency cap in the
way.

**When:** Phase 2 capacity planning.

**Dropped 2026-09-30.** Capacity is a non-issue: if volume is high, the business is doing well and can afford it (developer).

## 6. Aggregated one-row-per-zip export

**Status:** resolved 2026-09-14 578709d

`scripts/export_storm_zips.py` currently emits one row per **report-zip pair**.
A single report falls within the radius of several coverage zips, so a busy day
produces far more rows than zips — 64 pairs across 45 zips from 10 reports on
2026-06-24.

That was deliberate: it shows the shape of the data. The aggregate is what the
RentCast step will actually want.

**Build it as a `--format pairs|zips` flag on the same script, not a separate
module.** The aggregate is the same query with `GROUP BY c.zcta5` and different
projections — `count(*)`, `min`/`max(magnitude)`, `min(distance_miles)`,
`min`/`max(local_time)`, `string_agg(DISTINCT report_source, ', ')`. Same
joins, same filters, same coverage rule, same local-date logic. A separate
module would duplicate all of it and the two would drift, which is exactly the
argument that produced `iem_common.py`.

**One sub-question to settle when building it:** what "nearest distance" means
for a zip touched by two separate cells 30 miles apart. `min()` answers "how
close did hail get" but discards that there were two distinct events. A `max()`
alongside it, or a distinct-report count, covers that.

**When:** when the RentCast step needs a zip list to spend against.

- **PL-06** — Aggregated one-row-per-zip export. Resolved 2026-09-14, see
  decision-log "The storm query lives in `hailsys/queries/storms.py`".

## 7. mPING arrives as `PUBLIC`

**Status:** dropped 2026-09-30

Several reports in the archive carry remarks like *"Report from mPING: Half
Dollar (1.25 in.)"* — mPING is a crowd-sourced phone app where a user taps a
hail-size icon. It flows through `SOURCE = PUBLIC`, the same label as a walk-up
phone call to a forecast office.

Two materially different collection methods under one label, both rated `low`
in `report_sources`. Arguably correct — neither is trained — but they fail
differently: mPING gives a size from a fixed picklist with GPS coordinates, a
phone call gives a verbal estimate and a described location.

Only findable in `remark`, which means it cannot be filtered on cleanly.

**When:** Phase 2, if the confidence display turns out to need the distinction.

**Dropped 2026-09-30.** Moot: the radar study kept `confidence_tier` out of the UI (decision log 2026-09-16), so the display never needed the mPING distinction.

## 10. Do IEM reports arrive after their event date?

**Status:** resolved 2026-09-30

The ingest window filters on `VALID`, the time the event happened, not on when
IEM received the report. A report entered days after its storm falls outside
every nightly window and is **never fetched** — not late, permanently missed.

The weekly replay (`iem_backfill.py --mode replay` over the last 30 days,
Sundays at 11:00 UTC) closes that gap and is simultaneously the measurement: a
replay that inserts rows is the evidence that late entry happens. If it inserts
nothing for months, that is worth knowing too.

A manual run of the replay unit was performed on 2026-09-11; **its insert count
was not recorded here.** Check `ingest_runs` for `run_mode = 'replay'`.

**When:** check after a few weeks of replay runs.

**Answered 2026-09-30.** Four weekly replays (`ingest_runs` 18, 21, 32, 42) inserted 6, 0, 106 and 3 rows, 115 in total, so reports do arrive after their event date and the weekly replay earns its keep. The 2026-09-11 count this item said was unrecorded is 6. Nightlies ran continuously 09-11 to 09-21, so run 32's 106 is not an outage backfill. The developer accepted these numbers as the answer.

## 13. Buffer radius default — value, storage, and the per-type asymmetry

**Status:** resolved 2026-09-21 2e0932e

`storm_listing_matches.radius_used` records what was used per match, but
nothing states a default, or where it would live — a constant in config, a row
in a settings table, or a per-user preference.

Also unanswered: does the radius vary by event type? Hail swaths and
straight-line wind damage do not share a footprint. This leaves an asymmetry
unaddressed: `report_types.min_magnitude` already gives the magnitude floor a
per-type column; the radius has no equivalent. Same shape of question,
answered two different ways — either the radius belongs on `report_types`
next to `min_magnitude`, or `min_magnitude` belongs wherever the radius
default eventually lives.

**Depends on item 14** — whether there is a settings table at all.

**When:** Phase 2 capacity planning, alongside item 14. *(`database-schema.md`,
open question 2)*

**Resolved 2026-09-21.** See `docs/decision-log.md`, "`tuning.py`: both the
zip radius and the match radius are `5.0` miles, and there is no settings
table yet" (2026-09-10) — the value and storage half is settled:
`DEFAULT_MATCH_RADIUS_MILES` is its own constant in `tuning.py`, kept
separate from `DEFAULT_ZIP_RADIUS_MILES` even though both start at 5.0 miles,
so the two can diverge without a rename. Not a settings table — item 14
stays open for that. The per-type asymmetry was never part of that decision
and remains unresolved; carried forward as item 38.

## 14. Is there a settings table at all?

**Status:** resolved 2026-09-22 6a43191

Radius default, frequency-cap window, monthly API ceiling, warmup send limit —
none of these has a home today. A settings table means tuning them without a
deploy, the same argument that already justified putting `roof_relevant` in
`report_types` instead of in code.

**When:** Phase 2 — items 13 and 15 (frequency-cap floor) are both blocked on
this being decided first. *(`database-schema.md`, open question 3)*

**Resolved 2026-09-22.** Yes. `sql/018` created the single-row `settings`
table, and `sql/020` and `sql/023` put the radii, the RentCast billing day and
the quota in it, each change logged to `settings_history` by trigger. See
`docs/decision-log.md`, "Radii are read from `settings` per request" and
"RentCast quota: settings, warn and allow, usage from `api_call_log`". The
frequency-cap window (item 15) will need a home there too.

## 17. What happens to a listing that goes inactive after a match?

**Status:** resolved 2026-09-30

A match points at a listing that may since have sold. Does the browser still
show it? Does it still get emailed? Probably worth surfacing `list_status` at
send time and letting the sender decide, but the rule is unstated today.

**When:** Phase 3, when matches start getting made against real listings.
*(`database-schema.md`, open question 7)*

**Resolved 2026-09-30, by developer answer.** "Active at match time" is the whole rule: `matcher.py:59` filters `l.list_status = 'Active'`, and there is no send-time re-check. Related: item 140 (marking listings past the freshness threshold).

## 20. Should append-only be enforced by the database, not just convention?

**Status:** resolved 2026-09-30 3726c08

`send_log` and `email_templates` are append-only by convention and by code —
no trigger, no rule, no `REVOKE`. Every other rule this project treats as
load-bearing lives in the database; this is the one exception.

Options, cheapest first: `REVOKE UPDATE, DELETE` from the application role
(but that also blocks the legitimate provider-status update on `send_log`); a
`BEFORE UPDATE OR DELETE` trigger allowing only status columns to change; or
splitting status updates into a separate table so the log itself is
genuinely insert-only.

**Explicitly deferred to Phase 5** in `database-schema.md` — deciding now
would mean designing against a guess of the real update pattern.

**When:** Phase 5. *(`database-schema.md`, open question 10)*

**Reframed 2026-09-30: this is a live gap, not only a Phase 5 design question.** `CLAUDE.md` states as a non-negotiable rule that `send_log` and `email_templates` are append-only. Checked 2026-09-30: `hail_app` holds `INSERT, SELECT, UPDATE` on **both** tables, and no trigger guards either (the only non-internal triggers are `layer_integrity_checks`, `trg_last_admin`, `iem_data_compute_zip_distances` and `trg_log_settings_change`). The rule holds by convention alone today. Both tables are empty, so nothing has been lost, but the gap should be closed before the first send; it is the design decision described above, now with a deadline.

**Closed 2026-09-30.** `sql/029` (`send_log`) and `sql/030` (`email_templates`) enforce append-only with `BEFORE UPDATE` and `BEFORE DELETE` triggers; `DELETE` and `TRUNCATE` are revoked from `hail_app`. Applied to `hail-dev`, and `sql/guard_test.sql` passed 18 of 18. The production OptiPlex was not checked. **Residual, accepted:** the table owner (`hail_admin`) can still `TRUNCATE`, and can disable the triggers. See decision log 2026-09-30.

## 21. Should ingest widen past `state=CO`?

**Status:** resolved 2026-09-17 9f0027a

Filed under this heading rather than the source's own — *"Out-of-state reports
are excluded permanently"* — because that title states a fact, not a question,
unlike the other eleven `database-schema.md` open questions. A closed thing
filed as PL-21 would read as owed when it isn't. Full body, quoted, before
deciding where it belongs:

> The ingest queries `state=CO`. A storm report a few miles into Wyoming or
> Nebraska is never fetched, never stored, and therefore never matched.
>
> **No buffer radius recovers this.** The radius widens the search *around a
> stored report*; these reports do not exist in `iem_data` to widen around.
> Every other coverage question in this schema is a read-time tuning
> parameter — this one is decided at ingest, which makes it the exception.
>
> The exposure is real but narrow: hail does not stop at a survey line, and a
> storm three miles into Wyoming that crosses into a covered ZCTA produces
> listings we would want and reports we do not have. `coverage_zips` runs to
> the northern border, so the affected band is the top edge of the territory.
>
> Options, cheapest first: add the neighbouring states to the query and let
> `coverage_zips` keep filtering at read time, which costs storage and
> nothing else; or switch to a bounding box, which is what
> `docs/data-sources.md` already recommends for production and which ignores
> state lines entirely.
>
> **Same shape as the archive floor** — quiet, permanent, and cheap to widen
> later, because the `iem_data` natural key makes re-ingest idempotent. A
> wider re-run inserts only what is new. The reason to settle it deliberately
> is that nothing will ever surface the gap: a report that was never fetched
> leaves no row, no reject, and no count to notice.

**Decided: stays in the open-question registry, retitled, not folded into the
decision log alone.** The `state=CO` filter is already a decision-log entry —
*`state=CO`, not a WFO list* (2026-09-04), which chose the parameter over a
WFO list. That entry already names this exact consequence and defers it here,
in its own words: "**Open consequence, not settled scope**... Carried as open
question 12 in `docs/database-schema.md`." So the current CO-only behavior is
settled and belongs to that entry, not this one. What's still undecided is
only whether to widen the geographic scope — add neighboring states, or move
to a bounding box — and neither has been chosen. That's a real open question,
just misfiled under a declarative title in the source document.

**When:** before Phase 3 — `coverage_zips` already reaches the border, and a
RentCast pull near it would spend real money against a report set already
known to be incomplete. *(`database-schema.md`, open question 12; decision-log
2026-09-04)*

**Resolved 2026-09-17.** See `docs/decision-log.md`, "Ingest stays
state=CO-only; no widening" — RBI is licensed only in Colorado, so an
out-of-state report has no business use regardless of geographic proximity.
That is a licensing constraint on the business, not a data gap on our side,
so neither of the two widening options above is being built. Closed, not
deferred — the `state=CO` filter (2026-09-04) stands as originally chosen.

## 22. Map — side-by-side with the storm list

**Status:** resolved 2026-09-16

Leaflet from a CDN, no build step, consistent with the server-rendered
decision. Three layers: the 183 coverage zips as a static pre-generated
GeoJSON fixture in `static/`, simplified once by a script and cached by the
browser; report points for the selected range, colored by `report_source`; and
a 5-mile `L.circle` per report, in metres so it stays true at every zoom. Zip
data on hover, not labels — 183 labels collapse into mush at metro zoom. No
reprojection needed: everything is already 4326, which is what Leaflet
expects.

**Why the fixture matters more than it sounds.** The service area is stable,
so the polygons aren't per-request data. That moves the `ST_Simplify`
tolerance from a runtime decision made on every query to a one-time choice
made while looking at the output — and it keeps the rule that simplification
is display-only, never applied to the geometry the matching uses.

**Known caveat:** color-by-source is honest about what's stored, not how it
was collected. See item 7 (PL-07) — mPING taps and phone calls both arrive as
`PUBLIC`.

**When:** close of Phase 2.

**Resolved 2026-09-16.** See `docs/decision-log.md`, "Map: Leaflet, no tile
layer", and "Vendor Leaflet into `static/`" (2026-09-17). Built on
`/territory`, with coverage polygons as a static fixture, report points
coloured by normalized source, and 5-mile `L.circle` rings.

## 24. Replace the "Last N days" dropdown with a date picker

**Status:** resolved 2026-09-18 854f5bc

Explicit start and end dates, rather than a fixed set of ranges (30/90/365).

**When:** with item 10, which needs range parsing anyway — a territory browse
grouped by zip or city is naturally scoped to an explicit date range, not one
of three preset day counts.

**Resolved 2026-09-18 (`854f5bc`).** `index()` switched from a `?days=` dropdown to explicit `?start=&end=`; date inputs are on the storm list, territory and exports pages, and `?days=` survives only as a URL shortcut. Confirmed by the developer on 2026-09-30 as what this item meant.

## 25. The match view can only show listings already pulled

**Status:** resolved 2026-09-21 67bf831

RentCast pulls cost money and the monthly ceiling has no settled home yet
(open question 3 in `database-schema.md`; item 5's "runaway-bug tripwire"
framing), so a date toggle on the match view filters existing
`properties`/`listings` rows — it does not trigger a new pull.

The page must say so explicitly, or a date range with no pull history reads
as "no listings were affected" rather than "this range was never queried."
Those are different facts and the second one is silent by default: an empty
result set looks the same either way unless the page names which one it is.

**When:** Phase 3, when the match view is built.

**Resolved 2026-09-21.** See `docs/decision-log.md`, "The match page states
its own coverage gaps" — the match page lists unpulled zips by number, links
to a pull estimate for them, and shows the date of the oldest listing data,
so "never queried" and "queried, nothing there" no longer read the same.

## 28. Vendor Leaflet into `static/` instead of the CDN

**Status:** resolved 2026-09-17 e22c02f

**When:** before prod deployment.

**Resolved 2026-09-17.** See `docs/decision-log.md`, "Vendor Leaflet into
`static/`, off the `unpkg.com` CDN" — `leaflet.css`/`leaflet.js` plus the two
marker images the CSS references are committed under
`hailsys/web/static/`, and `base.html` loads them locally. Done ahead of the
"before prod deployment" window stated here rather than waiting for it; kept
here per this file's convention rather than deleted.

## 36. `CLAUDE.md` is stale

**Status:** resolved 2026-09-18 f8913fd

Claims the ingest scripts and test suite don't exist.

**When:** next docs pass.

**Resolved 2026-09-18.** `CLAUDE.md` said "What does not: the ingest scripts
themselves, any web UI, any RentCast client, any sending path, the
`report_sources` seed, and any test suite" through 2026-09-13; commit
`f8913fd` (2026-09-18) rewrote the current-phase text and the claim is gone.
Checked against `git log` on 2026-09-22, when the item was closed out — it was
resolved by that rewrite, not by a docs pass aimed at it. The current-phase
text was brought up to date again in `d23d5c9` (Phase 4 current). Kept here per
this file's convention rather than deleted.

## 37. Verify whether the 10 zip-less coverage zips are the already-removed rows

**Status:** resolved 2026-09-30

If so, there's no silent-match problem.

**When:** next docs pass.

**Resolved 2026-09-30.** Verified against the database: `coverage_zips` has 183 rows and none of the ten zips named in the decision log (80502, 80522, 80539, 80632, 80638, 80901, 80225, 80523, 80639, 80213) is in it, so there is no silent-match problem. The 10 were reported and excluded at load (`load_coverage.sh`: 183 inserted, 10 reported).

## 39. Admin page — settings table, users and roles, role_required

**Status:** resolved 2026-09-22

Concrete Phase 4 shape, elaborating item 14: a single-row typed settings
table (zip radius, match radius, `hail_pair_ceiling_m()` shown read-only
since raising it needs a migration and a recompute), a users-and-roles
admin page sharing the same screen, and a `role_required` decorator —
routes currently check only `login_required`, nothing checks role. Settings
read per request, not cached, so they're correct across Gunicorn workers
with no invalidation to get wrong. Needs a change history.

**When:** Phase 4. *(`docs/decision-log.md`, "Admin settings page: Phase 4,
and not every number is a setting")*

**Resolved 2026-09-22.** `/admin` is built as its own blueprint, admin-only
through one `before_request` check: users and roles (add, deactivate,
reactivate, change role, sign out, reset password), sign out everyone, and the
settings table (`sql/018`, `sql/020`) with zip and match radius, the ceiling
shown read-only, and `settings_history` written by trigger. `role_required`
exists and guards `/pull/estimate`, `/pull` and `/match`. Last-admin
protection landed with it: `sql/019`'s deferred constraint trigger refuses any
change that leaves zero active admins. See the 2026-09-22 decision-log entries.

## 40. "Matched, found nothing" is indistinguishable from "never matched"

**Status:** resolved 2026-09-23 9b3fad3

A match run that inserts zero rows (nothing was in range) leaves no trace —
`storm_listing_matches` gets no new rows either way, so the badge stays
`Pulled, not matched` whether or not anyone has actually clicked Match.

**When:** Phase 4, or alongside the admin work.

**Resolved 2026-09-23.** See `docs/decision-log.md`, "Match runs are
recorded, so an empty match is visible". `sql/022` adds `match_runs`, and a
completed empty run on a pulled storm reads "Matched, none in range", with
Match still offered. On a never-pulled storm it stays "Not pulled" with its
Pull link. Verified through `/match` on 2026-08-22 HAIL. **Not yet seen:** the
pulled-storm case itself, which needs a storm that was pulled but has no
listings in range (item 89).

## 46. No "pull again" affordance — Pull link only shows on Not pulled

**Status:** resolved 2026-09-23 306056d

Once a storm moves off `Not pulled`, there's no button to re-pull it — by
design, since a duplicate pull spends real money, but there's also no
deliberate path for the case where a re-pull is actually wanted (stale
listing data, a partial failure).

**When:** Phase 4, alongside the admin work.

**Resolved 2026-09-23.** See `docs/decision-log.md`, "Re-pull goes through the
estimate page; stale storms are greyed, not blocked". Every state past "Not
pulled" offers "Pull again", or "Pull" for a storm matched off another
storm's pull, through `/pull/estimate`, which already shows cost and
recent-pull warnings. Storms past the claim window show it greyed, and
`/pull/estimate` is deliberately not gated on staleness.

## 47. Stale `'running'` pulls after a restart — needs a sweep

**Status:** resolved (residuals) 2026-09-25 54cc7f2

`hailsys/web/jobs.py`'s own docstring already names the gap: `daemon=True`
means a thread dies with its process, leaving `api_pulls` stuck at
`'running'` after a restart mid-pull. `api_call_log` shows how far it got,
but nothing marks the run dead — and workstate.py's `'running'` still
counts as pulled, so the Pull link stays hidden for that storm
indefinitely.

**When:** before background pulls are relied on for real operations.

**Checked 2026-09-24:** no pull is currently stuck at `'running'`, so there
are no existing rows to clear. The sweep is still needed for the next restart
mid-pull. Diagnosing one also needs item 99 (logging), since the thread's
`info` lines are dropped.

**Resolved 2026-09-25** (`54cc7f2`; age rule and docstring in the commit
after). See `docs/decision-log.md`, "Stale pulls are swept at startup and
marked cancelled".
`sweep_stale_pulls()` in `jobs.py`, called from `create_app()`, marks any pull
still `running` after 10 minutes as `cancelled`, sets `finished_at`, and logs
an `event=stale_pull_swept` warning for each. `workstate.py` no longer counts
`cancelled` as pulled, so the storm reads as not pulled again, as `failed`
does, and Pull is offered. The calls already spent stay in `api_call_log`, so
a re-pull spends again.

**A pull orphaned early is covered too.** The 10-minute floor stops a
restarted worker cancelling another worker's live pull, so a pull orphaned in
its first 10 minutes isn't swept at that restart. `workstate.py` now counts a
`running` pull only while it is under `PULL_STALE_AFTER` (10 minutes, one
constant shared with the sweep, which takes it as a query parameter). Past
that the storm falls back to "Pulled, not matched", with Match and re-pull
offered, before any sweep has run. `jobs.py`'s module docstring is updated.

**Match runs too (`6d6ba63`).** The sweep also sets `match_runs` rows still
`running` after the same 10 minutes to `'failed'`, with `finished_at` and an
`error_detail`, and logs `event=stale_match_run_swept`. `match_runs` has no
`'cancelled'`, and its CHECK requires `finished_at` unless a run is running.
`workstate.py` counts a running match like a running pull, so an orphaned one
would otherwise hold its storm on "Pulling...".

**Still open:**
- `create_app()` runs the sweep, so anything that builds the app (tests, a
  script) runs the `UPDATE`, and so does every gunicorn worker. It is
  idempotent and floored at 10 minutes, but it is a write on import.
- `finished_at` holds the sweep time, not when the pull died.
- **Verification.** The sweep was verified 2026-09-25 with a backdated
  `'running'` row (as reported by the developer): a restart logged
  `event=stale_pull_swept` and the row read `'cancelled'` with `finished_at`
  set; the test row was deleted. It has not met a genuine orphan. The label
  rule was tested with synthetic rows (a pull 1 minute and 9m59s old reads
  "Pulling..."; exactly 10 minutes, 3 days, and a missing start time read
  "Pulled, not matched"), and the sweep's age parameter binds, checked with a
  read-only `SELECT`.

**When:** if the write on import ever surprises a test or script, or the first
time a storm is seen stuck on "Pulling...".

## 50. Monthly RentCast quota tracker

**Status:** resolved 2026-09-23

The plan is 1,000 requests/month flat, overage billed after. Nothing in the
system tracks usage against that ceiling — `api_pulls`/`api_call_log`
record what was spent, but nothing sums it against a billing period or
warns before overage. Needs a billing-period start date and a decision
between warn-and-allow versus hard block. Related to, but more concrete
than, item 14's "monthly API ceiling" line.

**When:** Phase 4.

**Resolved 2026-09-23.** See `docs/decision-log.md`, "RentCast quota: settings,
warn and allow, usage from `api_call_log`". `sql/023` adds the billing day and
quota to `settings`, and `hailsys/queries/quota.py` sums `api_call_log` over
the period. Usage shows on the admin page, the pull estimate (with an
overage warning) and the storm list for senders and admins. **Warn and allow,
not a hard block.** Open follow-ups: RentCast's own rollover timezone
(item 87), and calls from a key-rejected pull not reaching `api_call_log`
(item 88).

## 57. A "Pulling…" work state for running pulls

**Status:** resolved (residuals) 2026-09-25 54cc7f2

`workstate.py` treats any pull that is not `failed` as pulled, so a pull that
is still `running` reads "Pulled, not matched" until its match run lands. The
2026-09-21 pull ran under 2 seconds (22:52:49.18 to 22:52:51.13 UTC) for 4
zips, so the wrong label lasts about that long. Related to item 47: a pull
stuck at `running` after a restart would also read "Pulled, not matched"
indefinitely. (Once `running` gets its own label, an orphan reads "Pulling..."
indefinitely instead, which is why the two were built together.)

**When:** low priority while pulls take seconds; revisit if they get longer,
which scales with zip count.

**Resolved 2026-09-25** (`54cc7f2`; label order and match runs in `6d6ba63`).
See `docs/decision-log.md`, "A running pull reads \"Pulling...\" and the storm
list polls it" and "Pull and Match return to the filtered list; a running pull
or match outranks the other labels". A running pull reads "Pulling..."
(`workstate.PULLING`), and the storm-days Status cell is one fragment,
`_status_cell.html`, used by `storms.html` and by `/storms/state`. While a pull
runs the cell carries `data-poll="1"`, and `storms.js` asks `/storms/state` for
the same cell every 3 seconds, up to 40 times, replacing it, until the reply
has no `data-poll`. "Pull again" isn't offered while a pull is running.
`running` outranks Sent and Matched, so a re-pull of a matched storm reads
"Pulling..." too, and a running `match_runs` row counts the same way, so the
cell stays on "Pulling..." through the pull and its automatic match. A dead
pull or match stops reading "Pulling..." after 10 minutes (item 47), and the
badge has its own colour (`.badge-pulling`, purple).

**Confirmed by the developer in the browser, 2026-09-25:** the Status cell's
"Pulling..." display works. The line under the page heading, which they had
been trying to fix all along, is a separate thing (item 118) — confirmed
working too, 2026-09-27.

**Still open:**
- After 2 minutes the cell stops updating and needs a refresh. That is the
  poll cap, deliberate.
- The server doesn't refuse a second pull while one is running (item 51).
- The JS has not been run under `node` (none on `hail-dev`), so the browser
  confirmation above is the only check of the polling, and what exactly was
  watched wasn't recorded.
- A few milliseconds separate a pull finishing from its match run being
  inserted. A poll landing exactly there would stop early. Unlikely against a
  3-second interval.

**When:** nothing scheduled.

## 58. Viewer gating not yet tested with a real viewer account

**Status:** resolved 2026-09-23

`role_required` on `/pull/estimate`, `/pull` and `/match`, and the `can_pull`
gating on `storms.html`, were written 2026-09-22 but have not been exercised
by a viewer login — nothing in that day's work has been exercised by a
non-admin account. That test is Phase 4's done-when: a viewer can browse and
export but cannot trigger a pull. Create a viewer account and check both
halves — the greyed Pull/Match text in the UI, and a 403 from `/pull` (and
`/pull/estimate`, `/match`) when requested directly.

**When:** next session; closes Phase 4's outline.

**Partly verified 2026-09-23.** See `docs/decision-log.md`, "Phase 4's done
condition verified". With CSRF on and a valid token, a session for the real
`testview` account got 403 on `/pull`, `/match`, `/pull/estimate` and
`/admin/`, and 200 on `/` and `/export.csv`. The greyed UI was confirmed in
rendered pages. **Still open:** the session was set up in the Flask test
client, not by `testview` signing in with a password. One real sign-in closes
this.

**Resolved 2026-09-23.** Signed in as `testview` with its password: Pull shows
greyed out. With the route-level 403s above, both halves are covered, and
Phase 4 is closed.

## 59. The CSRF error handler returns 302, indistinguishable from success

**Status:** resolved 2026-09-23 d677846

`handle_csrf_error` in `create_app()` flashes "That form expired…" and
redirects back with a 302 — the same status a successful POST returns. A
person sees the flash; anything checking status codes (a test, a script, a
future fetch-based form) sees success. Returning the redirect is right for a
browser, but the failure should be distinguishable somewhere — a 400 with a
rendered page, or at least a log line.

**When:** Phase 4, small.

**Resolved 2026-09-23.** See `docs/decision-log.md`, "CSRF failures return 400
with a rendered page". The handler renders `csrf_error.html` with status 400.
Verified: a tokenless POST gets 400 and the error page.

## 60. Self-action guard for admins

**Status:** resolved 2026-09-23 d677846

An admin can deactivate, demote, or sign out their own account from the users
table. `reset_password` already refuses the admin's own row and points at the
change-password page; the other actions don't. Last-admin protection
(`sql/019`) only catches the case that leaves zero active admins — with a
second admin present, an admin can still lock themselves out in one click.

**When:** Phase 4, before the phase closes.

**Resolved 2026-09-23.** See `docs/decision-log.md`, "An admin cannot
deactivate, demote or sign out their own account". Refused server-side in
`deactivate_user`, `change_role` and `boot_user` (joining `reset_password`),
and the admin's own row shows "your account" instead of controls. Verified:
all three refused on the acting admin's row, users unchanged.

## 62. `scripts/*.py` still default `--radius` to `tuning.py` constants

**Status:** resolved 2026-09-24 0f628f4

The web app reads radii from `settings` per request (2026-09-22), but
`export_storm_zips.py`, `test_estimate.py`, `test_match.py` and
`verify_zip_distances.py` still import `DEFAULT_*_RADIUS_MILES` from
`tuning.py`. Once an admin changes a radius, the CLI and the web app disagree
by default — the same two-sources shape the `settings` table exists to remove.

**When:** Phase 4, when convenient.

**Resolved 2026-09-24.** See `docs/decision-log.md`, "Scripts keep the
`tuning.py` radius constants; the app never reads them". Kept on purpose: the
UI's CSV export reads `g.settings`, and `verify_zip_distances.py` wants a fixed
radius. `tuning.py`'s comment now says the constants are for `scripts/` only.

## 67. Header bar doesn't wrap on phones

**Status:** resolved 2026-09-23 d8d91cc

`.site-header-right` is `white-space: nowrap` and the nav links can't shrink,
so at phone widths the header alone is wider than the viewport and every page
scrolls sideways — the matched-listings overflow fix (2026-09-22) can't stop
that on its own. Lives in `base.html`/`style.css`, shared by every page.

**When:** Phase 4, cosmetic.

**Resolved 2026-09-23** (`d8d91cc`). `.site-header` and `.site-header-left`
wrap, with a 640px breakpoint that tightens padding and lets the nav wrap.
Checked by rendered markup only, not in a browser at phone width.

## 68. Admin users table overflows narrow screens

**Status:** resolved 2026-09-23 d8d91cc

Eight columns plus the fixed 15rem Actions group. Same fix as the
matched-listings tables: wrap it in `.table-scroll` so it scrolls in its own
box instead of pushing the page.

**When:** Phase 4, cosmetic — same pass as the matched-listings overflow fix.

**Resolved 2026-09-23** (`d8d91cc`). The Users table is wrapped in
`.table-scroll`. Checked by rendered markup only, not in a browser.

## 69. `.action-disabled` has no spacing next to the badge

**Status:** resolved 2026-09-23 d8d91cc

The greyed Pull/Match text sits flush against the status badge. The link and
button it replaces get `margin-left: 0.5rem`, `font-size: 0.8125rem` and
`white-space: nowrap` from `.pull-link`/`.inline-action`; giving
`.action-disabled` the same three lines makes the two states line up.

**When:** Phase 4, cosmetic.

**Resolved 2026-09-23** (`d8d91cc`). `.action-disabled` has the same margin,
size and `nowrap` as `.pull-link`/`.inline-action`. Checked by rendered
markup only.

## 74. Real jurisdiction count from the inventory

**Status:** resolved 2026-09-24 b92841b

`output/jurisdiction_inventory_2026-09-23.csv` (680 rows, 183 zips) includes
slivers where TIGER and DOLA edges disagree. Excluding rows under 0.5% of a
zip, the 2026-09-23 run gave 71 municipalities and 13 unincorporated
counties. That is a starting figure only: Hudson is counted under two codes
(item 75), and the CSV is regenerable output, not tracked.

**When:** with the permits work (item 70).

**Resolved 2026-09-24.** See `docs/data-sources.md` §5, "Jurisdiction count":
82 issuers after filtering (range 68–82 by threshold), from 88 jurisdictions
with whole towns in large rural zips kept. The Pikes Peak Regional Building
Department is the only regional merge, and no town checked delegates to its
county. PPRBD + Aurora hold 88% of current properties, skewed by 11 of the 15
pulled zips being in El Paso County. The 0.5% threshold proposed here drops
Kiowa, Calhan and Garden City, which are whole towns, so it can't be used on
its own. 32 issuers are still unverified (item 98).

## 86. The storm list silently drops days past 50 rows

**Status:** resolved 2026-09-24 9e5cce1

`index()` passes `limit=50` to `storms.fetch_recent_days`, so a wide date range
returns the 50 rows the query orders first, and nothing on the page says more
exist. Found in the Phase 4 audit: a 2024–2026 range didn't reach 2024-05-30.
Same silent-truncation shape as item 33. Either say "showing 50 of N" or
page.

**When:** before anyone relies on a long date range.

**Resolved 2026-09-24.** See `docs/decision-log.md`, "The storm list pages at
50 storm days". Page links carry the active filters, and an out-of-range
`?page=` clamps to the last page.

## 88. Calls from a key-rejected pull don't reach `api_call_log`

**Status:** resolved 2026-09-24 ddd77a0

On `RentCastAuthError`, `pull.py` adds the attempts to
`api_pulls.actual_api_calls` but writes no `api_call_log` row, so the usage
figure (which reads the log) leaves them out. Today both totals agree. It only
matters if RentCast bills rejected-key requests, which is unconfirmed.

**When:** if a real invoice disagrees with the usage figure.

**Resolved 2026-09-24.** See `docs/decision-log.md`, "Unreadable RentCast
responses fail loudly, with an attempt count" and "Every aborted zip's calls
reach `api_call_log`". The bad-key abort and the unclassified catch-all now
both write this zip's row: attempts, or 1 when unknowable. Unreadable bodies
raise `RentCastResponseError` instead of escaping and leaving the pull stuck
at `'running'`.

## 92. CSV export missing on the matched-listings and activity pages

**Status:** resolved 2026-09-24 28a0195

Phase 2's outline says "CSV export on every list." The storm list and
territory have one (`/export.csv`); `/storms/matches` and `/activity` don't.
The matched listings are the list Phase 5 acts on, and the likeliest one
someone will want in a spreadsheet.

**When:** Phase 5, before the first real batch is worked from the match page.

**Matched-listings half resolved 2026-09-24** (`28a0195`). See
`docs/decision-log.md`, "CSV exports: three projections, suppression
optional, snapshot". `/storms/matches` links to `/storms/matches.csv`, and
`/exports` adds a bulk match export over a date range and a realtor list.
**The `/activity` half is still open** and moved to item 107, so this item
can close.

## 93. The activity feed shows other users' names to viewers

**Status:** resolved 2026-09-24 fbc8338

`hailsys/queries/activity.py` joins `users` for first and last name, so
`/activity` and the storm list's feed show every signed-in user, viewers
included, who ran each pull and match run. Intended for a five-person office,
where "who pulled this" is useful. But it is another user's data behind
`login_required` alone, and nothing records it as a choice. Worth a
decision-log line: keep as is, or show names to senders and admins only.

**When:** next decision-log pass; before staff accounts exist (Phase 7) at
the latest.

**Resolved 2026-09-24.** See `docs/decision-log.md`, "The activity feed
shows who did what, to everyone". Kept as is, deliberately, for an office of
five with admin-created accounts. Revisit if the account model changes.

## 99. Logging is unconfigured anywhere in the app

**Status:** resolved 2026-09-24 976ea0d

Nothing calls `logging.basicConfig` or sets up a handler, so every
`logger.info` is dropped at Python's default WARNING threshold. Only
warnings and errors reach the container log, via Python's fallback handler.
A 12-zip pull and its match run on 2026-09-23 left **zero** `event=` lines
over 24 hours. This is why the item-88 failures were invisible, and it blocks
diagnosing anything a background thread does, item 47 included. The likely
fix is a single `logging.basicConfig(level=logging.INFO, ...)` in
`create_app()`, writing logfmt to stdout as the ingest already does.

**When:** before background pulls are relied on.

**Resolved 2026-09-24.** See `docs/decision-log.md`, "Web logging: shared
logconfig module, level and logger in the line, rotated json-file".
`hailsys/logconfig.py` configures INFO to stdout in every worker, and `web`'s
container log is rotated at 20 MB × 5. `event=` lines from the pull thread and
the matcher now appear in `docker compose logs web`.

## 104. Move the ingest onto `hailsys/logconfig.py`

**Status:** resolved 2026-09-24 7d05611

The ingest still sets up its own logging: a `basicConfig` in
`hailsys/iem/common.py` (line 127 when filed; that code has since moved, see the note below), shared by both ingest scripts. Moving it onto
the shared module keeps one place to change the format. Their journald format should stay
a bare `%(message)s` unless that's decided otherwise, since journald already
records the unit and the time. Needs an `ingest` rebuild (`docker compose build
ingest`), because that image bakes the code in.

**When:** whenever the ingest is next touched.

**Resolved 2026-09-24 (`7d05611`).** `hailsys/iem/common.py:122-125` now delegates to `hailsys/logconfig.py` (`include_logger=False`), and both ingest scripts call `configure_logging()`. The `ingest` image was built 2026-09-24 20:13 UTC, four minutes after the commit, so it includes the change. Not in scope and unchanged: `scripts/backfill_zip_distances.py` and `scripts/test_rentcast_pull.py` still call `logging.basicConfig` themselves.

## 116. RentCast values that don't fit their columns abort a pull

**Status:** resolved (residuals) 2026-09-25 5933ebc

**Resolved 2026-09-25** (`5933ebc`). See `docs/decision-log.md`, "RentCast
values a column can't hold are stored as NULL and logged". Two listings broke
pulls: **615 Remington St, Fort Collins, 80524 (`bathrooms` 150)** and **5331 S
Delaware St, Littleton, 80120 (`bathrooms` 912)**. `properties.bathrooms` is
`NUMERIC(3,1)`, which holds at most 99.9, so `NumericValueOutOfRange` rolled
back the whole zip and ended the pull after its calls were spent, and a re-pull
failed the same way. Pulls 41 and 78 (2026-08-14 HAIL, 4 calls each) and 79
(2026-07-06 NON-TSTM WND GST, 13 calls) spent 21 calls for nothing. `_fits()`
in `upsert.py` now stores `NULL` and logs `event=field_out_of_range` (id, field,
value) for a `bathrooms`, `bedrooms` or `yearBuilt` its column can't hold, and
the listing is kept, with the original in `raw_payload`. Both storms were
re-pulled successfully afterwards (pull 80: 17 zips, 3,040 listings, 930 new
matches; pull 81: 26 zips, 3,323 listings).

**Still open:**
- The limits are what the column can **hold**, not what is plausible, so 99
  bathrooms is stored as a real value.
- Only three fields are guarded. `square_footage` and `lot_size` are `INTEGER`
  (about 2.1 billion), which no real listing reaches.
- Any other bad listing, or another failure inside the upsert, still aborts the
  zip and the pull. A savepoint per listing was considered and not built: it
  would let a pull succeed with rows missing, so it would have to count and
  report them.

**When:** the next time a pull aborts in the upsert.

**Watch, 2026-09-30:** reopen if another listing aborts a pull in the upsert (this item's own "when it happens again"). No recurrence so far: no pull has failed since 2026-09-25, and 33 have completed. The three failed pulls this item names (41, 78, 79) are in `api_pulls` as described.

## 122. The current DNC list is checked in against the realtor pool and Constant Contact — and the import is done (2026-09-29)

**Status:** resolved 2026-09-29

Compared `rbi-dnc-list-09-28-2026.csv` (719 unique emails, the **full,
current** DNC list — old `Created At` dates on individual entries, 2017 to
2025, mark when each was added, not the export's freshness), RBI's client/
service list (item 83, 4,187 unique), the hail system's `realtors` table
(7,082 unique), and a two-years-old Constant Contact export (2,432 "Active,"
613 "Unsubscribed," all "Implied" permission, none "Confirmed"),
2026-09-28. See `docs/decision-log.md`, "Comparing RBI's existing contacts,
the hail system's realtors, and the legacy DNC list" and "Constant Contact
cross-reference: the client list and CC are different relationships, and the
CC copy is two years old."

**83 of the current 7,082 hail-system realtor emails (1.2%) are already on
the DNC list** — concrete evidence, not just the general rule, for why the
DNC import (`CLAUDE.md`'s non-negotiable rules; `phases.md`'s Phase 5
checklist — there is no dedicated numbered parking-lot item for this) has
to land before any send. 66 more (0.9%) show as unsubscribed in the
two-year-old CC export, a separate signal worth checking against a fresh CC
export before treating as authoritative.

**The client list and Constant Contact are almost entirely different
people** (1 of 4,187 overlaps) — expected, once it was clarified that the
client list is a 12+-year service/referral record, not an email list (item
83). **339 hail-system realtors were CC-Active two years ago** — the
best-corroborated warm-start subset found so far, though "were active then"
is not the same claim as "are active now." Zero overlap between the client
list and the DNC list is real, not a bug (52 shared domains, zero exact
matches).

**At the time of writing (2026-09-28):** no import into `dnc_list` — this was read-only
comparison only. *(Stale as of 2026-09-30, see the note at the end of this item.)* The full email-level breakdowns were saved outside the
repo, not committed. A current Constant Contact export would meaningfully
sharpen the 339 figure and is RBI's own vendor account, not blocked
externally.

**When:** before any send — the comparison narrows the work, it doesn't
replace the import.

**Two more DNC sources cross-referenced, 2026-09-28: `reference/Airtable-
DNC-List.csv` and `reference/rbi-constant-contact-dnc-list-09-28-2026.csv`.**
See `docs/decision-log.md`, "The Airtable DNC list was populated from
Constant Contact, and the two have since drifted apart." Airtable was
populated directly from a Constant Contact export on 2025-10-21 (confirmed,
not inferred — 94% of its rows share one bulk-import timestamp, and the
shared entries' dates match Constant Contact's to the minute once timezone
is accounted for), then diverged: 40 entries added to Airtable since, only
there; 26 entries in Constant Contact's current DNC list that predate the
sync and never made it into Airtable. **The real import source is the union
of all suppression files found so far** (the original DNC export, this
Constant Contact copy, and Airtable), not any single one.

**Import done, 2026-09-30.** Batch #1 (the Constant Contact export, 719 rows) was committed 2026-09-29 15:26 UTC through the admin upload (`3ebb5e7`), and batch #3 (Airtable, converted by hand to the Constant Contact shape; 735 rows, 40 of them new) at 15:27. `dnc_list` holds 759 suppressions, all `source = 'legacy_import'`, none removed, 108 linked to a realtor. See the decision log, "DNC import: admin upload, staged and previewed before commit". This item's first section still describes the state on 2026-09-28 and is kept for the reasoning. **Residuals:** item 129 means the loaded union may still be incomplete (the Constant Contact export's newest unsubscribe is 2025-12-13), and the original `rbi-dnc-list-09-28-2026.csv` was judged the same data as the Constant Contact copy "by its early rows" without a recorded full comparison. `CLAUDE.md` still says the legacy lists are not yet imported; that is stale.

## 132. `dnc_list.email_raw` can carry leading whitespace; only `email_norm` is trimmed

**Status:** dropped 2026-09-30

`email_norm` (the enforcement key) is always `lower(trim(email_raw))`, so
suppression itself is never affected by stray whitespace in `email_raw` —
but the raw value shown in any admin view or audit is whatever the source
file had, untouched.

**When:** cosmetic.

**Dropped 2026-09-30.** Latent only: no `dnc_list` row currently has whitespace in `email_raw` (checked 2026-09-30), and suppression runs on `email_norm` regardless.

## 139. Production setup: migrations must run in strict numeric order before the first pull, and nothing enforces that

**Status:** resolved (residuals) 2026-09-29 b645e31

There is no automatic migration runner — `docker-compose.yml`'s own
comment shows the real mechanism, one file at a time:
`docker compose run --rm loader psql -v ON_ERROR_STOP=1 -f
/repo/sql/0NN_name.sql`. `docs/server-setup.md` documents the SELinux
volume-mount config for `./sql` but not an explicit "apply these in
order" step. This matters concretely for `address_key` (item 55,
`sql/024`/`025`/`027`): on `hail-dev`, real `properties` data existed for
months between `025` (the under-coalesced version) and `027` (the fix),
which is exactly what let the bug touch real rows. On a fresh production
database, running `001` through `027`-and-beyond in order *before the
first RentCast pull* closes that gap entirely — `properties` starts
empty, and by the time any row exists, the generated column is already
computing with the final, fixed function. Skip a file, run them out of
order, or start pulling before the sequence finishes, and the same class
of bug (or worse — a genuinely missing grant, a genuinely missing table)
can resurface with nothing to catch it. See `docs/decision-log.md`,
"`address_key`: coalescing every field, not just the directional," for
the full reasoning.

**When:** before the production OptiPlex's software setup (`CLAUDE.md`'s
caveat that Phase 0's physical/software build is still open) — add an
explicit, ordered migration checklist to `docs/server-setup.md` rather
than relying on numeric filenames and care alone.

**Resolved for the documentation half, 2026-09-29 (`b645e31`):** `docs/server-setup.md`, "Database Migrations", states the order and the before-first-pull rule. Developer, 2026-09-30: sufficient. **Residual:** nothing enforces the order. A runner script is deferred until production hardware exists.

## 23. Address lookup — "did this address get hit?"

**Status:** resolved 2026-10-01 4554b8d

A one-off tool: paste an address, get the reports near it. Different unit of
analysis from everything else built — the coverage-zip join drops out
entirely, since the question is whether a report fell within X miles of one
point, not which of our zips were in range.

The blocker is geocoding. Nothing in the system converts a street address to
coordinates, and RentCast only returns them for properties it already knows,
which covers listings but not an arbitrary address a coworker types in. A
standalone version needs a geocoder — a new external dependency, an API key,
and a rate limit to respect. A manual lat/long entry form needs none of
that and is a single `ST_DWithin`.

**When:** Phase 3, when addresses have coordinates attached.

**Blocks items 77 and 78**, and with them all jurisdiction and address-search
work (items 70–84; decision log 2026-09-23): a jurisdiction can only be
stated for an address once the address is a point.

**Re-gated 2026-09-30:** address search is a Phase 6 feature (see item 124). No geocoder or address route exists yet (checked 2026-09-30).

**Resolved 2026-10-01.** `/search` shipped, geocoding through the Census
Geocoder API rather than a manual lat/long form or a local TIGER load. See
`docs/decision-log.md`, "Address search: Census Geocoder, keyed through
`address_key()`". Items 77 and 78 are no longer gated on this item, only on
item 70.

## 124. Address search (Phase 6) must run typed input through `address_key()`

**Status:** resolved 2026-10-01 4554b8d

Whenever a "look up this address" feature gets built, the typed input has
to go through `address_key()` too, or the comparison is against
differently-shaped strings — the function's own comment already says this
(`sql/024`). `fuzzystrmatch` is installed (confirmed) and would cover
typos a user might make; `address_key()` won't — it standardizes structure,
not spelling.

**When:** Phase 6, when the search feature is built.

**Re-gated 2026-09-30:** Phase 6, as this item already said; recorded with item 23.

**Resolved 2026-10-01.** The lookup and the `geocode_cache` key both call
`address_key()` in SQL; nothing in Python reimplements it. Typo tolerance, which
`address_key()` does not give, is item 144.

## 94. The TIGER geocoder extension is installed, and `tiger` is on the search path

**Status:** resolved 2026-10-02

`postgis_tiger_geocoder` and `postgis_topology` came with the
`postgis/postgis:16-3.4` image; nothing decided to add them. The `tiger`
schema is on the default `search_path` (`"$user", public, topology, tiger`),
and it holds empty tables named `county`, `place`, `zcta5`, `edges` and
others, all SRID 4269. A typo'd or unqualified table name could silently
query an empty NAD83 table instead of failing, the same silent-SRID shape
CLAUDE.md warns about. Options: drop the two unused extensions, or take
`tiger` off the search path for `hail_app` and `hail_ingest`.

**Side question resolved 2026-09-26; item reopened 2026-09-30, see below.** The TIGER geocoder was already installed, as this
item describes — unintentional, came with the base image, and stays that
way for now. What's changed: `address_standardizer` and
`address_standardizer_data_us` were *not* installed and now are (`sql/024`,
item 55), a deliberate addition, not the same extensions this item is
about. The `tiger` schema itself is untouched; the silent-empty-table risk
this item describes is still real and still open, just no longer confused
with the (separate, now-resolved) question of whether address parsing was
available.

**When:** before production deployment, alongside item 3 (the base image).

**Reopened 2026-09-30.** The 2026-09-26 marker closed only a side question, whether address parsing was available (`address_standardizer`, `sql/024`). The risk this item describes is unchanged. Verified 2026-09-30: `search_path` is still `"$user", public, topology, tiger`, and `postgis_tiger_geocoder` and `postgis_topology` are still installed. Gated, with item 3, on "before production deployment".

**Dropped 2026-10-01.** The developer closed this on the strength of the
address-search decision: Census is the better geocoder, so the TIGER geocoder
will not be used (`docs/decision-log.md`, "Address search: Census Geocoder").
Nothing was changed. `postgis_tiger_geocoder` and `postgis_topology` are still
installed and `tiger` is still on the search path, so the silent-empty-table
risk above stands, accepted. Item 3 (the base image) or item 145 (a local TIGER
load would need the extension) is where it would come back.

**Reopened and resolved 2026-10-02.** Dropped on 2026-10-01 with the risk
accepted; reconsidered the next day because the fix is one reversible
statement per role. `sql/032` sets `search_path = "$user", public` for
`hail_app` and `hail_ingest`. The extensions stay installed (item 145).
Checked first that nothing depends on `topology` or `tiger` being on the path:
no `.py` or `.sql` file references either schema; `ST_SimplifyPreserveTopology`
is a `public` PostGIS function; `standardize_address()` is in `public`;
`topology.topology` has 0 rows; the `tiger` tables are empty. Not covered:
`hail_admin`, the database-level default on `weather-property`, and
`template_postgis` (inherited by new databases) all keep the old path.
Applied to `hail-dev` 2026-10-02 (`pg_db_role_setting` shows the new path for
both roles); not checked on the production box.

**When:** apply `sql/032` on the production box at deployment, with item 3.

## 65. `scripts/create_user.py` — bootstrap-only, or retire?

**Status:** resolved 2026-10-01

It predates `/admin` and never sets `created_by`, so every account it creates
has no author. The admin page now does the same job with attribution. Either
keep it strictly for bootstrapping the first admin (and say so in its
docstring) or remove it.

**When:** before deployment.

**Resolved 2026-10-01.** Kept, strictly for bootstrapping. The docstring says
so, and `--created-by` is now required unless no non-system user exists yet, so
it can no longer create an unattributed account by accident. See
`docs/decision-log.md`, "`create_user.py` stays, as a bootstrap path".

## 1. Which role sees operational views

**Status:** resolved (residuals) 2026-10-01 0a2052d

Open question 11. The three application roles are defined as **cost stages** —
`viewer` browses free data, `sender` spends money and reputation, `admin`
manages users and nothing else. Ingest health is not a cost stage: it costs
nothing to look at, but "did last night's ingest run" is an operator question,
not a browsing one.

So the role model has no seat for the person who checks whether the system is
working. Today that person is Justyn at a psql prompt, which is fine while the
operator and the entire user base are the same person and stops being fine at
Phase 6.

`hail_app` currently holds `SELECT` on `ingest_runs` and `iem_ingest_rejects`,
which is a provisional answer rather than a decided one. Note this is not new
with those tables — `api_pulls` and `api_call_log` have the same unanswered
question and have simply never been read by anyone else.

**When:** Phase 2, when a UI exists.

**Checked against the 2026-09-14 decision-log entries** (schema-review
mapping): still open. The Tailscale-access entry touches the same territory —
device/network auth versus application identity — but its "unchanged by this"
paragraph explicitly declines to say which role sees `ingest_runs`; it only
confirms the application still needs its own login. Not resolved by that
entry or any other from that day.

**Decision, 2026-09-30:** everyone should see ingest health, not one role. No web route reads `ingest_runs` or `iem_ingest_rejects` today (checked 2026-09-30), so the work is to build one. `hail_app`'s provisional `SELECT` on those two tables (`sql/010`) stays. `api_pulls` and `api_call_log` have the same unanswered question and are not covered by this decision.

**Resolved 2026-10-01.** The Storm Days page shows ingest health to every signed-in role (decision log, "Ingest health on the Storm Days page"). **Residual:** `api_pulls` and `api_call_log` have the same unanswered who-sees-it question.

## 49. No cap on export date-range width

**Status:** resolved (residuals) 2026-10-01 a2afa9c

*(Resolved 2026-09-25: capped at 400 days, and the cost measured and accepted.
Reopen conditions are at the end.)*

`/export.csv` and the underlying `storms.py` queries accepted any start/end
range with no upper bound. Fine at the time; the 2019 wide-range timing finding
("Performance: the spatial join was the cost, not the hardware") shows what
an unbounded range can cost, and `report_zip_distances` fixes the specific
cause found, not the general absence of a limit.

**Larger since 2026-09-24.** The bulk match export (`/exports/matches.csv`,
decision log "CSV exports: three projections, suppression optional,
snapshot") took the same unbounded range, and it is the heaviest query the
web app runs: `storm_listing_matches` joined to `iem_data`, `report_types`,
`listings`, `properties`, `realtors` and two `dnc_list` joins, grouped per
listing, storm day and type. Three things make it worse than the storm-list
case:

- **Pressing Apply on `/exports` runs it.** `count_matches` wraps the whole
  projection in `count(*)`, so the count beside the download costs the same
  as the download, before anyone downloads anything.
- **Any signed-in account can ask for it.** The match exports are
  `login_required`, viewers included. Only the realtor list is
  sender/admin.
- **The file is built whole in memory.** `_csv_response` writes to a
  `StringIO` and returns it, so one wide request holds the entire file in a
  worker's memory.

A single one-report storm already matched 949 listings (item 106), so a
season could be many thousands of rows.

**Resolved 2026-09-25.** `_window_from_args` now clamps an explicit
`start`/`end` to `MAX_RANGE_DAYS` (400, which covers the 365-day claim window
with room to spare), after the `days` fallback and the reversed-pair swap so it
sees two valid, ordered dates. It clamps rather than returning a 400, so a
bookmarked URL keeps working, and the storm list, territory and `/exports`
flash "Range limited to 400 days." (the map, CSV and fragment routes share the
helper but don't flash, so a message can't surface on some later page). See
`docs/decision-log.md`, "Explicit date ranges are capped at 400 days".
Before that, only the `days` shortcut was checked against `DAY_RANGES`, and the
date pickers could ask for any span.

**Measured 2026-09-25, on `hail-dev`, read-only**, through `count_matches` and
`fetch_matches` themselves:

| Range | Rows | Count | Fetch | CSV | Python memory peak |
|---|---|---|---|---|---|
| 30 days | 4,765 | 0.29s | 0.35s | 1.2 MB | 11 MB |
| 90 days | 5,671 | 0.20s | 0.44s | 1.4 MB | 12 MB |
| 400 days | 5,671 | 0.19s | 0.40s | 1.4 MB | 12 MB |

The realtor count took 0.01s. **This is not a stress test:** `storm_listing_matches`
held only 11,575 rows, all from recent storms, so 400 days returned the same
rows as 90. Single user, warm cache, the dev VM (the OptiPlex was not
measured). It shows the cost today is trivial, and says nothing about a year of
real matches, which could be ten to a hundred times larger. Memory came to
roughly 2 KB of Python per row.

**Closed on that basis, deliberately, with no further code.** The three
concerns above stand as a description of how it *could* go wrong: the count
runs the whole projection, any signed-in account can trigger it, and the file
is built in memory. At today's size none is worth building against. Options
considered and not built: a hard row ceiling that refuses with a message
(the likeliest first step, about 50,000 rows), and streaming the response from
a server-side cursor (only worthwhile far above that).

**Reopen if** a count or fetch on `/exports` takes more than about 2 seconds,
or a range returns more than about 10,000 rows (twice today's largest). Rate
limiting for an internet-facing app belongs to the Cloudflare tunnel work
(item 110), not the application.

**Reopened 2026-09-30.** The cap shipped (`54cc7f2`, `MAX_RANGE_DAYS = 400` at `views.py:28`, clamp at `views.py:79-98`), but this item's own reopen conditions ("more than about 2 seconds", "more than about 10,000 rows") are now met. Measured 2026-09-30 on `hail-dev`, read-only, through `exports.count_matches` and `fetch_matches` as `hail_app` (all report types, 5.0 mi radius, DNC excluded, one run each, warm cache):

| Range | Rows | Count | Fetch |
|---|---|---|---|
| 30 days | 1,126 | 0.08s | 0.06s |
| 90 days | 11,868 | 0.57s | 0.62s |
| 400 days | 29,870 | 2.51s | 2.89s |

`storm_listing_matches` held 97,370 rows, against 11,575 when this item was closed. The options already considered (a hard row ceiling, about 50,000 rows; streaming from a server-side cursor) are the next step. Not built; documentation only.

**Resolved 2026-10-01.** Two query fixes (`NOT EXISTS` for the DNC filter, `::numeric` on the radius comparison): the 400-day count went from 2.51 s to about 0.72 s and the fetch from 2.89 s to about 1.4 s (decision log, "Matched-export latency"). The 2-second trigger is cleared. **Residual:** the row trigger is not (11,868 rows at 90 days, 29,870 at 400), so the row ceiling (about 50,000) and streaming remain the next options. Reopen if a count or fetch passes 2 s again.

## 66. Username convention and its security implications

**Status:** resolved (residuals) 2026-09-30

Usernames are free-form at creation (stripped and lower-cased, nothing else).
Settle the convention — and what it gives away, e.g. whether a username is
guessable from a name or email — before real staff accounts exist, since
changing it afterward means renaming live logins.

**When:** before real accounts get created.

**Resolved 2026-09-30** as residual risk accepted, not solved (`first.MILI`; decision log, "hail-dev reachable through a Cloudflare Tunnel; items 66, 103, 110 and 127 closed"). Usernames are identifiers, not secrets; the convention reduces guessability and does not remove it. Mitigated by Access, rate limiting and the item 127 fix.

## 89. "Matched, none in range" on a pulled storm has never been seen

**Status:** resolved 2026-10-01

The rule (`match_ran and pulled`) is verified only on its other half: a
never-pulled storm with empty runs stays "Not pulled". Showing the badge
itself needs a storm that was pulled but has no listings within the match
radius.

**When:** the first time a pull comes back with nothing in range, or with a
deliberate test.

**Closed 2026-10-01 on a reading, not a sighting.** `_label()` checks `matched` (rows in `storm_listing_matches`) before `match_ran and pulled`, and 5 zero-created re-runs in `match_runs` all belong to matched storms. The badge itself has still never been seen (decision log, "Matched, none in range": verified by reading).

## 90. An app-wide login check instead of per-route `@login_required`

**Status:** resolved 2026-10-01 605f0b5

A `before_request` that redirects any request without `g.user` to `/login`,
except `/login`, `/logout` and static files, would make `@login_required`
redundant everywhere and close the forgotten-decorator gap, as the admin
blueprint's hook already does for `/admin`. Considered and deferred
2026-09-23 (decision log, "`role_required` alone where a route needs a
role").

**When:** the next time a route is added outside the admin blueprint, or
Phase 6, before staff use the system.

**Resolved 2026-10-01.** `require_login` is registered after `load_current_user`, whitelists endpoint names (`main.login`, `static`), and the decorators stay (decision log, "App-wide login hook").

## 91. `_MATCH_SQL`'s all-types branch is dead

**Status:** resolved 2026-10-01 eacefc1

`match_storm` now requires `report_text`, so the
`%(report_text)s::text IS NULL OR …` branch in `_MATCH_SQL` can't run. It's
harmless, but it suggests an all-types path that no longer exists.

**When:** cleanup.

**Resolved 2026-10-01.** Branch removed; the same construct is kept where the filter is genuinely optional (decision log, "A dead branch removed from `_MATCH_SQL`").

## 103. Revisit the `testview` account before Phase 6

**Status:** resolved 2026-09-30

`testview` stays an active viewer for role testing (decision log 2026-09-24).
That's acceptable while the app is reachable only over Tailscale. When Phase 6
exposes it to staff, and possibly beyond the tailnet (item 63), deactivate it
or give it a strong password nobody reuses.

**When:** Phase 6, before the app is exposed.

**Resolved 2026-09-30.** `testview` is deactivated, not deleted, since it may own rows in `api_pulls`, `storm_listing_matches` and `match_runs` (decision log, "hail-dev reachable through a Cloudflare Tunnel; items 66, 103, 110 and 127 closed").

## 110. A Cloudflare tunnel for access from outside the tailnet

**Status:** resolved (residuals) 2026-09-30

Decided 2026-09-14 to revisit at Phase 6 (decision log, the Tailscale-access
entry): today the app is reached over Tailscale only, and `web` publishes to
`127.0.0.1:8000`. A tunnel is what puts it in front of real phones on real
networks, which is what the responsive pass (decision log, "CSS
responsiveness pass") was written for. It comes with its own checklist, none of
it done: who can log in (item 63), what to do with the `testview` account
(item 103), and how much a signed-in viewer can ask of the database (item 49).
The realtor CSV, every agent's email and phone in one file, is sender/admin
only for the same reason.

**When:** Phase 6, with items 63 and 103.

**Resolved 2026-09-30.** `dev.roofbrokersinc-weather.com` through a locally managed Cloudflare Tunnel with Access (one-time PIN) in front (decision log, "hail-dev reachable through a Cloudflare Tunnel; items 66, 103, 110 and 127 closed"). **Residual:** rate limiting is 5 requests per 10 s on `/login` with a 10 s block, which is burst protection only, since the free plan caps the period at 10 s; a paced attacker is unaffected. A second tunnel and hostname are planned for the production machine.

## 127. Login skips `verify_password` for an unknown user — timing-based username enumeration

**Status:** resolved 2026-09-30

`views.py:295-299` (297-299 when filed; the file has since shifted): when the username doesn't exist, `verify_password` is
never called, so an invalid username returns measurably faster than a valid
username with a wrong password (scrypt verification has a real, deliberate
cost; skipping it entirely is fast). An attacker can use response time
alone to enumerate valid usernames without ever seeing a different error
message. The "one message for every failure" comment is true of what's
*shown*, not of how long the response takes to arrive. Fix is a dummy hash
comparison on the no-user path, so both branches cost about the same.

**When:** before the app is reachable beyond Tailscale — group with items
110 (Cloudflare tunnel) and 103 (`testview`'s account), not the general
code-review backlog, since exposure is exactly what turns this from a
theoretical gap into a real one.

**Resolved 2026-09-30.** Every login path now costs one scrypt against `DUMMY_PASSWORD_HASH` (decision log, "hail-dev reachable through a Cloudflare Tunnel; items 66, 103, 110 and 127 closed"). **Do not cite the first timing run** (18.2 / 2.1 / 2.2 ms): those were CSRF rejections, not logins. Valid, all 401: 106.6 / 107.1 / 105.8 ms.

## 149. Match page: CSV download link at the top as well as the bottom

**Status:** resolved 2026-10-01 958cd67

The link was at the bottom of the matched-listings page since 2026-09-24 (`28a0195`); it is now also beside the counts at the top. Both carry the page's query string, so the download matches the filters on screen (decision log, "Match page: the CSV download link also at the top").

## 150. Header greeting by first name

**Status:** dropped 2026-10-01

**Declined, not deferred.** It would need `emp_fname` in the session, and widening the session for a display string was judged not worth it. The header keeps `session.user_name` (decision log, "Header greeting by first name: declined").

## 151. Export filenames: `report_text` reached `Content-Disposition` unsanitised

**Status:** resolved 2026-10-01 a4376cc

`report_text` came from the query string with only `/` and space replaced, so a double quote could close the quoted filename. Replaced with a whitelist (`_filename_label`) plus validation against `storms.fetch_report_types` (`_export_report_type`, 400 on an unknown type) on `/export.csv`, `/storms/matches.csv` and `/exports/matches.csv`. **Not changed:** `scripts/export_storm_zips.py:116` (command-line input) and the DNC upload's stored filename (admin only). See decision log, "Export filenames and report-type validation".

## 152. CSV formula injection in the exports

**Status:** resolved 2026-10-01 8ae4b7c

`_csv_response` builds files with `csv.writer`, which quotes a cell but does not
neutralise one that starts with `=`, `+`, `-` or `@`; a spreadsheet opening the
file may evaluate it as a formula. None of the text columns exported today
begins with one (checked 2026-10-01: `agent_name`, `agent_office_name`, `city`,
`property_address`, `agent_phone`, `agent_email`, `list_mls_number`, 0 rows
each), so there is no live hit. The text comes from RentCast and from DNC
uploads, which is outside our control. The usual fix is to prefix such a cell
with a single quote. Identified in review and never filed (decision log, "Export
filenames and report-type validation").

**When:** before the exports are used by anyone but the developer, or if the check
above ever returns a row.

**Correction 2026-10-01.** The check above covered only the columns the web match
exports write. The command-line `export_storm_zips.py` pairs export also writes
`iem_data.remark`, a free-text field from IEM, and 31 of its values begin with
`+`, `-` or `@` (`+SN AT OBSERVATION.`, `@ NWS BOULDER OFFICE.`), so there *was* a
live hit, though not in a web export.

**Resolved 2026-10-01.** `csv_safe` (`hailsys/formatting.py`) prefixes an
apostrophe to a string cell starting with `=`, `+`, `-` or `@`; numbers and
dates keep their types. `_csv_response` applies it, `/export.csv` now goes
through `_csv_response` instead of its own writer, and
`scripts/export_storm_zips.py` applies it. **Limits:** a tab or carriage return
at the start of a cell is not covered; a phone number written `+1 303 ...` would
gain an apostrophe (none exist today); and it must not be used on a CSV that is
loaded back into the database. See decision log, "CSV formula injection fixed".

**Deliberately not covered:** the three writers in `scripts/build_reference_tables.py`
(`report_types.csv`, `qualifiers.csv`, `sources.csv`) and the radar analysis writer
`docs/analysis/radar-verification-2026-09/reduce.py:45`. They are machine-read evidence
extracts, not files a person opens in a spreadsheet; the curated `planning/*.csv`
seeds they inform are what `load_reference.sh` loads with `\copy`. An apostrophe on
a machine-read file would become part of the data, so adding `csv_safe` there would
be a bug, not caution.

## 48. Badge CSS classes derive from `workstate.py` label strings

**Status:** resolved 2026-10-02 11dda0e

`storms.html` builds `badge-{{ row.work_state.state | lower | replace(' ',
'-') | replace(',', '') }}` — the CSS class is computed from the label text
itself, not a stable key. Renaming a label in `workstate.py` (`NOT_PULLED`,
`PULLED`, etc.) silently breaks styling with no error anywhere.

**When:** if a label ever needs to change wording.

**Added 2026-09-25:** `PULLING` ("Pulling...") gives the class `badge-pulling`
(`_status_cell.html` strips the dots). It first shipped with no rule in
`style.css`, so it showed as an unstyled badge, the failure this item
describes; `.badge-pulling` (purple) was added in the follow-up commit
(item 57).

**Resolved 2026-10-02.** Wider than this item described: the status cell did not
only derive the class from the label, it also branched on label text in six places
to decide which links to show, so a rewording would have changed the *actions*,
not just the colour. Each work state now has a stable key, a label and a CSS
class (`workstate.LABELS`, `CSS_CLASSES`); the template branches on the key and
the label is only displayed. The class names are unchanged, so `style.css` is
untouched. `tests/test_workstate.py` fails if a key lacks a label or class, a
class lacks a rule, or the template contains label text. See decision log, "Work
states have a key, a label and a CSS class".

</details>


## Filed from 2026-10-21 (items 240 on), any status

*Appended after the Closed section in filing order; read each item's status line. Heading added 2026-10-28 (item 213).*

## 240. Radar zones are cut at the crop box edge

**Status:** accepted (filed 2026-10-21, Phase 5b slice 2)

`hailsys/radar/load.py` stores cells only inside the coverage extent plus 0.5 degrees (`BOX_MARGIN_DEGREES`),
so a hail patch that runs past that edge is clipped, and its core, margin and radar-indicated areas end in a
straight line. On 2026-05-21 the stored box ends at -103.205 and the analysis's 30 km domain around that
storm's reports reaches past it. The 0.5 degrees is there so the widest allowed margin (50 km, `sql/048`) always
fits inside the box. Hail beyond the box is outside RBI's coverage, so staff lose nothing, but the map will show
the edge.

**When:** slice 5 (the map layer), where it first becomes visible; or when a coverage zip is added near the
edge of the box.

**Related:** `docs/analysis/radar-areas-2026-10/`; decision log 2026-10-20.

**Re-triggered 2026-10-28 (sweep).** The first trigger has passed: slice 5 (the map) was built 2026-10-22 and the
edge is now visible there. No coverage zip has been added or removed since 2026-10-21. **When:** a coverage zip is added
near the edge of the box (with item 246).

## 241. The radar database tests need the admin role and skip under the standard test command

**Status:** resolved 2026-10-29

`tests/test_radar_zones.py` and `tests/test_radar_load.py` insert parameter sets, radar rows and reports, which
`hail_app` cannot do, so under the documented test command they skip (44 tests). A break in `zones.py` or `load.py`
would pass the default suite. They run with `-e PGUSER=hail_admin -e PGPASSWORD=...` (command in each
docstring).

**When:** before the nightly radar job (slice 4): add the run command to `docs/command-ref.md`, or give these
tests a role of their own.

**Update 2026-10-21 (slice 3):** 90 tests now skip under `hail_app` (the warning tests joined). Running as
`hail_admin` hid a real bug: `current_states` read `settings WHERE id = 1`, but `hail_ingest` may read only the
`storm_states` column, so the first real run as `hail_ingest` failed with "permission denied for table
settings". Fixed, and tests that run the flows under `SET LOCAL ROLE hail_ingest` and `hail_app` now cover it
(they fail with the bug put back). The admin-only tests are still not in the standard command.

**Update 2026-10-28 (parking-lot sweep, corrected the same day).** The admin-only tests no longer skip under
`hail_app`: they **error**. The sweep first wrote "two modules, 13 errors", but that was measured on the web-route
test files only. The full standard run (`docker compose run --rm -T --no-deps -v ./tests:/app/tests:ro web python -m
unittest discover -s tests`) on 2026-10-28: 2,617 tests, 149 skipped, **260 errors and failures**:
- **253** are `permission denied for table radar_runs`: `test_findings` 50, `test_radar_zones` 41, `test_radar_map` 34,
  `test_likelihood_schema` 33, `test_radar_load` 32, `test_likelihood_build` 29, `test_likelihood_ingest` 10,
  `test_zonepull` 9, `test_radar_health` 7, `test_likelihood_map` 6, `test_zonematch` 2. So the "skip under `hail_app`"
  in this item's title and first paragraph no longer holds for `test_radar_zones` and `test_radar_load` either.
- **3** are other grants a test needs and `hail_app` lacks: `test_zone_send_schema` 2 (`email_templates`, `send_log`)
  and `test_zonesend` 1 (`storm_listing_matches`).
- **4** are the environment, not the role: `test_systemd_units` 3 and `test_iem_parse` 1 read `systemd/` and
  `planning/`, which the `web` container does not mount. They fail the same way as `hail_admin` and pass on the host
  (`test_systemd_units` there needs `psycopg`, item 273).

As `hail_admin` the same run ends with only those 4. So a default run reports 256 errors that are not bugs, which
teaches the reader to ignore errors. The **When** above (before slice 4, the nightly radar job, built 2026-10-22)
has passed: `docs/command-ref.md` still has no test command. **When:** now, before the next full-suite run is
quoted: give the role-dependent tests a `skipUnless` on the privilege they need, like `tests/test_log_guards.py`
(`has_table_privilege`), and add the admin run command to `docs/command-ref.md`.

**Update 2026-10-29 (item 222).** The 4 environment errors are gone in the new `test` service, which mounts
`systemd/` and `planning/`: `test_systemd_units` and `test_iem_parse` pass there. The run command is now in
`docs/command-ref.md` ("Running the tests"). A full run there: 2,623 tests, 120 skipped, 256 errors, all
permission errors as `hail_app` (253 `radar_runs`, and one each on `email_templates`, `send_log`,
`storm_listing_matches`). Still open: each role-dependent test should skip when its permission is missing.

**Resolved 2026-10-29.** Cause: each test's "am I `hail_admin`?" check named a table `hail_app` can write.
Eight `setUp`s checked INSERT on `radar_parameter_sets`, which `sql/056` (2026-10-26) granted to `hail_app` for the
admin page's Hail zones section; `likelihood_schema`, `zonepull` and `zonematch` checked `likelihood_builds`,
`likelihood_zones` and `storm_listing_matches`, which `hail_app` can also write. The check passed and the next
statement, an insert into `radar_runs`, failed. Fix: the ten `setUp`s (and one `zonematch` test) check INSERT on
`radar_runs`, which only the ingest jobs and `hail_admin` write, with a comment saying why. The three tests that
`DELETE` (`test_zone_send_schema` twice, the email_templates case only in its loop; `test_zonesend` once) skip
without DELETE, since the grant would refuse before the trigger under test. Checked: full suite as `hail_app` in
the `test` service, 2,623 tests, 380 skipped, **OK** (was 256 errors); the 13 changed modules as `hail_admin`, 393
tests, OK (one skip, `zonepull`'s existing "only one parameter set"). README and `docs/command-ref.md` now say any
error is a real failure. These edits were made by Claude at the developer's request (2026-10-29).

## 242. `.env` line 35 is not a valid shell variable name

**Status:** resolved 2026-10-30

The line `PERMIT-STACK-API=...` has hyphens, so `. ./.env` fails on it and bash prints the value in the error
message (it appeared in a session transcript on 2026-10-21). Docker Compose reads the file without trouble.
Read single values with `grep '^NAME=' .env | cut -d= -f2-` meanwhile.

**When:** the next time `.env` is edited: rename it to `PERMIT_STACK_API` and change the one place that reads it.
Consider rotating that key.

**Resolved 2026-10-30.** Renamed to `PERMIT_STACK_API`. Nothing in the repo reads it (the entry's "one place that reads it"
did not hold): it is not in `docker-compose.yml` or `.env.example`, and no code uses it, so it stays out of production's `.env`
until the permits work (item 70) needs it. Not rotated, by developer decision; rotate before the key is put to use.

## 243. `settings.storm_states` has no admin-page field

**Status:** resolved 2026-10-26 (filed 2026-10-21, Phase 5b slice 3; closed by slice 7: the admin page's Hail zones section edits it, logged to
`settings_history`)

`sql/050` adds `settings.storm_states` (default `CO`), the states whose NWS warnings the radar layers fetch. It
changes only by an admin `UPDATE` on `settings` (logged to `settings_history` by the trigger, tested in
`sql/guard_test.sql`). CLAUDE.md says anything an operator may change has an admin-page access point; the
developer accepted the gap for a few sessions (2026-10-21).

**When:** Phase 5b slice 7 (admin settings for the radar layers), together with the threshold, margin and
report radius. Not yet used by the IEM report ingest (item 238).


## 244. `ingest.run` forwarded all its keyword arguments to the downloads

**Status:** resolved 2026-10-22 (found by the first real nightly run, fixed in Phase 5b slice 4)

`hailsys/radar/ingest.py` `run(..., **kw)` passed every extra keyword to both `preload_warnings` and `run_days`.
`scripts/radar_ingest.py` passes `pause`, so the first real nightly (run 4454) failed with `TypeError: download() got
an unexpected keyword argument 'pause'`; `box` and `set_id` would have been forwarded to the downloads the same way. The
tests had never passed `pause` to `run`, and ran the day loop and the warnings fetch with stubs that accepted
anything.

**Fixed:** `run` names `set_id`, `box`, `pause` and `sleep` (day loop only); `**network` (attempts, backoff,
timeout) goes to every download. `tests/test_radar_ingest.py` now has tests that fail with the old behaviour. The
failed run's row is kept, as history.

**Related:** items 241, 245; `docs/command-ref.md` "Radar jobs".

## 245. The radar ingest tests commit, and their cleanup collides with a live radar job

**Status:** resolved 2026-11-02

The job commits after each day, so `tests/test_radar_ingest.py` commits too (on 1999 dates) and cleans up on a
separate connection. The cleanup `DELETE FROM radar_runs WHERE run_id > <newest when the test started>` also matches
a live job's run row; the delete fails on the days that reference it, so the test errors and may leave rows. A test
run during a nightly or a backfill is therefore unsafe. A warning is in the test's docstring and in `command-ref.md`.

**When:** before any automated test run (a scheduled one, or CI), or when the tests are next edited: track the run
ids the tests create instead of deleting by id range.

**Related:** items 241, 244.

**Re-checked 2026-10-28 (sweep).** The second trigger passed without the fix: `b632183` (2026-10-22) edited
`tests/test_radar_ingest.py` after this item was filed, and the cleanup still deletes by id range (`:165`). **When:**
before any automated test run (scheduled or CI), or the next edit to the file.

**Resolved 2026-11-02.** The tests record the run ids they start, by wrapping `load.start_run`, and the cleanup deletes
only those; the 1999-date cleanup is unchanged. `test_a_warnings_failure_fails_the_run_and_is_raised` finds its run by
that id too. The new test `test_the_cleanup_leaves_a_run_it_did_not_make` fails on the old cleanup (checked). Accepted
gap: a test session that dies before its cleanup leaves its run rows behind; they are log rows only, and cannot be told
from a real run that held no days.

## 246. A radar day keeps the crop box it was loaded with

**Status:** accepted (filed 2026-10-22, Phase 5b slice 4)

`load.crop_box` makes the box from the active `coverage_zips` when a run starts, and `radar_days` stores the box a
day was loaded with. If coverage zips are added later, days already held keep their older, smaller box, so their
cells and zones stop at the old edge even where the new zips are (the same straight-edge effect as item 240). Nothing
detects it. `load.delete_day` and a refetch (`radar_day.py --refetch`) fix a day; there is no command for all days.

**When:** the next time coverage zips are added, or when a second territory is set up (item 238): compare each held
day's box with `crop_box`, and add a `radar_ingest.py` mode that refetches the days that differ.

**Related:** items 238, 240; `hailsys/radar/ingest.py` docstring.


## 247. NOAA's MESH file holds impossible values on two days, which draw as false "radar-indicated" hail

**Status:** resolved 2026-10-22 (filed and fixed the same day, Phase 5b)

Found while summarising the six-year backfill. `radar_days.max_mm` for **2022-01-03** and **2022-01-11** is 1,007.7 mm
(39.7 in); no hail has been measured above about 8 in (203 mm). 2022-01-03 has 1,854 cells above 10 in (227 distinct values,
spread over lat 38.18 to 41.49, lon -106.22 to -103.22, in January) and 2022-01-11 has 27. They are in NOAA's file: the decoder and
loader store what the file says (the decoder matches the analysis decoder, `tests/test_radar_mesh.py` golden test). Effect:
a false `radar_indicated` zone of 2,397 km² on 01-03 and 27 km² on 01-11, about 3% of the 73,685 km² of that layer over six
years. No `core` is affected (no report anchors them). The next largest values are 8.8 in (2026-08-08) and 7.0 in (2026-06-22),
plausible for MESH, which reads high.

Also noted, not part of the fix: 28 cold-season days (December to March) have MESH of 1 in or more, nearly all with no report
near them. Some may be real late-winter hail; some may be the same kind of false echo. Treat their `radar_indicated` zones with
suspicion.

**Fix agreed (developer, 2026-10-22):** a fixed plausibility ceiling of 10 in (254 mm) in code, like the 0.50 in floor. A day
with any cell above it is recorded with status `suspect`: no cells, no zones, shown in the status line and the picker, and
rebuilds and the nightly job leave it alone. Cold-season days stay, and the findings panel will flag them.

**Fixed 2026-10-22** (`sql/052`; `hailsys/radar/load.py` `CEILING_IN`/`CEILING_MM`; ingest, scripts and status updated). A day with a value above
10 in (254 mm, exactly 254.0 mm still counts as hail) is recorded `suspect`: it keeps `max_mm` and `cells_in_box`, stores no cells and builds no zones;
it counts as held (the nightly does not retry it, the weekly rebuild skips it), and runs, `status.sh radar` and the Storm Days radar detail show a
suspect count. 2022-01-03 and 2022-01-11 were re-fetched (`radar_day.py --refetch`) and are now `suspect`; their cells and the false 2,397 km² and
27 km² radar-indicated zones are gone. Tests: `tests/test_radar_load.py` (the boundary at 254.0 and 254.1 mm, the evidence kept, a day not fetched again,
a re-fetch after delete), `test_radar_ingest.py`, `test_radar_health.py`, `test_radar_zones.py`, and `sql/guard_test.sql`.

**Not fixed, still open:** the cold-season days (December to March) with MESH of 1 in or more and no report. The findings panel (slice 6) will flag them.

**Related:** items 211, 239, 240; `docs/analysis/mesh-window-2026-10/`; decision log 2026-10-22.

## 248. The radar timing study's opening line counts days skipped by `--limit` as "already done"

**Status:** resolved 2026-11-02

Found in the two-day trial on thor, 2026-10-22. With `--limit 2` and an empty `--out`, `radar_study.py` printed
"495 days listed, 2 to do (493 already done)" when no day had been run. The count is `len(set(days)) - len(todo)` at
`docs/analysis/radar-timing-study-2026-10/radar_study.py:337`, worked out after the limit has cut `todo` down, so days
left out by the limit are reported as done. The full run without `--limit` printed the right count ("493 to do (2 already
done)").

**When:** the next edit to `radar_study.py`, or before it is reused for another study.

**Related:** `docs/analysis/radar-timing-study-2026-10/README.md`.

**Resolved 2026-11-02.** `main` counts "already done" before `--limit` cuts the list, and names the days left for a
later run. Checked with the pool faked: three days listed, one done, `--limit 1` prints "1 to do (1 already done, 1 left
for a later run)".


## 249. The radar timing study drops neighbouring hours at the local-day boundary, and its CSV does not give its units

**Status:** resolved 2026-11-02

Found reading the 495-day run on thor, 2026-10-22. `radar_study.py` loads only the 24 hourly files of a report's local day
(`docs/analysis/radar-timing-study-2026-10/radar_study.py:105`); the report's own hour is chosen at `:189` and its neighbours at
`:192`, so near local midnight they fall among the previous or next day's files and are treated as missing. In that run: 5 reports
with no own-hour value (all stamped exactly 06:00 UTC, local midnight, so their own file is the last of the day before), 26 with no
hour-before value and 64 with no hour-after value (a few of these are NOAA's 12 missing files). Separately, the radar columns of
`reports_timing.csv` (`prev_*`, `own_*`, `next_*`) are in mm while `mag` is in inches, and the header does not say so.

**When:** with item 248, at the next edit to `radar_study.py`, or before it is reused for another study.

**Related:** item 248; `docs/analysis/radar-timing-study-2026-10/README.md`.

**Resolved 2026-11-02.** `process_day` also loads the two hours before the day and the hour after it, for the report
lookups only. The day's `files`, `missing`, `suspect` and `cells_1in_hours` and its tracks still use its own 24 hours.
The CSV header gives the units (`mag_in`, `<hour>_<k>km_mm`); the day files keep their keys. Checked with the file loader
faked: a report at exactly local midnight and one in the last local hour get all three hours (the original script left
them missing). The README says so. A run now downloads 27 files a day instead of 24. The 2026-10-22 results are not
rerun: the item said their substance is unchanged.


## 250. Four more daily MESH files hold values above 10 in; check whether hail-dev loaded them

**Status:** resolved 2026-10-23 (checked on hail-dev and fixed with `radar_day.py --refetch`; no code change)

Found in the CoCoRaHS precision study on thor, 2026-10-23 (`~/hail-analysis/cocorahs_precision/`), which decodes the daily
`MESH_Max_1440min` file over the box lat 37 to 41.5, lon -106.3 to -101.4 (wider than hail-dev's crop box). Cells above 254 mm:
- 2020-12-23: 125 cells, max 415 mm, lat 40.85 to 41.49, lon -105.44 to -104.92;
- 2020-12-28: 417 cells, max 596 mm, lat 40.07 to 41.36, lon -105.75 to -104.19;
- 2022-07-31: 3 cells, max 326 mm, about lat 40.95, lon -102.93;
- 2024-08-22: 1 cell, max 368 mm, lat 37.12, lon -102.59.

The hourly `MESH_Max_60min` files flag the same four days (timing study, 5 hourly files). Item 247 found only 2022-01-03 and
2022-01-11 in `radar_days`, presumably because the bad cells on these four days lie outside hail-dev's crop box (item 246). The two
December 2020 days are on the northern Front Range and may overlap it; if so, hail-dev is drawing false radar hail on them. Not
checked: thor has no database.

**Result, 2026-10-23 (hail-dev):** 2020-12-23 (415.3 mm, 16.4 in) and 2020-12-28 (596.1 mm, 23.5 in) were `loaded` with their false
zones built (14 and 62 patches, none near a report): both lie inside the crop box. Each was re-fetched (runs 9080 and 9081) and is now
`suspect`, with its cells, zones and builds gone; no `loaded` day is above 254 mm (2,194 loaded, 4 suspect, 2 missing). 2022-07-31
(max 1.5 in) and 2024-08-22 (max 1.9 in) hold ordinary values inside the box, the bad cells being outside it (item 246), so they were
left alone. The ingest image's radar code was checked byte for byte against the repo before the refetch (its "STALE" flag was
file timestamps only). Why they were `loaded` at all is not established: they were fetched on 2026-10-22, the day the ceiling was added.

**When (as filed):** the next session on hail-dev. Check `radar_days.status` and `max_mm` for these four days; any that is `loaded` with a
value above 254 mm is re-fetched (`radar_day.py --refetch`) as item 247 did, and becomes `suspect`. If the coverage zips grow, the
same check applies to the wider box.

**Related:** items 246, 247; decision log 2026-10-22.

## 251. The findings panel's listing matrix takes about 8 seconds a day

**Status:** resolved 2026-11-02

`findings.listing_matrix` (`hailsys/queries/findings.py`) places about 19,700 held houses by radar layer and by distance to
the nearest actionable report. Measured on `hail-dev` under `hail_app`: 2024-05-30 in 7.3 s, 2023-06-21 in 8.2 s, a day
with no hail in 1.0 s. The panel loads it when a radar day is picked and shows "Loading findings…" meanwhile; the page
stays usable. The first version ran for over two minutes: Postgres folded the single-use `layers` and `reports` CTEs into
the per-house subqueries and redid the `ST_Union` for every house. They are now `MATERIALIZED` (commented in the SQL).
What is left is probably the distance subquery, about 20,000 houses against about 85 reports on the spheroid; not
profiled. The cost grows with houses times reports, and 19,715 is only the listings from 36 pulls on 27 storm days.

**Ideas, none tried:** cut reports to those within a degree box of the house before the spheroid distance; cache the
matrix per day and parameter set (it only changes with a pull or a rebuild); compute it when a pull finishes.

**When:** the panel is too slow in daily use, or before anyone but the developer uses it, or when the held listings
grow by several times (more pulls, a second market).

**Related:** items 238, 250; slice 6 in `docs/phases.md`.

**Resolved 2026-11-02.** Measured first: the distance subquery took about 6 s of the 8 to 11, the layer subquery 2 to 5.
`_MATRIX_SQL` now finds each house's layer and distance from the shapes' side, through the GiST indexes on `properties`:
the layers are cut small with `ST_Subdivide` and joined to the houses inside them, and each report finds the houses
within 5 miles through `properties_geog_gix`. The same tests and spheroid distances, so the same counts: identical on 30
days (the 25 with the most HAIL reports and 5 with none). 126 s for the 30 before, 39 s after; 2024-05-30 8.0 s to
2.3 s, 2023-06-21 11.3 s to 1.9 s. `tests/test_findings.py` passes unchanged. Not done: caching per day and set; revisit
if held listings grow several times.

## 252. Slice 6 (findings panel): built; mutation check found one real bug, three survivors accepted

**Status:** resolved (residuals) 2026-10-23 for the build (`30e126a`). Residuals: three mutation survivors and one coverage limit, accepted, with the triggers below. Status reworded 2026-10-28 (sweep).

Built 2026-10-23: `hailsys/queries/findings.py`, `/territory/findings`, `_findings.html`, the box in `_map_panel.html`, the
picker hook in `map.js`, `style.css`; tests `test_findings.py` (62), `test_findings_web.py` (20), the isolation tests in
`test_radar_map_web.py` (now also forbidding email, matching, RentCast and export code from importing `findings`, and
allowing only `territory_findings` to use it), and 49 checks in `tests/js/map_check.js`. Default suite 2026-10-23: 1,875 tests,
1 known error (`test_iem_parse.TestSharedTypecodes`).

**Mutation check (64 mutations, one at a time):** 47 killed at the first pass, 17 survived. 14 survivors were real test gaps
and are closed with new tests, each confirmed killed. **One was a real bug** the tests would have missed: after a new parameter
set is added every day keeps its old build, so `day_overview` called a day built with both sets "older set"
(`built_with_other and not built`); fixed by a test before it shipped.

**Accepted survivors:**
- `x.miles <= 1` and `<= 3` against `<` (the matrix band edges): a point exactly 1 or 3 miles away cannot be reproduced to the
  last digit on a spheroid, so the tests pin both sides of each edge to within 1 to 2 m, not the edge itself. The convention
  (the upper edge belongs to the lower band) is commented above `BANDS`.
- Removing `@login_required` from `territory_findings`: an equivalent mutant, the global `require_login` before-request guard
  already covers every route; the decorator stays for consistency with its siblings.

**Accepted limit:** there is no active viewer account on `hail-dev`, so the "every role may read it" tests cover only the roles
that exist (admin so far). The route is `login_required`, the same as the map's radar route; viewer access itself is not
verified.

**When:** the band edges, if "within 1 mile" ever carries a contractual or advertised meaning; the viewer limit, when a viewer
account exists on `hail-dev` and before any production use.

**Related:** items 238 (7), 250, 251; `docs/phases.md` Phase 5b.

## 253. CoCoRaHS nightly ingest: where the data comes from, and whether absence can be recorded

**Status:** resolved 2026-10-24 (filed 2026-10-23, from the design entry of the same date; source answered 2026-10-23; absence answered 2026-10-24: CoCoRaHS is not usable as an absence signal; the ingest itself is built, `51ec755`)

The likelihood-map design (decision log 2026-10-23, point 7) needs a nightly, idempotent CoCoRaHS ingest. The precision study used CSV
exports pulled by hand on the workstation; nothing yet says how a nightly job gets the same data (an export URL, an API, rate limits, key
or terms), whether the export carries the entry time (the late-entry rebuild needs it), or whether the daily precipitation reports, which have a
hail field, can say where hail did **not** fall. If absence can be recorded, "neither" and "radar only" areas could be checked directly, which
no source does today. The usage policy (CC BY 4.0, attribution when displayed) is read by the fetch tool only; the developer has not read it in full.

**Answered 2026-10-23 (two small public requests, no key):** the source is CoCoRaHS's own export,
`data.cocorahs.org/cocorahs/export/exportreports.aspx`, with `ReportType` (Hail, Daily, Multi-Day, SigWx), `Format=csv`, `State`, `StartDate`,
`EndDate`, `ReportDateType` (Report Date or Report Timestamp), `TimesInGMT` and a date-format code. A one-day Colorado Hail request (2024-05-30)
returned HTTP 200 and 25 reports in the same columns as the study files, each with `EntryDateTime` and `DateTimeStamp`, so the late-entry
rebuild has the entry time. The `Report Timestamp` mode looks meant for changes and late entries; untested, confirm in phase 1. No rate limit,
terms or automated-use text appears on the export page, and the fetch tool could show only the home-page summary of the usage policy (free to
governments, academia and the private sector; CC BY 4.0; acknowledge the source when displaying); the full policy page may say more about
automated use, which is the practical reason for the developer's own read. The nightly job would make one request a night for one state,
identify itself with a contact in the User-Agent, and cache the result.

**Absence, partly answered:** the Daily export has precipitation and snow columns only (`TotalPrecipAmt`, `NewSnowDepth`, ...), no hail field, so
"no hail fell here" cannot be read directly. It does show where observers are: 905 Colorado stations filed a daily report on 2024-05-30 against 25
hail reports. A station inside a radar core that filed rain but no hail report is weak evidence that no hail fell there (weak because observers do
not always file hail). A script to measure that is `docs/analysis/cocorahs-station-coverage-2026-10/` (to run on the workstation).

**Absence, answered 2026-10-24 (the station-coverage study, `summary.txt` in that folder):** it cannot be used as a level. Only 8% of the
radar-only area (MESH of 1.00 in or more, no independent report) has any reporting station within 5 km, against 32% where a report exists;
only 3 to 5% of station-days under such radar are dry; and observers file hail on 16% of station-days even where radar and an independent
report agree (6% radar only). A wet station with no filing is weak, and a dry one is rare. Decision log 2026-10-24. **Revisit:** if the
Daily export is ever ingested for every station-day, or a second state with denser coverage is added.

**When:** before design phase 1 starts (CoCoRaHS ingest), and before any CoCoRaHS text reaches an email.

**Related:** items 205, 210, 215; decision log 2026-10-23.

## 254. The radar zones anchor a patch on any roof-relevant report, wind and snow included

**Status:** resolved 2026-10-28 (filed 2026-10-24, found while writing `hailsys/likelihood/build.py`, Phase 5c step 1b). Measured first (`docs/analysis/radar-anchors-2026-10/`): 117 wind-only core patches, 8,423 km², on 61 of 196 core days. `_REPORTS_SQL` now anchors on HAIL only; all 2,199 radar days rebuilt, 624 anchored patches, matching the measurement on every day. Decision log 2026-10-28.

`hailsys/radar/zones.py` `_REPORTS_SQL` has no `report_text` filter: a radar patch is "anchored" (core) by any report that is roof
relevant and at or above its type's minimum. That is 12 types (`report_types.roof_relevant`): HAIL, but also TSTM WND GST, TSTM WND DMG,
DOWNBURST, TORNADO, LANDSPOUT, HIGH SUST WINDS, NON-TSTM WND, HEAVY SNOW and the ice types. Checked 2026-10-24: 9,347 roof-relevant
non-hail reports since 2020-10-15. A damaging-wind report within 5 km of a patch of radar hail makes it core, and its margin follows. The
findings panel (slice 6) and the new likelihood build count HAIL reports only, so the radar layers and the likelihood levels can disagree on
a day with wind reports. `tests/test_likelihood_build.py` pins the difference (a wind report anchors the radar zones, not the likelihood build).

The radar layers are staff-only context and nothing sends from them, so this is a labelling question, not a harm. It matters when thresholds
are calibrated (slice 7) and if the likelihood map is read beside the radar layer.

**Options, none chosen:** filter `_REPORTS_SQL` to the picked report text (hail by default) and rebuild all days (2,194, the rebuild-all
action of slice 7); or keep it and say on the legend that "core" means "a roof-relevant report within 5 km".

**When:** before the radar thresholds are calibrated (slice 7), or if the likelihood layer looks wrong beside the radar layer.

**Related:** items 205, 252; decision log 2026-10-23 (design); `docs/phases.md` Phase 5b and 5c.

## 255. Backtest: the likelihood zones recover 63.5% of hidden IEM hail, under the 80% bar

**Status:** resolved 2026-10-25 (filed 2026-10-25, found by `docs/analysis/likelihood-backtest-2026-10/backtest.py`, Phase 5c step 1; closed by the developer's choice of the zip-overlap bar)

With IEM hidden from the anchors and each day rebuilt (rolled back), 1,027 of 1,617 IEM hail reports of 1 in or more inside the day's radar crop
box landed in Agree or One source: 63.5%, against the bar of about 80% (decision log 2026-10-23). The misses are mostly Context (527): a
hail report inside a warning area where radar shows less than 1 in. Only 63 fall in "none". By year 55% to 73%; Front Range 63%, east 67%. With
CoCoRaHS hidden the figure is 85.1% (143 of 168, 80 days), a pass. Reports outside the crop box (667 of 2,284 IEM points) are out of scope and are
not counted.

Not yet known: whether IEM's imprecise locations and sizes explain the gap, and what a wider radar tolerance would do.

**Next:** split the IEM recall by report size and by the nearest radar value within 5 km. The rules, bands and thresholds are not changed until that is
read.

**When:** before slice 7 proposes a parameter set, and before step 3 (matches with a level) is waived in, which needs the backtest passed.

**Related:** items 254, 243; decision log 2026-10-25 (Evidence: likelihood backtest); `docs/analysis/likelihood-backtest-2026-10/summary.txt`.

**Resolution (2026-10-25).** The developer chose the bar as the zip-overlap measure (the hidden report's zip overlaps Agree or One source,
any overlap, as step 2's pull would take it), because the 80% figure came from radar studies with a 5 km tolerance and the pull works by zip.
Result, points inside the crop box: IEM hidden **88.7%** (1,617 points), CoCoRaHS hidden **93.5%** (168). The other two measures sit beside it:
at the exact point 63.5% and 85.1%; within 5 km of the report 86.9% and 91.1%. By year every figure is 80% or more except IEM 2021 at 80.7%
(just over) and CoCoRaHS 2026 at 76.5% (17 points). The IEM misses at the exact point are radar hail of 1 in or more lying 3 to 8 km away
(`misses.txt`): location imprecision, not a hole in the rules.

**Still open, a caution only:** the zip measure is generous on large plains zips (IEM east 96.6%, against 84.8% on the Front Range). If step 2
bases its estimate on zip size, re-check by area. **When:** when step 2 (pulls from the zones) is waived in.


## 256. `likelihoodadmin.save` left the 20-rule check immediate for the rest of the transaction

**Status:** resolved 2026-10-26 (found by `tests/test_likelihood_admin.py` while the module was being written, slice 7; fixed before it was committed)

`save` ran `SET CONSTRAINTS ALL IMMEDIATE` to surface a short set at once. That setting lasts to the end of the transaction, so a second save in the same
transaction fired `likelihood_sets_complete` (`sql/056`) the moment the set row went in, before its rules, and failed with "has 0 rules". The page commits
after each save, so a user could not hit it, but any caller that saved twice in one transaction (the tests, and the try-on-a-day button's rolled-back
builds) would have.

**Fixed:** `_write_sets` says `SET CONSTRAINTS likelihood_sets_complete DEFERRED` before its writes, then IMMEDIATE to check, then DEFERRED again. Tests that
save twice in one transaction fail with the old behaviour.

**Related:** items 243, 255; `sql/056_likelihood_set_admin.sql`.


## 257. `estimate_pull` had no tests

**Status:** resolved 2026-10-26 (found when splitting `estimate_zips` out of it, Phase 5c step 2a)

`hailsys/rentcast/estimate.py` is behind the live pull page (the zip count and the request estimate a person confirms before spending RentCast money), and no test
imported it: the only file that matched a search for `estimate_pull` was `test_drip_plan.py`, which is about something else. So "the existing tests pass unchanged" proved nothing
when the function was split.

**Fixed:** `tests/test_estimate_zips.py` pins `estimate_zips` (sorted and de-duplicated, empty list, the default one call for a zip never pulled, a zip pulled before costs what it cost
last time and is flagged only when recent) and that `estimate_pull` equals `estimate_zips` over the zips it found and keeps its five keys. `tests/test_zone_estimate_web.py` also asserts the
estimate page's own numbers and pull form are unchanged.

**Not covered, accepted:** the `/pull/estimate` route's quota projection and the recent-pull table are still only exercised by hand. **When:** if that page changes again.

**Related:** items 238, 256; decision log 2026-10-26 (step 2a).


## 258. The matches CSV export broke when `storm_listing_matches` gained a `storm_date` column

**Status:** resolved 2026-10-26 (found by `tests/test_match_zone_rows.py` the same day `sql/057` was applied on `hail-dev`; fixed before any commit reached production, which has nothing deployed)

`hailsys/queries/exports.py` `MATCHES_SQL` selects `({LOCAL_TIME_EXPR})::date AS storm_date` and had `GROUP BY storm_date`. In Postgres a `GROUP BY` name that is both an input column and a
`SELECT` alias binds to the input column. `sql/057` added `storm_listing_matches.storm_date`, so the query grouped by `m.storm_date`, the selected expression was ungrouped, and
`fetch_matches` and `count_matches` (the CSV export, `/exports/matches.csv`) raised `GroupingError`. Nothing tested the export, and the 057 rehearsal checked the table and not the readers.
A sweep of every reader found only these two broken.

**Fixed:** `GROUP BY ({LOCAL_TIME_EXPR})::date, ...`. `ORDER BY storm_date` is unchanged (it prefers the alias). `test_match_zone_rows` calls the export and the other readers, and `test_match_readers`
pins each reader's inner join. The trap is in CLAUDE.md.

**Related:** items 257, 259; decision log 2026-10-26 (steps 2b and 3).


## 259. `slm_zone_facts` accepted a zone row with a NULL level or layer

**Status:** resolved 2026-10-26 (found by `test_wrong_zone_rows_are_refused`; fixed by `sql/058` before any zone row was written)

`sql/057`'s CHECK used `level IN ('agree', 'one_source')` and `layer IN (...)`. With a NULL level that is NULL, and a CHECK passes on NULL, so a zone row with no level or no layer was accepted. The
rehearsal tested a missing set but not a missing level.

**Fixed:** `sql/058` drops and re-adds the constraint with `level IS NOT NULL` and `layer IS NOT NULL`. The table held only `report` rows, so nothing could violate it. The trap is in CLAUDE.md.

**Related:** items 258; decision log 2026-10-26 (steps 2b and 3).


## 260. `/pull/estimate` returned a 500 after its template linked to a route the running process did not have

**Status:** resolved 2026-10-27 (found by the developer clicking "Pull Again"; fixed by restarting `web`)

`pull_estimate.html` gained `url_for('main.zone_estimate', ...)` (Phase 5c step 2a). Flask reloads templates from disk but Python once at startup, and the `web` container had started before
`zone_estimate` existed in `views.py`, so the page raised `BuildError: Could not build url for endpoint 'main.zone_estimate'` for every request, including "Pull Again". The tests passed because each run starts a
fresh process.

**Fixed:** `docker compose restart web`. CLAUDE.md Conventions now says templates reload but Python does not, so restart `web` after changing `.py` files before relying on a template that uses them.

**Not covered, accepted:** nothing checks that the running container is newer than the code. **When:** if it happens again, a status line in `scripts/status.sh` comparing the container's start time to the newest `.py`.

**Related:** items 257, 258; decision log 2026-10-26 (step 2a) and 2026-10-27 (piece c).


## 261. The pull path had no tests

**Status:** resolved 2026-10-27 (found while planning step 2b)

`start_pull`, `run_pull`, `create_pull` and the pull thread in `hailsys/web/jobs.py` and `hailsys/rentcast/pull.py` are the only code that calls RentCast, and no test exercised them: a search for `start_pull` found only
the drip step's own path, a static isolation test and a mock. A mistake there spends money.

**Fixed:** `tests/test_pull_jobs.py` runs the real functions on the real tables in a transaction that is always rolled back, with the RentCast client replaced by a recorder and the thread run inline. It pins that each zip is
requested exactly once for Active listings, the call log has one row per zip, a pull from reports is unchanged, a stale running pull does not block a new one and a fresh one does, an auth error aborts and marks the pull
failed, a server error on one zip leaves the rest to run, an unexpected error marks the pull failed and stops, the report matcher runs after a pull and the zone matcher never does, and every refusal requests nothing and
leaves no row. Eight planted bugs, including a non-atomic commit and a doubled request, were all caught. The first pass found a one-character typo (`%(estimated_api_call)s`) that would have failed the first real pull.

**Not covered, accepted:** the RentCast client's own retry and backoff (`hailsys/rentcast/client.py`) is replaced in these tests. **When:** before the client is changed.

**Related:** items 257, 262; decision log 2026-10-27 (step 2b).


## 262. The zones page showed no pull status, so a finished pull looked stuck

**Status:** resolved 2026-10-27 (found by the developer's first real zones pull)

After "Pull 1 zip" the page showed only the "Pull started" message from the redirect. The pull finished in 3.7 s, but nothing on the page said so until a refresh, and nothing said how it had gone.

**Fixed:** `/pull/zones` has a "Pulls for this day" table (`zonepull.recent_pulls`: the day's latest pulls with source, status, zips, requests, listings and finish time; a pull still running after `PULL_STALE_AFTER`
reads "Stopped?"), reloads itself every 5 s while a pull is running, and both write buttons show "Working..." and cannot be pressed twice. The web container logs each request with its server time and no query string, so a
click that feels slow can be measured (`tests/test_compose_web_log.py`).

**Not covered, accepted:** the slowness the developer felt on the Match click was not reproduced (server time 0.17 s; the page about 0.1 s) and may have been the Cloudflare tunnel or the browser. **When:** if it
happens again, read the new access-log time for that request first.

**Related:** items 260, 261; decision log 2026-10-27 (step 2b).


## 263. Guard tests scan `__pycache__`, so a stray `.py` there fails an unrelated test

**Status:** resolved 2026-10-28 (the stray file deleted the same day; the helper change made in the 2026-10-28 parking-lot sweep, uncommitted at the time of writing)

A mis-keyed copy of `zonecontext.py` landed in `hailsys/email/__pycache__/`. Git ignores that directory, but `tests/test_radar_map_web.py` globs `hailsys/**/*.py` and flagged the copy as a second user of the zone send list. The failure was correct but its path (`hailsys/email/__pycache__/zonecontext.py`) was confusing.

**Fix when touched:** have the shared `files()` helper skip any path with `__pycache__` in it. **Related:** decision log 2026-10-28 (step 4 piece 3b).

**Helper fixed 2026-10-28 (sweep).** `files()` in `tests/test_radar_map_web.py` now leaves out any path with
`__pycache__` in it. Checked with a stand-in `__pycache__` holding a `.py` that imports `hailsys.radar`, mounted over
`hailsys/email/__pycache__` in a throwaway container: the old helper fails the isolation guard, the new one passes; the
file passes 42 of 42.

## 264. `queue_batch` saves the built-in template under the default name

**Status:** resolved 2026-10-28 in step 4 piece 4a (found the same day while planning the zone send mode)
**When:** with piece 4a, before any zone send is queued

`hailsys/email/send.py` (`queue_batch`, the `ensure_current(conn, created_by=user_id, subject_src=..., body_src=...)` call) passes no `name=`, so it always saves under `hail_alert`. That is correct today only because the one built-in a send can reach is `hail_alert`. For the built-in zone template (`hail_alert_zone`, `template_id` None until its first send) it would try to save zone text under the report name and be refused by the report-kind validation, or save the wrong thing. Not hit: no zone send exists yet.

**Fix:** pass `name=template_name` and `match_kind` (piece 4a), with a test that the first zone send saves `hail_alert_zone` as kind zone. **Related:** items 263, 265; decision log 2026-10-28.


## 265. The report send's template list does not filter by kind

**Status:** resolved 2026-10-28 in step 4 piece 4b-1 (verified the same day)
**When:** with piece 4b, before the zone template has a saved row

`hailsys/queries/templatelist.py` (`_SELECT`, `_COUNT_SQL`) filters on `is_active` only. Once `hail_alert_zone` has a saved row (its first send, or a test send) it appears in the report `/send` picker, in `_campaign_templates()` and in the `/templates` list. A report send that picked it would render every email as unrenderable (the engine refuses the wrong kind, and the database trigger refuses it again), so nothing wrong could be sent, but it is confusing and a follow-up could name it.

**Fix:** `fetch_page`, `fetch_one` and `fetch_all` take a `kind`; the report picker and the follow-up list ask for `report`, the zone mode for `zone`. **Related:** items 263, 264; decision log 2026-10-28.


## 266. A report send records no level, though step 4 says it should

**Status:** resolved 2026-10-28 (found the same day while planning step 4 piece 5); decision log 2026-10-28, "Built item 266"

The step 4 decision (decision log 2026-10-27, point 3, following 2026-10-26) says a report match's level is looked up at send time against the set in use and recorded in the `send_log` snapshot (NULL when the day is not built or the house is outside the zones). Piece 4a did not build it: the report branch of the `send_log` insert in `hailsys/email/send.py` (`queue_batch`) writes no `level` and no `zone_set_id`, so every report row has `basis = 'report'` and a NULL level. sql/060 allows that (the snapshot check accepts a NULL level on a report row). It was missed in the 4a plan and its read-back.

**Fix when taken up:** in the report branch, look up each house's level for its storm day under the set in use (the same spatial test `hailsys/matching/zonematch.py` makes) and write it with the set id; a test that a report send inside a built zone records that level and one outside records NULL. A piece of its own, because it adds a spatial query to the send path. **Related:** decision log 2026-10-27 (step 4, point 3) and 2026-10-28 (piece 5).


## 267. The zones page and the likelihood legend said the zones were used for nothing

**Status:** resolved 2026-10-28 (found during the step 4 zone rehearsal)

The note at the foot of `/pull/zones` (`pull_zones.html`) and the likelihood line of the Territory map's legend (`_map_panel.html`) still read "Staff only: not used for emails, exports, pulls or matching." That was true at step 1. Since steps 2b, 3 and 4 the zones drive pulls, zone matches and zone emails, each by a person's click, so the line was wrong. Both now say exports never use the zones and that a pull, a match or an email from them each needs a person's click. The radar legend's line is unchanged: the radar layers themselves are still not used directly (pinned by `test_radar_map_web`).

**Related:** decision log 2026-10-28 (step 4 rehearsed).


## 268. Every DNC upload is recorded as `legacy_import`

**Status:** resolved 2026-10-28 (found the same day with the first notification-derived upload, item 129). `sql/061`: `dnc_list.source` gains `newsletter`; `dnc_import_batches.source` (required) and `note`; the commit writes the batch's source; batch 6's 9 rows relabelled `newsletter`. Decision log 2026-10-28.

`hailsys/queries/dncimport.py` `_COMMIT_SQL` writes `source = 'legacy_import'` for every committed upload, whatever
the file is. That was right for the 2026-09-29 imports; it is wrong for the ongoing newsletter-account unsubscribes
uploaded by hand (item 129), which then read as a legacy import, not a fresh unsubscribe. The suppression still works
(`email_norm` is the key). Batch 6's 8 rows (2026-10-28) carry the wrong label.

**Fix:** record uploads under their own source (for example `upload`, or a choice on the form: newsletter
unsubscribes, Airtable, other), and decide whether to relabel batch 6. Check every reader of `dnc_list.source`
first (`levelreport` counts only `unsubscribe`, deliberately).

## 269. No way to add a single address to the suppression list on `/admin`

**Status:** resolved 2026-10-28 (requested by the developer the same day). A "Type addresses in" form on `/admin` (`POST /admin/dnc/typed`, `dncimport.parse_typed`), through the same preview and commit, with the source choice and an optional note. **A removal screen was not built** (developer's choice): removing a suppression should be rare and deliberate; the 2026-10-28 typo was retired by hand. The removal screen is item 134's, with its own trigger.

Adding one or a few unsubscribes means building a CSV with the export's exact column names (item 129's first use
needed two edits and picked up a typo). Wanted: a form beside the CSV upload to type addresses in, through the same
preview-then-commit path, recording who added them and a proper source (item 268), with the same normalising
(`lower(trim())`, non-breaking spaces stripped). Related: there is no screen to mark a suppression removed either
(2026-10-28's typo was retired by hand, `dnc_id` 4663); decide with this item whether one is wanted.


## 270. Nothing tested the do-not-contact import

**Status:** resolved 2026-10-28 (found while testing items 268 and 269)

No test touched `hailsys/queries/dncimport.py` or the `/admin` DNC routes, though they decide who may never be emailed and had
already taken the 759 imports and the 2026-10-28 upload. The first keyed-in version of items 268 and 269 had four slips that would
each have broken uploads (`parse_typed` returning after the first address, the source written as the literal text `'b.source'`, a
stray `+` before the commit's second query, and the typed route never parsing the addresses), and no existing test would have
noticed. `tests/test_dnc_import.py` (29 tests) now covers the upload parser, typed entry, staging, the commit's source and reason,
skipping rejected and already-suppressed rows, the sweep of stale previews, and the pages; 19 planted bugs, all caught.

**Related:** items 268, 269; decision log 2026-10-28.

## 271. CLAUDE.md gave the storm day as the date of the first zone pull

**Status:** resolved 2026-10-28 (found in the parking-lot sweep)

CLAUDE.md's Phase 5c paragraph said "The developer's first real pull (pull 1228, 2026-09-29, one zip, ...)", which reads as
the date of the pull. `api_pulls` has pull 1228 `started_at` 2026-10-27 17:55 UTC with `storm_date` 2026-09-29, and the
decision log (2026-10-27, "The first real pull") says the same. Reworded to "pull 1228, made 2026-10-27 for storm day
2026-09-29".

**Related:** CLAUDE.md "Briefs and handoffs are claims, not evidence".

## 272. The schema docs are behind by 19 migrations (`sql/043` to `061`)

**Status:** resolved 2026-10-29

`docs/schema-review.md` lists migrations through `sql/042`. `docs/db-schema-diagram.md` has nothing from `043` on.
`docs/database-schema.md` covers some of the new objects (`radar_parameter_sets`, `radar_runs`, `email_test_sends`, the
drip campaign tables) but not `pull_zips` (`sql/059`), the likelihood tables (`054` to `056`), the CoCoRaHS tables (`053`),
`email_templates.match_kind` and the `trg_send_log_kind_pairing` trigger (`060`), or
`settings.zone_observer_wording_approved` (`060`). Checked 2026-10-28 by grepping the three docs for each name.
CLAUDE.md tells a reader to start from `database-schema.md` before touching the database, so this gap matters more
than most doc drift. The same lag as items 160, 162 and 177.

**When:** as one pass over the three docs, before the next migration (`sql/062`) or the next schema review,
whichever comes first.

**Related:** items 160, 162, 177, 212.

**Resolved 2026-10-29.** One pass over the three docs, every object written from the migration files and checked
against the live `hail-dev` database (columns, triggers, grants, row counts). The item's list held, and the gap was
wider than it said:
- **`docs/database-schema.md`:** new sections for CoCoRaHS (`053`), the likelihood tables (`054` to `056`) and
  `pull_zips` (`059`). New columns and rules on existing sections the item did not list: `storm_listing_matches`
  (`057`, `058`: `storm_date`, `basis`, `level`, `layer`, `set_id`, nullable `iem_id`, `slm_zone_facts`,
  `slm_zone_natural_key`, `slm_fill_storm_date`), `send_log` (`060`: the snapshot, `send_log_snapshot_shape`,
  `trg_send_log_kind_pairing` replacing `057`'s guard), `email_templates.match_kind`, `api_pulls.pull_source` and
  `zone_set_id`, `settings.zone_observer_wording_approved` and its `settings_history` column, and the history
  trigger's column list, which had stopped at `042`. **Wrong, not just missing:** the radar section said anchoring
  used "the matcher's own rule, so wind reports count" (HAIL only since item 254), and its grants line missed
  `056`'s `INSERT` on `radar_parameter_sets` for `hail_app` (the grant behind item 241). The table count said 27
  (2026-10-05); it is 58, plus three extension tables (`us_gaz`, `us_lex`, `us_rules`).
- **`docs/schema-review.md`:** the migration inventory runs to `061`, the grants list includes the later files,
  and the "Not reviewed" note covers `034` to `061`. It also records that `sql/guard_test.sql` does not test the
  guards from `054` on (the Python tests do). Describing the migrations is not a review of them; the review
  prompt has still not been run past `033`.
- **`docs/db-schema-diagram.md`:** a new section for `042` to `061`: the new columns, the likelihood set and the
  four tables that record it, `pull_zips`, the pairing trigger, and the drip, radar, CoCoRaHS, image and
  test-send tables as lists.


## 273. The host test run ends with 24 errors

**Status:** resolved 2026-10-29

`python3 -m unittest discover -s tests`, the host run `README.md` documents, ran 2,350 tests on 2026-10-28, skipped
1,842, and ended with **24 errors**. None is a product bug; all come from the host lacking the image's packages:
- **8 modules fail to import** because their imports of `jinja2` or `psycopg` are not guarded: `test_levelreport`,
  `test_report_levels`, `test_send_deliver`, `test_send_zone_screen`, `test_templatelist_kind`, `test_testsend`,
  `test_zone_render`, `test_zone_send_queue`.
- **16 errors depend on order.** `tests/test_iem_backfill.py:19`, `test_iem_ingest.py:18` and `test_iem_common.py:25`
  each put an empty module into `sys.modules` under the name `psycopg` (`setdefault`, so it stays). A module discovered
  after them then fails importing `psycopg.rows` ("'psycopg' is not a package"): `test_zonewording` (15) and
  `test_systemd_units` (1).

In the `web` container none of this happens. The cost is the same as item 241's: a documented command that always reports
errors teaches the reader to ignore them.

**Fix (test files only):** guard the 8 modules' imports like `test_cc_tokens_db.py` (`MISSING` and `skipIf`), and have
the three IEM tests remove their stand-in after import, or make it a package with a `rows` module.

**When:** now, or before the host run's result is next quoted as a check.

**Related:** items 171, 241.

**Resolved 2026-10-29 (test files only).** Rerun first: 24 errors, as filed. **Correction:** the 16 errors called
order-dependent were not. `test_zonewording` (15) is `ZoneTemplateTest.setUp` needing `jinja2`, and `test_systemd_units`
(1) is one test importing `radar_ingest`, which needs `psycopg`; both fail when run alone. The IEM stand-in's real harm
was elsewhere: in the `test` service, `tests.test_iem_ingest tests.test_templatelist_kind` failed ("'psycopg' is not a
package") and passed in the other order, so a subset run starting with an IEM test could fail for nothing; and on the
host it had been hiding a 14th unguarded module, `test_likelihood_admin`, which imported only because the leaked
stand-in satisfied `import psycopg`. Fixed: the import guard (`MISSING`, `skipIf`) in the six unguarded modules and
`test_likelihood_admin`, with `SETTINGS = None if MISSING` where a module built one at import; `FakeCC` in
`test_send_deliver` and `test_testsend` looks `campaigns` up when called; `ZoneTemplateTest` skips without `jinja2`;
the radar-units test skips without `psycopg`; the three IEM tests use the real `psycopg` where installed and otherwise
remove their stand-in straight after the import. Results: host `OK (skipped=2133)`, 2,382 tests; every test module
imports on its own on the host; the full suite in the `test` service OK (2,631, unchanged); the mixed pairs pass in
either order. `test_levelreport.SummarizeTest` (pure) now skips on the host with its module. Applied by Claude at the
developer's request.


## 274. The generic/RBI repo split of 2026-09-01 was not built

**Status:** open (found 2026-10-29, multi-market assessment)

The decision log 2026-09-01 ("IP: code retained, RBI licensed") says the generic components (storm ingest,
buffer-to-zip, send log, suppression) "live in a separate repo from RBI-specific configuration so the legal
boundary follows a file boundary." Checked 2026-10-29: there is one repo (`justynlarry/Hail-System`). The
2026-09-09 `planning/` and `config/` split exists, but `config/` holds only `coverage_zips.txt` and its README.
RBI's content sits inside the `hailsys/` package: the built-in templates `hail_alert.html` and
`hail_alert_zone.html`, the default blocks in `hailsys/email/blocks.py`, the logo under `hailsys/web/static/images/`,
and the strings listed in item 238 (point 5 and B). A copy handed to a second customer carries RBI's material,
and the file boundary the IP decision relies on does not exist yet. The same entry's **Open:** source escrow is
still unaddressed.

**When:** before any copy of the system goes to a second customer, or before a license or escrow agreement is
drafted, whichever comes first.

**Related:** item 238; decision log 2026-09-01, 2026-09-09, 2026-10-20.

## 275. The RentCast zip search writes RentCast's error bodies to the log

**Status:** resolved 2026-11-02

`hailsys/rentcast/client.py`'s `_get` (the zip search) logs the response body with `body=%r` on its auth, validation,
retries-exhausted and unexpected-status lines. The by-id lookup (`get_sale_listing`) keeps bodies out of logs on
purpose, and `tests/test_rentcast_by_id.py` pins that. Nothing secret has been seen in a RentCast error body; the risk is
what a future body might carry, and the two paths of one client disagree about it.

**When:** the next edit to `client.py`: drop the body from those lines (keep the status), and add the by-id tests' log
check to `tests/test_rentcast_zip.py`.

**Related:** items 228, 102.

**Resolved 2026-11-02.** The zip search no longer reads the error body at all, as the by-id lookup already did; the
status stays in every line, and the 400 line keeps `params` (zip and filters, not the key). The body was also in the
exception messages, which `pull.py` logs as `event=zip_failed`, so those changed too. No database column held it
(`api_pulls` has no error text). `tests/test_rentcast_zip.py` now has the leak check from `test_rentcast_by_id.py`, and
it first caught a format string left with `body=%r` and no argument, which would have dropped the log line.

## 276. `radar_day.py --refetch` fails since `sql/054`, and would leave the likelihood map stale

**Status:** resolved 2026-10-29

`hailsys/radar/load.py:96` `delete_day` removes a day from `radar_zones`, `radar_zone_builds`, `radar_cells` and
`radar_days` (last changed 2026-10-22). `sql/054` (2026-10-24) added `likelihood_builds.day` → `radar_days`
(`fk_likelihood_builds_day`), and every loaded day now has a likelihood build (2,200 on `hail-dev`). The delete from
`radar_days` is refused: reproduced in a scratch build, `ERROR: update or delete on table "radar_days" violates foreign
key constraint "fk_likelihood_builds_day"`. `radar_day.py DAY --refetch` is the documented fix for a bad NOAA file
(`docs/command-ref.md`, items 246 and 247), so it fails when it is needed. Even if the delete went through, the day's
likelihood zones would stay built from the old cells.

**Fix:** `delete_day` deletes the day's `likelihood_zones` and then `likelihood_builds` first (`hail_ingest` has
`DELETE` on both), and the refetch rebuilds the day's likelihood map after the radar build (`radar_day.py` builds radar
zones only; `likelihood_ingest.py rebuild --days 30` would reach the day only if it is recent). A test that a refetched
day with a likelihood build is deleted and rebuilt.

**When:** before the next refetch, or the next change to `hailsys/radar/load.py`, whichever comes first.

**Related:** items 245, 246, 247, 254.

**Resolved 2026-10-29.** `load.delete_day` deletes the day's `likelihood_zones` and `likelihood_builds` (every set)
before the radar tables. After a `--refetch`, `radar_day.py` rebuilds the day's likelihood map as a `manual`
`likelihood_runs` run, after the radar commit; a `missing` or `suspect` day is skipped, and a failed rebuild exits 1
(`likelihood_ingest.py backfill` repairs it). Tests: `test_radar_load.test_delete_day_removes_the_likelihood_builds_too`
(fails with `fk_likelihood_builds_day` when the fix is reverted) and the new `tests/test_radar_day.py` (4 tests; a typo
and a removed rebuild were both caught). Full suite OK, 2,628 tests; the radar and likelihood modules OK as
`hail_admin`, 118 tests. `ingest` image rebuilt 2026-10-29 19:53Z and checked against the repo. The test edits and the
step 3 fixes were made by Claude at the developer's request.

## 277. `sql/011` was never applied to `hail-dev`; nothing records which migrations a database has had

**Status:** resolved 2026-10-29

A fresh build of `sql/001` to `061` and `hail-dev`'s live schema (`pg_dump --schema-only`, 5,949 lines each) differ in
one place: the comment on `ingest_runs.rows_skipped`. `hail-dev` still has `009`'s text ("Non-zero is the alert
condition"); `011_ingest.sql` (2026-09-09), a comment-only amendment, replaces it with "DO NOT alert on rows_skipped
> 0". So `011` was never applied there. Harmless in itself. The gap is that it could only be found by diffing schemas:
nothing records which files a database has had. From `062` on, migrations are applied by hand to two machines
(`hail-dev` and `rbi-hail01`), and a skipped file on production would go unnoticed the same way.

**Fix now:** apply `sql/011` to `hail-dev` (one idempotent `COMMENT ON`). **Decide:** whether to keep a record of
applied migrations (for example a table the apply step writes one row to per file), and how the apply step uses it.

**When:** apply `011` at the next migration; decide the record before `rbi-hail01` is built, since production starts
from the files and needs the record from its first migration.

**Related:** items 3, 237.

**Resolved 2026-10-29.** `sql/011` applied to `hail-dev` (through `loader`); a fresh build of `001` to `061` and
`hail-dev` then diffed at 0 lines. A record now exists: `sql/062` adds `schema_migrations` (filename, sha256, how,
applied_at, applied_by; insert-only, no grants to the app roles), and `scripts/migrate.sh` reports pending and changed
files, applies pending ones in order (`--apply`) and records each, and records a baseline once (`--baseline NNN`).
`tests/migrate_check.sh` (14 checks, throwaway container only; it refuses a cluster with `weather-property`) passes on
the script and fails 12 on a copy with a `$has-table` typo found while keying it in. `hail-dev` was bootstrapped:
`062` applied by hand, `--baseline 062` (62 rows), report `recorded 62, pending 0`; a fresh build through `062` by
`migrate.sh --apply` and `hail-dev` diffed at 0 lines. README, `docs/command-ref.md` (Migrations), CLAUDE.md
(Conventions), `docs/database-schema.md` and `docs/schema-review.md` updated. Production (`rbi-hail01`) is built with
`migrate.sh --apply` from empty, which records every file from the first.


## 278. Two rules held only in application code: report-row level and set on `send_log`, and `pull_zips` written at creation

**Status:** resolved 2026-10-29

- **`send_log` report rows.** `send.py` writes `level` and `zone_set_id` as a pair from `zonesend.report_levels`: both
  NULL, or both set (item 266). `send_log_snapshot_shape` (`sql/060`) does not require it for `basis = 'report'`, so a
  report row could record a level with no set. The 7 live report rows comply. In the database it would be one `CHECK`
  in a new migration: `basis <> 'report' OR (level IS NULL) = (zone_set_id IS NULL)`.
- **`pull_zips`.** Documented as written when its pull is created. `hail_app` has `INSERT`, so a row can be added to an
  old pull later; only the code prevents it. A trigger could refuse a row for a pull that is not `running`, or this can
  be accepted as application-layer.

Per CLAUDE.md, "if a rule must hold, it holds in the database"; neither rule is load-bearing for suppression or sending.

**When:** with the next migration that touches `send_log`, or before the first real send, whichever comes first.

**Related:** items 259, 266.

**Resolved 2026-10-29.** Both rules are in the database (`sql/063`): the `CHECK` `send_log_report_level_with_set`
(a report row's `level` and `zone_set_id` both NULL or both set), and the trigger `pull_zips_with_pull` (a zip only for
a pull whose `started_at` is `now()`, the transaction that creates it, as `jobs._create_zone_pull` writes them). No
`send_log` row on `hail-dev` broke the check before it was added. Tests: `test_zone_send_schema` (both report cases
refused) and `test_log_guards` (a pull takes zips in its own transaction; an hour-old pull does not); the three refusal
cases failed before `063` and pass after. The first use of `scripts/migrate.sh --apply` on `hail-dev`: report
`recorded 62, pending 1`, then applied and recorded `063`. A fresh build through `063` and `hail-dev` diff at 0 lines;
`tests/migrate_check.sh` all passed; full suite OK (2,631). The tests were added by Claude at the developer's request.


## 279. `send_log.template_id` and `sent_emails.template_id` have no index

**Status:** open (watch) (found 2026-10-29, schema review)

Postgres does not index the referencing side of a foreign key. The template list's "sends" and "last used" and the
`email_templates` guard's `EXISTS` on `sent_emails` (`sql/060`) filter on these columns. At 9 rows each it costs
nothing. Every other unindexed foreign key found is a "who did it" column pointing at `users`, which nothing filters on
and which is never deleted, or a table of a few thousand rows at most.

**When:** when `send_log` passes about 10,000 rows, or the template list or a template save gets slow.

**Related:** item 202.

## 280. `address_key` holds memory per row until the statement ends

**Status:** open (found 2026-10-30, testing item 3)

The generated column calls `standardize_address` per row. 300 calls peaked at about 47 MB on PostGIS 3.4 and about
158 MB on 3.6; 3,000 on 3.6 passed 1 GB and were killed. A whole-table `pg_restore` of `properties` (25,384 rows) was
killed at a 1.2 GB limit; it loaded in 800-row batches, with identical values. Not measured: a large RentCast pull.

**When:** before any `pg_dump` data moves to `rbi-hail01`, and before a pull large enough to matter.

**Related:** items 3, 233.

**Update 2026-11-02.** No data moves from `hail-dev` (`server-setup.md`, Data on a new server): production's RentCast
data starts empty, so this no longer bears on the build. **When:** before restoring `properties` from a `pg_dump`, and
before a pull large enough to matter.

**Re-checked 2026-11-09 (sweep).** A pull is not the risk: `upsert_listings` writes one statement per listing
(`hailsys/rentcast/upsert.py:119-121`), so the memory is released row by row. `rbi-hail01`'s pull 2 (2026-11-06, 24 zips,
4,147 listings, PostGIS 3.6) completed in 42 s; `properties` holds 4,194 rows. **When:** before restoring `properties`
from a `pg_dump` (in batches, as on 2026-10-30), which bears on item 233's `pg_dump` decision.

## 281. `docs/db-schema-diagram.md` stopped at `sql/061`

**Status:** resolved 2026-11-02

Found finishing item 130, and in the schema review of 2026-11-02. The diagram's newest section, drawn 2026-10-29, covers
`042` to `061`; `062` (`schema_migrations`), `063`'s two rules and `064`'s two triggers were not in it.

**Resolved 2026-11-02.** A section "sql/062 to sql/064" added in the same style.

**When:** the diagram gets a section with each schema review.

**Related:** items 130, 277, 278.

## 282. Nothing tested that `schema_migrations` refuses an update or a delete

**Status:** resolved 2026-11-02

Found in the schema review of 2026-11-02. `sql/062`'s trigger `schema_migrations_insert_only` refuses `UPDATE` and
`DELETE`, but `tests/migrate_check.sh` used the table only through `migrate.sh`, and `guard_test.sql` stops before `054`.

**Resolved 2026-11-02.** `tests/migrate_check.sh` has two more checks, "a recorded row cannot be changed" and "a recorded
row cannot be deleted": 16 of 16 pass in a throwaway `16-3.6` container, and both fail when the trigger is dropped.

**Related:** item 277.

## 283. `iem_data_utc_datetime_idx` is a prefix of `uq_iem_natural_key`

**Status:** accepted 2026-11-02

Found in the schema review of 2026-11-02, by §5's rule (an index whose columns are a prefix of a unique constraint is
redundant). `sql/004`'s `iem_data_utc_datetime_idx` is `(utc_datetime DESC)`; `uq_iem_natural_key` leads with
`utc_datetime`. Both are used on `hail-dev`: about 5,600 scans of the first, 3,300 of the second. Dropping the first saves
2.9 MB but sends date-range queries to the 10 MB unique index. Kept. `004` is frozen, so a removal would be a new
migration. The 2026-10-29 review reported no redundant index and missed this one.

**When:** if `iem_data`'s size or write speed becomes a concern.

## 284. `CHAR(n)` on the FIPS columns

**Status:** accepted 2026-11-02

`county_boundaries.county_fips CHAR(5)` and `state_fips CHAR(2)` (`sql/012`) and `municipal_boundaries.place_fips CHAR(5)`
(`sql/021`) break §3's no-`CHAR(n)` rule. Left open as a decision in `schema-review.md` §2 and never filed. FIPS codes are
fixed-width digits, so blank-padding never applies; changing the type is a migration on reference tables for no change
in behaviour. Accepted as they are.

**When:** if a FIPS code is ever compared with a `TEXT` column and fails to match.

## 285. The `dnc_list` copy to production is not written

**Status:** resolved 2026-11-05 (script written 2026-11-02)

Production starts from code and public sources, but `dnc_list` must come across: 769 rows on `hail-dev` (768 active,
1 removed), and a production send without them would reach people who asked not to be contacted. `added_by` and
`removed_by` point at `hail-dev`'s users, which will not exist on production. The plan: a small script that reads
`hail-dev`'s rows and loads them on production, keeping each row's address, date, source, reason and removal; `added_by`
and `removed_by` become production's `system` account, and the reason gains "copied from hail-dev, added by employee
N"; the counts are checked afterwards. The `sql/064` triggers link realtors as they arrive.

**When:** before the first send from `rbi-hail01`.

**Related:** items 130, 280; `server-setup.md`, Data on a new server.

**Update 2026-11-02.** `scripts/dnc_copy.sh` (`export FILE` on the source, `load FILE` on the target) is written and
tried: 769 rows exported from `hail-dev` and loaded into a throwaway database built through 064, with the same counts by
source and removal, and a re-run inserted nothing; a load that would weaken a suppression, and a file that is not an
export, are refused. **When:** the real copy, at step 5 of `server-setup.md`, Data on a new server; resolved once its
counts match.

**Update 2026-11-04 (developer):** run as part of setting up `rbi-hail01` (production has to exist first).

**Resolved 2026-11-05.** `dnc_copy.sh export` on `hail-dev`, the file copied over Tailscale, `dnc_copy.sh load` on
`rbi-hail01`: 768 active and 1 removed, the same as `hail-dev`. The file was then deleted on both machines (2026-11-06).

## 286. Actions tested only as refusals

**Status:** resolved 2026-11-02

The six admin user actions, `/admin/boot-all`, `/admin/dnc/discard`, `/pull`, `/match`, `/cc/connect`, `/cc/refresh` and
the `/account/password` change are reached only as refusals in `tests/test_web_smoke.py`. No test runs them as an allowed
user doing the work. `/pull` would spend RentCast calls and `/cc/*` would reach Constant Contact, so a test needs those
calls replaced, as `test_send_screen.py` does for a send.

**When:** before any of these routes is changed, test that route doing its work first.

**Related:** item 53.

**Part 1, 2026-11-02.** `tests/test_admin_users.py` (16, as `hail_app`) runs the admin user actions as an admin doing
their work, on one connection every `get_connection()` in `admin.py` and `views.py` is handed and that is rolled back
(`TestConn`, as in `test_pull_jobs.py`): create (and a duplicate or bad password refused), role change, deactivate,
reactivate, sign out one user and everyone, reset password, discard a staged DNC upload, and the own-password change;
an admin's own row and the system account are refused; the last active admin cannot be demoted (`sql/019`, set to check
at once). Checked that nothing is kept. Left: `/pull`, `/match`, `/cc/connect`, `/cc/refresh`.

**Part 2, 2026-11-02.** `tests/test_pull_match_cc.py` (12): `/pull` starts with the zips and estimate it recomputed, the
session's user and the storm's window, and starts nothing on a changed count, nothing to pull or bad input, and reports a
pull already running; `/match` runs the matcher for the storm's window as the session's user; `/cc/connect` keeps a
state and sends the admin to Constant Contact, the callback with it completes the connection once, and `/cc/refresh`
forces a refresh and shows the fixed error text. RentCast, the matcher and the token calls are replaced (each has its own
tests); nothing is written. With part 1, every action `test_web_smoke.py` reached only as a refusal is now also tested
doing its work.

## 287. The Cloudflare tunnel config is tracked, and it is `hail-dev`'s

**Status:** resolved 2026-11-02

`cloudflared/config.yml` is in git (decision log, "Tunnel topology", item 110: routing stays in git) and names
`hail-dev`'s tunnel ID, its credential file and `dev.roofbrokersinc-weather.com`. The same decision gives production its
own tunnel, credential and hostname (`app.roofbrokersinc-weather.com`). A production clone brings `hail-dev`'s config:
the `cloudflared` service would fail to find its credential, or would need a local edit that every `git pull` then
fights. Proposed: a per-machine config outside git (as `.env` is), a tracked example to copy from, and the compose
service reading the machine's file.

**When:** before the production tunnel is set up (`docs/deploy.md`, step 8).

**Related:** item 110; `docs/deploy.md`.

**Resolved 2026-11-02.** `cloudflared/config.yml` untracked and gitignored; `cloudflared/config.example.yml` tracked,
with placeholders for the tunnel ID and hostname. `hail-dev`'s file stayed on disk and its tunnel reconnected (four
connections). Decision log 2026-11-02; `docs/deploy.md` steps 2 (UID 1000) and 8.

## 288. The docs said "Deployed with Ansible where practical", and nothing uses Ansible

**Status:** resolved 2026-11-02

Found 2026-11-02, planning the production deploy. `CLAUDE.md` (Stack) and `docs/hail-consolidated.md` both said the system
is deployed with Ansible where practical. The repo has no playbook, inventory or role; both machines are built by hand.

**Resolved 2026-11-02 (developer decision).** Both now say deployed by hand, following `docs/deploy.md`. Ansible would be a
new tool for a build that happens once or twice; revisit if a third server or a second customer (item 238) makes the
hand checklist the slow part.

## 289. No release versions: nothing says which commit a machine runs

**Status:** resolved 2026-11-05 (built 2026-11-04, `24e01a8`)

Filed 2026-11-03 (developer request). The repo is in git with a GitHub remote (`justynlarry/Hail-System`; 527 commits on
`main`, no tags, no other branches). `rbi-hail01` is about to get its first deploy (`docs/deploy.md`), and nothing would
record which commit it runs, give that state a name, or let it be rolled back to a known good release. The developer
confirmed 2026-11-03 that "version control" here means **releases**, and wants the version shown in the app.

To settle:
- a version scheme (for example `v1.0`, `v1.1`), and what makes a change a new number;
- a git tag on each production deploy, and whether production deploys from `main` or a release branch;
- a changelog (`CHANGELOG.md` or the tag messages);
- the version shown in the web UI, for example "v1.2 · abc1234" in the footer, and where the web container reads it from
  (`web` bind-mounts the repo, so the running code is the working tree, not an image);
- a `docs/deploy.md` step that records the version deployed to each machine.

**When:** before the first deploy to `rbi-hail01`.

**Decided and built 2026-11-04 (developer's answers).** `vMAJOR.MINOR.PATCH`: PATCH for fixes, MINOR for anything people
will notice, MAJOR for a milestone; the first production deploy is `v0.9.0` and `v1.0.0` is the pilot (Phase 6).
Production runs an annotated tag pushed to GitHub, never `main`; no release branch. `scripts/release.sh vX.Y.Z` (and
`--check`) tags `main` only when the tree is clean, `main` is level with `origin/main`, the tag is new here and on
GitHub, and `CHANGELOG.md` has its section. `scripts/write_version.sh` writes `hailsys/VERSION` (git-ignored: the
`web` container mounts only `hailsys/` and cannot run git) as `<git describe --tags --always --dirty> <short commit>`;
`hailsys/version.py` reads it at startup and the footer shows "v0.9.0 · abc1234", or "development" with no stamp.
`CHANGELOG.md` has the `v0.9.0` section, untagged until the first deploy. `docs/deploy.md` §3, §5 and §12 and its
"Release running" line carry the steps; `tests/test_version.py`. Status stays open until `v0.9.0` is tagged and
deployed to `rbi-hail01`.

**Resolved 2026-11-05.** `v0.9.0` was tagged 2026-11-05 and deployed to `rbi-hail01`; `v0.9.1` (`aba8015`, the
`migrate.sh` fix, item 305) followed the same day and is what production runs. Decision log 2026-11-04 ("Item 289:
releases are tags; production runs a tag"). Found still open on 2026-11-09 in a parking-lot review: the item 154
pattern.

## 290. Templates did not reload from disk; the docs said they did

**Status:** resolved 2026-11-03 (developer's edit to `hailsys/web/__init__.py`; `web` restarted, `jinja_env.auto_reload` now `True`)

Found 2026-11-03, when the Storm Days redesign (item 201) did not show in the browser after a hard refresh. `web` runs
gunicorn without `--reload`, and `TEMPLATES_AUTO_RELOAD` was unset with debug off (checked in the container:
`jinja_env.auto_reload` is `False`). So each worker compiles a template the first time it uses it and keeps it, and an edit
to a template that has already been served needs `docker compose restart web`. `/static/style.css` is read from disk on
each request, so the page showed the new CSS over the old HTML. CLAUDE.md Conventions and `docs/deploy.md:182` both said
templates reload on their own; that came from item 260, whose incident fits either reading (the worker that raised had most
likely not yet loaded `pull_estimate.html`). `docker compose restart web` on 2026-11-03 put the new templates live.

**Fix:** `app.config["TEMPLATES_AUTO_RELOAD"] = True` in `create_app()` (`hailsys/web/__init__.py`), then a restart of
`web`; correct CLAUDE.md Conventions and `docs/deploy.md`.

**When:** now (it blocks seeing item 201's work).

**Resolved 2026-11-03.** The developer added `app.config["TEMPLATES_AUTO_RELOAD"] = True` to `create_app()`; after
`docker compose restart web` the app reports `jinja_env.auto_reload` `True`. CLAUDE.md Conventions and `docs/deploy.md`
now say templates reload because of that setting. A `.py` change still needs the restart (item 260).

## 291. `create_app()` built the Flask app twice

**Status:** resolved 2026-11-03 (developer's edit, the same one as item 290's)

Found 2026-11-03, reading `hailsys/web/__init__.py` for item 290. Lines 14–15 and 17–18 were the same
`app = Flask(__name__)` and `app.secret_key = …`; the second replaced the first. Harmless while nothing configured the
first app, but a setting added between them would have been silently lost. Present since `e819ebc` (the scaffold).

**Resolved 2026-11-03.** The developer deleted the second pair while adding item 290's line; `web` restarted cleanly.

## 292. Exports offered viewers a realtor download they could not use

**Status:** resolved 2026-11-03 (template fix in the item 201 Activity and Exports redesign)

Found 2026-11-03 (item 201 pass). `exports.html` showed the Realtors "Download CSV" link to every role, but
`/exports/realtors.csv` is `role_required("sender", "admin")`, so a viewer's click got a 403 page. Phase 4 greys actions
a role can't take rather than offering them. Item 153 (viewer access to agent contacts) is about what viewers may see,
not this.

**Resolved 2026-11-03.** A viewer now sees the button greyed (`action-disabled`) with "Needs sender access", as on
Storm Days' Pull; senders and admins get the link. The route's own role check is unchanged and still the authority.

## 293. Making hail zones the Send default hid the due follow-ups reminder

**Status:** resolved 2026-11-03 (developer's edit to `hailsys/web/sendzone.py`; template and test in the item 201 Send commit)

Found 2026-11-03 (item 201 Send redesign). `/send/` now opens on hail zones (`send.py:159`, developer's edit), but the
"Follow-ups ready to send" list was built only by the report view, so an admin opening Send no longer saw due drip
follow-ups, the one reminder that a campaign step is waiting for a click.

**Resolved 2026-11-03.** `sendzone.zone_index` passes `due_steps` (developer's edit), `send_zone.html` shows the same list
as the report page, and `test_send_screen.test_the_default_zone_page_lists_due_follow_ups_too` pins it on the default page.

## 294. Template editor remodel: usable by anyone, without memorising anything

**Status:** resolved (residuals) 2026-11-04: all ten slices built (slice 10 as option A). Residuals: a possible switch of
the formatted boxes to Quill (needs the developer's OK to install), and the defensive re-matching of tag markers if a
lone tag ever reappears after a delete on a freshly loaded page. Planned 2026-11-03; continues item 221.

Filed 2026-11-03 at the developer's request, from a brief the developer wrote with another assistant and the step-0
read of the editor in this session. **Goal:** someone who uses the editor 10 to 20 times a year, and remembers nothing
between visits, can build a template: no tag syntax, field names or pixel rules to learn. The developer: "right now,
it's a little intimidating, even for me."

**Hard constraints (from the brief).** The stored format does not change (`[b]…[/b]`, `[link=…]`, `{merge_field}` stay
as they are; the editor translates on screen only). The rendered email of every existing template must not change:
before slice 1, a test renders every saved template version with the sample storms and snapshots the HTML, and each
slice re-runs it. Saving still makes a new version. Validation that matters is enforced by the server as well as the
browser, and fails loudly. CSRF on every new endpoint. Ask before installing anything. One commit per slice. Python
and SQL are keyed in by the developer (CLAUDE.md); HTML, CSS, JavaScript and tests are written by Claude for this pass. **For this remodel the developer lets Claude edit
everything, Python included** (2026-11-03, "on this one, you can edit everything").

**Step 0 findings (2026-11-03, verified against the code).**
- Blocks are stored as JSON in `email_templates.blocks` and compiled to `subject`/`body` on save (`hailsys/email/blocks.py`).
  Thirteen kinds; the four storm blocks (headline, greeting, storm panel, listings) have no settings. Only the footer is
  required (once, last; it carries the CAN-SPAM notice), and its Remove is hidden rather than disabled. A template with
  no listings table is accepted today.
- There is no friendly title: `template_name` (`[A-Za-z0-9_-]{1,40}`, fixed) is the only name; the editor's "Page title"
  is the email's browser-tab title. `description` (300 characters) is editable until the template is first used.
- Sizes: paragraph 12/14/15/16 (default 16), heading 19/21/24 (default 24); every allowed size can be named, so sizes
  need no "Custom". Spacing: 0 to 40 in steps of 2 above and below paragraphs, headings and buttons (defaults below 20,
  12, 16). Proposed presets None 0, Tight 8, Normal 20, Roomy 32; any other stored value shows as "Custom (n px)" and is
  kept. The built-in uses 4, 12, 16, 22, 26 and 30, so many of its blocks will read Custom.
- Merge fields: `{total}`, `{storm_dates_label}`, `{largest_hail}`, `{nearest_miles}` in rich text, the subject and the
  preview line; `{schedule_url}` only as a link or button address. Button labels, the band title and testimonials are
  plain text. Tags: `[b]`, `[b=colour]`, `[i]`, `[color=colour]`, `[link=https://…]` or `[link={schedule_url}]`; seven
  colours; nesting at most 4; no `[[`.
- Click-in-preview (slice 7) needs preview-only block markers from Python: a block draws one to three email rows, so
  the page cannot map a click by order. A WYSIWYG box (slice 10) cannot easily round-trip byte-identically
  (`[b][i]` and `[i][b]` look the same, as do `[b=navy]` and `[b][color=navy]`).

**Decisions (developer, 2026-11-03).**
- The **listings table is required** in a report template, as the footer is: an email about a realtor's listing that
  does not list it is broken. Server-side rule (Python), and the Remove control shown disabled.
- **Friendly titles reuse `description`**; no migration. The internal name is generated from the title.
- The **no-JavaScript path stays**: the editor's script already falls back to it when a request fails.
- **Order:** 1 → 2 → 3 → 5 → 6 → 4 → 7 → 8; slices 9 (merge-field chips) and 10 (toolbar text editor) deferred until
  the rest has been used. Library options are proposed before anything is installed.

**Slices.**
1. **Plain labels.** Block types named for what they look like; help text cut to what is needed. Also the raw
   `[[trackingImage]]` dropped from the editor preview (display only). Done when the render diff is empty.
2. **Collapsed blocks.** One-line summary per block; one open at a time; the open block survives a redraw.
3. **More options.** Sizes and spacing as named choices, exact pixels behind "More options"; an unmatched stored value
   shows as Custom and is saved unchanged. Done when the render diff is empty and an unedited save stores identical values.
5. **Guardrails.** Footer and listings Remove disabled, not hidden; listings required on the server; a plain message
   beside the offending block (the server already refuses unknown merge fields and bad links).
6. **Start choice.** "Start from a previous email" (any template, copied) or the built-in; the original is untouched.
4. **Automatic internal name** from the friendly title (lowercase, underscores, at most 40, a numeric suffix on
   collision), stored with the title as the description.
7. **Live side-by-side preview** with click-a-block-to-open; markers in the preview only, never in a sent email.
8. **Add a section anywhere,** with a picker showing a small picture of each block type; footer stays last.
9. *(deferred)* Merge-field chips. 10. *(deferred)* Toolbar text editor.

**Not in scope:** zone templates, which the editor does not build.

**When:** now, slice by slice, each one reported with its render-diff result.

**Progress.**
- *Baseline, 2026-11-03* (`45dc839`): `tests/test_template_render_snapshot.py` and 42 renderings in
  `tests/snapshots/template_render.json`, written before any slice.
- *Slice 1 done, 2026-11-03:* block types named for what they look like (Text, Picture, Dotted line, Blue box with a
  checklist, Customer review, Row of logos, Storm details box, The agent's houses ...), field labels and help in plain
  words, choice menus in words (the stored values unchanged), the storm blocks marked "filled in automatically", the
  footer's reason given, and `[[trackingImage]]` dropped from the editor preview. Render diff empty (42 of 42).
- *Slice 2 done, 2026-11-03:* each block with settings is a one-line header (number, type, first words) with
  ↑ ↓ × buttons, closed by default and opened one at a time (`hailsys/web/static/blockfold.js`, its own script beside
  `templates.js`). The open block follows Move, a new block opens after Add, `#bN` opens a block on load, and a block
  with a server problem opens and is marked; a live problem only marks its block. × asks before removing a block with
  settings. Without JavaScript every block stays open. Render diff empty (42 of 42); `tests/js/blockfold_check.js`.
  *Fix, 2026-11-03 (developer's report):* an opened block's fields were pushed right, under the preview. The slice 2
  CSS floated the block's legend, so the fields were laid out beside an ordinary float, and a fieldset never shrinks
  below its widest unbreakable content (the header does not wrap). The legend is no longer floated and `.tpl-block`
  has `min-width: 0`; the developer confirmed the layout in the browser.
- *Slice 3 done, 2026-11-03:* sizes in words (text Fine print/Small/Medium/Normal, headings Small/Medium/Large;
  every allowed size is named, so sizes are never Custom) and colours capitalised, from `blockform.py`. Space above and
  below as None/Tight/Normal/Roomy (0, 8, 20, 32) menus that are never posted; the exact box under "More options" is
  still the saved field, kept in step by `hailsys/web/static/tplpresets.js`, and any other stored value shows as
  "Custom (n px)". Without JavaScript the menus stay hidden. Render diff empty (42 of 42); a page round-trip test (the
  form read the way a browser posts it) gives back the starter exactly, Custom spacings included;
  `tests/js/tplpresets_check.js`.
- *Slice 5 done, 2026-11-03:* the listings block ("The agent's houses") is required: `blocks.check_required`, called
  by `templatestore.save_blocks` (every editor save, so a hand-made POST is refused) and by the editor preview (shown
  as a whole-template problem). Not in `clean_template`, so small test fixtures still compile. `remove_block` keeps it
  as it keeps the footer; both show their Remove disabled, with the reason on hover, and a REQUIRED tag. Unknown
  merge fields and bad links were already refused by the server beside their block, and the unsaved-changes warning
  already existed. Both saved block templates had the listings block. Test fixtures that saved a template without it
  (`test_preview`, `test_templatestore`, `test_emailadmin`, `test_zone_templatestore`) now include it. Render diff
  empty (42 of 42).
- *Slice 6 done, 2026-11-03:* "New template" opens `/templates/start`: the built-in, a copy of any active block
  template (also a Copy button on each row of the list), or Blank (`blockform.blank()`: the listings block, the footer
  and the standard subject). Each opens the editor as a new, unnamed template with a note saying where it started; a
  copy is only read (`load_blocks`), so the original never changes, and an unknown, retired or non-block name returns
  to the start page. Blank is `?start=blank`, since a template may be called "blank"; `/templates/new` alone is still
  the built-in. Render diff empty (42 of 42).
- *Slice 4 done, 2026-11-03:* a new template asks "Name this template" (any words, at most 100 characters) instead
  of an internal name. On Create, `templatestore.name_from_title` makes the name (lowercase letters and digits joined by
  underscores, at most 40, `_2`, `_3` ... when any version, active or retired, in any case, or a built-in already has
  it), and the title is stored as the description in the same transaction; `tplname.js` shows the name as you type,
  with the same rules (a Python and a Node test share the examples). A save posted with a name and no title keeps that
  name. Accented letters drop out of the name ("Café" gives `caf`); the title keeps them. The developer created
  `throwaway_template` and "Throwaway Template 2" (`throwaway_template_2`) on `hail-dev` to check it. Render diff empty
  (42 of 42).
- *Slice 7 done, 2026-11-03:* a click in the editor preview opens that block in the form (and brings it into view; a
  one-line storm row is flashed), hovering outlines it, and a click never follows a link inside the preview
  (`hailsys/web/static/tplpreview.js`). The preview frame is `sandbox="allow-same-origin"` with no `allow-scripts`, so
  nothing in it runs but the page's script can see the click. Each block's rows carry `data-block="N"` from
  `blocks.compile_blocks(mark=True)`, asked for only by the on-screen preview (`preview.build_preview(mark_blocks=True)`):
  `testsend.py` reuses `build_preview`, so the marks are off by default and tests pin a test send and a saved template
  free of them. The size limit and the Gmail warning ignore the marks. The snapshot test now also requires the marked
  preview, marks removed, to equal the unmarked one. Two bugs caught before the browser: an unreadable frame raised, and
  a srcdoc frame's first, empty about:blank document would have been hooked instead of the email (hooks are now per
  document). The developer confirmed clicking works. Render diff empty (42 of 42).
- *Slice 8 done, 2026-11-03:* a faint "+ Add a section here" line before every block, the footer included, never after
  it; it opens a picker (`hailsys/web/static/tplpicker.js`) of the block types, each with a small drawing
  (`_block_pictures.html`, inline SVG in theme colours) and a one-line hint (`blockform.KIND_HINTS`). A choice fills
  the hidden `add_at` field and presses the existing Add button, so it is the same server action; `add_block` takes the
  place, and a missing, bad or below-footer one adds just above the footer. `blockfold.js` opens the new block where it
  landed. The arrows and the Add a block menu (the no-JavaScript path) stay. Drag handles skipped (developer): a move is
  a one-step server action, so dragging would need a new move-to action and touch support. Render diff empty (42 of 42).
- *Slice 8 follow-ups, 2026-11-03 (developer's review):* the insert lines between blocks broke the page up, so each
  block's own line has a + (hover: "Add a section above"; the footer's adds at the end) and the picker opens just above
  that block. The fieldset header is floated full width with `.tpl-body` cleared, so a block's box and background wrap
  the whole header line instead of starting halfway down it. The picker is exactly two equal columns (one when narrow),
  no wider than the left column, its drawings carry their own size and colour, and it closes and goes back to the form
  when a redraw drops it (a later choice raised). The developer's screenshot of the picker in one line under the preview
  turned out to be a stale script and stylesheet in the browser (DevTools' Disable cache had switched itself off).
- *Slices 9 (merge-field chips) and 10 (toolbar text editor):* deferred until the developer has used slices 1 to 8.
- *Slice 9a done, 2026-11-04 (the developer asked for slice 9 after using 1 to 8):* the subject ("Your own text") and the
  preview line are editable boxes in which merge fields are labelled chips (`blockform.CHIP_LABELS`: Number of houses,
  Storm date(s), Largest hail size, Distance to nearest report), from `hailsys/web/static/tplchips.js`. The input stays
  in the form, hidden, and is rewritten only on an edit, so an unedited save posts what it loaded. A chip cannot be
  half-edited; paste is plain text on one line; Enter and drop are refused; an "Insert storm detail" menu puts a chip at
  the cursor. `tests/js/tplchips_check.js` round-trips every kind of stored text. Without JavaScript the plain boxes stay.
- *Slice 9b done, 2026-11-04:* every field that takes merge fields is a chip box (text and the blue box's intro and
  checklist multi-line, a heading one line), marked `data-chips` in `_editor_blocks.html`. In a multi-line box Enter
  adds a line break as text and a paste keeps its lines; a final line break gets a filler `<br>` that is never read
  back. The toolbar is handled by `tplchips.js` for a chip box and kept from `templates.js` (which would edit the hidden
  field): B, I, Colour and Link wrap the selection in the same tags, Insert field puts in a chip. Boxes are remade
  after a redraw of the block list. The developer checked it in the browser. Render diff empty (42 of 42).
- *Slice 10, option A, done 2026-11-04:* the developer chose, of three proposed options (A: tag markers with live
  styling, no library; B: a hand-built formatting editor; C: Quill, needing an install), A first, with Quill a possible
  later switch. In a box for a formatted field each tag is a marker that cannot be edited ("Bold ▸" ... "◂ Bold") and
  keeps its own text (`data-src`), so `[b=navy]` reads back as `[b=navy]`; the text between a pair is drawn as the email
  draws it, in the email's palette (passed as `<script id="tag-palette">`), on a white box. The toolbar adds a linked
  pair; deleting either marker of a linked pair removes the other (the text stays, unformatted), and a marker unmatched
  in the saved text is left for the server to flag. The browser's undo does not restore a removed pair (developer:
  accepted). All of it sits in one section of `tplchips.js`, so Quill could replace it behind the same hidden field. A
  first try showed "[b] is never closed" after a delete; it came from a tab still running the previous script and did
  not recur on a fresh load, so the proposed defensive re-matching was not added (add it if a lone tag ever reappears
  after a delete on a fresh page). Render diff empty (42 of 42).

**Related:** items 201, 203, 220, 221.

## 295. The Territory recolour shipped with a JavaScript check still pinning the old colours

**Status:** resolved 2026-11-03 (fixed in the item 294 slice 1 commit)

Found 2026-11-03 running the full suite in the `test` service. `bf3e6e8` (item 201, Territory) changed `map.js` to
colour the report points and circles by storm, but `tests/js/map_check.js` still checked colour by source ("a known
source keeps its colour on point and circle", "an unknown source is grey"). The commit was tested with the Python tests
in the `web` container only, which does not run `tests/js/` (nor mount `systemd/` and `planning/`).

**Fixed 2026-11-03:** the two checks were replaced by nine storm-colour checks: the newest storm takes the first colour,
one colour per local date and report type, a point and its circle alike, the colour from a CSS class and not the
script, the eleventh storm grey rather than a repeat, and the reporter in the tooltip.

**Lesson:** before a commit that touches `hailsys/web/static/*.js`, run the full suite in the `test` service
(`docker compose --profile test run --rm -T test`, `docs/command-ref.md`), not only the Python tests in `web`.

## 296. Browsers behind the Cloudflare tunnel could run stale CSS and JavaScript after a change

**Status:** resolved 2026-11-04 (static links versioned; same commit)

Found 2026-11-03, during item 294: the developer's browser at `dev.roofbrokersinc-weather.com` ran a `tplpicker.js` and
a stylesheet from before the change (screenshot: the picker opened inside a block header, the drawings unstyled), and
the `web` log showed no request for the new files in 40 minutes, although the origin sends `Cache-Control: no-cache`.
It cleared when DevTools' Disable cache was switched back on, which staff will not have. Static links carried no
version, so a changed file kept its address and a kept copy (in the browser, or let through by Cloudflare) was used.

**Resolved 2026-11-04.** `create_app()` has a `url_defaults` hook that adds the file's modification time as `?v=` to
every `url_for('static', ...)`, on every page: a changed file gets a new address, an unchanged one keeps its address and
still caches, a missing file gets no version and still 404s, and an explicit `v=` is left alone.
`tests/test_static_version.py` pins it; one editor test that matched the bare script address now allows the version.

## 297. The match page's Incomplete box says "zip s"

**Status:** resolved 2026-11-04 (item 201 match-page pass)

Found 2026-11-04 reading `matches.html:18` (item 201 match-page pass): `zip {{ '' if storm_zip_count == 1 else 's' }}`
has a space before the plural, so a storm touching 14 zips reads "14 zip s". **Fix:** drop the space. **When:** with the
match page pass (item 201).

**Resolved 2026-11-04.** The space is gone; `tests/test_match_page.py` checks "zips".

## 298. The consolidated brief and other documents drifted behind the 2026-10-14 to 2026-11-04 work

**Status:** resolved 2026-11-04 (same session)

Found 2026-11-04 when the developer asked for a review of every document in `docs/`. `hail-consolidated.md` says it was
last synced 2026-10-14 and still describes Phase 5 as groundwork, with no Phase 5b or 5c, the item 201 pass, the item 294
remodel or releases (item 289), and a file map ending at `sql/041`. The decision log had no entries for 2026-11-03/04;
`command-ref.md` (restart rule, releases, test count) and `phases.md` (Phase 5 progress) were behind. The parking-lot
header still said item 202 read `built`. Same problem as item 212 (resolved 2026-10-14), recurring: nothing updates the
documents when features land.

**Fixed in the same review (2026-11-04):** the parking-lot header, the decision log (four entries), `command-ref.md`,
`phases.md` and a note on `email_templates.description` in `database-schema.md`. **Left open for:** the re-sync of
`hail-consolidated.md`, done next in the same session.

**When:** the consolidated re-sync before the first deploy to `rbi-hail01` (it is the handoff document).

**Resolved 2026-11-04.** `hail-consolidated.md` re-synced (header, §2's opening and a new 2026-10-14 to 2026-11-04
subsection, §5's 63 tables, §6 the condensed decisions, §7 the new traps, §8 the new sources, §10 the files added; §3, §4,
§9 and §11 to §13 not re-checked, and said so). Facts taken from the repo, the database and the decision log, not from
memory. The underlying cause (nothing updates the documents when features land) is unchanged:  a review like this one is
still what catches it.


## 299. Session and sign-in hardening: no Secure cookie, no session lifetime, no limit on failed sign-ins

**Status:** resolved 2026-11-05 (found 2026-11-04, production-readiness audit)

`create_app()` (`hailsys/web/__init__.py`) sets no `SESSION_COOKIE_SECURE` and no session lifetime
(`PERMANENT_SESSION_LIFETIME`, or an idle limit checked in `auth.load_current_user`). Flask's session cookie is a
browser-session cookie with no expiry of its own, so a staff member whose browser stays open stays signed in
indefinitely; the server-side checks (`is_active`, `sessions_invalidated_at`, the global sign-out) only act when an
admin acts. The login view (`hailsys/web/views.py:356`) has no limit on failed attempts per user name or per address.
Both are reduced, not removed, by what sits in front: Cloudflare Access (one-time PIN) for staff, Tailscale for the
developer. The Secure flag must not break `hail-dev` reached over plain `http://127.0.0.1:8000`; both Access paths are
HTTPS. Not found filed: `grep -i cookie` and `brute|lockout|throttl` over `docs/` had no match for this.

**When:** before staff accounts are created on `rbi-hail01` (`docs/deploy.md` §7).

**Resolved 2026-11-05.** Three decisions, the developer's (2026-11-04):
1. **Cookie:** `SESSION_COOKIE_SECURE = True` and `SESSION_COOKIE_SAMESITE = "Lax"` in `create_app()`, everywhere. Both
   browser paths are HTTPS (the Cloudflare tunnel, Tailscale serve); browsers accept a Secure cookie on
   `http://localhost`; Werkzeug's test client matches cookies by domain and path only, so the tests are unaffected
   (checked in its source). Fixed safety settings, in code. HttpOnly was already Flask's default.
2. **Session length:** `settings.session_max_hours` (`sql/067`, default 12, 1 to 72), on the admin page as "Sign out
   after (hours)" and logged to `settings_history`. Counted from sign-in (`issued_at`), checked in
   `auth.load_current_user` on every request, so a change applies to open sessions; a session with no `issued_at` is
   too old; the person is told why. No idle timeout: the template editor and send confirm pages can sit without a
   request while someone works, and an idle limit would lose what they typed. A send already running is not stopped
   (its thread holds the `emp_id` it started with).
3. **Failed sign-ins:** `login_attempts` (`sql/067`; `ok`, `failed`, `locked`). Five `failed` for one name inside 15
   minutes and since its last `ok` refuse the name, with the wrong-password message and without checking the
   password, until the oldest leaves the window (`auth.login_locked`; `LOGIN_FAILURE_LIMIT`, `LOGIN_FAILURE_WINDOW`
   in code, as safety limits). Counted by the name as typed, so a name that is not an account locks the same way. A
   `locked` attempt is not counted, so retrying does not extend it. Per name, not per address: every request reaches
   `web` from `cloudflared` or Docker's gateway. A delay instead of a refusal was rejected: it holds one of two workers.
   Accepted: anyone past Cloudflare Access can lock a known name for up to 15 minutes.

Tests: `tests/test_sign_in_limits.py` (16, on the real database, rolled back);  `test_admin_drip.py` posts the new
field;  `test_web_smoke.py` catches its failed login's write and counts `login_attempts`. Suite in the `test` service:
2,809 tests, OK (skipped=390). The migration was dry-run as `hail_admin` with `ROLLBACK` in place of `COMMIT` before
it was applied (2026-11-05 00:00:25Z); `login_attempts` empty after the suite. Steps 1 to 5a keyed in by the developer;
5b to 9 and the fixes found in the read-back (a migration file name with a leading space, a misspelled table, the
function's missing `BEGIN` and `emp_id` assignment, the `SELECT` and a key in `auth.py`) entered by Claude at the
developer's request. The file name is item 303. `database-schema.md`, `deploy.md` §7 and §8 (the Access session
duration, set in the Cloudflare dashboard, is to be checked and written down) and `CHANGELOG.md` updated.

## 300. Production would install different package versions from the ones tested on `hail-dev`

**Status:** resolved 2026-11-04 (found the same day, production-readiness audit)

`requirements.txt` pins `psycopg`, `flask`, `Flask-WTF` and `cryptography` but not `gunicorn`, and nothing pins what
they pull in (Werkzeug, Jinja2, itsdangerous, and so on): there is no lock file. The base images use moving tags
(`python:3.12-slim` in `docker/app.Dockerfile` and `docker/ingest.Dockerfile`). `docs/deploy.md` §5 builds the images
fresh on the new server, so `rbi-hail01` gets whatever is current on its build day, not what `hail-dev`'s images
(built 2026-10-29 to 2026-11-02) were tested with: the two machines are meant to be built alike (CLAUDE.md). Fix in
outline: a full pin set taken from the tested image (`pip freeze` in `web` and `ingest`), and base images by exact
tag or digest; a change to how the system is built, so `deploy.md` changes in the same commit.

**When:** before the first `docker compose build` on `rbi-hail01`.

**Confirmed before the fix (2026-11-04).** The four Python images on `hail-dev` held three package sets, from
Dockerfiles that had not changed between their builds:

| | Running `web` (built 2026-10-30) | `web`/`app` tagged (2026-11-02) | `test`, `ingest` (2026-10-29) |
|---|---|---|---|
| Python | 3.12.15 | 3.12.16 | 3.12.16 |
| WTForms | 3.2.2 | 3.3.2 | 3.3.1 |
| pycparser | 3.0 | 3.12 | 3.12 |

The other 13 packages and Debian 13.7 matched. The running `web` was older than its tag because a restart keeps the
container's image (item 302).

**Resolved 2026-11-04.** `requirements.txt` pins all 16 packages, the transitive ones included, to the `test` image's set
(the one the suite last ran on): WTForms 3.3.1, pycparser 3.12, gunicorn 26.2.0. `docker/app.Dockerfile` and
`docker/ingest.Dockerfile` build `FROM python:3.12.16-slim-trixie` (an exact Python and Debian release; a tag, not a
digest, so Docker Hub's OS-patch rebuilds of that tag still come through, by choice). All four images rebuilt:
`pip freeze` and `python -V` identical in `web`, `app`, `test` and `ingest`, and equal to `requirements.txt`. Suite in
the `test` service: 2,793 tests, OK (skipped=390). Keyed in by the developer. A version changes only by editing
`requirements.txt` or the `FROM` line, rebuilding, and running the suite. `loader` (`postgis/postgis:16-3.6`, no pip)
and the `postgis` and `cloudflared` service images were not changed: tags, not digests.

## 301. No error page for a server error: a broken page shows Flask's bare "Internal Server Error"

**Status:** resolved 2026-11-05 (found 2026-11-04, production-readiness audit; low)

`create_app()` registers handlers for `CSRFError` and 413 only. Any other exception, including the `StrictUndefined`
error a template raises on a missing value (on purpose, so a missing value is loud), reaches the user as Flask's plain
500 text with no navigation and no sign of what to do. The traceback is in the `web` log either way; the gap is only
what staff see.

**When:** at the pilot (Phase 6), or the first time a member of staff reports the bare page, whichever comes first.

**Resolved 2026-11-05.** `create_app()` (`hailsys/web/__init__.py`) registers `@app.errorhandler(500)`, which renders
`hailsys/web/templates/server_error.html` with a 500. Flask logs the traceback before the handler runs, so the `web`
log is unchanged. The page is standalone, not `base.html`: the fault being reported may be in the layout or in what it
reads, and the page that reports it must not fail the same way (if it does, gunicorn's bare page shows, as before). It
takes one value, the time in `DISPLAY_TZ`, so staff can say when it happened and the log line can be found; it shows
nothing of the error itself; it warns that an action button (a pull, a match, a send, a save) may have gone through
before it is pressed again, since a repeated pull spends RentCast requests; and it links back to Storm Days.
`tests/test_server_error_page.py` (3 tests, no database: the startup sweep is patched out and `/login`'s render made
to raise; the app is not in testing mode, which would re-raise instead) pins the 500 and the page, that the error text
is not shown, and that the traceback still reaches the log. Full suite OK, 2,812 tests. Keyed in by the developer; the
time-format fix (`%H: %M` to `%H:%M`) and the comment above the handler applied by Claude at the developer's request.
**Not covered:** 403 and 404 still show Werkzeug's plain pages (outside this item).

## 302. A restarted `web` keeps its old image, and `status.sh images` reports OK

**Status:** resolved 2026-11-04 (found the same day, item 300 work)

Found 2026-11-04. The running `web` container had been created 2026-10-30 from image `91f564…` (Python 3.12.15,
WTForms 3.2.2), while `hail-system-web:latest` was a 2026-11-02 build (3.12.16, WTForms 3.3.2): every
`docker compose restart web` since had restarted the same container, and a container keeps the image it was created
from. Recreating it takes `docker compose up -d --force-recreate web` (below). (A second case the same day was not this: `web` was recreated at
23:01:03Z and the final item 300 rebuild was tagged at 23:04:06Z, so it was one build behind because nothing had run
since, not because a restart kept it. Docker's events log showed the order.)

Two things let it go unseen:
1. **`scripts/status.sh images`** (`cmd_images`) compares the tagged image's build time with the repo files it depends
   on, and never asks which image the running container uses. It read "web built 2026-11-02 OK" while users were on
   the 2026-10-30 image.
2. **`docs/deploy.md` §12** said to rebuild `web` when needed and then `docker compose restart web`, which on
   `rbi-hail01` would leave the rebuilt image unused in the same way. `docs/command-ref.md`'s "restart vs up -d" note
   named only compose-file changes.

**Plain `up -d` is not enough either (observed 2026-11-04).** After the final item 300 rebuild (tagged 23:04:06Z),
`docker compose up -d web` printed `Running` and changed nothing: Docker's events log shows no `web` activity from
23:03 to 23:08. `docker compose up -d --force-recreate web` recreated it at 23:08:39Z on the tagged image (`d72bca…`).
Docker Compose v5.6.1. **Cause not found:** the old container's `com.docker.compose.image` label (`sha256:4d0f…`)
matched neither the image it ran (`3fa444…`) nor the tag (`d72bca…`), so why Compose saw nothing to change is not known.

**Fixed 2026-11-04 (docs):** `deploy.md` §12 says `up -d --force-recreate web` after a rebuild, with the check (the
container's `.Image` against the tag's `.Id`), and `command-ref.md` says the same (first written as plain `up -d` in
`1eb925b`; corrected the same day). **Open, and now the part that matters most, since nothing else shows this
failure:** `cmd_images` should also compare
`docker inspect` of each running service container with its tagged image and say STALE when they differ (code, keyed in
by the developer).

**When:** the `status.sh` change before the first update to `rbi-hail01` (`deploy.md` §12).

**Resolved 2026-11-04.** `scripts/status.sh` `cmd_images` now finds each running container of each service by
Compose's labels (`com.docker.compose.project`, `.service`, `.oneoff=False`; not `docker compose ps`, which needs `.env`),
compares its `.Image` with the tag's `.Id`, and prints, under that service's line,
`OLD IMAGE: <container> runs <id>, the tag is <id>.  docker compose up -d --force-recreate <service>`. One-off `run`
containers and stopped ones are left out (the exited `app-1` from September would otherwise always show). Informational,
like the rest of `images`: the exit status is unchanged. Checked: `bash -n`; on the live stack four `OK` lines and no
warning (`web` on `d72bca…`); with a shell-function stand-in for `docker` reporting `3fa444…` for running containers, the
warning appeared under `web` only and the exit status stayed 0. No Docker state was changed by the check. shellcheck is
not installed here, so it was not run. Written by Claude at the developer's request (an exception to the keyed-in rule,
2026-11-04). `deploy.md` §12 and `command-ref.md` now point at the check.

**Related:** items 289, 290, 300.

## 303. `migrate.sh` silently skips a `.sql` file whose name does not match its pattern

**Status:** resolved 2026-11-05 (found the same day, item 299 work)

`scripts/migrate.sh:40` lists migrations with `ls "$SQL_DIR" | grep -E '^[0-9]{3}_[a-z0-9_]+\.sql$'`. A file that
misses the pattern is dropped without a word. Found when `sql/067_sign_in_limits.sql` was saved as
`sql/ 067_sign_in_limits.sql` (a leading space): the report showed nothing pending, `--apply` applied nothing, and
nothing said a file had been passed over. The code that needed the migration would then have failed on every
signed-in request after the restart. Caught only by reading the database (`schema_migrations`, the column) before
the restart. A capital letter, a hyphen or a two-digit number would be skipped the same way.

**Fix in outline:** list every `*.sql` in `sql/` that the pattern did not take, apart from the known
non-migrations (`guard_test.sql`, `dev_*.sql`), and stop with an error naming them, so a misnamed migration cannot
pass silently (CLAUDE.md: failures should be loud). Code, keyed in by the developer.

**When:** before the first migration on `rbi-hail01` (`docs/deploy.md` §6).

**Resolved 2026-11-05.** `scripts/migrate.sh`, right after it lists the migrations, lists every other `*.sql` in the
folder, leaves out `guard_test.sql` and `dev_*.sql`, and stops with
`not a migration name (NNN_name.sql, lower case), so not applied: '<name>' ...`, each name quoted so a leading or
trailing space shows. In report mode as well as `--apply`, and before the duplicate-number check, so it is the first
thing said. `tests/migrate_check.sh` gains four checks: the guard and dev seeds are not refused; a name with a
leading space is refused by name and nothing is applied; a capital letter is refused the same way. In a throwaway
`postgis/postgis:16-3.6` container: 20 checks, all passed. On `hail-dev` the report still reads `recorded 67, pending 0`
(its nine dev and guard files pass). The filter was also checked on a copy of `sql/` with `' 068_x.sql'`, `068-x.sql`,
`068_X.sql` and `68_x.sql` added: all four named. Entered by Claude at the developer's request.

**Related:** items 277, 299.

## 304. The new-server docs: they copy all of `data/` and `reference/`, and read `.env` and prompt for passwords wrongly

**Status:** resolved 2026-11-05 (found the same day, during the `rbi-hail01` build)

`docs/deploy.md:95` and `docs/server-setup.md:264-289` say to rsync `data/` and `reference/` from `hail-dev`, and
`server-setup.md:178` says to copy `data/` before the reference load. The load needs only the two extracted TIGER
folders: `scripts/load_reference.sh:35-36` reads `data/raw/tiger/tl_2025_us_zcta520/` and `tl_2025_us_county/`, and
everything else it and `load_coverage.sh` load comes from `planning/` and `config/` in the clone. `reference/` holds
three real suppression exports (the Airtable list and two Constant Contact unsubscribe CSVs) that nothing on a server
reads; copying it breaks `deploy.md`'s own rule that only the suppression list moves from `hail-dev`, and only by
`scripts/dnc_copy.sh` (step 7). `data/` also carries the IEM archive CSVs (the backfill downloads from IEM instead), the
TIGER zips (re-downloadable) and the parked permits research, some of it possibly homeowner records. About 2 GB moves
where 915 MB is needed.

For `rbi-hail01` (2026-11-05) only the two TIGER folders were copied, by `rsync --relative` from `hail-dev`, and a second
dry run sent nothing (959,120,337 bytes, matching). **Fix:** both documents name `data/raw/tiger/tl_2025_us_zcta520`
and `tl_2025_us_county` only, with the `--relative` command, and say why `reference/` stays behind.

**Also found 2026-11-05, creating the first admin on `rbi-hail01`:**
- **`.env` read literally.** `server-setup.md:173` takes the admin password with
  `grep '^POSTGIS_ROOT_PASSWORD=' .env | cut -d= -f2-`, and `parking-lot.md` (the `PERMIT-STACK-API` item) gives the same
  advice for reading single values. Compose reads `$$` in a `.env` value as one `$`; `grep | cut` passes it as written.
  `rbi-hail01`'s value has `$` in it: 17 characters as written, 16 as Compose resolves it, so `migrate.sh` (through
  Compose) signed in and `create_user.py` got `password authentication failed for user "hail_admin"`. Sourcing the
  file (`. ./.env`) is wrong too: the shell turns `$$` into its own process id. No script reads `.env` this way (checked
  `scripts/` and `systemd/`), only the docs. Worked around by taking the value through Compose:
  `PW=$(docker compose run --rm --no-deps -T --entrypoint sh loader -c 'printf %s "$PGPASSWORD"')`. **Fix:** the docs
  read values that way, and `deploy.md` §4 says a value containing `$` must be written `$$` (the generator lines it
  gives make none).
- **`-T` on a password prompt.** `server-setup.md:174` runs `create_user.py` with `docker compose run -T`. The script
  asks for the new password with `getpass`, which cannot hide input without a terminal, so the password shows as it is
  typed. Run without `-T` on 2026-11-05. **Fix:** drop `-T` from that line, and say why.

**When:** before the next server is built, or at the next document review (`deploy.md` §0), whichever comes first.

**Resolved 2026-11-05 (docs only).** `deploy.md` §3 copies the two TIGER folders only and says why `reference/` stays
behind; §4 says a `$` in a value is written `$$` and gives the Compose line for reading a value back.
`server-setup.md`, "Data on a new server": the first admin takes the password through Compose and runs `create_user.py`
without `-T`, with the reasons; step 3 copies the TIGER folders; step 5's `scp` names `rbi-hail01` by its Tailscale IP
(its short name does not resolve from `hail-dev`, as the rsync showed). "To move files untracked in git" is the
`--relative` rsync of the two folders, with the dry-run check and what stays behind. The old advice in the
`PERMIT-STACK-API` item is left as written (it is that item's history); this entry supersedes it. Nothing else in
`docs/` copies `reference/` or reads `.env` with `grep | cut` (checked).

## 305. `migrate.sh` refuses a brand-new database: PostGIS's own table counted as "tables but nothing recorded"

**Status:** resolved 2026-11-05 (found the same day, first `--apply` on `rbi-hail01`)

The first `migrate.sh --apply` on `rbi-hail01` stopped with "this database has tables but nothing recorded", having
applied nothing. The `postgis/postgis` image installs PostGIS, `postgis_topology`, `fuzzystrmatch` and
`postgis_tiger_geocoder` into the database it creates, so a brand-new `weather-property` already has
`public.spatial_ref_sys` (and the `tiger` and `topology` schemas). The guard at `scripts/migrate.sh:107` counted every
table in `public` but `schema_migrations`, so it read the new database as `hail-dev` before its baseline. It had never
met a new database: `hail-dev` was baselined (item 277), and `tests/migrate_check.sh:50` built its "fresh" database
with a plain `createdb`, from `template1`, which has no PostGIS. The image's `template_postgis` matches a real new
database (the same five extensions, one table in `public`; checked on `hail-dev`).

**Resolved 2026-11-05.** The guard counts only tables no extension owns (`pg_depend`, `deptype = 'e'`): 0 on
`rbi-hail01`, 63 on `hail-dev`, so the hand-built case is still refused. `tests/migrate_check.sh` builds `mc_fresh`
from `template_postgis`. In a throwaway `postgis/postgis:16-3.6` container: all 20 checks pass with the new script, and
the old script fails "a fresh database is built from every file" (15 failed), so the test now catches this. (A first
run failed by starting before the image's set-up restart; rerun clean.) Entered by Claude at the developer's request.
Released as v0.9.1.

**Related:** items 277, 303.

## 306. GitHub refuses the `v0.9.1` tag with `fatal error in commit_refs`

**Status:** resolved 2026-11-06 (found 2026-11-05, releasing v0.9.1)

`scripts/release.sh v0.9.1` on `hail-dev` made the tag (annotated, `eb68f44`, on `aba8015`) and the push was refused:
`remote: fatal error in commit_refs` / `! [remote rejected] v0.9.1 -> v0.9.1 (failure)`. The same three times
(`release.sh`, then `git push origin v0.9.1` by hand, then `git push -v`), with no more detail. Ruled out: the tag
(same form as `v0.9.0`, same tagger, message `vX.Y.Z: see CHANGELOG.md`, which GitHub took the same morning); the
commit (`main` with `aba8015` had pushed minutes before); GitHub's status page (all systems operational). A
repository rule would name itself (`GH013`), and this does not; the repository's rulesets were not checked (`gh` is not
installed on `hail-dev`). Cause unknown.

**Worked around 2026-11-05.** `rbi-hail01` could not fetch the tag from `hail-dev`: it is on a different Tailscale login
(`rbi.justyn@`), shared into `hail-dev`'s, and a shared machine cannot start connections, so the fetch timed out. The tag
was pushed from `hail-dev` into `rbi-hail01`'s repo instead (`git push ssh://hail-user@100.74.188.103/home/hail-user/hail-system
refs/tags/v0.9.1:refs/tags/v0.9.1`), checked out there, stamped, and the migrations applied: footer `v0.9.1 · aba8015`,
`recorded 67, pending 0`. `docs/deploy.md` §3 and §12 now give this as the fallback. GitHub still has only `v0.9.0`.

**To do:** check the repository's Settings → Rules → Rulesets for a rule on tags; retry `git push origin v0.9.1`; if it
still fails, report it to GitHub Support (repository, tag, the exact error).

**When:** before the next release, or when GitHub Support answers.

**Resolved 2026-11-06.** `git push origin v0.9.1` from `hail-dev` was accepted on the first retry, a day later, with no
change to the tag, the repository or the command. GitHub, `hail-dev` and `rbi-hail01` hold the same tag object
(`eb68f44`), and `rbi-hail01` fetches from GitHub cleanly. The repository's rulesets were not checked (a rule names
itself, and the same push now succeeds). Cause unknown, most likely a passing fault at GitHub. The direct push in
`docs/deploy.md` §3 and §12 stays as the fallback. If it happens again: retry after some hours first; if it persists,
report it to GitHub Support (repository, tag, the exact error).

**Related:** items 289, 305.


## 307. The new-server steps leave out the pre-radar warnings load

**Status:** resolved 2026-11-06 (found 2026-11-06, checking the `rbi-hail01` backfills against `hail-dev`)

`docs/server-setup.md` step 6 listed the IEM, radar, CoCoRaHS and likelihood backfills but not
`radar_ingest.py warnings`. The radar backfill loads NWS warnings only for the radar years, so after following the
steps `rbi-hail01` had 26 warning loads and 5,979 polygons from 2020-10-13, against 141 loads and 18,061 polygons from
2004-01-24 on `hail-dev` (which ran `warnings` by hand on 2026-10-22). The command was documented only in
`docs/command-ref.md`. Without it the Territory map and the findings panel show no warnings for a day before
2020-10-14. Radar, radar zones and CoCoRaHS otherwise matched `hail-dev` exactly.

**When:** this deploy.

**Resolved 2026-11-06.** Step 6 now runs `radar_ingest.py warnings` after the radar backfill, says why, and notes it
needs the IEM archive first. The radar backfill's time is given as rbi-hail01's (about 2½ hours). Entered by Claude
at the developer's request.

**Related:** items 304, 306.


## 308. `deploy.md` step 7 expects saved settings to land in `settings_history`

**Status:** resolved 2026-11-06 (found 2026-11-06, step 7 of the `rbi-hail01` deploy)

Step 7 said to enter the settings on the admin page "so each lands in `settings_history`". On `rbi-hail01` the values
were already what was wanted (the migrations' defaults; `hail-dev`'s one difference, a 14-day drip gap, was rehearsal),
and saving them changed nothing: `POST /admin/settings`, `/admin/hail-zones/states` and `/admin/email-settings`
returned 302, and `settings_history` has 0 rows. `trg_log_settings_change` fires only
`WHEN (old.x IS DISTINCT FROM new.x ...)`, by design, so an unchanged save is not logged. `POST /admin/hail-zones`
returned 400: an unchanged hail-zone set is refused (`likelihoodadmin.save`, "Nothing changed, so nothing was saved"),
and the seed radar and likelihood sets stay in use. The step was wrong, not the code: the starting values are recorded
in the migrations, and the history records changes from them.

**When:** this deploy.

**Resolved 2026-11-06.** Step 7's settings line now says to check each value and change what differs, that only a
change is logged and an unchanged hail-zone set is refused, and records that on `rbi-hail01` all matched. Entered by
Claude at the developer's request.

**Related:** items 299, 307.


## 309. Sending is admin-only, against the 2026-09-22 roles decision

**Status:** accepted 2026-11-06 (found 2026-11-06, step 10 role sign-ins on `rbi-hail01`)

Signed in as `test-sender` (role `sender`) on `rbi-hail01`, the Send and Campaigns pages do not appear. As built:
`hailsys/web/send.py` and `hailsys/web/drip.py` each have a `before_request` that calls `require_role("admin")`;
`base.html:35` shows Send, Campaigns and Templates only for an admin; `tests/test_send_screen.py` (lines 99, 191, 276),
`test_send_zone_screen.py` and `test_drip_web.py` pin a sender as refused. It started as "Admin only for now" in the
first send-screen commit (`e2d9fab`, 2026-10-09; `send.py` still reads "Admin Only 10/8/2026"). The decision log's
2026-09-22 entry "Three roles, enforced server-side first" said send would go to `sender`, and nothing later changed
that, so the code and the recorded decision disagreed with no record of why.

**Decision (developer, 2026-11-06):** keep sending admin-only for the pilot; whoever sends has an admin account
(decision log 2026-11-06, "Item 309: sending stays admin-only for the pilot", which supersedes the 09-22 sentence).

**When:** before someone without an admin account is meant to send, and at the pilot review (Phase 6). The change then:
the role check in `send.py` and `drip.py` to `require_role("sender", "admin")`, the menu condition in `base.html`, the
tests that expect a sender refused, and a look at whether the template-description edit (`/send/templates/<id>/description`)
and the bounce check (`/send/check`) should stay admin-only. Templates, Constant Contact and the admin page stay admin.

**Related:** decision log 2026-09-22 ("Admin is a full superset of sender", "Three roles, enforced server-side first").


## 310. The host test run fails: `test_version.FooterTest` has no skip guard

**Status:** resolved 2026-11-06 (found 2026-11-06, the `README.md` check of the document review)

On `hail-dev`'s host, `python3 -m unittest discover -s tests` ends `Ran 2812 tests ... FAILED (errors=2,
skipped=2301)`. Both errors are `tests/test_version.py`'s `FooterTest` (`test_the_footer_shows_the_release_and_commit`,
`test_an_unstamped_working_copy_says_development`): `AttributeError: module 'hailsys' has no attribute 'web'`, from
`mock.patch("hailsys.web.jobs.sweep_stale_pulls")`. The host has no Flask, so `hailsys.web` does not import, and the
class has no guard, so it errors instead of skipping with a reason. Every other web test file guards the import, for
example `tests/test_server_error_page.py:19-26` (`try: from hailsys.web import create_app ... except ImportError`, then
`@unittest.skipIf(MISSING, ...)`). Added with item 289 (`24e01a8`, 2026-11-04); it passes in the `test` service
(`Ran 2812 tests ... OK (skipped=390)`, 2026-11-06), so the full run never showed it.

**Fix:** give `FooterTest` the same import guard and `@unittest.skipIf`. Code, keyed in by the developer.
`README.md`'s host-run line is written for after the fix.

**When:** now. The host run is meant to end OK, so that any error stands out (items 171, 273).

**Resolved 2026-11-06.** `tests/test_version.py` imports `hailsys.web` in a `try` and `FooterTest` has
`@unittest.skipIf(MISSING, ...)`, keyed in by the developer. On the host the two tests skip with
`missing dependency: No module named 'flask'`, and the full host run ends `Ran 2812 tests ... OK (skipped=2303)`; in the
`web` container `tests.test_version` runs 5 tests, OK (1 skipped, the `.gitignore` check, which needs the host).
`README.md`'s host line now says 2,303 skipped.

**Related:** items 171, 273, 289.

## 311. A removed suppression blocks re-suppressing the address

**Status:** resolved 2026-11-09, released in `v0.10.0` (`681bfd8`) (found the same day, looking at item 134)

`dnc_list.email_norm` is UNIQUE over every row, removed or not, and the three insert paths use
`ON CONFLICT (email_norm) DO NOTHING` (`hailsys/queries/dncimport.py:223`, `hailsys/constantcontact/statuses.py:71`,
`hailsys/constantcontact/unsubs.py:57`). Once a row is marked removed, an upload or typed entry of the same address is
previewed as "already listed" (`dncimport.py:168-170` joins without `removed_at`) and inserts nothing, and a hard bounce
inserts nothing silently; the send checks (`sendlist.py:52`, `deliver.py:88`) treat the address as sendable. The
unsubscribe sync records it as a conflict (decision log 2026-10-07), and Constant Contact's own unsubscribe still blocks
that case. Today one removed row exists (`dnc_id` 4663, a mistyped address, on both machines).

**Fix:** a partial unique index on `email_norm WHERE removed_at IS NULL` in place of the constraint, the matching
`ON CONFLICT ... WHERE removed_at IS NULL` in the three inserts, and the preview join limited to active rows; tests for
re-suppressing a removed address by upload, typed entry and bounce.

**When:** before any address other than a typo is un-suppressed, and before item 134 is built.

**Related:** items 134, 182, 269; decision log 2026-10-07.

**Fixed on `hail-dev` 2026-11-09.** `sql/068_dnc_list_active_unique.sql` replaces `dnc_list_email_norm_key` with the
partial unique index `dnc_list_email_norm_active` (`email_norm WHERE removed_at IS NULL`). `dncimport.py`'s commit and
`statuses.py`'s bounce insert name it (`ON CONFLICT (email_norm) WHERE removed_at IS NULL`), and the upload preview's
count and sample join only active rows. `unsubs.py` keeps the 2026-10-07 rule (developer's choice, 1a): its insert runs
only when the address has no row at all, and its lookup takes the active row first, so a removed address is still a
conflict and a removed row with a newer active one is "already present". `scripts/dnc_copy.sh`: active rows use the
partial index; a removed row is skipped when the target has a removed row for the address with the same `added_at`; an
address active in the file but only removed on the target gets a new active row; the second check refuses an address
active in the file with no active row on the target. The new `ON CONFLICT` clause also matches the old constraint, so
the code works before and after the migration.
**Tests:** five new (`test_dnc_import`: re-suppress by typed entry and by file; `test_send_deliver`: by hard bounce;
`test_cc_unsubs_db`: the sync does not re-suppress, a removed row beside a newer active one is already present, one
active row per address). Before `068`, four of them failed or errored as they should, and the sync one passed; after,
the three modules ran 124 tests OK, the other twelve modules that read `dnc_list` 317 OK, and the full `test` service
2,817 tests, 390 skipped, OK. Mutation checks: without the sync's `NOT EXISTS`, 3 tests fail; with the lookup taking
the oldest row, 1 fails. `dnc_copy.sh`'s own load SQL was run on `hail-dev` and rolled back: a re-run of all 769 rows
inserted nothing, and the two edge cases behaved as above. Production gets `068` through `migrate.sh` with the release
(`v0.10.0` under `CHANGELOG.md`'s rule, a migration being MINOR).

**Deployed on `rbi-hail01` 2026-11-09:** 68 migrations recorded, `dnc_list_email_norm_active` in place and the old
constraint gone, 768 active and 1 removed unchanged, the footer `v0.10.0 · 681bfd8`.

## 312. The Settings tab's box headings sat on the box's top edge

**Status:** resolved 2026-11-13 (the commit that files this item)

The admin Settings tab builds its boxes as `<fieldset class="card">` with a `<legend>`, the only page that does. A legend
is drawn as the fieldset's caption, so the box's top border and background start halfway down the heading's text.
`style.css`'s `.card > legend` set only the weight and padding. It is the same effect fixed for the template editor's
blocks on 2026-11-03 (`.tpl-block legend.tpl-head`); item 201's cosmetic pass did not catch it here. Noticed when item 190
step 2 added a fifth box (Address Search).

**Fix:** `fieldset.card > legend` is floated full width, and the element after it clears the float, so each heading sits
inside its box. CSS only; it touches the five Settings boxes and nothing else, since no other page uses `fieldset.card`.
Checked by the developer on the page, 2026-11-13.

**Related:** items 190, 201, 294.

## 313. A map on Address Search

**Status:** resolved 2026-11-17, released in `v0.11.0` (`b29c656`) and deployed to `rbi-hail01` the same day (waived in, decision log 2026-11-17)

Address Search (`/search`, `hailsys/web/search.py`, `search.html`) shows the jurisdiction panel and the reports table,
but no map, so placing the house against a city line or a storm footprint means switching to Territory and finding it
by eye.

**Plan:** `hailsys/queries/address_map.py` (the boundaries near the point; the radar and likelihood days that touch the
circle, with what is at the point); the reports query returns lat/lon; `search.html` in the `.split` layout with
`_search_map.html`; `static/search_map.js` (the house, the radius circle, the reports by hail size, the city and county
lines, and the radar and likelihood layers for the picked day from the existing URLs); hail-size and boundary styles in
`style.css`; the likelihood and radar legends shared with Territory as `_radar_legends.html`; `tests/test_search_map.py`.
Checked so far: the days query takes 0.23 s for a year at one point; the clipped boundaries are 438 KB raw and 57 KB
simplified to 0.00002 degrees.

**When:** now.

**Related:** items 190, 201, 216; decision log 2026-09-16 (no tile layer), 2026-11-13 (item 190 step 1).

**Built 2026-11-17:** `hailsys/queries/address_map.py` (the hail-size bands, the
lines near the point, the radar and likelihood days touching the circle with the layer and level at the point, the
picker's default day); `search.py` passes the map data, and its reports query returns lat/lon; `search.html` in the
`.split` layout with `_search_map.html`; `static/search_map.js`; `style.css` (hail-size colours, the lines, the house,
the circle); the two legends moved to `_radar_legends.html`, which Territory includes with `legend_circles` so its
circles sentence stays.  The two isolation guards were widened by one file each: `test_cocorahs_isolation.py`'s
`ALLOWED` names `_radar_legends.html` in place of `_map_panel.html`, and `test_radar_map_web.py`'s query-module
exemptions include `address_map.py`.
**Tests:** `tests/test_search_map.py`, 14 tests (bands, default day, days query, clipped lines, the page, no zones, no
match, the address cannot close the data's script element).  With the search, jurisdiction, radar map, likelihood map
and isolation modules, 90 OK; the full `test` service 2,868 tests, 390 skipped, OK on two runs.  The first full run had
one failure that was not captured and did not recur (item 314).  `search_map.js` passed `node --check` in
`node:22-alpine`.  On `hail-dev`'s data, a Douglas County address rendered in 0.35 s, 84 KB, with 58 reports in three
bands, 8 lines and the day picker; the radar URL for one day returned 27 KB.  `CHANGELOG.md` gets its line when the
next release section is written (`docs/deploy.md` §12).
**Found on the page 2026-11-17 (developer):** the house marker sat off its point on load and moved on every pan and
zoom.  `style.css` rotated the marker element with `rotate: 45deg`, but Leaflet positions a marker with
`transform: translate3d()` on that same element, and the browser applies `rotate` after `transform`, so the position
offset was turned 45 degrees too.  Fixed the same day:  `search_map.js` gives the `divIcon` an inner `<span>`, and
`.search-house span` carries the rotation and the colours, so Leaflet's element only positions.  Not caught by the
tests, which do not run the browser.
**Deployed on `rbi-hail01` 2026-11-17:** `v0.11.0` checked out, `sql/069` applied (`recorded 69, pending 0`),
`status.sh images` all OK with no rebuild, the footer `v0.11.0 · b29c656`.  The map's queries, run read only on a
cached point there:  12 radar days, opening on 2026-08-13; 5 county lines and no city lines, since production has no
city boundaries (decision log 2026-11-13, addendum 2026-11-17); the jurisdiction panel "not loaded".
**Checked by the developer on production's Address Search, 2026-11-17:** the "City boundaries aren't loaded" panel,
no check form, and the map with county lines and the radar day picker, as decided.

## 314. One full-suite failure that did not recur

**Status:** open (found 2026-11-17, during item 313)

The first full run of the `test` service on 2026-11-17, with item 313's changes in the working tree, ended
`Ran 2868 tests ... FAILED (failures=1, skipped=390)`.  The output was piped through `tail`, so the failing test's name
was not kept.  The next two full runs, on the same tree, were `OK (skipped=390)`, and the modules item 313 touched
(`test_search_map`, `test_search_jurisdiction`, `test_radar_map_web`, `test_likelihood_map`, `test_cocorahs_isolation`)
passed on every run.  So some test fails intermittently, and whether item 313 has anything to do with it is not known.
Nothing in this file or the decision log named a flaky test before.

**When:** the next time a full run fails.  Keep the whole output
(`docker compose run --rm test > out.txt 2>&1`), record the test's name and its traceback here, and look for a time,
order or shared-row dependence.

**Related:** item 313.

## 315. Denver's permit entries predated the 2026-09-24 viability research

**Status:** resolved 2026-11-24 (found and fixed the same day)

`docs/data-sources.md` §5 ("Denver (not examined)") and item 81 treated RESCON vs. ROOFSIDE as an open question, but the
viability research of 2026-09-24 (`data/research/permit_viability_2026-09-24/results.csv`, gitignored) had already found
that RESCON holds no reroofs and graded Denver C. The 82-issuer grades (3 A, 7 B, 59 C, 13 D) were in no tracked doc,
and §5 gave RESCON's start as 2015 where the research found 2012-07-11. Fixed by updating item 81 and adding the grade
summary and a rewritten Denver section to §5.

**Related:** items 70, 73, 81.

## 316. The permission upload rejects a cell holding more than one address

**Status:** resolved 2026-11-30, both halves. The permission upload half committed with item 83 (`permission.py` uses
the shared splitter in `hailsys/queries/emailaddr.py`, `permission_import_rows.part_no` from `sql/070`); the DNC file
upload half the same day (see the end of this item). Was: open, the DNC half still open. Found 2026-11-30, reading
RBI's full contact export (item 83)

In `reference/Full_RBI_DB_11_30_2026csv.csv`, 1,550 `Email` cells hold two to four addresses separated by `;`, `,` or
`&` (`a@x.com; b@y.com`; 1,394 with two, 151 with three, 5 with four). `permission.py:parse_upload` tests the whole cell with `_ADDRESS.fullmatch` and rejects it as "not an email
address", so about 2,195 addresses that appear nowhere else in the file are lost. A dry run of the parser's logic over the
file: 36,736 accepted, 3,621 earlier in the file, 17,424 no email, 1,739 not an email address (49 of those hold no
address at all). The DNC file upload (`dncimport.py:parse_upload`) has the opposite failure: it checks only for an `@`,
so a two-address cell would be accepted as one string and suppress neither address. It expects a Constant Contact export,
which has one address per row, so that is not known to have happened; the typed DNC form already splits on `[\s,;]+`.

The work-around for this file is to split the cells into one row per address before uploading (developer, 2026-11-30).
Done the same day, as a one-off outside the repo: `reference/Full_RBI_DB_11_30_2026_split.csv` (gitignored; the original
is untouched) has 61,229 rows, one per address for 1,548 cells, every other column copied, and a new last column `Email
Part` ("1 of 2"). Two cells were left whole because they also held a run-together or truncated address. 21 cells in
`Name <a@x.com>` form were reduced to the address (developer, 2026-11-30). The parser's dry run on the result: 38,815
accepted, 4,820 earlier in the file, 17,424 no email, 170 not an email address. The 98 of those holding two or more `@`
(mostly two addresses run together, `a@x.comb@y.com`; also doubled `@`, `:` separators) are copied, with their line in
the split file, to `reference/Full_RBI_DB_11_30_2026_runtogether.csv` (gitignored) for the developer to fix by hand. The
other 72 (single-word entries, trailing `;`, typos) are left as they are. **83 of the 98 were two or more addresses joined
straight after the TLD** (the developer's reading, 2026-11-30; `.com` 53, `.net` 24, `.org` 4, `.us` 2); they were split
at the TLD, each piece checked as a whole address, into one row per address. The split file is now 61,313 rows; dry run
38,958 accepted, 4,844 earlier in the file, 17,424 no email, 87 not an email address. The 15 that did not fit (a second
`@` with no domain, `@@`, a comma for a dot, a missing or truncated TLD, a space in the domain) are in
`reference/Full_RBI_DB_11_30_2026_remainder.csv` with their new line numbers; `_runtogether.csv`'s line numbers are stale.
The developer corrected the remainder file by hand; 6 of its rows came back as whole addresses and were merged into the
split file (11 rows). 3 still held a broken address and 6 were removed from the remainder file, so those 9 stay as they
were. The split file is now 61,318 rows (all 59,520 original `Id`s present); dry run 38,966 accepted, 4,847 earlier in
the file, 17,424 no email, 81 not an email address. Then, by the developer's instruction: two of the 3 fixed (a comma for
a dot, a space removed from a domain) and split; the third (no TLD) left for the upload to reject; and the 282 rows whose
address is RBI's own (`@roofbrokersinc.com`, or the bare domain), which stand in for "no email given", removed. Final
file 61,038 rows (59,244 `Id`s); dry run 38,958 accepted, 4,579 earlier in the file, 17,424 no email, 77 not an email
address. The review and remainder files were deleted. Next step (developer): upload to `hail-dev` first.

**When:** before the service-client list is uploaded to `rbi-hail01` (`docs/deploy.md` §7), if the file uploaded still
has two-address cells; and before any DNC upload from a source other than Constant Contact.

**Resolved 2026-11-30, the DNC half** (keyed by Claude at the developer's request, decision log 2026-11-30).
`dncimport.parse_upload` now splits a cell with the shared splitter, one staged row per address (`sql/071`:
`dnc_import_rows.part_no`, in the primary key), and tests each piece with the shared `ADDRESS` test instead of "has an
`@`", so a run-together cell or an address with no domain is rejected whole and shown on the preview. The typed form
uses the same test (it had its own copy). Tests in `tests/test_dnc_import.py` (34 OK): a three-address cell is three
rows with the line's date; a run-together cell, `a@localhost` and an address mixed with junk are rejected; a
two-address cell reaches `dnc_list` as both addresses. `tests/test_admin_users.py` builds a row by hand and now gives
`part_no`. Full suite 2,942, one error, that test, fixed and rerun (16 OK). `sql/071` applied on `hail-dev`
(`recorded 71, pending 0`); `rbi-hail01` gets it in the release with `sql/070`.

**Related:** items 83, 189.

## 317. `hail-dev` can now email real agents: the contact load put them on its permission list

**Status:** resolved 2026-11-30 on `hail-dev` (the send sandbox, `sql/072`); not on `rbi-hail01` until the release
with `sql/070` to `072`. Was: open (found 2026-11-30, checking item 83's load)

Until 2026-11-30, `hail-dev`'s permission list held only the rehearsal realtors (`sql/dev_permission_seed.sql`), so
the eligibility gate (item 189) limited any send there to the developer's test addresses. Loading RBI's contact export
on `hail-dev` (item 83) added 38,963 real `service_client` addresses. Checked 2026-11-30: 1,657 `realtors` rows on
`hail-dev` now have active permission and no active `dnc_list` row, and `oauth_tokens` holds 10 rows (newest
2026-11-03), so the Constant Contact send path is still connected. A send, a resume or a drip follow-up on `hail-dev`
could now reach a real agent. It still takes an admin's click; nothing sends on its own. CLAUDE.md's "never used to send
to a real recipient" relied on the dev seed being the whole list.

Options: disconnect Constant Contact on `hail-dev` (and reconnect only for a rehearsal); a dev-only check that refuses
any recipient outside the rehearsal seed; or remove the contact permissions on `hail-dev` once the load has been checked
(a removal is a mark, so the rows stay).

**When:** before the next send, resume, campaign or rehearsal on `hail-dev`.

**Resolved 2026-11-30: the send sandbox** (the developer chose the database rule over disconnecting Constant Contact or
removing the permissions; keyed by Claude at the developer's request, decision log 2026-11-30). `sql/072` adds
`settings.send_sandbox` (default on, on both machines) and `settings.sandbox_addresses`, both logged to
`settings_history`, and the trigger `sent_emails_sandbox` (BEFORE INSERT, beside `sent_emails_require_permission`): while
the sandbox is on, a row for any address not listed is refused, so a send, a resume's queue and a drip follow-up can
reach only the listed addresses, and none when the list is empty. Above the rule, the same shape as the permission
gate: `run_send` and the drip step narrow the address list to the sandbox before Constant Contact is asked about
anyone (`hailsys/email/sandbox.py`), and `deliver.py` looks again before the calls ("outside the send sandbox at send
time"). The admin page's Email tab has the switch and the list (at most 50; saving asks first), the History tab a
Sandbox column, and the send, confirm and campaign pages say when it is on. Test sends from the template editor go to the
clicking admin and are unaffected. Tests: `tests/test_send_sandbox.py` (18) and 3 in `tests/test_send_deliver.py`; the
permission fixtures turn the sandbox off inside each rolled-back test; full suite 2,963 OK, 389 skipped. Applied on
`hail-dev` (`recorded 72, pending 0`): on, no addresses, so it emails no one until the developer adds the test
addresses. On production, turning it off is the last step before the first real send (`docs/deploy.md` §11).

**Related:** items 83, 189.

## 318. The schema diagram does not show `sql/070` to `072`

**Status:** resolved 2026-11-30: an "ADDED SINCE (sql/070 to sql/072)" block added to the diagram; every table,
view, column and trigger from `sql/070` to `072` is in it. Was: open (found 2026-11-30, the docs review before `v0.13.0`)

`docs/db-schema-diagram.md` is drawn through `sql/069` (its last "ADDED SINCE" block, 2026-11-17). It does not show
today's tables and rules: `contacts`, the view `contacts_current` and `contact_import_batches`/`_rows` (`sql/070`, item
83), with the FK from `contact_import_batches.permission_batch_id` to `permission_import_batches`;
`permission_import_rows.part_no` (`070`) and `dnc_import_rows.part_no` (`071`, item 316); and `settings.send_sandbox`,
`settings.sandbox_addresses` and the trigger `sent_emails_sandbox` (`072`, item 317). `docs/database-schema.md` has them
all. (First proposed as "missing everything since item 189"; that was a case-sensitive search that missed
`Send_Permission`. The diagram is only behind by today's three migrations.)

**When:** the next docs pass, before the following release: add an "ADDED SINCE (sql/070 to sql/072)" block in the
diagram's own style.

**Related:** items 83, 316, 317.
