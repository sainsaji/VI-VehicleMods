/* vimod archfix (WRITES one u32): give vimod590's archetype the Coquette's .pbft reference at +0x78
 * (vimod590 has none: 0x3FFFFF). Based on archprobe: dump vehicle archetype objects to compare a working car with a new one.
 * Name -> archetype map (eboot +0x0E561800, fixed sorted keys/values per bucket, dynamic {key,value}) -> value;
 * model index = value & 0x3FFFFF; archetype = *(u64*)(*(u64*)(+0xE758058) + index * *(u32*)(+0xE758060)),
 * valid bit in the bitset at *(u64*)(+0xE758078) (as 0x78D7E6 reads it). Build: sh payload/build.sh archprobe */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <sys/types.h>
#include <sys/user.h>
#include <ps5/kernel.h>
#include <ps5/mdbg.h>
#define MAP 0x0E561800ul
#define HEAD_VA 0x84183A0ul
static const uint8_t HEAD[16] = {0x48,0x8d,0x05,0x6e,0x0b,0x85,0x01,0xc3,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc};
struct nm { const char *n; uint64_t h; };
static const struct nm NAMES[] = {
  {"coquette", 0xEAAF21F38026627Dull},
  {"vimod590", 0x85CE19390F6E340Aull},
  {"italirsx", 0xFC18EF4CCE88602Dull},
  {"tulip", 0x3D45E1E69EC09232ull},
};
static int pid; static uint64_t base;
static int rd(uint64_t a, void *b, size_t n) { return mdbg_copyout(pid, a, b, n); }
static uint64_t q(uint64_t a) { uint64_t v = 0; rd(a, &v, 8); return v; }
static uint32_t d(uint64_t a) { uint32_t v = 0; rd(a, &v, 4); return v; }
static long lookup(uint64_t h, uint32_t buckets) {
  uint64_t b = base + MAP + 8 + (h % buckets) * 0x58;
  uint32_t n = d(b + 4); uint64_t keys = q(b + 8), vals = q(b + 0x18), dyn = q(b + 0x48); uint16_t dn = 0; rd(b + 0x50, &dn, 2);
  for (uint32_t i = 0; i < n && i < 8192; i++) if (q(keys + 8 * i) == h) return d(vals + 4 * i);
  for (uint32_t i = 0; i < dn && i < 8192; i++) if (q(dyn + 16 * i) == h) return (long)(uint32_t)q(dyn + 16 * i + 8);
  return -1;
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
  if (!base) { printf("archfix: game not found\n"); return 1; }
  uint32_t buckets = d(base + MAP + 4);
  uint64_t arr = q(base + 0xE758058ul); uint32_t stride = d(base + 0xE758060ul);
  uint64_t a[2] = {0, 0};
  for (int i = 0; i < 2; i++) {
    long v = lookup(NAMES[i].h, buckets);
    if (v < 0) { printf("archfix: %s not in the map\n", NAMES[i].n); return 1; }
    a[i] = q(arr + (uint64_t)((uint32_t)v & 0x3FFFFF) * stride);
    printf("%s archetype %lx vt +%lx +0x78 %08x\n", NAMES[i].n, (unsigned long)a[i], (unsigned long)(q(a[i]) - base), d(a[i] + 0x78));
  }
  if (q(a[0]) != q(a[1])) { printf("archfix: vtables differ, nothing written\n"); return 1; }
  uint32_t src = d(a[0] + 0x78), cur = d(a[1] + 0x78);
  if ((src >> 22) != 17) { printf("archfix: coquette +0x78 %08x is no .pbft ref, nothing written\n", src); return 1; }
  if (cur != 0x3FFFFF) { printf("archfix: vimod590 +0x78 is %08x, not none: nothing written\n", cur); return 1; }
  int rc = mdbg_copyin(pid, &src, a[1] + 0x78, 4);
  if (rc) rc = kernel_proc_copyin(pid, &src, a[1] + 0x78, 4);
  printf("archfix: wrote %08x to vimod590 +0x78 (rc %d), now %08x\n", src, rc, d(a[1] + 0x78));
  return 0;
}
