/* vimod lodprobe (read-only): look up car LOD names in the streaming modules' hash maps.
 * Module find (0x8BB9150): buckets u32[count] at module+0x88, count u32 at +0x90, nodes {u64 hash, u32 slot,
 * u32 next} at +0x78; key = 64-bit name hash. Prints the local slot (or none) for each name in module 3
 * (fragments .pft) and 2 (drawables). Build: sh payload/build.sh lodprobe */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <sys/types.h>
#include <sys/user.h>
#include <ps5/kernel.h>
#include <ps5/mdbg.h>
#define MODULES 0x0E555D70ul
static const uint8_t HEAD[16] = {0x48,0x8d,0x05,0x6e,0x0b,0x85,0x01,0xc3,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc};
#define HEAD_VA 0x84183A0ul
struct nm { const char *n; uint64_t h; };
static const struct nm NAMES[] = {
  {"coquette", 0xEAAF21F38026627Dull},
  {"coquette_hi", 0x62367F8C81ABAB61ull},
  {"coquette_mid", 0x8301DB4A578F18C5ull},
  {"vimod590", 0x85CE19390F6E340Aull},
  {"vimod590_hi", 0x42EABB58D2F803C2ull},
  {"vimod590_mid", 0xAE3E1FA1A27B20CBull},
  {"italirsx", 0xFC18EF4CCE88602Dull},
  {"italirsx_hi", 0x58AB37F8234FFABDull},
  {"italirsx_mid", 0x6ACD047416DDFAB2ull},
  {"tulip", 0x3D45E1E69EC09232ull},
  {"tulip_hi", 0xC414B4A1B312090Full},
};
static int pid; static uint64_t base;
static uint64_t q(uint64_t a) { uint64_t v = 0; mdbg_copyout(pid, a, &v, 8); return v; }
static uint32_t d(uint64_t a) { uint32_t v = 0; mdbg_copyout(pid, a, &v, 4); return v; }
int main(void) {
  int mib[4] = {CTL_KERN, KERN_PROC, KERN_PROC_PROC, 0}; size_t len = 0;
  sysctl(mib, 4, NULL, &len, NULL, 0); len += len / 4; char *kp = malloc(len);
  sysctl(mib, 4, kp, &len, NULL, 0); size_t step = ((struct kinfo_proc *)kp)->ki_structsize;
  for (size_t i = 0; i < len / step; i++) {
    struct kinfo_proc *p = (struct kinfo_proc *)(kp + i * step);
    if (p->ki_pid < 10) continue;
    uint32_t hd = 0; if (kernel_dynlib_handle(p->ki_pid, "eboot.bin", &hd)) continue;
    uint64_t b0 = kernel_dynlib_mapbase_addr(p->ki_pid, hd); uint8_t h0[16] = {0};
    mdbg_copyout(p->ki_pid, b0 + HEAD_VA, h0, 16);
    if (!memcmp(h0, HEAD, 16)) { pid = p->ki_pid; base = b0; }
  }
  if (!base) { printf("lodprobe: game not found\n"); return 1; }
  printf("lodprobe: pid %d base %lx\n", pid, (unsigned long)base);
  int types[] = {3, 17};
  for (int t = 0; t < 2; t++) {
    uint64_t m = q(base + MODULES + 8 * types[t]);
    uint64_t nodes = q(m + 0x78), bk = q(m + 0x88); uint32_t cnt = d(m + 0x90), mbase = d(m + 8);
    printf("module %d at %lx: buckets %u, base %u\n", types[t], (unsigned long)m, cnt, mbase);
    if (!cnt) continue;
    for (size_t i = 0; i < sizeof NAMES / sizeof NAMES[0]; i++) {
      uint32_t s = d(bk + 4 * (NAMES[i].h % cnt)); int hops = 0; long slot = -1;
      while (s != 0xFFFFFFFFu && hops++ < 1000) {
        uint64_t nd = nodes + 16ull * s;
        if (q(nd) == NAMES[i].h) { slot = d(nd + 8); break; }
        s = d(nd + 12);
      }
      if (slot < 0) printf("  %-14s %016lx none\n", NAMES[i].n, (unsigned long)NAMES[i].h);
      else {
        uint32_t idx = (uint32_t)(slot & 0x3FFFFF) + mbase; uint64_t bits = q(base + 0x0E758078ul);
        uint8_t by = 0; mdbg_copyout(pid, bits + (idx >> 3), &by, 1);
        uint64_t info = q(base + 0x0E758080ul); uint8_t inf[16] = {0};
        if (info) mdbg_copyout(pid, info + 16ull * idx, inf, 16);
        printf("  %-14s %016lx slot %ld (stream index %u) bit %d  rec@E758080:", NAMES[i].n,
               (unsigned long)NAMES[i].h, slot & 0x3FFFFF, idx, (by >> (idx & 7)) & 1);
        for (int k = 0; k < 16; k++) printf(" %02x", inf[k]);
        printf("\n");
      }
    }
  }
  for (int t = 0; t < 26; t++) {
    uint64_t m = q(base + MODULES + 8 * t); if (!m) continue;
    uint32_t tag = d(m + 0xc) & 0x3f, cnt = d(m + 0x90);
    printf("type %2d module %lx tag %u base %u buckets %u\n", t, (unsigned long)m, tag, d(m + 8), cnt);
    if (tag != 17 && tag != 5) continue;
    /* reverse: which hashes own the Coquette's / Italirsx's slots in this module */
    uint64_t nodes = q(m + 0x78), bk = q(m + 0x88);
    uint32_t want[] = {16952, 16960, 42226, 41571};
    for (uint32_t b = 0; b < cnt && cnt < 200000; b++) {
      uint32_t s2 = d(bk + 4 * b); int hops = 0;
      while (s2 != 0xFFFFFFFFu && hops++ < 64) {
        uint64_t nd = nodes + 16ull * s2; uint32_t sl = d(nd + 8) & 0x3FFFFF;
        for (int w = 0; w < 4; w++) if (sl == want[w]) printf("  tag %u slot %u <- hash %016lx\n", tag, sl, (unsigned long)q(nd));
        s2 = d(nd + 12);
      }
    }
  }
  {
    uint64_t ht = q(base + 0x0E7C3600ul), reg = q(base + 0x0E758088ul);
    uint32_t idxs[] = {725755 + 16914, 725755 + 16924, 725755 + 16952};
    for (int k = 0; k < 3; k++) {
      uint32_t h = d(ht + 4ull * idxs[k]); uint32_t cid = h >> 16;
      uint64_t c = q(q(reg + (cid < 1000 ? 0x10 : 0x20)) + 8ull * (cid < 1000 ? cid : cid - 1000));
      printf("stream %u handle %08x collection %u obj %lx vt +%lx\n", idxs[k], h, cid, (unsigned long)c,
             (unsigned long)(q(c) - base));
      for (int o = 0; o < 0x200; o += 8) {
        uint64_t v = q(c + o); char str[96] = {0};
        if (v > 0x1000000000ul && v < 0x2000000000ul) { mdbg_copyout(pid, v, str, 95);
          int ok = 1; for (int z = 0; z < 6; z++) if (str[z] < 0x20 || str[z] > 0x7e) ok = 0;
          if (ok) printf("  +%03x -> \"%s\"\n", o, str); }
        else { memcpy(str, &v, 8); int ok = 1; for (int z = 0; z < 6; z++) if (str[z] < 0x20 || str[z] > 0x7e) ok = 0;
          if (ok) printf("  +%03x inline \"%.40s\"\n", o, (char *)(uintptr_t)0 + 0 == 0 ? str : str); }
      }
      uint64_t inner = q(c + 0x58);
      if (inner) { printf("  inner +0x58 %lx\n", (unsigned long)inner);
        for (int o = 0; o < 0x300; o += 8) { uint64_t v = q(inner + o); char str[96] = {0};
          if (v > 0x1000000000ul && v < 0x2000000000ul) { mdbg_copyout(pid, v, str, 95);
            int ok = 1; for (int z = 0; z < 6; z++) if (str[z] < 0x20 || str[z] > 0x7e) ok = 0;
            if (ok) printf("    +%03x -> \"%s\"\n", o, str); } } }
    }
  }
  return 0;
}
