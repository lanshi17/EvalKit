"""Execution runners with fail-soft per-sample degradation and idempotent resume."""

from __future__ import annotations

import inspect
import math
import multiprocessing
import queue
import re
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from .contracts import ArtifactRef, ExecutionRecord, Sample, Status, sample_fingerprint
from .errors import DigestMismatchError, SchemaError
from .hashing import canonical_json, sha256_callable, sha256_obj
from .registry import (
    ComponentKind,
    ComponentRecord,
    ComponentRegistry,
    default_registry,
)

if TYPE_CHECKING:
    from .ledger import ExperimentLedger

RunnerName = Literal["local", "mp"]

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")
_SEED_CONTEXT: ContextVar[dict[str, int] | None] = ContextVar(
    "evalkit_seed_context",
    default=None,
)


class _SampleView(Mapping[str, Any]):
    """Read-only sample view supporting both attribute and mapping access."""

    def __init__(self, sample: Sample) -> None:
        self._sample = sample

    @property
    def sample_id(self) -> str:
        return self._sample.sample_id

    @property
    def input(self) -> dict[str, Any]:
        return self._sample.input

    @property
    def reference(self) -> dict[str, Any] | None:
        return self._sample.reference

    @property
    def metadata(self) -> dict[str, Any]:
        return self._sample.metadata

    def model_dump(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._sample.model_dump(*args, **kwargs)

    def __getitem__(self, key: str) -> Any:
        if key in ("sample_id", "input", "reference", "metadata"):
            return getattr(self, key)
        raise KeyError(key)

    def __iter__(self):
        return iter(("sample_id", "input", "reference", "metadata"))

    def __len__(self) -> int:
        return 4


def normalize_samples(
    raw_samples: Sequence[Sample | Mapping[str, Any]] | Mapping[str, Any],
) -> list[Sample]:
    if isinstance(raw_samples, Mapping):
        raw_samples = [raw_samples]
    samples: list[Sample] = []
    seen: set[str] = set()
    for item in raw_samples:
        if isinstance(item, Sample):
            sample = item
        elif isinstance(item, Mapping):
            if "sample_id" not in item or "input" not in item:
                raise SchemaError("Dataset items must provide sample_id and input")
            sample = Sample(
                sample_id=item["sample_id"],
                input=dict(item["input"]),
                reference=item.get("reference"),
                metadata=dict(item.get("metadata") or {}),
            )
        else:
            raise SchemaError(f"Unsupported sample item type: {type(item).__name__}")
        if sample.sample_id in seen:
            raise SchemaError(f"Duplicate sample_id in dataset: {sample.sample_id!r}")
        seen.add(sample.sample_id)
        samples.append(sample)
    return samples


def derive_sample_seed(seed: int, sample_id: str) -> int:
    """Derive a deterministic 32-bit per-sample seed from a run seed."""
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise SchemaError("seed must be an integer")
    digest = sha256_obj({"seed": seed, "sample_id": sample_id})
    return int(digest.split(":", 1)[1][:8], 16)


def _seed_parameter_support(func: Callable[..., Any]) -> tuple[bool, bool]:
    try:
        parameters = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False, False
    return ("seed" in parameters, "sample_seed" in parameters)


def current_seed_context() -> dict[str, int] | None:
    """Return the active ``{"seed", "sample_seed"}`` context for this execution."""
    value = _SEED_CONTEXT.get()
    return dict(value) if value is not None else None


def test_consumes_seed(test_fn: Callable[..., Any]) -> bool:
    """Return whether a callable explicitly declares a ``seed`` or ``sample_seed`` parameter."""
    wants_seed, wants_sample_seed = _seed_parameter_support(test_fn)
    return wants_seed or wants_sample_seed


def target_consumes_seed(target: Any) -> bool:
    """Return whether a target declares seed context via parameters or explicit protocol."""
    if getattr(target, "__evalkit_seed_consumed__", False):
        return True
    if callable(target) and test_consumes_seed(target):
        return True
    for attribute in ("run", "query", "extract"):
        method = getattr(target, attribute, None)
        if callable(method) and test_consumes_seed(method):
            return True
    return False


def call_with_seed(
    func: Callable[..., Any],
    *args: Any,
    seed: int | None = None,
    sample_seed: int | None = None,
) -> Any:
    """Call ``func`` with explicit seed arguments when its signature declares them."""
    if seed is None:
        return func(*args)
    try:
        parameters = list(inspect.signature(func).parameters.values())
    except (TypeError, ValueError):
        return func(*args)
    kwargs: dict[str, Any] = {}
    positional = list(args)
    positional_only = [
        parameter
        for parameter in parameters
        if parameter.kind == inspect.Parameter.POSITIONAL_ONLY
    ]
    if positional_only:
        remaining = positional_only[len(positional):]
        if remaining and not all(
            parameter.name in ("seed", "sample_seed") for parameter in remaining
        ):
            return func(*args)
        for parameter in remaining:
            positional.append(seed if parameter.name == "seed" else sample_seed)
    for parameter in parameters:
        if parameter.kind == inspect.Parameter.POSITIONAL_ONLY:
            continue
        if parameter.name == "seed":
            kwargs["seed"] = seed
        elif parameter.name == "sample_seed":
            kwargs["sample_seed"] = sample_seed
    if not kwargs and len(positional) == len(args):
        return func(*args)
    return func(*positional, **kwargs)


def _invoke_test(
    test_fn: Callable[..., Any],
    sample_view: _SampleView,
    target: Any,
    *,
    seed: int | None,
    sample_seed: int | None,
) -> Any:
    return call_with_seed(
        test_fn,
        sample_view,
        target,
        seed=seed,
        sample_seed=sample_seed,
    )


def resolve_component(
    component: Any,
    *,
    expected_kind: ComponentKind,
    registry: ComponentRegistry | None = None,
    strict_lock: bool = False,
) -> ComponentRecord:
    """Normalize a decorated callable, ComponentRecord, or ArtifactRef."""
    if isinstance(component, ComponentRecord):
        record = component
        if record.kind != expected_kind:
            raise SchemaError(
                f"Expected a {expected_kind} component, got {record.kind}"
            )
        config = record.metadata.get("config") if isinstance(record.metadata, Mapping) else None
        actual = sha256_callable(record.target, config=config)
        if actual != record.ref.digest:
            raise DigestMismatchError(
                f"Stored digest for {record.ref.artifact_id}@{record.ref.version} "
                f"does not match its target: expected {record.ref.digest}, got {actual}",
                expected=record.ref.digest,
                actual=actual,
            )
        return record

    if isinstance(component, ArtifactRef):
        active_registry = registry if registry is not None else default_registry
        return active_registry.resolve_ref(
            component,
            kind=expected_kind,
            strict_lock=strict_lock,
        )

    if callable(component):
        ref = getattr(component, "__evalkit_ref__", None)
        kind = getattr(component, "__evalkit_kind__", None)
        if not isinstance(ref, ArtifactRef):
            raise SchemaError(
                f"A {expected_kind} must be decorated with @{expected_kind} or resolve to a registry record"
            )
        if kind != expected_kind:
            raise SchemaError(
                f"Expected a {expected_kind} component, got {kind!r}"
            )
        metadata = getattr(component, "__evalkit_metadata__", None) or {}
        config = metadata.get("config") if isinstance(metadata, Mapping) else None
        actual = sha256_callable(component, config=config)
        if actual != ref.digest:
            raise DigestMismatchError(
                f"Component digest for {ref.artifact_id}@{ref.version} does not match "
                f"its callable: expected {ref.digest}, got {actual}",
                expected=ref.digest,
                actual=actual,
            )
        return ComponentRecord(
            kind=expected_kind,
            ref=ref,
            target=component,
            metadata=dict(metadata),
        )

    raise SchemaError(
        f"Unsupported {expected_kind} component type: {type(component).__name__}"
    )


def call_target_builder(
    builder: Callable[..., Any],
    config: Mapping[str, Any] | None = None,
) -> Any:
    """Invoke a target factory with optional ``config`` when accepted."""
    if not callable(builder):
        raise SchemaError(
            f"Target component must be a callable factory, got {type(builder).__name__}"
        )
    try:
        parameters = list(inspect.signature(builder).parameters.values())
    except (TypeError, ValueError):
        return builder()
    accepts_positional = any(
        parameter.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
        for parameter in parameters
    )
    if accepts_positional:
        return builder(config)
    accepts_config_kw = any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        or (
            parameter.kind == inspect.Parameter.KEYWORD_ONLY
            and parameter.name == "config"
        )
        for parameter in parameters
    )
    if accepts_config_kw:
        return builder(config=config)
    return builder()


