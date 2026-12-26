# 测试与规范

## 写不写测试

**默认不写。** 需要新增测试、fixture、mock 或测试配置时，先提出来获批。

唯一例外：**修 bug 必须补 1 条复现该 bug 的最小回归**。写不出复现，说明还没找到根因。

现有测试必须跑；测试红了先报告，不要改测试让它变绿。

## 并行跑测（pytest-xdist）

非 Qt 档默认并行；Qt 档默认串行。以下是踩过的坑与规矩。

### 档位约定

| 档 | 并行 | 说明 |
|---|---|---|
| `fast` / `validate` / `full` 的 `not ui` 段 | **默认 `-n auto`** | 实测 1805 个用例从数分钟降到 40s |
| `ui-retest` / `full` 的 ui 段 | **默认串行** | 用 `EVE_TEST_PARALLEL_UI=1` 显式开启并行 |

`EVE_TEST_JOBS=0` 全局退回串行。

### 硬规矩

1. **Qt 档并行必须 `--dist loadfile`**：按文件分发，不把一个文件的用例拆到不同 worker。
   按用例分发（默认 `--dist load`）会破坏文件级隔离，实测比串行还慢。
2. **碰系统级单例的用例要加 `xdist_group` 锁到同一 worker**。
   已知单例：**Windows 剪贴板**（多进程同写报 `OleSetClipboard: COM error 0x800401d0`）。
   目前全仓只有 6 个用例真碰剪贴板。
3. **并行跑测失败，不许「退回串行」了事**：先看栈判断是哪一类（见下）。

### 卡死时怎么读栈

跑了带 `faulthandler` 的转储后，按最内层帧分两类：

| 栈的形状 | 含义 | 处置 |
|---|---|---|
| `pytestqt/plugin.py::_process_events` ← `pytest_runtest_setup` | Qt 侧卡在事件循环，通常是 QML 宿主构造/析构的时序问题 | 降低 worker 数复跑确认；串行能过就说明是并发时序，不是用例写错 |
| 只有 `execnet/gateway_base.py::serve` | worker 空闲在等命令 | 问题在控制器或别的 worker，不是这个 worker |

**两种分发的实测差异（2026-11-30）**：

| 分发 | 结果 |
|---|---|
| `--dist loadfile` `-n 3` | **238s 跑完**，未卡死（4 个失败：2 个剪贴板、1 个噪声、1 个待查） |
| `--dist loadgroup` `-n 3` | **卡死**（2 次 faulthandler 超时）—— 把 16 个剪贴板用例压到一个 worker，反而拉长了该 worker 的 QML 操作序列，更容易撞 UUID 析构死锁 |
| `--dist loadfile` `-n 4` | 三次里两次卡死 |

结论：**Qt 档并行用 `--dist loadfile` + `-n 3`，不要用 `loadgroup`**。

2026-11-30 实测：ui 档 `-n 4 --dist loadfile` 三次里两次卡死，转储都停在
`processEvents` ← `pytest_runtest_setup`，事故点前一个用例是 `test_qml_industry_shell.py` 的
QML 外壳用例，超时的下一个用例是 `test_blueprint_bulk_plan.py` 的纯逻辑用例。
即 `QQuickWidget` 家族的析构/构造死锁（见上文「DeferredDelete」一节），与用例本身无关。

### 桩文件系统时按路径判断

```python
# ✅ 按路径：实现多查一次也不会崩
mock_exists.side_effect = lambda path: str(path).endswith(".part")

# ❌ 按次数：实现多调一次 exists 就 StopIteration，测试以「和改动无关」的样子红
mock_exists.side_effect = [False, True]
```

2026-11-30 实例：`services.importers.sde_cache.ensure_sde_zip` 增加了「换源核对」分支后
多查了一次 `os.path.exists`，`TestEnsureSdeZip` 两个用例立刻报 `StopIteration`。
改用真实临时文件（`tmp_path`）+ 按路径判断后，同一份实现连改都不用。

## 测试框架

| 工具 | 版本 | 用途 |
|------|------|------|
| pytest | ~9.0 | 测试运行器 |
| pytest-qt | ~4.5 | Qt UI 测试 |
| pytest-cov | ~5.0 | 覆盖率统计 |
| pytest-asyncio | ~1.3 | 异步测试支持 |

## 运行测试

**统一走 `scripts/run_tests.sh`**（默认 `validate`）。它自己解析 `.venv` 里的解释器，
不依赖你先把虚拟环境激活：

```bash
scripts/run_tests.sh            # validate：全部业务/DB/计算，跳过 Qt
scripts/run_tests.sh fast       # 纯计算/轻服务白名单
scripts/run_tests.sh ui-retest  # 只有 Qt 界面 + 真 QThread，改动涉及 UI 时优先
scripts/run_tests.sh target     # 只跑 git 变更相关；纯文档/配置变更会自动跳过
scripts/run_tests.sh full       # validate + ui-retest 两阶段
```

