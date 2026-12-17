# Open ERP Agent SDK wiki

## What we're doing

Open ERP runs the shop: jobs, POs, quotes, Part Builder routings, the Material
Planner, Crystal Ball and more. We want an AI assistant to help people use it.
It should answer questions like "which jobs are overdue?" or "what's the cut
size for P-10?", show where those answers are in Open ERP, and prepare changes
for a person to review.

The assistant gets no database connection, no SQL and no file access. A running
Open ERP window hosts a small local **Agent API** with a fixed list of named
capabilities. The assistant asks for one capability at a time, and Open ERP checks
the signed-in employee's permissions before it answers.

This repository is the contract and client for that API:

| Piece | What it is |
| --- | --- |
| [`PROTOCOL.md`](../PROTOCOL.md) | The versioned HTTP contract (v1): pairing, every route, errors and the trust boundary. |
| [`python/`](../python/) | `open_erp_agent`, a dependency-free Python client. Each API route is one `AgentApiClient` method. |

The SDK does **not** include a language model, a chat window or a prompt. Those
belong to the *agent* that uses the SDK. Our reference agent is **Edgar**, a
separate project at [tjd10684-bit/Agent-Edgar](https://github.com/tjd10684-bit/Agent-Edgar).

```mermaid
flowchart LR
    P[Person] -- asks --> A["Agent<br/>(model + instructions + tools)"]
    A -- "SDK call<br/>(after approval)" --> API["Open ERP Agent API<br/>127.0.0.1 only"]
    API -- "checks permissions,<br/>reads or shows" --> ERP[(Open ERP window<br/>+ its database)]
    API -- JSON --> A
    A -- answers --> P
```

## Pages

- [What an Agent Does](What-an-Agent-Does.md): the parts of an agent, the tool
  loop, and what an agent can and can't do with Open ERP.
- [Attaching a Model](Attaching-a-Model.md): how to connect a language model to the
  SDK, with a complete example that works with Ollama, LM Studio or OpenAI.

## Ground rules

- **Open ERP stays in charge.** Every call is checked against the signed-in
  employee's module permissions. The agent can't choose a database or run SQL.
- **Named capabilities only.** After pairing, the session lists its
  `capabilities`; an agent should offer only those. Older Open ERP versions may
  offer only `jobs.query`.
- **Local and short-lived.** The API listens on `127.0.0.1` only. Pairing uses a
  one-time code that expires after 10 minutes and allows three attempts for one
  client. The bearer token stays in client memory and expires after 30 minutes
  idle. Stopping the API in Open ERP revokes it.
- **People approve.** Navigation reuses Open ERP's own prompts, and a step edit is
  only a proposal until the person clicks **Save**. Only
  `material_plans.add_lines` saves data, so an agent must show the exact lines and
  get approval first.
- **Training snapshots only.** Don't enable the API against a live database. Open
  ERP doesn't verify that the database is a snapshot.
- **Results go to the model.** Whatever the agent reads is sent to its model
  provider, so review that provider's data policy.

## Capabilities at a glance

| Capability | Python method | What it does | Changes data? |
| --- | --- | --- | --- |
| `jobs.query` | `query_jobs` | Jobs on open customer-order lines, or status counts | No |
| `records.timestamps` | `query_record_timestamps` | When records were created, updated and so on | No |
| `parts.operations` | `part_operations` | Part Builder steps and bar/plate stock sizing | No |
| `contacts.query` | `query_contacts` | Contact Registry emails and phone numbers | No |
| `contacts.identities` | `query_contacts(..., identities_only=True)` | Company names and codes only, to check a customer name | No |
| `blankets.query` | `query_blankets` | Blanket, release and invoiced quantities for a blanket PO | No |
| `parts.ordered_together` | `ordered_together` | Parts a customer keeps ordering together | No |
| `crystal_ball.parts` | `crystal_ball_parts` | Crystal Ball stock, yearly quantities, pace, short | No |
| `modules.open` | `open_module` | Switches Open ERP to a module | No |
| `records.open` | `open_record` | Shows a PO, quote, invoice or PO line | No |
| `parts.open` | `open_part` | Shows a build in Part Builder | No |
| `crystal_ball.show_parts` | `show_crystal_ball_parts` | Filters Crystal Ball's Projections to some parts | No |
| `documents.show` | `show_document` | Selects a saved quote or invoice PDF in File Explorer | No |
| `documents.list` | `list_documents` | Lists the files in a part, PO, job or customer folder | No |
| `documents.open` | `open_document` | Opens one listed file in its default program | No |
| `parts.edit_step` | `propose_step_edit` | Fills in Part Builder's Edit Build Step dialog for review | Only if the person clicks **Save** |
| `material_plans.add_lines` | `add_material_plan_lines` | Adds PO lines to this week's material plan | **Yes, saves directly** |

Prices, costs, pay and free-text notes are left out of results. See
[`PROTOCOL.md`](../PROTOCOL.md) for each route's filters, limits and permissions.

## Quick start

```powershell
python -m pip install -e .\python
```

In Open ERP, open **Master Schedule**, choose **Database > Agent API...**, confirm
the database is the training snapshot, and copy the endpoint and one-time code:

```python
from open_erp_agent import AgentApiClient

client = AgentApiClient("http://127.0.0.1:49152")
session = client.pair("paste-the-one-time-code")
print(session["database_name"], session["capabilities"])
print(client.query_jobs(filters={"due": "overdue"}))
client.disconnect()
```

To put a model in front of these calls, see [Attaching a Model](Attaching-a-Model.md).
