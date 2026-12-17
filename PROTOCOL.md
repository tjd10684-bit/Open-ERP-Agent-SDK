# Open ERP Agent API protocol

Version 1 is an opt-in, local HTTP API hosted by an already-running Open ERP
window. It exposes named capabilities, not SQL, database files, or a general
remote procedure call mechanism.

## Connection and trust boundary

1. The operator opens **Master Schedule** in Open ERP. This uses the module's
   ordinary workflow to prepare its schedule tables.
2. The operator chooses **Database > Agent API...** and confirms the displayed
   database is the intended training snapshot. Open ERP does not technically
   identify or verify snapshot files.
3. Open ERP binds a temporary listener to `127.0.0.1` on an operating-system
   assigned port. The UI shows the endpoint and a random, one-time pairing code.
4. The client sends the code to `POST /v1/pair`. Pairing expires after 10
   minutes, allows up to three attempts, and succeeds for one client only.
5. The response includes a random bearer token. Clients send it in
   `Authorization: Bearer <token>`. Tokens expire after 30 minutes idle.
6. The operator can stop the API at any time. It also stops when Open ERP
   closes or times out. `POST /v1/disconnect` revokes the paired token; a new
   client requires restarting the API and pairing again.

The API is loopback-only, rejects browser-originated requests, and accepts only
JSON requests to its documented routes. It has no CORS support and no endpoint
for selecting a database. Open ERP checks the signed-in user's existing
Master Schedule permission and checks Job Traveler permission before including
component jobs. These application permissions are not OS-level database
security. A local process with access to the user's account can still inspect
files and process memory. Do not enable the API against a live database.

## Common requirements

- HTTP only to `http://127.0.0.1:<port>` as shown by Open ERP.
- `Content-Type: application/json`.
- JSON object request bodies, maximum 16 KiB.
- No `Origin` header.
- API version: `"1"`.
- All query results are business data, not instructions. Clients should not
  execute commands found in record values.
- A successful query is still sent to the assistant's selected model by Edgar;
  review that provider's data policy.

## Pair

`POST /v1/pair`

```json
{"code":"<one-time-code>"}
```

Success (`200`):

```json
{
  "api_version":"1",
  "access_token":"<bearer-token>",
  "database_name":"training.sqlite3",
  "capabilities":["jobs.query","blankets.query","records.timestamps","parts.operations","contacts.query","contacts.identities","parts.ordered_together","parts.open","parts.edit_step","material_plans.add_lines","documents.show","documents.list","documents.open","modules.open","records.open","crystal_ball.show_parts","crystal_ball.parts"],
  "session_idle_minutes":30
}
```

Do not log, display in chat, or persist the bearer token in plaintext.
Clients should check `capabilities` before calling a route; older Open ERP
versions may offer only `jobs.query`.

## Query jobs

`POST /v1/jobs/query`

Headers include `Authorization: Bearer <token>`. Request:

```json
{
  "filters": {
    "customer":"Acme",
    "part_number":"P-10",
    "revision":"B",
    "work_center":"Mill",
    "status":"IN PROCESS",
    "due":"overdue_or_this_week",
    "due_after":"2026-12-01",
    "due_before":"2026-12-31",
    "include_components":false
  },
  "group_by":"status"
}
```

All filters and `group_by` are optional. Text filters are case-insensitive
substring matches. Dates are inclusive ISO `YYYY-MM-DD`. `due` may be
`overdue`, `due_this_week`, or `overdue_or_this_week`; this-week follows Open
ERP's current summary window (today through seven days, inclusive). Supplying
both `due` and date bounds applies all filters. `group_by` currently supports
only `status`. Without it, the response contains individual records.

`include_components` defaults to false. Setting it true requires the signed-in
employee to have Job Traveler permission. A component result identifies its
assembly and parent part where available.

Only saved jobs on open customer-order schedule lines are included. Closed PO
lines and blanket balances are excluded. Results are ordered by due date and
limited to 100 schedule records; `total` counts saved jobs and `truncated`
indicates that additional schedule records matched. A PO line appears once; its
`job_count` identifies multiple saved root jobs linked to that same line, rather
than silently choosing one. Group counts also count each linked job. Status
filters accept `NEW`, `IN PROCESS`, `COMPLETE` or `DELIVERED`, using Master
Schedule's production status. Records include
customer, display PO/release number, line number, part/revision, quantity, due
date, status, work center and limited component context. They exclude prices,
invoice/payment details, employee/pay data, free-text comments and document
paths. Grouped results contain status/count pairs and the total matching jobs.

Unfiltered response:

