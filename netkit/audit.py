"""配置巡检：把“老法师一眼能看出来的问题”写成 10 条可执行的规则。

每一条都带证据行——报告里不能只说“有风险”，得指到配置的第几行写了什么，
否则现场不认：你说我没配 syslog，我翻给你看反而更尴尬。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .config import DeviceConfig

HIGH = "高"
MEDIUM = "中"
LOW = "低"

WEIGHTS = {HIGH: 8, MEDIUM: 4, LOW: 2}


@dataclass
class Finding:
    rule: str
    severity: str
    device: str
    title: str
    detail: str
    evidence: str = ""

    def as_dict(self) -> dict:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "device": self.device,
            "title": self.title,
            "detail": self.detail,
            "evidence": self.evidence,
        }


def _has_line(cfg: DeviceConfig, pattern: str) -> list[str]:
    rx = re.compile(pattern)
    return [ln for ln in cfg.find_line("") if rx.search(ln)]


def _vty_blocks(cfg: DeviceConfig):
    return cfg.sections("user-interface vty")


# ---- 10 条规则 ------------------------------------------------------

def rule_telnet(cfg: DeviceConfig) -> list[Finding]:
    hits = _has_line(cfg, r"^\s*?telnet server enable\s*$|^telnet server enable$")
    if hits:
        return [Finding("R001", HIGH, cfg.sysname, "Telnet 服务是开着的",
                        "telnet 明文传输账号口令，能被同网段抓包直接读出；生产网应关掉，管理走 SSH。",
                        hits[0])]
    return []


def rule_snmp_community(cfg: DeviceConfig) -> list[Finding]:
    out = []
    for line in cfg.find_line("snmp-agent community"):
        if re.search(r"\b(public|private|read|write)\b", line) and "cipher" not in line:
            if re.search(r"\b(public|private)\b", line):
                out.append(Finding("R002", HIGH, cfg.sysname, "SNMP 团体字是默认值",
                                   "public/private 等于没有认证，任何人能读甚至写设备。",
                                   line.strip()))
    return out


def rule_vty_acl(cfg: DeviceConfig) -> list[Finding]:
    out = []
    for blk in _vty_blocks(cfg):
        if not blk.has("acl"):
            out.append(Finding("R003", HIGH, cfg.sysname, "VTY 没有访问控制",
                               f"{blk.header} 少一条 acl，管理口等于对全网敞开。",
                               blk.header))
    return out


def rule_plain_password(cfg: DeviceConfig) -> list[Finding]:
    out = []
    for line in cfg.find_line("password"):
        if re.search(r"password\s+(simple|plain)\s+", line):
            out.append(Finding("R004", HIGH, cfg.sysname, "存在明文口令",
                               "password simple 在配置文件里是明文，任何拿到备份的人都能直接登设备。",
                               line.strip()))
    return out


def rule_ntp(cfg: DeviceConfig) -> list[Finding]:
    if not _has_line(cfg, r"^ntp-service (unicast-server|server)"):
        return [Finding("R005", LOW, cfg.sysname, "没有配 NTP",
                        "时间不同步，日志时间戳互相错位，排障时对不上；审计也过不了。", "")]
    return []


def rule_syslog(cfg: DeviceConfig) -> list[Finding]:
    if not _has_line(cfg, r"^info-center loghost"):
        return [Finding("R006", MEDIUM, cfg.sysname, "没有配 syslog 外送",
                        "日志只存在本地缓冲，设备重启就没了；出问题时没有历史证据。", "")]
    return []


def rule_bpdu(cfg: DeviceConfig) -> list[Finding]:
    if not _has_line(cfg, r"^stp bpdu-protection"):
        return [Finding("R007", MEDIUM, cfg.sysname, "没开 BPDU 保护",
                        "接入层收到伪造 BPDU 会把边缘口关掉，一个恶意/错接的交换机能让一片断网。", "")]
    return []


def rule_ssh(cfg: DeviceConfig) -> list[Finding]:
    if not _has_line(cfg, r"^stelnet server enable"):
        return [Finding("R008", MEDIUM, cfg.sysname, "没开 SSH 服务",
                        "只能靠 telnet 管理，等于管理流量全程明文。", "")]
    return []


def rule_console_auth(cfg: DeviceConfig) -> list[Finding]:
    out = []
    for blk in cfg.sections("user-interface con"):
        if not blk.has("authentication-mode"):
            out.append(Finding("R009", HIGH, cfg.sysname, "Console 口没有认证",
                               "现场插上串口线就能进设备，机柜门一开就等于拿到配置权限。",
                               blk.header))
    return out


def rule_interface_description(cfg: DeviceConfig) -> list[Finding]:
    out = []
    for blk in cfg.sections("interface"):
        if blk.header.startswith("interface NULL"):
            continue
        if not blk.has("description"):
            out.append(Finding("R010", LOW, cfg.sysname, "接口没有描述",
                               f"{blk.header} 没有 description，半年后没人知道这根线通向哪，"
                               f"割接和排障都要现场摸线。",
                               blk.header))
    return out


RULES = [
    rule_telnet, rule_snmp_community, rule_vty_acl, rule_plain_password,
    rule_ntp, rule_syslog, rule_bpdu, rule_ssh, rule_console_auth,
    rule_interface_description,
]


def audit(cfg: DeviceConfig) -> list[Finding]:
    findings: list[Finding] = []
    for rule in RULES:
        findings.extend(rule(cfg))
    order = {HIGH: 0, MEDIUM: 1, LOW: 2}
    findings.sort(key=lambda f: (order.get(f.severity, 9), f.rule))
    return findings


def score(findings: list[Finding]) -> int:
    """单台设备 100 分起扣，扣到 0 为止。"""
    total = sum(WEIGHTS.get(f.severity, 0) for f in findings)
    return max(0, 100 - total)


def grade(value: int) -> str:
    if value >= 90:
        return "良好"
    if value >= 75:
        return "待改进"
    return "有风险"
