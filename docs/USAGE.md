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
- CLI 成功时向 stdout 输出 JSON（含 `run_id`、`run_ids`、`manifest`、`manifest_path`、`summary`、`seed_consumed`、`metric_summary`、`metric_error_count`、`metric_results`、`report`、`reports`、`report_path`）；`--summary-only` 输出紧凑载荷：省略逐样本 `metric_results`、per-run `scores`/`details`、paired `sample_ids`、`metric_summary` 的 `details` 以及顶层 `report`/`reports` 与内嵌 `summary.report`，保留按 metric 的 `metric_summary`（含 `status`/`ok_count`/`skipped_count`/`error_count`/`value`/`aggregation`/`direction`）与落盘 `report_path`；完整报告仍可从 `report_path` 读取。顶层 `evalkit --version` 输出 `evalkit <version>`。**stdout 专用于 JSON**：脚本/target/工厂打印到 stdout 的诊断信息会被重定向到 stderr，因此可以直接 `json.loads`；所有支持 JSON 输出的命令还接受 `--output FILE` 原子写出同一份 JSON（stdout 仍输出）。错误向 stderr 输出 JSON 并返回非零退出码；存在 `error` metric 时 `run`/`re-eval` 默认返回非零并以 `status="error"` 输出，需显式 `--allow-metric-errors` 放行。多 seed 时顶层 `run_id`/`manifest`/`summary`/`report`/`report_path` 指向首个（主）seed run，全部 seed 结果在 `run_ids` 与 `reports` 中；读取多 seed 结果应遍历 `run_ids`/`reports`，不要只看顶层 `report_path`。`summary`/顶层 `seed_consumed` 表示 test/adapter 是否接受并消费 seed；未接受 `seed`/`sample_seed` 参数时为 `false`。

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
│   ├── README.md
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
| `<project>/datasets/{raw,processed,golden,manifests}/` | 数据目录 | 标准四分类数据根；`<project>/datasets/README.md` 说明私有数据不入库；`<project>/datasets/processed/samples.jsonl` 为两条可直接运行的 JSONL 样本；`.gitignore` 默认忽略 `raw`/`processed`/`golden`/`manifests` 内容，仅保留 README、`.gitkeep` 与示例 `samples.jsonl` |
| `<project>/reports/`、`<project>/outputs/` | 报告与产物 | `<project>/reports/` 用于生成的评测报告与报告模板（`.gitignore` 忽略产物，保留 `.gitkeep` 与 `<project>/reports/templates/`）；`<project>/outputs/` 用于本地运行产物/临时输出（内容默认忽略，保留 `.gitkeep`） |
| `<project>/docs/index.md`、`<project>/scripts/README.md` | 文档与脚本 | 评估方法/指标文档与数据准备/报告辅助脚本入口 |
| `<project>/tests/test_project.py` | 项目测试 | 校验 `evalkit.yaml` 可加载、示例数据存在且插件包可注册组件 |

每个 section 既可写成文件路径，也可直接内联为 YAML mapping。Python 侧对应 `evalkit.core.project` 的 `ProjectConfig`、`DataSection`、`TargetSection`、`RuntimeSection`、`ScoringSection`；`load_project(path)` 解析清单并按关注点分别校验，未知字段、缺失文件、重复 seed 或重复 `resource_id` 均 fail-closed 抛 `SchemaError`。

`evalkit run --project evalkit.yaml` 的合并语义：

- `--project` 与 `--benchmark` 互斥。
- 项目中的 `script`/`plugin`/`test`/`dataset`/`target`/`evaluator`/`aggregator` 作为默认值；显式 CLI 参数优先。
- `data.config` 只传给 dataset 工厂，`target.config` 只传给 target 工厂；CLI `--config` 是两者的共享覆盖（同时注入脚本 `CONFIG` 与 `EVALKIT_CLI_CONFIG`）。
- `runtime.yaml` 的值仅在对应 CLI 参数缺省时生效；`--seeds`/`--seed`、`--runtime`、`--concurrency`、`--timeout-s`、`--max-retries`、`--retry-backoff-s`、`--output-dir`、`--judge-config`、`--target-fingerprint` 均可覆盖项目值。
- `script` 与相对 `output_dir` 相对项目清单所在目录解析，因此可从任意 cwd 执行 `--project /path/to/evalkit.yaml`。

重复执行 `evalkit init` 默认拒绝覆盖已存在文件；`--force` 显式覆盖，`--adopt-existing`/`--adopt` 仅补齐缺失的脚手架文件并保留既有文件，`--dry-run` 预览将写入/跳过/冲突的文件与 legacy 目录迁移建议。生成的 `src/<package>/example.py` 展示 dataset、target、test、metric 与 evaluator 的最小实现，并通过工厂声明的 `project_root` 参数解析数据路径（不再硬编码 `Path(__file__).parents[...]`），`<project>/datasets/processed/samples.jsonl` 为示例输入；`pyproject.toml` 注册 `evalkit.components` entry point，`evalkit.yaml` 同时通过 `script` 指向 `src/<package>/example.py` 以便安装前即可运行。在项目目录执行 `python -m pytest -q` 可运行自动生成的冒烟测试。

项目路径与诊断命令（1.2.5）：