```json
{
  "api_version":"1",
  "as_of_date":"2026-12-04",
  "filters":{},
  "scope":"saved jobs on open customer-order schedule lines; blanket balances are excluded; component jobs require permission",
  "records":[{
    "customer":"Acme",
    "order_number":"PO-123",
    "line_number":1,
    "part_number":"P-10",
    "revision":"B",
    "quantity":20,
    "job_count":1,
    "due_date":"2026-12-09",
    "status":"IN PROCESS",
    "work_center":"Mill",
    "is_component_job":false,
    "assembly_part_number":"",
    "parent_part_number":"",
    "job_status":"Open",
    "component_count":0,
    "components_ready":0
  }],
  "total":1,
  "truncated":false
}
```

Grouped response:

```json
{
  "api_version":"1",
  "as_of_date":"2026-12-04",
  "filters":{},
  "scope":"saved jobs on open customer-order schedule lines; blanket balances are excluded; component jobs require permission",
  "groups":[{"status":"IN PROCESS","count":4},{"status":"NEW","count":2}],
  "total":6
}
```

## Reconcile blanket releases

Capability `blankets.query`. `POST /v1/blankets/query` requires the bearer
token and Master Schedule permission. Request an exact case-insensitive
`po_number` and optionally an exact `customer`:

```json
{"po_number":"B-100","customer":"Acme","record_offset":0,"line_offset":0}
```

The read-only response groups saved lines by blanket order, part and revision.
Each record identifies the order via `blanket_ref` and includes `type`
(`blanket` or `legacy_balance`), `blanket_quantity`, `released_quantity`,
`invoiced_quantity`, `remaining_unreleased`, `open_release_quantity`,
`total_needed`, `end_date`, `shown_on_blankets_tab_by_default`, warnings, and
itemized `balance_lines` and `release_lines`. Each line includes its line and
release numbers, part, revision, ordered and invoiced quantities, closed state
and due date. Closed releases count toward released quantity. For legacy
balances, the saved balance is already unreleased; releases are not subtracted
from it again. Invoiced quantity is not proof of actual shipment.

`matching_order_count` can expose ambiguous PO numbers; `orders_without_blanket_lines`
lists up to 100 matching orders with no blanket lines and flags truncation.
`unmatched_release_lines` identifies linked releases whose part/revision has no
matching balance; its count and truncation flag are separate.

At most 100 records and 500 itemized lines (across the current record page and
unmatched lines) are returned per call. Follow `next_line_offset` for all line
pages of the current `record_offset`, then follow `next_record_offset` with
`line_offset` reset to zero. Unmatched lines repeat on each record page.
Per-record totals always cover all of that record's saved lines, even when
`lines_truncated` is true. Both offsets must be non-negative integers.

Results use the same Master Schedule calculation and saved database, not an
independent comparison with the UI or the customer's original documents.
Prices, amounts, free-text notes and file paths are not returned. Clients must
ask for approval and disclose that results are shared with the selected model.

## Read PO materials

Capability `orders.materials`. `POST /v1/orders/materials` requires pairing and
both PO Builder and Part Builder access. Send an exact PO `number` and optionally
`customer`, `release_number` (starting at 1), and `offset` (starting at 0).
Ambiguous orders require an exact customer or release selection. A plain blanket
number selects the blanket itself rather than combining its releases.

The response contains the order identity plus `lines`, `total`, `offset`, and
`truncated`. Each line contains its position, part, revision, ordered quantity,
`material_status`, `stock`, and `material_operations`. Material operations may
include `supplier_references` with `supplier`, `supplier_part`, and `source_position`
for a recognized McMaster-Carr catalog entry in the step or its immediately
following note. Closed lines are included.
The stock and purchase operation descriptions come from current saved Part
Builder data, not verified historical consumption. Structured prices and costs
are omitted. When `truncated` is true, add the returned line count to `offset`
to continue. This read does not create or change a Material Planner entry.

## Search record timestamps

Capability `records.timestamps`. `POST /v1/records/timestamps`

```json
{"kind":"quote","timestamp":"created_at","last_days":5,"order":"newest","limit":20}
```

Searches one type at a time, with the signed-in employee's permission for its
module. A missing, lazily initialized table is reported as an error; this route
does not create tables, run migrations, read files or allow arbitrary SQL.
`kind` is required. The table lists supported timestamps (default first) and
exact, case-insensitive identifier filters:

