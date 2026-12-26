# ARCH-001 — EvalKit V1.0 Architecture Baseline

Status: draft (owner-supplied V1.0 design baseline; recorded approval pending)
Related: SPEC-001, TASK-001
Captured: 2026-12-19 from the owner-provided final design baseline.

本文是后续 Coding Agent 的唯一架构基线与实施契约。它保留 V1.0 设计中的 8 层架构、跨项目通用底座、装饰器快速实验糖、强 Schema 契约与可执行验收门禁。

## 1. 项目定位与核心原则

- 定位：面向多项目复用的通用 AI 评测框架（支持 LLM、RAG、信息抽取，后续插件化扩展 Agent、多模态文档与微调评测）。
- 双模体验（核心设计）：
  - 探索模式（默认 `strict_lock=False`）：单文件 Python 脚本 + 装饰器（`@dataset` / `@test` / `@evaluator` / `@metric`），自动计算指纹并落盘 Manifest，改完代码秒跑，方便快速实验设计。
  - 归档模式（`strict_lock=True` 或 YAML Benchmark）：强制锁定 SemVer + SHA256 Digest，任何组件哈希不匹配立即抛错阻断，禁止静默回退 `latest`。
- 通用性红线：`core` 零领域硬编码。所有业务逻辑（RAG、信息抽取、Slurm 作业模板）均以独立插件或扩展包接入。

## 2. 总体目录结构（精简、无空壳）

```text
evalkit/
├── pyproject.toml
├── core/                         # 【纯净内核：禁止出现任何领域词】
│   ├── contracts.py              # Pydantic v2 核心数据流与 Manifest 契约
│   ├── benchmark.py              # YAML/JSON 声明式 Benchmark 加载、锁定校验与执行
│   ├── decorators.py             # @dataset, @test, @evaluator, @metric, @aggregator
│   ├── factories.py              # 组件工厂运行时配置调用协议（config/config=/**kwargs）
│   ├── paths.py                  # 项目根/数据/报告/输出路径 API 与项目上下文
│   ├── project_checks.py         # 项目布局、git 边界、配置路径与迁移诊断
│   ├── resources.py              # ResourceRef 解析、路径 containment 与 SHA-256 校验
│   ├── seeds.py                  # seed 上下文与 seed 参数转发辅助
│   ├── discovery.py              # collect_components / register_components 公共发现 API
│   ├── store.py                  # ContentAddressedStore 内容寻址存储与 pin 校验
│   ├── registry.py               # 统一注册表 + EntryPoints 插件自动发现 + 冲突检测 + resolve_component
│   ├── hashing.py                # Canonical JSON + 源码/文件 SHA256（大文件分片）
│   ├── runner.py                 # Runner 协议 + LocalRunner / MultiprocessingRunner
│   ├── targets.py                # target 工厂构造、Target 协议、predict_with_target、内置 target_predict 与 resolve_target
│   ├── ledger.py                 # Manifest 持久化、ExecutionRecord 缓存、re_eval 重评分、统计对比、run_health/prune
│   ├── stats.py                  # paired_t_test / paired_bootstrap / Holm-BH p 值校正
│   ├── plan.py                   # PlanSpec/StageSpec/ExperimentSpec/ContrastSpec/GateSpec 与矩阵展开/校验
│   ├── report.py                 # MetricResult → [Aggregator] → Report 聚合与持久化
│   └── errors.py                 # SchemaError, DigestMismatchError, RegistryConflictError
├── runtime_slurm/                # 【独立算力扩展包】SlurmRunner（sbatch/squeue/scancel/Job Array）
├── plugins/                      # 【V1 官方领域插件，后续新项目按同规范新增】
│   ├── rag_qa/                   # RAG 知识问答评测插件
│   └── ie/                       # 信息抽取评测插件
├── cli/
│   ├── init_templates.py         # 项目脚手架模板
│   └── main.py                   # evalkit run / re-eval / compare / verify / validate / lock / doctor / paths / migrate
└── tests/
    ├── contract/                 # 【CI 铁律】8 条通用架构门禁 + Core AST 零依赖检查
    └── e2e/                      # RAG + IE 端到端冒烟测试
```

跨项目复用方式：外部新项目（如多智能体、文献挖掘、GraphRAG 抽取）直接 `pip install -e evalkit`，通过 `pyproject.toml` 的 `entry_points` 注册自定义插件，无需修改 EvalKit 主仓库。

