# EvalKit 使用指南（V1.0 Baseline）

本指南面向希望把 EvalKit 接入真实 **RAG QA** 或 **信息抽取（IE）** 项目的开发者，覆盖安装、CLI 工作流、Python API、插件扩展、Judge 配置、账本与恢复、Slurm dry-run，以及常见问题排查。

权威契约与设计基线见 [SPEC.md](../SPEC.md)、[ARCH-001](architecture/ARCH-001-evalkit-v1.md)、[ADR-001](adr/ADR-001-core-contracts.md) 与 [ADR-002](adr/ADR-002-v1-completion-contracts.md)；仓库规则见 [AGENTS.md](../AGENTS.md)；概览见 [README.md](../README.md)。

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

当前基线测试数量以 `pytest -q evalkit/tests/` 与 README Status 为准。GitHub Actions CI/release workflow 已配置（见 §11）；类型检查与 lint 尚未配置。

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

- **Dataset**：返回样本列表（dict 或 `Sample`），每个样本至少包含 `sample_id` 与 `input`，可含 `reference`、`metadata`；`metadata` 会持久化到 `EvaluationRecord` 并可供 evaluator 读取。
- **Target 组件与指纹**：target 可来自 legacy 脚本命名空间（`target`/`TARGET`/`build_target(config)`）或注册为 `@target` 锁定组件；组件 target 的 ref 写入 `RunManifest.target`。`@target(config=...)` 仅作为锁定配置进入 metadata 与 `ArtifactRef.digest`，不会合并进运行时 config（运行时 config 只来自 CLI `--config` 或 `run_benchmark(target_config=...)`，语义与解析优先级见 §11.2）。`RunManifest.target_fingerprint` 优先使用显式 `target_fingerprint`，其次 target 的 `__evalkit_fingerprint__`（或 `fingerprint` 属性），无显式指纹协议时回退到锁定 target ref digest；不可确定性指纹化对象（例如依赖 `repr` 内存地址）会抛 `SchemaError`。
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
- CLI 会自动把 `--script` 所在目录加入 `sys.path`，脚本可直接导入同级模块；`--config`（JSON 文件或字符串）通过脚本全局 `CONFIG`、环境变量 `EVALKIT_CLI_CONFIG`（canonical JSON）以及 `build_target(config)` 参数传入。
- 模式会用于选择插件 evaluator：`retrieval_only` 选择 `rag_qa_retrieval_eval`，`generation_only` 选择 `rag_qa_generation_eval`，`e2e` 选择 `rag_qa_e2e_eval`。
- `--seeds` 支持空格或逗号分隔，也支持 `--seed` 单值；多 seed 会生成多个 run id，例如 `rag-e2e-seed-42`、`rag-e2e-seed-2026`。
- `--concurrency` 控制本地 runner 并发度；`--runtime mp` 可切换 `MultiprocessingRunner`（需可序列化的组件/目标）。
- `--strict-lock` 会拒绝隐式 `latest` 解析，并强制校验组件 digest。
- CLI 成功时向 stdout 输出 JSON（含 `run_id`、`run_ids`、`manifest`、`manifest_path`、`summary`、`seed_consumed`、`metric_summary`、`metric_error_count`、`metric_results`、`report`、`reports`、`report_path`）；`--summary-only` 会省略逐样本 `metric_results`，只保留按 metric 的 `metric_summary`（含 `status`/`ok_count`/`skipped_count`/`error_count`/`value`/`aggregation`/`direction`）与落盘 `report_path`。错误向 stderr 输出 JSON 并返回非零退出码；存在 `error` metric 时 `run`/`re-eval` 默认返回非零并以 `status="error"` 输出，需显式 `--allow-metric-errors` 放行。多 seed 时顶层 `run_id`/`manifest`/`summary`/`report`/`report_path` 指向首个（主）seed run，全部 seed 结果在 `run_ids` 与 `reports` 中；读取多 seed 结果应遍历 `run_ids`/`reports`，不要只看顶层 `report_path`。`summary`/顶层 `seed_consumed` 表示 test/adapter 是否接受并消费 seed；未接受 `seed`/`sample_seed` 参数时为 `false`。

### 2.1 CLI 脚本契约

`--script` 加载的脚本应满足：

1. 至少定义一个带 `@dataset` 装饰的 dataset 组件（脚本命名空间中的装饰函数会被 CLI 注册）。
2. 定义一个模块级 `target`（或环境变量无关的 `TARGET` / `build_target(config)`；`--config` 解析结果会作为参数传入，未传时为 `None`）供插件 test 调用；target 应提供 `__evalkit_fingerprint__` 等稳定指纹。也可以改用 `@target("my_target_adapter", version="1.0.0")` 装饰工厂函数并通过 `--target`/`--plugin`/Benchmark `target` ref 选择，此时 target ref 会被锁定并写入 manifest；装饰器 `config=` 只参与锁定 digest，不传给工厂（见 §11.2）。
3. 需要自定义 test/evaluator/metric 时，使用 `evalkit.core` 的装饰器（或插件工厂函数）；可通过 `--dataset`、`--dataset-version`、`--test`、`--test-version`、`--evaluator`、`--evaluator-version` 显式指定组件 id 与版本。

如果不传 `--plugin`，CLI 会优先使用脚本内注册的 test/evaluator；如果注册了多个同类组件，需要使用显式 id 消除歧义。

### 2.2 YAML/JSON 声明式 Benchmark

声明式 Benchmark 与装饰器共用同一个 `ComponentRegistry`，但文件中的组件引用必须全部是显式锁定 `ArtifactRef`（`artifact_id`、精确 SemVer、`digest`）；`strict_lock` 固定为 `true`，不能写成 `false`，也不接受 `latest`。示例 `bench.yaml`：

```yaml
schema_version: "1.0.0"
benchmark_id: my-benchmark
dataset:
  artifact_id: my_rag_dataset
  version: 1.0.0
  digest: sha256:...
test:
  artifact_id: rag_qa_test
  version: 1.0.0
  digest: sha256:...
target:
  artifact_id: my_target_adapter
  version: 1.0.0
  digest: sha256:...
evaluators:
  - artifact_id: rag_qa_e2e_eval
    version: 1.0.0
    digest: sha256:...
metrics:
  - artifact_id: context_recall_at_k
    version: 1.0.0
    digest: sha256:...
aggregator:
  artifact_id: my_aggregator
  version: 1.0.0
  digest: sha256:...
seeds: [42, 2026]
```

运行：

```bash
.venv/bin/evalkit run --benchmark bench.yaml --script my_experiment.py \
  --output-dir .evalkit/runs --run-id bench-run

# 当 dataset/test/target/evaluator/metric 均由 entry point 插件提供时，无需 --script：
.venv/bin/evalkit run --benchmark bench.yaml --plugin my_project \
  --strict-lock --output-dir .evalkit/runs --run-id bench-run
```