```bash
evalkit validate --project evalkit.yaml          # 机器可读 status/diagnostics/summary JSON
evalkit validate --project evalkit.yaml --strict # warning 也视为失败
evalkit doctor                                   # 项目诊断 + legacy 目录迁移建议
evalkit paths --project evalkit.yaml             # root/datasets_root/reports_root/outputs_root 等
evalkit migrate --project evalkit.yaml           # dry-run 迁移清单与冲突检查
evalkit migrate --project evalkit.yaml --apply   # 仅无冲突时移动文件
```

- Python API：`from evalkit.paths import project_root, datasets_root, reports_root, outputs_root, project_paths, project_context, resolve_project_path`（`evalkit.core.paths` 同源；`evalkit.paths` 也可通过 `import evalkit; evalkit.paths` 访问）。解析顺序：显式 `start` → 活动 `project_context` → `EVALKIT_PROJECT_ROOT` → 最近 `evalkit.yaml` → cwd。
- YAML 插值：`load_project()` 会递归替换清单与 section 中的 `${PROJECT_ROOT}`、`${CONFIGS_ROOT}`、`${DATASETS_ROOT}`、`${RAW_ROOT}`、`${PROCESSED_ROOT}`、`${GOLDEN_ROOT}`、`${MANIFESTS_ROOT}`、`${REPORTS_ROOT}`、`${OUTPUTS_ROOT}`；未知 `${...}` 保留字面值。
- 工厂注入：`@dataset`/`@target` 工厂可声明 `project_root`（`Path`）和/或 `context`（`ProjectPaths`）参数，CLI/Python `eval_run(..., project_root=...)`/`run_benchmark(..., project_root=...)` 会在签名声明时注入；原有 `config`/`**kwargs` 协议不变。
- `evalkit validate --project`/`doctor` 检查：标准布局目录；`evalkit.yaml` 引用的 script 与四个 concern 文件；`<project>/configs/data.yaml` 的 `samples_file` 等路径与 `<project>/configs/target.yaml` 路径是否存在/占位符是否解析/是否指向项目外；数据集/目标/评分组件解析与 digest；资源校验；dataset 内容摘要；legacy/duplicate 数据目录（`<project>/data/`、`<project>/gold/`、`<project>/archive/`、`<project>/datasets/data/`、`<project>/benchmark/`、`<project>/deploy/evaluation/`）与外部 symlink 挂载；`.gitignore` 是否覆盖 datasets/reports/outputs 以及是否误跟踪研究数据；以及与显式 `--benchmark` 或 `<project>/benchmarks/` 下锁定 Benchmark 在 `benchmark_id`、`judge_config`、组件 ref/digest、`dataset_content_digest` 上的一致性。
- `evalkit migrate` 默认 dry-run，按 legacy `data`→`<project>/datasets/raw`、`gold`→`<project>/datasets/golden`、`archive`→`<project>/datasets/raw/archive` 建议或自定义 `--map SRC=DEST` 生成逐文件移动清单；目标已存在等冲突会整体拒绝并返回非零，只有 `--apply` 且无冲突才执行移动。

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
- 目录资源集合：`ResourceRef` 增加可选 `files: list[ResourceFile]`（每项 `path` + `digest`）。`build_resource_set(resource_id, version, path, base_dir=...)` 按相对路径排序遍历目录并生成逐文件摘要与聚合 `digest`（`resource_set_digest(files)`）；`resolve_resource` 对目录集合校验成员 containment、逐文件存在/摘要以及聚合摘要。`evalkit lock` 遇到目录资源路径会自动生成 `files` 清单；逐文件路径不得逃逸目录，重复路径/`resource_id` fail-closed。
- 运行前 core 解析并校验资源：`resolve_resource(ref, base_dir=...)` 检查路径 containment（含 symlink 解析）、要求常规文件（单文件模式）或目录（集合模式）并校验 SHA-256；缺失抛 `ArtifactNotFoundError`，摘要不符抛 `DigestMismatchError`，路径越界或非法声明抛 `SchemaError`。重复/冲突 `resource_id` fail-closed。
- `BenchmarkSpec.resources` 与 `RunManifest.resources` 记录锁定资源；资源路径默认相对进程 cwd，可用 `resource_base_dir` 或 CLI `--resource-base-dir` 指定。
- strict `verify_run` 会重新校验 manifest 资源摘要；`allow_unresolved=True` / `--allow-unresolved` 仅跳过缺失文件，不豁免摘要不符。插件/脚本可通过 `from evalkit.core import resolve_resource` 读取已验证资源文件。

#### 数据集内容锁定 `dataset_content_digest` 与组件别名

