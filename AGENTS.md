# EvalKit Agent Charter

Scope: 本仓库是 EvalKit 的实现仓库——面向多项目复用的通用 AI 评测框架。V1 覆盖 LLM、RAG 与信息抽取评测，并通过插件扩展到 Agent、多模态文档与微调评测。权威基线见 [SPEC.md](SPEC.md) 与 [ARCH-001](docs/architecture/ARCH-001-evalkit-v1.md)。本仓库不是业务项目集合：领域逻辑只能进入插件，禁止进入 `core` 内核。

## Precedence

来源冲突时按以下顺序裁决，并记录冲突而不是静默取舍：

1. 仓库所有者针对当前任务的明确指令或批准。
2. 本 `AGENTS.md`（范围、命令、边界）。
3. SPEC、架构与契约文档。
4. Task 记录与计划。
5. Coding-agent 协议默认值（例如 BTAE skill）。

## Repository map

| Area | Path | Notes |
| --- | --- | --- |
| Authority charter | [AGENTS.md](AGENTS.md) | Agent 入口与仓库规则。 |
| Project overview | [README.md](README.md) | 项目介绍、能力概览与快速入口。 |
| Changelog | [CHANGELOG.md](CHANGELOG.md) | 版本变更、迁移提示与发布历史（PyPI 描述链接）。 |
| Usage guide | [docs/USAGE.md](docs/USAGE.md) | 安装、CLI/Python 教程、插件扩展、Slurm 与排障指南。 |
| V1 spec | [SPEC.md](SPEC.md) | V1 可观察行为、契约与验收条件。 |
| Architecture baseline | [ARCH-001](docs/architecture/ARCH-001-evalkit-v1.md) | 所有者提供的 V1.0 设计基线；按 PR-1 至 PR-4 顺序实施。 |
| Decisions | [docs/adr/](docs/adr/) | [ADR-001](docs/adr/ADR-001-core-contracts.md) core contracts；[ADR-002](docs/adr/ADR-002-v1-completion-contracts.md) V1 completion；[ADR-003](docs/adr/ADR-003-fail-closed-hardening.md) V1.1 fail-closed hardening；[ADR-004](docs/adr/ADR-004-integrity-fail-closed-docs.md) V1.1.1 integrity fail-closed/docs；[ADR-005](docs/adr/ADR-005-target-component-plugins.md) locked target adapter components/plugins；[ADR-006](docs/adr/ADR-006-target-config-and-component-boundary.md) target config semantics/component boundary；[ADR-007](docs/adr/ADR-007-runtime-config-resources-target-protocol.md) runtime config/resources/target protocol；[ADR-008](docs/adr/ADR-008-rich-aggregation-resources-governance.md) rich aggregation/resources/governance；[ADR-009](docs/adr/ADR-009-feedback-batch-targets-stats-plans.md) 1.2.3 feedback batch；[ADR-010](docs/adr/ADR-010-compact-summary-version-and-discovery-warning.md) 1.2.4 follow-up；[ADR-011](docs/adr/ADR-011-project-paths-checks-resource-sets-aliases.md) project paths/validation/resource sets/content locks/aliases。 |
| Task records | [docs/tasks/](docs/tasks/) | 初始化 [TASK-001](docs/tasks/TASK-001-bootstrap.md)、PR-1 [TASK-002](docs/tasks/TASK-002-pr1-core.md)、PR-2 [TASK-003](docs/tasks/TASK-003-pr2-runner-ledger.md)、PR-3 [TASK-004](docs/tasks/TASK-004-pr3-plugins.md)、PR-4 [TASK-005](docs/tasks/TASK-005-pr4-slurm.md)、PR-5 [TASK-006](docs/tasks/TASK-006-pr5-cli.md)、文档 [TASK-007](docs/tasks/TASK-007-usage-docs.md)、V1 completion [TASK-008](docs/tasks/TASK-008-v1-completion.md)、V1.1 加固 [TASK-009](docs/tasks/TASK-009-fail-closed-hardening.md)、V1.1.1 完整性修复 [TASK-010](docs/tasks/TASK-010-integrity-fail-closed-docs.md)、CI 自动化 [TASK-011](docs/tasks/TASK-011-ci-automation.md)、target 组件插件 [TASK-012](docs/tasks/TASK-012-target-component-plugins.md)、PyPI 文档链接 [TASK-013](docs/tasks/TASK-013-pypi-documentation-url.md)、PyPI 描述文档链接 [TASK-014](docs/tasks/TASK-014-pypi-description-docs-url.md)、target 边界优化 [TASK-015](docs/tasks/TASK-015-target-boundary-cleanup.md)、target 配置/解析边界跟进 [TASK-016](docs/tasks/TASK-016-target-config-and-resolution-followup.md)、运行时配置 [TASK-017](docs/tasks/TASK-017-runtime-config-contract.md)、锁定外部资源 [TASK-018](docs/tasks/TASK-018-external-resource-lock.md)、标准 Target 协议与内置 test [TASK-019](docs/tasks/TASK-019-target-protocol-builtin-test.md)、富聚合/策略 [TASK-020](docs/tasks/TASK-020-rich-aggregation-policies.md)、资源组件 [TASK-021](docs/tasks/TASK-021-resource-components.md)、组件发现 [TASK-022](docs/tasks/TASK-022-component-discovery.md)、runner 重试/远程 target [TASK-023](docs/tasks/TASK-023-runner-retry-remote.md)、治理 CLI [TASK-024](docs/tasks/TASK-024-governance-cli.md)、内容寻址存储 [TASK-025](docs/tasks/TASK-025-artifact-store.md)、CI PR range 修复 [TASK-026](docs/tasks/TASK-026-fix-ci-pr-range-scan.md)、项目初始化/脚手架 [TASK-027](docs/tasks/TASK-027-project-init-config.md)/[TASK-028](docs/tasks/TASK-028-project-scaffold.md)、1.2.3 feedback 批次 [TASK-029](docs/tasks/TASK-029-api-target-cli-json-project-discovery.md)/[TASK-030](docs/tasks/TASK-030-paired-stats-family-compare.md)/[TASK-031](docs/tasks/TASK-031-plan-orchestration-metadata.md)/[TASK-032](docs/tasks/TASK-032-failed-run-lifecycle.md)、1.2.4 follow-up [TASK-033](docs/tasks/TASK-033-compact-summary-version-warning.md)、1.2.5 项目迁移批次 [TASK-034](docs/tasks/TASK-034-project-paths-checks-resource-sets-aliases.md)。 |
| Evidence | [docs/evidence/](docs/evidence/) | 初始化 [EVIDENCE-001](docs/evidence/EVIDENCE-001-bootstrap.md)、PR-1 [EVIDENCE-003](docs/evidence/EVIDENCE-003-pr1-core.md)、PR-2 [EVIDENCE-005](docs/evidence/EVIDENCE-005-pr2-runner-ledger.md)、PR-3 [EVIDENCE-007](docs/evidence/EVIDENCE-007-pr3-plugins.md)、PR-4 [EVIDENCE-010](docs/evidence/EVIDENCE-010-pr4-slurm.md)、PR-5 [EVIDENCE-013](docs/evidence/EVIDENCE-013-pr5-cli.md)、文档 [EVIDENCE-016](docs/evidence/EVIDENCE-016-usage-docs.md)、V1 completion [EVIDENCE-018](docs/evidence/EVIDENCE-018-v1-completion.md)、V1.1 加固 [EVIDENCE-021](docs/evidence/EVIDENCE-021-fail-closed-hardening.md)、V1.1.1 完整性修复 [EVIDENCE-024](docs/evidence/EVIDENCE-024-integrity-fail-closed-tests.md)、CI 自动化 [EVIDENCE-027](docs/evidence/EVIDENCE-027-ci-workflow-tests.md)、target 组件插件 [EVIDENCE-030](docs/evidence/EVIDENCE-030-target-component-tests.md)/[EVIDENCE-031](docs/evidence/EVIDENCE-031-target-component-docs.md)/[EVIDENCE-032](docs/evidence/EVIDENCE-032-target-component-diff.md)、PyPI 文档链接 [EVIDENCE-033](docs/evidence/EVIDENCE-033-pypi-documentation-tests.md)/[EVIDENCE-034](docs/evidence/EVIDENCE-034-pypi-documentation-docs.md)/[EVIDENCE-035](docs/evidence/EVIDENCE-035-pypi-documentation-release.md)、PyPI 描述文档链接 [EVIDENCE-036](docs/evidence/EVIDENCE-036-pypi-description-tests.md)/[EVIDENCE-037](docs/evidence/EVIDENCE-037-pypi-description-docs.md)/[EVIDENCE-038](docs/evidence/EVIDENCE-038-pypi-description-release.md)、target 边界优化 [EVIDENCE-039](docs/evidence/EVIDENCE-039-target-boundary-tests.md)/[EVIDENCE-040](docs/evidence/EVIDENCE-040-target-boundary-docs.md)/[EVIDENCE-041](docs/evidence/EVIDENCE-041-target-boundary-release.md)、target 配置/边界跟进 [EVIDENCE-042](docs/evidence/EVIDENCE-042-target-followup-tests.md)/[EVIDENCE-043](docs/evidence/EVIDENCE-043-target-followup-docs.md)/[EVIDENCE-044](docs/evidence/EVIDENCE-044-target-followup-build.md)/[EVIDENCE-045](docs/evidence/EVIDENCE-045-target-followup-twine.md)/[EVIDENCE-046](docs/evidence/EVIDENCE-046-target-followup-scan.md)、P0 运行时配置/资源/target 协议 [EVIDENCE-047](docs/evidence/EVIDENCE-047-runtime-config-tests.md)/[EVIDENCE-048](docs/evidence/EVIDENCE-048-resource-ref-tests.md)/[EVIDENCE-049](docs/evidence/EVIDENCE-049-target-protocol-tests.md)/[EVIDENCE-050](docs/evidence/EVIDENCE-050-p0-docs-check.md)/[EVIDENCE-051](docs/evidence/EVIDENCE-051-p0-build-twine.md)/[EVIDENCE-052](docs/evidence/EVIDENCE-052-p0-scan.md)/[EVIDENCE-053](docs/evidence/EVIDENCE-053-p0-full-suite.md)、P1/P2 [EVIDENCE-054](docs/evidence/EVIDENCE-054-aggregation-tests.md)/[EVIDENCE-055](docs/evidence/EVIDENCE-055-resource-components-tests.md)/[EVIDENCE-056](docs/evidence/EVIDENCE-056-runner-remote-tests.md)/[EVIDENCE-057](docs/evidence/EVIDENCE-057-governance-cli-tests.md)/[EVIDENCE-058](docs/evidence/EVIDENCE-058-store-tests.md)/[EVIDENCE-059](docs/evidence/EVIDENCE-059-p1p2-docs-check.md)/[EVIDENCE-060](docs/evidence/EVIDENCE-060-p1p2-build-twine.md)/[EVIDENCE-061](docs/evidence/EVIDENCE-061-p1p2-full-suite.md)/[EVIDENCE-062](docs/evidence/EVIDENCE-062-p1p2-scan.md)、CI PR range 修复 [EVIDENCE-063](docs/evidence/EVIDENCE-063-ci-pr-range-scan-fix.md)、项目脚手架 [EVIDENCE-069](docs/evidence/EVIDENCE-069-project-scaffold-tests.md)..[EVIDENCE-073](docs/evidence/EVIDENCE-073-project-scan.md)、1.2.3 feedback 批次 [EVIDENCE-074](docs/evidence/EVIDENCE-074-v1-2-3-contract-tests.md)..[EVIDENCE-079](docs/evidence/EVIDENCE-079-v1-2-3-scan.md)、1.2.4 follow-up [EVIDENCE-080](docs/evidence/EVIDENCE-080-v1-2-4-contract-tests.md)..[EVIDENCE-085](docs/evidence/EVIDENCE-085-v1-2-4-scan.md)、1.2.5 项目迁移批次 [EVIDENCE-086](docs/evidence/EVIDENCE-086-v1-2-5-contract-tests.md)..[EVIDENCE-091](docs/evidence/EVIDENCE-091-v1-2-5-scan.md)。 |
| Implementation | [evalkit/](evalkit/) | PR-1 core kernel（contracts / errors / hashing / decorators / registry，含 `@target` 与 `target` 组件类型）、PR-2 执行/账本（runner / ledger）、PR-3 官方领域插件（plugins / rag_qa、plugins / ie）、PR-4 独立算力扩展（runtime_slurm）、PR-5 最小 CLI（cli / main.py）与 V1 completion（`evalkit/core/benchmark.py`、`evalkit/core/report.py`）；不要提前建立空壳目录。 |
| CI / tooling | [.github/workflows/](.github/workflows/) | GitHub Actions：`.github/workflows/ci.yml`（测试/文档/隐私/构建）与 `release.yml`（`v*` tag → PyPI Trusted Publishing）；仓库内检查器为 `scripts/check-docs-links.py` 与 `scripts/secrets-scan.py`。 |

