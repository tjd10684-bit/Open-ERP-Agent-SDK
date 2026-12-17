import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

import pytest

from open_erp_agent import AgentApiClient, AgentApiError


class FakeApi:
    def __init__(self):
        self.requests = []
        self.redirect_target = None
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                owner.requests.append((self.path, payload, self.headers.get("Authorization")))
                if owner.redirect_target and self.path == "/v1/jobs/query":
                    self.send_response(302)
                    self.send_header("Location", owner.redirect_target)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if self.path == "/v1/pair":
                    response = {
                        "api_version": "1",
                        "access_token": "secret-token",
                        "database_name": "training.sqlite3",
                        "capabilities": ["jobs.query"],
                        "session_idle_minutes": 30,
                    }
                elif self.path == "/v1/crystal-ball/parts" and self.headers.get("Authorization") == "Bearer secret-token":
                    response = {
                        "parts": [{
                            "customer": "Acme", "part_number": "P-10", "revision": "B",
                            "stock": 9, "notes": "legacy free text", "unlisted_field": "unlisted",
                        }]
                    }
                elif self.path in ("/v1/jobs/query", "/v1/blankets/query", "/v1/orders/materials", "/v1/records/timestamps", "/v1/parts/operations", "/v1/parts/open", "/v1/parts/edit-step", "/v1/material-plans/add-lines", "/v1/contacts/query", "/v1/documents/show", "/v1/documents/list", "/v1/documents/open", "/v1/modules/open", "/v1/records/open", "/v1/parts/ordered-together", "/v1/crystal-ball/show-parts", "/v1/crystal-ball/parts") and self.headers.get("Authorization") == "Bearer secret-token":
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
        assert client.crystal_ball_parts([{"part_number": "P-10"}], year=2026)["parts"] == [{
            "customer": "Acme", "part_number": "P-10", "revision": "B", "stock": 9,
        }]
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


def test_timestamp_query_and_exact_record_open_forward_filters_and_authentication():
    api = FakeApi()
    try:
        client = AgentApiClient(api.endpoint)
        client.pair("code")
        client.query_record_timestamps(
            "quote", timestamp="created_at", last_days=5, order="oldest", limit=10, offset=0,
            customer="Acme", revision="",
        )
        client.open_record("quote", "Q-7", customer="Acme", record_ref="quote-1")
        client.open_record("quote", "", customer="Acme", record_ref="draft-1")
        assert api.requests[1] == (
            "/v1/records/timestamps",
            {
                "kind": "quote", "timestamp": "created_at", "last_days": 5, "order": "oldest",
                "limit": 10, "offset": 0, "customer": "Acme", "revision": "",
            },
            "Bearer secret-token",
        )
        assert api.requests[2] == (
            "/v1/records/open",
            {"kind": "quote", "number": "Q-7", "customer": "Acme", "record_ref": "quote-1"},
            "Bearer secret-token",
        )
        assert api.requests[3][1] == {
            "kind": "quote", "number": "", "customer": "Acme", "record_ref": "draft-1",
        }
    finally:
        api.close()


def test_document_folder_list_and_open_send_only_the_given_identity():
    api = FakeApi()
    try:
        client = AgentApiClient(api.endpoint)
        client.pair("code")
        client.list_documents("job", number="9001", job_ref="job-7", subfolder="")
        client.list_documents("customer", customer="ACM")
        client.open_document(
            "part", "DRAWINGS/P-10.pdf", build_ref="build-1", part_number="P-10", revision="B", customer="Acme",
        )
        assert api.requests[1:] == [
            ("/v1/documents/list", {"kind": "job", "number": "9001", "job_ref": "job-7", "subfolder": ""},
             "Bearer secret-token"),
            ("/v1/documents/list", {"kind": "customer", "customer": "ACM"}, "Bearer secret-token"),
            ("/v1/documents/open", {
                "kind": "part", "customer": "Acme", "part_number": "P-10", "revision": "B", "build_ref": "build-1",
                "path": "DRAWINGS/P-10.pdf",
            }, "Bearer secret-token"),
        ]
    finally:
        api.close()


