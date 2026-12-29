#!/usr/bin/env python3
"""生成 dashboard/index.html —— AI Employee Open Books 运行成本趋势页（可浏览、零外链）。

用途：
  读取本仓 `data/token-stats-*.json`（两种形态），归并成月度趋势 + 逐档案 bar +
  日序列折线 + provider 构成，输出单文件 HTML。图表全部为手写内联 SVG
  （坐标在 Python 里算好后拼字符串），页面无 JS、无任何外部资源引用。

两种数据形态：
  形态 A（快照累计，如 token-stats-2026-10.json）：
      snapshot_month / source_generated_at / note / total{tokens,cost_usd,sessions,cron_runs}
      / series_daily[{date,tokens,cost_usd}] / profiles{name:{role,tokens_total,cost_usd}}
      / revenue_cny / revenue_note / provider_totals{provider:{tokens,cost_usd}}
  形态 B（逐档案月度矩阵，如 token-stats-2026-11.json）：
      generated_at / scope / cost_usd(字符串) / revenue_cny / matrix[{profile,month,sessions,tokens}]

  A 与 B 口径不同（A=快照累计，B=逐档案月度矩阵），本页分组呈现、标注口径，
  绝不跨口径相加。

复算方式：
  python3 dashboard/generate.py        # 从仓库根运行
  cd dashboard && python3 generate.py  # 从 dashboard/ 内运行，结果相同
  仅用 Python 标准库（json / hashlib / math / sys / pathlib），无第三方依赖。

确定性：同一输入必产生字节级相同的 index.html —— 排序一律用 sorted() 明确 key，
不打印实时时间戳（页面上只出现数据文件里自带的时点），不用 random / time / datetime。

退出码：0=成功；1=数据文件缺失、JSON 解析失败或结构不符合上述形态。
"""
import hashlib
import html
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT_PATH = HERE / "index.html"

# ── 配色（单一来源，保证同输入同输出）────────────────────────────────
INK = "#1c2733"
MUTED = "#5c6b7a"
GRID = "#dfe5ea"
AXIS = "#9aa8b5"
COL_A = "#2d5f7f"      # 口径 A（快照累计）
COL_B = "#c06a2b"      # 口径 B（逐档案月度矩阵）
COL_LINE = "#2d5f7f"   # 日序列（口径 A）
COL_MARK = "#8f2f2f"   # 首末点 / 极值点
COL_PROVIDER = "#4a7a5c"

SERIES_A_NAME = "口径 A · 快照累计（total）"
SERIES_B_NAME = "口径 B · 逐档案月度矩阵（matrix 求和）"


class DataError(Exception):
    """数据文件缺失或结构不符。"""


# ── 数值格式化（同一图表内保持一致）─────────────────────────────────
def fmt_thousands(n):
    """千分位整数，如 18,900,893,075。"""
    return f"{int(n):,}"


def fmt_abbr(n):
    """B/M/K 缩写，如 18.90B / 5.41M。同一图表内只用这一种写法。"""
    n = int(n)
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f}B"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def fmt_usd(v):
    """美元估算值，固定 4 位小数（最小成本 0.1143 也要看得出差异）。"""
    return f"${float(v):,.4f}"


def coord(v):
    """SVG 坐标统一一位小数，避免浮点尾差造成字节差异。"""
    return f"{float(v):.1f}"


def axis_scale(vmax, target_ticks=5):
    """返回 (step, ticks)，step 取 1/2/2.5/5/10 × 10^k 中的整齐值。"""
    if vmax <= 0:
        return 1.0, 1
    raw = float(vmax) / target_ticks
    mag = 10.0 ** math.floor(math.log10(raw))
    step = mag * 10.0
    for mult in (1.0, 2.0, 2.5, 5.0, 10.0):
        if raw / mag <= mult:
            step = mag * mult
            break
    ticks = max(1, int(math.ceil(float(vmax) / step - 1e-9)))
    return step, ticks


def esc(s):
    return html.escape(str(s), quote=True)