## Authoritative commands

PR-1 至 PR-5 已添加 Python 包配置、`evalkit` CLI 入口、契约/e2e 测试命令与 `evalkit.components` 插件 entry points；V1 completion（TASK-008）增加 PyYAML 运行时依赖（YAML Benchmark）、`evalkit/core/benchmark.py` 与 `evalkit/core/report.py`；target 组件插件（TASK-012）增加 `@target` 装饰器、Benchmark/Manifest 的锁定 `target` ref、CLI `--target`/`--target-version` 与 `--plugin` target 解析。`runtime_slurm` 作为独立可选扩展（`evalkit[slurm]` / `evalkit[runtime_slurm]`）注册，安装和使用 core + plugins 不要求 Slurm 环境。GitHub Actions CI/release workflow 已由 TASK-011 配置；尚无类型检查或 lint 配置，不要凭空发明未配置的命令。文档类改动从仓库根目录运行仓库内文档检查器：

| Purpose | Command |
| --- | --- |
| Install (editable + dev) | `python3 -m venv --system-site-packages .venv && .venv/bin/python -m pip install -e "evalkit[dev]"` |
| CLI entry | `.venv/bin/evalkit --help`（`init` / `run` / `re-eval` / `compare` / `verify` / `prune` / `plan` / `validate` / `lock` / `components` / `doctor` / `paths` / `migrate`） |
| Test (contract + e2e gates) | `.venv/bin/python -m pytest -q evalkit/tests/` |
| Docs links / backticked paths / BTAE IDs | `python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` |
| CI gates (PR/push) | `.github/workflows/ci.yml`：pytest 矩阵、docs checker、`git diff --check`、secrets pattern scan、build + `twine check` |
| Release (tags `v*`) | `.github/workflows/release.yml`：复用 CI、校验 tag==pyproject/`__version__`、build/twine check、PyPI Trusted Publishing（OIDC） |
| Type/static | 未配置（没有 mypy/pyright 配置） |
| Lint/format | 未配置（没有 ruff/flake8 配置） |