要点：

- `--script` 继续提供 dataset/target 或脚本内组件；`--benchmark` 指定 declarative 定义，`--seeds` 显式覆盖 YAML 中的 `seeds`，`--aggregator` 可覆盖 YAML 中的 aggregator。若 YAML 声明了锁定 `target` ref，`run_benchmark` 会在推理前以 strict lock 解析并通过 `@target` 工厂构造 target，此时 CLI 的 `--target`/`--target-version` 会被拒绝以避免绕过锁定声明。
- 未声明 Benchmark `target` 时，CLI 按显式 `--target`（可带 `--target-version`）、非 plugin 模式下的 legacy 脚本命名空间 target、匹配 `--plugin` 前缀或脚本注册的 `@target` 组件、legacy 回退的顺序解析 target；多个候选需用 `--target` 显式选择，指定 `--target-version` 时跳过 legacy（完整优先级矩阵见 §11.2，契约测试见 `evalkit/tests/contract/test_cli_target_resolution_matrix.py`）。`--config` 作为运行时 config 传给 `@target` 工厂：仅当工厂签名包含名为 `config` 的参数（位置、仅位置或 keyword-only）或 `**kwargs` 时传入；其他名称的位置参数不会被填充，存在无法满足的必需参数时抛 `SchemaError`，无参数工厂不传。`@target(config=...)` 只参与组件 digest 锁定，不会合并进运行时 config。
- Benchmark 还可声明 `dataset_config`/`target_config` 与 `resources`（`ResourceRef` 列表），详见 §4.4；CLI `--config` 同时作为 dataset 与 target 的运行时配置覆盖声明值，资源基准目录通过 `--resource-base-dir` 指定。
- 省略 `metrics` 时由 evaluator metadata 推导；显式提供 `metrics` 时必须与 evaluator metadata 的 metric refs 完全一致，否则抛 `SchemaError`。`seeds` 不允许重复。
- 显式调用方的 `judge_config`/`target_fingerprint` 参数可以覆盖 YAML/JSON 中对应字段；未传时使用声明值。执行前会以 strict lock 校验 target/aggregator/metric refs，避免推理后才失败。要让声明式 Benchmark 显式锁住缓存目标，可写入 `target` ref（推荐，同时锁定组件实现与 ref digest）以及 `target_fingerprint` 或由 CLI 传入 `--target-fingerprint`；未显式提供 `target_fingerprint` 时沿用 target 的 `__evalkit_fingerprint__`/`fingerprint` 协议，无显式协议时回退到 target ref digest，无法确定性指纹化时 fail-closed 抛 `SchemaError`。
- 加载、digest 校验、metrics 校验或执行失败均 fail-closed：CLI 向 stderr 输出 JSON 错误并返回非零退出码。
- Python 等价入口为 `load_benchmark(path)` + `run_benchmark(spec, target=..., ledger=..., registry=...)`。

### 2.3 项目初始化：`evalkit init` 与解耦配置

`evalkit init` 生成一个可直接运行的起始项目（配置文档 + `src` 插件包 + 测试）：

```bash
.venv/bin/evalkit init my-eval --name my-eval
cd my-eval
../.venv/bin/evalkit run --project evalkit.yaml
```

生成的项目骨架：

```text
<project>/
├── pyproject.toml               # 项目名、evalkit-core 依赖、src 包、pytest 配置
├── evalkit.yaml                 # EvalKit 项目清单
├── README.md
├── .gitignore
├── configs/
│   ├── data.yaml
│   ├── target.yaml
│   ├── runtime.yaml
│   └── scoring.yaml
├── src/<package>/
│   ├── __init__.py              # register_components entry point
│   └── example.py               # 示例 dataset/target/test/metric/evaluator
├── datasets/
│   ├── raw/
│   ├── processed/
│   │   └── samples.jsonl
│   ├── golden/
│   └── manifests/
├── reports/
│   ├── templates/
│   └── .gitkeep
├── outputs/
│   └── .gitkeep
├── docs/
│   └── index.md
├── scripts/
│   └── README.md
└── tests/
    └── test_project.py          # 生成项目自带的冒烟测试
```

生成的文件把评测关注点拆成独立的配置文档与配置模型（各 section 默认位于项目的 configs 目录）：

| 文件 | 关注点 | 字段 |
| --- | --- | --- |
| `<project>/pyproject.toml` | 项目元数据 | 规范化项目名、`evalkit-core>=1.2.1,<2` 依赖、`src` 包布局、`evalkit.components` entry point、pytest `pythonpath`/`testpaths` |
| `<project>/evalkit.yaml` | 项目清单 | `name`、`benchmark_id`、`mode`、`plugin`/`script`/`test`，以及 `data`/`target`/`runtime`/`scoring` 各自的路径或内联映射 |
| `<project>/configs/data.yaml` | 数据 | `dataset`（可选 `version`）、`config`、`resources`（`ResourceRef` 列表） |
| `<project>/configs/target.yaml` | 模型/目标 | `target`（可选 `version`）、`config`、`fingerprint` |
| `<project>/configs/runtime.yaml` | 运行时 | `runtime`（`local`/`mp`）、`concurrency`、`timeout_s`、`max_retries`、`retry_backoff_s`、`seeds`、`output_dir` |
| `<project>/configs/scoring.yaml` | 评分 | `evaluator`（可选 `evaluator_version`）、`metrics`、`aggregator`（可选 version）、`judge_config` |
| `<project>/src/<package>/` | 自定义插件包 | `__init__.py` 的 `register_components` 与 `example.py` 的示例 dataset/target/test/metric/evaluator |
| `<project>/datasets/{raw,processed,golden,manifests}/` | 数据目录 | `<project>/datasets/processed/samples.jsonl` 为两条可直接运行的 JSONL 样本；其余目录含 `.gitkeep` 占位 |
| `<project>/reports/`、`<project>/outputs/` | 报告与产物 | `<project>/reports/templates/` 与 `<project>/outputs/.gitkeep` 占位；`<project>/outputs/*` 默认忽略 |
| `<project>/docs/index.md`、`<project>/scripts/README.md` | 文档与脚本 | 评估方法/指标文档与数据准备/报告辅助脚本入口 |
| `<project>/tests/test_project.py` | 项目测试 | 校验 `evalkit.yaml` 可加载、示例数据存在且插件包可注册组件 |

每个 section 既可写成文件路径，也可直接内联为 YAML mapping。Python 侧对应 `evalkit.core.project` 的 `ProjectConfig`、`DataSection`、`TargetSection`、`RuntimeSection`、`ScoringSection`；`load_project(path)` 解析清单并按关注点分别校验，未知字段、缺失文件、重复 seed 或重复 `resource_id` 均 fail-closed 抛 `SchemaError`。