## 3. 核心数据流与强 Schema 契约

### 3.1 标准数据流

```text
Dataset ──▶ Sample ──▶ [Test] ──▶ ExecutionRecord ──▶ EvaluationRecord ──▶ [Evaluator / Metric] ──▶ MetricResult ──▶ [Aggregator] ──▶ Report
                                         │
                                  (落盘缓存，支持免推理 re_eval)
```

### 3.2 核心契约定义（core 的 contracts 模块）

```python
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field

Status = Literal["ok", "partial", "failed", "timeout"]
Direction = Literal["maximize", "minimize"]
MissingPolicy = Literal["nan", "zero", "skip", "error"]

class ArtifactRef(BaseModel):
    artifact_id: str = Field(pattern=r"^[a-z0-9_.-]+$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    schema_version: str = "1.0.0"

class Sample(BaseModel):
    sample_id: str
    input: dict[str, Any]
    reference: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

class ExecutionRecord(BaseModel):
    schema_version: str = "1.0.0"
    run_id: str
    sample_id: str
    test_ref: ArtifactRef
    sample_fingerprint: str | None = None  # input + reference 规范摘要
    status: Status
    prediction: dict[str, Any] = Field(default_factory=dict)
    trace_ref: str | None = None          # 外置 JSONL/Zstd 路径，防内存爆炸
    usage: dict[str, float] = Field(default_factory=dict)
    latency_ms: float | None = None
    error: dict[str, Any] | None = None

class EvaluationRecord(BaseModel):
    schema_version: str = "1.0.0"
    sample_id: str
    dataset_ref: ArtifactRef
    execution_ref: ArtifactRef
    input: dict[str, Any]
    reference: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)  # 来自 Sample.metadata
    prediction: dict[str, Any]
    status: Status
    usage: dict[str, float] = Field(default_factory=dict)  # 从 ExecutionRecord 透传
    latency_ms: float | None = None                        # 从 ExecutionRecord 透传

class MetricSpec(BaseModel):
    metric_id: str
    version: str
    direction: Direction
    value_range: tuple[float, float] = (0.0, 1.0)
    missing_policy: MissingPolicy = "skip"
    aggregation: Literal["mean", "micro_f1", "macro_f1", "weighted_mean"] = "mean"

class MetricResult(BaseModel):
    metric_ref: ArtifactRef
    sample_id: str
    status: Literal["ok", "skipped", "error"]
    score: float | None = None
    details: dict[str, Any] = Field(default_factory=dict)

class MetricReport(BaseModel):
    metric_ref: ArtifactRef
    aggregation: Literal["mean", "micro_f1", "macro_f1", "weighted_mean"]
    direction: Direction
    value: float | None = None
    status: Literal["ok", "skipped", "error"]
    sample_count: int = 0
    ok_count: int = 0
    skipped_count: int = 0
    error_count: int = 0
    aggregator_ref: ArtifactRef | None = None
    details: dict[str, Any] = Field(default_factory=dict)

class Report(BaseModel):
    schema_version: str = "1.0.0"
    run_id: str
    benchmark_id: str
    metrics: list[MetricReport] = Field(default_factory=list)

class RunManifest(BaseModel):
    run_id: str
    created_at: datetime
    seed: int
    benchmark_id: str
    dataset: ArtifactRef
    dataset_content_digest: str | None = None  # 样本内容规范摘要
    test: ArtifactRef
    target: ArtifactRef | None = None  # 锁定的 target adapter 组件引用
    evaluators: list[ArtifactRef]
    metrics: list[ArtifactRef]
    target_fingerprint: str               # 被测模型/端点/权重 revision 摘要
    runtime_name: Literal["local", "mp", "slurm"]
    runtime_config_digest: str
    env_digest: str
    judge_config: dict[str, Any] | None = None  # model_revision, prompt_digest, temperature
```

### 3.3 强制失败与降级语义

