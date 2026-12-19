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
│   ├── decorators.py             # @dataset, @test, @evaluator, @metric, @aggregator
│   ├── registry.py               # 统一注册表 + EntryPoints 插件自动发现 + 冲突检测
│   ├── hashing.py                # Canonical JSON + 源码/文件 SHA256（大文件分片）
│   ├── runner.py                 # Runner 协议 + LocalRunner / MultiprocessingRunner
│   ├── ledger.py                 # Manifest 持久化、ExecutionRecord 缓存、re_eval 重评分、统计对比
│   └── errors.py                 # SchemaError, DigestMismatchError, RegistryConflictError
├── runtime_slurm/                # 【独立算力扩展包】SlurmRunner（sbatch/squeue/scancel/Job Array）
├── plugins/                      # 【V1 官方领域插件，后续新项目按同规范新增】
│   ├── rag_qa/                   # RAG 知识问答评测插件
│   └── ie/                       # 信息抽取评测插件
├── cli/
│   └── main.py                   # evalkit run / re-eval / compare / verify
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
    prediction: dict[str, Any]
    status: Status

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

class RunManifest(BaseModel):
    run_id: str
    created_at: datetime
    seed: int
    benchmark_id: str
    dataset: ArtifactRef
    test: ArtifactRef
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

## 5. V1 领域插件与关键通用能力

### 5.1 V1 首批官方插件

- rag_qa：
  - 支持 `retrieval_only` / `generation_only` / `e2e` 三种模式。
  - 必填输出契约：`answer: str`（`e2e/retrieval_only` 附加 `contexts: list[str]`、`citations: list[str]`）。
  - 核心指标：context_recall@k、faithfulness、answer_correctness、citation_precision、延迟与 token 消耗。
- ie：
  - 支持 NER、关系抽取、属性抽取与嵌套 JSON 结构化抽取。
  - 必填输出契约：`entities: list[dict]`、`relations: list[dict]`、`structured_data: dict`。
  - 语义归一化：JSON 键序无关、浮点容差、实体别名映射表必须作为显式 `ArtifactRef` 锁定传入。

### 5.2 通用 Runtime 与账本能力

- 幂等断点续跑：以 `(run_id, sample_id, test_digest)` 为幂等键，任务中断后重跑自动跳过已完成样本。
- 免推理重评分（`re_eval`）：复用已落盘的 `ExecutionRecord` 集合，直接挂载新版本 Evaluator / Metric 生成新结果与对比报告。
- Slurm 集群适配（runtime_slurm）：封装 `sbatch` / `squeue` / `scancel` 与 Job Array 状态机，业务插件不直接依赖 Slurm API。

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

## 7. 长期演进路线

- V1（当前基线）：不可变契约 + 装饰器实验糖 + rag_qa / ie 插件 + Local / Slurm 运行时。
- V2（科研与多模态扩展）：新增 agent（轨迹/工具调用/恢复能力）、multimodal_doc（版面/表格/OCR）与 Judge 偏置校准插件，不破坏 V1 核心契约。
- V3（平台化治理）：按需外挂 Registry 服务、Web 对比面板与跨团队回归门禁，UI 与鉴权逻辑隔离在 `core` 之外。
