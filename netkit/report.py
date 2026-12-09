"""报告输出：一份能直接贴进工单的 Markdown，一份能发给领导的 HTML。

两条硬要求：
1. 必须能被 GBK 编出来（中文 Windows 的终端和不少老旧系统只认它）；
2. 风险必须带证据行，不能只给结论。
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field

from .audit import HIGH, LOW, MEDIUM, grade, score
from .diff import DiffResult, to_patch


@dataclass
class DeviceRow:
    device: str
    site: str = ""
    address: str = ""
    last_ts: str = ""
    change: DiffResult | None = None
    note: str = ""

    @property
    def change_text(self) -> str:
        if self.change is None:
            return "首次备份"
        return self.change.summary()


@dataclass
class ReportData:
    title: str = "网络设备配置巡检报告"
    generated_at: str = ""
    rows: list[DeviceRow] = field(default_factory=list)
    findings: list = field(default_factory=list)   # list[Finding]
    patches: list[tuple[str, str]] = field(default_factory=list)

    @property
    def device_scores(self) -> dict[str, int]:
        """每台设备单独算分：一台烂设备不该把另一台的好成绩吃掉。"""
        grouped: dict[str, list] = {}
        for f in self.findings:
            grouped.setdefault(f.device, []).append(f)
        return {name: score(items) for name, items in grouped.items()}

    @property
    def score(self) -> int:
        ds = self.device_scores
        if not ds:
            return 100
        return round(sum(ds.values()) / len(ds))

    @property
    def grade(self) -> str:
        return grade(self.score)

    def count(self, severity: str) -> int:
        return sum(1 for f in self.findings if f.severity == severity)


def _sev_mark(sev: str) -> str:
    return {HIGH: "[高]", MEDIUM: "[中]", LOW: "[低]"}.get(sev, "[?]")


def render_markdown(data: ReportData) -> str:
    n = len(data.rows)
    lines: list[str] = []
    add = lines.append

    add(f"# {data.title}")
    add("")
    add(f"生成时间：{data.generated_at}　｜　设备 {n} 台　｜　"
        f"风险 {len(data.findings)} 条（高 {data.count(HIGH)} / 中 {data.count(MEDIUM)} / 低 {data.count(LOW)}）　｜　"
        f"合规得分 **{data.score}**（{data.grade}）")
    add("")
    add("## 一、设备与本次变更")
    add("")
    add("| 设备 | 位置 | 采集地址 | 最近备份 | 变更 | 得分 |")
    add("| --- | --- | --- | --- | --- | --- |")
    scores = data.device_scores
    for r in data.rows:
        add(f"| {r.device} | {r.site or '-'} | {r.address} | {r.last_ts} | "
            f"{r.change_text} | {scores.get(r.device, 100)} |")
    add("")

    if data.patches:
        add("## 二、配置变更明细")
        add("")
        for device, patch in data.patches:
            add(f"### {device}")
            add("")
            add("```diff")
            add(patch.rstrip("\n"))
            add("```")
            add("")
    else:
        add("## 二、配置变更明细")
        add("")
        add("本次没有检测到配置变更。")
        add("")

    add("## 三、风险清单")
    add("")
    if not data.findings:
        add("没有命中任何巡检规则。")
        add("")
    else:
        add("| 规则 | 级别 | 设备 | 问题 | 证据（配置原文） |")
        add("| --- | --- | --- | --- | --- |")
        for f in data.findings:
            ev = f.evidence.replace("|", "\\|") if f.evidence else "-"
            add(f"| {f.rule} | {_sev_mark(f.severity)} | {f.device} | {f.title} | `{ev}` |")
        add("")
        add("### 逐条说明")
        add("")
        for f in data.findings:
            add(f"- **{f.rule} {f.title}**（{f.device}，{f.severity}）：{f.detail}")
        add("")

    add("## 四、得分为什么是这个数")
    add("")
    add("每台设备单独算：100 分起扣，高 8 分、中 4 分、低 2 分，扣到 0 为止；整体分取各设备平均。")
    add("一台烂设备不该把另一台的好成绩吃掉，所以不合并扣。")
    add("")
    add("| 设备 | 高 | 中 | 低 | 得分 |")
    add("| --- | --- | --- | --- | --- |")
    for r in data.rows:
        sub = [f for f in data.findings if f.device == r.device]
        add(f"| {r.device} | {sum(1 for f in sub if f.severity == HIGH)} | "
            f"{sum(1 for f in sub if f.severity == MEDIUM)} | "
            f"{sum(1 for f in sub if f.severity == LOW)} | {scores.get(r.device, 100)} |")
    add("")
    add("| 级别 | 条数 | 单条扣分 | 小计 |")
    add("| --- | --- | --- | --- |")
    for sev, weight in ((HIGH, 8), (MEDIUM, 4), (LOW, 2)):
        c = data.count(sev)
        add(f"| {sev} | {c} | {weight} | {c * weight} |")
    add("")
    add("## 五、怎么复现")
    add("")
    add("```bash")
    add("python -m netkit backup --inventory devices.json --db snapshots.db --note \"例行采集\"")
    add("python -m netkit diff   --db snapshots.db --device core-sw1")
    add("python -m netkit audit  --db snapshots.db --out report.md")
    add("```")
    add("")
    add("> 口径说明：只比对“配置块”内的行，注释行、`return`、设备回显的提示行不计入差异；")
    add("> 采集时先执行 `screen-length 0 temporary` 关分页，避免 `---- More ----` 混进配置。")
    add("")
    return "\n".join(lines)


_CSS = """
body{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;margin:0;padding:32px;
     background:#f6f7f9;color:#1c2531;line-height:1.65}
.wrap{max-width:1000px;margin:0 auto;background:#fff;padding:36px 40px;border-radius:6px;
      box-shadow:0 1px 3px rgba(16,24,40,.08)}
h1{font-size:24px;margin:0 0 6px}
h2{font-size:16px;margin:30px 0 10px;padding-bottom:6px;border-bottom:2px solid #13315c;color:#13315c}
h3{font-size:14px;margin:18px 0 8px}
.meta{color:#5b6472;font-size:13px}
.score{display:inline-block;padding:2px 10px;border-radius:99px;font-weight:600;font-size:13px}
.s-good{background:#e6f6ec;color:#1a7f45}.s-mid{background:#fdf3e0;color:#9a6414}
.s-bad{background:#fdeaea;color:#b42318}
table{width:100%;border-collapse:collapse;font-size:13px;margin:8px 0}
th,td{border:1px solid #e2e6ec;padding:7px 9px;text-align:left;vertical-align:top}
th{background:#f1f4f8;font-weight:600}
tr:nth-child(even) td{background:#fbfcfd}
.hi{color:#b42318;font-weight:600}.md{color:#9a6414}.lo{color:#5b6472}
code{background:#f1f4f8;padding:1px 5px;border-radius:3px;font-size:12px;
     font-family:Consolas,"Courier New",monospace}
pre{background:#0f172a;color:#e2e8f0;padding:14px 16px;border-radius:5px;overflow-x:auto;font-size:12px}
pre .add{color:#7ee787}pre .del{color:#ff7b72}
ul{padding-left:20px;font-size:13px}
.note{color:#5b6472;font-size:12px;border-left:3px solid #d0d5dd;padding-left:12px;margin-top:18px}
"""


def _cls(sev: str) -> str:
    return {HIGH: "hi", MEDIUM: "md", LOW: "lo"}.get(sev, "")


def _score_cls(value: int) -> str:
    return "s-good" if value >= 90 else ("s-mid" if value >= 75 else "s-bad")


def _patch_html(patch: str) -> str:
    out = []
    for line in patch.splitlines():
        if line.startswith("+"):
            out.append(f'<span class="add">{html.escape(line)}</span>')
        elif line.startswith("-"):
            out.append(f'<span class="del">{html.escape(line)}</span>')
        else:
            out.append(html.escape(line))
    return "\n".join(out)


def render_html(data: ReportData) -> str:
    e = html.escape
    n = len(data.rows)
    _scores = data.device_scores
    rows_html = "".join(
        f"<tr><td><b>{e(r.device)}</b></td><td>{e(r.site or '-')}</td>"
        f"<td><code>{e(r.address)}</code></td><td>{r.last_ts}</td><td>{e(r.change_text)}</td>"
        f"<td>{_scores.get(r.device, 100)}</td></tr>"
        for r in data.rows
    )
    findings_html = "".join(
        f"<tr><td><code>{f.rule}</code></td>"
        f'<td class="{_cls(f.severity)}">{e(f.severity)}</td>'
        f"<td>{e(f.device)}</td><td>{e(f.title)}</td>"
        f"<td><code>{e(f.evidence) if f.evidence else '-'}</code></td></tr>"
        for f in data.findings
    ) or '<tr><td colspan="5">没有命中任何巡检规则。</td></tr>'

    detail_html = "".join(
        f"<li><b>{e(f.rule)} {e(f.title)}</b>（{e(f.device)}，{e(f.severity)}）：{e(f.detail)}</li>"
        for f in data.findings
    )

    patch_html = ""
    for device, patch in data.patches:
        patch_html += f"<h3>{e(device)}</h3><pre>{_patch_html(patch)}</pre>"
    if not patch_html:
        patch_html = "<p>本次没有检测到配置变更。</p>"

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{e(data.title)}</title><style>{_CSS}</style></head>
<body><div class="wrap">
<h1>{e(data.title)}</h1>
<p class="meta">生成时间：{e(data.generated_at)}　｜　设备 {n} 台　｜　
风险 {len(data.findings)} 条（高 {data.count(HIGH)} / 中 {data.count(MEDIUM)} / 低 {data.count(LOW)}）</p>
<p>合规得分 <span class="score {_score_cls(data.score)}">{data.score} · {data.grade}</span></p>

<h2>一、设备与本次变更</h2>
<table><thead><tr><th>设备</th><th>位置</th><th>采集地址</th><th>最近备份</th><th>变更</th><th>得分</th></tr></thead>
<tbody>{rows_html}</tbody></table>

<h2>二、配置变更明细</h2>
{patch_html}

<h2>三、风险清单</h2>
<table><thead><tr><th>规则</th><th>级别</th><th>设备</th><th>问题</th><th>证据</th></tr></thead>
<tbody>{findings_html}</tbody></table>
<ul>{detail_html or '<li>无</li>'}</ul>

<h2>四、得分口径</h2>
<p>每台设备单独算：100 分起扣，高 8 分、中 4 分、低 2 分，扣到 0 为止；整体分取平均。</p>

<p class="note">只比对配置块内的行；注释、<code>return</code>、回显提示行不计入差异。
采集时先关分页，避免 <code>---- More ----</code> 混进配置。</p>
</div></body></html>
"""