`evalkit run --project evalkit.yaml` 的合并语义：

- `--project` 与 `--benchmark` 互斥。
- 项目中的 `script`/`plugin`/`test`/`dataset`/`target`/`evaluator`/`aggregator` 作为默认值；显式 CLI 参数优先。
- `data.config` 只传给 dataset 工厂，`target.config` 只传给 target 工厂；CLI `--config` 是两者的共享覆盖（同时注入脚本 `CONFIG` 与 `EVALKIT_CLI_CONFIG`）。
- `runtime.yaml` 的值仅在对应 CLI 参数缺省时生效；`--seeds`/`--seed`、`--runtime`、`--concurrency`、`--timeout-s`、`--max-retries`、`--retry-backoff-s`、`--output-dir`、`--judge-config`、`--target-fingerprint` 均可覆盖项目值。
- `script` 与相对 `output_dir` 相对项目清单所在目录解析，因此可从任意 cwd 执行 `--project /path/to/evalkit.yaml`。

重复执行 `evalkit init` 默认拒绝覆盖已存在文件；`--force` 显式覆盖。生成的 `src/<package>/example.py` 展示 dataset、target、test、metric 与 evaluator 的最小实现，`<project>/datasets/processed/samples.jsonl` 为示例输入；`pyproject.toml` 注册 `evalkit.components` entry point，`evalkit.yaml` 同时通过 `script` 指向 `src/<package>/example.py` 以便安装前即可运行。在项目目录执行 `python -m pytest -q` 可运行自动生成的冒烟测试。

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

`evalkit.core` 暴露完整编程接口：装饰器、`ComponentRegistry`、`LocalRunner`、`MultiprocessingRunner`、`ExperimentLedger`、`eval_run`、`re_eval`、`compare`、`load_benchmark`、`run_benchmark`、`build_report`。

```python
from evalkit.core import (
    ComponentRegistry,
    ExperimentLedger,
    LocalRunner,
    aggregator,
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

### 4.1 Aggregator 与 Report

每个 run 在 `MetricResult` 落盘后会生成 `Report` 并写入 `report.json`。自定义聚合使用 `@aggregator`，接收经过 `missing_policy` 处理的有效分数列表，返回标量或 `{"score": ..., "details": ...}`：

```python
@aggregator("mean_or_max", version="1.0.0", registry=registry)
def aggregate_scores(scores):
    return {"score": max(scores), "details": {"seen": len(scores)}}

result = eval_run(
    dataset=load_data,
    test=run_test,
    evaluator=evaluate,
    target=dummy_target,
    ledger=ledger,
    registry=registry,
    run_id="agg-run",
    aggregator=aggregate_scores,  # 也可用 aggregators={"exact_match": aggregate_scores}
)
print(result.report.model_dump(mode="json"))
```

不传自定义 aggregator 时，按 `MetricSpec.aggregation`（`mean`、`weighted_mean`、`micro_f1`、`macro_f1`）以及 `missing_policy`（`skip`、`zero`、`nan`、`error`）聚合：

- `weighted_mean` 读取每个 `MetricResult.details["weight"]`，缺失/负值或总权重为 0 时 fail-closed 为聚合 `error`（不再回退 mean）；
- `micro_f1` 汇总 `details` 的 `tp`/`fp`/`fn` 计算 `2tp/(2tp+fp+fn)`，缺字段或负值 fail-closed 为聚合 `error`；
- `mean`/`macro_f1` 对纳入的每个有效样本 `MetricResult.score` 做等权平均（合法 `0.0` 同样计入，不会自动视为缺失）；没有配对/不适用样本应由 evaluator/metric 返回 `status="skipped"`/`score=None` 而非 `0.0`，并配合 `missing_policy="skip"` 排除；需要 pooled 口径（例如汇总 hits/paired）时使用自定义 `@aggregator` 或 `micro_f1`/`details` 聚合，并在报告中标明统计口径；
- `skip` 忽略 skipped/error，`zero` 记 0 分，`nan`/`error` 在存在缺失时分别产出 `skipped`/`error` 的 `MetricReport`；
- `Report` 进入 `integrity.json` 校验，可用 `ledger.load_report(run_id, strict_lock=True)` 读取。
- `compare` / `summary()` 使用同一 `MetricSpec.aggregation`/`missing_policy` 与自定义 aggregator 语义，输出每指标 `aggregation`/`direction`；`strict_lock` 下 metric spec 无法解析会 fail-closed。
- 装饰器（`@dataset`/`@test`/`@evaluator`/`@metric`/`@aggregator`）支持 `config=`，`@aggregator` 的 options 也作为 config，均参与 `ArtifactRef.digest`；registry/verify 按 metadata config 重算摘要。

### 4.2 多 seed、统计区间、重评分与对比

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
print(
    comparison["exact_match"]["mean"],
    comparison["exact_match"]["std"],
    comparison["exact_match"]["ci95_low"],
    comparison["exact_match"]["ci95_high"],
)
```

`re_eval` 会：

- 读取源 run 的 `ExecutionRecord` 与 `EvaluationRecord`，不调用任何 `Test`；
- 写入新的 run 目录、新的 `RunManifest` 与新的 `Report`（复用 execution 的 `usage`/`latency_ms`）；
- 不修改源 `run_id` 下任何文件，适合快速迭代 Metric、Evaluator 或 Judge Prompt。

统计区间在 `mean`/`std` 基础上附加 `ci95_low`/`ci95_high`：多 run 对 seed 均值使用 t 分布 95% 区间，单 run 对样本分数计算；样本数不足 2 时为 `null`。`compare` 支持 `registry=`、`aggregator=`/`aggregators=` 参数，CLI `compare` 支持 `--script`/`--config`/`--aggregator`/`--aggregator-version`。

### 4.3 校验完整性

```python
manifest, executions, evaluations, metric_results = ledger.verify_run(
    result.run_id,
    strict_lock=True,
    registry=registry,
    # 离线核验可显式 allow_unresolved=True；存在 metric error 可显式 allow_metric_errors=True
)
```

校验包括：`integrity.json` 文件摘要（含 `report.json`）、记录间 `ArtifactRef` 跨引用一致性、`RunManifest.dataset_content_digest` 与 `ExecutionRecord.sample_fingerprint` 重算、manifest 内全部 dataset/test/evaluator/metric（及 report aggregator）在 registry 中解析并重算 digest。`strict_lock` 下任何引用无法解析都失败，除非显式 `allow_unresolved=True`（CLI `--allow-unresolved`）；存在 error metric 默认拒绝，除非 `allow_metric_errors=True`（CLI `--allow-metric-errors`）。任何篡改都会抛出 `DigestMismatchError` / `SchemaError` / `ArtifactNotFoundError`，Python API 调用方应将其视为失败。CLI 的 `verify` 会把异常转换为 JSON 错误与非零退出码，并输出 `report_path` 与已校验的 `report`。

