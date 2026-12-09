"""采集驱动：从真设备或文件里取回“当前配置”。

Telnet 是标准库能直接说的一种语言，而且华为 VRP 在实验室/教学网里普遍开着 telnet；
SSH 需要第三方库，所以只留接口、不硬塞进来（README 里写明扩展方式）。
"""

from __future__ import annotations

import re
import socket
import time
from dataclasses import dataclass

# telnet 协议控制字节
IAC = 255
DONT = 254
DO = 253
WONT = 252
WILL = 251
SB = 250


class DriverError(RuntimeError):
    """采集失败：连不上、登录失败、命令被拒、超时。"""


@dataclass
class Device:
    name: str
    host: str = "127.0.0.1"
    port: int = 23
    transport: str = "telnet"     # telnet | file
    username: str = ""
    password: str = ""
    site: str = ""
    file: str = ""

    def __post_init__(self) -> None:
        self.transport = (self.transport or "telnet").lower()
        if self.transport not in ("telnet", "file"):
            raise DriverError(f"不支持的采集方式: {self.transport}（只支持 telnet / file）")
        if self.transport == "file" and not self.file:
            raise DriverError(f"设备 {self.name} 用 file 采集，但没有给 file 路径")

    def public(self) -> dict:
        """脱敏后的信息，进报告用。"""
        return {
            "name": self.name,
            "site": self.site,
            "transport": self.transport,
            "address": self.file if self.transport == "file" else f"{self.host}:{self.port}",
        }


class TelnetDriver:
    """最小可用的 telnet 客户端：登录、关分页、抓配置、翻页。"""

    def __init__(self, host: str, port: int = 23, username: str = "", password: str = "",
                 timeout: float = 6.0):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.timeout = timeout
        self.sock: socket.socket | None = None
        self._buf = b""

    # ---- 连接 -------------------------------------------------------
    def connect(self) -> None:
        if self.sock is not None:      # 重复连接：先关掉旧的，别漏句柄
            self.close()
        try:
            self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except OSError as exc:
            raise DriverError(f"连不上 {self.host}:{self.port}：{exc}") from exc
        self.sock.settimeout(self.timeout)

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            finally:
                self.sock = None

    # ---- 上下文管理：with TelnetDriver(...) as d: d.fetch_config() -----
    def __enter__(self) -> "TelnetDriver":
        try:
            if self.sock is None:
                self.connect()
            self.login()
        except Exception:
            self.close()          # 登录失败也要把 socket 关掉，别漏句柄
            raise
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.close()
        return False

    # ---- 收发 -------------------------------------------------------
    def _filter_telnet(self, data: bytes) -> bytes:
        """剥掉 IAC 协商，顺手把不该接受的选项拒掉。"""
        out = bytearray()
        i = 0
        while i < len(data):
            b = data[i]
            if b != IAC:
                out.append(b)
                i += 1
                continue
            if i + 1 >= len(data):
                break
            cmd = data[i + 1]
            if cmd == IAC:            # 转义成真正的 0xFF
                out.append(IAC)
                i += 2
            elif cmd in (WILL, WONT, DO, DONT):
                if i + 2 >= len(data):
                    break
                opt = data[i + 2]
                if cmd == WILL and self.sock is not None:
                    self.sock.sendall(bytes([IAC, DONT, opt]))
                elif cmd == DO and self.sock is not None:
                    self.sock.sendall(bytes([IAC, WONT, opt]))
                i += 3
            elif cmd == SB:           # 子协商：跳到 IAC SE
                j = data.find(bytes([IAC, 240]), i)
                i = (j + 2) if j != -1 else len(data)
            else:
                i += 2
        return bytes(out)

    def _read_until(self, patterns: list[bytes], deadline: float) -> bytes:
        """读到任意一个 pattern 出现（pattern 消耗掉，不留在缓冲区里）。"""
        while True:
            for pat in patterns:
                idx = self._buf.find(pat)
                if idx != -1:
                    end = idx + len(pat)
                    out, self._buf = self._buf[:end], self._buf[end:]
                    return out
            remain = deadline - time.time()
            if remain <= 0:
                raise DriverError(f"等 {[p.decode('utf-8', 'replace') for p in patterns]} 超时")
            if self.sock is None:
                raise DriverError("连接已关闭")
            self.sock.settimeout(min(1.0, remain))
            try:
                chunk = self.sock.recv(4096)
            except socket.timeout:
                continue
            if not chunk:
                raise DriverError("设备断开了连接")
            self._buf += self._filter_telnet(chunk)

    def _sendline(self, text: str) -> None:
        if self.sock is None:
            raise DriverError("连接已关闭")
        self.sock.sendall(text.encode("utf-8") + b"\r\n")

    def _prompt_patterns(self) -> list[bytes]:
        return [re.escape(x) for x in (b"<", b"[")] and [b">", b"]"]

    # ---- 会话 -------------------------------------------------------
    def login(self) -> None:
        deadline = time.time() + self.timeout
        self._read_until([b"Username:", b"Login:"], deadline)
        self._sendline(self.username)
        self._read_until([b"Password:"], deadline)
        self._sendline(self.password)
        try:
            self._read_until([b">", b"]"], deadline)
        except DriverError as exc:
            raise DriverError("登录失败（账号、密码或权限不对）") from exc

    def run(self, command: str, timeout: float | None = None) -> str:
        """执行一条命令并把回显抓完（自动翻页）。"""
        deadline = time.time() + (timeout or self.timeout)
        self._sendline(command)
        chunks: list[str] = []
        while True:
            data = self._read_until([b">", b"]", b"---- More ----"], deadline)
            text = data.decode("utf-8", "replace")
            if "---- More ----" in text:
                chunks.append(text.split("---- More ----")[0])
                if self.sock is None:
                    raise DriverError("连接已关闭")
                self.sock.sendall(b" ")
                deadline = time.time() + (timeout or self.timeout)
                continue
            chunks.append(text)
            break
        out = "".join(chunks)
        # 去掉首尾的回显行与提示符
        lines = out.splitlines()
        cleaned = [ln for ln in lines if not ln.strip().startswith(command.split()[0])]
        body = "\n".join(cleaned).strip("\r\n")
        return body.strip()

    def fetch_config(self) -> str:
        self.connect()
        try:
            self.login()
            # 先关分页：不关的话回显里会夹 ---- More ----，配置就脏了
            try:
                self.run("screen-length 0 temporary", timeout=3.0)
            except DriverError:
                pass
            return self.run("display current-configuration", timeout=self.timeout * 2)
        finally:
            self.close()


def fetch(device: Device, timeout: float = 6.0) -> str:
    """按 inventory 里的 transport 取配置。"""
    if device.transport == "file":
        from pathlib import Path

        path = Path(device.file)
        if not path.exists():
            raise DriverError(f"配置文件不存在: {path}")
        return path.read_text(encoding="utf-8")
    driver = TelnetDriver(device.host, device.port, device.username, device.password, timeout)
    try:
        return driver.fetch_config()
    finally:
        driver.close()          # 采集失败也要关 socket，否则长跑进程会漏句柄
