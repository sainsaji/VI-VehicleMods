"""Read the PS5 game executable (game/eboot.bin, the decrypted ELF) for static analysis.

  from eboot import Eboot
  e = Eboot()                      # game/eboot.bin
  e.u64(va), e.read(va, n)         # bytes at a virtual address
  e.rel                            # {slot VA: target VA} of the R_X86_64_RELATIVE relocations
  e.users(target)                  # slot VAs whose relocation points at target
  e.dis(va, n=40)                  # capstone disassembly as text lines
  e.callers(va)                    # VAs of direct call/jmp rel32 to va (scans .text; slow the first time)

Needs numpy and capstone (pip install capstone). Used for the Part 2 research in docs/findings.md.
"""
import struct
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


class Eboot:
    def __init__(self, path=ROOT / "game" / "eboot.bin"):
        self.path = Path(path)
        self.data = self.path.read_bytes()
        d = self.data
        phoff, = struct.unpack_from("<Q", d, 0x20)
        phentsize, phnum = struct.unpack_from("<HH", d, 0x36)
        self.segs = []  # (vaddr, filesz, memsz, offset, flags, type)
        for i in range(phnum):
            p_type, p_flags, p_off, p_vaddr, _, p_filesz, p_memsz, _ = struct.unpack_from("<IIQQQQQQ", d, phoff + i * phentsize)
            self.segs.append((p_vaddr, p_filesz, p_memsz, p_off, p_flags, p_type))
        self.load = [s for s in self.segs if s[5] == 1]
        self.text = [s for s in self.load if s[4] & 1]  # executable
        self._rel = None
        self._calls = None

    def off(self, va):
        for vaddr, filesz, memsz, off, flags, t in self.load:
            if vaddr <= va < vaddr + filesz:
                return off + va - vaddr
        return None

    def is_text(self, va):
        return any(v <= va < v + m for v, f, m, o, fl, t in self.text)

    def read(self, va, n):
        o = self.off(va)
        return None if o is None else self.data[o:o + n]

    def u64(self, va):
        b = self.read(va, 8)
        return None if b is None or len(b) < 8 else struct.unpack("<Q", b)[0]

    def u32(self, va):
        b = self.read(va, 4)
        return None if b is None else struct.unpack("<I", b)[0]

    def cstr(self, va, n=200):
        b = self.read(va, n) or b""
        return b.split(b"\0", 1)[0].decode("latin-1")

    @property
    def rel(self):
        """R_X86_64_RELATIVE relocations: {slot VA: addend}, from the dynamic segment's RELA table."""
        if self._rel is None:
            d = self.data
            dyn = [s for s in self.segs if s[5] == 2]
            rela_off = rela_sz = None
            if dyn:
                v, fs, ms, o, fl, t = dyn[0]
                for i in range(0, fs, 16):
                    tag, val = struct.unpack_from("<qQ", d, o + i)
                    if tag == 7:
                        rela_off = val
                    elif tag == 8:
                        rela_sz = val
                    elif tag == 0:
                        break
            if rela_off is None or self.off(rela_off) is None:
                rela_off, rela_sz = 0xABED058, 622349 * 24  # file offset found earlier (findings 2026-12-19)
                start = rela_off
            else:
                start = self.off(rela_off)
            a = np.frombuffer(d, dtype="<u8", count=rela_sz // 8, offset=start).reshape(-1, 3)
            relative = a[(a[:, 1] & 0xFFFFFFFF) == 8]
            self._rel = dict(zip(relative[:, 0].tolist(), relative[:, 2].tolist()))
            self.rel_arrays = (relative[:, 0].copy(), relative[:, 2].copy())
        return self._rel

    def users(self, target):
        self.rel
        slots, adds = self.rel_arrays
        return sorted(slots[adds == target].tolist())

    def dis(self, va, n=40, stop_ret=True):
        import capstone
        md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        out = []
        code = self.read(va, n * 15) or b""
        for ins in md.disasm(code, va):
            out.append(f"{ins.address:#x}: {ins.mnemonic} {ins.op_str}")
            if len(out) >= n or (stop_ret and ins.mnemonic in ("ret", "jmp") and len(out) > 1 and ins.mnemonic == "ret"):
                break
        return out

    def callers(self, target):
        """Direct E8/E9 rel32 calls and jumps to target, over the executable segments (numpy)."""
        out = []
        for v, fs, ms, o, fl, t in self.text:
            seg = np.frombuffer(self.data, dtype=np.uint8, count=fs, offset=o)
            for opc in (0xE8, 0xE9):
                idx = np.nonzero(seg[:-5] == opc)[0]
                rel = seg[idx + 1].astype(np.int64) | (seg[idx + 2].astype(np.int64) << 8) | \
                    (seg[idx + 3].astype(np.int64) << 16) | (seg[idx + 4].astype(np.int64) << 24)
                rel = np.where(rel >= 1 << 31, rel - (1 << 32), rel)
                dst = v + idx + 5 + rel
                out += (v + idx[dst == target]).tolist()
        return sorted(out)

    def rip_refs(self, target, window=None):
        """Instructions with a RIP-relative disp32 that lands on target (lea/mov), found by trying each
        byte offset as the end of a disp32 field; returns candidate instruction-end VAs."""
        out = []
        for v, fs, ms, o, fl, t in self.text:
            seg = np.frombuffer(self.data, dtype=np.uint8, count=fs, offset=o)
            d32 = seg[:-4].astype(np.int64) | (seg[1:-3].astype(np.int64) << 8) | \
                (seg[2:-2].astype(np.int64) << 16) | (seg[3:-1].astype(np.int64) << 24)
            d32 = np.where(d32 >= 1 << 31, d32 - (1 << 32), d32)
            # disp32 at i, instruction ends at i+4 (no immediate after it)
            hit = np.nonzero(v + np.arange(len(d32)) + 4 + d32 == target)[0]
            out += (v + hit).tolist()
        return out