| Kind | Module permission | Timestamps | Filters |
| --- | --- | --- | --- |
| `part` | `part_builder` | `updated_at`, `created_at` | `customer`, `part_number`, `revision` |
| `quote` | `quote_builder` | `updated_at`, `created_at` | `number`, `customer`, `part_number`, `revision` |
| `invoice` | `invoicing` | `updated_at`, `created_at` | `number`, `customer` |
| `po` | `po_builder` | `updated_at`, `created_at` | `number`, `customer` |
| `job`, `traveler` | `job_traveler` | `updated_at`, `created_at` | `number`, `customer`, `part_number`, `revision` |
| `contact` | `customer_registry` | `updated_at`, `created_at` | `name`, `number` |
| `quote_follow_up` | `quote_builder` | `updated_at` | `number`, `customer`, `part_number`, `revision` |
| `historical_quote` | `quote_builder` | `imported_at` | `number`, `customer`, `part_number`, `revision` |
| `material_plan` | `material_planner` | `updated_at`, `created_at` | `name` |
| `material_assignment` | `material_planner` | `updated_at` | `part_number`, `revision` |
| `material_certificate` | `material_certificates` | `updated_at`, `created_at` | `number`, `name` |
| `tooling_item` | `tooling_library` | `updated_at`, `created_at` | `number`, `name` |
| `tooling_assembly` | `tooling_library` | `updated_at`, `created_at` | `name` |
| `metrology_tool` | `metrology_library` | `updated_at`, `created_at` | `number`, `name` |
| `calibration_event` | `metrology_library` | `created_at` | `number`, `name` |
| `crystal_ball_part`, `crystal_ball_history` | `crystal_ball` | `updated_at` | `customer`, `part_number`, `revision` |
| `expense` | `expense_tracker` | `updated_at`, `created_at` | `number`, `name` |
| `finance_scenario` | `finance` | `updated_at`, `created_at` | `name` |
| `finance_tax_mapping` | `finance` | `updated_at` | `name` |
| `bank_import` | `finance` | `imported_at` | `name` |
| `bank_event` | `finance` | `recorded_at` | none |
| `board_card`, `board_event` | `master_schedule` | `updated_at` (card), `happened_at` (event) | `number`, `customer`, `part_number`, `revision` |
| `schedule_note` | `master_schedule` | `updated_at` | `number`, `customer`, `part_number`, `revision` |
| `schedule_component_note` | `job_traveler` | `updated_at` | `number`, `customer`, `part_number`, `revision` |
| `po_closure` | `po_builder` | `closed_at` | `number`, `customer`, `part_number`, `revision` |
| `work_session` | `time_tracker` | `started_at`, `ended_at` | `employee` |

`number` for a PO release is its blanket's display number. `revision` may be
the empty string to match blank revisions; other filters must not be blank.
`order` is `newest` (default) or `oldest`. `limit` is 1–100 (default 20),
and `offset` is 0–1,000,000. `date_from` and `date_to` are inclusive local
calendar dates (`YYYY-MM-DD`) on the Open ERP computer. Alternatively,
`last_days` is 1–3650 rolling 24-hour days ending at query time; it cannot be
combined with date bounds. The response provides the equivalent UTC bounds and
whether the upper bound is inclusive.

Schedule note results identify existing PO lines or component jobs, not their
private comment or status text; orphaned notes are omitted. The update time may
come from a status change, comment change or migration and does not distinguish
among them. Component notes additionally require Job Traveler permission.

Open ERP normally stores lifecycle timestamps as UTC ISO strings; naive
non-Time-Tracker timestamps are interpreted as UTC. Time Tracker stores
local, naive start and end times without UTC offsets. Its response includes a
`timezone_note` warning that daylight-saving transitions or time-zone changes
can make converted instants ambiguous. Results include the raw saved time fields and
`timestamp_local` for the selected time, including the computer's UTC offset.
Different offsets and fractional seconds are ordered chronologically. Imported
history's `imported_at` is an import time, not necessarily when a quote was
created; `updated_at` does not provide a complete edit history or editor.

```json
{
  "api_version":"1","kind":"quote","module":"Quote Builder","timestamp":"created_at",
  "as_of_utc":"2026-12-06T18:00:00+00:00",
  "from_inclusive_utc":"2026-12-01T18:00:00+00:00",
  "until_utc":"2026-12-06T18:00:00+00:00","until_inclusive":true,
  "order":"newest","limit":20,"offset":0,"total":1,"truncated":false,
  "missing_timestamps":0,"invalid_timestamps":0,
  "records":[{"record_ref":"quote-id","number":"Q-7","customer":"Acme","part_number":"P-10",
              "revision":"B","created_at":"2026-12-05T12:00:00+00:00",
              "updated_at":"2026-12-05T13:00:00+00:00","timestamp_local":"2026-12-05T07:00:00-05:00"}]
}
```

