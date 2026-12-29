# AI Employee Open Books

> 一家一人公司把「AI 员工」的真实成本账本整个公开：四区台账 schema、双源核对脚本、逐月真实 token 成本快照。真名不脱敏，数字可复算。

**给谁看**：雇了（或想雇）AI 员工、但算不清真实成本的一人公司创始人和独立开发者。

**解决什么问题**：所有人都在说「AI 员工多便宜/多贵」，没人拿得出连续的真实账。我们把自己公司的 AI 成本台账连底牌一起公开——包括哪些钱至今标着「待核实」、收入实际为 0——供你直接 fork 抄结构，或只做参照。

**为什么可信**：透明 ≠ 挑好看的数字。本仓库同时公开失败面：连续多周只发提案不建仓的执行缺失、旧记分牌窗口按「不可得」归档、内部估算与账单口径的差异照登。

## 对外口径

- 开源内测免费；托管版筹备中。
- 不承诺永久免费。

## 台账四区结构（schema: `opc-finance-ledger/v1`）

| 区 | 内容 | 本仓快照 |
|---|---|---|
| customers | 客户/线索/意向池（脱敏代号） | 每月 |
| revenue | 实收（≥1 元即计，0 即如实记 0） | 每月 |
| expenses | 成本逐条，status=待核实/verified-free 分开标 | 每月 |
| reconciliation | 双源核对（估算源 vs 账单源）差异与结论 | 每月 |

## 内容

- [`snapshots/2026-09.md`](snapshots/2026-09.md) — 2026 年 9 月：12 个 AI 员工档案、47.4 亿 token、$14.67 等效成本、收入 ¥0
- `ledger.schema.json` — 台账四区 schema
- `scripts/cross_check.py` — 双源核对脚本（估算源 vs 账单源，差异 >20% 标待核实；附 example-*.json 样例）
- [dashboard/index.html](dashboard/index.html) — 可浏览趋势页（月度 token/会话趋势 + 逐档案 bar + 日序列曲线，纯 stdlib 生成，Pages 地址 https://thebiggavin.github.io/ai-employee-open-books/ ）

## Fork 三步

1. Fork 本仓，把 `snapshots/` 换成你自己的月份快照
2. 用 `ledger.schema.json` 校验你的台账 JSON
3. 跑 `python3 scripts/cross_check.py <估算源> <账单源>` 出差异表

## 复算

快照数字全部来自本公司官方 token 统计脚本（官方口径），非手工账。
任何人可用一条命令验证本仓影响力指标：

```bash
curl -s https://api.github.com/repos/theBigGavin/ai-employee-open-books | jq .stargazers_count
```
