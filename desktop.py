#!/usr/bin/env python3
"""NetDiag 桌面版入口。

创建一个原生应用窗口（不是浏览器），界面直接运行在窗口内，
通过 pywebview 的 js_api 调用 server.py 中的扫描逻辑。
不启动 HTTP 服务、不占用端口、不打开系统浏览器。
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import webview

# PyInstaller 打包后资源在 sys._MEIPASS，源码运行时在脚本所在目录
if getattr(sys, "frozen", False):
    BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
else:
    BASE_DIR = Path(__file__).resolve().parent

sys.path.insert(0, str(BASE_DIR))
import server  # noqa: E402  复用后端的扫描与指纹逻辑


class Api:
    """暴露给前端 JavaScript 的原生接口。"""

    @staticmethod
    def _error(exc: Exception) -> dict:
        return {"error": str(exc)}

    def scanIp(self, payload: dict) -> dict:
        try:
            return server.scan_ip(
                str(payload.get("target", "")),
                float(payload.get("timeout", 1.0)),
                int(payload.get("workers", 64)),
                bool(payload.get("fingerprint", True)),
            )
        except Exception as exc:  # noqa: BLE001
            return self._error(exc)

    def scanPorts(self, payload: dict) -> dict:
        try:
            return server.scan_ports(
                str(payload.get("target", "")),
                str(payload.get("ports", "common")),
                float(payload.get("timeout", 0.5)),
                int(payload.get("workers", 128)),
                bool(payload.get("banner", False)),
            )
        except Exception as exc:  # noqa: BLE001
            return self._error(exc)

    def trace(self, payload: dict) -> dict:
        try:
            return server.trace_route(
                str(payload.get("target", "")),
                int(payload.get("max_hops", 30)),
                float(payload.get("timeout", 1.0)),
            )
        except Exception as exc:  # noqa: BLE001
            return self._error(exc)


def load_html() -> str:
    path = BASE_DIR / "index.html"
    return path.read_text(encoding="utf-8")


def main() -> None:
    api = Api()
    window = webview.create_window(
        title="NetDiag 网络诊断工具",
        html=load_html(),
        js_api=api,
        width=1120,
        height=880,
        min_size=(900, 620),
        background_color="#f4f6fb",
        text_select=True,
    )

    # 测试模式：验证窗口与桥接接口可用后自动关闭（用于无人值守环境自检）
    if os.environ.get("NETDIAG_SELFTEST") == "1":
        def selftest():
            import time
            import json
            time.sleep(6)
            results = {
                "scanIp": api.scanIp({"target": "127.0.0.1", "timeout": 1, "workers": 32, "fingerprint": False}),
                "scanPorts": api.scanPorts({"target": "127.0.0.1", "ports": "1,80,443", "timeout": 0.2, "workers": 128, "banner": False}),
                "trace": api.trace({"target": "127.0.0.1", "max_hops": 2, "timeout": 1}),
            }
            # 无控制台模式下 stdout 不可见，把自检结果写入文件
            report = {
                "scanIp_alive": results["scanIp"].get("alive_count"),
                "scanPorts_scanned": results["scanPorts"].get("scanned_ports"),
                "trace_tool": results["trace"].get("tool"),
            }
            try:
                # 写到 exe 所在目录（打包后 BASE_DIR 是临时解压目录）
                result_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else BASE_DIR
                (result_dir / "selftest_result.json").write_text(
                    json.dumps(report, ensure_ascii=False), encoding="utf-8"
                )
            except OSError:
                pass
            window.destroy()
        threading.Thread(target=selftest, daemon=True).start()

    # 强制使用 Edge Chromium 内核，避免回退到已废弃的 MSHTML（IE）导致界面异常
    webview.start(gui="edgechromium", debug=os.environ.get("NETDIAG_DEBUG") == "1")


if __name__ == "__main__":
    main()
