# 黄金向量导出（v1 → v2 对拍基线）

## 用途

把 v1 `domain/` 纯函数的**输入输出事实**导出成 JSON，供 v2（C#）做数据驱动对拍测试。

**本工具只导出，不做断言。** `expected` 记录的是「v1 当前实现的真实结果」，不是「正确结果」——
判定由消费方完成。C# 侧算出不同结果时，先判断是 v1 错了还是 v2 错了，
登记到裁决记录，而不是直接改 C# 去迁就这个 JSON。

本目录只新增文件，不改动 v1 的任何源码，也不参与打包与运行时。

## 运行

在**仓库根目录**执行（Python 3.14，只用标准库，无第三方依赖）：

```bash
python3 tools/GoldenExport/export_golden.py
python3 tools/GoldenExport/export_golden.py -o /tmp/golden.json --indent 0
```

Windows 下 `python3` 不在 PATH 时，用仓库里的 uv 环境解释器指向同一脚本即可
（脚本自身会把仓库根目录插入 `sys.path`，从任何工作目录调用都能 import 到 `domain`）。

当前实测基线：**24 个函数 / 354 条用例 / 30 条记录为抛异常**（Python 3.14.4）。

## 输出

默认写到本目录的 `golden.json`（约 130 KB，**随仓库入库**——它是 v2 的只读对拍基线，
不是构建产物；重生成时 review diff 再提交）：

```jsonc
{
  "generated_at": "2026-12-07T04:51:02+00:00",   // UTC，ISO 8601
  "source_commit": "9d0dbd3f...",                 // v1 源码所在提交（直接读 .git / worktree 元数据）
  "source_root": "/path/to/repo",                 // 导出时的仓库根
  "python_version": "3.14.4",
  "case_count": 354,
  "function_count": 24,
  "cases": [
    {
      "id": "calc_material_per_run#001",          // 函数名#序号，同一函数内稳定
      "function": "calc_material_per_run",        // 分派键，与 C# 方法一一对应
      "args": { "db_qty": 24000, "wastefactor": 10, "me_level": 0, "structure_mat_saving": 1.0 },
      "expected": 24000,
      "result_kind": "int",                       // int | float | bool | str | null | dict | list | tuple | tuple[ResearchStep] | error
      "note": "金标准 · Bantam 三钛合金 ME0 单轮"
    }
  ]
}
```

抛异常的用例结构见下节。

## 字段约定

| 字段 | 含义 |
| --- | --- |
| `id` | `函数名#序号`；序号在同一函数内按导出顺序递增，只增不改 |
| `function` | 被测函数名，也是 C# 侧的分派键 |
| `args` | 关键字实参。传 `null` 表示显式 `None`；缺键表示用默认值 |
| `expected` | 返回值。抛异常时为 `null` |
| `result_kind` | 返回值的类型标签，C# 侧据此挑比较策略 |
| `error` | 仅有抛异常用例：`异常类型: 消息` |
| `note` | 这条用例想验什么、对应哪条金标准或哪条规则 |

### 数值精度

浮点一律写 Python 原始值（`json.dumps` 的 repr），**不做 round**：`calc_job_cost_fees`
自己会 `round(x, 2)`，那是被测函数的口径，导出器不额外处理。
C# 侧比较浮点请用相对容差，不要用字符串相等。

### 三种特殊返回形态

- `result_kind: "tuple"`：Python 元组落成 JSON 数组，按位置消费
  （`group_key` → `[type_id, is_bpo, me, te]`、`invention_output_me_te` → `[me, te]`）。
- `result_kind: "tuple[ResearchStep]"`：`research_steps` 的元素展开成对象，含
  `worth_it` 这个**计算属性**（`isk_per_hour is not None and isk_per_hour >= 1_000_000`），
  C# 侧的 record 要一并实现。
- `result_kind: "dict"`：目前只有 `calc_job_cost_fees`，键固定为
  `system_cost / facility_tax / scc / alpha_tax / total_fee`。

### 参数里的对象形态

JSON 不能直接表达 Python 对象，下列参数在 `args` 里写成可读形态，脚本调用前现场还原：

| 函数 | 参数 | JSON 写法 | 还原规则 |
| --- | --- | --- | --- |
| `invention_output_runs` / `invention_output_me_te` | `decryptor` | `null` / type_id 整数 / 其它任意值 | 整数 → `research.DECRYPTORS` 里的实例，未知 id → `None`；非整数原样透传（用于记录「传错类型」的真实抛错） |
| `best_target` | `steps` | `[{level, saved_qty, saved_isk, isk_per_hour}, ...]` | 逐个构造成 `ResearchStep` |
| `depth_price` | `levels` | `[[price, volume], ...]` | 内层数组转元组 |

## 抛异常也是事实

某组输入让 v1 抛异常时，该条用例记成：

