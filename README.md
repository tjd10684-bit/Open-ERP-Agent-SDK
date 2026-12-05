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
Python client is in [`python/`](python/).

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
    build = parts["builds"][0]
    client.open_part(
        build_ref=build["build_ref"],
        part_number=build["part_number"],
        revision=build["revision"],
        customer=build["customer"],
    )
    saw = build["steps"][0]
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

`contacts.query` (Contact Registry permission) returns company and contact
emails and phone numbers, without addresses. `documents.show` (Quote Builder or
Invoicing permission) finds a saved quote or invoice PDF and selects it in the
operator's File Explorer, for example so they can attach it to an email; it
creates nothing:

```python
client.query_contacts("acme", kind="customer")
client.show_document("quote", "Q-1234", customer="Acme Corp")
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