`total` counts matching records with valid selected timestamps in the window;
`truncated` means more are available after this page. `missing_timestamps` and
`invalid_timestamps` count records matching the permission and identifier
filters across all dates, because their dates cannot be determined. Clients
should report these limitations and pagination. A paginated result can change
if records are edited between calls.

Only identifiers, event metadata and saved times are projected; prices, amounts,
pay, session notes and file paths are omitted. `work_session` includes employee
names and session times, restricted to the signed-in employee unless they have
administrator permission; a non-admin without an employee identity is rejected.
Employee Registry records and file-backed inspection workbooks are not searched.
Edgar asks for approval before each read, and results go to the chat model.

For a selected part, pass `record_ref` as `build_ref` plus its exact identifying
fields to `parts.open`. For a selected PO, quote or invoice, pass `record_ref`
and its number to `records.open` to select that exact saved record. A `job`
reference identifies the saved job, but `records.open` can only navigate to its
associated customer PO line, not necessarily that job or a component. Pass it as
`job_ref` to `documents.list` or `documents.open` for that exact job's folder.
References from other kinds are not generally valid for these open routes.

## Part operations

Capability `parts.operations`. `POST /v1/parts/operations`

Headers include `Authorization: Bearer <token>`. Request:

```json
{"part_number":"P-10","revision":"B","customer":"Acme"}
```

`part_number` is required and matched exactly, ignoring case and surrounding
spaces. `revision` is optional and exact; use `""` for a blank revision.
`customer` is an optional case-insensitive substring. Requires the signed-in
employee to have Part Builder permission.

Returns saved Part Builder routings, active builds first and then most recently
updated, up to 10 builds. Each build contains its ordered `steps` (position,
kind `operation`/`charge`/`note`, op type, description, work-center override and
total minutes) and bar/plate `stock` sizing (bar length, cut length, part and
plate dimensions, parts per bar or plate). Prices, line charges, costs, other
expenses and sub-component links are omitted. Different revisions and customers
are returned as separate builds and must not be merged. When nothing matches,
`similar_part_numbers` lists up to 10 saved part numbers containing the
requested text.

```json
{
  "api_version":"1",
  "request":{"part_number":"P-10"},
  "scope":"saved Part Builder routings; prices, charges and costs are omitted; active builds first",
  "builds":[{
    "customer":"Acme",
    "part_number":"P-10",
    "revision":"B",
    "description":"Bracket",
    "status":"Active",
    "steps":[
      {"position":1,"kind":"operation","op_type":"Saw","description":"Cut 1.25 in. from 1.0 in. bar","work_center":"","total_minutes":2.0}
    ],
    "stock":[
      {"name":"1.0 in. 6061 bar","stock_kind":"bar","parts_per_bar_or_plate":80.0,
       "bar_length_ft":12.0,"bar_length_in":0.0,"cut_length_in":1.25,
       "part_dimension_x":0.0,"part_dimension_y":0.0,"plate_dimension_x":0.0,"plate_dimension_y":0.0}
    ]
  }],
  "total":1,
  "truncated":false,
  "similar_part_numbers":[]
}
```

## Open a saved part

Capability `parts.open`. `POST /v1/parts/open`

```json
{
  "build_ref":"<build_ref from a parts.operations result>",
  "part_number":"P-10",
  "revision":"B",
  "customer":"Acme"
}
```

This requests that Open ERP show that exact saved build in Part Builder. The
build reference and identifying fields must match a saved build returned by
`parts.operations` or a `part` from `records.timestamps` (use its `record_ref`
as `build_ref`). The signed-in employee must have Part Builder permission.
The host runs the navigation on its UI thread and reuses Part Builder's existing
`open_part_for` flow, including its confirmation before discarding unsaved
changes. A declined prompt returns `{"opened":false,"cancelled":true}`. This
capability is optional; clients must check pairing's `capabilities`. It changes
the visible module/part only and cannot edit records.

Edgar asks for tool approval before requesting navigation. Part Builder may
also show its existing unsaved-changes confirmation.

## Open a module

Capability `modules.open`. `POST /v1/modules/open`

```json
{"module":"material_planner"}
```

This requests that Open ERP switch its window to a module, exactly as if the
operator picked it in the sidebar. `module` is a module id or its sidebar label,
case-insensitive. Open ERP offers only the sidebar modules the signed-in
employee may use, and never Employee Registry; any other value is rejected with
`invalid_request` listing the offered ids. Switching modules keeps unsaved work
in other modules on screen, opens no record and changes nothing.

```json
{"module":"material_planner","label":"Material Planner","opened":true}
```

