# `open_erp_agent`

Dependency-free Python client for the version 1 Open ERP Agent API. See the
repository's [`PROTOCOL.md`](https://github.com/tjd10684-bit/Open-ERP-Agent-SDK/blob/main/PROTOCOL.md)
for the full contract and security boundary.

```python
from open_erp_agent import AgentApiClient

client = AgentApiClient("http://127.0.0.1:49152")
session = client.pair("one-time-code")
jobs = client.query_jobs(filters={"due": "overdue_or_this_week"})
client.disconnect()
```

Check for `blankets.query` in the pairing capabilities before querying blankets.
Use `next_line_offset` and `next_record_offset` to retrieve all itemized pages;
see the protocol for their scope and limitations.

For customer identification, check for `contacts.identities`, then use
`client.query_contacts("ACM", kind="customer", include_inactive=True,
identities_only=True)`. It returns company names and codes without contact
details. Only a `resolved` exact name or code should be used automatically;
ask the user about partial, initial or similar matches. Saved records may use different
historical customer names.

The client rejects non-loopback endpoints, ignores proxy settings, does not follow
redirects, and holds the bearer token only in memory. It does not choose
databases, generate SQL, or retain query results.