> 耗时（2026-09-17 实测，空载）：`validate` 58s、`ui-retest` 221s、`full` ≈ 4.7min。
> 机器负载高时 `ui-retest` 曾达 445s（`full` ≈ 8.4min）—— 差别很大，别按某一个数去卡。
> 变化趋势见本页「测试分档与标记」。
> `target` 的耗时**取决于变更范围**（改一个服务可能只选中几个文件，改跨层模块会选中上百个）——
> 没有固定值，纯文档/配置变更则秒退。

开发循环用 `fast` / `target`，日常回归用 `validate`；**`full` 的时机由用户定**，不主动跑。

想直接调 pytest 也可以（**必须用虚拟环境里的解释器**，裸 `python` 可能是没装 pytest 的
系统解释器，失败会被管道吞掉）：

```bash
.venv/Scripts/python.exe -m pytest tests/ -q -m "not ui"
.venv/Scripts/python.exe -m pytest tests/test_scoring_service.py -v
.venv/Scripts/python.exe -m pytest tests/ -k "test_calc" -v
.venv/Scripts/python.exe -m pytest --lf          # 只重跑上次失败的
```

> ⚠️ **本地跑 pytest 时不要自己设 `QT_QPA_PLATFORM`**。测试套件没有设它：Windows 上默认走原生平台，
> `offscreen` 只给 Linux CI（runner 无显示器）与 `scripts/shell_snapshot.py` 用。
> 在 Windows 上强行 `QT_QPA_PLATFORM=offscreen` 跑 `test_qml_*.py` 会让 `PageHost` 加载页签时挂死
> —— 表现为卡满 `pyproject.toml` 里 `faulthandler_timeout = 120` 的整点超时、栈停在
> `tests/qml_page_load.py::page_host`（2026-09-26 实测，同一用例去掉该变量后 1.3s 通过）。
>
> **这条现在有硬门**：`tests/conftest.py` 的 `offscreen_is_forbidden()` 在
> 「Windows + `QT_QPA_PLATFORM=offscreen`」时会**直接拒绝这次跑测**并打印原因（逃生开关
> `EVE_ALLOW_OFFSCREEN_TESTS=1`）。2026-10-05 又踩了一次同一个坑：`tests/test_qt_noise.py`
> 真平台 2.36s 通过、offscreen 卡死；`tests/test_qml_dialogs.py` 同样是「offscreen 卡第一个用例、
> 真平台全绿」。判定表见 `tests/test_test_env_guards.py`。

## 测试分档与标记

档位由 `pyproject.toml` 的 `markers` 驱动，**只有两个**：

| 标记 | 含义 | 归入哪一档 |
|------|------|-----------|
| `fast` | 纯计算 / 轻服务白名单 | `fast` 档 |
| `ui` | Qt 界面 + 真 QThread | `ui-retest` 档 |
| （无标记） | 其余全部 | `validate` 档 |

```python
pytestmark = pytest.mark.ui  # 整个文件是 Qt 用例时的常见写法
```

> **`fast` 是 marker 白名单，不是自动分类**：2026-10-17 实测 `-m fast` ≈ 799 条，其中 **122 条
> 同时带 `ui` 标记**（历史按「跑得快」加的，会同时进 fast 与 ui-retest）；要纯计算/轻服务集合用
> `-m "fast and not ui"`（≈677 条）。改 `domain/`/`core/` 时若不确定目标文件标没标 fast，直接
> `target` 更稳（按 import 反查，不会漏）。
> **runner 已切换**（2026-10-17 用户拍板）：`scripts/run_tests.sh fast` 现在跑
> `-m "fast and not ui"`（≈677 条）；`-m fast` 直跑仍有 ≈799 条（含 122 条 ui 双标，
> 这些文件历史按「跑得快」加过 `fast`，现由 ui-retest 覆盖）。
>
> **纯逻辑用例不要整文件标 `ui`**：整文件 `pytestmark = pytest.mark.ui` 会让文件整体离开
> validate/CI（`test_personal_margin` 曾因此把 24 条个人利润率公式用例全带出 validate 档）。
> 只有真需要 QApplication/QML 的用例才标 `ui`，可按用例标。清点 ui 标记用
> `git grep -n "@pytest.mark.ui"` —— 只搜 `pytestmark = pytest.mark.ui` 会漏掉按用例标的那几个文件。

`validate`（`-m "not ui"`）与 `ui-retest`（`-m ui`）**互斥**，二者并集恰好覆盖全部用例、
恒等于 `full` —— 一个用例必须落进其中一档，没有「两档都不跑」的漏网空间。

## 测试文件组织

`tests/` 下 130+ 个文件，按被测对象命名。几个大类：

| 前缀 | 覆盖 |
|------|------|
| `test_qml_*` | QML 页面 / 对话框 / 桥 / 模型（占最大一块） |
| `test_plan_*` | 生产计划、拆解、执行 |
| `test_workers_*` | 后台 QThread |
| `test_industry_*` | 工业页控制器与对话框 |
| `test_theme_*` | 主题注册表与监听器 |
| `test_*_models` | 表格模型 |
| 其余 | 各自的 service / 领域模块 |

