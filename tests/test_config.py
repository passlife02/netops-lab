"""配置解析的单元测试。"""

import unittest

from netkit.config import DeviceConfig, normalize_line, parse, dump

SAMPLE = """#
sysname core-sw1
#
vlan batch 10 30
#
interface Vlanif10
 ip address 10.10.10.1 255.255.255.0
#
interface GigabitEthernet0/0/1
 description to-edge
 port link-type trunk
 port trunk allow-pass vlan 10 30
#
ntp-service unicast-server 10.10.10.10
#
user-interface vty 0 4
 authentication-mode password
 acl 2000 inbound
#
return
"""


class ParseTest(unittest.TestCase):
    def setUp(self):
        self.cfg = parse(SAMPLE, device="core-sw1")

    def test_sysname(self):
        self.assertEqual(self.cfg.sysname, "core-sw1")

    def test_top_level_block_has_no_body(self):
        headers = [b.header for b in self.cfg.blocks]
        self.assertIn("vlan batch 10 30", headers)
        block = self.cfg.section("vlan batch 10 30")
        self.assertEqual(block.body, [])

    def test_body_lines_belong_to_previous_header(self):
        block = self.cfg.section("interface GigabitEthernet0/0/1")
        self.assertIsNotNone(block)
        self.assertEqual(
            block.body,
            ["description to-edge", "port link-type trunk", "port trunk allow-pass vlan 10 30"],
        )

    def test_noise_lines_are_dropped(self):
        text = "Current configuration : 1234 bytes\n!\nsysname x\nreturn\n"
        cfg = parse(text)
        self.assertEqual([b.header for b in cfg.blocks], ["sysname x"])

    def test_section_prefix_boundary(self):
        # 按“整词边界”匹配：interface 能命中第一个接口块
        self.assertIsNotNone(self.cfg.section("interface"))
        self.assertIsNotNone(self.cfg.section("interface Vlanif10"))
        # Vlanif 不是完整词，不命中 Vlanif10（避免误配 Vlanif1 与 Vlanif10）
        self.assertIsNone(self.cfg.section("interface Vlanif"))
        self.assertIsNone(self.cfg.section("interface Vlanif20"))

    def test_sections_returns_all(self):
        self.assertEqual(len(self.cfg.sections("interface")), 2)

    def test_value_of(self):
        block = self.cfg.section("interface Vlanif10")
        self.assertEqual(block.value_of("ip address"), "10.10.10.1 255.255.255.0")
        self.assertIsNone(block.value_of("description"))

    def test_has(self):
        block = self.cfg.section("user-interface vty 0 4")
        self.assertTrue(block.has("acl"))
        self.assertFalse(block.has("authentication-mode none"))

    def test_find_line(self):
        hits = self.cfg.find_line("ntp-service")
        self.assertEqual(hits, ["ntp-service unicast-server 10.10.10.10"])

    def test_flat_text_roundtrip(self):
        again = parse(dump(self.cfg))
        self.assertEqual(dump(again), dump(self.cfg))

    def test_empty_text(self):
        cfg = parse("")
        self.assertEqual(cfg.blocks, [])
        self.assertEqual(cfg.sysname, "")

    def test_normalize_line(self):
        self.assertEqual(normalize_line("  port   default    vlan 10  "), "port default vlan 10")


if __name__ == "__main__":
    unittest.main()