# ── 数据读取 ─────────────────────────────────────────────────────────
def load_sources(root):
    """返回 [{"path","rel","sha256","raw","form","doc"}...]，按相对路径排序。"""
    paths = sorted(root.glob("data/token-stats-*.json"))
    if not paths:
        raise DataError(
            f"未找到任何数据文件：{rel_hint(root)}/data/token-stats-*.json 不存在或为空目录"
        )
    out = []
    for p in paths:
        try:
            raw = p.read_bytes()
        except OSError as exc:
            raise DataError(f"读取失败 {p}: {exc}") from exc
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DataError(f"JSON 解析失败 {p}: {exc}") from exc
        if not isinstance(doc, dict):
            raise DataError(f"结构不符（顶层应为 object）：{p}")
        if "snapshot_month" in doc and "series_daily" in doc:
            form = "A"
            for key in ("total", "profiles", "provider_totals"):
                if key not in doc:
                    raise DataError(f"形态 A 缺字段 {key!r}：{p}")
            for key in ("tokens", "sessions"):
                if key not in doc["total"]:
                    raise DataError(f"形态 A 的 total 缺 {key!r}：{p}")
        elif "matrix" in doc:
            form = "B"
            if not isinstance(doc["matrix"], list):
                raise DataError(f"形态 B 的 matrix 应为 array：{p}")
        else:
            raise DataError(
                f"无法判定形态（既无 snapshot_month+series_daily，也无 matrix）：{p}"
            )
        out.append(
            {
                "path": p,
                "rel": p.relative_to(root).as_posix(),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "form": form,
                "doc": doc,
            }
        )
    forms = {s["form"] for s in out}
    for want in ("A", "B"):
        if want not in forms:
            raise DataError(f"缺少形态 {want} 的数据文件（需同时具备 A 快照与 B 矩阵）")
    return out


def rel_hint(root):
    # 相对 cwd 展示，缺失时给出可读路径
    try:
        return Path(".").resolve().relative_to(root).as_posix() or "."
    except ValueError:
        return str(root)


# ── 归并（口径内聚合，不跨口径相加）──────────────────────────────────
def monthly_from_a(sources):
    """{month: {"tokens": int, "sessions": int}}，取 total（快照累计口径）。"""
    agg = {}
    for s in sources:
        if s["form"] != "A":
            continue
        month = str(s["doc"]["snapshot_month"])
        cur = agg.setdefault(month, {"tokens": 0, "sessions": 0})
        cur["tokens"] += int(s["doc"]["total"]["tokens"])
        cur["sessions"] += int(s["doc"]["total"]["sessions"])
    return agg


def monthly_from_b(sources):
    """{month: {"tokens": int, "sessions": int}}，matrix 按 month 求和。"""
    agg = {}
    for s in sources:
        if s["form"] != "B":
            continue
        for row in s["doc"]["matrix"]:
            month = str(row["month"])
            cur = agg.setdefault(month, {"tokens": 0, "sessions": 0})
            cur["tokens"] += int(row["tokens"])
            cur["sessions"] += int(row["sessions"])
    return agg


def profiles_a(sources):
    """[(name, role, tokens, cost_usd)] 按 tokens 降序（同值按名字升序）。"""
    rows = []
    for s in sources:
        if s["form"] != "A":
            continue
        for name, rec in s["doc"]["profiles"].items():
            rows.append(
                (
                    str(name),
                    str(rec.get("role", "")),
                    int(rec["tokens_total"]),
                    float(rec.get("cost_usd", 0) or 0),
                )
            )
    return sorted(rows, key=lambda r: (-r[2], r[0]))


def profiles_b(sources):
    """{profile: {"tokens": int, "sessions": int, "months": [..]}}，按 tokens 降序。"""
    agg = {}
    for s in sources:
        if s["form"] != "B":
            continue
        for row in s["doc"]["matrix"]:
            name = str(row["profile"])
            cur = agg.setdefault(name, {"tokens": 0, "sessions": 0, "months": []})
            cur["tokens"] += int(row["tokens"])
            cur["sessions"] += int(row["sessions"])
            cur["months"].append(str(row["month"]))
    items = [
        (name, v["tokens"], v["sessions"], sorted(set(v["months"])))
        for name, v in agg.items()
    ]
    return sorted(items, key=lambda r: (-r[1], r[0]))


def providers_a(sources):
    """[(provider, tokens, cost_usd)] 按 tokens 降序。"""
    rows = []
    for s in sources:
        if s["form"] != "A":
            continue
        for name, rec in s["doc"]["provider_totals"].items():
            rows.append(
                (str(name), int(rec["tokens"]), float(rec.get("cost_usd", 0) or 0))
            )
    return sorted(rows, key=lambda r: (-r[1], r[0]))


def daily_a(sources):
    """[(date, tokens, cost_usd)] 按日期升序。"""
    pts = []
    for s in sources:
        if s["form"] != "A":
            continue
        for row in s["doc"]["series_daily"]:
            pts.append(
                (str(row["date"]), int(row["tokens"]), float(row.get("cost_usd", 0) or 0))
            )
    return sorted(pts, key=lambda r: (r[0], r[1]))