- `BenchmarkSpec` 新增可选 `dataset_content_digest`（`sha256:<64 hex>`）。`evalkit lock --content` 会解析 dataset 组件、按 `dataset_config` 求值样本并写入规范内容摘要；之后 `evalkit lock --check`、`evalkit validate --benchmark`、`run_benchmark`、`eval_run` 与 strict 流程都会重算并校验，数据变化抛 `DigestMismatchError`。未使用 `--content` 的旧锁定文件保持兼容（字段缺省 `null`）；已有该字段的文件在 `lock --check`/重锁时同样重算校验。
- `evalkit lock` 可传重复 `--benchmark` 或目录一次性锁定/`--check` 全部 `.yaml`/`.yml`/`.json` Benchmark；`--project evalkit.yaml` 复用项目 script/plugin 与 resource base dir，并在 Benchmark 未声明 `judge_config` 时写入 `<project>/configs/scoring.yaml` 的 `judge_config`，避免多处重复维护。
- 组件装饰器均支持 `aliases=`：`@dataset("new_id", version="1.5.0", aliases=["old_id", ("older_id", "1.0.0")])`；别名解析命中时发出 `DeprecationWarning`，仍校验传入 `ArtifactRef.digest` 与新组件一致，冲突别名注册抛 `RegistryConflictError`。`register_components` 与 CLI `--script` 会传播别名映射。
- 诊断输出：`evalkit validate --project`/`doctor` 输出 `components`（artifact_id/version/digest/kind）、`resolved_paths`（解析后的配置路径及存在/项目内标记）、`dataset_content_digest`；`evalkit run` 输出 `preflight` 块包含 dataset/target ref、内容摘要与解析后的配置路径，便于在运行前定位路径与金标版本错配。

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

#### Python API target 解析与 CLI 差异（1.2.3）

- `eval_run(..., target=...)` 接受三类输入：
  - 装饰后的 `@target` builder：自动调用 `resolve_target(..., config=target_config)` 构造运行时实例，并把该组件的 `ArtifactRef` 写入 `RunManifest.target`；
  - `ComponentRecord` / target `ArtifactRef`：从 registry 解析（`strict_lock` 生效），同样写入 manifest target ref；
  - 运行时 target 实例（实现 `predict(sample)`）或 legacy 可调用对象：保持旧透传契约，不解析组件。
- 运行前 fail-closed：装饰组件 kind 不是 `target`、显式 `target_ref` 与解析结果不一致，或内置 `target_predict` test 收到的 target 既无 `predict` 也不可调用时，在 dataset 求值、manifest 落盘、样本执行之前抛 `SchemaError`；不会再出现“每条样本都失败并记录为 `dirty_execution`”。使用内置 `target_predict` 时推荐传入实现 `predict(sample)` 的实例或 `@target` builder。
- CLI 与 Python API 的差异：CLI 除上述组件方式外还支持 legacy 脚本命名空间 `target`/`TARGET`/`build_target(config)` 与 `--target`/`--plugin` 选择（优先级见 §11.2 矩阵）；Python API 不会扫描脚本命名空间，需显式传入 builder/组件/实例。自定义 test 若使用非标准 target（如字典载荷），实例透传仍然有效；标准 target 协议请使用 `predict` 或可调用对象。
- 性能建议：CLI 每次 `evalkit run` 是新进程，会重新构造 target；需要跨多配置复用时使用 `evalkit plan`（同一进程按 target 组件 ref + 运行时配置 + 指纹缓存复用 target 实例）或 Python API 循环复用同一个 target 实例/在 `eval_run` 中传实例。

#### 样本级配对统计与比较族（1.2.3）

新增 `evalkit` / `evalkit.core` 导出：`paired_t_test`、`paired_bootstrap`、`holm`、`benjamini_hochberg`、`adjust_p_values`、`compare_family`。

```python
from evalkit.core import compare_family, holm, paired_bootstrap, paired_t_test

t = paired_t_test([0.1, 0.2, -0.05, 0.3])        # 双侧配对 t 检验摘要
boot = paired_bootstrap([0.1, 0.2, -0.05, 0.3], resamples=2000, seed=42)
adjusted = holm([0.01, 0.04, 0.03])               # 保留输入顺序
family = compare_family(
    ["base-run", "cand-a", "cand-b"],
    contrasts=[("base-vs-a", "base-run", "cand-a"), ("base-vs-b", "base-run", "cand-b")],
    family="primary",
    correction="holm",
    ledger=ledger,
)
payload = family.as_dict()["family"]
```

- `compare` 两 run 的 `paired` 字段在原有 `definition="candidate - baseline"`、`sample_ids`、`n`、`mean_diff`、`std`、`ci95_low`/`ci95_high` 基础上新增：`p_value`、`t_stat`、`df`、`t_test`、`bootstrap`（含确定性 CI 与 p 值）、`baseline_value`、`candidate_value`、`error_counts`、`missing`（`dataset_in_baseline`/`dataset_in_candidate`/`metric_in_baseline`/`metric_in_candidate`）与 `dataset`（`consistent`、`content_digests`、`fingerprints_match`）。
- 对齐与校验：按 `sample_id` 对齐；同一 `sample_id` 在两个 run 中的 `sample_fingerprint`（`input`+`reference`）不一致会抛 `DigestMismatchError`；缺失样本/非 ok 指标显式列在 `missing` 中，不再静默取交集；数据集内容摘要不一致标记 `dataset.consistent=false` 并保留缺失列表。
- 比较族：`compare(..., family="NAME", correction="holm"|"bh"|"none", contrasts=..., metrics=..., bootstrap_resamples=..., bootstrap_seed=...)` 或 `compare_family(...)` 在顶层输出 `family`：`family_id`、`correction`、`alpha`、`size`、`contrasts` 与 `tests`；每个 test 含 `contrast`、`metric`/`metric_id`/`version`、`baseline_run_id`/`candidate_run_id`、raw `p_value`、`p_holm`、`p_bh`、按 `correction` 选定的 `p_adjusted` 与 `significant`（`p_adjusted <= 0.05`），以及完整 `paired` 统计。`contrasts` 支持 `id=baseline:candidate` 字符串、`(id, baseline, candidate)` 元组或 `{"id","baseline","candidate"}` 映射；省略时默认以首个 run 为 baseline 比较其余 run。单 run 或 ≥3 run 的每指标 `paired` 仍为 `null`。
- CLI：`evalkit compare A B --family primary --correction holm --contrast base-vs-a=base-run:cand-a --bootstrap-resamples 2000 --output compare.json`；`--project` 复用项目脚本/输出目录与 scoring 聚合器默认值。