```jsonc
{
  "id": "group_key#011", "function": "group_key",
  "args": { "blueprint_type_id": null, "is_bpo": true, "me_level": 0, "te_level": 0 },
  "expected": null, "result_kind": "error",
  "error": "TypeError: int() argument must be a string, a bytes-like object or a real number, not 'NoneType'",
  "note": "type_id=None：预期抛 TypeError"
}
```

**不要跳过这些用例。**「哪些输入会抛」本身就是要在 v2 继承或显式改变的行为契约：

- v2 若同样拒绝（抛异常 / 返回错误码），`result_kind: "error"` 用例应通过；
- v2 若改成不抛（例如返回 `null`），那是**行为变更**，必须在
  `docs/dev/DEVIATIONS.md` 或对应模块页登记，再把这批用例从 error 组挪走。

当前 30 条 error 用例主要覆盖两类：① `None` / 错误类型入参（v1 该层不做 None 防御，
由调用方保证）；② 缺必填参数。两者都不是「v1 的 bug」，而是分层契约的事实记录。

## 期望值不写死

除**金标准用例**外，所有 `expected` 都由被测函数现场求值，导出器不含第二套实现。
金标准用例来自 `tests/test_manufacturing_calculator_golden.py`（游戏内实测）与
`domain/formulas.py` 里的实机回归锚点，`note` 中以「金标准」「实机回归」「判别性锚点」
「金标准 bp…」标注，人工可逐条核对：

| 锚点 | 期望 |
| --- | --- |
| Bantam 三钛合金 ME0/ME10 单轮 | 24000 / 21600 |
| Bantam 类银超金属 ME10 单轮 | 1688（1875×0.9 上取整） |
| `calc_material_for_runs(1875, me=10, runs=10)` | 16875（整批取整；逐轮口径会要 16880） |
| `material_total_for_runs({base_qty:22}, 2510, me=10)` | 49698（逐轮口径 50200） |
| `calc_production_time(36000, 5, 5, 0, 1.0, [])` | 24480 |
| `calc_production_time(40500, 5, 5, 20, 1.0, [])` | 22032 |
| `calc_production_time(1000, 0, 0, 0, 1.0, [5])` | 950 |

## 覆盖范围（24 个函数）

| 模块 | 函数 |
| --- | --- |
| `domain/formulas.py` | calc_material_per_run / calc_material_for_runs / material_total_for_runs / calc_eiv / calc_job_cost_fees / calc_production_time |
| `domain/research.py` | invention_probability / invention_output_runs / invention_output_me_te / invention_attempts / copy_job_runs / science_job_time / research_level_time_seconds |
| `domain/research_value.py` | me_saving / research_steps / best_target |
| `domain/market_depth.py` | depth_price / sell_price_reliable |
| `domain/rigs.py` | rig_category_for_product / rig_category_applies |
| `domain/blueprint_sync.py` | group_key / normalize_clipboard_attr / plan_group_sync / target_units |

每个函数都覆盖：`0`、负数、极大值（`1e9` / `1e18`）、`None`、空集合、整数边界、
典型游戏值（ME0/ME10、TE0/TE20、runs=1/2510/100000）。

**未覆盖**：`domain/scoring.py`、`domain/contract_analysis.py`、`domain/bom.py`、
`domain/ai_metrics.py` —— 它们依赖 Recipe / Material / Protocol 等复合结构，
需要先补数据构造层，留待 P1 二期。

## C# 侧怎么消费

1. 把 `golden.json` 复制或生成到测试项目（如 `tests/Eve.Domain.Tests/Golden/golden.json`），
   设为 `<Content CopyToOutputDirectory="PreserveNewest">`。
2. 用 `[Theory]` + `MemberData` 逐条载入：`function` 分派到 C# 实现，
   `args` 逐个转成方法参数（建议一条 `GoldenCase` record + 手写分派 switch）。
3. 比较策略按 `result_kind` 选：
   - `int` / `bool` / `str` / `null`：精确相等；
   - `float`：相对容差（建议 `1e-9`），不要字符串比较；
   - `tuple` / `list` / `dict`：逐元素比较，注意元组落成数组后的位置语义；
   - `tuple[ResearchStep]`：逐字段比较，别漏 `worth_it`。
4. `result_kind == "error"` 的用例单独一组：断言 C# 侧同样拒绝（抛异常或返回错误码），
   并核对异常类型语义（`TypeError` ↔ 参数校验失败）。
5. 用例 `id` 建议原样带进测试名，失败时报出 `id` + `note`，便于回查 v1 语义。

## 重新生成

v1 的 domain 函数一旦改动（通常不该改，v1 已冻结），重新导出并 review diff：

```bash
cp tools/GoldenExport/golden.json /tmp/golden-old.json
python3 tools/GoldenExport/export_golden.py
git diff --no-index /tmp/golden-old.json tools/GoldenExport/golden.json
```

正常情况下这份 JSON 是**只读基线**，不应随手重生成；重生成后若 `expected` 变化，
先确认是不是 v1 被改了，而不是直接接受新值。
