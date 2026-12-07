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

The client rejects non-loopback endpoints, ignores proxy settings, does not follow
redirects, and holds the bearer token only in memory. It does not choose
databases, generate SQL, or retain query results.