#### 失败 run 清理、重试与复用诊断（1.2.3）

- `ExperimentLedger.run_health(run_id)` 返回 `state`（`complete`/`failed`/`corrupt`）、`complete`/`failed` 布尔值、`execution_count`/`ok_count`/`failed_count`/`timeout_count`/`other_count`、`evaluation_count`/`metric_result_count`/`metric_error_count`、`missing_files`、`errors`、`integrity_present`。任一 `failed`/`timeout`/其他非 ok 执行、`error` 指标结果、缺失必需文件判定为 failed；manifest/记录解析失败判定为 corrupt。
- `ExperimentLedger.prune(run_ids, only_failed=False, dry_run=False)` 校验 run id 与 ledger root containment 后删除 run 目录；`only_failed=True` 拒绝删除 complete run；任一目标不存在或健康校验失败会在删除前整体 fail-closed。CLI：`evalkit prune RUN_ID [--failed-only] [--dry-run] [--project ...] --output-dir .evalkit/runs`。
- 干净重试：`evalkit run ... --run-id fail-1 --rerun-failed`（Python `eval_run(..., run_id="fail-1", rerun_failed=True)`）要求显式 `run_id`：存在 failed/corrupt run 时先 prune 再重新执行；complete run 会被拒绝并提示使用新 run id 或显式 prune。`run_benchmark(..., rerun_failed=True)` 同样支持。
- 复用已有 run id 时：manifest 一致且 run failed 时正常续跑并仅重跑失败/缺失样本；manifest 不一致抛 `RegistryConflictError`，消息列出差异字段、现有 run 状态以及 `rerun_failed`/`prune` 处理建议；健康 run 与计划期望配置不一致时 plan 会列出差异字段并拒绝复用。

#### 多实验 plan/suite 与实验元数据（1.2.3）

`evalkit.core.plan` 导出 `PlanSpec`、`StageSpec`、`ExperimentSpec`、`ContrastSpec`、`GateSpec`、`PLAN_SCHEMA_VERSION`、`PlanExperiment`、`load_plan`、`expand_plan_experiments`、`validate_plan_references`；CLI 提供 `evalkit plan PLAN.yaml`。

```yaml
schema_version: "1.0.0"
plan_id: pace-plan
project: evalkit.yaml          # 解耦项目清单（相对 plan 文件目录）
output_dir: .evalkit/runs      # 可选，默认取 project runtime.output_dir
family_id: primary
tags: [pace]
reuse_targets: true
stages:
  - id: development
    claim_scope: exploratory
    tags: [dev]
  - id: confirm
    claim_scope: confirmatory
    depends_on: [development]
    gates:
      - id: primary_gate
        contrast: main
        metric: accuracy
        min_delta: 0.0
        max_p_adjusted: 0.05
  - id: external_holdout
    status: external
    reason: external holdout protocol
experiments:
  - id: baseline
    stage: development
    run_id: baseline-v1
    target_config: {bias: 0}
    evaluator: my_eval
  - id: candidate
    stage: development
    target_config: {bias: 1}
    evaluator: my_eval
  - id: sweep
    stage: development
    axes:
      target_config.prompt: [p1, p2]
    exclude:
      - target_config.prompt: p2
    evaluator: my_eval
  - id: confirm_arm
    stage: confirm
    run_id: confirm-v1
    target_config: {bias: 1}
    evaluator: my_eval
contrasts:
  - id: main
    baseline: baseline
    candidate: candidate
    family: primary_template
    correction: holm
  - id: confirm_main
    baseline: baseline
    candidate: confirm_arm
    family: confirm_family
    correction: holm
```

