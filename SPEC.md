# SPEC-001 — EvalKit V1 evaluation framework baseline

Status: draft (owner-supplied V1.0 baseline; recorded approval pending)
Related: ARCH-001, TASK-001

## Intent

EvalKit 是面向多项目复用的通用 AI 评测框架，支持 LLM、RAG、信息抽取，并可通过插件扩展到 Agent、多模态文档与微调评测。它提供双模体验：探索模式用单文件脚本与装饰器快速迭代并自动计算指纹，归档模式强制锁定 SemVer 与 SHA256 Digest，任何不匹配立即失败。`core` 保持零领域硬编码，业务逻辑通过独立插件或扩展包接入。

## Behavior

- 探索模式（`strict_lock=False`，默认）：单文件 Python 脚本配合 `@dataset`、`@test`、`@evaluator`、`@metric`、`@aggregator` 装饰器；被装饰函数保持原样可直接调用；自动计算并落盘 Manifest。
- 归档模式（`strict_lock=True` 或 YAML/JSON Benchmark）：加载任何 `ArtifactRef` 强制重算 sha256，不匹配抛 `DigestMismatchError`；禁止静默回退 `latest`。声明式 Benchmark 固定使用 strict lock；声明的 metrics 必须与 evaluator metadata 一致（省略时由 metadata 推导）；重复 seeds 与非有限 metric score 均 fail-closed/fail-soft 隔离。
- 标准数据流：`Dataset` → `Sample` → `[Test]` → `ExecutionRecord` → `EvaluationRecord` → `[Evaluator / Metric]` → `MetricResult` → `[Aggregator]` → `Report`。`ExecutionRecord` 落盘缓存以支持免推理 `re_eval`。`EvaluationRecord` 透传执行的 `usage` 与 `latency_ms` 供指标读取；`Report` 落盘为 `report.json` 并纳入 ledger integrity。
- 内容锁定：`RunManifest.dataset_content_digest` 锁定样本内容（`sample_id`/`input`/`reference`/`metadata`），`ExecutionRecord.sample_fingerprint` 锁定 `input`+`reference`；断点复用要求 test digest 与 sample fingerprint 同时匹配，`strict_lock` 的 `verify` 重算并校验二者，同一 `run_id` 下内容变化则 manifest 身份冲突 fail-closed。`Sample.metadata` 进入持久化 `EvaluationRecord.metadata` 并可供 Evaluator 读取。
- 脏样本隔离：`ExecutionRecord.status` 为 `failed` 或 `timeout` 时，Evaluator 默认返回 `MetricResult(status="skipped", score=None)`，不混入有效样本均值。
- 运行时：Runner 协议 + LocalRunner / MultiprocessingRunner；以 `(run_id, sample_id, test_digest, sample_fingerprint)` 为幂等键支持中断后续跑；SlurmRunner 作为独立扩展包接入，不改变 RunManifest。`LocalRunner` 线程超时只记录 `status="timeout"`、不保证取消后台副作用（硬超时使用 `MultiprocessingRunner`）。
- 账本：RunManifest 持久化、ExecutionRecord 缓存、`re_eval` 免推理重评分、多 seed 聚合对比与 95% 统计区间（`ci95_low`/`ci95_high`，基于 t 分布；单 run 使用样本分数，多 run 使用 seed 均值）。
- 可追溯边界：承诺审计可追溯与依赖锁定；对闭源 API 漂移与 GPU 非确定性通过多 seed 统计区间管理，不承诺比特级复现。
- 接口双轨：同一 Registry 同时承接 Python 装饰器与 YAML/JSON 声明式 Benchmark；EntryPoints 插件自动发现并检测冲突。声明式 Benchmark 通过显式 `ArtifactRef` 锁定 dataset/test/evaluators/metrics/aggregator，并由 `load_benchmark` / `run_benchmark` 加载执行；CLI 支持 `evalkit run --benchmark`。
- CLI：`evalkit run`、`re-eval`、`compare`、`verify`。
- V1 官方插件：`rag_qa`（retrieval_only / generation_only / e2e；输出含 answer、contexts、citations，可选 `usage: dict[str, float]`；核心指标含 context_recall@k、faithfulness、answer_correctness、citation_precision、`latency_ms`、`token_usage`）与 `ie`（NER、关系、属性、嵌套 JSON 结构化抽取；输出含 entities、relations、structured_data；显式锁定别名映射 ArtifactRef）。
- 自定义聚合：`@aggregator` 组件接收有效 `score` 列表并返回标量或 `{"score": ..., "details": ...}`；未指定时按 `MetricSpec.aggregation`（mean / weighted_mean / micro_f1 / macro_f1）与 `missing_policy`（skip / zero / nan / error）聚合；`compare`/`summary` 与 `Report` 使用同一聚合语义。`weighted_mean` 缺 weight、`micro_f1` 缺 `tp/fp/fn` 时 fail-closed 为聚合 `error`，不静默回退 mean。
- 组件摘要：装饰器支持 `config=`（`@aggregator` options 作为 config），`sha256_callable(func, config=...)` 将配置并入 digest，注册/解析/校验按 metadata config 重算；`MetricResult` 解析按 `MetricSpec.value_range` 与非有限值校验并给出 sample/metric 定位的 `SchemaError`。
- 严格校验与错误门禁：`strict_lock` 的 `verify` 要求 manifest 每个 dataset/test/evaluator/metric（及 report aggregator）在 registry 可解析并重算 digest，否则失败；`--allow-unresolved` / `allow_unresolved=True` 显式允许离线核验。存在 `error` metric 时 CLI `run`/`re-eval` 默认非零退出、`verify` 默认拒绝，`--allow-metric-errors` / `allow_metric_errors=True` 显式放行。
- CLI 脚本与输出：`--script` 自动将脚本目录加入 `sys.path`；`--config`（JSON 文件或字符串）注入脚本 `CONFIG`、环境变量 `EVALKIT_CLI_CONFIG` 与 `build_target(config)`；`--summary-only` 省略逐样本 `metric_results` 并输出按 metric 的 `metric_summary`。`target` 指纹优先使用 `__evalkit_fingerprint__` / `fingerprint` 协议或显式 `target_fingerprint`，不可确定性指纹化对象 fail-closed。

