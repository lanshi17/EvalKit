# EvalKit 使用指南（V1.0 Baseline）

本指南面向希望把 EvalKit 接入真实 **RAG QA** 或 **信息抽取（IE）** 项目的开发者，覆盖安装、CLI 工作流、Python API、插件扩展、Judge 配置、账本与恢复、Slurm dry-run，以及常见问题排查。

权威契约与设计基线见 [SPEC.md](../SPEC.md)、[ARCH-001](architecture/ARCH-001-evalkit-v1.md) 与 [ADR-001](adr/ADR-001-core-contracts.md)；仓库规则见 [AGENTS.md](../AGENTS.md)；概览见 [README.md](../README.md)。

## 1. 快速上手

### 1.1 安装与自检

从仓库根目录执行：

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -e "evalkit[dev]"
```

如果安装过程中需要 Slurm 扩展的 package metadata（不需要真实 Slurm 二进制即可使用 core 与 plugins）：

```bash
.venv/bin/python -m pip install -e "evalkit[slurm]"
```

验证环境和 CLI：

```bash
.venv/bin/python -m pytest -q evalkit/tests/
.venv/bin/evalkit --help
```

当前基线包含 41 项测试（PR-1 契约门禁 15、PR-2 账本/执行器 9、PR-3 插件 e2e 5、PR-4 Slurm 6、PR-5 CLI e2e 6）。仓库尚无 CI、类型检查或 lint 配置，相关检查属于 `local-only`。

### 1.2 数据流心智模型

```text
Dataset ─▶ Sample ─▶ Test ─▶ ExecutionRecord ─▶ EvaluationRecord
                                      │                 │
                                      │                 ▼
                                      │          Evaluator / Metric
                                      │                 │
                                      ▼                 ▼
                            .evalkit/runs/<run_id>/  MetricResult
```

- **Dataset**：返回样本列表（dict 或 `Sample`），每个样本至少包含 `sample_id` 与 `input`，可含 `reference`、`metadata`。
- **Test**：执行推理/抽取，返回 prediction dict；不可预期的单样本异常或超时会被降级为 `failed`/`timeout` 记录，不中断整批任务。
- **Evaluator / Metric**：接收持久化的 `EvaluationRecord` 并产出每样本 `MetricResult`；对脏样本默认返回 `skipped`、`score=None`。
- **Ledger**：把 Manifest、执行记录、评估记录、指标结果与 trace 写入本地目录，支持幂等续跑、免推理重评分、比较和完整性校验。

## 2. 用 CLI 跑通一个 RAG QA 示例

`evalkit run` 支持 `--plugin`（复用已通过 entry point 注册的插件组件）与 `--script`（提供自定义 dataset 与 target 的 Python 脚本）。一个最小脚本如下，保存为 `my_experiment.py`：

```python
import os

from evalkit.core import dataset
from evalkit.plugins.rag_qa import RagQaInput

CONTEXTS = [
    "ctx-1 Paris is the capital of France",
    "ctx-2 France is in Europe",
]


@dataset("my_rag_dataset", version="1.0.0")
def load_data():
    mode = os.environ.get("EVALKIT_CLI_MODE", "e2e")
    reference = {"answer": "Paris"}
    if mode != "generation_only":
        reference = {
            "answer": "Paris",
            "contexts": list(CONTEXTS),
            "citations": ["ctx-1"],
        }
    return [
        {
            "sample_id": "s1",
            "input": {
                "question": "What is the capital of France?",
                "mode": mode,
            },
            "reference": reference,
        }
    ]


class MyRagTarget:
    """Replace run() with your real retriever / generator / pipeline call."""

    def run(self, request: RagQaInput):
        if request.mode == "generation_only":
            return {"answer": "Paris"}
        return {
            "answer": "Paris",
            "contexts": list(CONTEXTS),
            "citations": ["ctx-1"],
        }


# CLI 会在脚本命名空间中寻找 target（也支持 TARGET 或 build_target()）。
target = MyRagTarget()
```

运行三种模式：

```bash
.venv/bin/evalkit run --plugin rag_qa --script my_experiment.py \
  --mode retrieval_only --seeds 42 --output-dir .evalkit/runs --run-id rag-retrieval

.venv/bin/evalkit run --plugin rag_qa --script my_experiment.py \
  --mode generation_only --seeds 42 --output-dir .evalkit/runs --run-id rag-generation