- 模型字段：`StageSpec` 含 `claim_scope`（默认 `exploratory`）、`confirmatory_allowed`（默认仅 `confirmatory` 作用域为真；显式 `true` 必须搭配 `claim_scope="confirmatory"`）、`status`（`active|blocked|external`）、`depends_on`、`reason`、`family_id`、`tags`、`gates`；`ExperimentSpec` 可覆盖 dataset/target/test/evaluator/aggregator 及其 version/config、seeds、benchmark_id、mode、plugin、script、family_id、tags，含 `axes` 矩阵轴（点路径如 `target_config.model`）与 `exclude` 排除规则；`ContrastSpec` 含 baseline/candidate/family/correction(`holm|bh|none`)/metrics。stage/experiment/contrast 支持映射或带 `id` 的列表写法；阶段依赖环、未知引用、同族混用 correction、门控跨族未完成等均 fail-closed 抛 `SchemaError`。
- 执行语义：按依赖拓扑顺序执行 active 阶段；矩阵轴展开生成派生实验 id，按生效配置（含阶段元数据，排除 experiment id）去重并记录 `aliases`；已有健康 run 复用前校验组件/配置/数据内容摘要/目标指纹/运行环境/运行时配置一致，并记录共享基线被哪些阶段/实验引用；共享基线可跨阶段引用，但 confirmatory 阶段拒绝复用 `claim_scope` 非 confirmatory 或 `confirmatory_allowed=False` 的 run。blocked/external 阶段不执行，依赖其上的阶段标记 blocked；门控失败阶段标记 gated，依赖阶段 blocked，命令输出 `status="gated"` 并返回非零退出码。
- 门控条件：`min_delta`/`max_delta` 约束 paired mean_diff，`min_value`/`max_value` 约束 candidate 指标值，`max_p_adjusted` 约束族校正后 p 值，`require_no_errors=true`（默认）要求无 metric error 且至少一个配对样本；结果包含逐条 `conditions` 与 `reasons`。
- 报告：默认保存到 `<ledger_root_parent>/plans/<plan_id>/report.json`（同时可通过 `--output FILE` 写出响应 JSON），包含 `stages`（状态/claim scope/门控/实验）、`experiments`（action=`executed|reused|deduplicated|skipped`、alias_of、manifest metadata、指标摘要）、`runs`（run_id → 引用阶段/实验）、`families`（各族 tests 与 p 值）和 `summary` 计数。
- `RunManifest` 新字段：`stage_id`、`experiment_id`、`family_id`、`claim_scope`、`confirmatory_allowed`、`tags`；`eval_run`/`run_benchmark` 接受同名关键字；`confirmatory_allowed=True` 与 `claim_scope` 非 `confirmatory` 组合会被拒绝；旧 manifest 默认加载为新字段缺省值（`confirmatory_allowed=false`、`tags=[]`）。
- 性能：`evalkit plan` 默认 `reuse_targets: true`，同一进程内按 `(target 组件 ref/脚本来源, 运行时 target 配置, 目标指纹)` 缓存并复用已构造 target；设置 `reuse_targets: false` 可每次重新构造。`evalkit run` 每次新进程仍会重新构造 target，需要多配置复用时优先使用 `plan` 或 Python API 传入共享 target 实例。

#### 组件发现与插件前缀规则（1.2.3）

