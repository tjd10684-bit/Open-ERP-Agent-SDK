# Open ERP Agent SDK

The Agent SDK defines and implements a small, local API for assistants that need
approved access to Open ERP records. Open ERP remains the authority for user
permission checks and data access; clients do not receive a database connection
or arbitrary SQL access.

The first capabilities are read-only job, Master Schedule and Part Builder
routing queries, plus Part Builder navigation and reviewed step-edit proposals,
adding PO lines to the weekly Material Planner plan, Contact Registry lookups,
and selecting a saved quote or invoice PDF in File Explorer.
Start with
[`PROTOCOL.md`](PROTOCOL.md) for the versioned HTTP contract. A dependency-free
Python client is in [`python/`](python/). The [wiki](wiki/Home.md) explains what
the SDK is for, what an agent does and how to attach a model.

## Python client

Python 3.10+; no third-party dependencies:

```powershell
python -m pip install -e .\python
```

In Open ERP, open **Master Schedule**, then choose **Database > Agent API...**.
Confirm the database shown is the intended training snapshot. Copy the local
endpoint and one-time code into a client:

```python
from open_erp_agent import AgentApiClient

client = AgentApiClient("http://127.0.0.1:49152")
session = client.pair("paste-the-one-time-code")
print(session["database_name"])
print(client.query_jobs(filters={"due": "overdue_or_this_week"}))
parts = client.part_operations("P-10")
if parts["builds"]:
    if "parts.open" in session["capabilities"] and len(parts["builds"]) == 1:
        build = parts["builds"][0]
        opened = client.open_part(
            build_ref=build["build_ref"],
            part_number=build["part_number"],
            revision=build["revision"],
            customer=build["customer"],
        )
        saw_steps = [
            step for step in build["steps"]
            if isinstance(step.get("op_type"), str) and step["op_type"].strip().casefold() == "saw"
        ]
        if opened.get("opened") and len(saw_steps) == 1 and "parts.edit_step" in session["capabilities"]:
            saw = saw_steps[0]
            client.propose_step_edit(
                build_ref=build["build_ref"],
                part_number=build["part_number"],
                revision=build["revision"],
                customer=build["customer"],
                position=saw["position"],
                current_op_type=saw["op_type"],
                current_description=saw["description"],
                changes={"description": "CUT TO 0.520 - 0.580"},
            )
client.disconnect()
```

`parts.operations` requires Part Builder permission. `parts.open` and
`parts.edit_step` are optional capabilities; check the paired session's
`capabilities` before calling them. Opening a part navigates the Open ERP window
through its existing Part Builder workflow and preserves its unsaved-changes
confirmation. A step edit opens Part Builder's own Edit Build Step dialog for the
person to review; the API never saves, so the person must click Save in Part
Builder to keep the change.

`blankets.query` (Master Schedule permission) reconciles saved blanket quantities
and itemized releases, including closed releases, using the same calculation as
Master Schedule. It returns invoiced quantities but no prices or amounts, and
does not independently verify customer paperwork or unsaved changes. Follow the
record and line pagination described in the protocol.

`contacts.query` (Contact Registry permission) returns company and contact
emails and phone numbers, without addresses. `documents.show` (Quote Builder or
Invoicing permission) finds a saved quote or invoice PDF and selects it in the
operator's File Explorer, for example so they can attach it to an email; it
creates nothing:

```python
client.query_contacts("acme", kind="customer")
client.show_document("quote", "Q-1234", customer="Acme Corp")
```

`documents.list` lists the files in a saved part, PO, job or customer's document
folder without creating it, and `documents.open` opens one listed file with the
computer's default program for its type. Only document types such as PDFs, Office
files, pictures, drawings and CNC programs open; get the operator's approval for
each file. Folders that belong to another record are named in
`other_record_folders` rather than listed:

```python
listing = client.list_documents("job", number="9002", line_number=1)
client.open_document("job", listing["files"][0]["path"], number="9002", line_number=1)
```

When `contacts.identities` is advertised, `query_contacts(..., identities_only=True)`
returns company names and codes without contact details. Only a unique exact
name or code resolves automatically; ask about partial, initial or similar
matches, and remember that historical records may use other names.

`modules.open` switches the Open ERP window to a module, as if the operator
picked it in the sidebar, so an assistant can show where an answer comes from.
It accepts a module id or sidebar label and changes nothing. Open ERP offers only
modules the signed-in employee can use, and never Employee Registry:

```python
client.open_module("material_planner")
```

`records.open` shows one saved PO, quote or invoice in its builder, or a customer
PO line in Job Builder (`kind="job"`). When the number matches more than one
order or line it is rejected with the choices; the builder still asks before
discarding unsaved work:

```python
client.open_record("po", "9001", release_number=2)
client.open_record("job", "9002", part_number="P-10", revision="B")
```

`records.timestamps` searches saved record creation, update and other event
times without prices or amounts, subject to each module's permission. Time
Tracker is scoped to the signed-in employee unless they are an administrator;
Employee Registry and inspection workbooks are not searched. Last-updated times
are not a complete edit history. Check the capability before using it:

```python
if "records.timestamps" in session["capabilities"]:
    recent = client.query_record_timestamps("quote", timestamp="created_at", last_days=5, limit=1)
    if recent["records"] and "records.open" in session["capabilities"]:
        quote = recent["records"][0]
        client.open_record("quote", quote["number"], customer=quote["customer"], record_ref=quote["record_ref"])
```

`parts.ordered_together` finds groups of a customer's parts that keep appearing
on the same PO (or, with `together="due_date"`, due the same day), and
`crystal_ball.show_parts` limits Crystal Ball's Projections to a list of parts so
the operator can compare their history and forecasts:

```python
groups = client.ordered_together(years=3, min_orders=3)["groups"]
client.show_crystal_ball_parts(
    [{"customer": g["customer"], **part} for g in groups[:3] for part in g["parts"]],
    label="parts ordered together",
)
```

`crystal_ball.parts` returns the numbers on those Projections rows (stock and
when it was counted, yearly quantities, average, pace and short), without
prices:

```python
client.crystal_ball_parts([{"part_number": "P-10", "customer": "Acme"}])
```

The code expires after 10 minutes and permits three attempts. Pairing is
single-client and one-time. The bearer token is held in client memory; Open ERP
expires it after 30 minutes without a request. Stop the API in Open ERP to
revoke it immediately. Starting the API does not verify that a database is a
training snapshot: the operator must confirm the displayed database path.

## Tests

```powershell
cd python
python -m pip install -e . pytest
python -m pytest tests
```

## License

MIT; see [`LICENSE`](LICENSE).