`strict_lock` 还要求 run 目录内存在 `integrity.json`；文件缺失（例如账本复制/迁移丢失或被人为删除）、不可读、结构畸形或覆盖文件摘要不匹配都会抛 `DigestMismatchError`，不会静默跳过文件完整性检查。仅显式传入 `allow_missing_integrity=True` / CLI `--allow-missing-integrity` 时才允许对缺失/不可读（含读取或 JSON 解析失败）记录降级为告警，并在返回结果中标记 `integrity_checked: false`；结构畸形（payload/`files` 非对象）与可读文件的摘要不匹配仍必须失败。CLI 严格校验需要加载组件定义；离线审计时可显式传入 `--allow-unresolved`（但仍会校验 `integrity.json`）：

```bash
.venv/bin/evalkit verify <RUN_ID> --script my_experiment.py --output-dir .evalkit/runs
.venv/bin/evalkit verify <RUN_ID> --allow-unresolved --output-dir .evalkit/runs
# Explicit degraded verification when integrity.json is missing/unreadable
.venv/bin/evalkit verify <RUN_ID> --script my_experiment.py --allow-missing-integrity --output-dir .evalkit/runs
```

### 4.4 运行时配置、锁定外部资源与标准 Target 协议

#### dataset_config / target_config

`@dataset` 与 `@target` 工厂共享运行时配置协议：仅名为 `config` 的参数或 `**kwargs` 接收运行时配置，其他位置参数不填充，无法满足的必需参数抛 `SchemaError`。Benchmark 可声明：

```yaml
dataset_config:
  samples:
    - sample_id: s1
      input: {question: q1}
target_config:
  variant: v2
resources:
  - resource_id: gold_manifest
    version: "2026.1"
    path: data/gold/MANIFEST.json
    digest: sha256:<64 hex>
```

- `run_benchmark(..., dataset_config=..., target_config=...)` 与 `eval_run(...)` 的显式参数覆盖 YAML 声明值，`None` 回退声明值；CLI `--config` 同时作为 dataset 与 target 的运行时配置并覆盖声明值。
- 生效配置写入 `RunManifest.dataset_config`/`target_config` 并纳入 manifest identity；旧 manifest（无这些字段）仍可加载；`re_eval` 保留这些字段。`@target(config=...)` 仍是锁定配置，不会合并进运行时配置。
- `@dataset` 可通过 `dataset_config` 注入 samples（例如 `return (config or {}).get("samples", [])`），无需模块级 `ContextVar` 或环境变量覆盖。

#### 锁定外部资源 `ResourceRef`

- `ResourceRef(resource_id, version, path, digest)`：`path` 必须为相对 POSIX 路径且不含空段、`.`、`..`；`digest` 为 `sha256:<64 hex>`；同一 Benchmark/Manifest 内 `resource_id` 必须唯一。
- 运行前 core 解析并校验资源：`resolve_resource(ref, base_dir=...)` 检查路径 containment（含 symlink 解析）、要求常规文件并校验 SHA-256；缺失抛 `ArtifactNotFoundError`，摘要不符抛 `DigestMismatchError`，路径越界或非法声明抛 `SchemaError`。重复/冲突 `resource_id` fail-closed。
- `BenchmarkSpec.resources` 与 `RunManifest.resources` 记录锁定资源；资源路径默认相对进程 cwd，可用 `resource_base_dir` 或 CLI `--resource-base-dir` 指定。
- strict `verify_run` 会重新校验 manifest 资源摘要；`allow_unresolved=True` / `--allow-unresolved` 仅跳过缺失文件，不豁免摘要不符。插件/脚本可通过 `from evalkit.core import resolve_resource` 读取已验证资源文件。

#### 标准 Target 协议与内置通用 test

```python
from evalkit.core import SampleView, eval_run, target_predict


class MyTarget:
    fingerprint = "sha256:..."  # 或实现 __evalkit_fingerprint__

    def predict(self, sample: SampleView):
        return {
            "answer": sample.input["question"],
            "usage": {"tokens": 12.0},
        }


result = eval_run(
    dataset=my_dataset,
    test=target_predict,
    target=MyTarget(),
    registry=registry,
)
```

- `Target` 协议定义 `predict(sample: SampleView) -> Mapping[str, Any]`；`SampleView` 同时支持属性与映射访问（`sample.input` 与 `sample["input"]` 等价）。可调用 target 作为回退：`predict_with_target(target, sample, *, seed=None, sample_seed=None)` 优先 `predict`，否则调用 target 本身。
- `predict_with_target` 仅向声明 `seed`/`sample_seed` 的目标方法转发 seed；预测非映射或异步结果抛 `SchemaError`；`usage`/`trace` 保留键原样交由 runner 按既有约定消费；目标指纹仍按 `__evalkit_fingerprint__`/`fingerprint`/ref digest 解析。
- 内置通用 test 组件 `target_predict@1.0.0`：`builtin_target_test_ref()` 返回锁定 `ArtifactRef`（可在 Benchmark YAML 中引用），`register_builtin_target_test(registry=None)` 注册到指定 registry；CLI registry 会自动注册它，因此插件/脚本无需再写通用预测 test 样板。内置 test 在 runner seed 上下文中读取 `current_seed_context()` 并转发 seed；`target_consumes_seed` 同时检查目标的 `predict` 方法。

#### 富聚合器与策略（1.2.0）

```python
from evalkit.core import AggregatorRecord, aggregator


@aggregator("group_mean", version="1.0.0")
def group_mean(records: list[AggregatorRecord]):
    # records 含 sample_id/status/score/details/sample_metadata/input/reference
    dev = [item.score for item in records if item.sample_metadata.get("split") == "dev"]
    return {"score": sum(dev) / len(dev), "details": {"n": len(dev)}}
```

- 聚合器签名首个参数名为 `records` 时接收 `AggregatorRecord` 列表；否则保持旧 `scores`（`list[float]`）接口；`MetricReport.details.aggregator_interface` 为 `records` 或 `scores`。
- `MetricSpec`/`@metric` 支持：
  - `weight_key="weight"`：`weighted_mean` 从每个结果的 `details[weight_key]` 读取权重；
  - `empty_policy="skipped"`：有效分数为空时取 `skipped`（默认）/`zero`/`one`/`error`；
  - `zero_denominator_policy="auto"`：零分母时取 `auto`（`weighted_mean` 报错、`micro_f1` 返回 `0.0`）/`error`/`zero`/`one`/`skipped`。