- 哈希强校验：归档模式下加载任何 `ArtifactRef` 强制重算 sha256，不匹配立即抛 `DigestMismatchError`。
- 脏样本隔离：`ExecutionRecord.status` 为 `failed` 或 `timeout` 时，Evaluator 默认返回 `MetricResult(status="skipped", score=None)`，不混入有效样本均值，防止污染统计显著性检验。
- 可追溯边界：`RunManifest` 承诺审计可追溯与依赖锁定；对于闭源 API 漂移与 GPU 算子非确定性，通过多 seed 统计区间管理，不承诺比特级复现。
- 执行元数据：Test 返回的保留键 `usage`（`dict[str, float]`）从 prediction 弹出并写入 `ExecutionRecord.usage`；Runner 记录 `latency_ms`，并在 `EvaluationRecord` 中透传，供领域指标读取。
- 统计区间：多 seed 对比在 `mean`/`std` 之上附加 95% 置信区间 `ci95_low`/`ci95_high`；多 run 使用 seed 均值与 t 分布临界值，单 run 使用样本分数，样本数不足 2 时为 `null`。
- 数据集内容锁定：`RunManifest.dataset_content_digest` 覆盖排序后的样本 `sample_id`/`input`/`reference`/`metadata`；`ExecutionRecord.sample_fingerprint` 覆盖 `input`+`reference`。断点复用键包含 `sample_fingerprint`；`strict_lock=True` 的 `verify` 重算二者并拒绝缺失或不匹配。同一 `run_id` 下数据集内容变化会因 manifest identity 冲突 fail-closed。
- 严格解析：`verify` 的 `strict_lock=True` 要求 manifest 中每个 dataset/test/target/evaluator/metric（以及 report 引用的 aggregator）都能在 registry 中解析并重算 digest；未解析默认失败，离线核验需显式 `allow_unresolved=True` 或 CLI `--allow-unresolved`。
- 账本完整性：`strict_lock=True` 的 `verify` 要求 run 目录存在 `integrity.json` 且覆盖 `_RUN_FILES`；记录缺失、不可读、结构畸形或摘要不匹配一律抛 `DigestMismatchError`（缺失不再静默跳过）；仅显式 `allow_missing_integrity=True` / `--allow-missing-integrity` 允许对缺失/不可读（含 JSON 解析失败）降级告警并标记 `integrity_checked=false`，结构畸形与摘要不匹配不可豁免；非 strict 读取保持兼容。
- 指标值约束：`MetricResult` 解析阶段按 `MetricSpec.value_range` 与非有限值约束校验，失败产生含 sample 与 metric 定位的 `SchemaError`，并作为样本级 metric error 隔离。
- 指标错误门禁：`error` 状态 `MetricResult` 或 `error` 状态 `MetricReport` 默认使 CLI `run`/`re-eval` 返回非零退出码、`verify` 拒绝；显式 `--allow-metric-errors` / `allow_metric_errors=True` 放行。
- 组件配置摘要：`sha256_callable(func, config=...)` 将规范 JSON 配置并入组件 digest；装饰器支持 `config=`（`@aggregator` 的 options 视为 config），注册/解析/校验都按 metadata 中的 config 重算，避免同源码不同配置共享 digest。
- 目标组件与指纹协议：`@target` 工厂注册为 `target` 组件，构造时接收可选运行时配置（CLI `--config` / `run_benchmark(target_config=...)`）；装饰器 `config=` 仅参与 metadata 与 component digest，不合并进运行时配置。工厂仅在签名含名为 `config` 的参数或 `**kwargs` 时接收运行时配置，其他位置参数不被填充，无法满足的必需参数抛 `SchemaError`。`call_target_builder`/`resolve_target` 位于 `evalkit.core.targets`；`resolve_component` 位于 `evalkit.core.registry`（`runner.py` 保留兼容 re-export）。`resolve_target` 返回 `(runtime target, ComponentRecord)`。声明式 Benchmark 可用锁定 `target: ArtifactRef`，使用组件时 `RunManifest.target` 记录该 ref；显式 `target_fingerprint` > `__evalkit_fingerprint__` / `fingerprint` > target ref digest > 可确定性对象摘要，不可确定性对象（如依赖 `repr` 内存地址）默认抛 `SchemaError`。legacy 脚本命名空间 `target`/`TARGET`/`build_target`/`make_target` 继续可用但 manifest target 为 `null`。CLI 解析优先级（Benchmark 锁定 target > 显式 `--target` > 非 plugin legacy > `@target` 组件 > legacy 回退；`--target-version` 跳过 legacy）由表驱动契约测试固定。
- 运行时配置：`@dataset` 与 `@target` 工厂共用 `evalkit.core.factories.call_factory` 协议（名为 `config` 的参数或 `**kwargs`；无法满足的必需参数抛 `SchemaError`）。`BenchmarkSpec`/`RunManifest` 可选 `dataset_config`/`target_config`（默认 `null`，`schema_version` 保持 `1.0.0`）；`eval_run`/`run_benchmark` 参数优先于 Benchmark 声明；配置写入 manifest 并进入 manifest identity，`re_eval` 保留。
- 外部资源：`ResourceRef`（`resource_id`、`version`、相对 POSIX `path`、`sha256` `digest`）声明于 `BenchmarkSpec.resources`/`RunManifest.resources`（默认 `[]`）；`evalkit.core.resources.resolve_resource` 强制路径 containment、常规文件与摘要校验（缺失 `ArtifactNotFoundError`、摘要不符 `DigestMismatchError`、越界/非法 `SchemaError`）；运行前解析并在 strict `verify` 重校验（`allow_unresolved` 仅跳过缺失）；默认相对 cwd 或 `resource_base_dir`/CLI `--resource-base-dir`。
- 标准 Target 协议：`Target` 协议定义 `predict(sample: SampleView) -> Mapping[str, Any]`，`SampleView` 提供属性+映射访问；`predict_with_target` 优先 `predict` 再回退可调用 target，仅转发目标声明接受的 `seed`/`sample_seed`，非映射/异步预测抛 `SchemaError` 并保留 `usage`/`trace` 键；内置 test 组件 `target_predict@1.0.0`（`builtin_target_test_ref`/`register_builtin_target_test`，CLI registry 自动注册）读取 `current_seed_context()` 并委派 `predict_with_target`；seed 辅助位于 `evalkit.core.seeds`（`runner.py` 兼容 re-export），`target_consumes_seed` 同时检查 `predict`。
- 富聚合与比较：`MetricSpec` 扩展 `weight_key`/`empty_policy`/`zero_denominator_policy`（默认保持历史行为）；`@aggregator` 按签名分派 `records`（`AggregatorRecord` 含 details/status/sample context）或 `scores`（`list[float]`）；`compare` 两 run 附加 `paired` 样本级 diff/CI；`build_report(..., evaluations=...)` 提供样本上下文。
- 资源组件与发现：`resources=` 元数据进入 `sha256_callable(..., resources=...)` 组件 digest 与 `RunManifest.resources`；`ResourceResolver` 提供 digest 级缓存与 `closure`；`collect_components`/`register_components` 提供公共发现/批量注册。
- Runner/远程扩展：`Runner` 支持 `max_retries`/`retry_backoff_s`/`cancel()`（本地线程协作取消、MP 终止进程，记录 `Cancelled`）；可选根模块 `evalkit/remote.py` 的 `HttpTarget` 实现标准 target 协议、preflight、幂等 request id、重试与失败分类，不进入 core 纯净边界。
- 治理 CLI 与存储：CLI 新增 `lock`/`validate`/`components`；可选 `evalkit.core.store.ContentAddressedStore` 提供 digest 寻址写入、读取校验、export/snapshot/pin/verify_pinned。
- 项目路径、布局校验与迁移（1.2.5）：`evalkit.core.paths`/`evalkit.paths` 提供 `ProjectPaths`、`project_root()`、`datasets_root()`、`reports_root()`、`outputs_root()`、`configs_root()`、`project_context()` 与 `resolve_project_path()`；解析顺序为显式 start → 活动 context → `EVALKIT_PROJECT_ROOT` → 最近 `evalkit.yaml` → cwd。`load_project()` 对清单/section 字符串插值 `${PROJECT_ROOT}`/`${DATASETS_ROOT}`/`${REPORTS_ROOT}`/`${OUTPUTS_ROOT}` 等标准变量（未知变量保持字面值）；`call_factory` 仅在工厂显式声明 `project_root`/`context` 参数时注入，且 `call_target_builder`/`resolve_target`/`eval_run`/`run_benchmark` 接受 `project_root=`。`evalkit validate --project` 与 `evalkit doctor` 输出 `status`/`diagnostics`/`summary`/`resolved_paths`/`components`/`dataset_content_digest` 等结构化 JSON，检查标准布局、配置路径、legacy/duplicate 数据目录、外部 symlink、`.gitignore`/git 跟踪与锁定 Benchmark 一致性；`evalkit paths`/`migrate` 提供标准目录职责说明和带冲突检查的 dry-run/apply 迁移，`init` 支持 `--dry-run`/`--adopt-existing` 与受控 `.gitignore`/`<project>/datasets/README.md` 模板。
- 目录资源集、数据内容锁定与组件别名（1.2.5）：`ResourceRef.files` + `ResourceFile` 表达目录级资源集合，`build_resource_set`/`resource_set_digest` 生成并校验逐文件与聚合摘要；`BenchmarkSpec.dataset_content_digest` 可由 `evalkit lock --content` 锁定并在 `lock --check`、`validate --benchmark`、`run_benchmark`/`eval_run` 中重算校验；`evalkit lock` 支持批量基准/目录与 `--project` judge_config 注入；装饰器 `aliases=` 与 `ComponentRegistry.register_alias` 提供历史 `ArtifactRef` 的弃用别名解析（发出 `DeprecationWarning` 且仍校验 digest）。
- Seed 贯通：`RunManifest.seed` 在 LocalRunner/MultiprocessingRunner 执行时显式传入，并以 `(seed, sample_id)` 确定性派生 per-sample seed；签名含 `seed`/`sample_seed` 的 test 收到注入值，执行上下文暴露 `current_seed_context()`，内置 RAG/IE adapter 将 seed 透传给声明参数的 target；旧 `_dispatch`/test 签名保持兼容；运行摘要/CLI 以 `seed_consumed` 标记是否声明消费 seed（未消费为 `false`）。
- `env_digest` 边界：`RunManifest.env_digest` 仅覆盖运行时环境（Python/平台/machine）；依赖版本、git commit、PDF/解析器/Prompt/schema/HPO 等资产摘要必须写入显式 metadata/字段，不能依赖 `env_digest`。

