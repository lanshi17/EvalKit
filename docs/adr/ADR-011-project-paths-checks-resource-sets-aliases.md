# ADR-011 — Project paths, validation, resource sets, and component aliases

Status: draft (design recorded from owner project-migration feedback; formal
approval pending)
Related: SPEC-001, ARCH-001, TASK-034
Date: 2026-12-26

## Context

Using `evalkit init`, `evalkit run --project evalkit.yaml`, and
`evalkit lock` on an existing repository surfaced six recurring gaps:

1. The generated `.gitignore` did not cover the standard data/report
   directories, so private datasets or generated reports were easy to commit.
2. `evalkit validate` required `--benchmark`; there was no project-level
   validation for layout, config paths, legacy/duplicate data directories,
   git boundaries, or drift between `evalkit.yaml`, `<project>/configs/scoring.yaml`,
   and locked benchmarks.
3. Factories hydrated dataset paths with hard-coded `Path(__file__).parents[...]`
   expressions; project path context and YAML interpolation were missing.
4. Existing projects had legacy `<project>/data/`, `<project>/gold/`, `<project>/archive/`, or `<project>/datasets/data/`
   directories that needed a read-only migration plan and conflict checks.
5. `ResourceRef` only locked a single file, while real datasets are directories
   requiring per-file plus aggregate verification.
6. Locked benchmarks could not pin the resolved dataset content digest, so
   changing gold data under the same component id went undetected by
   `lock --check`/`validate`/strict runs. Renaming components also broke
   historical `ArtifactRef` verification.

## Decision

### 1. Project path API and interpolation

- Add `evalkit/core/paths.py` and public `evalkit/paths.py` exposing
  `ProjectPaths`, `project_root()`, `datasets_root()`, `reports_root()`,
  `outputs_root()`, `configs_root()`, layout sub-roots, `resolve_project_path()`,
  and `project_context(root)`.
- Resolution order: explicit `start`, active context (CLI run/validate/lock
  context), `EVALKIT_PROJECT_ROOT`, nearest ancestor `evalkit.yaml`, cwd.
- `load_project()` interpolates `${PROJECT_ROOT}`, `${CONFIGS_ROOT}`,
  `${DATASETS_ROOT}`, `${RAW_ROOT}`, `${PROCESSED_ROOT}`, `${GOLDEN_ROOT}`,
  `${MANIFESTS_ROOT}`, `${REPORTS_ROOT}`, and `${OUTPUTS_ROOT}` in manifest and
  section documents. Unknown placeholders remain literal for compatibility.
- `call_factory()` injects `project_root` and/or `context: ProjectPaths` only
  when a factory explicitly declares those parameters; existing `config`
  semantics and `**kwargs` behavior remain unchanged. `call_target_builder()`,
  `resolve_target()`, `eval_run()`, and `run_benchmark()` accept
  `project_root=`.

### 2. Scaffold and migration boundary

- `evalkit init` now generates `.gitignore` rules that ignore contents of
  `/datasets/{raw,processed,golden,manifests}` and `/reports` while keeping
  `<project>/datasets/README.md`, directory `.gitkeep` files,
  `<project>/datasets/processed/samples.jsonl`, and `<project>/reports/templates/` tracked. `outputs`
  remains ignored except `.gitkeep`.
- `<project>/datasets/README.md` documents the four-way data layout and private-data
  boundary. Generated `example.py` uses injected `project_root`/`evalkit.paths`
  instead of hard-coded parents.
- `evalkit init` adds `--dry-run` and `--adopt-existing` (`--adopt`) to preview
  or fill only missing scaffold files without overwriting existing data.
- `evalkit paths` prints resolved project roots and the reports/outputs
  responsibility boundary. `evalkit migrate` computes a dry-run file move plan
  from explicit `--map SRC=DEST` pairs or legacy `<project>/data/`/`<project>/gold/`/`<project>/archive/`
  suggestions, reports conflicts, and only moves when `--apply` is passed with
  no conflicts.

