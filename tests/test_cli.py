"""CLI 端到端测试：demo 一条命令跑通，报告能落到磁盘且中文不乱码。"""

import contextlib
import io
import json
import unittest
from pathlib import Path

import _bootstrap
from _bootstrap import case_dir, drop

from netkit.cli import main

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*argv):
    """跑一次 CLI，返回 (退出码, stdout)。"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = main(list(argv))
    return code, buf.getvalue()


class DemoTest(unittest.TestCase):
    def setUp(self):
        self.wd = case_dir("demo")
        self.addCleanup(drop, self.wd)

    def test_demo_exit_code(self):
        code, _ = run_cli("demo", "--workdir", str(self.wd))
        self.assertEqual(code, 0)

    def test_demo_writes_reports(self):
        run_cli("demo", "--workdir", str(self.wd))
        md = self.wd / "report.md"
        html = self.wd / "report.html"
        self.assertTrue(md.exists(), "demo 应写出 report.md")
        self.assertTrue(html.exists(), "demo 应写出 report.html")
        text = md.read_text(encoding="utf-8")
        for section in ("一、设备与本次变更", "二、配置变更明细", "三、风险清单", "四、得分"):
            self.assertIn(section, text)
        self.assertIn("<table", html.read_text(encoding="utf-8"))

    def test_demo_outputs_are_gbk_encodable(self):
        """现场控制台是 GBK：报告里有 U+2212 之类字符就会直接崩。"""
        run_cli("demo", "--workdir", str(self.wd))
        for name in ("report.md", "report.html"):
            data = (self.wd / name).read_text(encoding="utf-8")
            data.encode("gbk")  # 抛 UnicodeEncodeError 即失败

    def test_demo_records_snapshots(self):
        import sqlite3

        run_cli("demo", "--workdir", str(self.wd))
        db = self.wd / "snapshots.db"
        self.assertTrue(db.exists())
        conn = sqlite3.connect(str(db))
        try:
            rows = conn.execute("select device, count(*) from snapshot group by device").fetchall()
        finally:
            conn.close()
        devices = {name: n for name, n in rows}
        self.assertEqual(devices.get("core-sw1"), 2)
        self.assertEqual(devices.get("edge-sw2"), 1)


class SubcommandTest(unittest.TestCase):
    def setUp(self):
        self.wd = case_dir("cli")
        self.addCleanup(drop, self.wd)
        self.db = str(self.wd / "snap.db")
        self.inv = self.wd / "devices.json"
        self.inv.write_text(json.dumps({"devices": [
            {"name": "core-sw1", "transport": "file",  "file": str(ROOT / "examples" / "core-sw1.cfg"), "site": "总部机房"},
            {"name": "edge-sw2", "transport": "file",  "file": str(ROOT / "examples" / "edge-sw2.cfg"), "site": "车间"},
        ]}, ensure_ascii=False), encoding="utf-8")

    def test_backup_then_audit(self):
        code, out = run_cli("backup", "--inventory", str(self.inv), "--db", self.db)
        self.assertEqual(code, 0, out)
        self.assertIn("core-sw1", out)
        report = self.wd / "audit.md"
        code, out = run_cli("audit", "--db", self.db, "--out", str(report))
        self.assertEqual(code, 0, out)
        self.assertTrue(report.exists())
        self.assertTrue(report.with_suffix(".html").exists())

    def test_devices_listing(self):
        run_cli("backup", "--inventory", str(self.inv), "--db", self.db)
        code, out = run_cli("devices", "--db", self.db)
        self.assertEqual(code, 0)
        self.assertIn("core-sw1", out)
        self.assertIn("edge-sw2", out)

    def test_diff_after_touching_config(self):
        run_cli("backup", "--inventory", str(self.inv), "--db", self.db)
        changed = self.wd / "core-sw1.cfg"
        original = (ROOT / "examples" / "core-sw1.cfg").read_text(encoding="utf-8")
        changed.write_text(original.replace("vlan batch 10", "vlan batch 10 20"), encoding="utf-8")
        inv2 = self.wd / "devices2.json"
        inv2.write_text(json.dumps({"devices": [
            {"name": "core-sw1", "transport": "file", "file": str(changed)},
        ]}, ensure_ascii=False), encoding="utf-8")
        run_cli("backup", "--inventory", str(inv2), "--db", self.db)
        code, out = run_cli("diff", "--db", self.db, "--device", "core-sw1")
        self.assertEqual(code, 0)
        self.assertIn("vlan batch 10 20", out)


if __name__ == "__main__":
    unittest.main()