.venv/bin/evalkit run --plugin rag_qa --script my_experiment.py \
  --mode e2e --seeds 42 2026 --concurrency 2 \
  --strict-lock --output-dir .evalkit/runs --run-id rag-e2e
```

要点：

- CLI 在加载脚本前设置环境变量 `EVALKIT_CLI_MODE`，脚本可据此构造对应模式的输入或输出。
- 模式会用于选择插件 evaluator：`retrieval_only` 选择 `rag_qa_retrieval_eval`，`generation_only` 选择 `rag_qa_generation_eval`，`e2e` 选择 `rag_qa_e2e_eval`。
- `--seeds` 支持空格或逗号分隔，也支持 `--seed` 单值；多 seed 会生成多个 run id，例如 `rag-e2e-seed-42`、`rag-e2e-seed-2026`。
- `--concurrency` 控制本地 runner 并发度；`--runtime mp` 可切换 `MultiprocessingRunner`（需可序列化的组件/目标）。
- `--strict-lock` 会拒绝隐式 `latest` 解析，并强制校验组件 digest。
- CLI 成功时向 stdout 输出 JSON（含 `run_id`、`run_ids`、`manifest`、`manifest_path`、`summary`、`metric_results`）；错误向 stderr 输出 JSON 并返回非零退出码。

### 2.1 CLI 脚本契约

`--script` 加载的脚本应满足：

1. 至少定义一个带 `@dataset` 装饰的 dataset 组件（脚本命名空间中的装饰函数会被 CLI 注册）。
2. 定义一个模块级 `target`（或环境变量无关的 `TARGET` / `build_target()`）供插件 test 调用。
3. 需要自定义 test/evaluator/metric 时，使用 `evalkit.core` 的装饰器（或插件工厂函数）；可通过 `--dataset`、`--dataset-version`、`--test`、`--test-version`、`--evaluator`、`--evaluator-version` 显式指定组件 id 与版本。

如果不传 `--plugin`，CLI 会优先使用脚本内注册的 test/evaluator；如果注册了多个同类组件，需要使用显式 id 消除歧义。

## 3. 用 CLI 跑通一个 IE 示例

保存为 `my_ie_script.py`：

```python
from evalkit.core import dataset
from evalkit.plugins.ie import IEInput

REFERENCE = {
    "entities": [
        {"text": "New York City", "type": "LOC"},
        {"text": "Jane Doe", "type": "PER"},
    ],
    "relations": [
        {"head": "Jane Doe", "relation": "lives_in", "tail": "New York City"}
    ],
    "structured_data": {
        "person": {"name": "Jane Doe", "age": 30, "score": 1.0},
        "city": "New York City",
    },
}


@dataset("my_ie_dataset", version="1.0.0")
def load_data():
    return [
        {
            "sample_id": "ie1",
            "input": {
                "text": "Jane Doe lives in New York City.",
                "task": "nested_json",
            },
            "reference": REFERENCE,
        }
    ]


class MyIExtractor:
    def run(self, request: IEInput):
        # 调用真实 IE 模型/抽取器，返回 IEOutput 契约字段
        return REFERENCE


target = MyIExtractor()
```

运行：

```bash
.venv/bin/evalkit run --plugin ie --script my_ie_script.py \
  --mode nested_json --seeds 42 --output-dir .evalkit/runs --run-id ie-demo
```

`ie` 默认 evaluator 会同时计算 `entity_f1`（micro 与 macro）、`relation_f1`、`field_f1`、`structured_exact_match`、`schema_validity`。

## 4. Python API：不用 CLI 的等价工作流

`evalkit.core` 暴露完整编程接口：装饰器、`ComponentRegistry`、`LocalRunner`、`MultiprocessingRunner`、`ExperimentLedger`、`eval_run`、`re_eval`、`compare`。

```python
from evalkit.core import (
    ComponentRegistry,
    ExperimentLedger,
    LocalRunner,
    dataset,
    evaluator,
    eval_run,
    metric,
    re_eval,
    test,
)

registry = ComponentRegistry()


@dataset("demo_ds", version="1.0.0", registry=registry)
def load_data():
    return [
        {
            "sample_id": "s1",
            "input": {"question": "2+2?"},
            "reference": {"answer": "4"},
        }
    ]


