#!/usr/bin/env python3
"""Start and stop the EVO recorder on the console (D:/Projects/PS5-Recorder, rec_helper on port 9788).

  python tools/console/evo_rec.py status | start | stop | toggle | ping
start uses the recorder's own settings (TOGGLE when idle); recordings go to /data/evo/recordings/rec_<date>_<time>.ts.
Protocol (src/rec_helper.c): one request line per connection, one reply line."""
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ps5  # noqa: E402

PORT = 9788


def req(line, timeout=25):
    with socket.create_connection((ps5.HOST, PORT), timeout=5) as s:
        s.settimeout(timeout)
        s.sendall(line.encode() + b"\n")
        return s.recv(4096).decode("utf-8", "replace").strip()


def main():
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "status").lower()
    if cmd in ("start", "stop"):
        idle = req("STATUS").startswith("IDLE")
        if (cmd == "start") != idle:
            print(f"already {'idle' if idle else 'recording'}: {req('STATUS')}")
            return
        print(req("TOGGLE"))
    elif cmd in ("status", "ping", "toggle"):
        print(req(cmd.upper()))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
