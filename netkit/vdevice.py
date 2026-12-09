"""一台“虚拟交换机”：用标准库开个 telnet 口，说 VRP 的话。

存在的理由：配置备份这套东西最难验证的是“登录 → 关分页 → 抓配置”这段链路，
真机要机房、要电、要权限。用一个说同样话的假设备，链路和分页逻辑都能测，
现场换成真机只改 inventory 里的地址。
"""

from __future__ import annotations

import socketserver
import threading

PROMPT_TEMPLATE = "\r\n<{sysname}>"
MORE = "\r\n  ---- More ----"


class _State:
    def __init__(self, sysname: str, config_text: str, username: str, password: str, paging: int):
        self.sysname = sysname
        self.config_text = config_text
        self.username = username
        self.password = password
        self.paging = paging  # 每页行数，0 表示不分页
        self.lock = threading.Lock()

    def set_config(self, text: str) -> None:
        with self.lock:
            self.config_text = text


class _Handler(socketserver.BaseRequestHandler):
    def setup(self) -> None:
        self.state: _State = self.server.state  # type: ignore[attr-defined]
        self.buf = b""
        self.paged = False

    # ---- 底层读写 ---------------------------------------------------
    def _send(self, text: str) -> None:
        self.request.sendall(text.encode("utf-8"))

    def _read_line(self) -> str | None:
        while b"\n" not in self.buf:
            chunk = self.request.recv(1024)
            if not chunk:
                return None
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return line.replace(b"\r", b"").decode("utf-8", "replace").strip()

    def _read_byte(self) -> bytes:
        if self.buf:
            b, self.buf = self.buf[:1], self.buf[1:]
            return b
        return self.request.recv(1)

    # ---- 会话 -------------------------------------------------------
    def handle(self) -> None:
        st = self.state
        self._send("\r\nUsername:")
        user = self._read_line()
        if user is None:
            return
        self._send("\r\nPassword:")
        pwd = self._read_line()
        if pwd is None:
            return
        if user != st.username or pwd != st.password:
            self._send("\r\nError: Local authentication is rejected.\r\n")
            return
        self._send(PROMPT_TEMPLATE.format(sysname=st.sysname))

        while True:
            cmd = self._read_line()
            if cmd is None:
                return
            cmd = cmd.strip()
            if not cmd:
                self._send(PROMPT_TEMPLATE.format(sysname=st.sysname))
                continue
            if cmd in ("quit", "exit"):
                self._send("\r\n")
                return
            if cmd.startswith("screen-length"):
                self._send("\r\n  Info: The configuration takes effect on the current user terminal interface.")
            elif cmd.startswith("display current-configuration"):
                with st.lock:
                    config = st.config_text
                self._send_config(config)
            elif cmd.startswith("display version"):
                self._send(f"\r\nHuawei Versatile Routing Platform Software\r\nVRP (R) software, Version 5.170 ({st.sysname})")
            elif cmd.startswith("display clock"):
                self._send("\r\n2026-12-09 19:30:00+08:00")
            else:
                self._send(f'\r\n  Error: Unrecognized command found at "^" position.')
            self._send(PROMPT_TEMPLATE.format(sysname=st.sysname))

    def _send_config(self, config: str) -> None:
        st = self.state
        lines = config.rstrip("\n").splitlines()
        if not st.paging or len(lines) <= st.paging:
            self._send("\r\n" + "\r\n".join(lines))
            return
        page = st.paging
        idx = 0
        while idx < len(lines):
            chunk = lines[idx: idx + page]
            self._send("\r\n" + "\r\n".join(chunk))
            idx += page
            if idx < len(lines):
                self._send(MORE)
                key = self._read_byte()
                if key in (b"q", b"Q"):
                    return


class VirtualDevice:
    """启动 / 停止的封装，端口传 0 自动分配。"""

    def __init__(self, sysname: str, config_text: str, username: str = "admin",
                 password: str = "admin", port: int = 0, paging: int = 0):
        self.state = _State(sysname, config_text, username, password, paging)
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", port), _Handler)
        self.server.daemon_threads = True
        self.server.state = self.state  # type: ignore[attr-defined]
        self.thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return self.server.server_address[1]

    @property
    def sysname(self) -> str:
        return self.state.sysname

    def set_config(self, text: str) -> None:
        self.state.set_config(text)

    def start(self) -> "VirtualDevice":
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def __enter__(self) -> "VirtualDevice":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()