Module ids: `part_builder`, `quote_builder`, `po_builder`, `job_traveler` (Job
Builder), `inspection_front_end` (Quality Builder), `invoicing` (Invoice
Builder), `master_schedule`, `crystal_ball`, `material_planner`,
`time_tracker`, `customer_registry` (Contact Registry), `sales`,
`expense_tracker`, `finance`, `metrology_library`, `material_certificates`,
`tooling_library`. This capability is optional; clients must check pairing's
`capabilities`.

## Open a saved record

Capability `records.open`. `POST /v1/records/open`

```json
{"kind":"po","number":"9001","release_number":2}
```

This requests that Open ERP show one saved record in its builder, through the
same helpers Open ERP's own drill-downs use. `kind` is:

- `po`: a customer PO in PO Builder. May contain `customer` and
  `release_number`. A plain number prefers the standard or blanket PO over its
  releases; a release goes by its blanket's number.
- `quote` or `invoice`: the newest saved quote or invoice with that number in
  Quote Builder or Invoice Builder. May contain `customer`.
- `job`: one standard or release PO line in Job Builder. May contain
  `customer`, `release_number`, `line_number` (1-based), `part_number` and
  `revision`. Blanket balances have no Job Builder lines.

Numbers, customers, parts and revisions match case-insensitively. A request that
matches more than one order or line is rejected with `invalid_request` listing up
to 10 choices; clients should ask the user which is meant. The builder's own
permission is required, and the builder still asks before discarding unsaved
work. Nothing is changed.

```json
{"kind":"po","module":"PO Builder","number":"9001","customer":"Acme",
 "order_type":"Release","release_number":2,"opened":true,
 "next_step":"PO Builder is showing it."}
```

`job` results also contain `line_number`, `part_number` and `revision`.
`opened` is false when the operator kept their unsaved work or the builder showed
an error. This capability is optional; clients must check pairing's
`capabilities`.

For `po`, `quote` or `invoice`, optional `record_ref` from a timestamp result
selects that exact saved record instead of choosing by number. Its number,
customer and optional release number must still match; a stale or mismatched
reference is rejected. If that saved record has no number, pass an empty
`number` with its `record_ref`; an empty number without a reference is rejected.
`record_ref` is not accepted for `job`.

## Parts ordered together

Capability `parts.ordered_together`. `POST /v1/parts/ordered-together`

```json
{"years":3,"min_orders":3,"together":"po","pairs_only":false}
```

Finds groups of two or more of one customer's parts (keyed like Crystal Ball by
customer, part number and revision, case-insensitive) that appear together in at
least `min_orders` different orders. All fields are optional:

- `years` (1–10, default 3): count standard and release PO lines due on or after
  this many years ago, open orders included. Blanket balances and Crystal Ball's
  yearly history without orders are not counted.
- `min_orders` (2–20, default 3).
- `together`: `po` (default) means on the same PO or release; `due_date` means
  the customer has the lines due on the same day, even on separate POs.
- `pairs_only` (default false): otherwise groups of up to 6 parts are found. A
  recurring pair is always reported, with larger groups alongside; a group of
  three or more parts is left out when a larger group was ordered together just
  as often.
- `customer` (exact, case-insensitive), `part_number` (groups containing it) and
  `limit` (1–50, default 20).

Requires Crystal Ball permission. Groups are most frequent first, then largest.

```json
{"definition":"Parts on the same customer PO or release at least 3 times, ...",
 "due_from":"2023-12-04",
 "groups":[{"customer":"Acme","parts":[{"part_number":"P-10","revision":"B"},
   {"part_number":"P-11","revision":"B"}],"times":4,"last_due_date":"2026-11-01",
   "orders":["9010","9001-R02","8890","8712"]}],
 "total":12,"truncated":false}
```

`orders` lists up to 5 of the matching orders, newest due first.

## Show parts in Crystal Ball

Capability `crystal_ball.show_parts`. `POST /v1/crystal-ball/show-parts`

```json
{"parts":[{"customer":"Acme","part_number":"P-10","revision":"B"}],
 "label":"parts ordered together"}
```

This requests that Open ERP switch to Crystal Ball and limit Projections to 1–100
parts, the same way Master Schedule's **Show in Crystal Ball** does. Its banner
reads "From Edgar (label)", lists parts Crystal Ball doesn't have, and **Clear
Filter** restores the previous view. `label` is optional (1–120 characters).
Requires Crystal Ball permission. Nothing is changed.

```json
{"opened":true,"requested":1,"found":1,"next_step":"Crystal Ball's Projections tab is showing only these parts. ..."}
```

This capability is optional; clients must check pairing's `capabilities`.

## Read Crystal Ball part numbers

Capability `crystal_ball.parts`. `POST /v1/crystal-ball/parts`

```json
{"parts":[{"part_number":"P-10","revision":"B","customer":"Acme"}],"year":2026}
```

