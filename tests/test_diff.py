"""结构化 diff 的单元测试。"""

import unittest

from netkit.config import parse
from netkit.diff import annotate, diff_configs, line_diff_text, to_patch

BASE = """#
sysname core-sw1
#
vlan batch 10 30
#
interface GigabitEthernet0/0/1
 description to-edge
 port default vlan 10
#
ntp-service unicast-server 10.10.10.10
#
"""


def cfg(text):
    return parse(text, device="core-sw1")


class DiffTest(unittest.TestCase):
    def test_no_change(self):
        result = diff_configs(cfg(BASE), cfg(BASE))
        self.assertTrue(result.is_empty)
        self.assertEqual(len(result.added), 0)
        self.assertEqual(len(result.removed), 0)

    def test_added_line(self):
        new = BASE.replace("#\n", "#\nsnmp-agent community read public\n", 1)
        result = diff_configs(cfg(BASE), cfg(new))
        self.assertEqual(len(result.added), 1)
        self.assertEqual(len(result.removed), 0)

    def test_removed_line(self):
        new = BASE.replace("ntp-service unicast-server 10.10.10.10\n", "")
        result = diff_configs(cfg(BASE), cfg(new))
        self.assertEqual(len(result.removed), 1)
        self.assertEqual(len(result.added), 0)

    def test_modified_line_counts_as_del_and_add(self):
        new = BASE.replace("port default vlan 10", "port default vlan 20")
        result = diff_configs(cfg(BASE), cfg(new))
        self.assertEqual((len(result.added), len(result.removed)), (1, 1))

    def test_section_of_top_level_line_is_global(self):
        new = BASE.replace("vlan batch 10 30", "vlan batch 10 20 30")
        result = diff_configs(cfg(BASE), cfg(new))
        sections = {c.section for c in result.changes}
        self.assertEqual(sections, {"(全局)"})

    def test_section_of_body_line_is_header(self):
        new = BASE.replace("port default vlan 10", "port default vlan 20")
        result = diff_configs(cfg(BASE), cfg(new))
        sections = {c.section for c in result.changes}
        self.assertEqual(sections, {"interface GigabitEthernet0/0/1"})

    def test_sections_list_is_deduped(self):
        new = BASE.replace(
            "port default vlan 10", "port default vlan 20\n port link-type access"
        )
        result = diff_configs(cfg(BASE), cfg(new))
        self.assertEqual(result.sections(), ["interface GigabitEthernet0/0/1"])

    def test_summary_text(self):
        new = BASE.replace("port default vlan 10", "port default vlan 20")
        result = diff_configs(cfg(BASE), cfg(new))
        summary = result.summary()
        self.assertIn("1 行新增", summary)
        self.assertIn("1 行删除", summary)

    def test_patch_contains_markers(self):
        new = BASE.replace("port default vlan 10", "port default vlan 20")
        patch = to_patch(diff_configs(cfg(BASE), cfg(new)), "before", "after")
        self.assertIn("--- before", patch)
        self.assertIn("+++ after", patch)
        self.assertIn("@@ interface GigabitEthernet0/0/1 @@", patch)
        self.assertIn("- port default vlan 10", patch)
        self.assertIn("+ port default vlan 20", patch)

    def test_annotate_marks_global_and_block(self):
        lines, sections = annotate(cfg(BASE))
        pairs = dict(zip(lines, sections))
        self.assertEqual(pairs["vlan batch 10 30"], "(全局)")
        self.assertEqual(pairs[" port default vlan 10"], "interface GigabitEthernet0/0/1")

    def test_line_diff_text(self):
        new = BASE.replace("vlan batch 10 30", "vlan batch 10 20 30")
        text = line_diff_text(cfg(BASE).text(), cfg(new).text())
        self.assertTrue(text.startswith("---"))
        self.assertIn("+vlan batch 10 20 30", text)

    def test_empty_side(self):
        result = diff_configs(cfg(BASE), cfg(""))
        self.assertEqual(len(result.removed), len(cfg(BASE).flat()))
        self.assertEqual(len(result.added), 0)


if __name__ == "__main__":
    unittest.main()