- `register_components(registry=None, *sources, include_builtin=True)`：默认先将内置 `target_predict@1.0.0` test 注册进目标 registry，并把它与所有注册组件以 `ComponentRecord` 列表返回（因此 `{record.kind for record in records}` 包含 `"test"`），`include_builtin=False` 仅返回 sources 的组件；`register_builtin_target_test(registry)` 保持注册并返回锁定 `ArtifactRef`，可用 `registry.resolve_ref(ref, kind="test")` 获取 `ComponentRecord`。
- 插件前缀规则：`--plugin NAME` 仅匹配 artifact id 等于 `NAME` 或以 `NAME_` / `NAME.` 开头的组件；建议项目组件统一使用 `<plugin>_` 前缀，或始终显式传 `--dataset`/`--test`/`--target`/`--evaluator` 与版本。
- 加载与选择优先级：CLI registry 先注册内置组件，再加载已安装 `evalkit.components` entry points，最后执行 `--script` 并把脚本目录加入 `sys.path`；选择时显式组件 id（含 `--target`/`--dataset`/`--test`/`--evaluator` 及 version）优先，其次 `--plugin` 前缀过滤候选，其次脚本注册组件（非 plugin 模式），最后全部已发现候选中唯一匹配；`target` 另有 legacy 脚本命名空间回退（见 §11.2 矩阵）。同名同版本组件 digest 冲突会 fail-closed。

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
| `evalkit init` | `[path]`, `--name`, `--force`, `--dry-run`, `--adopt-existing`/`--adopt` | 生成项目清单、解耦的 `<project>/configs/{data,target,runtime,scoring}.yaml`、`pyproject.toml`、`src/<package>/` 插件包、`<project>/datasets/{raw,processed,golden,manifests}`（含 `README.md` 与 `.gitkeep`/示例数据）、`<project>/reports/`、`<project>/outputs/`、`<project>/docs/index.md`、`<project>/scripts/README.md` 与 `<project>/tests/test_project.py`；`.gitignore` 默认忽略 datasets 内容与 reports/outputs 产物；默认拒绝覆盖已存在文件，`--adopt-existing` 仅补缺失文件，`--dry-run` 只预览 |
| `evalkit run` | `--plugin`, `--script`, `--benchmark`, `--project`, `--mode`, `--seeds`/`--seed`, `--concurrency`, `--timeout-s`, `--runtime`, `--strict-lock`, `--dataset`/`--test`/`--target`/`--evaluator`/`--aggregator` 及 version、`--judge-config`, `--config`, `--resource-base-dir`, `--summary-only`, `--allow-metric-errors`, `--rerun-failed`, `--output-dir`, `--output`, `--slurm`, `--dry-run`, Slurm 资源参数 | 运行实验/声明式 Benchmark 并生成 Manifest/记录/指标/Report；stdout 仅 JSON（组件诊断转 stderr），`--output FILE` 写 JSON；`--project` 从解耦配置加载默认值（与 `--benchmark` 互斥）；target 可由插件/Benchmark ref/脚本解析；`--config` 作为 dataset/target 运行时配置覆盖声明值；`--summary-only` 去除 per-run `scores`/`details`、paired `sample_ids`、`metric_summary` `details` 与重复 report 块；`--resource-base-dir` 指定锁定资源基准目录；`--timeout-s` 设置逐样本超时并进入 runtime config digest；metric error 默认非零退出；`--rerun-failed` 需配合显式 `--run-id` 仅替换 failed/corrupt run |
| `evalkit re-eval` | `run_id`, `--script`, `--plugin`, `--project`, `--mode`, `--evaluator`（可重复）与 version、`--metric` 与 version、`--aggregator` 及 version、`--strict-lock`, `--new-run-id`, `--summary-only`, `--allow-metric-errors`, `--output-dir`, `--output` | 零推理重评分并写入新 run/Report；`--project` 复用项目 script/output_dir 与 scoring 默认值 |
| `evalkit compare` | `run_ids...`, `--strict-lock`, `--script`, `--project`, `--config`, `--aggregator`/`--aggregator-version`, `--family`, `--correction`, `--contrast`, `--bootstrap-resamples`, `--bootstrap-seed`, `--output-dir`, `--output` | 输出每指标 `mean`、`std`、`ci95_low`、`ci95_high`、`ok_count`、`skipped_count`、`aggregation`、两 run 的 `paired`，以及声明 family/contrast 时的 raw/Holm/BH p 值；`--project` 复用项目上下文 |
| `evalkit verify` | `run_id`, `--script`, `--project`, `--config`, `--strict-lock`, `--allow-unresolved`, `--allow-metric-errors`, `--allow-missing-integrity`, `--resource-base-dir`, `--output-dir`, `--output` | 始终执行严格校验（接受显式 `--strict-lock`）：Manifest/ArtifactRef/样本指纹/组件解析/文件完整性/锁定资源摘要；通常需 `--script`/插件定义，`--project` 可提供 script/output_dir，离线核验用 `--allow-unresolved`；缺失/不可读 `integrity.json` 默认返回非零，显式 `--allow-missing-integrity` 降级告警并输出 `integrity_checked: false` |
| `evalkit prune` | `run_ids...`, `--failed-only`, `--dry-run`, `--project`, `--output-dir`, `--output` | 删除指定 run 目录（含主动保护的 `--failed-only`）；输出 `pruned` 列表 |
| `evalkit plan` | `PLAN.yaml`, `--output-dir`, `--output`, `--rerun-failed`, `--strict-lock`, `--bootstrap-resamples`, `--bootstrap-seed` | 执行多实验计划：按依赖执行/复用 run、门控、claim scope、矩阵展开与去重、target 复用，写耦合报告；门控失败 `status="gated"` 返回非零 |
| `evalkit lock` | `--benchmark`（可重复或目录）, `--project`, `--output`, `--check`, `--write`, `--content`, `--script`, `--plugin`, `--config`, `--resource-base-dir` | 从 registry 补齐缺失组件 digest、从基准目录计算缺失资源 digest（目录资源生成 `files` 清单），校验 BenchmarkSpec；`--content` 记录 dataset 内容摘要并在 `--check` 时重算；`--project` 提供默认 script/plugin/resource base dir 并从 `<project>/configs/scoring.yaml` 填充缺失 `judge_config`；支持批量锁定/检查；`--check` 与现有文件不一致返回非零 `StaleBenchmarkLock`；默认仅输出预览，写文件需 `--output` 或 `--write` |
| `evalkit validate` | `--benchmark`（可重复）, `--project`, `--script`, `--plugin`, `--config`, `--resource-base-dir`, `--strict`, `--output` | `--benchmark` 模式解析全部 refs/digests 与 resources，仅求值 dataset（`--config` 覆盖 runtime dataset config）报告样本数、内容摘要与解析路径，不执行 target；`--project` 模式输出布局/路径/组件/gitignore/legacy 目录/benchmark 一致性 `status`/`diagnostics`/`summary` JSON，`--strict` 对 warning 失败；可同时指定两者 |
| `evalkit components` | `list|describe [ID]`, `--kind`, `--version`, `--plugin`, `--script`, `--config` | 枚举/描述 registry 组件（含自动注册的内置 `target_predict`） |
| `evalkit doctor` | `--project`, `--strict`, `--output` | 项目诊断（默认查找 cwd/祖先 `evalkit.yaml`），输出与 `validate --project` 相同的诊断字段及 legacy 目录/迁移建议 |
| `evalkit paths` | `--project`, `--output` | 输出项目根、configs/datasets/raw/processed/golden/manifests/reports/outputs 等解析路径与 reports/outputs 职责边界 |
| `evalkit migrate` | `--project`, `--map SRC=DEST`（可重复）, `--apply` | 默认 dry-run 输出逐文件迁移清单与冲突检查；`--apply` 仅在无冲突时移动文件并清理空 legacy 目录 |
| `evalkit --version` | 顶层选项 | 输出 `evalkit <version>` 并退出 0，无需子命令 |

`--output-dir` 默认 `.evalkit/runs`；`--project` 模式下默认取 `runtime.yaml` 的 `output_dir`（相对项目根目录）。`evalkit run --slurm --dry-run` 不会调用真实 Slurm；`--dry-run` 必须与 `--slurm` 搭配。

## 10. 常见问题排查