### 3. Project validation and doctor

- `evalkit validate --project PATH` (and `evalkit doctor`) returns a
  machine-readable payload with `status`, `diagnostics` (code/severity/message/
  path/details), `summary`, `resolved_paths`, `components` (artifact_id/
  version/digest/kind), `resources`, `sample_count`,
  `dataset_content_digest`, `benchmarks_checked`, `migration`, and
  `legacy_directories`; `--strict` promotes warnings to failure; `--output`
  writes the same JSON.
- Checks cover standard layout directories, script and concern files, config
  path resolution/external paths/unresolved placeholders, legacy/duplicate data
  directories and external symlink mounts, `.gitignore` coverage/tracked data,
  resource validation, component resolution, and consistency against explicit
  or discovered `<project>/benchmarks/*` files (`benchmark_id`, `judge_config`,
  component refs/digests, optional locked dataset content digest).
- `validate` no longer requires `--benchmark`; `--benchmark` and `--project`
  may both be provided. Benchmark-only validation remains available and adds
  resolved config paths and locked content-digest verification.

### 4. Dataset content lock and resource sets

- `BenchmarkSpec` gains optional `dataset_content_digest`
  (`sha256:<64 hex>`). `evalkit lock --content` (or re-locking a file that
  already carries the field) resolves the dataset component, evaluates the
  dataset config, and writes the canonical digest. `lock --check`,
  `validate --benchmark`, `run_benchmark`, `eval_run`, and strict verify
  reject mismatches with `DigestMismatchError`.
- `ResourceRef` gains optional `files: list[ResourceFile]` for directory
  resource sets. `build_resource_set()` walks a directory in sorted order and
  records per-file digests plus an aggregate digest from
  `resource_set_digest()`. `resolve_resource()` validates containment,
  per-file existence/digests, and the aggregate digest; `evalkit lock` builds
  resource sets automatically when a resource path is a directory.

### 5. Batch locking and project judge config

- `evalkit lock --benchmark` accepts repeated paths or a directory and can lock
  or `--check` all discovered `.yaml`/`.yml`/`.json` benchmarks in one call
  (single-benchmark payload shapes remain compatible).
- `evalkit lock --project evalkit.yaml` uses project script/plugin/resource
  base directory defaults and fills a missing benchmark `judge_config` from
  `<project>/configs/scoring.yaml` so the project remains the single source of truth.

### 6. Component aliases

- All component decorators accept `aliases=`, where each alias is either an
  alias id at the component version or an `(alias_id, alias_version)` pair.
  Aliases are registered in `ComponentRegistry` (and propagated through
  `register_components`/CLI script registration), resolve exact `ArtifactRef`
  lookups with a `DeprecationWarning`, and still verify the supplied digest
  against the new component. Conflicting alias registrations fail closed.

## Compatibility

- Existing schemas keep `schema_version: "1.0.0"`; new fields are optional with
  defaults (`files=None`, `dataset_content_digest=None`).
- Existing `evalkit init` file set gains `<project>/datasets/README.md`; overwrite
  protection is unchanged, and `--adopt-existing`/`--dry-run` are additive.
- `validate --benchmark` without `--project` retains its existing payload keys
  and adds `locked_dataset_content_digest`, `resolved_paths`, and
  `diagnostics`.
- Alias resolution is opt-in; registries without aliases behave unchanged.
- `.gitignore` at repository root and CI workflows are protected paths and were
  not modified.

## Consequences

- Projects get official path resolution and can lock dataset content and
  directory resources without bespoke checksum scripts.
- Validation failures are structured diagnostics suitable for CI; warnings
  require `--strict` to fail.
- Migration only moves files when explicitly requested and never overwrites
  conflicts.
- New tests cover contract and CLI behavior including negative controls
  (tampered resource sets, dataset content drift, alias digest mismatch,
  migration conflicts).
