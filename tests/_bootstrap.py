"""测试环境准备：把临时目录指到仓库内，并给出不会触发沙箱 ACL 的清理方式。

Windows 沙箱里有两件事会绊人：
1) 系统临时目录 %TEMP% 不可写 → 统一重定向到仓库下 _tmp/；
2) tempfile.mkdtemp 会按 0o700 建目录，沙箱下 sqlite 打不开里面的库 →
   改成普通 mkdir（继承目录权限），用例目录名带进程号和自增号避免撞车。
"""

import os
import shutil
import tempfile
from itertools import count
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = ROOT / "_tmp"
TMP.mkdir(exist_ok=True)
tempfile.tempdir = str(TMP)

_counter = count(1)


def case_dir(name: str) -> Path:
    """在仓库内建一个用例目录（普通 mkdir，权限可继承）。"""
    d = TMP / f"{name}-{os.getpid()}-{next(_counter)}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def drop(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