## 4. 交互接口：装饰器与声明式双轨制

同一套 Registry 同时接管 Python 装饰器与 YAML/JSON Benchmark。被装饰函数保持原样可直接调用，方便单测与断点调试。

```python
from evalkit import dataset, test, evaluator, metric, eval_run, re_eval

@dataset("my_rag_ds", version="1.0.0")
def load_data():
    return [{"sample_id": "s1", "input": {"question": "..."}, "reference": {"answer": "..."}}]

@test("rag_e2e", version="1.0.0")
def run_rag(sample, target):
    out = target.query(sample.input["question"])
    return {"answer": out.answer, "contexts": out.contexts, "citations": out.citations}

@metric("faithfulness", version="1.0.0", direction="maximize")
def faithfulness(record):
    return {"score": score_fn(record.input, record.prediction)}

@evaluator("rag_eval", version="1.0.0", metrics=[faithfulness])
def eval_rag(record):
    return [faithfulness(record)]

if __name__ == "__main__":
    # 1. 探索实验（自动指纹 + 多 seed 统计）
    res = eval_run(
        dataset=load_data,
        test=run_rag,
        evaluator=eval_rag,
        target="vllm://qwen3-32b",
        seeds=[42, 2026],
        strict_lock=False,
    )
    print(res.summary())

    # 2. 免推理重评分（只改 Judge Prompt 或指标时调用）
    # res_v2 = re_eval(run_id=res.run_id, evaluator=eval_rag_v2)
```

