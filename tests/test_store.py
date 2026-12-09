"""快照存储的单元测试。"""

import unittest

import _bootstrap
from _bootstrap import case_dir, drop
from netkit.store import Store, sha_of

CFG_A = "sysname core-sw1\nvlan batch 10\n"
CFG_B = "sysname core-sw1\nvlan batch 10 20\n"


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = case_dir("store")
        self.db = str(self.dir / "snapshots.db")
        self.store = Store(self.db)

    def tearDown(self):
        self.store.close()
        drop(self.dir)

    def test_save_and_latest(self):
        snap = self.store.save("core-sw1", CFG_A, note="变更前")
        self.assertEqual(snap.device, "core-sw1")
        self.assertEqual(snap.note, "变更前")
        latest = self.store.latest("core-sw1")
        self.assertIsNotNone(latest)
        self.assertEqual(latest.id, snap.id)
        self.assertEqual(latest.content, CFG_A)

    def test_sha_is_content_hash(self):
        snap = self.store.save("core-sw1", CFG_A)
        self.assertEqual(snap.sha, sha_of(CFG_A))
        other = self.store.save("core-sw1", CFG_B)
        self.assertNotEqual(snap.sha, other.sha)

    def test_lines_property(self):
        snap = self.store.save("core-sw1", CFG_A)
        self.assertEqual(snap.lines, 2)

    def test_previous_returns_second_newest(self):
        first = self.store.save("core-sw1", CFG_A)
        second = self.store.save("core-sw1", CFG_B)
        self.assertEqual(self.store.latest("core-sw1").id, second.id)
        self.assertEqual(self.store.previous("core-sw1").id, first.id)

    def test_previous_none_when_single(self):
        self.store.save("core-sw1", CFG_A)
        self.assertIsNone(self.store.previous("core-sw1"))

    def test_history_newest_first(self):
        a = self.store.save("core-sw1", CFG_A)
        b = self.store.save("core-sw1", CFG_B)
        ids = [s.id for s in self.store.history("core-sw1")]
        self.assertEqual(ids, [b.id, a.id])

    def test_get_by_id(self):
        snap = self.store.save("core-sw1", CFG_A)
        self.assertEqual(self.store.get(snap.id).content, CFG_A)
        self.assertIsNone(self.store.get(9999))

    def test_devices_unique_and_sorted(self):
        self.store.save("edge-sw2", CFG_A)
        self.store.save("core-sw1", CFG_A)
        self.store.save("core-sw1", CFG_B)
        self.assertEqual(self.store.devices(), ["core-sw1", "edge-sw2"])

    def test_baseline_roundtrip(self):
        snap = self.store.save("core-sw1", CFG_A)
        self.assertIsNone(self.store.baseline("core-sw1"))
        self.store.set_baseline("core-sw1", snap.id)
        self.assertEqual(self.store.baseline("core-sw1").id, snap.id)

    def test_persists_across_reopen(self):
        self.store.save("core-sw1", CFG_A)
        self.store.close()
        again = Store(self.db)
        try:
            self.assertEqual(again.latest("core-sw1").content, CFG_A)
        finally:
            again.close()

    def test_unknown_device(self):
        self.assertIsNone(self.store.latest("nope"))
        self.assertEqual(self.store.history("nope"), [])


if __name__ == "__main__":
    unittest.main()
