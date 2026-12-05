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
  "capabilities":["jobs.query","parts.operations","contacts.query","parts.open","parts.edit_step","material_plans.add_lines","documents.show"],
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
`parts.operations`. The signed-in employee must have Part Builder permission.
The host runs the navigation on its UI thread and reuses Part Builder's existing
`open_part_for` flow, including its confirmation before discarding unsaved
changes. A declined prompt returns `{"opened":false,"cancelled":true}`. This
capability is optional; clients must check pairing's `capabilities`. It changes
the visible module/part only and cannot edit records.

Edgar asks for tool approval before requesting navigation. Part Builder may
also show its existing unsaved-changes confirmation.

## Propose a build-step edit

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