## Contracts

| Surface | Contract | Notes |
| --- | --- | --- |
| Core schemas | Pydantic v2 models: `ArtifactRef`, `Sample`, `ExecutionRecord`（含 `sample_fingerprint`）, `EvaluationRecord`（可选 `usage` / `latency_ms` / `metadata`）, `MetricSpec`（`value_range` 有限且 low<=high）, `MetricResult`, `MetricReport`, `Report`, `RunManifest`（含 `dataset_content_digest`）; schema_version 1.0.0 | 字段定义以 [ARCH-001](docs/architecture/ARCH-001-evalkit-v1.md) 为准。 |
| Declarative Benchmark | `BenchmarkSpec` + `load_benchmark` / `run_benchmark`；JSON/YAML 仅接受锁定 `ArtifactRef`，`strict_lock` 必须为 true | 执行前 strict 校验 aggregator/metric refs；声明的 `metrics` 与 evaluator metadata 一致，省略时推导。 |
| Decorators / Registry | `@dataset`, `@test`, `@evaluator`, `@metric`, `@aggregator`（均支持 `config=`）; registry conflict detection; EntryPoints discovery | 装饰后函数保持原样可直接调用；`@aggregator` 通过 registry 解析；config/options 参与 digest。 |
| Hashing / locking | Canonical JSON + source/file SHA256（大文件分片）+ config 合并摘要；strict lock 重算 digest | 篡改 `ArtifactRef.digest` 必须 fail-closed；不可确定性 target 指纹 fail-closed。 |
| Runtime | Runner protocol; LocalRunner, MultiprocessingRunner; SlurmRunner in separate package | 幂等键 `(run_id, sample_id, test_digest)`；跨 Runtime 组件指纹一致。 |
| Ledger | RunManifest persistence, ExecutionRecord cache, `re_eval`, multi-seed comparison, Report persistence | `re_eval` 复用落盘 ExecutionRecord，不重新执行 Test；`report.json` 进入 integrity 校验；`compare` 复用 MetricSpec/aggregator 语义。 |
| CLI | `evalkit run`（含 `--benchmark`, `--config`, `--summary-only`, `--allow-metric-errors`）, `re-eval`, `compare`, `verify`（含 `--allow-unresolved`, `--allow-metric-errors`） | 脚本目录自动入 `sys.path`；metric error 默认非零退出。 |
| Plugins | `rag_qa` and `ie` output contracts; `runtime_slurm` adapter | 插件不得被 `core` 引用；RAG 默认 evaluator 输出含 `latency_ms` 与 `token_usage`。 |