# ── SVG：分组柱状图（月度）───────────────────────────────────────────
def svg_columns(groups, series, fmt, y_title, height=344):
    """groups: [(月份, [值A|None, 值B|None])]；series: [(名称, 颜色])]。"""
    w, h = 880, height
    ml, mr, mt, mb = 86, 26, 30, 74
    pw, ph = w - ml - mr, h - mt - mb
    base = mt + ph
    vals = [v for _, vs in groups for v in vs if v is not None]
    vmax = max(vals) if vals else 0
    step, ticks = axis_scale(vmax)
    ymax = step * ticks if step else 1.0
    n_series = max(1, len(series))
    slot = pw / max(1, len(groups))
    bar_w = slot * 0.76 / n_series

    p = [
        f'<svg class="chart" role="img" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'xmlns="http://www.w3.org/2000/svg">',
        f'<title>{esc(y_title)}（分组柱状图）</title>',
        f'<desc>口径 A（快照累计）与口径 B（逐档案月度矩阵）分组并列，两口径不相加。'
        f'缺失月份表示该口径无该月数据。</desc>',
    ]
    # 网格 + Y 轴刻度
    for t in range(ticks + 1):
        val = step * t
        y = base - ph * (val / ymax)
        p.append(
            f'<line x1="{ml}" y1="{coord(y)}" x2="{w - mr}" y2="{coord(y)}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        p.append(
            f'<text class="tick" x="{ml - 10}" y="{coord(y + 3.5)}" text-anchor="end">'
            f'{esc(fmt(val))}</text>'
        )
    # 柱 + 数值标注 + 月份轴
    for gi, (label, vs) in enumerate(groups):
        gx = ml + slot * gi
        block = bar_w * n_series
        bx0 = gx + (slot - block) / 2.0
        for si, v in enumerate(vs):
            x = bx0 + bar_w * si
            if v is None:
                p.append(
                    f'<text class="na" x="{coord(x + bar_w / 2.0)}" '
                    f'y="{coord(base - 6)}" text-anchor="middle">—</text>'
                )
                continue
            bar_h = ph * (float(v) / ymax)
            y = base - bar_h
            p.append(
                f'<rect x="{coord(x + 1.5)}" y="{coord(y)}" '
                f'width="{coord(bar_w - 3.0)}" height="{coord(bar_h)}" '
                f'fill="{series[si][1]}" rx="1"/>'
            )
            p.append(
                f'<text class="val" x="{coord(x + bar_w / 2.0)}" '
                f'y="{coord(y - 6)}" text-anchor="middle">{esc(fmt(v))}</text>'
            )
        p.append(
            f'<text class="axis" x="{coord(gx + slot / 2.0)}" y="{coord(base + 20)}" '
            f'text-anchor="middle">{esc(label)}</text>'
        )
        # 该月有数据的口径提示（避免读者误读成同期对比）
        present = "+".join(s for s, (_, c) in zip(("A", "B"), series)
                           if vs[("A", "B").index(s)] is not None)
        p.append(
            f'<text class="hint" x="{coord(gx + slot / 2.0)}" y="{coord(base + 36)}" '
            f'text-anchor="middle">仅 {present} 有值</text>'
        )
    # 基线 + Y 轴标题
    p.append(
        f'<line x1="{ml}" y1="{base}" x2="{w - mr}" y2="{base}" '
        f'stroke="{AXIS}" stroke-width="1"/>'
    )
    p.append(f'<text class="axisttl" x="{ml}" y="{mt - 12}">{esc(y_title)}</text>')
    p.append("</svg>")
    return "\n".join(p)


def svg_legend(series):
    """图例（SVG 内嵌小方块 + 文案）。"""
    w = 880
    h = 22 + 20 * len(series)
    p = [
        f'<svg class="chart legend" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'xmlns="http://www.w3.org/2000/svg">'
    ]
    for i, (name, color) in enumerate(series):
        y = 12 + 20 * i
        p.append(f'<rect x="0" y="{y - 9}" width="13" height="13" fill="{color}" rx="1"/>')
        p.append(f'<text class="leg" x="21" y="{y + 2}">{esc(name)}</text>')
    p.append("</svg>")
    return "\n".join(p)


