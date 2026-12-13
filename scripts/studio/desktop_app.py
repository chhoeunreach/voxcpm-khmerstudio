"""
Desktop Application Launcher for Khmer Video Studio using pywebview.
Starts the FastAPI server in a background thread and opens a native Windows window.
"""

from __future__ import annotations

import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn
import webview

STUDIO_DIR = Path(__file__).resolve().parent
if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def _start_server(host: str, port: int) -> None:
    import server

    server.NVENC = server.render.has_encoder("h264_nvenc")
    server.FONT_INFO = server.load_fonts()
    uvicorn.run(server.app, host=host, port=port, log_level="warning")


def main() -> None:
    host = "127.0.0.1"
    port = 7870

    if not _is_port_open(host, port):
        t = threading.Thread(target=_start_server, args=(host, port), daemon=True)
        t.start()
        for _ in range(40):
            if _is_port_open(host, port):
                break
            time.sleep(0.25)

    webview.create_window(
        "Khmer Video Studio",
        f"http://{host}:{port}",
        width=1366,
        height=820,
        maximized=True,
    )
    webview.start()


if __name__ == "__main__":
    main()