| 现象 | 原因与处理 |
| --- | --- |
| `No dataset component found` | `evalkit run` 需要 `--script` 中定义 `@dataset`，或通过插件/显式 `--dataset` 提供数据集组件 |
| `No target component found` | 需要 `--script` 的 legacy target/build_target、`@target` 组件、`--target`/`--target-version` 或 `--plugin` 前缀下唯一 target 组件；声明式 Benchmark 可直接写入锁定 `target` ref |
| Python API 传入 `@target` builder 后样本全部 `dirty_execution` | 1.2.3 起 `eval_run` 自动解析装饰 builder；若仍失败请检查组件 kind 是否为 `target`、工厂 `config` 参数协议与显式 `target_ref` 是否匹配；错误已前移到运行前 `SchemaError` |
| CLI stdout 无法 `json.loads` / 业务日志混入输出 | 1.2.3 起 target/组件 stdout 自动重定向到 stderr；如需把完整 JSON 落文件使用 `--output FILE`（仍同时写 stdout） |
| `Already bound to a different manifest` / 失败 run 无法重试 | 检查错误中的差异字段与 run 状态；失败 run 可用 `evalkit prune RUN_ID --failed-only` 清理，或 `evalkit run ... --run-id RUN_ID --rerun-failed` 显式替换；健康 run 拒绝被 `--rerun-failed` 覆盖 |
| `register_components` 结果里没有 test 组件 | 1.2.3 起默认包含内置 `target_predict` 记录；显式 `include_builtin=False` 时仅返回 sources 组件，或检查插件前缀是否与组件 id 匹配（`id == plugin` 或 `<plugin>_`/`<plugin>.` 前缀） |
| `evalkit plan` 报 `cannot reuse` / `gated` / `blocked` | confirmatory 阶段不能复用 `claim_scope` 非 confirmatory 或 `confirmatory_allowed=false` 的 run；门控失败会使依赖阶段阻塞并返回非零，检查报告 `stages[].gates[].reasons`；blocked/external 阶段不会执行 |
| `compare` 报 `Paired sample fingerprints differ` | 两个 run 同一 `sample_id` 的输入/参考内容不同，不能做样本级配对；恢复相同数据集内容后重跑，或只比较配置一致的 run |
| 声明式 Benchmark 报 `SchemaError` | `strict_lock` 必须为 true、字段不可多余、`metrics` 必须与 evaluator metadata 完全一致；文件必须是 `.yaml`/`.yml`/`.json` 或映射 |
| 声明式 Benchmark 报 `DigestMismatchError` | YAML/JSON 中 `ArtifactRef.digest` 与 registry/组件源码不一致；重新从 `__evalkit_ref__` 生成锁定引用 |
| `--project` 报 `SchemaError` | 检查 `evalkit.yaml` 的 `data`/`target`/`runtime`/`scoring` 路径是否存在、各 section 是否含未知字段；重复 seed、重复 `resource_id`、非法 `runtime` 均会 fail-closed |
| `--project` 与 `--benchmark` 同时出现 | 两者互斥；声明式 Benchmark 自带数据/目标/评分锁定，项目配置只服务组件式 `run` |
| `evalkit init` 报 `CliError` | 目标目录已有同名文件；确认后使用 `--force` 覆盖，或使用 `--adopt-existing` 仅补齐缺失文件、`--dry-run` 预览 |
| `evalkit validate --project`/`doctor` 有 diagnostics | 按 `code`/`path` 修复：`config_path_missing`/`manifest_file_missing`/`script_missing` 指向缺失文件，`component_unresolved` 检查组件注册与版本，`legacy_data_directory`/`duplicate_data_directory` 用 `evalkit migrate` 规划迁移，`gitignore_uncovered`/`gitignore_tracked_data` 更新 `.gitignore` 并处理已跟踪数据，`benchmark_id_mismatch`/`judge_config_mismatch`/`component_lock_mismatch`/`dataset_content_digest_mismatch` 重新对齐 `evalkit.yaml`/`<project>/configs/scoring.yaml`/Benchmark 或重新锁定；`--strict` 会把 warning 也判为失败 |
| `evalkit lock --check` 报 data digest 变化 / `validate --benchmark` 报 DigestMismatchError | 锁定文件包含 `dataset_content_digest`，但当前 dataset 解析出的金标/样本内容已变化；确认数据变更后用 `evalkit lock --benchmark ... --write --content` 重新锁定，或回滚数据 |
| `Resource set ...` / 目录资源校验失败 | 检查 `ResourceRef.files` 是否覆盖当前目录全部文件、逐文件摘要与聚合摘要是否匹配；目录资源由 `evalkit lock` 生成，避免手工维护 SHA256SUMS；不要修改已锁定资源内容 |
| 组件改名后旧 run `verify` 找不到组件 | 在新组件装饰器上声明 `aliases=["旧id"]` 或 `aliases=[("旧id","旧版本")]`（并加载定义脚本/插件），别名解析会发 `DeprecationWarning` 且仍校验旧 ref digest |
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
- 设计记录见 [ADR-001](adr/ADR-001-core-contracts.md)、[ADR-002](adr/ADR-002-v1-completion-contracts.md)、[ADR-003](adr/ADR-003-fail-closed-hardening.md)、[ADR-006](adr/ADR-006-target-config-and-component-boundary.md)、[ADR-007](adr/ADR-007-runtime-config-resources-target-protocol.md)、[ADR-008](adr/ADR-008-rich-aggregation-resources-governance.md)、[ADR-009](adr/ADR-009-feedback-batch-targets-stats-plans.md)、[ADR-010](adr/ADR-010-compact-summary-version-and-discovery-warning.md) 与 [ADR-011](adr/ADR-011-project-paths-checks-resource-sets-aliases.md)。
- `evalkit/core/` 的纯净边界由 AST 契约门禁持续检查（禁止领域插件、Slurm 命令等业务依赖）。
- 修改 core 契约、Manifest/Output schema 或插件输出契约前，请先阅读 [AGENTS.md](../AGENTS.md) 的锁定规则与 [SPEC.md](../SPEC.md)。

