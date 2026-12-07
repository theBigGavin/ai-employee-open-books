#!/usr/bin/env python3
"""双源核对：估算源（本仓口径）vs 账单源（provider 账单导出）。

用法: python3 cross_check.py <estimated.json> <billed.json>
两边均为 {"items": [{"id": str, "amount_usd": number}, ...]}。
输出逐条差异表；|估算-账单|/账单 > 20% 判「待核实」，否则「一致」。
退出码: 0=全部一致, 1=存在待核实项, 2=用法错误。
"""
import json
import sys

THRESHOLD = 0.20


def load(path):
    with open(path) as f:
        data = json.load(f)
    return {i["id"]: float(i["amount_usd"] or 0) for i in data["items"]}


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    est, billed = load(sys.argv[1]), load(sys.argv[2])
    ids = sorted(set(est) | set(billed))
    flag = False
    print(f"{'id':<12}{'est_usd':>12}{'billed_usd':>14}{'diff_pct':>10}  verdict")
    for i in ids:
        e, b = est.get(i), billed.get(i)
        if e is None:
            print(f"{i:<12}{'-':>12}{b:>14.2f}{'':>10}  账单独有（估算漏记）")
            flag = True
            continue
        if b is None:
            print(f"{i:<12}{e:>12.2f}{'-':>14}{'':>10}  估算独有（待账单佐证）")
            flag = True
            continue
        pct = abs(e - b) / b if b else (0.0 if e == 0 else 1.0)
        verdict = "一致" if pct <= THRESHOLD else "待核实"
        if pct > THRESHOLD:
            flag = True
        print(f"{i:<12}{e:>12.2f}{b:>14.2f}{pct * 100:>9.1f}%  {verdict}")
    print(f"合计 est={sum(est.values()):.2f} billed={sum(billed.values()):.2f} usd")
    return 1 if flag else 0


if __name__ == "__main__":
    sys.exit(main())
