"""Runs the one app process on several addresses at once (GMS_BIND, comma-separated host:port), so the local port and
the tailnet address share one set of followers and one in-memory tree cache (two processes on one data directory
would overwrite each other's trees).

    GMS_BIND=127.0.0.1:8790,127.0.0.1:18447 python -m gms.run
"""

import os
import socket

import uvicorn


def main() -> None:
    socks = []
    for item in os.environ.get("GMS_BIND", "127.0.0.1:8790").split(","):
        host, port = item.strip().rsplit(":", 1)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, int(port)))
        socks.append(s)
    config = uvicorn.Config("gms.app:app", log_level="info")
    uvicorn.Server(config).run(sockets=socks)


if __name__ == "__main__":
    main()
