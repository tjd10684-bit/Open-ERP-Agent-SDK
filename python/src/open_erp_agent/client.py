"""Small standard-library client for the Open ERP Agent API v1."""

from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

API_VERSION = "1"
MAX_BODY_BYTES = 16 * 1024
MAX_RESPONSE_BYTES = 1024 * 1024

_CRYSTAL_BALL_PART_FIELDS = frozenset({
    "customer", "part_number", "revision", "treatment", "stock", "stock_checked", "quantities",
    "average", "pace", "delta", "short", "last_order_date", "typical_order_quantity",
    "typical_interval_days", "next_expected_date",
})


def _document_folder(kind: str, **identity) -> dict:
    return {"kind": kind, **{key: value for key, value in identity.items() if value is not None}}


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, msg, headers, fp)


class AgentApiError(RuntimeError):
    """A connection or API error, with the HTTP status and API code when available."""

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


class AgentApiClient:
    def __init__(self, endpoint: str, *, timeout: float = 5.0):
        parsed = urlsplit(endpoint)
        if (
            parsed.scheme != "http"
            or parsed.hostname != "127.0.0.1"
            or parsed.port is None
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Endpoint must be the local http://127.0.0.1:<port> URL shown by Open ERP.")
        if timeout <= 0:
            raise ValueError("timeout must be positive.")
        self.endpoint = f"http://127.0.0.1:{parsed.port}"
        self.timeout = timeout
        self._opener = build_opener(ProxyHandler({}), _NoRedirectHandler())
        self._token: str | None = None

    def pair(self, code: str) -> dict:
        if not isinstance(code, str) or not code:
            raise ValueError("A one-time pairing code is required.")
        result = self._post("/v1/pair", {"code": code})
        if (
            not isinstance(result, dict)
            or result.get("api_version") != API_VERSION
            or not isinstance(result.get("access_token"), str)
            or not isinstance(result.get("capabilities"), list)
            or "jobs.query" not in result["capabilities"]
        ):
            raise AgentApiError("Open ERP returned an unsupported pairing response.")
        self._token = result["access_token"]
        return {key: value for key, value in result.items() if key != "access_token"}

    def query_jobs(self, *, filters: dict | None = None, group_by: str | None = None) -> dict:
        payload: dict = {"filters": {} if filters is None else filters}
        if group_by is not None:
            payload["group_by"] = group_by
        return self._post("/v1/jobs/query", payload, authenticated=True)

    def query_blankets(
        self, po_number: str, *, customer: str | None = None,
        record_offset: int | None = None, line_offset: int | None = None,
    ) -> dict:
        """Read a blanket's saved quantities and itemized releases from Master Schedule."""
        payload = {"po_number": po_number}
        for key, value in (("customer", customer), ("record_offset", record_offset), ("line_offset", line_offset)):
            if value is not None:
                payload[key] = value
        return self._post("/v1/blankets/query", payload, authenticated=True)

    def query_order_materials(
        self, number: str, *, customer: str | None = None,
        release_number: int | None = None, offset: int | None = None,
    ) -> dict:
        """Read a saved PO's lines and current recorded Part Builder materials."""
        payload = {"number": number}
        for key, value in (("customer", customer), ("release_number", release_number), ("offset", offset)):
            if value is not None:
                payload[key] = value
        return self._post("/v1/orders/materials", payload, authenticated=True)

    def query_record_timestamps(
        self,
        kind: str,
        *,
        timestamp: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        last_days: int | None = None,
        order: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
        number: str | None = None,
        customer: str | None = None,
        part_number: str | None = None,
        revision: str | None = None,
        name: str | None = None,
        employee: str | None = None,
    ) -> dict:
        """Search permitted saved record timestamps; see the protocol for kinds and per-kind filters."""
        payload: dict = {"kind": kind}
        for key, value in (
            ("timestamp", timestamp), ("date_from", date_from), ("date_to", date_to), ("last_days", last_days),
            ("order", order), ("limit", limit), ("offset", offset), ("number", number), ("customer", customer),
            ("part_number", part_number), ("revision", revision), ("name", name), ("employee", employee),
        ):
            if value is not None:
                payload[key] = value
        return self._post("/v1/records/timestamps", payload, authenticated=True)

    def part_operations(self, part_number: str, *, revision: str | None = None, customer: str | None = None) -> dict:
        payload: dict = {"part_number": part_number}
        if revision is not None:
            payload["revision"] = revision
        if customer is not None:
            payload["customer"] = customer
        return self._post("/v1/parts/operations", payload, authenticated=True)

    def open_part(
        self, *, build_ref: str, part_number: str, revision: str, customer: str,
    ) -> dict:
        """Show a build from part operations, or a part timestamp result's ``record_ref``."""
        return self._post(
            "/v1/parts/open",
            {
                "build_ref": build_ref,
                "part_number": part_number,
                "revision": revision,
                "customer": customer,
            },
            authenticated=True,
            timeout=130.0,
        )

    def propose_step_edit(
        self, *, build_ref: str, part_number: str, revision: str, customer: str,
        position: int, current_op_type: str, current_description: str, changes: dict,
        timeout: float = 610.0,
    ) -> dict:
        """Show a step edit in Part Builder for review; the person must still click Save there."""
        return self._post(
            "/v1/parts/edit-step",
            {
                "build_ref": build_ref,
                "part_number": part_number,
                "revision": revision,
                "customer": customer,
                "position": position,
                "current": {"op_type": current_op_type, "description": current_description},
                "changes": changes,
            },
            authenticated=True,
            timeout=timeout,
        )

    def add_material_plan_lines(
        self, lines: list[dict], *, material: str | None = None, notes: str | None = None,
    ) -> dict:
        """Save open PO lines into this week's Material Planner plan; get the person's approval first.

        Each line needs ``po_number``, ``part_number`` and ``revision``, and may add
        ``release_number`` or ``line_number`` to pick one of several matching lines.
        """
        payload: dict = {"lines": lines}
        if material is not None:
            payload["material"] = material
        if notes is not None:
            payload["notes"] = notes
        return self._post("/v1/material-plans/add-lines", payload, authenticated=True, timeout=130.0)

    def query_contacts(
        self, name: str, *, kind: str | None = None,
        include_inactive: bool = False, identities_only: bool = False,
    ) -> dict:
        """Find contacts, or company names and codes only when ``identities_only`` is true.

        Check the ``contacts.identities`` pairing capability before requesting identity-only results.
        """
        if not isinstance(identities_only, bool):
            raise ValueError("identities_only must be a boolean.")
        payload: dict = {"name": name}
        if kind is not None:
            payload["kind"] = kind
        if include_inactive:
            payload["include_inactive"] = True
        if identities_only:
            payload["identities_only"] = True
        return self._post("/v1/contacts/query", payload, authenticated=True)

    def show_document(self, kind: str, number: str, *, customer: str | None = None) -> dict:
        """Select a saved quote's or invoice's generated PDF in File Explorer (``kind`` is quote or invoice)."""
        payload = {"kind": kind, "number": number}
        if customer is not None:
            payload["customer"] = customer
        return self._post("/v1/documents/show", payload, authenticated=True, timeout=130.0)

    def open_module(self, module: str) -> dict:
        """Switch the Open ERP window to a module (id such as ``material_planner``, or its sidebar label)."""
        return self._post("/v1/modules/open", {"module": module}, authenticated=True, timeout=130.0)

    def open_record(
        self,
        kind: str,
        number: str,
        *,
        customer: str | None = None,
        release_number: int | None = None,
        line_number: int | None = None,
        part_number: str | None = None,
        revision: str | None = None,
        record_ref: str | None = None,
    ) -> dict:
        """Show a saved record; ``record_ref`` selects an exact po, quote or invoice from a timestamp search."""
        payload = {"kind": kind, "number": number}
        for key, value in (("customer", customer), ("release_number", release_number), ("line_number", line_number),
                           ("part_number", part_number), ("revision", revision), ("record_ref", record_ref)):
            if value is not None:
                payload[key] = value
        return self._post("/v1/records/open", payload, authenticated=True, timeout=130.0)

    def list_documents(
        self,
        kind: str,
        *,
        number: str | None = None,
        customer: str | None = None,
        release_number: int | None = None,
        line_number: int | None = None,
        part_number: str | None = None,
        revision: str | None = None,
        record_ref: str | None = None,
        job_ref: str | None = None,
        build_ref: str | None = None,
        subfolder: str | None = None,
    ) -> dict:
        """List the files in a saved part, po, job or customer's document folder; creates nothing.

        A part needs ``build_ref``, ``part_number``, ``revision`` and ``customer`` from part operations;
        a po or job is named as for ``open_record`` (a job may give ``job_ref`` instead of a line);
        a customer gives only ``customer``.
        """
        payload = _document_folder(
            kind, number=number, customer=customer, release_number=release_number, line_number=line_number,
            part_number=part_number, revision=revision, record_ref=record_ref, job_ref=job_ref, build_ref=build_ref,
        )
        if subfolder is not None:
            payload["subfolder"] = subfolder
        return self._post("/v1/documents/list", payload, authenticated=True, timeout=130.0)

    def open_document(
        self,
        kind: str,
        path: str,
        *,
        number: str | None = None,
        customer: str | None = None,
        release_number: int | None = None,
        line_number: int | None = None,
        part_number: str | None = None,
        revision: str | None = None,
        record_ref: str | None = None,
        job_ref: str | None = None,
        build_ref: str | None = None,
    ) -> dict:
        """Open one file from ``list_documents`` with the computer's default program; get approval first.

        ``path`` is the file's ``path`` exactly as listed, and the record is named as for ``list_documents``.
        """
        payload = _document_folder(
            kind, number=number, customer=customer, release_number=release_number, line_number=line_number,
            part_number=part_number, revision=revision, record_ref=record_ref, job_ref=job_ref, build_ref=build_ref,
        )
        payload["path"] = path
        return self._post("/v1/documents/open", payload, authenticated=True, timeout=130.0)

    def ordered_together(self, **options) -> dict:
        """Groups of a customer's parts repeatedly on the same PO (options: years, min_orders, together,
        pairs_only, customer, part_number, limit)."""
        return self._post("/v1/parts/ordered-together", options, authenticated=True)

    def show_crystal_ball_parts(self, parts: list[dict], *, label: str | None = None) -> dict:
        """Limit Crystal Ball's Projections to parts given as ``{customer, part_number, revision}``."""
        payload: dict = {"parts": parts}
        if label is not None:
            payload["label"] = label
        return self._post("/v1/crystal-ball/show-parts", payload, authenticated=True, timeout=130.0)

    def crystal_ball_parts(self, parts: list[dict], *, year: int | None = None) -> dict:
        """Crystal Ball's Projections numbers (stock, yearly quantities, average, pace, short) for parts given
        as ``{part_number[, revision][, customer]}``. Revenue and prices are not returned."""
        payload: dict = {"parts": parts}
        if year is not None:
            payload["year"] = year
        result = self._post("/v1/crystal-ball/parts", payload, authenticated=True)
        result_parts = result.get("parts")
        if not isinstance(result_parts, list) or not all(isinstance(part, dict) for part in result_parts):
            raise AgentApiError("Open ERP returned an invalid Crystal Ball parts response.")
        return {
            **result,
            "parts": [
                {key: value for key, value in part.items() if key in _CRYSTAL_BALL_PART_FIELDS}
                for part in result_parts
            ],
        }

    def disconnect(self) -> None:
        if self._token is None:
            return
        try:
            self._post("/v1/disconnect", {}, authenticated=True)
        finally:
            self._token = None

    def _post(
        self, route: str, payload: dict, *, authenticated: bool = False, timeout: float | None = None,
    ) -> dict:
        body = json.dumps(payload, ensure_ascii=True, allow_nan=False).encode("utf-8")
        if len(body) > MAX_BODY_BYTES:
            raise ValueError("Request body exceeds the Open ERP Agent API limit.")
        headers = {"Content-Type": "application/json"}
        if authenticated:
            if self._token is None:
                raise AgentApiError("Pair with Open ERP before making this request.")
            headers["Authorization"] = f"Bearer {self._token}"
        request = Request(f"{self.endpoint}{route}", data=body, headers=headers, method="POST")
        try:
            with self._opener.open(request, timeout=timeout or self.timeout) as response:
                raw_response = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw_response) > MAX_RESPONSE_BYTES:
                raise AgentApiError("Open ERP returned a response that was too large.")
            result = json.loads(raw_response.decode("utf-8"))
        except HTTPError as error:
            try:
                details = json.loads(error.read(MAX_RESPONSE_BYTES + 1).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                details = {}
            entry = details.get("error", {}) if isinstance(details, dict) else {}
            if not isinstance(entry, dict):
                entry = {}
            if error.code == 401:
                self._token = None
            raise AgentApiError(
                entry.get("message", f"Open ERP Agent API returned HTTP {error.code}."),
                status=error.code,
                code=entry.get("code"),
            ) from error
        except (URLError, TimeoutError, OSError) as error:
            raise AgentApiError(f"Could not reach the Open ERP Agent API: {error}") from error
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise AgentApiError("Open ERP returned an invalid JSON response.") from error
        if not isinstance(result, dict):
            raise AgentApiError("Open ERP returned a response that was not a JSON object.")
        return result
