# EvalKit (V1.0 Baseline)

A lightweight, plugin-based AI evaluation framework designed for reproducible experiments across projects without coupling core infrastructure to domain logic.

## Architecture
- **`evalkit/core/`**: Zero-domain-dependency kernel (Pydantic v2 contracts, SHA-256 hashing, `ComponentRegistry`, decorators, `LocalRunner` / `MultiprocessingRunner`, and `ExperimentLedger`).
- **`evalkit/plugins/`**: V1 reference plugins registered via `evalkit.components` entry points:
  - `rag_qa` (`retrieval_only`, `generation_only`, `e2e`)
  - `ie` (NER, relations, attributes, and canonical JSON semantic normalization with explicit alias maps)
- **`evalkit/runtime_slurm/`**: Optional Slurm adapter (`sbatch`/`squeue`/`scancel` and Job Array recovery) with dry-run manifest parity.
- **`evalkit/cli/`**: Minimal command-line interface (`evalkit`).

## Quick Start

Install editable in a virtual environment:
```bash
python -m venv .venv
.venv/bin/pip install -e evalkit
```

Run tests:

```bash
.venv/bin/python -m pytest -q evalkit/tests/
```

## CLI Workflow

After installing/activating the virtual environment, the `evalkit` console script is available (or invoke `.venv/bin/evalkit` directly). `evalkit run` accepts a `--script` file that defines a decorated dataset component and a `target` object/callable.

```bash
# Run an experiment (local or Slurm dry-run)
.venv/bin/evalkit run --plugin rag_qa --script path/to/rag_script.py --mode e2e --seeds 42 2026 --output-dir .evalkit/runs
.venv/bin/evalkit run --plugin rag_qa --script path/to/rag_script.py --mode e2e --slurm --dry-run --output-dir .evalkit/runs

# Re-score cached ExecutionRecords without re-running inference
.venv/bin/evalkit re-eval <RUN_ID> --evaluator <EVALUATOR_ID> --evaluator-version <VERSION>

# Compare multiple runs (mean, std, ok_count, skipped_count)
.venv/bin/evalkit compare <RUN_ID_A> <RUN_ID_B>

# Verify immutable RunManifest and artifact digests (fail-closed)
.venv/bin/evalkit verify <RUN_ID>
```

Use `--output-dir` on every command when runs are stored outside the default `.evalkit/runs` directory.

## Reproducibility & Design Guarantees

* **Immutable Audit Trail**: Every run writes a `RunManifest` locking component `ArtifactRef`s (`id`, SemVer, SHA-256), `env_digest`, `seed`, and `judge_config` (`model_revision`, `prompt_digest`, `temperature`).
* **Fail-Closed Verification**: Digest mismatches raise `DigestMismatchError` instead of silently falling back to `latest`.
* **Clean Statistics**: `failed` and `timeout` executions produce `MetricResult(status="skipped", score=None)` so dirty samples do not pollute aggregates.
* **Zero-Inference Re-evaluation**: `ExecutionRecord`s are cached on disk with externalized JSONL traces, enabling fast evaluator/metric iteration via `re-eval`.