### 4.1 YAML/JSON 声明式 Benchmark

声明式 Benchmark 使用同一 `ComponentRegistry` 解析组件，但文件中的每个组件引用都必须是显式锁定 `ArtifactRef`（`artifact_id` + 精确 SemVer + `digest`）。`strict_lock` 固定为 `true`，禁止任何隐式 `latest` 回退：

```yaml
schema_version: "1.0.0"
benchmark_id: my_benchmark
dataset:
  artifact_id: my_dataset
  version: 1.0.0
  digest: sha256:...
test:
  artifact_id: my_test
  version: 1.0.0
  digest: sha256:...
target:
  artifact_id: my_target_adapter
  version: 1.0.0
  digest: sha256:...
evaluators:
  - {artifact_id: my_eval, version: 1.0.0, digest: sha256:...}
metrics:
  - {artifact_id: my_metric, version: 1.0.0, digest: sha256:...}
aggregator: {artifact_id: my_agg, version: 1.0.0, digest: sha256:...}
seeds: [42, 2026]
judge_config:
  model_revision: judge-r1
  prompt_digest: sha256:...
  temperature: 0.0
```

- `load_benchmark` 接受 `.yaml`/`.yml`/`.json` 或映射；未知字段直接被 schema 拒绝。
- `run_benchmark` 通过 Registry 以 strict lock 解析 refs（含可选 `target`）并构造 runtime target 后调用 `eval_run`；`metrics` 非空时必须与 evaluator metadata 中声明的 metric refs 完全一致，否则抛 `SchemaError`；声明 `target` 时不得再传入单独 `target`/`target_ref`。
- CLI：`evalkit run --benchmark bench.yaml --script my_experiment.py`（`--script` 提供 dataset/target 或覆盖组件），或由 `evalkit.components` 插件提供 dataset/test/target/evaluator/metric 时直接 `evalkit run --benchmark bench.yaml --plugin my_project`。