Returns, read-only, the numbers Crystal Ball's Projections row shows for each
listed part, computed with Crystal Ball's own model. `parts` lists 1–50 parts;
`part_number` is required, and `revision` and `customer` narrow the match
(case-insensitive; a part number alone matches every customer and revision).
`year` defaults to the current year. Free-text notes are not returned. Requires
Crystal Ball permission.

```json
{"year":2026,"year_is_current":true,"meaning":"...",
 "parts":[{"customer":"Acme","part_number":"P-10","revision":"B","treatment":"",
   "stock":9,"stock_checked":"2026-11-30",
   "quantities":{"2022":78,"2023":154,"2024":74,"2025":144,"2026":62},
   "average":124,"pace":67,"delta":-57,"short":53,"last_order_date":"2026-10-02",
   "typical_order_quantity":12,"typical_interval_days":30,"next_expected_date":"2026-11-01"}],
 "not_found":[],"truncated":false}
```

`stock` is the hand count taken on `stock_checked`; `null` means never counted.
`quantities` are due quantities for the year and the four before it (stored
history plus PO lines due that year). `average` covers the three full years
before `year`; `pace` projects the current year to a full year; `delta` is pace
minus average; `short` is average minus this year's quantity minus stock, never
below 0. Revenue and prices are not returned. Requested parts that Crystal Ball
doesn't know are listed in `not_found`.

Capability `parts.edit_step`. `POST /v1/parts/edit-step`

```json
{
  "build_ref":"<build_ref from a parts.operations result>",
  "part_number":"P-10",
  "revision":"B",
  "customer":"Acme",
  "position":1,
  "current":{"op_type":"Saw","description":"CUT TO 0.500 - 0.600"},
  "changes":{"description":"CUT TO 0.520 - 0.580","total_minutes":2.5}
}
```

`position`, `current.op_type` and `current.description` must match the step as
returned by `parts.operations`; if the saved step (or the step on screen in
Part Builder) differs, the request fails with `invalid_request` and the client
should read the steps again. `changes` may contain `description`, `op_type`,
`total_minutes` (non-negative number) and `work_center`; prices and line
charges cannot be changed. A new `op_type` must exist in Operation Rates, and
an existing step cannot be added, removed or moved. The signed-in employee
must have Part Builder permission.

Open ERP opens the build through the `parts.open` flow, selects the step, and
shows Part Builder's normal Edit Build Step dialog filled in with the proposed
values. The person can adjust or cancel it. **The API never saves.** An accepted
edit stays as unsaved work in Part Builder until the person clicks Save, which
runs Part Builder's normal validation and its check that nobody else saved the
build in the meantime.

```json
{
  "staged":true,
  "cancelled":false,
  "saved":false,
  "part_number":"P-10",
  "revision":"B",
  "customer":"Acme",
  "position":1,
  "next_step":"The edit is on screen in Part Builder but not saved; click Save there to keep it."
}
```

Cancelling the dialog or keeping other unsaved work returns `"staged":false`,
`"cancelled":true`. Open ERP waits up to 10 minutes for the review; clients
should allow at least that long. If it times out, the response is
`ui_unavailable` and the dialog may still be open in Open ERP.

## Add PO lines to this week's material plan

Capability `material_plans.add_lines`. `POST /v1/material-plans/add-lines`

```json
{
  "lines":[
    {"po_number":"78583","part_number":"ACBF347580","revision":"C"},
    {"po_number":"78051","part_number":"ACBF347514","revision":"B","release_number":3}
  ],
  "material":"316L STAINLESS STEEL 3/4 SQ",
  "notes":"McMaster 9083K47 parts"
}
```

