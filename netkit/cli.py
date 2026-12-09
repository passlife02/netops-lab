"""命令行入口：backup / diff / audit / demo / devices。"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from .audit import audit, grade, score
from .config import dump, parse
from .diff import diff_configs, to_patch
from .drivers import Device, DriverError, fetch
from .report import DeviceRow, ReportData, render_html, render_markdown
from .store import Store


# ---------------------------------------------------------------- 工具

def load_inventory(path: str | Path) -> list[Device]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    items = data.get("devices", data if isinstance(data, list) else [])
    devices: list[Device] = []
    for item in items:
        devices.append(Device(
            name=item["name"],
            host=item.get("host", "127.0.0.1"),
            port=int(item.get("port", 23)),
            transport=item.get("transport", "telnet"),
            username=item.get("username", ""),
            password=item.get("password", ""),
            site=item.get("site", ""),
            file=item.get("file", ""),
        ))
    names = [d.name for d in devices]
    if len(set(names)) != len(names):
        raise SystemExit("设备名重复了，inventory 里每台设备要有唯一 name")
    return devices


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _short(sha: str) -> str:
    return sha[:8]


# ---------------------------------------------------------------- 子命令

def cmd_backup(args) -> int:
    devices = load_inventory(args.inventory)
    if args.device:
        devices = [d for d in devices if d.name == args.device]
        if not devices:
            raise SystemExit(f"inventory 里没有设备 {args.device}")
    store = Store(args.db)
    for dev in devices:
        try:
            text = fetch(dev, timeout=args.timeout)
        except DriverError as exc:
            print(f"[FAIL] {dev.name}: {exc}")
            return 2
        snap = store.save(dev.name, dump(parse(text, dev.name)), note=args.note)
        prev = store.history(dev.name, limit=2)
        change = "首次备份"
        if len(prev) == 2:
            d = diff_configs(parse(prev[1].content, dev.name), parse(prev[0].content, dev.name))
            change = d.summary()
        print(f"[OK] {dev.name:<12} 快照 #{snap.id}  {snap.lines:>4} 行  sha {_short(snap.sha)}  {change}")
    store.close()
    return 0


def cmd_diff(args) -> int:
    store = Store(args.db)
    to = store.get(args.to) if args.to else store.latest(args.device)
    if to is None:
        raise SystemExit(f"没有 {args.device} 的快照")
    if args.from_id:
        left = store.get(args.from_id)
    elif args.to:
        older = [s for s in store.history(args.device, limit=50) if s.id < to.id]
        left = older[0] if older else None
    else:
        left = store.previous(args.device)
    if left is None:
        raise SystemExit("只有一份快照，没有可比对的基线")
    result = diff_configs(parse(left.content, args.device), parse(to.content, args.device))
    print(f"{args.device}: #{left.id} ({left.ts})  ->  #{to.id} ({to.ts})")
    print(result.summary())
    if not result.is_empty:
        print()
        print(to_patch(result, f"{args.device}#{left.id}", f"{args.device}#{to.id}").rstrip("\n"))
    store.close()
    return 0


def cmd_audit(args) -> int:
    store = Store(args.db)
    devices = store.devices()
    if args.device:
        devices = [d for d in devices if d == args.device]
    if not devices:
        raise SystemExit("库里没有快照，先跑 backup")

    site_map: dict[str, str] = {}
    address_map: dict[str, str] = {}
    if args.inventory and Path(args.inventory).exists():
        for d in load_inventory(args.inventory):
            site_map[d.name] = d.site
            address_map[d.name] = d.public()["address"]

    rows: list[DeviceRow] = []
    patches: list[tuple[str, str]] = []
    findings = []
    for name in devices:
        snap = store.latest(name)
        if snap is None:
            continue
        cfg = parse(snap.content, name)
        prev = store.previous(name)
        change = None
        if prev is not None:
            change = diff_configs(parse(prev.content, name), cfg)
            if not change.is_empty:
                patches.append((name, to_patch(change, f"#{prev.id}", f"#{snap.id}")))
        rows.append(DeviceRow(
            device=name,
            site=site_map.get(name, ""),
            address=address_map.get(name, "-"),
            last_ts=snap.ts,
            change=change,
            note=snap.note,
        ))
        findings.extend(audit(cfg))

    data = ReportData(generated_at=_now(), rows=rows, findings=findings, patches=patches)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_markdown(data), encoding="utf-8")
    html_path = out.with_suffix(".html")
    html_path.write_text(render_html(data), encoding="utf-8")
    print(f"报告已写出：{out}")
    print(f"网页版：    {html_path}")
    print(f"设备 {len(rows)} 台，风险 {len(findings)} 条，合规得分 {data.score}（{data.grade}）")
    store.close()
    return 0


def cmd_devices(args) -> int:
    if args.inventory:
        for d in load_inventory(args.inventory):
            print(f"{d.name:<14} {d.transport:<7} {d.public()['address']:<24} {d.site}")
        return 0
    store = Store(args.db)
    for name in store.devices():
        snap = store.latest(name)
        print(f"{name:<14} 最近快照 #{snap.id} {snap.ts} {snap.lines} 行")
    store.close()
    return 0


DEMO_MUTATION = [
    ("port default vlan 10", "port default vlan 20"),
    ("vlan batch 10 30", "vlan batch 10 20 30"),
    ("ntp-service unicast-server 10.10.10.10", None),
]


def cmd_demo(args) -> int:
    """不开设备也能跑完整链路：起两台假交换机 -> 备份 -> 改配置 -> 再备份 -> 报告。"""
    from .vdevice import VirtualDevice

    work = Path(args.workdir)
    (work / "devices").mkdir(parents=True, exist_ok=True)
    root = _repo_root()
    core_cfg = (root / "examples" / "core-sw1.cfg").read_text(encoding="utf-8")
    edge_cfg = (root / "examples" / "edge-sw2.cfg").read_text(encoding="utf-8")

    core = VirtualDevice("core-sw1", core_cfg, port=0, paging=12)
    edge = VirtualDevice("edge-sw2", edge_cfg, port=0, paging=0)
    core.start()
    edge.start()
    try:
        inventory = {"devices": [
            {"name": "core-sw1", "host": "127.0.0.1", "port": core.port, "transport": "telnet",
             "username": "admin", "password": "admin", "site": "总部机房 A01"},
            {"name": "edge-sw2", "host": "127.0.0.1", "port": edge.port, "transport": "telnet",
             "username": "admin", "password": "admin", "site": "车间接入 3F"},
        ]}
        inv_path = work / "devices.json"
        inv_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")

        db = work / "snapshots.db"
        print("== 第 1 次采集（变更前）==")
        rc = cmd_backup(argparse.Namespace(inventory=str(inv_path), db=str(db), device=None,
                                          note="变更前基线", timeout=6.0))
        if rc != 0:
            return rc

        changed = core_cfg
        for old, new in DEMO_MUTATION:
            if new is None:
                changed = "\n".join(l for l in changed.splitlines() if old not in l)
            else:
                changed = changed.replace(old, new)
        core.set_config(changed)
        print("\n== 核心交换机刚被人改了配置（改 VLAN、删 NTP），第 2 次采集 ==")
        rc = cmd_backup(argparse.Namespace(inventory=str(inv_path), db=str(db), device="core-sw1",
                                          note="变更后", timeout=6.0))
        if rc != 0:
            return rc

        print("\n== 差异 ==")
        cmd_diff(argparse.Namespace(db=str(db), device="core-sw1", **{"from_id": None, "to": None}))

        print("\n== 巡检报告 ==")
        cmd_audit(argparse.Namespace(db=str(db), device=None, inventory=str(inv_path),
                                    out=str(work / "report.md")))
        print(f"\n产物目录：{work.resolve()}")
        return 0
    finally:
        core.stop()
        edge.stop()


# ---------------------------------------------------------------- 入口

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="netkit",
        description="网络设备配置备份、变更对比与合规巡检（零第三方依赖）",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("backup", help="登录设备抓配置并存快照")
    b.add_argument("--inventory", required=True, help="设备清单 JSON")
    b.add_argument("--db", default="snapshots.db", help="快照库路径")
    b.add_argument("--device", help="只采一台")
    b.add_argument("--note", default="", help="这次采集的备注（写进快照）")
    b.add_argument("--timeout", type=float, default=6.0)
    b.set_defaults(func=cmd_backup)

    d = sub.add_parser("diff", help="看某台设备两次快照之间改了什么")
    d.add_argument("--db", default="snapshots.db")
    d.add_argument("--device", required=True)
    d.add_argument("--from", dest="from_id", type=int, help="左端快照 id（默认取上一条）")
    d.add_argument("--to", type=int, help="右端快照 id（默认取最新）")
    d.set_defaults(func=cmd_diff)

    a = sub.add_parser("audit", help="按 10 条规则巡检并出报告")
    a.add_argument("--db", default="snapshots.db")
    a.add_argument("--device", help="只巡检一台")
    a.add_argument("--inventory", help="带 inventory 可以补上位置与地址")
    a.add_argument("--out", default="report.md")
    a.set_defaults(func=cmd_audit)

    v = sub.add_parser("devices", help="列设备（来自 inventory 或快照库）")
    v.add_argument("--inventory")
    v.add_argument("--db", default="snapshots.db")
    v.set_defaults(func=cmd_devices)

    m = sub.add_parser("demo", help="起两台虚拟交换机，跑完整链路")
    m.add_argument("--workdir", default="out-demo")
    m.set_defaults(func=cmd_demo)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except DriverError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
