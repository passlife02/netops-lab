"""快照存储：SQLite。为什么不用文件目录堆日期？

因为要回答三个问题：这台设备上次是什么样（基线）、谁在什么时候改了（历史）、
两次之间到底差在哪（对比）。有主键和时间序列，才不用靠文件名猜。
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshot (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    device  TEXT    NOT NULL,
    ts      TEXT    NOT NULL,
    sha     TEXT    NOT NULL,
    content TEXT    NOT NULL,
    note    TEXT    DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_snapshot_device ON snapshot(device, id);

CREATE TABLE IF NOT EXISTS baseline (
    device      TEXT PRIMARY KEY,
    snapshot_id INTEGER NOT NULL
);
"""


@dataclass
class Snapshot:
    id: int
    device: str
    ts: str
    sha: str
    content: str
    note: str = ""

    @property
    def lines(self) -> int:
        return self.content.count("\n")


def sha_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---- 写 --------------------------------------------------------
    def save(self, device: str, content: str, note: str = "", ts: str | None = None) -> Snapshot:
        ts = ts or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur = self.conn.execute(
            "INSERT INTO snapshot(device, ts, sha, content, note) VALUES (?,?,?,?,?)",
            (device, ts, sha_of(content), content, note),
        )
        self.conn.commit()
        return Snapshot(cur.lastrowid, device, ts, sha_of(content), content, note)

    def set_baseline(self, device: str, snapshot_id: int) -> None:
        self.conn.execute(
            "INSERT INTO baseline(device, snapshot_id) VALUES (?,?) "
            "ON CONFLICT(device) DO UPDATE SET snapshot_id=excluded.snapshot_id",
            (device, snapshot_id),
        )
        self.conn.commit()

    # ---- 读 --------------------------------------------------------
    @staticmethod
    def _row(r: sqlite3.Row | None) -> Snapshot | None:
        if r is None:
            return None
        return Snapshot(r["id"], r["device"], r["ts"], r["sha"], r["content"], r["note"] or "")

    def get(self, snapshot_id: int) -> Snapshot | None:
        r = self.conn.execute("SELECT * FROM snapshot WHERE id=?", (snapshot_id,)).fetchone()
        return self._row(r)

    def latest(self, device: str) -> Snapshot | None:
        r = self.conn.execute(
            "SELECT * FROM snapshot WHERE device=? ORDER BY id DESC LIMIT 1", (device,)
        ).fetchone()
        return self._row(r)

    def previous(self, device: str) -> Snapshot | None:
        r = self.conn.execute(
            "SELECT * FROM snapshot WHERE device=? ORDER BY id DESC LIMIT 1 OFFSET 1", (device,)
        ).fetchone()
        return self._row(r)

    def history(self, device: str, limit: int = 20) -> list[Snapshot]:
        rows = self.conn.execute(
            "SELECT * FROM snapshot WHERE device=? ORDER BY id DESC LIMIT ?", (device, limit)
        ).fetchall()
        return [self._row(r) for r in rows if r is not None]

    def devices(self) -> list[str]:
        rows = self.conn.execute("SELECT DISTINCT device FROM snapshot ORDER BY device").fetchall()
        return [r["device"] for r in rows]

    def baseline(self, device: str) -> Snapshot | None:
        r = self.conn.execute(
            "SELECT s.* FROM baseline b JOIN snapshot s ON s.id=b.snapshot_id WHERE b.device=?",
            (device,),
        ).fetchone()
        return self._row(r)

    def close(self) -> None:
        self.conn.close()