def test_blanket_query_forwards_exact_filters_and_authentication():
    api = FakeApi()
    try:
        client = AgentApiClient(api.endpoint)
        client.pair("code")
        client.query_blankets("B-100", customer="Sampleton", record_offset=0, line_offset=500)
        assert api.requests[1] == (
            "/v1/blankets/query", {"po_number": "B-100", "customer": "Sampleton",
                                    "record_offset": 0, "line_offset": 500}, "Bearer secret-token",
        )
    finally:
        api.close()


def test_order_materials_forwards_exact_release_and_page_with_authentication():
    api = FakeApi()
    try:
        client = AgentApiClient(api.endpoint)
        client.pair("code")
        client.query_order_materials("P-100", customer="Sampleton", release_number=2, offset=0)
        assert api.requests[1] == (
            "/v1/orders/materials", {"number": "P-100", "customer": "Sampleton", "release_number": 2, "offset": 0},
            "Bearer secret-token",
        )
    finally:
        api.close()


def test_contact_identity_lookup_forwards_only_requested_fields():
    api = FakeApi()
    try:
        client = AgentApiClient(api.endpoint)
        client.pair("code")
        client.query_contacts("ACM", kind="customer", include_inactive=True, identities_only=True)
        assert api.requests[1] == (
            "/v1/contacts/query",
            {"name": "ACM", "kind": "customer", "include_inactive": True, "identities_only": True},
            "Bearer secret-token",
        )
        with pytest.raises(ValueError, match="identities_only must be a boolean"):
            client.query_contacts("ACM", identities_only="yes")
        assert len(api.requests) == 2
    finally:
        api.close()


def test_client_ignores_environment_proxies(monkeypatch):
    api = FakeApi()
    try:
        monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
        monkeypatch.setenv("https_proxy", "http://127.0.0.1:1")
        monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
        monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
        monkeypatch.setenv("no_proxy", "")
        monkeypatch.setenv("NO_PROXY", "")
        client = AgentApiClient(api.endpoint)
        client.pair("code")
        assert client.query_jobs()["total"] == 0
    finally:
        api.close()


def test_client_does_not_follow_authenticated_redirects():
    api = FakeApi()
    target_requests = []

    class TargetHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            target_requests.append((self.path, self.headers.get("Authorization")))
            self.send_response(200)
            self.end_headers()

        def do_POST(self):
            self.do_GET()

        def log_message(self, *_args):
            pass

    target = ThreadingHTTPServer(("127.0.0.1", 0), TargetHandler)
    target_thread = threading.Thread(target=target.serve_forever, daemon=True)
    target_thread.start()
    try:
        client = AgentApiClient(api.endpoint)
        client.pair("code")
        api.redirect_target = f"http://127.0.0.1:{target.server_port}/capture"
        with pytest.raises(AgentApiError) as error:
            client.query_jobs()
        assert error.value.status == 302
        assert target_requests == []
    finally:
        api.close()
        target.shutdown()
        target.server_close()
        target_thread.join(timeout=2)


def test_open_part_uses_navigation_timeout():
    api = FakeApi()
    try:
        client = AgentApiClient(api.endpoint)
        client.pair("code")
        timeouts = []
        opener = client._opener

        class RecordingOpener:
            def open(self, request, *, timeout):
                timeouts.append(timeout)
                return opener.open(request, timeout=timeout)

        client._opener = RecordingOpener()
        client.open_part(build_ref="build-1", part_number="P-10", revision="B", customer="Acme")
        assert timeouts == [130.0]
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
        with pytest.raises(AgentApiError, match="Pair with Open ERP"):
            client.query_record_timestamps("quote")
        client.pair("code")
        client.disconnect()
        with pytest.raises(AgentApiError, match="Pair with Open ERP"):
            client.query_jobs()
    finally:
        api.close()
