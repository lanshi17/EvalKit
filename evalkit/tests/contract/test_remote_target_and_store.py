"""Contract tests for optional HttpTarget adapter and content-addressed store."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from evalkit import HttpTarget, RemoteTargetError
from evalkit.core import (
    ArtifactNotFoundError,
    ContentAddressedStore,
    DigestMismatchError,
    Sample,
    SchemaError,
    sha256_obj,
    target_consumes_seed,
)


class _Handler(BaseHTTPRequestHandler):
    server_version = "TestTarget/1.0"
    log_message = lambda self, *args: None  # noqa: E731

    def _reply(self, status: int, body: Any) -> None:
        payload = (
            body.encode("utf-8")
            if isinstance(body, str)
            else json.dumps(body).encode("utf-8")
        )
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._reply(200, {"status": "ok"})
        else:
            self._reply(404, {"error": "not found"})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        payload = json.loads(raw.decode("utf-8")) if raw else {}
        state = self.server.state
        state["requests"].append(
            {
                "path": self.path,
                "request_id": self.headers.get("X-EvalKit-Request-Id"),
                "payload": payload,
            }
        )
        if state.get("fail_first", 0) > 0:
            state["fail_first"] -= 1
            self._reply(503, {"error": "temporarily unavailable"})
            return
        if payload.get("sample", {}).get("sample_id") == "bad":
            self._reply(400, {"error": "bad sample"})
            return
        if state.get("invalid_json"):
            self._reply(200, "not-json")
            return
        if state.get("not_object"):
            self._reply(200, [1, 2, 3])
            return
        self._reply(
            200,
            {
                "answer": payload["sample"]["input"].get("question", ""),
                "seed": payload.get("seed"),
                "sample_seed": payload.get("sample_seed"),
                "usage": {"tokens": 2.0},
            },
        )


@pytest.fixture()
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    httpd.state = {"requests": [], "fail_first": 0}
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    try:
        yield httpd, f"http://{host}:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def test_http_target_preflight_predict_seed_and_idempotency(server) -> None:
    httpd, base_url = server
    target = HttpTarget(
        f"{base_url}/predict",
        health_url=f"{base_url}/health",
        max_retries=0,
        timeout_s=5.0,
    )
    assert target_consumes_seed(target) is True
    assert target.fingerprint == sha256_obj(
        {"base_url": f"{base_url}/predict", "health_url": f"{base_url}/health"}
    )
    assert "health_url" in target.fingerprint or target.fingerprint.startswith("sha256:")

    preflight = target.preflight()
    assert preflight["checked"] is True
    assert '"ok"' in preflight["body"]

    sample = Sample(
        sample_id="s1",
        input={"question": "hello"},
        reference={"answer": "a"},
    )
    result = target.predict(sample, seed=7, sample_seed=11)
    assert result["answer"] == "hello"
    assert result["seed"] == 7
    assert result["sample_seed"] == 11
    assert result["usage"] == {"tokens": 2.0}
    request = httpd.state["requests"][-1]
    assert request["path"] == "/predict"
    assert request["request_id"].startswith("sha256:")
    again = target.predict(
        {"sample_id": "s1", "input": {"question": "hello"}, "reference": {"answer": "a"}},
        seed=7,
        sample_seed=11,
    )
    assert again["answer"] == "hello"
    assert httpd.state["requests"][-1]["request_id"] == request["request_id"]

    no_health = HttpTarget(f"{base_url}/predict", max_retries=0)
    assert no_health.preflight() == {"checked": False}
    callable_target = HttpTarget(
        f"{base_url}/predict",
        health_url=f"{base_url}/missing",
        max_retries=0,
    )
    with pytest.raises(RemoteTargetError) as preflight_error:
        callable_target.preflight()
    assert preflight_error.value.category == "preflight"
    assert preflight_error.value.status_code == 404


def test_http_target_retries_and_failure_classification(server) -> None:
    httpd, base_url = server
    target = HttpTarget(
        f"{base_url}/predict",
        max_retries=2,
        retry_backoff_s=0.01,
        timeout_s=5.0,
    )
    sample = Sample(sample_id="s1", input={"question": "retry"})
    httpd.state["fail_first"] = 2
    result = target.predict(sample)
    assert result["answer"] == "retry"
    assert len(httpd.state["requests"]) == 3

    httpd.state["requests"].clear()
    httpd.state["fail_first"] = 3
    with pytest.raises(RemoteTargetError) as server_error:
        target.predict(sample)
    assert server_error.value.category == "server"
    assert server_error.value.status_code == 503
    assert len(httpd.state["requests"]) == 3

    httpd.state["requests"].clear()
    httpd.state["fail_first"] = 0
    with pytest.raises(RemoteTargetError) as client_error:
        target.predict(Sample(sample_id="bad", input={}))
    assert client_error.value.category == "client"
    assert client_error.value.status_code == 400
    assert len(httpd.state["requests"]) == 1

    httpd.state["invalid_json"] = True
    with pytest.raises(RemoteTargetError) as protocol_error:
        target.predict(sample)
    assert protocol_error.value.category == "protocol"
    httpd.state["invalid_json"] = False

    httpd.state["not_object"] = True
    with pytest.raises(RemoteTargetError) as object_error:
        target.predict(sample)
    assert object_error.value.category == "protocol"
    httpd.state["not_object"] = False

    with pytest.raises(SchemaError):
        HttpTarget("")
    with pytest.raises(SchemaError):
        HttpTarget(base_url, timeout_s=0)
    with pytest.raises(SchemaError):
        HttpTarget(base_url, max_retries=-1)

    unreachable = HttpTarget("http://127.0.0.1:9/predict", max_retries=0, timeout_s=0.2)
    with pytest.raises(RemoteTargetError) as network_error:
        unreachable.predict(sample)
    assert network_error.value.category in ("network", "timeout")


def test_content_addressed_store_roundtrip_snapshot_and_tamper(tmp_path: Path) -> None:
    store = ContentAddressedStore(tmp_path / "store")
    data = b'{"rows": 2}'
    digest = store.put_bytes(data)
    assert digest.startswith("sha256:")
    assert store.exists(digest)
    assert store.put_bytes(data) == digest
    assert store.read_bytes(digest) == data
    object_path = store.verify(digest)
    assert object_path.is_file()

    source = tmp_path / "source.json"
    source.write_bytes(b"file-content")
    file_digest = store.put_file(source)
    assert store.read_bytes(file_digest) == b"file-content"

    exported = store.export(file_digest, tmp_path / "exported.json")
    assert exported.read_bytes() == b"file-content"

    snapshot = store.snapshot()
    assert {entry["digest"] for entry in snapshot["entries"]} == {digest, file_digest}
    pinned = store.pin(tmp_path / "store-manifest.json")
    assert store.verify_pinned(pinned)["digest"] == snapshot["digest"]

    object_path.write_bytes(b"tampered")
    with pytest.raises(DigestMismatchError):
        store.verify(digest)
    with pytest.raises(DigestMismatchError):
        store.verify_pinned(pinned)

    missing = "sha256:" + "0" * 64
    with pytest.raises(ArtifactNotFoundError):
        store.read_bytes(missing)
    with pytest.raises(DigestMismatchError):
        store.object_path("not-a-digest")
    with pytest.raises(SchemaError):
        store.put_file(tmp_path / "missing.json")
    with pytest.raises(SchemaError):
        store.verify_pinned(tmp_path / "missing-pin.json")
    with pytest.raises(SchemaError):
        store.put_bytes("text")  # type: ignore[arg-type]

    store.clear()
    assert not store.exists(file_digest)
