"""驱动层测试：Telnet 客户端对着内置虚拟设备跑，不需要真机。"""

import unittest

import _bootstrap
from _bootstrap import case_dir, drop

from netkit.drivers import Device, DriverError, TelnetDriver, fetch
from netkit.vdevice import VirtualDevice

CONFIG = """#
sysname core-sw1
#
vlan batch 10 30
#
interface GigabitEthernet0/0/1
 description to-edge
 port default vlan 10
#
return
"""


class TelnetDriverTest(unittest.TestCase):
    def setUp(self):
        self.dev = VirtualDevice("core-sw1", CONFIG, username="admin", password="admin")
        self.dev.start()
        self.addCleanup(self.dev.stop)

    def test_login_and_fetch_config(self):
        with TelnetDriver("127.0.0.1", self.dev.port, "admin", "admin") as driver:
            text = driver.fetch_config()
        self.assertIn("sysname core-sw1", text)
        self.assertIn("port default vlan 10", text)
        self.assertNotIn("---- More ----", text)

    def test_paging_is_handled(self):
        dev = VirtualDevice("edge-sw2", CONFIG, paging=12)
        dev.start()
        try:
            with TelnetDriver("127.0.0.1", dev.port, "admin", "admin") as driver:
                text = driver.fetch_config()
            self.assertIn("description to-edge", text)
            self.assertNotIn("---- More ----", text)
        finally:
            dev.stop()

    def test_wrong_password_raises(self):
        with self.assertRaises(DriverError):
            with TelnetDriver("127.0.0.1", self.dev.port, "admin", "badpass") as driver:
                driver.fetch_config()

    def test_run_display_version(self):
        with TelnetDriver("127.0.0.1", self.dev.port, "admin", "admin") as driver:
            out = driver.run("display version")
        self.assertIn("VRP", out)

    def test_run_unknown_command(self):
        with TelnetDriver("127.0.0.1", self.dev.port, "admin", "admin") as driver:
            out = driver.run("display nonsense")
        self.assertIn("Error", out)

    def test_config_changes_are_visible(self):
        with TelnetDriver("127.0.0.1", self.dev.port, "admin", "admin") as driver:
            before = driver.fetch_config()
        self.dev.set_config(CONFIG.replace("vlan batch 10 30", "vlan batch 10 20 30"))
        with TelnetDriver("127.0.0.1", self.dev.port, "admin", "admin") as driver:
            after = driver.fetch_config()
        self.assertNotEqual(before, after)
        self.assertIn("vlan batch 10 20 30", after)


class FileDriverTest(unittest.TestCase):
    def test_file_transport(self):
        tmp = case_dir("filedev")
        self.addCleanup(drop, tmp)
        path = tmp / "core-sw1.cfg"
        path.write_text(CONFIG, encoding="utf-8")
        device = Device("core-sw1", transport="file", file=str(path))
        self.assertIn("sysname core-sw1", fetch(device))

    def test_device_validation(self):
        with self.assertRaises(DriverError):
            Device("x", transport="ssh")
        with self.assertRaises(DriverError):
            Device("x", transport="file")

    def test_public_dict_hides_password(self):
        device = Device("core-sw1", host="10.0.0.1", port=23,
                        username="admin", password="secret", site="A01")
        public = device.public()
        self.assertNotIn("password", public)
        self.assertEqual(public["address"], "10.0.0.1:23")


if __name__ == "__main__":
    unittest.main()