@test("demo_test", version="1.0.0", registry=registry)
def run_test(sample, target):
    return {"answer": target(sample.input["question"])}


@metric("exact_match", version="1.0.0", registry=registry)
def exact_match(record):
    correct = record.prediction.get("answer") == record.reference.get("answer")
    return {"score": 1.0 if correct else 0.0}


@evaluator("demo_eval", version="1.0.0", metrics=[exact_match], registry=registry)
def evaluate(record):
    return [exact_match(record)]


def dummy_target(question):
    return "4"


ledger = ExperimentLedger(".evalkit/runs")
result = eval_run(
    dataset=load_data,
    test=run_test,
    evaluator=evaluate,
    target=dummy_target,
    runner=LocalRunner(concurrency=2),
    ledger=ledger,
    registry=registry,
    run_id="demo-run",
)
print(result.run_id, result.summary())
```

### 4.1 多 seed、重评分与对比

```python
# 多 seed：每个 seed 生成独立 run_id，返回 result.run_ids 与 result.comparison
multi = eval_run(
    dataset=load_data,
    test=run_test,
    evaluator=evaluate,
    target=dummy_target,
    seeds=[42, 2026],
    ledger=ledger,
    registry=registry,
    run_id="demo-multi",
)
print(multi.summary())

# 升级 Evaluator / Metric 版本：复用已落盘 ExecutionRecord，不重新执行 Test
@metric("exact_match", version="2.0.0", registry=registry)
def exact_match_v2(record):
    # 示例：改动评分逻辑，旧 run 不会被修改
    return {"score": 1.0 if record.prediction.get("answer") == "4" else 0.0}


@evaluator("demo_eval", version="2.0.0", metrics=[exact_match_v2], registry=registry)
def evaluate_v2(record):
    return [exact_match_v2(record)]


upgraded = re_eval(
    result.run_id,
    [evaluate_v2],
    strict_lock=True,
    ledger=ledger,
    registry=registry,
)
print(upgraded.run_id, upgraded.reeval_of, upgraded.summary())

# 比较多个 run（同一 ledger 下）
comparison = ledger.compare(multi.run_ids)
print(comparison["exact_match"]["mean"], comparison["exact_match"]["std"])
```

`re_eval` 会：

- 读取源 run 的 `ExecutionRecord` 与 `EvaluationRecord`，不调用任何 `Test`；
- 写入新的 run 目录与新的 `RunManifest`；
- 不修改源 `run_id` 下任何文件，适合快速迭代 Metric、Evaluator 或 Judge Prompt。

### 4.2 校验完整性

```python
manifest, executions, evaluations, metric_results = ledger.verify_run(
    result.run_id,
    strict_lock=True,
    registry=registry,
)
```

校验包括：`integrity.json` 文件摘要、记录间 `ArtifactRef` 跨引用一致性，以及 registry 中已知组件 callable 的 digest 重算。任何篡改都会抛出 `DigestMismatchError` / `SchemaError`，Python API 调用方应将其视为失败。CLI 的 `verify` 会把异常转换为 JSON 错误与非零退出码。

## 5. RAG QA 插件详解

### 5.1 输入/输出契约

```python
from evalkit.plugins.rag_qa import RagQaInput, RagQaOutput, validate_rag_output

request = RagQaInput(question="What is the capital of France?", mode="e2e")
output = validate_rag_output(
    {
        "answer": "Paris",
        "contexts": ["ctx-1 Paris is the capital of France"],
        "citations": ["ctx-1"],
    },
    mode="e2e",
)
```

| 模式 | 必填输出 |
| --- | --- |
| `retrieval_only` | `answer: str`, `contexts: list[str]`, `citations: list[str]` |
| `generation_only` | `answer: str` |
| `e2e` | `answer: str`, `contexts: list[str]`, `citations: list[str]` |

### 5.2 指标与配置

- `context_recall_at_k`：支持 `k` 配置与 `match`（`auto`/`id`/`text`）；通过 `make_context_recall_metric(k=5, match="text")` 生成带配置的 metric 组件。
- `answer_correctness`：支持 `match="exact"|"normalized"`；传入 `judge` 可切换为可注入 Judge。
- `faithfulness`：未传 `judge` 时使用离线规则 fallback（基于 context/reference 的词项覆盖率）；传入 Judge 时完全由 Judge 评分。
- `citation_precision`：按 reference citations（缺省时回退到 reference contexts）计算精确率。

### 5.3 注入 Judge 与 `judge_config`

```python
from evalkit.core import evaluator as evaluator_decorator
from evalkit.plugins.rag_qa import (
    JudgeConfig,
    LLMJudge,
    make_rag_evaluator,
)

