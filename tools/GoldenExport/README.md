# 黄金向量导出（v1 → v2 对拍基线）

## 用途

把 v1 `domain/` 纯函数的**输入输出事实**导出成 JSON，供 v2（C#）做数据驱动对拍测试。

**本工具只导出，不做断言。** 输出的 `expected` 是「v1 当前实现的真实结果」，不是「正确结果」。
判定由消费方完成：C# 侧跑同一组输入，逐条比对；不一致时先判断是 v1 错了还是 v2 错了，
登记到裁决日志，而不是直接改 C# 去迁就。

## 运行

```bash
python3 tools/GoldenExport/export_golden.py
python3 tools/GoldenExport/export_golden.py -o /tmp/golden.json --indent 0
```

无第三方依赖，只用标准库（`json` / `argparse` / `pathlib`）。

## 输出

默认写到本目录的 `golden.json`：

```jsonc
{
  "generated_at": "2026-12-07T04:44:00+00:00",
  "case_count": 307,
  "cases": [
    { "id": "calc_material_per_run#001", "function": "calc_material_per_run",
      "args": { "qty": 24000, "wastefactor": 10, "me_level": 0, "saving": 1.0 },
      "expected": 24000, "result_kind": "int", "note": "金标准 · Bantam ME0 单轮" }
  ]
}
```

## 关键约定

### 抛异常也是事实

某组输入让 v1 抛异常时，该条用例记成：

```jsonc
{ "id": "...", "result_kind": "error", "expected": null, "error": "TypeError: ..." }
```

**不要跳过这些用例。**「哪些输入会抛」本身就是要继承或修正的行为契约——
v2 若改成不抛（例如返回 null），属于行为变更，必须显式记录。

### 期望值不写死

所有 `expected` 都由被测函数现场求值，导出器不含第二套实现。
唯一写死的是**金标准用例**（如 `tests/test_manufacturing_calculator_golden.py` 的游戏实测值），
它们同时被人工核对过，可作交叉验证。

### 覆盖范围（24 个函数，307 条用例）

| 模块 | 函数 |
| --- | --- |
| `domain/formulas.py` | calc_material_per_run / calc_material_for_runs / material_total_for_runs / calc_eiv / calc_job_cost_fees / calc_production_time |
| `domain/research.py` | invention_probability / invention_output_runs / invention_output_me_te / invention_attempts / copy_job_runs / science_job_time / research_level_time_seconds |
| `domain/research_value.py` | me_saving / research_steps / best_target |
| `domain/market_depth.py` | depth_price / sell_price_reliable |
| `domain/rigs.py` | rig_category_for_product / rig_category_applies |
| `domain/blueprint_sync.py` | group_key / normalize_clipboard_attr / plan_group_sync / target_units |

**未覆盖**：`domain/scoring.py`（依赖 Recipe/Material 复杂结构）、`domain/contract_analysis.py`（依赖数据类）、
`domain/bom.py`（依赖 Protocol 注入）、`domain/ai_metrics.py`。这四个模块在 P1 二期补。

## C# 侧怎么消费

1. 把 `golden.json` 作为测试数据文件放进 `tests/Eve.Domain.Tests`。
2. 用 `[Theory]` + `MemberData` 逐条读入，按 `function` 名分派到对应的 C# 实现。
3. 数值比较用相对容差（浮点），整数与字符串精确比较。
4. `result_kind == "error"` 的用例单独一组：断言 C# 侧同样拒绝。

## 重新生成

v1 的 domain 函数一旦改动（通常不该改，v1 已冻结），需要重新导出并 review diff。
正常情况下这份 JSON 是**只读基线**，不应随手重生成。