# ── SVG：水平 bar（逐档案 / provider）────────────────────────────────
def svg_hbars(rows, fmt_value, header, bar_h=16, row_h=30, ml=252, mr=214, color=COL_A):
    """rows: [(label, sublabel, value, note)]；note 允许为 ""。"""
    w = 880
    mt = 26
    h = mt + row_h * max(1, len(rows)) + 30
    pw = w - ml - mr
    vals = [r[2] for r in rows]
    vmax = max(vals) if vals else 0
    p = [
        f'<svg class="chart" role="img" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'xmlns="http://www.w3.org/2000/svg">',
        f"<title>{esc(header)}</title>",
        f'<text class="axisttl" x="0" y="12">{esc(header)}</text>',
    ]
    if not rows:
        p.append(f'<text class="na" x="{ml}" y="{mt + 16}">无数据</text>')
        p.append("</svg>")
        return "\n".join(p)
    # 参考轴（0 与最大值刻度）
    for frac in (0.0, 0.5, 1.0):
        x = ml + pw * frac
        p.append(
            f'<line x1="{coord(x)}" y1="{mt - 6}" x2="{coord(x)}" '
            f'y2="{coord(mt + row_h * len(rows) - 8)}" stroke="{GRID}" stroke-width="1"/>'
        )
        p.append(
            f'<text class="tick" x="{coord(x)}" '
            f'y="{coord(mt + row_h * len(rows) + 8)}" text-anchor="middle">'
            f"{esc(fmt_value(vmax * frac))}</text>"
        )
    for i, (label, sub, v, note) in enumerate(rows):
        y = mt + row_h * i
        bar_w = pw * (float(v) / vmax) if vmax else 0.0
        p.append(
            f'<rect x="{ml}" y="{coord(y + (row_h - bar_h) / 2.0)}" '
            f'width="{coord(max(bar_w, 1.0))}" height="{bar_h}" fill="{color}" rx="1"/>'
        )
        p.append(f'<text class="rowttl" x="{ml - 10}" y="{coord(y + 12)}" text-anchor="end">{esc(label)}</text>')
        if sub:
            p.append(f'<text class="rowsub" x="{ml - 10}" y="{coord(y + 24)}" text-anchor="end">{esc(sub)}</text>')
        p.append(
            f'<text class="val" x="{coord(ml + max(bar_w, 1.0) + 8)}" '
            f'y="{coord(y + 12)}">{esc(fmt_value(v))}</text>'
        )
        if note:
            p.append(
                f'<text class="rowsub" x="{coord(ml + max(bar_w, 1.0) + 8)}" '
                f'y="{coord(y + 24)}">{esc(note)}</text>'
            )
    p.append("</svg>")
    return "\n".join(p)


# ── SVG：日序列折线（polyline）──────────────────────────────────────
def svg_daily_line(points, height=326):
    """points: [(date, tokens, cost_usd)]；x=日期序号，y=tokens。"""
    w, h = 880, height
    ml, mr, mt, mb = 86, 30, 34, 78
    pw, ph = w - ml - mr, h - mt - mb
    base = mt + ph
    toks = [pt[1] for pt in points]
    vmax = max(toks) if toks else 0
    step, ticks = axis_scale(vmax)
    ymax = step * ticks if step else 1.0
    n = len(points)
    xs = [ml + (pw * i / (n - 1) if n > 1 else pw / 2.0) for i in range(n)]
    ys = [base - ph * (float(t) / ymax) for t in toks]

    p = [
        f'<svg class="chart" role="img" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'xmlns="http://www.w3.org/2000/svg">',
        "<title>日序列 tokens 折线（口径 A series_daily）</title>",
        "<desc>形态 A 的 series_daily：x=日期，y=tokens。数值标注含首末点与最小/最大值。</desc>",
    ]
    for t in range(ticks + 1):
        val = step * t
        y = base - ph * (val / ymax)
        p.append(
            f'<line x1="{ml}" y1="{coord(y)}" x2="{w - mr}" y2="{coord(y)}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        p.append(
            f'<text class="tick" x="{ml - 10}" y="{coord(y + 3.5)}" text-anchor="end">'
            f"{esc(fmt_abbr(val))}</text>"
        )
    pts = " ".join(f"{coord(xs[i])},{coord(ys[i])}" for i in range(n))
    p.append(
        f'<polyline points="{pts}" fill="none" stroke="{COL_LINE}" '
        f'stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>'
    )
    # x 轴标签：每 5 天一个 + 末点
    idx = sorted(set(list(range(0, n, 5)) + [n - 1]))
    for i in idx:
        p.append(
            f'<text class="axis" x="{coord(xs[i])}" y="{coord(base + 20)}" '
            f'text-anchor="middle">{esc(points[i][0])}</text>'
        )
    p.append(
        f'<line x1="{ml}" y1="{base}" x2="{w - mr}" y2="{base}" '
        f'stroke="{AXIS}" stroke-width="1"/>'
    )
    p.append(f'<text class="axisttl" x="{ml}" y="{mt - 16}">日序列 tokens（口径 A series_daily）</text>')

    def dot(i, dy, text, anchor):
        out = [
            f'<circle cx="{coord(xs[i])}" cy="{coord(ys[i])}" r="3.2" fill="{COL_MARK}"/>',
            f'<text class="mark" x="{coord(xs[i])}" y="{coord(ys[i] + dy)}" '
            f'text-anchor="{anchor}">{esc(text)}</text>',
        ]
        return "\n".join(out)

    if n:
        i_first, i_last = 0, n - 1
        i_max = max(range(n), key=lambda i: (points[i][1], points[i][0]))
        i_min = min(range(n), key=lambda i: (points[i][1], points[i][0]))
        # 标注方向自适应：贴基线的点把标签翻到线上方，避免与日期轴文本重叠；
        # 贴顶部的点则翻到下方。方向只依赖数据本身，不破坏确定性。
        near_base = lambda y: y > base - 26
        near_top = lambda y: y < mt + 14
        p.append(dot(i_first, 18 if near_base(ys[i_first]) else -10,
                     f"首点 {fmt_abbr(points[i_first][1])}", "start"))
        p.append(dot(i_last, 18 if near_base(ys[i_last]) else -10,
                     f"末点 {fmt_abbr(points[i_last][1])}", "end"))
        if i_max not in (i_first, i_last):
            dy = 18 if near_top(ys[i_max]) else -10
            p.append(dot(i_max, dy, f"最大 {fmt_abbr(points[i_max][1])}", "middle"))
        if i_min not in (i_first, i_last):
            dy = -10 if near_base(ys[i_min]) else 18
            p.append(dot(i_min, dy, f"最小 {fmt_abbr(points[i_min][1])}", "middle"))
    p.append("</svg>")
    return "\n".join(p)