### 4.2 Aggregator 与 Report

- `@aggregator` 组件保持直接可调用；在 `eval_run`/`re_eval` 中通过 `aggregator=...` 或按 metric 映射的 `aggregators={metric_id: ...}` 传入。
- aggregator 接收通过 `missing_policy` 归一化后的有效 `score` 浮点列表，返回标量或 `{"score": ..., "details": ...}`。
- 未指定自定义 aggregator 时，按 `MetricSpec.aggregation` 聚合：`mean` 为算术均值；`weighted_mean` 消费每个 `MetricResult.details["weight"]`（缺失/负值 fail-closed 为聚合 `error`，不静默回退 mean）；`micro_f1` 汇总 `details` 的 `tp`/`fp`/`fn` 后计算 `2tp/(2tp+fp+fn)`（缺字段 fail-closed 为聚合 `error`）；`macro_f1` 为有效样本分数均值。
- `missing_policy`：`skip` 忽略 skipped/error；`zero` 将非 ok 结果按 0 分计入；`nan` 在存在缺失时输出 `value=null`/`status="skipped"`（canonical JSON 禁止 NaN 落盘）；`error` 输出 `value=null`/`status="error"`。
- 口径语义：`mean`/`macro_f1` 对每个有效样本 `score` 等权平均（合法 `0.0` 计入）；不适用样本由指标返回 `skipped`/`score=None`；pooled 统计使用自定义 `@aggregator` 或 `micro_f1`/`details` 聚合，并在报告中记录口径。
- `Report` 以 `report.json` 持久化并进入 ledger integrity；`re_eval` 重新生成新 run 的 Report，不修改源 run。
- `compare` / `EvalRunResult.summary()` 与 Report 共用同一 `MetricSpec.aggregation`、`missing_policy` 与自定义 aggregator 语义，并在每指标输出 `aggregation`/`direction` 与 per-run `status`/`aggregator_ref`；`strict_lock` 下 metric spec 解析失败不再静默回退默认 `mean`。

## 5. V1 领域插件与关键通用能力

### 5.1 V1 首批官方插件

- rag_qa：
  - 支持 `retrieval_only` / `generation_only` / `e2e` 三种模式。
  - 必填输出契约：`answer: str`（`e2e/retrieval_only` 附加 `contexts: list[str]`、`citations: list[str]`）；可选 `usage: dict[str, float]` 通过保留键透传到 `ExecutionRecord.usage`。
  - 核心指标：context_recall@k、faithfulness、answer_correctness、citation_precision、`latency_ms`、`token_usage`（后两者 `direction="minimize"`，无数据时 skipped）。
- ie：
  - 支持 NER、关系抽取、属性抽取与嵌套 JSON 结构化抽取。
  - 必填输出契约：`entities: list[dict]`、`relations: list[dict]`、`structured_data: dict`。
  - 语义归一化：JSON 键序无关、浮点容差、实体别名映射表必须作为显式 `ArtifactRef` 锁定传入。

### 5.2 通用 Runtime 与账本能力