def resolve_target(
    component: Any,
    *,
    registry: ComponentRegistry | None = None,
    strict_lock: bool = False,
    config: Mapping[str, Any] | None = None,
) -> tuple[Any, ComponentRecord]:
    """Resolve a locked target component and build its runtime target object."""
    record = resolve_component(
        component,
        expected_kind="target",
        registry=registry,
        strict_lock=strict_lock,
    )
    return call_target_builder(record.target, config), record


def _write_trace_jsonl(path: Path, trace: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    items = trace if isinstance(trace, (list, tuple)) else [trace]
    with path.open("w", encoding="utf-8") as handle:
        for item in items:
            handle.write(canonical_json(item))
            handle.write("\n")
    return str(path)


@dataclass
class _Outcome:
    status: Status = "ok"
    prediction: dict[str, Any] = field(default_factory=dict)
    trace_ref: str | None = None
    usage: dict[str, float] = field(default_factory=dict)
    latency_ms: float | None = None
    error: dict[str, Any] | None = None


def _error_payload(exc: BaseException) -> dict[str, Any]:
    return {"type": type(exc).__name__, "message": str(exc)}


def _timeout_outcome(timeout_s: float, elapsed_ms: float) -> _Outcome:
    return _Outcome(
        status="timeout",
        latency_ms=elapsed_ms,
        error={
            "type": "TimeoutError",
            "message": f"Execution exceeded timeout of {timeout_s} seconds",
        },
    )


def _consume_reserved_usage(prediction: dict[str, Any]) -> dict[str, float]:
    if "usage" not in prediction:
        return {}
    raw = prediction.pop("usage")
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise SchemaError("Test usage must be a mapping of names to non-negative numbers")
    usage: dict[str, float] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not key:
            raise SchemaError("Test usage keys must be non-empty strings")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SchemaError(f"Test usage value for {key!r} must be numeric")
        number = float(value)
        if not math.isfinite(number) or number < 0:
            raise SchemaError(f"Test usage value for {key!r} must be finite and non-negative")
        usage[key] = number
    return usage


def _execute_test(
    test_fn: Callable[..., Any],
    sample: Sample,
    target: Any,
    trace_path: Path | None,
    *,
    seed: int | None = None,
) -> _Outcome:
    started = time.perf_counter()
    latency_ms: float | None = None
    try:
        sample_seed = (
            derive_sample_seed(seed, sample.sample_id) if seed is not None else None
        )
        context_handle = _SEED_CONTEXT.set(
            {"seed": seed, "sample_seed": sample_seed}
            if seed is not None and sample_seed is not None
            else None
        )
        try:
            result = _invoke_test(
                test_fn,
                _SampleView(sample),
                target,
                seed=seed,
                sample_seed=sample_seed,
            )
        finally:
            _SEED_CONTEXT.reset(context_handle)
        latency_ms = (time.perf_counter() - started) * 1000.0
        if inspect.isawaitable(result):
            raise SchemaError("Async tests are not supported by the local runners")
        if not isinstance(result, dict):
            raise SchemaError("Test callable must return a prediction dict")
        prediction = dict(result)
        trace_ref: str | None = None
        if "trace" in prediction:
            trace_payload = prediction.pop("trace")
            if trace_path is None:
                raise SchemaError("Test returned a trace but no trace sink is configured")
            trace_ref = _write_trace_jsonl(trace_path, trace_payload)
        usage = _consume_reserved_usage(prediction)
        return _Outcome(
            status="ok",
            prediction=prediction,
            trace_ref=trace_ref,
            usage=usage,
            latency_ms=latency_ms,
        )
    except Exception as exc:  # noqa: BLE001 - per-sample degradation is the contract
        if latency_ms is None:
            latency_ms = (time.perf_counter() - started) * 1000.0
        return _Outcome(
            status="failed",
            latency_ms=latency_ms,
            error=_error_payload(exc),
        )


def _mp_worker(
    connection: Any,
    sample: Sample,
    test_fn: Callable[..., Any],
    target: Any,
    trace_path: Path | None,
    seed: int | None = None,
) -> None:
    try:
        outcome = _execute_test(test_fn, sample, target, trace_path, seed=seed)
        payload = {
            "status": outcome.status,
            "prediction": outcome.prediction,
            "trace_ref": outcome.trace_ref,
            "usage": outcome.usage,
            "latency_ms": outcome.latency_ms,
            "error": outcome.error,
        }
    except BaseException as exc:  # noqa: BLE001 - never leave the parent waiting
        payload = {
            "status": "failed",
            "prediction": {},
            "trace_ref": None,
            "usage": {},
            "latency_ms": None,
            "error": _error_payload(exc),
        }
    try:
        connection.send(payload)
    except Exception:  # noqa: BLE001 - parent treats a closed pipe as failure
        pass
    finally:
        connection.close()


class Runner(ABC):
    """Abstract execution runner contract."""

    runtime_name: RunnerName

    def __init__(
        self,
        concurrency: int = 1,
        *,
        timeout_s: float | None = None,
        timeout: float | None = None,
        trace_dir: str | Path | None = None,
        max_workers: int | None = None,
    ) -> None:
        if timeout is not None:
            if timeout_s is not None and timeout_s != timeout:
                raise SchemaError("timeout and timeout_s disagree")
            timeout_s = timeout
        if max_workers is not None:
            if not isinstance(max_workers, int) or isinstance(max_workers, bool) or max_workers < 1:
                raise SchemaError("max_workers must be a positive integer")
            if concurrency == 1:
                concurrency = max_workers
            elif concurrency != max_workers:
                raise SchemaError("concurrency and max_workers disagree")
        if not isinstance(concurrency, int) or isinstance(concurrency, bool) or concurrency < 1:
            raise SchemaError("concurrency must be a positive integer")
        if timeout_s is not None:
            if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or timeout_s <= 0:
                raise SchemaError("timeout_s must be a positive number or None")
            timeout_s = float(timeout_s)
        self.concurrency = concurrency
        self.max_workers = concurrency
        self.timeout_s = timeout_s
        self.trace_dir = Path(trace_dir) if trace_dir is not None else None
        self.last_seed_consumed = False

    @property
    def runtime_config_digest(self) -> str:
        return sha256_obj(
            {
                "runtime_name": self.runtime_name,
                "concurrency": self.concurrency,
                "timeout_s": self.timeout_s,
            }
        )

    def run(
        self,
        *,
        run_id: str,
        samples: Sequence[Sample | Mapping[str, Any]],
        test: Callable[..., Any] | ComponentRecord | ArtifactRef,
        target: Any = None,
        ledger: ExperimentLedger | None = None,
        timeout_s: float | None = None,
        timeout: float | None = None,
        strict_lock: bool = False,
        registry: ComponentRegistry | None = None,
        seed: int | None = None,
    ) -> list[ExecutionRecord]:
        if not isinstance(run_id, str) or not run_id:
            raise SchemaError("run_id must be a non-empty string")
        if seed is not None and (
            isinstance(seed, bool) or not isinstance(seed, int)
        ):
            raise SchemaError("seed must be an integer or None")
        test_record = resolve_component(
            test,
            expected_kind="test",
            registry=registry,
            strict_lock=strict_lock,
        )
        normalized_samples = normalize_samples(samples)
        if timeout is not None:
            if timeout_s is not None and timeout_s != timeout:
                raise SchemaError("timeout and timeout_s disagree")
            timeout_s = timeout
        effective_timeout = self.timeout_s if timeout_s is None else timeout_s
        if effective_timeout is not None:
            if (
                isinstance(effective_timeout, bool)
                or not isinstance(effective_timeout, (int, float))
                or effective_timeout <= 0
            ):
                raise SchemaError("timeout_s must be a positive number or None")
            effective_timeout = float(effective_timeout)

        fingerprints = [
            sample_fingerprint(sample.input, sample.reference)
            for sample in normalized_samples
        ]
        existing_ok: dict[tuple[str, str, str, str], ExecutionRecord] = {}
        if ledger is not None:
            existing_records = ledger.load_executions(run_id, strict_lock=strict_lock)
            for record in existing_records:
                if record.status != "ok" or record.sample_fingerprint is None:
                    continue
                key = (
                    record.run_id,
                    record.sample_id,
                    record.test_ref.digest,
                    record.sample_fingerprint,
                )
                if record.run_id == run_id and record.test_ref.digest == test_record.ref.digest:
                    existing_ok[key] = record

        records: list[ExecutionRecord | None] = [None] * len(normalized_samples)
        pending: list[tuple[int, Sample, Path | None]] = []
        for index, sample in enumerate(normalized_samples):
            key = (
                run_id,
                sample.sample_id,
                test_record.ref.digest,
                fingerprints[index],
            )
            reused = existing_ok.get(key)
            if reused is not None:
                records[index] = reused
                continue
            trace_path: Path | None = None
            if ledger is not None:
                trace_path = ledger.trace_path(run_id, sample.sample_id, index)
            elif self.trace_dir is not None:
                trace_path = (
                    self.trace_dir
                    / run_id
                    / f"{index:04d}_{_safe_name(sample.sample_id)}.jsonl"
                )
            else:
                trace_path = (
                    Path(".evalkit")
                    / "traces"
                    / run_id
                    / f"{index:04d}_{_safe_name(sample.sample_id)}.jsonl"
                )
            pending.append((index, sample, trace_path))

        def record_outcome(index: int, outcome: _Outcome) -> None:
            sample = normalized_samples[index]
            record = ExecutionRecord(
                run_id=run_id,
                sample_id=sample.sample_id,
                test_ref=test_record.ref,
                sample_fingerprint=fingerprints[index],
                status=outcome.status,
                prediction=outcome.prediction,
                trace_ref=outcome.trace_ref,
                usage=outcome.usage,
                latency_ms=outcome.latency_ms,
                error=outcome.error,
            )
            records[index] = record
            if ledger is not None:
                ledger.upsert_execution(record)

        if pending:
            dispatch_kwargs: dict[str, Any] = {}
            try:
                dispatch_parameters = inspect.signature(self._dispatch).parameters
                dispatch_accepts_seed = "seed" in dispatch_parameters or any(
                    parameter.kind == inspect.Parameter.VAR_KEYWORD
                    for parameter in dispatch_parameters.values()
                )
            except (TypeError, ValueError):
                dispatch_accepts_seed = False
            if seed is not None and dispatch_accepts_seed:
                dispatch_kwargs["seed"] = seed
            self.last_seed_consumed = bool(
                seed is not None
                and dispatch_accepts_seed
                and (
                    test_consumes_seed(test_record.target)
                    or target_consumes_seed(target)
                )
            )
            self._dispatch(
                pending,
                test_fn=test_record.target,
                target=target,
                timeout_s=effective_timeout,
                on_result=record_outcome,
                **dispatch_kwargs,
            )
        else:
            self.last_seed_consumed = False
        return [record for record in records if record is not None]

    @abstractmethod
    def _dispatch(
        self,
        pending: Sequence[tuple[int, Sample, Path | None]],
        *,
        test_fn: Callable[..., Any],
        target: Any,
        timeout_s: float | None,
        on_result: Callable[[int, _Outcome], None],
        seed: int | None = None,
    ) -> None:
        raise NotImplementedError


def _safe_name(value: str) -> str:
    cleaned = _SAFE_NAME_RE.sub("_", value).strip("._")
    return cleaned or "sample"


class LocalRunner(Runner):
    """In-process runner using daemon worker threads for concurrency and timeout.

    Timeouts are observational only: when a sample exceeds ``timeout_s`` the
    ledger records ``status="timeout"``, but the daemon worker thread is not
    cancelled and may keep running side effects. Use ``MultiprocessingRunner``
    when a hard timeout or cancellation isolation is required.
    """

    runtime_name: RunnerName = "local"

    def _dispatch(
        self,
        pending: Sequence[tuple[int, Sample, Path | None]],
        *,
        test_fn: Callable[..., Any],
        target: Any,
        timeout_s: float | None,
        on_result: Callable[[int, _Outcome], None],
        seed: int | None = None,
    ) -> None:
        work = deque(pending)
        completions: queue.Queue[int] = queue.Queue()
        active: dict[int, tuple[threading.Thread, float]] = {}
        active_outcome: dict[int, _Outcome] = {}

        def worker(
            index: int,
            sample: Sample,
            trace_path: Path | None,
        ) -> None:
            try:
                outcome = _execute_test(
                    test_fn,
                    sample,
                    target,
                    trace_path,
                    seed=seed,
                )
            except BaseException as exc:  # noqa: BLE001 - keep scheduler responsive
                outcome = _Outcome(status="failed", error=_error_payload(exc))
            active_outcome[index] = outcome
            completions.put(index)

        while work or active:
            while work and len(active) < self.concurrency:
                index, sample, trace_path = work.popleft()
                thread = threading.Thread(
                    target=worker,
                    args=(index, sample, trace_path),
                    daemon=True,
                )
                active[index] = (thread, time.monotonic())
                thread.start()

            while True:
                try:
                    finished = completions.get_nowait()
                except queue.Empty:
                    break
                entry = active.pop(finished, None)
                if entry is not None:
                    on_result(finished, active_outcome[finished])

            now = time.monotonic()
            for index, (_, started_at) in list(active.items()):
                if timeout_s is not None and now - started_at >= timeout_s:
                    active.pop(index)
                    on_result(
                        index,
                        _timeout_outcome(timeout_s, (now - started_at) * 1000.0),
                    )

            if not active and not work:
                break
            if work and len(active) < self.concurrency:
                continue

            deadlines = [
                started_at + timeout_s
                for _, started_at in active.values()
            ] if timeout_s is not None else []
            wait_timeout = (
                max(0.0, min(deadlines) - time.monotonic())
                if deadlines
                else None
            )
            try:
                finished = completions.get(timeout=wait_timeout)
            except queue.Empty:
                continue
            entry = active.pop(finished, None)
            if entry is not None:
                on_result(finished, active_outcome[finished])


class MultiprocessingRunner(Runner):
    """Process-based runner with configurable concurrency and hard timeouts."""

    runtime_name: RunnerName = "mp"

    def __init__(
        self,
        concurrency: int = 1,
        *,
        timeout_s: float | None = None,
        timeout: float | None = None,
        trace_dir: str | Path | None = None,
        max_workers: int | None = None,
        start_method: str | None = None,
    ) -> None:
        super().__init__(
            concurrency,
            timeout_s=timeout_s,
            timeout=timeout,
            trace_dir=trace_dir,
            max_workers=max_workers,
        )
        if start_method is not None:
            self._context = multiprocessing.get_context(start_method)
        else:
            try:
                self._context = multiprocessing.get_context("fork")
            except ValueError:
                self._context = multiprocessing.get_context()

    def _dispatch(
        self,
        pending: Sequence[tuple[int, Sample, Path | None]],
        *,
        test_fn: Callable[..., Any],
        target: Any,
        timeout_s: float | None,
        on_result: Callable[[int, _Outcome], None],
        seed: int | None = None,
    ) -> None:
        work = deque(pending)
        active: dict[int, tuple[Any, Any, float]] = {}

        while work or active:
            while work and len(active) < self.concurrency:
                index, sample, trace_path = work.popleft()
                recv_conn, send_conn = self._context.Pipe(duplex=False)
                process = self._context.Process(
                    target=_mp_worker,
                    args=(send_conn, sample, test_fn, target, trace_path, seed),
                )
                process.start()
                send_conn.close()
                active[index] = (
                    process,
                    recv_conn,
                    time.monotonic(),
                )

            now = time.monotonic()
            for index, (process, recv_conn, started_at) in list(active.items()):
                payload: dict[str, Any] | None = None
                received = False
                try:
                    if recv_conn.poll(0):
                        payload = recv_conn.recv()
                        received = True
                except (EOFError, OSError):
                    payload = None
                    received = True
                if received or not process.is_alive():
                    process.join()
                    if process.is_alive():
                        process.terminate()
                        process.join(timeout=1.0)
                        if process.is_alive():
                            process.kill()
                            process.join()
                    if not received:
                        try:
                            if recv_conn.poll(0):
                                payload = recv_conn.recv()
                        except (EOFError, OSError):
                            payload = None
                    recv_conn.close()
                    active.pop(index)
                    if payload is None:
                        outcome = _Outcome(
                            status="failed",
                            error={
                                "type": "ProcessError",
                                "message": (
                                    "Worker exited without a result "
                                    f"(exit code {process.exitcode})"
                                ),
                            },
                        )
                    else:
                        outcome = _Outcome(
                            status=payload["status"],
                            prediction=payload.get("prediction") or {},
                            trace_ref=payload.get("trace_ref"),
                            usage=payload.get("usage") or {},
                            latency_ms=payload.get("latency_ms"),
                            error=payload.get("error"),
                        )
                    on_result(index, outcome)
                    continue
                if timeout_s is not None and now - started_at >= timeout_s:
                    process.terminate()
                    process.join(timeout=1.0)
                    if process.is_alive():
                        process.kill()
                        process.join()
                    recv_conn.close()
                    active.pop(index)
                    on_result(
                        index,
                        _timeout_outcome(timeout_s, (now - started_at) * 1000.0),
                    )

            if not active and not work:
                break
            time.sleep(0.005)


__all__ = [
    "LocalRunner",
    "MultiprocessingRunner",
    "Runner",
    "RunnerName",
    "call_target_builder",
    "derive_sample_seed",
    "call_with_seed",
    "current_seed_context",
    "normalize_samples",
    "resolve_component",
    "resolve_target",
    "test_consumes_seed",
    "target_consumes_seed",
]