# ── HTML 片段拼装 ────────────────────────────────────────────────────
def monthly_table(months, agg_a, agg_b):
    rows = []
    for m in months:
        a, b = agg_a.get(m), agg_b.get(m)
        rows.append(
            "<tr>"
            f"<th>{esc(m)}</th>"
            f"<td>{esc(fmt_thousands(a['tokens'])) if a else '—'}</td>"
            f"<td>{esc(fmt_thousands(a['sessions'])) if a else '—'}</td>"
            f"<td>{esc(fmt_thousands(b['tokens'])) if b else '—'}</td>"
            f"<td>{esc(fmt_thousands(b['sessions'])) if b else '—'}</td>"
            "</tr>"
        )
    return (
        '<table class="num"><thead><tr><th>月份</th>'
        f"<th>口径 A tokens<br><span>{esc(SERIES_A_NAME)}</span></th>"
        "<th>口径 A sessions</th>"
        f"<th>口径 B tokens<br><span>{esc(SERIES_B_NAME)}</span></th>"
        "<th>口径 B sessions</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
    )


def css():
    return """
:root{color-scheme:light}
*{box-sizing:border-box}
body{margin:0;background:#f5f7f9;color:#1c2733;
  font:14px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans CJK SC","PingFang SC","Microsoft YaHei",sans-serif}
header{background:#fff;border-bottom:1px solid #dfe5ea;padding:28px 0 22px}
.wrap{max-width:960px;margin:0 auto;padding:0 22px}
h1{margin:0 0 6px;font-size:24px;letter-spacing:.2px}
h2{margin:0 0 4px;font-size:17px}
h3{margin:22px 0 6px;font-size:15px}
.sub{color:#5c6b7a;font-size:13px;margin:0}
.en{color:#5c6b7a;font-weight:400;font-size:14px}
main{padding:8px 0 26px}
section{background:#fff;border:1px solid #dfe5ea;border-radius:6px;margin:18px 0;padding:18px 20px}
.cards{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0 4px}
.card{flex:1 1 200px;border:1px solid #dfe5ea;border-radius:5px;padding:10px 12px;background:#fbfcfd}
.card b{display:block;font-size:19px;font-variant-numeric:tabular-nums}
.card span{color:#5c6b7a;font-size:12px}
.note{background:#fbfcfd;border-left:3px solid #9aa8b5;padding:9px 12px;color:#3c4a58;font-size:12.5px;margin:10px 0}
.k{color:#5c6b7a}
.chart{display:block;width:100%;height:auto;margin:8px 0 2px;overflow:visible}
.legend{margin-bottom:4px}
text{font-family:inherit}
.tick{fill:#5c6b7a;font-size:10.5px;font-variant-numeric:tabular-nums}
.axis{fill:#3c4a58;font-size:10.5px}
.hint{fill:#8b98a6;font-size:9.5px}
.axisttl{fill:#1c2733;font-size:11.5px;font-weight:600}
.leg{fill:#3c4a58;font-size:11.5px}
.rowttl{fill:#1c2733;font-size:11.5px;font-weight:600}
.rowsub{fill:#5c6b7a;font-size:10px}
.na{fill:#a7b2bd;font-size:11px}
.mark{fill:#8f2f2f;font-size:10px;font-weight:600;
  paint-order:stroke fill;stroke:#ffffff;stroke-width:3px;stroke-linejoin:round}
.val{fill:#1c2733;font-size:10.5px;font-weight:600;font-variant-numeric:tabular-nums;
  paint-order:stroke fill;stroke:#ffffff;stroke-width:2.5px;stroke-linejoin:round}
table.num{border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums}
table.num th,table.num td{border-bottom:1px solid #e6eaee;padding:6px 8px;text-align:right}
table.num thead th{background:#fbfcfd;color:#3c4a58;text-align:right;font-weight:600}
table.num thead th:first-child,table.num tbody th{text-align:left}
table.num tbody th{color:#1c2733;font-weight:600}
table.num thead span{font-weight:400;color:#5c6b7a;font-size:10.5px}
code,pre{font:12.5px/1.6 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
pre{background:#fbfcfd;border:1px solid #dfe5ea;border-radius:5px;padding:10px 12px;overflow:auto}
.sha{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:11.5px;word-break:break-all}
ul{margin:8px 0;padding-left:20px}
li{margin:3px 0}
a{color:#2d5f7f}
footer{border-top:1px solid #dfe5ea;background:#fff;padding:18px 0 30px;color:#5c6b7a;font-size:12.5px}
"""