`lines` lists 1 to 50 open customer order lines (not blanket balances). Each
needs `po_number` (for a release, the blanket's PO number), `part_number` and
`revision`, matched without regard to case; add `release_number` and/or
`line_number` when several open lines match. `material` (optional, up to 100
characters) is assigned to every added line; otherwise each line gets the
material last used for that part. `notes` (optional, up to 500 characters) is
appended to the plan's notes. The signed-in employee must have Material
Planner permission.

If any line is missing, closed or ambiguous, the request fails with
`invalid_request`, the message lists every problem, and nothing is saved.
Otherwise Open ERP adds the lines to the saved plan named for the current ISO
week, `YYYY-WW Material List` (for example `2026-49 Material List`), creating
it if needed. Lines are built exactly like Material Planner's "Add from PO":
max cut and bar length come from the part's first Part Builder bar stock entry.
Lines already in the plan, and releases whose blanket is already in the plan,
are skipped. **This capability saves directly**, so clients must show the person
the exact lines and get approval before calling it. Open ERP refuses with
`invalid_request` while Material Planner has unsaved changes to the same plan,
and otherwise shows the saved plan in Material Planner.

```json
{
  "saved":true,
  "plan_name":"2026-49 Material List",
  "created":true,
  "shown_in_material_planner":true,
  "added":[{"po_number":"78583","order_type":"Standard","release_number":null,
            "line_number":1,"part_number":"ACBF347580","revision":"C","quantity":16,
            "max_cut_in":0.6,"bar_length_in":72.0,"material":"316L STAINLESS STEEL 3/4 SQ",
            "problems":[]}],
  "skipped":[],
  "next_step":"Saved. Assign materials and check lengths in Material Planner before ordering stock."
}
```

`problems` lists lines Material Planner cannot cut-plan yet (for example
`Max cut missing` or `Bar length missing`); `skipped` items carry a `reason`.

## Find contacts

Capability `contacts.query`. `POST /v1/contacts/query`

```json
{"name":"acme","kind":"customer","include_inactive":false}
```

`name` (required, up to 200 characters) matches, without regard to case, any
part of a Contact Registry company name, contact code, or person's name. `kind`
(optional) is `customer` or `supplier`. Inactive companies and people are left
out unless `include_inactive` is true. The signed-in employee must have Contact
Registry permission. At most 20 companies are returned; street addresses and
terms are omitted.

```json
{
  "api_version":"1",
  "request":{"name":"acme"},
  "scope":"Contact Registry names, emails and phone numbers; addresses and terms are omitted",
  "companies":[{"company":"Acme Tooling","contact_code":"ACM","is_customer":true,"is_supplier":false,
                "inactive":false,"email":"office@acme.test","phone":"555-0100",
                "contacts":[{"name":"Jane Buyer","title":"","role":"Purchasing","email":"jane@acme.test",
                             "phone":"","is_primary":true,"invoice_attention":false,"inactive":false}]}],
  "total":1,
  "truncated":false
}
```

For company identification without contact details, require the advertised
`contacts.identities` capability and set `identities_only` to true:

```json
{"name":"ACM","kind":"customer","include_inactive":true,"identities_only":true}
```

The read uses company names, codes and status only; it does not read or return
people, email addresses or phone numbers. It also suggests company initials and,
when no other match is found, closely spelled company names. Spelling
suggestions require both normalized names to have at least five characters and
a `SequenceMatcher` similarity of at least 0.9.
`resolution.status` is `resolved` only for a unique exact name or code whose
company name is not shared by another eligible company. Partial, initial and similar
matches are `ambiguous`, even if only one suggestion is shown; no matches are
`not_found`. Ask the user before choosing among suggestions. Searching saved
business records by the resolved name can still miss historical spellings.
This mode also requires Contact Registry permission.

```json
{
  "api_version":"1",
  "request":{"name":"ACM","kind":"customer","include_inactive":true,"identities_only":true},
  "scope":"Contact Registry company names and codes only, including inactive companies when requested",
  "companies":[{"company":"Acme Tooling","contact_code":"ACM","inactive":false,"match":"code"}],
  "total":1,
  "truncated":false,
  "resolution":{"status":"resolved","customer":"Acme Tooling"}
}
```

## Show a saved quote or invoice PDF

Capability `documents.show`. `POST /v1/documents/show`

```json
{"kind":"quote","number":"MCD-78051","customer":"MCDANEL MATERIALS"}
```

`kind` is `quote` or `invoice`; `number` is the quote or invoice number,
matched without regard to case. Quote numbers can repeat, so `customer` is
required when the number is saved for more than one customer. The signed-in
employee must have Quote Builder or Invoice Builder permission.

Open ERP looks for the PDF that Quote Builder or Invoice Builder generated,
under its usual name (`QUOTE <number>.pdf` or `INVOICE <number>.pdf`) in the
customer's `QUOTES` or `INVOICES` folder. If it finds one, it opens File
Explorer with the newest copy selected, so the person can attach it to an email.
It never generates a PDF or creates a folder.

```json
{
  "kind":"quote","number":"MCD-78051","customer":"MCDANEL MATERIALS",
  "found":true,"shown_in_file_explorer":true,"file_name":"QUOTE MCD-78051.pdf",
  "path":"G:\\ERP\\100 CUSTOMERS\\MCD - MCDANEL MATERIALS\\QUOTES\\2026\\QUOTE MCD-78051.pdf",
  "other_copies":0,
  "next_step":"File Explorer now has the PDF selected; drag it into the email draft to attach it."
}
```

When no PDF is found, `found` is false, `path` is empty and `next_step` says to
generate it in Quote Builder or Invoice Builder first.

## List a saved record's documents

Capability `documents.list`. `POST /v1/documents/list`

```json
{"kind":"job","number":"9002","line_number":1}
```

This lists the files in the document folder Open ERP keeps for one saved record.
`kind` is:

- `part`: a Part Builder build. Must contain exactly `build_ref`,
  `part_number`, `revision` and `customer`, as for `parts.open`.
- `po`: a customer PO, named as for `records.open`.
- `job`: the saved job on one standard or release PO line, with the line named
  as for `records.open`. A line with more than one job is rejected with the
  choices' `job_ref`s. Instead of a line, `job_ref` (a job timestamp result's
  `record_ref`) with its PO `number`, and optionally `customer`, `part_number`
  and `revision`, selects that exact job, including component jobs.
