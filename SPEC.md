# SPEC-001 — EvalKit V1 evaluation framework baseline

Status: draft (owner-supplied V1.0 baseline; recorded approval pending)
Related: ARCH-001, TASK-001

## Intent

EvalKit 是面向多项目复用的通用 AI 评测框架，支持 LLM、RAG、信息抽取，并可通过插件扩展到 Agent、多模态文档与微调评测。它提供双模体验：探索模式用单文件脚本与装饰器快速迭代并自动计算指纹，归档模式强制锁定 SemVer 与 SHA256 Digest，任何不匹配立即失败。`core` 保持零领域硬编码，业务逻辑通过独立插件或扩展包接入。

## Behavior

- 探索模式（`strict_lock=False`，默认）：单文件 Python 脚本配合 `@dataset`、`@test`、`@evaluator`、`@metric`、`@aggregator` 装饰器；被装饰函数保持原样可直接调用；自动计算并落盘 Manifest。
- 归档模式（`strict_lock=True` 或 YAML Benchmark）：加载任何 `ArtifactRef` 强制重算 sha256，不匹配抛 `DigestMismatchError`；禁止静默回退 `latest`。
- 标准数据流：`Dataset` → `Sample` → `[Test]` → `ExecutionRecord` → `EvaluationRecord` → `[Evaluator / Metric]` → `MetricResult` → `[Aggregator]` → `Report`。`ExecutionRecord` 落盘缓存以支持免推理 `re_eval`。
- 脏样本隔离：`ExecutionRecord.status` 为 `failed` 或 `timeout` 时，Evaluator 默认返回 `MetricResult(status="skipped", score=None)`，不混入有效样本均值。
- 运行时：Runner 协议 + LocalRunner / MultiprocessingRunner；以 `(run_id, sample_id, test_digest)` 为幂等键支持中断后续跑；SlurmRunner 作为独立扩展包接入，不改变 RunManifest。
- 账本：RunManifest 持久化、ExecutionRecord 缓存、`re_eval` 免推理重评分、多 seed 聚合对比与统计区间。
- 可追溯边界：承诺审计可追溯与依赖锁定；对闭源 API 漂移与 GPU 非确定性通过多 seed 统计区间管理，不承诺比特级复现。
- 接口双轨：同一 Registry 同时承接 Python 装饰器与 YAML/JSON 声明式 Benchmark；EntryPoints 插件自动发现并检测冲突。
- CLI：`evalkit run`、`re-eval`、`compare`、`verify`。
- V1 官方插件：`rag_qa`（retrieval_only / generation_only / e2e；输出含 answer、contexts、citations；指标含 context_recall@k、faithfulness、answer_correctness、citation_precision、延迟与 token 消耗）与 `ie`（NER、关系、属性、嵌套 JSON 结构化抽取；输出含 entities、relations、structured_data；显式锁定别名映射 ArtifactRef）。

## Contracts

| Surface | Contract | Notes |
| --- | --- | --- |
| Core schemas | Pydantic v2 models: `ArtifactRef`, `Sample`, `ExecutionRecord`, `EvaluationRecord`, `MetricSpec`, `MetricResult`, `RunManifest`; schema_version 1.0.0 | 字段定义以 [ARCH-001](docs/architecture/ARCH-001-evalkit-v1.md) 为准。 |
| Decorators / Registry | `@dataset`, `@test`, `@evaluator`, `@metric`, `@aggregator`; registry conflict detection; EntryPoints discovery | 装饰后函数保持原样可直接调用。 |
| Hashing / locking | Canonical JSON + source/file SHA256（大文件分片）；strict lock 重算 digest | 篡改 `ArtifactRef.digest` 必须 fail-closed。 |
| Runtime | Runner protocol; LocalRunner, MultiprocessingRunner; SlurmRunner in separate package | 幂等键 `(run_id, sample_id, test_digest)`；跨 Runtime 组件指纹一致。 |
| Ledger | RunManifest persistence, ExecutionRecord cache, `re_eval`, multi-seed comparison | `re_eval` 复用落盘 ExecutionRecord，不重新执行 Test。 |
| CLI | `evalkit run`, `re-eval`, `compare`, `verify` | 行为由后续 CLI task 细化。 |
| Plugins | `rag_qa` and `ie` output contracts; `runtime_slurm` adapter | 插件不得被 `core` 引用。 |

## Acceptance conditions

- AC-1: 同一个 Dataset 可被两个不同 Test 复用且共用同一 ArtifactRef — verified by architecture-gates contract suite（计划位于 tests/contract 契约测试，下同）。
- AC-2: 同一个 Test 可搭配不同 Dataset 执行 — verified by architecture-gates contract suite。
- AC-3: 同一个 ExecutionRecord 集合可被不同版本 Evaluator 免推理 `re_eval` — verified by architecture-gates contract suite。
- AC-4: 更换或升级 Metric 不需要重新执行 Test — verified by architecture-gates contract suite。
- AC-5: 注册 Dataset v2 不改变已锁定 Manifest 中对 v1 的引用 — verified by architecture-gates contract suite。
- AC-6: `ArtifactRef.digest` 被篡改时强制报错（Fail-Closed）— verified by tamper-rejection test。
- AC-7: 相同组件版本在 Local 与 Slurm Runtime 下生成一致的组件指纹 — verified by cross-runtime fingerprint test。
- AC-8: AST 静态扫描确认 `core` 无任何 rag_qa、ie、plugins、slurm 业务依赖 — verified by core-purity AST test。

## Out of scope

- V2/V3 的 `agent`、`multimodal_doc`、Judge 偏置校准插件、Registry 服务、Web 对比面板、鉴权与跨团队回归门禁——仅作为演进路线，不得破坏 V1 核心契约。
- 初始化阶段不实现 PR-1 至 PR-4 的代码、测试或 CI。
- 闭源 API 漂移与 GPU 算子非确定性的比特级复现承诺。

## Open questions

- V1.0 基线尚无正式批准记录（owner approval record pending）。
- PR-1 的 Python 版本、包管理方式与测试/lint 工具链待 PR-1 设计确定并写入 `AGENTS.md`。
