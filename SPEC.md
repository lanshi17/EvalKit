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
- 运行时：Runner 协议 + LocalRunner / MultiprocessingRunner；以 `(run_id, sample_id, test_digest, sample_fingerprint)` 为幂等键支持中断后续跑；SlurmRunner 作为独立扩展包接入，不改变 RunManifest。`LocalRunner` 线程超时只记录 `status="timeout"`、不保证取消后台副作用（硬超时使用 `MultiprocessingRunner`）。执行时显式向 LocalRunner/MultiprocessingRunner 传递 `RunManifest.seed`，并按 `(seed, sample_id)` 确定性派生 per-sample seed；接受 `seed`/`sample_seed` 参数的 test 会收到注入值，执行期间可通过 `current_seed_context()` 读取 `seed`/`sample_seed`，内置 RAG/IE adapter 会把 seed 传给声明 seed 参数的 target（或标记 `__evalkit_seed_consumed__ = true` 的 target）；旧 `(sample, target)` 签名保持兼容。运行摘要/CLI 输出以 `seed_consumed` 标明是否消费 seed（未声明消费或旧签名 test/target 为 `false`）。
- Target 组件：`@target` 把 target adapter 工厂注册为锁定组件（`ComponentKind="target"`），工厂在构造时接收可选运行时配置（CLI `--config` / `run_benchmark(target_config=...)` / `resolve_target(config=...)`）并返回传给 test 的 target 对象；装饰器 `config=` 仅作为锁定配置进入 metadata 与 `ArtifactRef.digest`，不合并进运行时配置。`call_target_builder`/`resolve_target` 位于 `evalkit.core.targets` 并由 `evalkit`/`evalkit.core` 导出；工厂仅在签名含名为 `config` 的参数（位置、仅位置或 keyword-only）或 `**kwargs` 时接收运行时配置，其他位置参数不被填充，无法满足的必需参数抛 `SchemaError`。`resolve_target(component, registry=..., strict_lock=..., config=...)` 返回 `(target, ComponentRecord)`；`resolve_component` 的规范位置为 `evalkit.core.registry`（导出在 `__all__`），`evalkit.core.runner` 保留同一函数的兼容 re-export。声明式 Benchmark 可选 `target: ArtifactRef`，`run_benchmark` 在推理前以 strict lock 解析并构造 target；`RunManifest.target` 记录锁定 target ref（legacy 脚本命名空间 target 为 `null`），未显式提供 `target_fingerprint` 且 target 无显式指纹协议时以 target ref digest 作为指纹。CLI `evalkit run` 支持 `--target`/`--target-version`，并可从 `--plugin` 前缀、脚本内 `@target` 组件或唯一发现的 target 组件解析；legacy `--script` 命名空间 `target`/`TARGET`/`build_target(config)`/`make_target(config)` 在非 plugin 且未指定 `--target-version` 时优先，否则作为兼容回退。`strict_lock` 的 `verify` 同时要求 `manifest.target`（非空时）可解析并重算 digest。
- 运行时配置：`@dataset` 与 `@target` 工厂共用运行时配置协议（仅名为 `config` 的参数或 `**kwargs` 接收；其他位置参数不填充，无法满足的必需参数抛 `SchemaError`；共享实现位于 `evalkit/core/factories.py`）。`BenchmarkSpec` 与 `RunManifest` 支持可选 `dataset_config`/`target_config` 映射（默认 `null`，`schema_version` 保持 `1.0.0`，旧 manifest 可加载）；`eval_run`/`run_benchmark` 接受同名参数，显式调用参数（包括 CLI `--config`）覆盖 Benchmark 声明，`None` 回退声明值；`RunManifest` 记录生效配置并纳入 manifest identity，`re_eval` 通过 `model_copy` 保留。`@dataset` 工厂可通过 `dataset_config` 注入 samples，不再依赖 `ContextVar`/环境变量。
- 外部资源锁定：`ResourceRef`（`resource_id`、非空 `version`、无绝对路径/`.`/`..` 段的相对 POSIX `path`、`sha256` `digest`、`schema_version`）声明于 `BenchmarkSpec.resources` 与 `RunManifest.resources`（默认 `[]`）。`resolve_resource(ref, base_dir=...)` 校验路径 containment（含 symlink 解析）、要求常规文件并校验 SHA-256：缺失抛 `ArtifactNotFoundError`、摘要不符抛 `DigestMismatchError`、路径越界/非法 ref 抛 `SchemaError`；重复 `resource_id` 冲突与无法解析的资源 fail-closed。`run_benchmark`/`eval_run` 在推理前解析并记录资源，strict `verify` 重校验（`allow_unresolved` 仅跳过缺失文件，不豁免摘要不符）；路径默认相对进程 cwd，或由 `resource_base_dir` / CLI `--resource-base-dir` 指定。
- 标准 Target 协议：`Target` 协议定义 `predict(sample: SampleView) -> Mapping[str, Any]`；`SampleView` 公开属性与映射访问（`sample_id`/`input`/`reference`/`metadata`）。`predict_with_target(target, sample, *, seed=None, sample_seed=None)` 优先调用 `target.predict`，否则回退可调用 target；仅向声明 `seed`/`sample_seed` 的目标方法转发 seed；非映射/异步预测抛 `SchemaError`；保留键 `usage`/`trace` 原样交由 runner 处理。内置通用 test 组件 `target_predict@1.0.0` 通过 `builtin_target_test_ref()` 获取锁定 ref、`register_builtin_target_test(registry)` 注册（CLI registry 自动注册），测试函数读取 `current_seed_context()` 并向目标转发 seed；seed 上下文辅助位于 `evalkit/core/seeds.py`，`evalkit.core.runner` 保留兼容 re-export，`target_consumes_seed` 同时检查 `predict` 方法；target 指纹协议保持 `__evalkit_fingerprint__`/`fingerprint`/ref digest 回退。
- 账本：RunManifest 持久化、ExecutionRecord 缓存、`re_eval` 免推理重评分、多 seed 聚合对比与 95% 统计区间（`ci95_low`/`ci95_high`，基于 t 分布；单 run 使用样本分数，多 run 使用 seed 均值）。
- 可追溯边界：承诺审计可追溯与依赖锁定；对闭源 API 漂移与 GPU 非确定性通过多 seed 统计区间管理，不承诺比特级复现。
- 接口双轨：同一 Registry 同时承接 Python 装饰器与 YAML/JSON 声明式 Benchmark；EntryPoints 插件自动发现并检测冲突。声明式 Benchmark 通过显式 `ArtifactRef` 锁定 dataset/test/evaluators/metrics/aggregator，并由 `load_benchmark` / `run_benchmark` 加载执行；CLI 支持 `evalkit run --benchmark`。
- CLI：`evalkit run`、`re-eval`、`compare`、`verify`。
- V1 官方插件：`rag_qa`（retrieval_only / generation_only / e2e；输出含 answer、contexts、citations，可选 `usage: dict[str, float]`；核心指标含 context_recall@k、faithfulness、answer_correctness、citation_precision、`latency_ms`、`token_usage`）与 `ie`（NER、关系、属性、嵌套 JSON 结构化抽取；输出含 entities、relations、structured_data；显式锁定别名映射 ArtifactRef）。
- 自定义聚合：`@aggregator` 组件接收有效 `score` 列表并返回标量或 `{"score": ..., "details": ...}`；未指定时按 `MetricSpec.aggregation`（mean / weighted_mean / micro_f1 / macro_f1）与 `missing_policy`（skip / zero / nan / error）聚合；`compare`/`summary` 与 `Report` 使用同一聚合语义。`weighted_mean` 缺 weight、`micro_f1` 缺 `tp/fp/fn` 时 fail-closed 为聚合 `error`，不静默回退 mean。`mean`/`macro_f1` 对纳入样本的有效 `score` 做等权平均（合法 `0.0` 同样计入）；不适用样本须由指标返回 `skipped`/`score=None`，pooled 统计通过自定义 `@aggregator` 或 `micro_f1`/`details` 聚合表达。
- 组件摘要：装饰器支持 `config=`（`@aggregator` options 作为 config），`sha256_callable(func, config=...)` 将配置并入 digest，注册/解析/校验按 metadata config 重算；`MetricResult` 解析按 `MetricSpec.value_range` 与非有限值校验并给出 sample/metric 定位的 `SchemaError`。
- 严格校验与错误门禁：`strict_lock` 的 `verify` 要求 manifest 每个 dataset/test/evaluator/metric（及 report aggregator）在 registry 可解析并重算 digest，否则失败；`--allow-unresolved` / `allow_unresolved=True` 显式允许离线核验。账本完整性检查默认 fail-closed：`strict_lock` 下 run 目录缺少或不可读（含读取/JSON 解析失败）的 `integrity.json`、结构畸形（payload 或 `files` 非对象）的记录以及覆盖文件摘要不匹配都必须抛 `DigestMismatchError`，不得静默跳过；仅显式 `allow_missing_integrity=True` / CLI `--allow-missing-integrity` 才允许对缺失/不可读记录降级为告警并在结果中标记 `integrity_checked: false`（结构畸形与摘要不匹配不得豁免）。存在 `error` metric 时 CLI `run`/`re-eval` 默认非零退出、`verify` 默认拒绝，`--allow-metric-errors` / `allow_metric_errors=True` 显式放行。
- CLI 脚本与输出：`--script` 自动将脚本目录加入 `sys.path`；`--config`（JSON 文件或字符串）注入脚本 `CONFIG`、环境变量 `EVALKIT_CLI_CONFIG` 与 `build_target(config)`；`--summary-only` 省略逐样本 `metric_results` 并输出按 metric 的 `metric_summary`。`target` 指纹优先使用 `__evalkit_fingerprint__` / `fingerprint` 协议或显式 `target_fingerprint`，不可确定性指纹化对象 fail-closed。`RunManifest.env_digest` 仅覆盖运行时环境（Python/平台/machine）；依赖版本、git commit、PDF/解析器/Prompt/schema/HPO 等资产摘要必须写入显式 metadata/字段。

