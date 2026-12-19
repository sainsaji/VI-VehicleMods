#!/usr/bin/env python3
"""Add text labels to GTA VI's `global` text table (from data/lang/<language>_final.rpf), keeping its size.

Layout (measured on american_final, 2026-12-19):
- +0x60: hash table, 4,096 groups of 272 bytes: 16 control bytes (key & 0x7F, 0x80 = empty) then 16 records of 16
  bytes {u32 joaat key, u32 0, u8 1, u32 string number at +11 (unaligned), u8 0}. Group = (key >> 7) & 4095,
  linear probing to the next group.
- +0x110060: string pages, NUL-terminated UTF-8: page code 4 at +0x110060, 5 at +0x210060, 6 at +0x3A0460 (its length
  is the u32 at +0x3AD874).
- +0x310060: one 16-byte entry per string number: {u64 0, u64 (offset << 20) | page code}.
The string-number table is full, so a new string takes the number of a duplicate: a record whose text another
record also has is pointed at the other copy (its text stays the same), and its number is reused for the new
text, written in the free bytes after page 6.

  python tools/research/add_text_labels.py <global in> <global out> KEY=Text [KEY=Text ...]
KEY is a label name (hashed with joaat) or 0x-hex.
"""
import struct
import sys

T0, GROUPS, GSIZE = 0x60, 4096, 272
PAGES = {4: 0x110060, 5: 0x210060, 6: 0x3A0460}
OFFS = 0x310060
PAGE6_LEN = 0x3AD874
HEADER = 0x3AD820  # the first structure after page 6


def joaat(s):
    h = 0
    for c in s.lower().encode():
        h = (h + c) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


def main():
    src, dst, pairs = sys.argv[1], sys.argv[2], sys.argv[3:]
    b = bytearray(open(src, "rb").read())
    if struct.unpack_from("<Q", b, 0x3AD878)[0] != 0x503A0460 or struct.unpack_from("<I", b, PAGE6_LEN)[0] > 0x10000:
        sys.exit("not the measured global text table layout")

    def num_of(slot):
        return struct.unpack_from("<I", b, slot + 11)[0]

    def text(n):
        v = struct.unpack_from("<Q", b, OFFS + 16 * n + 8)[0]
        o = PAGES[v & 0xFFFFF] + (v >> 20)
        return bytes(b[o:b.index(b"\0", o)])

    slots = {}  # key -> record address
    for g in range(GROUPS):
        base = T0 + GSIZE * g
        for i in range(16):
            if b[base + i] != 0x80:
                slots[struct.unpack_from("<I", b, base + 16 + 16 * i)[0]] = base + 16 + 16 * i
    users = {}
    for k, s in slots.items():
        users.setdefault(num_of(s), []).append(k)
    by_text = {}
    for n in sorted(users):
        by_text.setdefault(text(n), []).append(n)
    # numbers that can be freed: a text held under two numbers, each number used by records
    spare = [ns[1] for t, ns in by_text.items() if len(ns) > 1 and len(t) > 0]
    page6_end = PAGES[6] + struct.unpack_from("<I", b, PAGE6_LEN)[0]
    free = HEADER - page6_end
    need = sum(len(p.split("=", 1)[1].encode()) + 1 for p in pairs)
    if need > free:
        sys.exit(f"{need} bytes of text, {free} free after the last page")
    at = page6_end
    for p in pairs:
        name, val = p.split("=", 1)
        key = int(name, 16) if name.startswith("0x") else joaat(name)
        if key in slots:
            sys.exit(f"{name} ({key:#010x}) is already a label")
        n = spare.pop(0)
        keep = by_text[text(n)][0]
        for k in users[n]:  # move that number's records to the other copy of the same text
            struct.pack_into("<I", b, slots[k] + 11, keep)
        # the new text in the free bytes of page 6, its number pointed at it
        data = val.encode() + b"\0"
        b[at:at + len(data)] = data
        struct.pack_into("<Q", b, OFFS + 16 * n + 8, ((at - PAGES[6]) << 20) | 6)
        at += len(data)
        # a record for the key in the first group of its probe run with a free slot
        g = (key >> 7) & (GROUPS - 1)
        while True:
            base = T0 + GSIZE * g
            if 0x80 in b[base:base + 16]:
                i = b[base:base + 16].index(0x80)
                break
            g = (g + 1) & (GROUPS - 1)
        b[base + i] = key & 0x7F
        rec = base + 16 + 16 * i
        b[rec:rec + 16] = struct.pack("<II", key, 0) + bytes([1, 0, 0]) + struct.pack("<I", n) + bytes(1)
        print(f"{name} {key:#010x} -> string {n} {val!r} (record {rec:#x}; its old records now use {keep}, "
              f"same text {text(keep)!r})")
    struct.pack_into("<I", b, PAGE6_LEN, at - PAGES[6])
    open(dst, "wb").write(b)


if __name__ == "__main__":
    main()