- 幂等断点续跑：以 `(run_id, sample_id, test_digest, sample_fingerprint)` 为幂等复用键，任务中断后重跑自动跳过已完成样本；输入/参考变化不会静默复用旧 `ExecutionRecord`。
- 免推理重评分（`re_eval`）：复用已落盘的 `ExecutionRecord` 集合，直接挂载新版本 Evaluator / Metric 生成新结果与对比报告。
- 多 seed 统计区间：`ComparisonResult` / `MetricComparison` 在 `mean`、`std`、`ok_count`、`skipped_count` 之外提供 `ci95_low`/`ci95_high`；t 分布 1..30 自由度使用精确查表，>30 使用 Cornish-Fisher 一阶近似。
- Slurm 集群适配（runtime_slurm）：封装 `sbatch` / `squeue` / `scancel` 与 Job Array 状态机，业务插件不直接依赖 Slurm API。
- Runner 超时语义：`LocalRunner` 使用 daemon 线程，超时只记录 `status="timeout"`，不保证取消后台线程副作用；需要硬超时/隔离时使用 `MultiprocessingRunner`。
- CLI 脚本与 target 解析：`--script` 所在目录自动加入 `sys.path`；`--config`（JSON 文件或字符串）注入脚本 global `CONFIG`、环境变量 `EVALKIT_CLI_CONFIG`（canonical JSON）以及 `build_target(config)`/`@target` 工厂；`--plugin my_project` 可按前缀选择唯一 target 组件，`--target`/`--target-version` 可显式选择；Benchmark 的 `target` ref 优先于 CLI 覆盖；legacy 脚本命名空间 target 在未指定 plugin/显式 target 时保持兼容；`--timeout-s` 为逐样本执行设置超时并纳入 runtime config digest；`verify` 始终执行 strict lock 且接受显式 `--strict-lock`；顶层 `--version` 输出 `evalkit <version>`；`--summary-only` 省略逐样本 `metric_results`、per-run `scores`/`details`、paired `sample_ids`、`metric_summary` `details` 与重复 report 块，保留 `metric_summary` 与 `report_path`。

## 6. Coding Agent 分阶段开发顺序与验收门禁

严格按 4 个 PR 依次交付，前一阶段契约测试未全绿前禁止进入下一阶段：

1. PR-1（通用内核骨架）：core 内的 contracts.py、errors.py、hashing.py、decorators.py、registry.py + `core` 零领域依赖 AST 检查测试 + 哈希篡改阻断测试。
2. PR-2（通用执行与账本）：core 内的 runner.py（`LocalRunner`、`MultiprocessingRunner`、幂等断点续跑）+ ledger.py（`RunManifest` 持久化、`re_eval`、多 seed 聚合对比）+ cli/main.py。
3. PR-3（首批领域插件）：rag_qa + ie + `tests/e2e`。
4. PR-4（集群调度扩展）：runtime_slurm 状态机适配器（零改动接入既有 `RunManifest`）。

### V1 必过验收红线（tests/contract/test_architecture_gates.py）

1. 同一个 Dataset 被两个不同 Test 复用且共用同一 ArtifactRef。
2. 同一个 Test 可搭配不同 Dataset 执行。
3. 同一个 ExecutionRecord 集合可被不同版本 Evaluator 免推理重评分（`re_eval`）。
4. 更换或升级 Metric 不需要重新执行 Test。
5. 注册 Dataset v2 不改变已锁定 Manifest 中对 v1 的引用。
6. `ArtifactRef.digest` 被篡改时强制报错（Fail-Closed）。
7. 相同组件版本在 Local 与 Slurm Runtime 下生成一致的组件指纹。
8. AST 静态扫描确认 `core` 无任何 rag_qa、ie、plugins、slurm 业务依赖。

### V1 契约补全（TASK-008）

- 声明式 Benchmark（YAML/JSON）锁定校验与执行、CLI `--benchmark`。
- `MetricResult` → `@aggregator` → `Report` 聚合与 `report.json` 持久化。
- 多 seed 95% 统计区间。
- RAG `latency_ms` / `token_usage` 指标与 `usage` 透传。

### V1.1 Fail-Closed 加固（TASK-009）

- 数据集内容摘要 + 样本指纹锁定续跑与 verify；`EvaluationRecord.metadata` 持久化并可供 evaluator 读取。
- strict verify 要求全部 manifest 引用可解析（显式 `--allow-unresolved` 可离线核验）；metric error 默认阻断 CLI 退出与 verify。
- 组件 digest 纳入显式 `config`/aggregator options；`compare` 与 Report 共用 `MetricSpec` 聚合/缺失策略语义。
- `MetricSpec.value_range` 解析期校验；CLI 脚本目录导入与 `--config`/`--summary-only`；目标指纹标准协议与 fail-closed 回退。

### 1.2.3 Target 解析、配对统计、计划编排与失败 run 生命周期（TASK-029..TASK-032）

