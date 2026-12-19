# TASK-001 — Bootstrap EvalKit BTAE authority baseline

Owner: repository owner
Protocol: v2
Type: governance
Tier: T2
Tooling: repo-native (client=dsh 0.3.0-rc.4, date=2026-12-19)
Risk: low
Design status: draft (approval by: none recorded)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-001, EVIDENCE-002
Supersedes: none
Superseded by: none

## Objective

根据所有者提供的 EvalKit V1.0 最终设计方案，初始化仓库的 BTAE v2 权威基线文档（charter、spec、architecture、task 与 evidence 记录）；不实现 PR-1 至 PR-4 的代码或测试。

## Acceptance conditions

- AC-1: 权威文档存在于 AGENTS.md、SPEC.md、docs/architecture/ARCH-001-evalkit-v1.md、docs/tasks/TASK-001-bootstrap.md、docs/evidence/EVIDENCE-001-bootstrap.md，且文档链接/路径/ID 检查通过。
- AC-2: V1 设计基线可追溯：SPEC-001 的验收条件覆盖 8 条架构门禁，ARCH-001 包含数据流、Schema 契约、插件与 Runtime 要求及 4 个 PR 顺序。
- AC-3: 新文档未被 git 忽略，且初始化未创建实现代码、测试脚手架或空壳目录。
- AC-4: EVIDENCE-001/002 记录精确命令、UTC 时间、exit code、expected exit code、canonical input manifest 与 worktree fingerprint。

## Scope

- Target entities: `SPEC-001`, `ARCH-001`, `TASK-001`, `EVIDENCE-001`, `EVIDENCE-002`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: AGENTS.md, SPEC.md, docs/architecture/ARCH-001-evalkit-v1.md, docs/tasks/TASK-001-bootstrap.md, docs/evidence/EVIDENCE-001-bootstrap.md
- Protected paths: LICENSE, .gitignore
- Dependencies: 所有者提供的 EvalKit V1.0 最终设计方案；BTAE skill v2 模板与文档检查器

## Design notes (design → code)

将所有者设计基线固化为 SPEC-001（意图、行为、契约、8 条验收红线和范围外项）与 ARCH-001（目录布局、完整 Pydantic v2 契约、装饰器示例、插件/Runtime/账本要求、4 个 PR 交付顺序与演进路线）。`AGENTS.md` 定义权威顺序、边界、命令占位与证据规则。由于尚无代码与工具链，不设置虚构命令，也不创建实现脚手架；后续 PR-1 必须补齐 pyproject、测试命令并更新 charter。

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| SPEC-001 | [SPEC.md](../../SPEC.md) | docs checker; architecture gates AC-1..AC-8 recorded |
| ARCH-001 | [ARCH-001](../architecture/ARCH-001-evalkit-v1.md) | docs checker |
| TASK-001 | [TASK-001](TASK-001-bootstrap.md) | docs checker |
| EVIDENCE-001 | [EVIDENCE-001](../evidence/EVIDENCE-001-bootstrap.md) | docs checker run recorded in evidence |
| EVIDENCE-002 | [EVIDENCE-001](../evidence/EVIDENCE-001-bootstrap.md) | git commit-ability check recorded in evidence |

## Baseline / reproduction

n/a（governance 初始化任务；基线为空仓库，仅含 LICENSE 与 .gitignore，初始提交 cf4288e）。

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Docs links/paths/IDs | `python3 "$BTAE_SKILL/scripts/check-docs-links.py" --root . --check-ids AGENTS.md SPEC.md docs` | passed (exit 0, checked 5 file(s): ok) | EVIDENCE-001 |
| New docs not git-ignored | `git check-ignore -v AGENTS.md SPEC.md docs/architecture/ARCH-001-evalkit-v1.md docs/tasks/TASK-001-bootstrap.md docs/evidence/EVIDENCE-001-bootstrap.md` | passed (exit 1 = no ignore rule matched, expected 1) | EVIDENCE-002 |

## Risks / open questions

- V1.0 设计基线由所有者作为“正式基线”提供，但尚无单独的审批/评审记录；设计状态保持 `draft`。
- 尚无 CI、包清单与测试命令；PR-1 必须补齐并在 `AGENTS.md` 更新权威命令。
- 文档检查器依赖仓库外的 BTAE skill 路径，属 `local-only` 检查；后续可考虑纳入仓库脚本/CI。