`BTAE_SKILL` 指向包含 BTAE `SKILL.md` 的目录（本会话为 `/home/yangzs/.agents/skills/btae-coding-agent`）。实际执行的精确命令必须记录在 task 与 evidence 中。

## Boundaries

- Protected paths（修改或删除前需仓库所有者明确批准）：`LICENSE`、`.gitignore`，以及后续建立的契约/schema 文件。
- Core 纯净边界：`core` 内不得出现任何领域导入或领域词汇（rag_qa、ie、plugins、slurm / runtime_slurm、sbatch、squeue、scancel）；通过 AST 契约门禁验证。
- 锁定规则：修改 core 契约、Manifest schema 或插件输出契约属于契约变更（至少 T2；T3 需要 ADR），必须在同一改动中更新 SPEC 与架构文档。
- env_digest 边界：`RunManifest.env_digest` 仅覆盖运行时环境（Python 实现/版本、平台、machine 等）；依赖包版本、git commit、PDF/解析器/Prompt/schema/HPO 等资产摘要必须写入显式 metadata/字段，不能依赖 `env_digest` 表达。
- Forbidden operations：仓库内写入密钥、破坏性 git 命令、访问生产数据、超出任务范围的网络副作用。
- Protected CI：`.github/workflows/**` 为受保护路径；owner 已批准 TASK-011 新增 `ci.yml` 与 `release.yml`，后续修改仍须仓库所有者批准；发布使用 PyPI Trusted Publishing（`id-token` 权限设为 write），不在仓库写入长期 token。
- Bindings/config：初始化阶段无；包配置与 entry_points 策略由 PR-1 及后续任务负责。