judge_config = JudgeConfig(
    model_revision="llm-judge-v1",
    prompt_digest="sha256:" + "a" * 64,
    temperature=0.0,
)


def scorer(request, config):
    # 调用真实 LLM，按协议返回 float / JudgeVerdict / {"score": ...}
    return {"score": 1.0, "details": {"model": config.model_revision}}


judge = LLMJudge(scorer, judge_config)
evaluator_with_judge = make_rag_evaluator(
    "e2e",
    judge=judge,
    judge_config=judge_config,
    registry=registry,
)

# eval_run(..., evaluator=evaluator_with_judge, judge_config=judge_config.model_dump())
```

使用 LLM Judge 时，`RunManifest.judge_config` 必须透传 `model_revision`、`prompt_digest`、`temperature`；`LLMJudge` / `validate_judge_config` 会拒绝缺失或非法配置。

## 6. IE 插件与 JSON 语义归一化

### 6.1 Schema 与指标

`IEInput` 支持 `task` 为 `ner`、`relation`、`attribute`、`nested_json`、`structured`；`IEOutput` 强制三个契约字段：`entities: list[dict]`、`relations: list[dict]`、`structured_data: dict`。

可用指标工厂：`make_entity_f1_metric(average="micro"|"macro")`、`make_relation_f1_metric`、`make_field_f1_metric`、`make_structured_exact_match_metric`、`make_schema_validity_metric`。

### 6.2 归一化规则

`compare_json(expected, actual, ...)` 返回 `JSONCompareResult`：

- 键序无关；列表按顺序；数字/字符串/布尔/None 类型严格区分。
- 浮点数使用 `abs_tol` / `rel_tol`（`math.isclose` 语义）。
- 缺失字段、额外字段、类型错误分别产生 `missing` / `extra` / `type` mismatch；数值或字符串不等产生 `value` mismatch。
- `field_f1` 来自叶级 `matched_leaves / expected_leaves / actual_leaves`；`structured_exact_match` 基于 `equal`。
- 实体/关系 F1 使用最大二分匹配（multiset 语义），重复实体/关系按数量区分，不会被集合合并。

### 6.3 显式实体别名映射与 `ArtifactRef` 锁

```python
from evalkit.plugins.ie import (
    EntityAliasMap,
    compare_json,
    lock_alias_map,
)

aliases = {"NYC": "New York City", "J. Doe": "Jane Doe"}
alias_ref = lock_alias_map(aliases)

result = compare_json(
    {"city": "New York City", "person": {"name": "Jane Doe", "age": 30}},
    {"person": {"name": "J. Doe", "age": 30}, "city": "NYC"},
    abs_tol=1e-6,
    rel_tol=1e-6,
    aliases=aliases,
    alias_ref=alias_ref,
)
assert result.equal and result.field_f1 == 1.0

# 也可以使用同时携带映射与 ref 的对象
alias_map = EntityAliasMap.from_aliases(aliases)
assert compare_json(
    {"city": "New York City"},
    {"city": "NYC"},
    aliases=alias_map,
).equal
```

约束：

- 别名映射必须作为显式参数（dict 或 `EntityAliasMap`）传入；仅传 `ArtifactRef` 而不提供显式映射会 `SchemaError`（fail-closed，禁止隐式读取外部词典）。
- 若同时传 `aliases` 与 `alias_ref`，映射摘要必须等于 `alias_ref.digest`，否则抛出 `DigestMismatchError`。
- 可用 `make_ie_evaluator(aliases=aliases, alias_ref=alias_ref, abs_tol=..., rel_tol=..., registry=registry)` 把归一化配置注入 evaluator 的全部指标。

## 7. 执行器、账本、失败恢复与 Slurm

### 7.1 Runner 选择

```python
from evalkit.core import LocalRunner, MultiprocessingRunner

