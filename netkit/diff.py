"""结构化配置 diff：把“改了什么”变成按配置块归类的增删行。

为什么不用纯文本 diff：现场要回答的是“他动了哪个接口 / 哪条 ACL”，
文本 diff 只能给出行号，看不到归属。这里给每一条变更都配上所属配置块。
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field

from .config import DeviceConfig


@dataclass
class Change:
    kind: str      # add | del
    section: str   # 所属配置块（顶层命令），全局行用 "(全局)"
    line: str

    def as_dict(self) -> dict:
        return {"kind": self.kind, "section": self.section, "line": self.line}


@dataclass
class DiffResult:
    left: DeviceConfig
    right: DeviceConfig
    changes: list[Change] = field(default_factory=list)

    @property
    def added(self) -> list[Change]:
        return [c for c in self.changes if c.kind == "add"]

    @property
    def removed(self) -> list[Change]:
        return [c for c in self.changes if c.kind == "del"]

    @property
    def is_empty(self) -> bool:
        return not self.changes

    def sections(self) -> list[str]:
        """受影响的配置块（去重，按首次出现排序）。"""
        seen: list[str] = []
        for c in self.changes:
            if c.section not in seen:
                seen.append(c.section)
        return seen

    def summary(self) -> str:
        if self.is_empty:
            return "无配置变更"
        return f"{len(self.added)} 行新增 / {len(self.removed)} 行删除，涉及 {len(self.sections())} 个配置块"

    def as_dict(self) -> dict:
        return {
            "device": self.right.device or self.left.device,
            "added": len(self.added),
            "removed": len(self.removed),
            "sections": self.sections(),
            "changes": [c.as_dict() for c in self.changes],
        }


def annotate(cfg: DeviceConfig) -> tuple[list[str], list[str]]:
    """把配置摊平成“行 + 所属配置块”两个平行列表。

    有子命令的块（interface / user-interface / ospf / acl）用块头当归属；
    没有子命令的顶层单行（vlan batch、ntp-service 之类）归到“全局”，
    否则报告里会出现 “@@ vlan batch 10 30 @@” 下面跟着同一行，读起来像 bug。
    """
    lines: list[str] = []
    sections: list[str] = []
    for block in cfg.blocks:
        if block.body:
            lines.append(block.header)
            sections.append(block.header)
            for body_line in block.body:
                lines.append(" " + body_line)
                sections.append(block.header)
        else:
            lines.append(block.header)
            sections.append("(全局)")
    return lines, sections


def diff_configs(left: DeviceConfig, right: DeviceConfig) -> DiffResult:
    a, sec_a = annotate(left)
    b, sec_b = annotate(right)

    result = DiffResult(left=left, right=right)
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        for idx in range(i1, i2):
            result.changes.append(Change("del", sec_a[idx], a[idx]))
        for idx in range(j1, j2):
            result.changes.append(Change("add", sec_b[idx], b[idx]))
    return result


def to_patch(result: DiffResult, left_label: str = "旧版本", right_label: str = "新版本") -> str:
    """生成人能直接读的补丁文本（按配置块分组）。"""
    if result.is_empty:
        return "(无差异)\n"
    lines = [f"--- {left_label}", f"+++ {right_label}"]
    grouped: dict[str, list[Change]] = {}
    for c in result.changes:
        grouped.setdefault(c.section, []).append(c)
    for section in result.sections():
        lines.append(f"@@ {section} @@")
        for c in grouped[section]:
            prefix = "+" if c.kind == "add" else "-"
            lines.append(f"{prefix}{c.line}")
    return "\n".join(lines) + "\n"


def line_diff_text(left_text: str, right_text: str) -> str:
    """纯文本对照（给“我就想看一眼”的场景）。"""
    a = left_text.splitlines()
    b = right_text.splitlines()
    return "".join(difflib.unified_diff(a, b, lineterm="\n", n=2))