**不要在此处维护完整清单** —— 它必然过时。权威来源是 `tests/` 目录本身。
（README 里原先有硬编码的测试总数、由 `scripts/check_readme.py` + 提交钩子强制同步，该机制已移除：
那个数字每增删一个用例就要改一次，只会制造无意义的提交摩擦。）

⚠️ 与 QML 相关的本仓特有约定（写在各自的 `test_qml_*.py` 里）。
**默认不写测试**（见上文「写不写测试」）。需要新增用例时先提出来获批；
修 bug 必须补 1 条复现该 bug 的最小回归。不再补覆盖率型用例。

- **新对话框并入统一的「加载无 QML 告警」冒烟用例**（`tests/test_qml_dialogs.py` 的
  `_assert_loads_and_quiet`）—— 缺 import / 绑错属性这类问题只在运行时吐一条，静态扫描看不见。
  **不要再为每个新对话框新建一个独立用例**：那只是同一个断言重复 N 遍，往现有参数化列表里加一行即可；
- **「只有真窗口才看得见」的东西不写测试，用截图核对**：字形（离屏下 `QFontDatabase` 是 0 个字体，
  文字全成方框）、DWM 毛玻璃、窗口拖动/缩放 —— 跑 `scripts/shell_snapshot.py --real` 看；
- **布局/几何/尺寸/像素一律不写断言**（布局一改就红，与业务无关）。确需交互用例时，
  点击坐标由 `tests/qml_click.py` 统一算，不要在用例里手写像素值。

## 测试 Fixtures

`conftest.py` 提供的关键 fixtures：`qapp` / `app`（含 `FluentWinUI3` 设置）、
`temp_db` / `db_manager`（四库临时数据库）、`mock_db`、`main_window`（QML 外壳）、
`industry_page`（工业页控制器）。

几条 `autouse` 的全局安全网，加测试时值得知道它们的存在：

- `no_auto_price_download` —— 阻断应用**自动发起**的网络（价格检查/下载、SDE/ESI 初始化、
  工业数据拉取 worker）。
  它挂在「会自己发请求的那几个入口」上，不挂在某一层外壳的私有方法上（那样外壳一换就整片 setup 炸）；
- `isolate_user_settings` —— 把 `settings.json` 指向临时文件，测试绝不写用户真实数据；
- `_reset_qt_noise_state` —— 复位 `core.qt_noise` 的进程级退出标记（不复位会让后续用例的
  `notify()` 静默变空操作）。

## 代码质量工具

### ruff — Lint + Format

```bash
ruff check .                # 检查
ruff check . --fix          # 自动修复
ruff format .               # 格式化
ruff format --check .       # 检查格式
```

配置在 `pyproject.toml`：`line-length = 120`、`target-version = "py313"`，
启用 `E/W/F/B/I/M/C4/UP`（忽略 `E501`，交给格式化器）。

### mypy — 类型检查

```bash
mypy .
```

配置要点：`python_version = "3.12"`、`warn_unused_configs` / `warn_redundant_casts` 开启，
第三方库走 `ignore_missing_imports`。

## 提交前检查清单

```bash
ruff check . && mypy . && scripts/run_tests.sh target
```

**`full` 的时机由用户定** —— 它是 5~8 分钟的全量档，不是每次提交的例行公事。

pre-commit 钩子（`.pre-commit-config.yaml`，`git commit` 时自动跑）：ruff / ruff-format / mypy、
行尾空白、文件末尾换行、YAML 校验、大文件检查、文档站内部链接（`scripts/check_docs_links.py`）。
（原先还有 gen-api-docs / check-readme / docs-stale-reminder 三个文档联动钩子，因制造提交摩擦已移除；
需要时手动跑 `python scripts/gen_api_docs.py`。）

## CI 检查

`.github/workflows/ci.yml`，在 push `main`/`develop` 与 PR 到 `main` 时运行两个 job：

**`test`**（Python 3.12–3.14 matrix + `uv sync --dev`，Linux runner）：

1. **ruff** — `ruff check .`
   （**不跑** `ruff format --check .`：仓库存在历史未格式化文件，跑则 CI 恒红，整改应单独立项）
2. **mypy** — `mypy . --ignore-missing-imports`
3. **pytest** — 非 UI 档（`-q -s -m "not ui" --maxfail=5`），`QT_QPA_PLATFORM=offscreen`
   （无头 Qt；runner 需装 `libegl1`/`libgl1`）。UI 档不进 CI，由本地 `ui-retest` +
   `shell_snapshot.py` 兜底；覆盖率与 Codecov 已移除（无消费方）。
4. **文档站内部链接校验** — `scripts/check_docs_links.py`

**`version-check`**（独立 job）：`scripts/check_version.py` 校验
`core/version.py` == CHANGELOG 最新版本段 == `pyproject.toml [project].version` == git tag（发版态），
需 `fetch-depth: 0`。