## Workflow and evidence

- 按 feature / bugfix / refactor / exploration / adoption / governance / tooling 分类任务。
- 每个 task 记录以 `Protocol: v2`、`Tooling: mcp | repo-native (client=<runtime> <version>, date=<YYYY-MM-DD>)` 与 tier 开头。
- 多文件或影响契约的改动必须先设计；仅单文件低风险或非权威文档可走 T1。V1 实施严格按 ARCH-001 的 PR-1 至 PR-4 顺序推进；前一阶段契约测试未全绿前禁止进入下一阶段。
- 记录精确命令、cwd、UTC 起止时间、exit code、expected exit code、环境、结果与摘要；`result` 比较 exit_code 与 expected_exit_code。
- 使用 BTAE 参考中的 canonical JSON manifest 指纹化输入；evidence 记录自身与包含它的 task 记录不得进入自己的 input_manifest。
- 产物保存在仓库内持久路径；`/tmp` 或会话本地文件标记 `ephemeral: true`，且不得单独支撑门禁。
- 不得代替仓库所有者写 `approved`、签署批准或把 evidence 标为 `valid`。Design 在记录到人工或 CI 批准前保持 `draft`；evidence validity 独立于 result。
- 保持设计、实现、验证与证据四种状态分离。

## Conventions

- Entity IDs 遵循 BTAE：`SPEC-001`、`ARCH-001`、`TASK-NNN`、`CHANGE-NNN`、`EVIDENCE-NNN`、`ADR-NNN`；移动文件不得改变身份。ID 须在标题或 `key: ID` 行声明。
- 计划与 task 记录存放于 `docs/tasks/`，架构/设计存放于 `docs/architecture/`，证据存放于 `docs/evidence/`；创建前先复用。
- Commit 范围仅限本任务声明的文件；禁止 `git add -A`；提交未知或越界工作前先获得所有者确认。