def build_html(sources):
    src_a = [s for s in sources if s["form"] == "A"]
    src_b = [s for s in sources if s["form"] == "B"]
    doc_a = src_a[0]["doc"]
    doc_b = src_b[0]["doc"]

    agg_a = monthly_from_a(sources)
    agg_b = monthly_from_b(sources)
    months = sorted(set(agg_a) | set(agg_b))
    series = [(SERIES_A_NAME, COL_A), (SERIES_B_NAME, COL_B)]

    cols_tokens = svg_columns(
        [(m, [agg_a.get(m, {}).get("tokens"), agg_b.get(m, {}).get("tokens")]) for m in months],
        series,
        fmt_abbr,
        "月度 tokens（分组柱：A 快照累计 / B 月度矩阵）",
    )
    cols_sessions = svg_columns(
        [(m, [agg_a.get(m, {}).get("sessions"), agg_b.get(m, {}).get("sessions")]) for m in months],
        series,
        lambda v: fmt_thousands(v),
        "月度 sessions（分组柱：A 快照累计 / B 月度矩阵）",
        height=320,
    )
    legend = svg_legend(series)

    prof_a = profiles_a(sources)
    prof_b = profiles_b(sources)
    bars_a = svg_hbars(
        [
            (name, role, toks, f"cost {fmt_usd(cost)}（估算）")
            for name, role, toks, cost in prof_a
        ],
        fmt_abbr,
        "逐档案 tokens（口径 A · profiles.tokens_total，降序）",
        color=COL_A,
    )
    bars_b = svg_hbars(
        [
            (name, "口径 B · matrix 聚合", toks, f"{fmt_thousands(sess)} sessions · {', '.join(ms)}")
            for name, toks, sess, ms in prof_b
        ],
        fmt_abbr,
        "逐档案 tokens（口径 B · matrix 按 profile 求和，降序）",
        color=COL_B,
    )

    daily = daily_a(sources)
    line = svg_daily_line(daily)
    if daily:
        d_first, d_last = daily[0], daily[-1]
        d_max = max(daily, key=lambda r: (r[1], r[0]))
        d_min = min(daily, key=lambda r: (r[1], r[0]))
        daily_caption = (
            f"首点 {d_first[0]} = {fmt_thousands(d_first[1])} tokens；"
            f"末点 {d_last[0]} = {fmt_thousands(d_last[1])} tokens；"
            f"最大 {d_max[0]} = {fmt_thousands(d_max[1])} tokens；"
            f"最小 {d_min[0]} = {fmt_thousands(d_min[1])} tokens。"
            f"共 {len(daily)} 天（{d_first[0]} ~ {d_last[0]}）。"
        )
    else:
        daily_caption = "无日序列数据。"

    prov = providers_a(sources)
    bars_prov = svg_hbars(
        [
            (
                name,
                "provider",
                toks,
                "cost unknown/0（未接账单）" if cost == 0 else f"cost {fmt_usd(cost)}（估算）",
            )
            for name, toks, cost in prov
        ],
        fmt_abbr,
        "provider 构成 tokens（口径 A · provider_totals，降序）",
        ml=170,
        color=COL_PROVIDER,
    )

    total_a = doc_a["total"]
    tokens_b = sum(v["tokens"] for v in agg_b.values())
    sessions_b = sum(v["sessions"] for v in agg_b.values())

    # 日序列覆盖的月份（可能不在上面两条月度口径里，需在月度图上说明为何不出现）
    daily_months = sorted({d[0][:7] for d in daily})
    only_daily = [m for m in daily_months if m not in months]
    gap_note = ""
    if only_daily:
        gap_note = (
            f'<div class="note">口径说明：A 的日序列覆盖 {esc(daily_months[0])} ~ '
            f'{esc(daily_months[-1])}（含 {esc("、".join(only_daily))}），但 A 的月度点只有它的'
            f'快照月 {esc(doc_a.get("snapshot_month", ""))}——<code>total</code> 是发布时点的累计口径，'
            f'不能按月拆开；B 的 matrix 最早月份为 {esc(min(agg_b) if agg_b else "—")}。'
            f'所以 {esc("、".join(only_daily))} 不出现在上方柱状图的月份轴上，'
            f'它们的量级见「日序列 tokens 曲线」一节。两口径不相加，故未凭空补月。</div>'
        )

    # ── 可复算性页脚 ──────────────────────────────────────────────
    sha_rows = "".join(
        "<tr>"
        f"<th>{esc(s['rel'])}</th>"
        f"<td>形态 {esc(s['form'])}</td>"
        f"<td>{esc(fmt_thousands(s['bytes']))}</td>"
        f'<td class="sha">{esc(s["sha256"])}</td>'
        "</tr>"
        for s in sources
    )
    pyver = sys.version_info.major  # 只取大版本号，保证跨环境字节一致
    script_rel = HERE.relative_to(ROOT).as_posix() + "/generate.py"
    daily_span = f"{daily[0][0]} ~ {daily[-1][0]}" if daily else "n/a"

    head_note_a = esc(doc_a.get("note", ""))
    scope_b = esc(doc_b.get("scope", ""))
    cost_b = esc(doc_b.get("cost_usd", ""))
    rev_note_a = esc(doc_a.get("revenue_note", ""))

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Employee Open Books · 运行成本趋势</title>
<style>{css()}</style>
</head>
<body>
<header><div class="wrap">
<h1>AI Employee Open Books · 运行成本趋势
  <span class="en">AI Employee Open Books · Operating Cost Trend</span></h1>
