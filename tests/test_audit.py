"""合规巡检规则的单元测试：每条规则都要有“命中”和“不命中”两种样例。"""

import unittest

from netkit.audit import HIGH, LOW, MEDIUM, audit, grade, score
from netkit.config import parse

# 一份“体检合格”的配置：所有规则都不应命中
CLEAN = """#
sysname core-sw1
#
vlan batch 10 30
#
stp mode rstp
stp bpdu-protection
#
stelnet server enable
#
snmp-agent community read cipher %^%#Qm2x!rT
#
ntp-service unicast-server 10.10.10.10
#
info-center loghost 10.10.10.20
#
acl 2000
 rule 5 permit source 10.10.0.0 0.0.255.255
#
interface Vlanif10
 description management
 ip address 10.10.10.1 255.255.255.0
#
interface GigabitEthernet0/0/1
 description to-edge-sw2
 port link-type trunk
#
user-interface con 0
 authentication-mode password
#
user-interface vty 0 4
 authentication-mode password
 acl 2000 inbound
 protocol inbound ssh
#
return
"""


def findings(text):
    return audit(parse(text, device="core-sw1"))


def rules(text):
    return [f.rule for f in findings(text)]


class CleanConfigTest(unittest.TestCase):
    def test_clean_config_has_no_findings(self):
        got = findings(CLEAN)
        self.assertEqual([f.rule for f in got], [], msg="合格配置不应报任何风险")

    def test_clean_config_scores_full(self):
        self.assertEqual(score([]), 100)
        self.assertEqual(grade(100), "良好")


class RuleHitTest(unittest.TestCase):
    def test_r001_telnet_enabled(self):
        self.assertIn("R001", rules(CLEAN + "telnet server enable\n"))

    def test_r002_snmp_public(self):
        self.assertIn("R002", rules(CLEAN + "snmp-agent community read public\n"))

    def test_r002_snmp_private(self):
        self.assertIn("R002", rules(CLEAN + "snmp-agent community write private\n"))

    def test_r003_vty_without_acl(self):
        text = CLEAN.replace(" acl 2000 inbound\n", "")
        self.assertIn("R003", rules(text))

    def test_r004_plaintext_password(self):
        text = CLEAN + "set authentication password simple admin@123\n"
        self.assertIn("R004", rules(text))

    def test_r005_missing_ntp(self):
        text = CLEAN.replace("ntp-service unicast-server 10.10.10.10\n", "")
        self.assertIn("R005", rules(text))

    def test_r006_missing_syslog(self):
        text = CLEAN.replace("info-center loghost 10.10.10.20\n", "")
        self.assertIn("R006", rules(text))

    def test_r007_missing_bpdu_protection(self):
        text = CLEAN.replace("stp bpdu-protection\n", "")
        self.assertIn("R007", rules(text))

    def test_r008_missing_ssh(self):
        text = CLEAN.replace("stelnet server enable\n", "")
        self.assertIn("R008", rules(text))

    def test_r009_console_without_auth(self):
        text = CLEAN.replace(
            "user-interface con 0\n authentication-mode password\n", "user-interface con 0\n"
        )
        self.assertIn("R009", rules(text))

    def test_r010_interface_without_description(self):
        text = CLEAN.replace(" description to-edge-sw2\n", "")
        self.assertIn("R010", rules(text))


class SeverityAndScoreTest(unittest.TestCase):
    def test_severity_weights(self):
        got = findings(CLEAN + "telnet server enable\n")
        self.assertEqual(got[0].severity, HIGH)

    def test_score_deducts_by_severity(self):
        one_high = findings(CLEAN + "telnet server enable\n")
        self.assertEqual(score(one_high), 100 - 8)

    def test_score_floor_is_zero(self):
        bad = CLEAN + "telnet server enable\nsnmp-agent community read public\n"
        bad = bad.replace(" acl 2000 inbound\n", "").replace("ntp-service unicast-server 10.10.10.10\n", "")
        self.assertGreaterEqual(score(findings(bad)), 0)

    def test_grade_thresholds(self):
        self.assertEqual(grade(95), "良好")
        self.assertEqual(grade(90), "良好")
        self.assertEqual(grade(80), "待改进")
        self.assertEqual(grade(75), "待改进")
        self.assertEqual(grade(60), "有风险")

    def test_findings_sorted_by_severity(self):
        text = CLEAN + "telnet server enable\n"
        text = text.replace("ntp-service unicast-server 10.10.10.10\n", "")
        got = findings(text)
        self.assertEqual(got[0].severity, HIGH)
        self.assertEqual(got[-1].severity, LOW)

    def test_finding_carries_evidence(self):
        got = findings(CLEAN + "snmp-agent community read public\n")
        target = [f for f in got if f.rule == "R002"][0]
        self.assertIn("public", target.evidence)
        self.assertEqual(target.device, "core-sw1")


if __name__ == "__main__":
    unittest.main()