local = LocalRunner(concurrency=4, timeout_s=10.0)
mp = MultiprocessingRunner(concurrency=2, timeout_s=30.0)
```

- 单样本异常 → `ExecutionRecord(status="failed", error={...})`；超时 → `status="timeout"`；批次继续。
- `LocalRunner` 使用 daemon 线程，超时后立即返回但不会强杀仍在运行的线程；`MultiprocessingRunner` 超时后会 terminate/kill 子进程。
- 幂等键为 `(run_id, sample_id, test_ref.digest)`：重跑时 ledger 中 `status == "ok"` 的样本自动跳过，`failed`/`timeout` 样本重试。
- `Test` 返回的 prediction 若包含 `"trace"`，会从 prediction 弹出并外置写入 JSONL，`ExecutionRecord.trace_ref` 指向该文件。

### 7.2 账本目录

一个 run 的落盘结构（位于 `--output-dir` 或 `.evalkit/runs` 下）：

```text
.evalkit/runs/<run_id>/
├── manifest.json
├── executions.jsonl
├── evaluations.jsonl
├── metrics.jsonl
├── integrity.json
├── traces/              # Test 返回 trace 时写入
└── slurm/               # SlurmRunner 的工作脚本、配置摘要、计划与结果
```

`manifest.json` 冻结 `RunManifest`；`strict_lock=True` 时所有 `ArtifactRef` 会重新校验 digest，并检查落盘文件完整性。`integrity.json` 防止手工修改 JSON/JSONL 后静默通过 verify。

### 7.3 Slurm 扩展

`evalkit/runtime_slurm/` 是可选扩展，安装和使用 core + plugins 不需要 Slurm 环境。

CLI dry-run（不调用真实 `sbatch`）：

```bash
.venv/bin/evalkit run --plugin rag_qa --script my_experiment.py \
  --mode e2e --slurm --dry-run \
  --partition gpu --account research --qos normal \
  --cpus-per-task 2 --mem 8G --gpus 1 --time-limit 00:30:00 \
  --array-max-concurrency 2 --workdir . \
  --output-dir .evalkit/runs --run-id slurm-dry-run
```

输出 JSON 的 `slurm` 字段包含：

- `dry_run`: `true`
- `config` / `config_digest`: `SlurmConfig.summary()` 与确定性摘要
- `script_path` / `script`: 完整 `sbatch` 脚本（含 `set -euo pipefail`、环境变量快照、日志路径映射、`--resume` 幂等续跑调用）
- `manifest`: `runtime_name="slurm"`，其中 `dataset` / `test` / `evaluators` / `metrics` 组件指纹与本地运行一致

Python 直调：

```python
from evalkit.core import ArtifactRef, ExperimentLedger
from evalkit.runtime_slurm import SlurmConfig, SlurmRunner

config = SlurmConfig(
    partition="gpu",
    account="research",
    qos="normal",
    cpus_per_task=2,
    mem="8G",
    gpus=1,
    time_limit="00:30:00",
    array_max_concurrency=2,
    workdir=".",
)
runner = SlurmRunner(config, dry_run=True, ledger=ledger)
```

真实提交时注入实现 `SlurmCLI` 的客户端（默认是 `SubprocessSlurmClient`，封装 `sbatch`/`squeue`/`scancel` 并映射 timeout 与命令错误）：

```python
job_id = runner.submit(
    script_path,
    run_id="demo-slurm",
    sample_ids=["s1", "s2"],
    test_ref=test_ref,
    array=True,
)
state = runner.status(job_id)      # PENDING / RUNNING / COMPLETED / FAILED / TIMEOUT / CANCELLED
records = runner.collect(job_id, ledger=ledger)
runner.cancel(job_id)
```

Worker 将结果写到工作区的 `results/<sample_id>.json`（或完整 `ExecutionRecord` JSON），`collect` 会读取并转换为 `ExecutionRecord`；缺失结果或失败/超时状态会生成 failed/timeout 记录。再次运行同一 `run_id` 时只重提未完成的 array 分片，不会覆盖已完成记录。测试可通过 Mock `SlurmCLI` 完全离线验证状态机。

## 8. 自定义插件与 `evalkit.components` entry points

外部项目无需修改 EvalKit 主仓库即可注册自己的插件组件。示例包 `my_pkg` 中的 `plugin.py`：

```python
from evalkit.core import ComponentRecord, ComponentRegistry, metric