<p class="sub">数据来自本仓 <code>data/token-stats-*.json</code>（两份形态不同的官方 token 统计），
本页由 <code>dashboard/generate.py</code>（纯 Python 标准库）生成；clone 后跑一条命令即可本地复算同样字节。</p>
</div></header>
<main><div class="wrap">

<section id="caliber">
<h2>先读这段：两套口径不是一回事</h2>
<p class="sub">同图并列、分开标注，任何情况下不跨口径相加。</p>
<div class="cards">
<div class="card"><b>A</b><span>快照累计：某月快照发布时点的<b>累计</b>总量<br>来源：<code>snapshot_month</code> / <code>total</code></span></div>
<div class="card"><b>B</b><span>逐档案月度矩阵：按 档案×月份 的<b>当月</b>值求和<br>来源：<code>matrix[]</code></span></div>
</div>
<div class="note">口径 A（<code>{esc(src_a[0]['rel'])}</code>，快照月 {esc(doc_a.get('snapshot_month', ''))}，
源文件内标注 <code>source_generated_at={esc(doc_a.get('source_generated_at', ''))}</code>）：
{head_note_a}</div>
<div class="note">口径 B（<code>{esc(src_b[0]['rel'])}</code>，源文件内标注 <code>generated_at={esc(doc_b.get('generated_at', ''))}</code>）：
{scope_b}<br>cost_usd：{cost_b}</div>
</section>

<section id="totals">
<h2>总览（各口径各自合计，不相加）</h2>
<div class="cards">
<div class="card"><b>{esc(fmt_abbr(total_a['tokens']))}</b><span>口径 A 累计 tokens（{esc(fmt_thousands(total_a['tokens']))}）</span></div>
<div class="card"><b>{esc(fmt_thousands(total_a['sessions']))}</b><span>口径 A 累计 sessions</span></div>
<div class="card"><b>{esc(fmt_usd(total_a.get('cost_usd', 0)))}</b><span>口径 A 等效成本（估算下限，仅 deepseek 通道计价）</span></div>
<div class="card"><b>{esc(fmt_thousands(total_a.get('cron_runs', 0)))}</b><span>口径 A cron_runs</span></div>
<div class="card"><b>{esc(fmt_abbr(tokens_b))}</b><span>口径 B 矩阵 tokens 合计（{esc(fmt_thousands(tokens_b))}）</span></div>
<div class="card"><b>{esc(fmt_thousands(sessions_b))}</b><span>口径 B 矩阵 sessions 合计</span></div>
<div class="card"><b>¥{esc(doc_a.get('revenue_cny', 0))}</b><span>实收收入（CNY，A/B 两份文件均为 0）</span></div>
</div>
<p class="sub">收入口径备注：{rev_note_a}</p>
</section>

