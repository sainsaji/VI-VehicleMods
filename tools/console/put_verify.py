#!/usr/bin/env python3
"""Upload a file to the console over FTP, then read it back in ranges and compare.

  python tools/console/put_verify.py <local> <remote> [--ranges 6] [--check-only]

A stopped FTP upload can leave a file of the full size whose end was never written, so the size alone
proves nothing: after the upload, 1 MiB ranges are read back (the start, the end, the middle and
evenly spread ones in between) and compared byte for byte with the local file. --check-only skips the
upload (check a file already there). Exit 0 only when every range matches.
"""
import argparse
import ftplib
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ps5  # noqa: E402

PIECE = 1 << 20


def remote_size(remote):
    ftp = ps5.connect()
    try:
        ftp.voidcmd("TYPE I")
        return ftp.size(remote)
    except ftplib.all_errors:
        return None
    finally:
        ftp.close()


def offsets(size, n):
    """The start, the end and n-2 evenly spread 1 MiB ranges between them (each inside the file)."""
    last = max(0, size - PIECE)
    if n <= 1:
        return [0, last]
    return sorted({min(last, round(last * k / (n - 1)) // 4096 * 4096) for k in range(n - 1)} | {last})


def verify(local, remote, n):
    size = os.path.getsize(local)
    got = remote_size(remote)
    if got != size:
        print(f"FAIL size: console {got}, local {size}")
        return False
    ok = True
    with open(local, "rb") as f, tempfile.TemporaryDirectory() as tmp:
        for i, off in enumerate(offsets(size, n)):
            want = min(PIECE, size - off)
            out = Path(tmp, f"r{i}")
            ps5.get_range(remote, off, want, str(out), piece=PIECE)
            f.seek(off)
            same = out.read_bytes() == f.read(want)
            print(f"{'ok  ' if same else 'FAIL'} range {off:,} +{want:,}")
            ok &= same
    print("read-back: PASS" if ok else "read-back: FAIL (upload it again)")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("local")
    ap.add_argument("remote")
    ap.add_argument("--ranges", type=int, default=6)
    ap.add_argument("--check-only", action="store_true")
    a = ap.parse_args()
    if not a.check_only:
        ps5.put(a.local, a.remote)
    sys.exit(0 if verify(a.local, a.remote, a.ranges) else 1)


if __name__ == "__main__":
    main()
