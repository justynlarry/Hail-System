 WEATHER SIDE                                      PROPERTY SIDE
 ════════════                                      ═════════════

 ┌──────────────────────┐                     ┌──────────────────────┐
 │ Report_Types         │                     │ Properties           │
 │──────────────────────│                     │──────────────────────│
 │ PK (REPORT_TYPE,     │                     │ PK RENTCAST_ID       │
 │     REPORT_TEXT)     │                     │    address, lat/lon  │
 │    ROOF_RELEVANT     │                     │    ZIP_CODE          │
 └──────────┬───────────┘                     └──────────┬───────────┘
            │ 1                                          │ 1
            │                                            │
            │ N                                          │ N
 ┌──────────┴───────────┐                     ┌──────────┴───────────┐
 │ IEM_DATA             │                     │ Listings             │
 │──────────────────────│                     │──────────────────────│
 │ PK IEM_ID            │                     │ PK LISTING_ID        │
 │ FK REPORT_TYPE,      │                     │ FK RENTCAST_ID       │
 │    REPORT_TEXT       │                     │ FK REALTOR_ID  ──────┼──┐
 │    GEOM (point)      │                     │ UQ (RENTCAST_ID,     │  │
 │    MAGNITUDE         │                     │     LIST_DATE)       │  │
 │ UQ (datetime,lat,lon,│                     │    RAW_PAYLOAD       │  │
 │     type,mag)        │                     └──────────┬───────────┘  │
 └──────────┬───────────┘                                │ 1            │
            │ 1                                          │              │
            │        ┌────────────────────────┐          │              │
            │   N    │ Storm_Listing_Matches  │    N     │              │
            └───────►│────────────────────────│◄─────────┘              │
                     │ PK MATCH_ID            │                         │
                     │ FK IEM_ID              │                         │
                     │ FK LISTING_ID          │                         │
                     │    DISTANCE_MILES      │                         │
                     │    RADIUS_USED         │                         │
                     │ UQ (IEM,LIST,RADIUS)   │                         │
                     └───────────┬────────────┘                         │
                                 │ 1                                    │
                                 │                                      │
                                 │ N                            ┌───────▼──────────────┐
                     ┌───────────┴────────────┐                 │ Realtors             │
                     │ Send_Log               │      N          │──────────────────────│
                     │────────────────────────│────────────────►│ PK REALTOR_ID        │
                     │ PK SEND_ID             │             1   │ UQ EMAIL_NORM        │
                     │ FK MATCH_ID            │                 │    AGENT_NAME        │
                     │ FK REALTOR_ID          │                 └───────▲──────────────┘
                     │ FK TEMPLATE_ID  ───┐   │                         │ 1
                     │ FK SENT_BY      ──┐│   │                         │
                     │    RECIPIENT_EMAIL││   │                         │ N (nullable)
                     │    PROVIDER_MSG_ID││   │                 ┌───────┴──────────────┐
                     │    SEND_STATUS    ││   │                 │ DNC_LIST             │
                     └───────────────────┼┼───┘                 │──────────────────────│
                                         ││                     │ PK DNC_ID            │
                                         │└────────┐            │ UQ EMAIL_NORM        │
                                         │         │            │ FK REALTOR_ID (null) │
                     ┌───────────────────▼──┐      │            │    SOURCE, REASON    │
                     │ Email_Templates      │      │            │    REMOVED_AT/_BY    │
                     │──────────────────────│      │            └──────────────────────┘
                     │ PK TEMPLATE_ID       │      │
                     │ FK CREATED_BY ───────┼──┐   │       REFERENCE DATA
                     │ FK REPORT_TYPE(null) │  │   │       ══════════════
                     │ FK SUPERSEDES_ID ─┐  │  │   │
                     │    IS_ACTIVE      │  │  │   │    ┌──────────────────────┐
                     └───────────────────┘  │  │   │    │ ZCTA_Boundaries      │
                          (self-ref)        │  │   │    │──────────────────────│
                                            │  │   │    │ PK ZCTA5             │
                                            │  │   │    │    GEOM (multipoly)  │
                     ┌──────────────────────▼──▼───▼┐   └──────────┬───────────┘
                     │ Users                        │              │ 1
                     │──────────────────────────────│              │
                     │ PK EMP_ID                    │              │ N   FK ZCTA5
                     │ FK CREATED_BY (self, null)   │   ┌──────────┴───────────┐
                     │    ROLE, IS_ACTIVE           │   │ Coverage_Zips        │
                     │    PASSWORD_HASH             │   │──────────────────────│
                     └───┬────────────────────┬─────┘   │ PK ZCTA5             │
                         │ 1                  │ 1       │    AREA_NAME, REASON │
                         │                    │      N  │ FK ADDED_BY          │
                         │ N                  └────────►│ FK REMOVED_BY (null) │
             ┌───────────┴────────────┐                 │ CK removal complete  │
             │ API_Pulls              │    1            └──────────────────────┘
             │────────────────────────│───┐
             │ PK PULL_ID             │   │             ╎ ╎
             │ FK EMP_ID              │   │   spatial join only, no FK
             │ FK IEM_ID (nullable)   │   │             ╎ ╎
             │    ESTIMATED_API_CALLS │   │   IEM_DATA.GEOM ──► ZCTA_Boundaries.GEOM
             │    ACTUAL_API_CALLS    │   │   Properties lat/lon ──► ZCTA_Boundaries
             └────────────────────────┘   │
                                          │ N
                              ┌───────────▼──────────┐
                              │ API_Call_Log         │
                              │──────────────────────│
                              │ PK API_LOG_ID        │
                              │ FK PULL_ID           │
                              │    ZIP_CODE          │
                              │    CALLS_MADE        │
                              └──────────────────────┘


 INGEST OPERATIONS
 ═════════════════

 Free-standing. No user, no storm — nothing here points at IEM_DATA or USERS.

                              ┌──────────────────────┐
                              │ Ingest_Runs          │
                              │──────────────────────│
                              │ PK RUN_ID            │
                              │    RUN_MODE          │
                              │    WINDOW_START/_END │
                              │    STARTED/FINISHED  │
                              │    ROWS_SEEN         │
                              │    ROWS_INSERTED     │
                              │    ROWS_SKIPPED      │
                              │    RUN_STATUS        │
                              │ CK window_ordered    │
                              │ CK complete_has_cnts │
                              │ CK counts_consistent │
                              └───────────┬──────────┘
                                          │ 1
                                          │
                                          │ N   FK RUN_ID
                              ┌───────────┴──────────┐
                              │ IEM_Ingest_Rejects   │
                              │──────────────────────│
                              │ PK REJECT_ID         │
                              │ FK RUN_ID            │
                              │    RAW_ROW  (text)   │
                              │    REASON   (CK enum)│
                              │    DETAIL            │
                              └──────────────────────┘


 Coverage_Zips is reference data and a filter on query output, not a link in
 the storm→match chain. It has no relationship to IEM_DATA. A storm reaches it
 only through ZCTA_Boundaries geometry, and only at read time:

     iem_data ──spatial──► zcta_boundaries ──equality──► coverage_zips

 Enforcement point is the RentCast pull. Ingest stays unfiltered.

 Ingest_Runs is written by the nightly job, not by a person, so it carries no
 EMP_ID — unlike API_Pulls, which exists to attribute spend to a human. And it
 has no FK to IEM_DATA: a run is an event in the life of the script, not a
 property of any report it happened to insert. The rows it did insert are
 reachable by timestamp, not by key.

 The alert is the ABSENCE of a row. That is why this is a table.


 ADDED SINCE PHASE 1  (sql/012 – sql/023, drawn 2026-09-24)
 ═══════════════════

 New columns on tables drawn above, not repeated as boxes:
   Users.SESSIONS_INVALIDATED_AT (018)     API_Pulls.STORM_DATE, REPORT_TEXT (013)
   Properties.GEOM, generated (014)        Storm_Listing_Matches.EMP_ID (015)

 ┌──────────────────────┐                 ┌──────────────────────────┐
 │ Report_Zip_Distances │  017            │ Match_Runs               │  022
 │──────────────────────│                 │──────────────────────────│
 │ PK (IEM_ID, ZCTA5)   │                 │ PK MATCH_RUN_ID          │
 │    DISTANCE_M        │                 │ FK EMP_ID ──► Users      │
 └──────────────────────┘                 │    STORM_DATE,           │
   IEM_ID ──► IEM_DATA   (FK)             │    REPORT_TEXT           │
   ZCTA5  ╌╌  no FK: it would block a     │    RADIUS_MILES          │
             TIGER reload                 │    MATCHES_CREATED (new) │
   filled by AFTER INSERT trigger on      │    RUN_STATUS            │
   IEM_DATA; derived, rebuildable         │ CK finished_has_timestamp│
                                          └──────────────────────────┘
                                            No FK to Storm_Listing_Matches:
                                            a run that matched nothing still
                                            leaves this row. Joined to storm
                                            days by (STORM_DATE, REPORT_TEXT),
                                            like API_Pulls.

 ┌──────────────────────┐                 ┌──────────────────────────┐
 │ Settings             │  018/020/023    │ Settings_History         │  020/023
 │──────────────────────│                 │──────────────────────────│
 │ PK ID  (CK id = 1)   │   AFTER UPDATE  │ PK HISTORY_ID            │
 │    GLOBAL_SESSIONS_  │   OF 5 columns  │ FK CHANGED_BY ──► Users  │
 │      INVALIDATED_AT  │ ───trigger────► │    both radii            │
 │    ZIP / MATCH RADIUS│                 │    BILLING_DAY, QUOTA    │
 │    BILLING_DAY, QUOTA│                 │      (NULL before 023)   │
 │ CK match <= zip      │                 └──────────────────────────┘
 └──────────────────────┘
   one row; no FK to anything. The trigger ignores
   GLOBAL_SESSIONS_INVALIDATED_AT on purpose.

 Users ◄── trg_last_admin (019): deferred constraint trigger, refuses any
           COMMIT that leaves no active admin.


 REFERENCE DATA, joined spatially or by value (no FK from the data they describe)
 ═══════════════════════════════════════════════════════════════════════════════

 ┌──────────────────────┐   ┌──────────────────────┐   ┌──────────────────────┐
 │ County_Boundaries    │   │ Municipal_Boundaries │   │ Report_Sources       │
 │──────────────────────│   │──────────────────────│   │──────────────────────│
 │ PK COUNTY_FIPS       │   │ PK PLACE_FIPS        │   │ PK SOURCE            │
 │    STATE_FIPS, NAME  │   │    NAME, GEOM        │   │    CONFIDENCE_TIER   │
 │    GEOM (multipoly)  │   │    SOURCE_ATTRS      │   │    IS_AUTOMATED      │
 │                      │   │                      │   │ FK ADDED_BY,         │
 │                      │   │                      │   │    REMOVED_BY ► Users│
 └──────────────────────┘   └──────────────────────┘   └──────────────────────┘
   012, TIGER              021, DOLA; parked            003; joined on
                           permits work only            IEM_DATA.REPORT_SOURCE_NORM,
                                                        never an FK (free text
                                                        would break ingest)


 ADDED SINCE sql/023  (sql/024 – sql/033, drawn 2026-10-05)
 ═══════════════════

 New columns on tables drawn above, not repeated as boxes:
   Properties.ADDRESS_KEY (024/025/027)  generated from PROPERTY_ADDRESS by the
                                         address_key() function; partial index,
                                         NULL when there is no house number
   Settings.LISTING_FRESHNESS_DAYS (028) and the same column on Settings_History;
                                         the history trigger now watches 5 columns
   Settings.MATCH_MAX_AGE_DAYS and EMAIL_CAP_DAYS (038) and the same columns on
                                         Settings_History; the history trigger now watches 7 columns

 ┌──────────────────────────┐          ┌──────────────────────────┐
 │ DNC_Import_Batches       │   1      │ DNC_Import_Rows          │  026
 │──────────────────────────│─────────►│──────────────────────────│
 │ PK BATCH_ID              │       N  │ PK (BATCH_ID, LINE_NO)   │
 │ UQ TOKEN                 │          │ FK BATCH_ID  ON DELETE   │
 │ FK UPLOADED_BY ► Users   │          │    CASCADE               │
 │    FILENAME, ROW_COUNT   │          │    EMAIL_RAW, REJECTED   │
 │    UPLOADED_AT           │          │    NAME_AT_ADD, ADDED_AT │
 │    COMMITTED_AT (null)   │          └──────────────────────────┘
 └──────────────────────────┘
   Staging for the /admin DNC upload. Committing a batch inserts into DNC_LIST;
   these two tables hold the upload until then. No FK to DNC_LIST.

 ┌──────────────────────────┐          ┌──────────────────────────┐
 │ Geocode_Cache            │   1      │ Address_Searches         │  031
 │──────────────────────────│─────────►│──────────────────────────│
 │ PK GEOCODE_ID            │       N  │ PK SEARCH_ID             │
 │ UQ ADDRESS_KEY           │ (null)   │ FK GEOCODE_ID (null)     │
 │    LAT/LON, GEOM (gen.)  │          │ FK SEARCHED_BY ► Users   │
 │    MATCHED_ADDRESS       │          │    QUERY_RAW, ADDRESS_KEY│
 │    TIGER_LINE_ID         │          │    OUTCOME (CK enum)     │
 │    GEOCODED_AT           │          │    REPORTS_FOUND         │
 └──────────────────────────┘          │    RANGE_START/_END      │
   Cache of Census Geocoder results,   └──────────────────────────┘
   keyed on address_key(). Searches    Every search is logged, misses included.
   joined to storms spatially, no FK.

 Triggers that enforce append-only (029, 030), not drawn as boxes:

   Send_Log ◄──────── send_log_guard(): refuses DELETE; an UPDATE may change
                      only SEND_STATUS, STATUS_UPDATED_AT, PROVIDER_MESSAGE_ID,
                      ERROR_DETAIL, SENT_AT (write-once); status moves forward
                      only.
   Email_Templates ◄─ email_templates_guard(): refuses DELETE; the only UPDATE
                      allowed is IS_ACTIVE true -> false.

   DELETE and TRUNCATE are revoked from hail_app on both. The table owner can
   still TRUNCATE (accepted, decision log 2026-09-30).

 Indexes and roles, not tables:
   API_Pulls: partial unique index (STORM_DATE, REPORT_TEXT) WHERE running (033)
   hail_app, hail_ingest: search_path is "$user", public (032)


 SEND PATH  (added 2026-10-14; sql/034 to 040, 037's send_log change, 041's description)
 ═══════════════════════════════════════════════════════════════════════

 The Send_Log box above is also joined to Sent_Emails: SEND_LOG.EMAIL_ID is a
 NOT NULL FK (sql/037), frozen by trigger. Send_Log is one row per match;
 Sent_Emails is one row per email (one realtor, one send click).

  ┌──────────────────────┐ N                     1 ┌──────────────────────────┐
  │ Send_Log             │────────────────────────►│ Sent_Emails              │
  │ (one row per match)  │                         │──────────────────────────│
  └──────────────────────┘                         │ PK EMAIL_ID              │
                                                   │ UQ (BATCH_ID, REALTOR_ID)│
                                                   │ FK REALTOR_ID ──► Realtors
                                                   │ FK TEMPLATE_ID ─► Email_Templates
                                                   │ FK CREATED_BY ──► Users  │
                                                   │ FK SYNC_RUN_ID ───┐      │
                                                   │    PERMISSION_ASSERTED   │
                                                   │    SUBJECT, HTML_BODY    │
                                                   │    CC_*_ID (write-once)  │
                                                   └───────────────────┼──────┘
                                                                       │ N
                                                                       │
                                                                       │ 1
  ┌──────────────────────┐ 1                     N ┌───────────────────▼──────┐
  │ DNC_List             │◄────────────────────────│ CC_Sync_Conflicts        │
  │ (above)              │      FK DNC_ID          │──────────────────────────│
  └──────────────────────┘                         │ PK CONFLICT_ID           │
                                                   │ FK RUN_ID ──┐            │
                                                   │ FK DNC_ID   │            │
                                                   │ UQ (RUN_ID, DNC_ID)      │
                                                   └─────────────┼────────────┘
                                                                 │ N
                                                                 │ 1
                                                   ┌─────────────▼────────────┐
                                                   │ CC_Sync_Runs             │
                                                   │──────────────────────────│
                                                   │ PK RUN_ID                │
                                                   │ FK TRIGGERED_BY ► Users  │
                                                   │    STATUS, WATERMARK     │
                                                   │    FETCHED, INSERTED,    │
                                                   │    CONFLICTS             │
                                                   └──────────────────────────┘

 Free-standing logs, each with only a TRIGGERED_BY/FK to Users or nothing at all:

  CC_Status_Runs   one row per bounce check (FK TRIGGERED_BY ► Users;
                   CHECKED, BOUNCED, SUPPRESSED)
  CC_API_Calls     one row per HTTP attempt to Constant Contact (METHOD,
                   ENDPOINT, CALLED_AT); no FK
  OAuth_Tokens     one row per token issue, tokens encrypted; no FK
                   (PROVIDER, ACCOUNT_ID, KEY_VERSION)

 Guards (database-enforced, same pattern as Send_Log above): Sent_Emails
 refuses DELETE, freezes the email as sent, and makes the CC ids write-once;
 CC_Sync_Runs and CC_Status_Runs refuse DELETE and any change to a finished
 run; CC_Sync_Conflicts and CC_API_Calls are insert-only; OAuth_Tokens refuses
 UPDATE and allows DELETE only of a row older than 30 days with a newer
 sibling. Email_Templates.DESCRIPTION (sql/041) is the one text column that may
 change, and only until the template has been used in an email.



 ADDED SINCE THE SEND PATH  (sql/042 to sql/061, drawn 2026-10-29)
 ═══════════════════════════════════════════════════════════════════

 New columns on tables drawn above, not repeated as boxes:
   Storm_Listing_Matches.STORM_DATE, BASIS, LEVEL, LAYER, SET_ID (057, 058);
     IEM_ID, DISTANCE_MILES, RADIUS_USED nullable: set on a 'report' row only
   Send_Log.BASIS, LEVEL, ZONE_SET_ID (060), frozen with the rest
   Email_Templates.BLOCKS (043), MATCH_KIND (060), frozen with the rest
   API_Pulls.PULL_SOURCE, ZONE_SET_ID (059)
   Settings: DRIP_MAX_FOLLOWUPS, DRIP_MAX_GAP_DAYS (045), STORM_STATES (050),
     ZONE_OBSERVER_WORDING_APPROVED (060); each also on Settings_History
   DNC_Import_Batches.SOURCE, NOTE (061)

 The likelihood set is what a zone match, a zones pull and a zone send record:

  ┌──────────────────────┐ 1   N ┌───────────────────────────┐
  │ Radar_Parameter_Sets │◄──────│ Likelihood_Parameter_Sets │  054
  │ (048, append-only)   │       │───────────────────────────│
  └──────────────────────┘       │ PK SET_ID                 │
                                 │ FK RADAR_SET_ID           │
                                 │    COCORAHS_MIN_IN        │
                                 │    BAND_1/2/3_MI          │
                                 │ (append-only; newest in   │
                                 │  use; 20 rules or no      │
                                 │  commit, 056)             │
                                 └─────────────┬─────────────┘
                                               │ 1
       ┌──────────────────┬────────────────────┼───────────────────┬────────────────────┐
       │ N                │ N                  │ N                 │ N                  │ N
  Likelihood_Level_   Likelihood_Builds   Storm_Listing_      API_Pulls           Send_Log
  Rules (054)         (054) PK (DAY,      Matches.SET_ID      .ZONE_SET_ID        .ZONE_SET_ID
  PK (SET_ID, LAYER,  SET_ID), FK DAY ►   (zone rows)         (zones pulls)       (zone sends)
  BAND), 20 a set     Radar_Days
                          │ 1
                          │ N
                      Likelihood_Zones (054)
                      PK (DAY, SET_ID, LEVEL)

  ┌──────────────────────┐ 1                     N ┌──────────────────────────┐
  │ API_Pulls            │◄────────────────────────│ Pull_Zips                │  059
  │ (above)              │      FK PULL_ID         │──────────────────────────│
  └──────────────────────┘                         │ PK (PULL_ID, ZCTA5)      │
                                                   │    BASIS (zones|reports| │
                                                   │           both)          │
                                                   │    BEST_LEVEL (null for  │
                                                   │      a reports zip)      │
                                                   │ (append-only)            │
                                                   └──────────────────────────┘

 Send_Log's pairing trigger (060), not drawn as a box:
   trg_send_log_kind_pairing: a match with no IEM_ID goes only with a 'zone'
   template and carries the match's own BASIS, LEVEL and SET_ID; an observer
   or both match waits on Settings.ZONE_OBSERVER_WORDING_APPROVED; a match with
   an IEM_ID goes only with a 'report' template. Replaced 057's guard.

 Groups drawn as lists, each with its own runs table and FKs inside the group
 (plus Users for who made or started a row):

  Drip campaigns (046, 047)   Drip_Campaigns ◄ Drip_Steps, Drip_Recipients
                              (FK REALTOR_ID ► Realtors); Drip_Steps ◄
                              Drip_Listing_Checks (FK LISTING_ID ► Listings),
                              Drip_Step_Pulls (FK PULL_ID ► API_Pulls),
                              Drip_Step_Runs. FIRST_BATCH_ID and each step's
                              BATCH_ID must exist in Sent_Emails (by trigger).
  Radar layers (048 to 052)   Radar_Runs ◄ Radar_Days ◄ Radar_Cells,
                              Radar_Zone_Builds (FK SET_ID ►
                              Radar_Parameter_Sets) ◄ Radar_Zones;
                              Radar_Runs ◄ Warning_Loads ◄ Warning_Polygons.
  CoCoRaHS (053)              CoCoRaHS_Runs ◄ CoCoRaHS_Loads ◄
                              CoCoRaHS_Hail_Reports (UQ STATION_NUMBER,
                              OBSERVED_AT; never deleted).
  Likelihood_Runs (055)       free-standing, like Radar_Runs.
  Email_Images (042)          named images for templates (FK CREATED_BY,
                              UPDATED_BY ► Users).
  Email_Test_Sends (044)      one row per editor test send (FK SENT_BY ► Users).

 Joined spatially, no FK: the likelihood build reads Radar_Zones, IEM_DATA and
 CoCoRaHS_Hail_Reports; zone matching reads Likelihood_Zones and
 Properties.GEOM.



 ADDED SINCE  (sql/062 to sql/065, drawn 2026-11-02)
 ═══════════════════════════════════════════════════

  Schema_Migrations (062)     free-standing: PK FILENAME, SHA256, HOW
                              (applied|baseline), APPLIED_AT, APPLIED_BY.
                              Insert-only, written by scripts/migrate.sh;
                              no grants to hail_app or hail_ingest.
  Send_Runs (065)             one row per send or resume job: KIND,
                              STATUS, FK STARTED_BY ► Users, BATCH_ID
                              (Sent_Emails' batch, no FK), EMAILS, DETAIL.
                              Inserted running, closed once (by trigger).

 Rules on tables drawn above, not drawn as boxes:
   Send_Log: a 'report' row names LEVEL and ZONE_SET_ID together or neither
     (CHECK send_log_report_level_with_set, 063).
   Pull_Zips: written only in the transaction that creates its pull
     (trigger pull_zips_with_pull, 063).
   DNC_List.REALTOR_ID ► Realtors is kept by the database (064): a new
     suppression gets the realtor with its address (dnc_list_link_realtor),
     and a new realtor links the suppressions with its address
     (realtors_link_dnc).



 ADDED SINCE  (sql/066 to sql/068, drawn 2026-11-06; 068 added 2026-11-09)
 ═══════════════════════════════════════════════════════════════════════════

  Permission list (066)       Permission_Import_Batches ◄ Permission_Import_Rows
                              (a staged upload, previewed, like the DNC import;
                              FK UPLOADED_BY ► Users). Send_Permission:
                              EMAIL_NORM, BASIS (service_client|cc_subscriber),
                              AS_OF, FK BATCH_ID ► Permission_Import_Batches
                              (nullable), FK ADDED_BY, REMOVED_BY ► Users. One
                              active row per address and basis; removed, never
                              deleted.
  Login_Attempts (067)        free-standing: USER_NAME as typed (no FK to Users,
                              on purpose), OUTCOME (ok|failed|locked),
                              ATTEMPTED_AT. The source of the sign-in limit.

 Rules and columns on tables drawn above, not drawn as boxes:
   DNC_List: one active row per EMAIL_NORM (partial unique index, 068);
     removed rows stay beside it.
   Sent_Emails: refused without an active Send_Permission row for its
     address (trigger sent_emails_require_permission, 066); joined by
     address, no FK.
   Drip_Recipients.STOP_REASON gains no_permission (066).
   Settings.SESSION_MAX_HOURS (067), also on Settings_History.



 ADDED SINCE  (sql/069, drawn 2026-11-17)
 ═══════════════════════════════════════════════════════════════════════════

  Jurisdiction_Checks (069)   the item 190 trial's log: PK CHECK_ID,
                              FK SEARCH_ID ► Address_Searches (UNIQUE: one
                              check per search), FK CHECKED_BY ► Users. The
                              system's answer copied in when recorded (place,
                              county, nearest line and its distance, the
                              near-boundary flag and setting, the boundaries'
                              load time), then the book's side: VERDICT
                              (agrees|differs), BOOK_ANSWER, CAUSE, NEW_BUILD,
                              NOTE. Append-only (trigger
                              trg_jurisdiction_checks_guard).

 Columns on tables drawn above, not drawn as boxes:
   Settings.JURISDICTION_NEAR_BOUNDARY_M (069, 10 to 1000 m, default 150),
     also on Settings_History.



 ADDED SINCE  (sql/070 to sql/072, drawn 2026-11-30)
 ═══════════════════════════════════════════════════════════════════════════

  Contacts (070)              RBI's in-house contact database (item 83): PK
                              CONTACT_ID, FK BATCH_ID ► Contact_Import_Batches
                              (no cascade), LINE_NO, PART_NO of PART_COUNT,
                              SOURCE_ID (RBI's Id, NOT NULL, not blank), names,
                              ORGANIZATION, CONTACT_TYPE (as typed; not a send
                              rule), EMAIL_RAW (NULL when none usable),
                              EMAIL_NORM, ACCOUNT_MGR, PRIORITY_ACCOUNT, NOTES.
                              UQ (BATCH_ID, LINE_NO, PART_NO). Append-only
                              (trigger trg_contacts_guard). Joined to
                              Send_Permission and DNC_List by address, no FK.
  Contacts_Current (070)      a view, not a table: for each SOURCE_ID, its rows
                              from the newest committed upload holding it.
  Contact_Import_Batches ◄    staging for one upload, previewed before Add, like
    Contact_Import_Rows       the permission import. FK PERMISSION_BATCH_ID ►
    (070)                     Permission_Import_Batches (UNIQUE, ON DELETE
                              CASCADE): one upload stages both, and discarding
                              or sweeping the permission batch takes the contact
                              batch with it; a committed one is never cascaded
                              away, because Contacts references it. FK
                              UPLOADED_BY ► Users. The rows: every source
                              column, REJECTED, FLAGGED.

 Rules and columns on tables drawn above, not drawn as boxes:
   Permission_Import_Rows.PART_NO (070) and DNC_Import_Rows.PART_NO (071),
     each in its table's primary key: one file line can stage several
     addresses (item 316).
   Settings.SEND_SANDBOX (default true) and SANDBOX_ADDRESSES (072, item 317),
     also on Settings_History.
   Sent_Emails: while Settings.SEND_SANDBOX is on, refused for an address not
     in SANDBOX_ADDRESSES (trigger sent_emails_sandbox, 072), beside the
     permission trigger (066).