- `RunManifest` 增加默认值兼容的 `stage_id`/`experiment_id`/`family_id`/`claim_scope`/`confirmatory_allowed`/`tags`；`eval_run`/`run_benchmark` 接受并记录，`confirmatory_allowed=True` 必须搭配 `claim_scope="confirmatory"`。
- `eval_run(..., target=...)` 自动解析 `@target` builder / 组件记录 / target `ArtifactRef` 并在运行前编译 target；`target_ref` 不一致、kind 错误或内置 `target_predict` 目标不合法时在 dataset 求值/manifest 落盘前抛 `SchemaError`。CLI stdout 仅输出 JSON，组件/target 诊断转 stderr，`--output FILE` 原子写 JSON。
- `evalkit.core.stats` 与 `compare`/`compare_family` 提供样本级配对统计、缺失配对报告、样本指纹一致性 fail-closed 校验与 Holm/BH 族校正；`ComparisonResult.as_dict()` 增加 `family` 字段（未声明时为 `null`）。
- `evalkit.core.plan` 与 `evalkit plan PLAN.yaml` 提供 stage/experiment/contrast/gate 声明、矩阵轴展开与配置去重、claim scope 隔离、blocked/external 阶段、共享基线复用校验、in-process target 缓存与持久化耦合报告；门控失败返回 `status="gated"` 与非零退出。
- `ExperimentLedger.run_health`/`prune`、`eval_run(..., rerun_failed=True)`、CLI `prune`/`run --rerun-failed` 提供失败 run 清理与替换；同 `run_id` manifest 冲突输出差异字段与恢复建议。
- `verify`/`compare`/`re-eval`/`prune` 支持 `--project`；`register_components` 默认返回含内置 `target_predict` 的完整 `ComponentRecord` 列表；插件前缀规则为 `id == plugin` 或 `<plugin>_`/`<plugin>.` 前缀。
- 设计记录见 [ADR-009](../adr/ADR-009-feedback-batch-targets-stats-plans.md)。

### 1.2.5 项目路径、布局校验、资源集与数据内容锁定（TASK-034）

- `evalkit.core.paths`/`evalkit.paths` 提供 `ProjectPaths` 与 `project_root`/`datasets_root`/`reports_root`/`outputs_root`/`configs_root`/`project_context`/`resolve_project_path`；`load_project` 支持项目根变量插值；dataset/target 工厂可按声明注入 `project_root`/`context`。
- `evalkit init` `.gitignore` 默认忽略标准 datasets 内容与 reports 产物并保留脚手架文件，新增 `<project>/datasets/README.md`、`--dry-run`、`--adopt-existing`；`evalkit validate --project`/`doctor` 提供项目布局、路径、组件、资源、git 边界、legacy/duplicate 目录与 benchmark 一致性诊断；`evalkit paths`/`migrate` 提供目录职责与带冲突检查的迁移。
- `ResourceRef.files` 目录资源集合（逐文件与聚合摘要）、`BenchmarkSpec.dataset_content_digest` 与 `evalkit lock --content` 数据内容锁定、批量锁定/`--project` judge_config 注入、以及组件 `aliases=` 弃用别名解析。
- 设计记录见 [ADR-011](../adr/ADR-011-project-paths-checks-resource-sets-aliases.md)。

### V1.1.1 账本完整性 fail-closed 与校验文档（TASK-010）

- strict `verify` 缺少 `integrity.json` 时抛 `DigestMismatchError`，不再静默跳过文件完整性检查；CLI `verify` 对缺失或篡改账本返回非零结构化错误。
- 显式 `--allow-missing-integrity` 才允许缺失/不可读完整性记录降级为告警并输出 `integrity_checked: false`；可读但摘要不匹配仍 fail-closed。
- `LocalRunner`/`MultiprocessingRunner` 显式透传 run seed 与确定性 per-sample seed；摘要/CLI 输出 `seed_consumed`，未消费 seed 的旧 test/target 标记为 `false`。
- README/USAGE 提供可直接执行的 `verify --script`/`--allow-unresolved` 示例，并说明多 seed `run_ids`/`reports` 与顶层 `report_path` 的区别、声明式 Benchmark 的 `target_fingerprint` 显式锁定方式，以及 `mean`/`skipped`/pooled 聚合口径。

## 7. 长期演进路线

- V1（当前基线）：不可变契约 + 装饰器实验糖 + rag_qa / ie 插件 + Local / Slurm 运行时。
- V2（科研与多模态扩展）：新增 agent（轨迹/工具调用/恢复能力）、multimodal_doc（版面/表格/OCR）与 Judge 偏置校准插件，不破坏 V1 核心契约。
- V3（平台化治理）：按需外挂 Registry 服务、Web 对比面板与跨团队回归门禁，UI 与鉴权逻辑隔离在 `core` 之外。