### 11.2 升级、迁移与 target 配置语义

#### 1.2.4 → 1.2.5 新特性与兼容说明

- `evalkit init` 模板新增 `<project>/datasets/README.md` 与覆盖 datasets 内容/reports 产物的 `.gitignore` 规则；`--dry-run`/`--adopt-existing` 为新增选项，默认覆盖保护不变。
- 新增 `evalkit.paths` / `evalkit.core.paths` 路径 API、`load_project` 项目根变量插值、dataset/target 工厂 `project_root`/`context` 注入，以及 `evalkit validate --project`/`doctor`/`paths`/`migrate` 命令。既有项目无需迁移即可加载；如配置中使用 `${PROJECT_ROOT}` 等变量会由 `load_project` 展开，未知 `${...}` 保持原样。
- `ResourceRef` 新增可选 `files` 目录集合字段；既有单文件 `ResourceRef` 行为不变。`BenchmarkSpec` 新增可选 `dataset_content_digest`，默认 `null`，旧锁定文件兼容；需要锁定数据内容时使用 `evalkit lock --content`。
- `evalkit lock --benchmark` 现接受重复参数或目录；单 Benchmark 的输出字段保持兼容，多 Benchmark 输出 `benchmarks` 列表。`evalkit lock --project` 会从 `<project>/configs/scoring.yaml` 填充缺失的 `judge_config`。
- 装饰器 `aliases=` 为可选能力；未声明 aliases 的组件 digest/行为不变。别名解析发出 `DeprecationWarning`，建议新锁定文件统一使用新组件 id 并逐步淘汰别名。
- `evalkit validate --benchmark` 新增 `resolved_paths`/`diagnostics`/`locked_dataset_content_digest` 字段；`evalkit run` 新增 `preflight` 字段；既有字段含义不变。
- 设计记录见 [ADR-011](adr/ADR-011-project-paths-checks-resource-sets-aliases.md)。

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

#### 1.2.3 → 1.2.4 新特性与兼容说明

- `evalkit --version` 现可直接输出 `evalkit <version>`，无需子命令。
- `run`/`re-eval --summary-only` 输出更紧凑：去除 per-run `scores`/`details`、paired `sample_ids`、`metric_summary` 的 `details`、顶层 `report`/`reports` 与内嵌 `summary.report`；完整报告仍从 `report_path` 读取。未使用 `--summary-only` 时输出形状不变。
- `register_components` 若发现内置 `target_predict` 在调用前已被注册（如插件仍手动调用 `register_builtin_target_test()`），每个 registry 发出一次 `DeprecationWarning`；请移除手动调用或传 `include_builtin=False`。
- 设计记录见 [ADR-010](adr/ADR-010-compact-summary-version-and-discovery-warning.md)。

#### 1.2.2 → 1.2.3 新特性与兼容说明

- `RunManifest` 新增默认值的实验元数据字段 `stage_id`/`experiment_id`/`family_id`/`claim_scope`/`confirmatory_allowed`/`tags`；旧 manifest 无需迁移即可加载，新字段进入 manifest identity；`confirmatory_allowed=true` 仅允许与 `claim_scope="confirmatory"` 搭配。
- `eval_run(..., target=...)` 现在自动解析 `@target` builder、`ComponentRecord` 与 target `ArtifactRef`；显式 `target_ref` 与解析结果不一致或内置 `target_predict` 收到非法 target 会在运行前抛 `SchemaError`。旧 runtime target 实例与可调用对象用法不变。
- `compare` 两 run 的 `paired` 字段新增 p 值/bootstrap/缺失配对/数据集与误差统计；`ComparisonResult.as_dict()` 增加 `family` 字段（未声明 family/contrasts 时为 `null`）；`compare(..., family=...)`/`compare_family` 输出 raw 与 Holm/BH 调整 p 值。单 run 或 ≥3 run 的每指标 `paired` 仍为 `null`。
- `register_components` 默认多注册/返回一个内置 `target_predict` 记录；需要旧的仅 sources 返回值时传 `include_builtin=False`。
- CLI 新增 `prune`、`plan` 命令，`run --rerun-failed`，`verify`/`compare`/`re-eval`/`prune` 的 `--project`，`compare` 的 family/correction/contrast/bootstrap 参数，以及 run/compare/verify/re-eval/prune/plan 的 `--output FILE`；stdout 现在只包含 JSON，组件/target 打印的诊断改写到 stderr。
- 设计记录见 [ADR-009](adr/ADR-009-feedback-batch-targets-stats-plans.md)。