- `compare` 恰好两个 run 时每指标新增 `paired`：`definition="candidate - baseline"`、`baseline_run_id`/`candidate_run_id`、匹配 `sample_ids`、`n`、`mean_diff`、`std`、`ci95_low`/`ci95_high`；单 run 或 ≥3 run 为 `null`。

#### 资源组件、发现 API、重试/远程 target 与存储（1.2.0）

- `@metric`/`@evaluator`/`@aggregator` 可传 `resources=[resource_ref, ...]`：资源按排序进入 `sha256_callable(..., resources=...)` 组件 digest，并在运行前合并校验写入 `RunManifest.resources`；同一 `resource_id` 冲突 fail-closed。`ResourceResolver(base_dir=...).load(ref, loader)` 按 digest 缓存结果，`closure(refs)` 返回 `{resource_id: path}`。
- `collect_components(module_or_package)` / `register_components(registry, *sources)` 提供公共组件发现与批量注册（避免手写私有 attr 列表）。
- `LocalRunner`/`MultiprocessingRunner` 支持 `max_retries`、`retry_backoff_s`（CLI `--max-retries`/`--retry-backoff-s`）与 `cancel()`；失败样本按指数退避重试，取消时待执行样本记 `Cancelled`，非默认重试设置进入 runtime config digest。
- 可选 `evalkit.remote.HttpTarget(base_url, health_url=..., max_retries=..., retry_backoff_s=...)`：标准 `predict(sample, seed=..., sample_seed=...)`，请求携带确定性 `X-EvalKit-Request-Id`，`preflight()` 检查 `health_url`，429/5xx/网络错误重试并抛出带 `category` 的 `RemoteTargetError`。
- 可选 `ContentAddressedStore(root)`：`put_bytes`/`put_file`/`verify`/`read_bytes`/`export`/`snapshot`/`pin`/`verify_pinned`，篡改或缺失 fail-closed。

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
        "usage": {"prompt_tokens": 12, "completion_tokens": 4},
    },
    mode="e2e",
)
```

| 模式 | 必填输出 |
| --- | --- |
| `retrieval_only` | `answer: str`, `contexts: list[str]`, `citations: list[str]` |
| `generation_only` | `answer: str` |
| `e2e` | `answer: str`, `contexts: list[str]`, `citations: list[str]` |

所有模式均接受可选 `usage: dict[str, float]`（非负有限数值）；它通过保留键从 Test prediction 弹出，写入 `ExecutionRecord.usage` 并透传到 `EvaluationRecord`，不会污染落盘 prediction。Test 输出中的 `"usage"` 与 `"trace"` 一样属于保留键；非法 usage 会让该样本降级为 `failed`。

### 5.2 指标与配置

- `context_recall_at_k`：支持 `k` 配置与 `match`（`auto`/`id`/`text`）；通过 `make_context_recall_metric(k=5, match="text")` 生成带配置的 metric 组件。
- `answer_correctness`：支持 `match="exact"|"normalized"`；传入 `judge` 可切换为可注入 Judge。
- `faithfulness`：未传 `judge` 时使用离线规则 fallback（基于 context/reference 的词项覆盖率）；传入 Judge 时完全由 Judge 评分。
- `citation_precision`：按 reference citations（缺省时回退到 reference contexts）计算精确率。
- `latency_ms`：`direction="minimize"`，读取 `EvaluationRecord.latency_ms`（Runner 自动计时），缺少时返回 `skipped`。
- `token_usage`：`direction="minimize"`，读取 `EvaluationRecord.usage`：优先使用 `total_tokens`，否则对 usage 数值求和；缺少 usage 时返回 `skipped`。

默认的 `rag_qa_retrieval_eval` / `rag_qa_generation_eval` / `rag_qa_e2e_eval` 都会输出质量指标以及 `latency_ms`、`token_usage`；自定义 `metrics=[...]` 时完全使用调用方给定的指标列表。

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
- `LocalRunner` 使用 daemon 线程，超时只把记录标记为 `timeout` 并返回，**不保证取消**仍在运行的线程及其副作用；需要硬超时/取消隔离时请使用 `MultiprocessingRunner`（超时会 terminate/kill 子进程）。
- Seed 贯通：Runner 执行时显式传递 `RunManifest.seed`，并由 `(seed, sample_id)` 确定性派生 per-sample seed；`LocalRunner` 与 `MultiprocessingRunner` 会向签名含 `seed` / `sample_seed` 参数的 test 注入 `seed` 与 `sample_seed`，执行期间可通过 `current_seed_context()` 读取当前上下文；内置 RAG/IE adapter 会将 seed 透传给声明 `seed`/`sample_seed` 参数的 target（或标记 `__evalkit_seed_consumed__ = true` 且读取上下文的 target），旧签名 `(sample, target)` 与旧 Runner `_dispatch` 子类保持兼容。未声明消费 seed 的 test/target 在 `summary` 与 CLI 输出中标记 `seed_consumed: false`；`seed_consumed: true` 表示 test/target 显式声明了 seed 消费协议。
- 幂等复用键为 `(run_id, sample_id, test_ref.digest, sample_fingerprint)`：除 test digest 外还要求 `input`+`reference` 规范指纹一致；`status == "ok"` 且指纹匹配的样本自动跳过，`failed`/`timeout` 或输入/参考变化会重新执行。同一 `run_id` 下数据集内容变化会因 `dataset_content_digest` 改变触发 manifest 身份冲突。
- `Test` 返回的 prediction 若包含 `"trace"`，会从 prediction 弹出并外置写入 JSONL，`ExecutionRecord.trace_ref` 指向该文件；若包含 `"usage"`，会校验后写入 `ExecutionRecord.usage`。

### 7.2 账本目录

一个 run 的落盘结构（位于 `--output-dir` 或 `.evalkit/runs` 下）：

```text
.evalkit/runs/<run_id>/
├── manifest.json
├── executions.jsonl
├── evaluations.jsonl
├── metrics.jsonl
├── report.json         # Report（聚合指标），纳入 integrity
├── integrity.json
├── traces/              # Test 返回 trace 时写入
└── slurm/               # SlurmRunner 的工作脚本、配置摘要、计划与结果
```

`manifest.json` 冻结 `RunManifest`（含 `dataset_content_digest`）；`strict_lock=True` 时所有 `ArtifactRef` 会重新校验 digest、要求可解析引用，并检查落盘文件完整性、样本指纹与数据集内容摘要。`integrity.json` 是严格校验必需的完整性清单：它防止手工修改 JSON/JSONL/`report.json` 后静默通过 verify，其自身缺失/不可读/格式错误默认 fail-closed 报错；显式 `--allow-missing-integrity` 才降级告警并标记 `integrity_checked: false`。`compare` 输出每指标 `mean`、`std`、`ci95_low`、`ci95_high`、`ok_count`、`skipped_count`、`aggregation`、`direction`。`RunManifest.env_digest` 仅覆盖运行时环境（Python 实现/版本、平台、machine）；依赖版本、git commit、PDF/解析器/Prompt/schema/HPO 等资产摘要必须写入显式 metadata/字段。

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
from evalkit.core import ComponentRecord, ComponentRegistry, metric, target


def register_components(registry: ComponentRegistry) -> list[ComponentRecord]:
    @metric("my_project_score", version="1.0.0", registry=registry)
    def my_project_score(record):
        return {"score": 1.0 if record.prediction else 0.0}

    @target("my_project_target", version="1.0.0", registry=registry)
    def build_target(config=None):
        class Adapter:
            def answer(self, sample):
                return "aspect"

        return Adapter()

    return [
        registry.resolve_ref(
            my_project_score.__evalkit_ref__,
            kind="metric",
        ),
        registry.resolve_ref(
            build_target.__evalkit_ref__,
            kind="target",
        ),
    ]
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

CLI 的 `--plugin my_project` 会按插件前缀筛选已发现组件，并在唯一匹配时直接解析 `target` 组件（无需 `--script`）；多个同类组件请使用显式 `--dataset` / `--test` / `--target` / `--evaluator` 及版本参数。`evalkit verify` 会自动加载已安装插件以重算 manifest 中 dataset/test/target/evaluator/metric 的 digest；只有某组件定义来自脚本时才需要传 `--script`。CLI registry 同时自动注册内置 `target_predict@1.0.0` test 组件，脚本/插件只需提供 `@dataset`/`@target`/evaluator/metric 即可复用通用预测路径（见 §4.4）。

## 9. CLI 速查

| 命令 | 关键参数 | 说明 |
| --- | --- | --- |
| `evalkit init` | `[path]`, `--name`, `--force` | 生成项目清单、解耦的 `configs/{data,target,runtime,scoring}.yaml`、`pyproject.toml`、`src/<package>/` 插件包、`<project>/datasets/{raw,processed,golden,manifests}`、`<project>/reports/`、`<project>/outputs/`、`<project>/docs/index.md`、`<project>/scripts/README.md` 与 `<project>/tests/test_project.py`；默认拒绝覆盖已存在文件 |
| `evalkit run` | `--plugin`, `--script`, `--benchmark`, `--project`, `--mode`, `--seeds`/`--seed`, `--concurrency`, `--timeout-s`, `--runtime`, `--strict-lock`, `--dataset`/`--test`/`--target`/`--evaluator`/`--aggregator` 及 version、`--judge-config`, `--config`, `--resource-base-dir`, `--summary-only`, `--allow-metric-errors`, `--output-dir`, `--slurm`, `--dry-run`, Slurm 资源参数 | 运行实验/声明式 Benchmark 并生成 Manifest/记录/指标/Report；`--project` 从解耦配置加载默认值（与 `--benchmark` 互斥）；target 可由插件/Benchmark ref/脚本解析；`--config` 作为 dataset/target 运行时配置覆盖声明值；`--resource-base-dir` 指定锁定资源基准目录；`--timeout-s` 设置逐样本超时并进入 runtime config digest；metric error 默认非零退出 |
| `evalkit re-eval` | `run_id`, `--script`, `--plugin`, `--mode`, `--evaluator`（可重复）与 version、`--metric` 与 version、`--aggregator` 及 version、`--strict-lock`, `--new-run-id`, `--summary-only`, `--allow-metric-errors`, `--output-dir` | 零推理重评分并写入新 run/Report |
| `evalkit compare` | `run_ids...`, `--strict-lock`, `--script`, `--config`, `--aggregator`/`--aggregator-version`, `--output-dir` | 输出每指标 `mean`、`std`、`ci95_low`、`ci95_high`、`ok_count`、`skipped_count`、`aggregation` |
| `evalkit verify` | `run_id`, `--script`, `--config`, `--strict-lock`, `--allow-unresolved`, `--allow-metric-errors`, `--allow-missing-integrity`, `--resource-base-dir`, `--output-dir` | 始终执行严格校验（接受显式 `--strict-lock`）：Manifest/ArtifactRef/样本指纹/组件解析/文件完整性/锁定资源摘要；通常需 `--script`/插件定义，离线核验用 `--allow-unresolved`；缺失/不可读 `integrity.json` 默认返回非零，显式 `--allow-missing-integrity` 降级告警并输出 `integrity_checked: false` |
| `evalkit lock` | `--benchmark`, `--output`, `--check`, `--write`, `--script`, `--plugin`, `--config`, `--resource-base-dir` | 从 registry 补齐缺失组件 digest、从基准目录计算缺失资源 digest，校验 BenchmarkSpec；`--check` 与现有文件不一致返回非零 `StaleBenchmarkLock`；默认仅输出预览，写文件需 `--output` 或 `--write` |
| `evalkit validate` | `--benchmark`, `--script`, `--plugin`, `--config`, `--resource-base-dir` | 解析全部 refs/digests 与 resources，仅求值 dataset（`--config` 覆盖 runtime dataset config）报告样本数与内容摘要，不执行 target |
| `evalkit components` | `list|describe [ID]`, `--kind`, `--version`, `--plugin`, `--script`, `--config` | 枚举/描述 registry 组件（含自动注册的内置 `target_predict`） |

`--output-dir` 默认 `.evalkit/runs`；`--project` 模式下默认取 `runtime.yaml` 的 `output_dir`（相对项目根目录）。`evalkit run --slurm --dry-run` 不会调用真实 Slurm；`--dry-run` 必须与 `--slurm` 搭配。

## 10. 常见问题排查

| 现象 | 原因与处理 |
| --- | --- |
| `No dataset component found` | `evalkit run` 需要 `--script` 中定义 `@dataset`，或通过插件/显式 `--dataset` 提供数据集组件 |
| `No target component found` | 需要 `--script` 的 legacy target/build_target、`@target` 组件、`--target`/`--target-version` 或 `--plugin` 前缀下唯一 target 组件；声明式 Benchmark 可直接写入锁定 `target` ref |
| 声明式 Benchmark 报 `SchemaError` | `strict_lock` 必须为 true、字段不可多余、`metrics` 必须与 evaluator metadata 完全一致；文件必须是 `.yaml`/`.yml`/`.json` 或映射 |
| 声明式 Benchmark 报 `DigestMismatchError` | YAML/JSON 中 `ArtifactRef.digest` 与 registry/组件源码不一致；重新从 `__evalkit_ref__` 生成锁定引用 |
| `--project` 报 `SchemaError` | 检查 `evalkit.yaml` 的 `data`/`target`/`runtime`/`scoring` 路径是否存在、各 section 是否含未知字段；重复 seed、重复 `resource_id`、非法 `runtime` 均会 fail-closed |
| `--project` 与 `--benchmark` 同时出现 | 两者互斥；声明式 Benchmark 自带数据/目标/评分锁定，项目配置只服务组件式 `run` |
| `evalkit init` 报 `CliError` | 目标目录已有同名文件；确认后使用 `--force` 覆盖 |
| `latency_ms`/`token_usage` 为 `skipped` | 没有执行延迟或目标未返回保留键 `usage`；让 target/test 输出 `usage`，或检查 `EvaluationRecord` 字段 |
| `Report` 聚合为 `error`/`skipped` | 检查 `MetricSpec.missing_policy`（`nan`/`error` 在存在缺失时产出对应状态）与自定义 aggregator 返回值是否为有限数值 |
| `Report` 聚合为 `error` 且提示缺少 `weight` 或 `tp`/`fp`/`fn` | `weighted_mean` 需要 `details.weight`，`micro_f1` 需要 `details.tp/fp/fn`；缺失时 fail-closed 不再回退 mean |
| `Metric score ... outside MetricSpec.value_range` | evaluator 返回的 score 超出 `@metric(value_range=...)` 或非有限；按错误定位的 sample/metric 修正分数或声明范围 |
| `Run ... contains ... error metric(s)` | 默认阻断 CLI/verify；修复指标错误，或显式 `--allow-metric-errors` 放行（Python `allow_metric_errors=True`） |
| `Locked ... cannot be resolved from the registry` | `verify --strict-lock` 需要所有 manifest 引用可解析；补 `--script`/插件加载定义，或显式 `--allow-unresolved` 离线核验 |
| `Run ... is missing integrity.json` | 账本复制/迁移丢失 `integrity.json` 或被人为删除；严格校验 fail-closed，不会静默跳过；从可信备份恢复完整性清单或重新运行生成账本，仅在明确接受降级时使用 `--allow-missing-integrity`（输出 `integrity_checked: false` + warning） |
| `Target of type ... cannot be fingerprinted` | 为目标实现 `__evalkit_fingerprint__`/`fingerprint` 协议，或显式传入 `target_fingerprint` |
| `Resource not found: ...` | `ResourceRef.path` 相对 cwd 或 `--resource-base-dir` 解析后文件不存在；检查路径与 `--resource-base-dir` |
| `Resource digest mismatch ...` | 外部资源内容与 `ResourceRef.digest` 不符；恢复资源文件，或更新 ref digest 并重新锁定 Benchmark/重跑 |
| `Resource ... path escapes the base directory` | 资源路径或 symlink 越出基准目录；改为基准目录内的相对路径 |
| `Target must expose predict(sample) or be callable` | 目标未实现标准 `Target.predict(sample)` 且不可调用；按 §4.4 实现协议或改用 `predict_with_target` |
| `Target prediction must be a mapping` | `predict` 返回非字典/映射；返回 prediction dict（可含 `usage`/`trace` 保留键） |
| `Async targets are not supported` | 内置 `target_predict` 仅支持同步 predict；改用同步目标或自定义 test |
| `Dataset factory must accept runtime config ...` | `@dataset` 工厂声明了非 `config` 的必需参数；改名为 `config` 或接受 `**kwargs` |
| `StaleBenchmarkLock` | `evalkit lock --check` 发现 YAML 与当前生成结果不一致；重新运行 `evalkit lock --output ...` 或更新后提交 |
| `Remote target returned HTTP ...` | `HttpTarget` 请求失败；按 `RemoteTargetError.category`（`client`/`server`/`network`/`timeout`/`protocol`/`preflight`）定位 |
| `collect_components expects ...` | 传入的发现源不是 module/package/import 路径/可调用对象/可迭代组件集合 |
| `Stored object not found` / `Stored object digest mismatch` | 内容寻址存储对象缺失或被篡改；从可信来源重新 `put_file`/`put_bytes` |
| `Ambiguous evaluator/test component` | 同一 registry 中有多个同类组件；使用 `--evaluator` / `--evaluator-version` 或 `--test` 显式选择 |
| `Cannot hash callable source` | `@dataset` / `@test` 等组件必须定义在真实 `.py` 文件中（`inspect.getsource` 无法从 REPL 或交互式 lambda 提取源码） |
| `VersionLockError` | `strict_lock=True` 禁止隐式 `latest`；提供精确 SemVer 或使用带精确 `__evalkit_ref__` 的组件 |
| `DigestMismatchError` | 组件源码、Manifest 或落盘文件被修改；不要手工编辑 `executions.jsonl`/`manifest.json`，必要时重新运行 |
| `verify` 非零退出 | 常见于篡改 `manifest.json`/digest、缺失文件、未解析组件或 error metric；按错误 JSON 的 `type/message` 定位，fail-closed 不会静默回退 |
| IE alias 校验失败 | 传入的映射与 `alias_ref.digest` 不一致；显式传入同一映射或使用 `EntityAliasMap.from_aliases` 重新生成 |
| `fork()` DeprecationWarning | Python 3.14 下 PR-2 多进程测试的已知非阻断警告；不影响测试结果 |
| `--dry-run` 报错 | 必须同时传 `--slurm`；dry-run 只生成脚本/配置摘要/Manifest，不提交作业 |

## 11. 测试与治理

```bash
.venv/bin/python -m pytest -q evalkit/tests/
.venv/bin/evalkit --help
python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs
python3 scripts/secrets-scan.py --range origin/master..HEAD
```

### 11.1 GitHub Actions CI 与发布

- `.github/workflows/ci.yml`：在 pull request、`master` push、手动触发和 `workflow_call` 下运行 Python 3.11/3.14 pytest 矩阵、仓库内 docs checker、`git diff --check`、`scripts/secrets-scan.py` 变更范围扫描，以及 `python -m build` + `python -m twine check`。
- `.github/workflows/release.yml`：推送 `v*` tag 时复用 CI，校验 `v<TAG>` 与 `evalkit/pyproject.toml`/`evalkit/__init__.py` 版本一致，构建并 `twine check`，通过 `pypa/gh-action-pypi-publish` 与 GitHub OIDC `id-token: write` 发布到 PyPI。
- 一次性外部配置（仓库所有者完成）：在 PyPI 项目 `evalkit-core` 的 Trusted Publishers 添加 GitHub publisher（owner `lanshi17`、repo `EvalKit`、workflow `release.yml`、environment `pypi`），并在 GitHub 仓库创建 `pypi` environment（可加人工审批）。仓库不保存长期 PyPI token。
- 本地复现 CI 的关键命令：`.venv/bin/python -m pytest -q evalkit/tests/`、`python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs`、`git diff --check`、`python3 scripts/secrets-scan.py --range origin/master..HEAD`、`python -m build --outdir evalkit/dist evalkit`。

- 任务记录在 [docs/tasks/](tasks/)，验证证据在 [docs/evidence/](evidence/)。
- 设计记录见 [ADR-001](adr/ADR-001-core-contracts.md)、[ADR-002](adr/ADR-002-v1-completion-contracts.md)、[ADR-003](adr/ADR-003-fail-closed-hardening.md)、[ADR-006](adr/ADR-006-target-config-and-component-boundary.md)、[ADR-007](adr/ADR-007-runtime-config-resources-target-protocol.md) 与 [ADR-008](adr/ADR-008-rich-aggregation-resources-governance.md)。
- `evalkit/core/` 的纯净边界由 AST 契约门禁持续检查（禁止领域插件、Slurm 命令等业务依赖）。
- 修改 core 契约、Manifest/Output schema 或插件输出契约前，请先阅读 [AGENTS.md](../AGENTS.md) 的锁定规则与 [SPEC.md](../SPEC.md)。

### 11.2 升级、迁移与 target 配置语义

#### 1.0.8 → 1.0.9 深路径 import 迁移

- `call_target_builder` / `resolve_target` 自 1.0.8 起位于 `evalkit.core.targets`，并由 `evalkit` 与 `evalkit.core` 导出。旧代码 `from evalkit.core.runner import resolve_target, call_target_builder` 会抛 `ImportError`；请改为 `from evalkit import resolve_target, call_target_builder`、`from evalkit.core import ...` 或 `from evalkit.core.targets import ...`。
- `resolve_component` 的规范位置为 `evalkit.core.registry`（`evalkit.core.registry.__all__` 导出）；`evalkit.core.runner.resolve_component` 保留为同一函数的兼容 re-export，现有深路径 import 不变。
- 公共导入路径承诺为 `evalkit` 与 `evalkit.core`；完整版本历史见 [CHANGELOG](../CHANGELOG.md)。

#### `@target(config=...)`：锁定配置 vs 运行时配置

| 名称 | 来源 | 作用 |
| --- | --- | --- |
| 锁定配置（locked config） | `@target(..., config=...)` | 仅写入组件 metadata 并参与 `ArtifactRef.digest`，用于区分同源码不同锁定配置；不会传给工厂 |
| 运行时配置（runtime config） | CLI `--config`、`run_benchmark(target_config=...)`、`resolve_target(config=...)` | 构造 target 时传给工厂（仅当工厂签名接受 `config` 或 `**kwargs`）；不改变 `@target` 组件 digest |

- 两种配置不会自动合并或互相覆盖；工厂只接收运行时配置，未提供时为 `None`。
- 工厂签名协议：仅当存在名为 `config` 的参数（位置、仅位置或 keyword-only）或 `**kwargs` 时接收运行时配置；其他名称的位置参数不会被填入 config。存在无法满足的必需参数时 fail-closed 抛 `SchemaError`；无参数或仅含可选（非 `config`）参数的工厂按默认值调用。
- 建议：影响执行结果的开关放运行时配置；需要锁定组件身份的参数放 `@target(config=...)`，并在工厂默认值或实现中保持一致。

#### CLI target 解析优先级矩阵

| 场景 | 结果 |
| --- | --- |
| Benchmark 声明锁定 `target` ref | 使用声明 ref；同时传 `--target`/`--target-version` 抛 `CliError` |
| 显式 `--target`（可带 `--target-version`） | 按 id（和版本）解析组件；缺失或版本不存在抛 `CliError` |
| 无 `--plugin` 且无 `--target-version`，脚本命名空间含 legacy `target`/`TARGET`/`build_target`/`make_target` | 优先使用 legacy target（`manifest.target = null`） |
| `@target` 组件选择（`--plugin` 前缀过滤，或无 `--plugin` 时脚本注册组件优先） | 唯一候选自动选择；多个候选且无显式 `--target` 抛 `Ambiguous target component` |
| 指定 `--target-version` | 跳过 legacy，仅在匹配版本的 `@target` 组件中选择；无匹配抛 `CliError` |
| 指定 `--plugin` 但无匹配组件且存在 legacy 命名空间 target | 回退 legacy target；否则抛 `No target component found` |
| 无任何 target 来源 | 返回 `None`（由使用 target 的 test 决定后续行为） |

对应契约测试：`evalkit/tests/contract/test_cli_target_resolution_matrix.py` 与 `evalkit/tests/e2e/test_target_plugin_cli_e2e.py`。

#### 1.0.9 → 1.1.0 新特性与兼容说明

- 新增可选 `BenchmarkSpec`/`RunManifest` 字段：`dataset_config`、`target_config`、`resources`（默认 `null`/`[]`）；`schema_version` 保持 `1.0.0`，旧 manifest 无需迁移即可加载与校验。
- `@dataset` 工厂此前始终零参调用；现在若签名含名为 `config` 的参数或 `**kwargs` 会收到运行时配置（未传时为 `None`），零参或仅含可选非 `config` 参数的数据集行为不变。
- 新增标准 `Target` 协议与内置 `target_predict` test 组件；`SampleView`、`ResourceRef`、`resolve_resource`、`predict_with_target`、`target_predict`、`builtin_target_test_ref`、`register_builtin_target_test` 从 `evalkit` 与 `evalkit.core` 导出；`evalkit.core.runner` 继续 re-export seed 辅助。
- 设计记录见 [ADR-007](adr/ADR-007-runtime-config-resources-target-protocol.md)。

#### 1.1.0 → 1.2.0 新特性与兼容说明

- `MetricSpec` 新增可选字段 `weight_key`/`empty_policy`/`zero_denominator_policy`；默认值保持既有行为，旧指标 metadata 可加载。`@aggregator` 仅在首个参数名为 `records` 时接收 `AggregatorRecord`，否则保持 `list[float]`。
- `compare` 两 run 结果新增 `paired` 字段；单 run/多 run 为 `null`，既有 `mean`/`std`/`ci95_*` 字段不变。
- `@metric`/`@evaluator`/`@aggregator` 声明 `resources=` 时组件 digest 改变（资源 ref 排序后并入 digest），新运行会把资源写入 `RunManifest.resources`；未声明资源的组件 digest 不变。
- 新增公开 API：`AggregatorRecord`、`EmptyPolicy`、`ZeroDenominatorPolicy`、`ResourceResolver`、`collect_components`、`register_components`、`ContentAddressedStore`、`HttpTarget`、`RemoteTargetError`；CLI 新增 `lock`/`validate`/`components` 与 `--max-retries`/`--retry-backoff-s`。
- 设计记录见 [ADR-008](adr/ADR-008-rich-aggregation-resources-governance.md)。
