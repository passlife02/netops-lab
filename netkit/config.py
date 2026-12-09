"""华为 VRP 风格配置的解析与归一化。

设计取舍：不做完整语法树。运维现场真正要看的是“配置块”和“块里的行”，
做成 Block 列表就够用，而且对人可读（diff、报告、证据行都直接引用原文）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# 设备回显里会混进来的噪声行（备份时不应算作配置内容）
_NOISE_PATTERNS = (
    re.compile(r"^Current configuration\b.*$"),
    re.compile(r"^!.*$"),
    re.compile(r"^return\s*$"),
    re.compile(r"^Building configuration\b.*$"),
    re.compile(r"^\s*<.+>\s*(display|save)\b.*$"),
)


def normalize_line(line: str) -> str:
    """去行尾空白、把行内连续空格压成一个。"""
    return re.sub(r"[ \t]+", " ", line).strip()


@dataclass
class Block:
    """一个配置块：顶层一行 + 若干缩进子命令。"""

    header: str
    body: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        return [self.header] + [" " + b for b in self.body]

    def has(self, keyword: str) -> bool:
        keyword = keyword.strip()
        return any(b == keyword or b.startswith(keyword + " ") for b in self.body)

    def value_of(self, keyword: str) -> str | None:
        keyword = keyword.strip()
        for b in self.body:
            if b == keyword:
                return ""
            if b.startswith(keyword + " "):
                return b[len(keyword) + 1:].strip()
        return None


@dataclass
class DeviceConfig:
    """一份设备配置快照。"""

    device: str = ""
    blocks: list[Block] = field(default_factory=list)
    raw: str = ""

    # ---- 基本信息 -------------------------------------------------
    @property
    def sysname(self) -> str:
        for b in self.blocks:
            if b.header.startswith("sysname "):
                return b.header.split(" ", 1)[1].strip()
        return self.device

    def headers(self) -> list[str]:
        return [b.header for b in self.blocks]

    def section(self, prefix: str) -> Block | None:
        for b in self.blocks:
            if b.header == prefix or b.header.startswith(prefix + " "):
                return b
        return None

    def sections(self, prefix: str) -> list[Block]:
        return [b for b in self.blocks if b.header == prefix or b.header.startswith(prefix + " ")]

    def find_line(self, needle: str) -> list[str]:
        """在整份配置里搜一行（用于巡检取证）。"""
        out = []
        for block in self.blocks:
            for line in block.lines():
                if needle in line:
                    out.append(line)
        return out

    def flat(self) -> list[str]:
        out: list[str] = []
        for b in self.blocks:
            out.extend(b.lines())
        return out

    def text(self) -> str:
        return "\n".join(self.flat())


def parse(text: str, device: str = "") -> DeviceConfig:
    """把设备回显解析成 Block 列表。"""
    cfg = DeviceConfig(device=device, raw=text)
    current: Block | None = None
    for raw_line in text.splitlines():
        line = raw_line.rstrip("\r\n")
        if not line.strip():
            continue
        if any(p.match(line.strip()) for p in _NOISE_PATTERNS):
            continue
        normalized = normalize_line(line)
        if not normalized:
            continue
        indented = bool(re.match(r"^\s", raw_line))
        if indented and current is not None:
            current.body.append(normalized)
        else:
            current = Block(header=normalized)
            cfg.blocks.append(current)
    return cfg


def dump(cfg: DeviceConfig) -> str:
    """还原成设备能接受的文本（用于存档与人工比对）。"""
    return "\n".join(cfg.flat()) + "\n"


def volatile_lines(cfg: DeviceConfig) -> list[str]:
    """会随时间变化、但不应触发变更告警的行。"""
    out = []
    for b in cfg.blocks:
        for line in b.lines():
            if "uptime is" in line or line.startswith("ntp-service server") or "last configuration" in line:
                out.append(line)
    return out