def register_components(registry: ComponentRegistry) -> list[ComponentRecord]:
    @metric("my_project_score", version="1.0.0", registry=registry)
    def my_project_score(record):
        return {"score": 1.0 if record.prediction else 0.0}

    return [registry.resolve_ref(my_project_score.__evalkit_ref__)]
```

在外部项目的 `pyproject.toml` 中声明 entry point：

```toml
[project.entry-points."evalkit.components"]
my_project = "my_pkg.plugin:register_components"
```

安装该外部项目后：

```python
from evalkit.core import ComponentRegistry

registry = ComponentRegistry()
registry.discover_entry_points()
print([(r.kind, r.ref.artifact_id) for r in registry.components()])
```

CLI 的 `--plugin my_project` 会按插件前缀筛选已发现组件；多个同类组件请使用显式 `--dataset` / `--test` / `--evaluator` 及版本参数。

## 9. CLI 速查

| 命令 | 关键参数 | 说明 |
| --- | --- | --- |
| `evalkit run` | `--plugin`, `--script`, `--mode`, `--seeds`/`--seed`, `--concurrency`, `--runtime`, `--strict-lock`, `--dataset`/`--test`/`--evaluator` 及 version、`--judge-config`, `--output-dir`, `--slurm`, `--dry-run`, Slurm 资源参数 | 运行实验并生成 Manifest/记录/指标 |
| `evalkit re-eval` | `run_id`, `--script`, `--plugin`, `--mode`, `--evaluator`（可重复）与 version、`--metric` 与 version、`--strict-lock`, `--new-run-id`, `--output-dir` | 零推理重评分并写入新 run |
| `evalkit compare` | `run_ids...`, `--strict-lock`, `--output-dir` | 输出每指标 `mean`、`std`、`ok_count`、`skipped_count` |
| `evalkit verify` | `run_id`, `--script`, `--output-dir` | 严格校验 Manifest/ArtifactRef/文件完整性，篡改返回非零 |

`--output-dir` 默认 `.evalkit/runs`。`evalkit run --slurm --dry-run` 不会调用真实 Slurm；`--dry-run` 必须与 `--slurm` 搭配。

## 10. 常见问题排查

| 现象 | 原因与处理 |
| --- | --- |
| `No dataset component found` | `evalkit run` 需要 `--script` 中定义 `@dataset`，或通过插件/显式 `--dataset` 提供数据集组件 |
| `Ambiguous evaluator/test component` | 同一 registry 中有多个同类组件；使用 `--evaluator` / `--evaluator-version` 或 `--test` 显式选择 |
| `Cannot hash callable source` | `@dataset` / `@test` 等组件必须定义在真实 `.py` 文件中（`inspect.getsource` 无法从 REPL 或交互式 lambda 提取源码） |
| `VersionLockError` | `strict_lock=True` 禁止隐式 `latest`；提供精确 SemVer 或使用带精确 `__evalkit_ref__` 的组件 |
| `DigestMismatchError` | 组件源码、Manifest 或落盘文件被修改；不要手工编辑 `executions.jsonl`/`manifest.json`，必要时重新运行 |
| `verify` 非零退出 | 常见于篡改 `manifest.json`/digest 或缺失文件；按错误 JSON 的 `type/message` 定位，fail-closed 不会静默回退 |
| IE alias 校验失败 | 传入的映射与 `alias_ref.digest` 不一致；显式传入同一映射或使用 `EntityAliasMap.from_aliases` 重新生成 |
| `fork()` DeprecationWarning | Python 3.14 下 PR-2 多进程测试的已知非阻断警告；不影响测试结果 |
| `--dry-run` 报错 | 必须同时传 `--slurm`；dry-run 只生成脚本/配置摘要/Manifest，不提交作业 |

## 11. 测试与治理

```bash
.venv/bin/python -m pytest -q evalkit/tests/
.venv/bin/evalkit --help
python3 "$BTAE_SKILL/scripts/check-docs-links.py" --root . --check-ids AGENTS.md SPEC.md README.md docs
```

- 任务记录在 [docs/tasks/](tasks/)，验证证据在 [docs/evidence/](evidence/)。
- `evalkit/core/` 的纯净边界由 AST 契约门禁持续检查（禁止领域插件、Slurm 命令等业务依赖）。
- 修改 core 契约、Manifest/Output schema 或插件输出契约前，请先阅读 [AGENTS.md](../AGENTS.md) 的锁定规则与 [SPEC.md](../SPEC.md)。