## Acceptance conditions

- AC-1: 同一个 Dataset 可被两个不同 Test 复用且共用同一 ArtifactRef — verified by architecture-gates contract suite（计划位于 tests/contract 契约测试，下同）。
- AC-2: 同一个 Test 可搭配不同 Dataset 执行 — verified by architecture-gates contract suite。
- AC-3: 同一个 ExecutionRecord 集合可被不同版本 Evaluator 免推理 `re_eval` — verified by architecture-gates contract suite。
- AC-4: 更换或升级 Metric 不需要重新执行 Test — verified by architecture-gates contract suite。
- AC-5: 注册 Dataset v2 不改变已锁定 Manifest 中对 v1 的引用 — verified by architecture-gates contract suite。
- AC-6: `ArtifactRef.digest` 被篡改时强制报错（Fail-Closed）— verified by tamper-rejection test。
- AC-7: 相同组件版本在 Local 与 Slurm Runtime 下生成一致的组件指纹 — verified by cross-runtime fingerprint test。
- AC-8: AST 静态扫描确认 `core` 无任何 rag_qa、ie、plugins、slurm 业务依赖 — verified by core-purity AST test。
- AC-9: YAML/JSON 声明式 Benchmark 仅接受显式锁定 `ArtifactRef`，digest 不匹配或 `strict_lock=false` 时 fail-closed；CLI `--benchmark` 可执行 — verified by V1 completion contract/e2e tests。
- AC-10: `MetricResult` 经 `@aggregator` 或 `MetricSpec.aggregation` 聚合为持久化 `Report`，脏样本按 `missing_policy` 隔离 — verified by V1 completion contract tests。
- AC-11: 多 seed 对比输出 95% 统计区间，且不破坏既有 `mean`/`std`/`ok_count`/`skipped_count` 字段 — verified by V1 completion contract tests。
- AC-12: `rag_qa` 默认 evaluator 输出 `latency_ms` 与 `token_usage`，`usage` 从 Test 输出透传到 `ExecutionRecord`/`EvaluationRecord`，并在 `re_eval` 中复用 — verified by V1 completion e2e tests。
- AC-13: `RunManifest.dataset_content_digest` 与 `ExecutionRecord.sample_fingerprint` 锁定输入/参考内容，断点复用与 strict `verify` 校验，内容变更 fail-closed — verified by V1.1 contract tests。
- AC-14: strict `verify` 要求 manifest 引用可解析并重算 digest；`--allow-unresolved` 显式放行离线核验，未放行时缺失组件失败 — verified by V1.1 contract/e2e tests。
- AC-15: `compare`/`summary` 与 `Report` 共用 `MetricSpec.aggregation`/`missing_policy`/自定义 aggregator 语义；`MetricSpec.value_range` 校验产生含 sample/metric 定位的错误 — verified by V1.1 contract tests。
- AC-16: 组件 `config`/options 参与 digest；`Sample.metadata` 持久化到 `EvaluationRecord` 并对 evaluator 可见；CLI 脚本目录与 `--config` 可用；`error` metric 默认阻断 CLI/verify 退出 — verified by V1.1 contract/e2e tests。

## Out of scope

- V2/V3 的 `agent`、`multimodal_doc`、Judge 偏置校准插件、Registry 服务、Web 对比面板、鉴权与跨团队回归门禁——仅作为演进路线，不得破坏 V1 核心契约。
- 初始化阶段不实现 PR-1 至 PR-4 的代码、测试或 CI。
- 闭源 API 漂移与 GPU 算子非确定性的比特级复现承诺。

## Open questions

- V1.0 基线尚无正式批准记录（owner approval record pending）。
- PR-1 的 Python 版本、包管理方式与测试/lint 工具链待 PR-1 设计确定并写入 `AGENTS.md`。
