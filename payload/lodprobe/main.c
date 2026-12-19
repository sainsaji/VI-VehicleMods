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
  int types[] = {3, 2};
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
      else printf("  %-14s %016lx slot %ld (stream index %ld)\n", NAMES[i].n, (unsigned long)NAMES[i].h,
                  slot & 0x3FFFFF, (slot & 0x3FFFFF) + mbase);
    }
  }
  return 0;
}