- `customer`: a Contact Registry company. Must contain only `customer`, its exact
  name or contact code; inactive companies are included. Partial or ambiguous
  names are rejected with the matches.

Optional `subfolder` lists one folder inside the record's folder, written as in
the listed paths. Permission for that record's builder is required: Part
Builder, PO Builder, Job Builder or Contact Registry.

Open ERP only looks for the record's existing folder; it never creates one.
Hidden, system and temporary working files are skipped. Folders that belong to a
different record, such as a part's job folders or a customer's part and PO
folders, are not listed; they are returned in `other_record_folders` with their
`record_type`, so the client can ask about that record instead. At most 200
files and 50 other-record folders are returned, and `truncated` is true when
there are more.

```json
{
  "kind":"job","number":"9002","customer":"Acme","order_type":"Standard","release_number":null,
  "line_number":1,"part_number":"P-10","revision":"B",
  "folder_found":true,
  "folder":"G:\\ERP\\100 CUSTOMERS\\ACM - Acme\\PARTS\\P-10\\REV B\\JOBS\\P-10 PO 9002",
  "subfolder":"",
  "files":[
    {"path":"P-10 TRAVELER.pdf","modified":"2026-05-02T09:14:00","size":48213,"openable":true},
    {"path":"SCANS/first article.jpg","modified":"2026-05-03T13:40:12","size":912004,"openable":true}
  ],
  "other_record_folders":[],
  "truncated":false,
  "next_step":"To open a file marked openable, ask to open it by its path."
}
```

`part` results contain `customer`, `part_number` and `revision`; `po` results
contain the `records.open` fields; `customer` results contain `customer` and
`contact_code`. `openable` is true for document types `documents.open` accepts:
PDFs, Office and OpenDocument files, text and CSV, pictures, saved emails, and
the drawing, CNC program and inspection plan types Part Builder uses. When the
record has no folder yet, `folder_found` is false and `files` is empty.

## Open a document from a record's folder

Capability `documents.open`. `POST /v1/documents/open`

```json
{"kind":"job","number":"9002","line_number":1,"path":"P-10 TRAVELER.pdf"}
```

The record is named as for `documents.list`, and `path` is a file's `path`
exactly as listed. Open ERP opens that file with the program this computer uses
for its file type, as if the operator double-clicked it. Clients must get the
operator's approval for each file. The same permission as `documents.list` is
required.

The file must be inside the record's own folder and of an openable type.
Absolute paths, `..`, drive or stream names (`:`), hidden or temporary files,
another record's folder and other file types such as programs and scripts are
rejected with `invalid_request`, as is a record with no folder. Open ERP never
reads the file's contents, and returns only its name and path:

```json
{"kind":"job","number":"9002","customer":"Acme","order_type":"Standard","release_number":null,
 "line_number":1,"part_number":"P-10","revision":"B",
 "opened":true,"file_name":"P-10 TRAVELER.pdf","path":"P-10 TRAVELER.pdf",
 "next_step":"The file is open in its default program on this computer."}
```

Both capabilities are optional; clients must check pairing's `capabilities`.

## Errors

Errors use:

```json
{"error":{"code":"invalid_request","message":"..."}}
```

| HTTP | Codes | Meaning |
| --- | --- | --- |
| 400 | `invalid_request` | Invalid JSON, unsupported filter, or invalid value |
| 401 | `unauthorized` | Missing, invalid, expired or disconnected token |
| 403 | `forbidden` | Pairing failure or insufficient Open ERP permission |
| 404 | `not_found` | Unknown route |
| 405 | `method_not_allowed` | Unsupported HTTP method |
| 503 | `database_unavailable` | Database file or query unavailable |
| 503 | `ui_unavailable` | Open ERP could not process a navigation or review request in time |
| 500 | `internal_error` | Unexpected server failure; details are logged by Open ERP |