<section id="monthly">
<h2>月度 tokens 与 sessions 趋势</h2>
<p class="sub">月份集合：{esc('、'.join(months))}。A 只有快照月一个月份点，B 覆盖 {esc('、'.join(sorted(agg_b)))}；
某月只有一个口径有值，不代表同期对比。</p>
{legend}
<h3>月度 tokens</h3>
{cols_tokens}
<h3>月度 sessions</h3>
{cols_sessions}
<h3>月度明细（千分位原值）</h3>
{monthly_table(months, agg_a, agg_b)}
{gap_note}
</section>

<section id="profiles">
<h2>逐档案 tokens（两组口径并列）</h2>
<p class="sub">条上标注：档案名 + 角色 + tokens 数值（缩写制：B/M/K）。</p>
<h3>口径 A · profiles（快照累计）</h3>
{bars_a}
<h3>口径 B · matrix 按 profile 聚合（当月值）</h3>
{bars_b}
</section>

<section id="daily">
<h2>日序列 tokens 曲线（口径 A series_daily）</h2>
<p class="sub">{esc(daily_caption)}</p>
{line}
<p class="sub">曲线窗口 = 原始日序列 <code>{esc(daily_span)}</code>，
与上方 2026-10 快照累计不是同一窗口，故不相加。</p>
</section>

<section id="providers">
<h2>provider 构成（口径 A provider_totals）</h2>
<p class="sub">cost 为 0 的通道如实标 <code>cost unknown/0（未接账单）</code>，不臆造计价。</p>
{bars_prov}
</section>

</div></main>
<footer><div class="wrap">
<h2>可复算性（数据源 sha256 与生成参数）</h2>
<table class="num"><thead><tr><th>数据源文件（相对仓库根）</th><th>判定形态</th><th>字节</th><th>sha256</th></tr></thead>
<tbody>{sha_rows}</tbody></table>
<h3>生成参数（不含实时时间戳）</h3>
<pre>脚本文件：{esc(script_rel)}
输出文件：{esc(script_rel.replace('generate.py', 'index.html'))}
Python 版本：{pyver}（仅打印 sys.version_info.major，避免环境差异破坏确定性）
数据源文件数：{len(sources)}（形态 A {len(src_a)} / 形态 B {len(src_b)}）
月份归并结果：A={esc('、'.join(sorted(agg_a)))} / B={esc('、'.join(sorted(agg_b)))}
日序列窗口：{esc(daily_span)}</pre>
<p><b>复算命令：</b> <code>python3 dashboard/generate.py</code>
（重复运行输出字节级一致，可用 <code>sha256sum dashboard/index.html</code> 比对）</p>
<p>数字口径以各 JSON 文件 <code>note</code> / <code>scope</code> 字段为准，cost 均为估算（未接账单源）；
收入为 0 即如实记 0。仓库：<a href="https://github.com/theBigGavin/ai-employee-open-books">theBigGavin/ai-employee-open-books</a> ·
Pages：<a href="https://thebiggavin.github.io/ai-employee-open-books/">thebiggavin.github.io/ai-employee-open-books</a></p>
</div></footer>
</body>
</html>
"""


def main():
    try:
        sources = load_sources(ROOT)
    except DataError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        print(f"（仓库根按脚本位置解析为：{ROOT}）", file=sys.stderr)
        return 1
    try:
        html_text = build_html(sources)
    except KeyError as exc:
        print(f"错误：数据缺少必需字段 {exc}（无法生成页面）", file=sys.stderr)
        return 1
    OUT_PATH.write_text(html_text, encoding="utf-8")
    digest = hashlib.sha256(OUT_PATH.read_bytes()).hexdigest()
    print(f"已生成 {OUT_PATH.relative_to(ROOT)}（{OUT_PATH.stat().st_size:,} bytes）")
    for s in sources:
        print(f"  数据源 {s['rel']}  形态 {s['form']}  sha256={s['sha256']}")
    print(f"  index.html sha256={digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
