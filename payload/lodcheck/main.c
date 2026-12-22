/* Read-only check: compare module 3 (.pft) and module 17 (.pbft) streaming handles, flags, and
 * archetype +0x420 for coquette vs vimod590. Build: sh payload/build.sh lodcheck */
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
#define HT      0x0E7C3600ul
#define REG     0x0E758088ul
#define HEAD_VA 0x84183A0ul
static const uint8_t HEAD[16] = {0x48,0x8d,0x05,0x6e,0x0b,0x85,0x01,0xc3,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc};

struct nm { const char *n; uint64_t h; };
static const struct nm NAMES[] = {
  {"coquette",     0xEAAF21F38026627Dull},
  {"coquette_hi",  0x62367F8C81ABAB61ull},
  {"coquette_mid", 0x8301DB4A578F18C5ull},
  {"vimod590",     0x85CE19390F6E340Aull},
  {"vimod590_hi",  0x42EABB58D2F803C2ull},
  {"vimod590_mid", 0xAE3E1FA1A27B20CBull},
};

static int pid; static uint64_t base;
static uint64_t q(uint64_t a) { uint64_t v = 0; mdbg_copyout(pid, a, &v, 8); return v; }
static uint32_t d(uint64_t a) { uint32_t v = 0; mdbg_copyout(pid, a, &v, 4); return v; }

static long find_slot(uint64_t m, uint64_t h) {
  uint64_t nodes = q(m + 0x78), bk = q(m + 0x88); uint32_t cnt = d(m + 0x90);
  if (!cnt) return -1;
  uint32_t s = d(bk + 4 * (h % cnt)); int hops = 0;
  while (s != 0xFFFFFFFFu && hops++ < 1000) {
    uint64_t nd = nodes + 16ull * s;
    if (q(nd) == h) return d(nd + 8) & 0x3FFFFF;
    s = d(nd + 12);
  }
  return -1;
}

static void dump_collection(uint32_t h) {
  if (!h || h == 0xFFFFFFFFu) { printf("no handle\n"); return; }
  uint64_t reg = q(base + REG);
  uint32_t cid = h >> 16;
  uint64_t arr = q(reg + (cid < 1000 ? 0x10 : 0x20));
  uint64_t c = q(arr + 8ull * (cid < 1000 ? cid : cid - 1000));
  printf("cid=%u off=%u obj=%lx ", cid, h & 0xFFFF, (unsigned long)c);
  if (!c) { printf("\n"); return; }
  uint64_t inner = q(c + 0x58);
  for (int pass = 0; pass < 2; pass++) {
    uint64_t p = pass ? inner : c;
    if (!p) continue;
    for (int o = 0; o < 0x280; o += 8) {
      uint64_t v = q(p + o);
      if (v > 0x1000000000ul && v < 0x2000000000ul) {
        char s[96] = {0}; mdbg_copyout(pid, v, s, 95);
        int ok = 1; for (int z = 0; z < 6; z++) if (s[z] < 0x20 || s[z] > 0x7e) ok = 0;
        if (ok && (strstr(s, ".rpf") || strstr(s, "platform:") || strstr(s, "bvhpack:"))) {
          printf("[%s+%x:\"%s\"] ", pass ? "in" : "c", o, s);
          break;
        }
      }
    }
  }
  printf("\n");
}

static void dump_str_info(uint32_t t, uint32_t slot) {
  uint64_t m = q(base + MODULES + 8 * t);
  uint32_t mbase = d(m + 8);
  uint32_t idx = mbase + slot;
  uint64_t ht = q(base + HT);
  uint32_t h = d(ht + 4ull * idx);
  /* check module's own pool/entry table if any */
  uint64_t pool = q(m + 0x48);
  uint32_t esz = d(m + 0x50);
  printf("    idx=%u h=%08x pool=%lx esz=%u ", idx, h, (unsigned long)pool, esz);
  dump_collection(h);
}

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
  if (!base) { printf("lodcheck: game not found\n"); return 1; }
  printf("lodcheck: pid %d base %lx\n", pid, (unsigned long)base);
  int types[] = {3, 17};
  for (int ti = 0; ti < 2; ti++) {
    int t = types[ti];
    uint64_t m = q(base + MODULES + 8 * t);
    printf("=== module %d (base %u) ===\n", t, d(m + 8));
    for (int i = 0; i < 6; i++) {
      long sl = find_slot(m, NAMES[i].h);
      printf("  %-14s slot=%ld\n", NAMES[i].n, sl);
      if (sl >= 0) dump_str_info(t, (uint32_t)sl);
    }
  }
  /* Dump vimod590 +0x420 pointer and tulip +0x420 pointer from archetype map */
  #define MAP 0x0E561800ul
  uint32_t buckets = d(base + MAP + 4);
  uint64_t arr = q(base + 0xE758058ul); uint32_t stride = d(base + 0xE758060ul);
  for (int i = 0; i < 2; i++) {
    uint64_t h = (i == 0) ? 0xEAAF21F38026627Dull : 0x85CE19390F6E340Aull;
    const char *nm = (i == 0) ? "coquette" : "vimod590";
    uint64_t b = base + MAP + 8 + (h % buckets) * 0x58;
    uint32_t n = d(b + 4); uint64_t keys = q(b + 8), vals = q(b + 0x18), dyn = q(b + 0x48); uint16_t dn = 0;
    mdbg_copyout(pid, b + 0x50, &dn, 2);
    long val = -1;
    for (uint32_t k = 0; k < n && k < 8192; k++) if (q(keys + 8 * k) == h) val = d(vals + 4 * k);
    for (uint32_t k = 0; k < dn && k < 8192; k++) if (q(dyn + 16 * k) == h) val = (uint32_t)q(dyn + 16 * k + 8);
    if (val < 0) continue;
    uint64_t a = q(arr + (uint64_t)((uint32_t)val & 0x3FFFFF) * stride);
    uint64_t p420 = q(a + 0x420);
    printf("=== %s arch=%lx +0x420=%lx ===\n", nm, (unsigned long)a, (unsigned long)p420);
    if (p420) {
      for (int o = 0; o < 0x80; o += 16) {
        uint8_t buf[16] = {0}; mdbg_copyout(pid, p420 + o, buf, 16);
        printf("  +%02x:", o);
        for (int z = 0; z < 16; z++) printf(" %02x", buf[z]);
        printf("\n");
      }
    }
  }
  return 0;
}