## Contracts

| Surface | Contract | Notes |
| --- | --- | --- |
| Core schemas | Pydantic v2 models: `ArtifactRef`, `ResourceRef`, `Sample`, `SampleView`, `ExecutionRecord`（含 `sample_fingerprint`）, `EvaluationRecord`（可选 `usage` / `latency_ms` / `metadata`）, `MetricSpec`（`value_range` 有限且 low<=high）, `MetricResult`, `MetricReport`, `Report`, `RunManifest`（含 `dataset_content_digest`、可选 `target`/`dataset_config`/`target_config`/`resources`）; schema_version 1.0.0 | 字段定义以 [ARCH-001](docs/architecture/ARCH-001-evalkit-v1.md) 为准。 |
| Declarative Benchmark | `BenchmarkSpec` + `load_benchmark` / `run_benchmark`；JSON/YAML 仅接受锁定 `ArtifactRef` 与 `ResourceRef`，`strict_lock` 必须为 true；可选 `target` 锁定 target adapter、`dataset_config`/`target_config` 运行时配置、`resources` 外部资源锁定 | 执行前 strict 校验 target/aggregator/metric refs 与 resources 摘要；声明的 `metrics` 与 evaluator metadata 一致，省略时推导；显式调用参数覆盖声明配置。 |
| Decorators / Registry | `@dataset`, `@test`, `@target`, `@evaluator`, `@metric`, `@aggregator`（均支持 `config=`）; `resolve_component` in registry; registry conflict detection; EntryPoints discovery | 装饰后函数保持原样可直接调用；`@dataset`/`@target` 工厂共享运行时配置协议（`config`/`**kwargs`）；`@target` 的 `config=` 仅参与 digest；`@aggregator` 通过 registry 解析；config/options 参与 digest；内置 `target_predict` test 由 CLI registry 自动注册。 |
| Hashing / locking | Canonical JSON + source/file SHA256（大文件分片）+ config 合并摘要；strict lock 重算 digest | 篡改 `ArtifactRef.digest` 必须 fail-closed；不可确定性 target 指纹 fail-closed。 |
| Runtime | Runner protocol; LocalRunner, MultiprocessingRunner; SlurmRunner in separate package | 幂等键 `(run_id, sample_id, test_digest)`；跨 Runtime 组件指纹一致。 |
| Ledger | RunManifest persistence, ExecutionRecord cache, `re_eval`, multi-seed comparison, Report persistence | `re_eval` 复用落盘 ExecutionRecord，不重新执行 Test；`report.json` 进入 integrity 校验；strict 校验要求 `integrity.json` 存在；`compare` 复用 MetricSpec/aggregator 语义。 |
| CLI | `evalkit run`（含 `--benchmark`, `--plugin`, `--target`/`--target-version`, `--config`, `--resource-base-dir`, `--timeout-s`, `--summary-only`, `--allow-metric-errors`）, `re-eval`, `compare`, `verify`（含 `--strict-lock`, `--allow-unresolved`, `--allow-metric-errors`, `--allow-missing-integrity`, `--resource-base-dir`） | 脚本目录自动入 `sys.path`；`--plugin`/`@target`/Benchmark `target` 可解析 target 组件而无需 `--script`；`--config` 同时作为 dataset/target 运行时配置覆盖 Benchmark 声明；`--timeout-s` 设置逐样本执行超时并写入 runtime config digest；metric error 默认非零退出；verify 始终 strict 且接受 `--strict-lock`，缺失 integrity 默认非零，显式豁免标记 `integrity_checked=false`。 |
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
- AC-17: `strict_lock` 校验在 `integrity.json` 缺失或不可读时默认 fail-closed 抛 `DigestMismatchError`（即使文件已被篡改或显式 `allow_unresolved`/`--allow-unresolved`），CLI `verify` 返回非零；仅显式 `allow_missing_integrity`/`--allow-missing-integrity` 允许降级告警并标记 `integrity_checked: false`；文档提供可直接执行的 verify 示例并说明多 seed 输出字段、Benchmark `target_fingerprint` 与 `mean`/`skipped`/pooled 聚合口径 — verified by V1.2 integrity contract/e2e tests 与文档检查。
- AC-18: LocalRunner/MultiprocessingRunner 显式接收 `RunManifest.seed` 并注入 `seed`/`sample_seed`（按 `(seed, sample_id)` 确定性派生），内置 RAG/IE adapter 透传给 target，执行上下文暴露 `current_seed_context()`，旧签名 test 与旧 Runner `_dispatch` 子类保持兼容且摘要/CLI 标记 `seed_consumed: false`；`env_digest` 边界在 AGENTS/SPEC 中明确 — verified by V1.2 seed contract/e2e tests 与文档检查。
- AC-19: `@target` 工厂可通过 `ComponentRegistry`/`evalkit.components` entry points 注册为 `target` 组件；声明式 Benchmark 可声明锁定 `target` ref 并在 `run_benchmark`/CLI 中构造 target、写入 `RunManifest.target`、记录 target digest 指纹；CLI `evalkit run --benchmark ... --plugin ...` 与 `evalkit run --plugin ...` 可在无 `--script` 时解析 target，`strict_lock` 的 `verify` 重算 target ref digest，缺失/篡改 fail-closed；legacy `--script` target/build_target 路径保持兼容 — verified by target component contract/e2e tests 与文档检查。
- AC-20: `resolve_component` 归属 `evalkit.core.registry` 且 `evalkit.core.runner` 保留兼容 re-export；`call_target_builder` 仅向名为 `config` 的参数或 `**kwargs` 传递运行时配置，其他必需参数 fail-closed 抛 `SchemaError`；`@target(config=...)` 仅参与 digest/锁定身份，不合并运行时配置；CLI target 解析优先级由表驱动测试覆盖 — verified by target/CLI contract/e2e tests 与文档检查。
- AC-21: `BenchmarkSpec`/`RunManifest` 支持可选 `dataset_config`/`target_config`，`eval_run`/`run_benchmark` 支持同名参数且显式参数（CLI `--config`）覆盖声明值；`@dataset` 工厂通过共享 `config`/`**kwargs` 协议接收运行时配置并可注入 samples；配置写入 manifest 且旧 manifest 可加载 — verified by runtime config contract/e2e tests 与文档检查。
- AC-22: `ResourceRef` 声明式锁定外部资源（路径/版本/SHA-256），`BenchmarkSpec`/`RunManifest` 记录 `resources`；`resolve_resource` 与运行前校验对缺失、摘要不符、路径越界、重复 `resource_id` fail-closed；strict `verify` 重校验资源摘要（`allow_unresolved` 仅跳过缺失） — verified by resource contract/e2e tests 与文档检查。
- AC-23: 标准 `Target` 协议与 `SampleView` 公开；`predict_with_target`/内置 `target_predict@1.0.0` test 组件统一 sample 访问、seed 转发（含 `target_consumes_seed` 检查 `predict`）、`usage`/`trace` 保留与错误 fail-closed；CLI registry 注册内置测试组件 — verified by target protocol contract/e2e tests 与文档检查。

## Out of scope

- V2/V3 的 `agent`、`multimodal_doc`、Judge 偏置校准插件、Registry 服务、Web 对比面板、鉴权与跨团队回归门禁——仅作为演进路线，不得破坏 V1 核心契约。
- 初始化阶段不实现 PR-1 至 PR-4 的代码、测试或 CI。
- 闭源 API 漂移与 GPU 算子非确定性的比特级复现承诺。

## Open questions

- V1.0 基线尚无正式批准记录（owner approval record pending）。
- PR-1 的 Python 版本、包管理方式与测试/lint 工具链待 PR-1 设计确定并写入 `AGENTS.md`。
