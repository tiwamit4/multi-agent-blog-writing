"""Start the local FastAPI and Bun development servers in one terminal."""

import argparse
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parent


def main() -> int:
    """Run both services until interrupted or either server exits."""
    parser = argparse.ArgumentParser(description=__doc__)
    settings = dotenv_values(ROOT / ".env")
    parser.add_argument("--api-port", type=int, default=os.getenv("API_PORT", settings.get("API_PORT") or "8000"))
    parser.add_argument("--frontend-port", type=int, default=os.getenv("FRONTEND_PORT", settings.get("FRONTEND_PORT") or "5173"))
    args = parser.parse_args()
    if not all(1 <= port <= 65535 for port in (args.api_port, args.frontend_port)):
        parser.error("ports must be between 1 and 65535")
    if args.api_port == args.frontend_port:
        parser.error("the two services need different ports")
    unavailable = []
    for service, port in (("API", args.api_port), ("Frontend", args.frontend_port)):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError as error:
                unavailable.append(f"{service} port {port}: {error.strerror}")
    if unavailable:
        parser.exit(1, "\n".join(unavailable) + "\nNo services started. Stop the existing "
                    "server or select other ports with --api-port and --frontend-port.\n")
    bun = shutil.which("bun")
    if not bun:
        parser.exit(1, "Bun was not found on PATH. Install Bun and reopen the terminal.\n")

    servers = []
    try:
        api = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1",
             "--port", str(args.api_port)],
            cwd=ROOT / "backend",
        )
        servers.append(("API", api))
        frontend = subprocess.Popen(
            [bun, "--hot", "server.ts"], cwd=ROOT / "frontend",
            env={**os.environ, "HOST": "127.0.0.1", "PORT": str(args.frontend_port),
                 "API_BASE_URL": f"http://127.0.0.1:{args.api_port}", "NODE_ENV": "development"},
        )
        servers.append(("Frontend", frontend))
        while True:
            for name, server in servers:
                code = server.poll()
                if code is not None:
                    print(f"{name} exited ({code}); stopping the other service.", file=sys.stderr)
                    return code or 1
            time.sleep(0.25)
    except KeyboardInterrupt:
        return 0
    except OSError as error:
        print(f"Could not start the application: {error}", file=sys.stderr)
        return 1
    finally:
        for _, server in reversed(servers):
            if server.poll() is None:
                server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    sys.exit(main())
