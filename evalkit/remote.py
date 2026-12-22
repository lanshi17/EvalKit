"""Optional HTTP target adapter with retries, preflight, and idempotent requests."""

from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from typing import Any

from .core.contracts import Sample, SampleView
from .core.errors import EvalKitError, SchemaError
from .core.hashing import sha256_obj


class RemoteTargetError(EvalKitError):
    """Classified failure from a remote target request."""

    def __init__(
        self,
        message: str,
        *,
        category: str,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.status_code = status_code


class HttpTarget:
    """Standard ``Target.predict`` adapter for an HTTP JSON prediction service."""

    def __init__(
        self,
        base_url: str,
        *,
        health_url: str | None = None,
        timeout_s: float = 30.0,
        max_retries: int = 2,
        retry_backoff_s: float = 0.5,
        headers: Mapping[str, str] | None = None,
        fingerprint: str | None = None,
    ) -> None:
        if not isinstance(base_url, str) or not base_url.strip():
            raise SchemaError("HttpTarget base_url must be a non-empty string")
        if timeout_s <= 0:
            raise SchemaError("HttpTarget timeout_s must be positive")
        if max_retries < 0:
            raise SchemaError("HttpTarget max_retries must be non-negative")
        self.base_url = base_url.rstrip("/")
        self.health_url = health_url
        self.timeout_s = float(timeout_s)
        self.max_retries = int(max_retries)
        self.retry_backoff_s = float(retry_backoff_s)
        self._headers = {str(k): str(v) for k, v in (headers or {}).items()}
        self._fingerprint = (
            fingerprint
            if isinstance(fingerprint, str) and fingerprint
            else sha256_obj(
                {
                    "base_url": self.base_url,
                    "health_url": self.health_url,
                }
            )
        )

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    def _request(
        self,
        method: str,
        url: str,
        *,
        payload: Mapping[str, Any] | None = None,
        extra_headers: Mapping[str, str] | None = None,
    ) -> tuple[int, bytes]:
        data = (
            json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
            if payload is not None
            else None
        )
        headers = {
            "Accept": "application/json",
            **self._headers,
            **(dict(extra_headers) if extra_headers else {}),
        }
        if data is not None:
            headers.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
            return response.status, response.read()

    def preflight(self) -> dict[str, Any]:
        """Call the configured health endpoint; no-op when no health_url is set."""
        if self.health_url is None:
            return {"checked": False}
        try:
            status, body = self._request("GET", self.health_url)
        except urllib.error.HTTPError as exc:
            raise RemoteTargetError(
                f"Remote target preflight failed with HTTP {exc.code}",
                category="preflight",
                status_code=exc.code,
            ) from exc
        except (urllib.error.URLError, OSError, socket.timeout) as exc:
            raise RemoteTargetError(
                f"Remote target preflight failed: {exc}",
                category="preflight",
            ) from exc
        if not 200 <= status < 300:
            raise RemoteTargetError(
                f"Remote target preflight returned HTTP {status}",
                category="preflight",
                status_code=status,
            )
        return {"checked": True, "status": status, "body": body.decode("utf-8", "replace")}

    def _request_id(
        self,
        sample: SampleView,
        seed: int | None,
        sample_seed: int | None,
    ) -> str:
        return sha256_obj(
            {
                "base_url": self.base_url,
                "sample_id": sample.sample_id,
                "input": sample.input,
                "reference": sample.reference,
                "seed": seed,
                "sample_seed": sample_seed,
            }
        )

    def predict(
        self,
        sample: Sample | SampleView | Mapping[str, Any],
        *,
        seed: int | None = None,
        sample_seed: int | None = None,
    ) -> dict[str, Any]:
        view = (
            sample
            if isinstance(sample, SampleView)
            else SampleView(sample)
            if isinstance(sample, Sample)
            else SampleView(Sample.model_validate(dict(sample)))
        )
        payload = {
            "sample": view.model_dump(mode="json"),
            "seed": seed,
            "sample_seed": sample_seed,
        }
        request_id = self._request_id(view, seed, sample_seed)
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                status, body = self._request(
                    "POST",
                    self.base_url,
                    payload=payload,
                    extra_headers={"X-EvalKit-Request-Id": request_id},
                )
            except urllib.error.HTTPError as exc:
                if exc.code == 429 or exc.code >= 500:
                    last_error = exc
                    if attempt < self.max_retries:
                        self._sleep(attempt)
                        continue
                    raise RemoteTargetError(
                        f"Remote target returned HTTP {exc.code} after retries",
                        category="server" if exc.code >= 500 else "client",
                        status_code=exc.code,
                    ) from exc
                raise RemoteTargetError(
                    f"Remote target returned HTTP {exc.code}",
                    category="client",
                    status_code=exc.code,
                ) from exc
            except (urllib.error.URLError, OSError, socket.timeout) as exc:
                last_error = exc
                if attempt < self.max_retries:
                    self._sleep(attempt)
                    continue
                raise RemoteTargetError(
                    f"Remote target request failed after retries: {exc}",
                    category="timeout" if isinstance(exc, socket.timeout) else "network",
                ) from exc
            if not 200 <= status < 300:
                raise RemoteTargetError(
                    f"Remote target returned HTTP {status}",
                    category="server" if status >= 500 else "client",
                    status_code=status,
                )
            try:
                decoded = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RemoteTargetError(
                    f"Remote target returned invalid JSON: {exc}",
                    category="protocol",
                    status_code=status,
                ) from exc
            if not isinstance(decoded, Mapping):
                raise RemoteTargetError(
                    "Remote target response must be a JSON object",
                    category="protocol",
                    status_code=status,
                )
            result = dict(decoded)
            result.setdefault("usage", {})
            return result
        raise RemoteTargetError(
            f"Remote target request failed: {last_error}",
            category="network",
        )

    def _sleep(self, attempt: int) -> None:
        if self.retry_backoff_s > 0:
            time.sleep(self.retry_backoff_s * (2 ** attempt))


__all__ = ["HttpTarget", "RemoteTargetError"]
