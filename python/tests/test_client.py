import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

import pytest

from open_erp_agent import AgentApiClient, AgentApiError


class FakeApi:
    def __init__(self):
        self.requests = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                owner.requests.append((self.path, payload, self.headers.get("Authorization")))
                if self.path == "/v1/pair":
                    response = {
                        "api_version": "1",
                        "access_token": "secret-token",
                        "database_name": "training.sqlite3",
                        "capabilities": ["jobs.query"],
                        "session_idle_minutes": 30,
                    }
                elif self.path in ("/v1/jobs/query", "/v1/parts/operations", "/v1/parts/open", "/v1/parts/edit-step", "/v1/material-plans/add-lines", "/v1/contacts/query", "/v1/documents/show", "/v1/modules/open", "/v1/records/open", "/v1/parts/ordered-together", "/v1/crystal-ball/show-parts", "/v1/crystal-ball/parts") and self.headers.get("Authorization") == "Bearer secret-token":
                    response = {"records": [], "total": 0, "truncated": False}
                elif self.path == "/v1/disconnect":
                    response = {"disconnected": True}
                else:
                    self.send_error(401)
                    return
                body = json.dumps(response).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


def test_python_client_pairs_queries_and_disconnects():
    api = FakeApi()
    try:
        client = AgentApiClient(api.endpoint)
        session = client.pair("one-time-code")
        assert session["database_name"] == "training.sqlite3"
        assert "access_token" not in session
        assert client.query_jobs(filters={"due": "overdue"}) == {
            "records": [], "total": 0, "truncated": False,
        }
        client.part_operations("P-10", revision="")
        client.open_part(build_ref="build-1", part_number="P-10", revision="B", customer="Acme")
        client.propose_step_edit(
            build_ref="build-1", part_number="P-10", revision="B", customer="Acme", position=1,
            current_op_type="Saw", current_description="Cut", changes={"description": "Cut short"},
        )
        client.add_material_plan_lines(
            [{"po_number": "9002", "part_number": "P-10", "revision": "B"}], material="6061 1.0 RD",
        )
        client.query_contacts("acme", kind="customer")
        client.show_document("quote", "Q-7", customer="Acme")
        client.open_module("material_planner")
        client.open_record("job", "9002", line_number=2)
        client.ordered_together(years=3, min_orders=4)
        client.show_crystal_ball_parts([{"customer": "Acme", "part_number": "P-10", "revision": "B"}], label="pairs")
        client.crystal_ball_parts([{"part_number": "P-10"}], year=2026)
        client.disconnect()
        assert [item[0] for item in api.requests] == [
            "/v1/pair", "/v1/jobs/query", "/v1/parts/operations", "/v1/parts/open", "/v1/parts/edit-step",
            "/v1/material-plans/add-lines", "/v1/contacts/query", "/v1/documents/show", "/v1/modules/open",
            "/v1/records/open", "/v1/parts/ordered-together", "/v1/crystal-ball/show-parts", "/v1/crystal-ball/parts",
            "/v1/disconnect",
        ]
        assert api.requests[2][1] == {"part_number": "P-10", "revision": ""}
        assert api.requests[3][1]["build_ref"] == "build-1"
        assert api.requests[4][1]["current"] == {"op_type": "Saw", "description": "Cut"}
        assert api.requests[5][1] == {
            "lines": [{"po_number": "9002", "part_number": "P-10", "revision": "B"}], "material": "6061 1.0 RD",
        }
        assert api.requests[6][1] == {"name": "acme", "kind": "customer"}
        assert api.requests[7][1] == {"kind": "quote", "number": "Q-7", "customer": "Acme"}
        assert api.requests[8][1] == {"module": "material_planner"}
        assert api.requests[9][1] == {"kind": "job", "number": "9002", "line_number": 2}
        assert api.requests[10][1] == {"years": 3, "min_orders": 4}
        assert api.requests[11][1]["label"] == "pairs"
        assert api.requests[12][1] == {"parts": [{"part_number": "P-10"}], "year": 2026}
    finally:
        api.close()


@pytest.mark.parametrize("endpoint", [
    "https://127.0.0.1:49152",
    "http://localhost:49152",
    "http://192.168.1.10:49152",
    "http://127.0.0.1:49152/path",
    "http://user@127.0.0.1:49152",
])
def test_client_refuses_non_loopback_or_ambiguous_endpoints(endpoint):
    with pytest.raises(ValueError):
        AgentApiClient(endpoint)


def test_client_requires_pairing_and_clears_token_after_disconnect():
    api = FakeApi()
    try:
        client = AgentApiClient(api.endpoint)
        with pytest.raises(AgentApiError, match="Pair with Open ERP"):
            client.query_jobs()
        client.pair("code")
        client.disconnect()
        with pytest.raises(AgentApiError, match="Pair with Open ERP"):
            client.query_jobs()
    finally:
        api.close()
