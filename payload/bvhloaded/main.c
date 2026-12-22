/* Read-only: are the coquette / vimod590 .pft and .pbft slots loaded (module array pointer)? */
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
#define HEAD_VA 0x84183A0ul
static const uint8_t HEAD[16] = {0x48,0x8d,0x05,0x6e,0x0b,0x85,0x01,0xc3,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc};
static int pid; static uint64_t base;
static int rd(uint64_t a, void *b, size_t n) { return mdbg_copyout(pid, a, b, n); }
static uint64_t q(uint64_t a) { uint64_t v = 0; rd(a, &v, 8); return v; }
static uint32_t d(uint64_t a) { uint32_t v = 0; rd(a, &v, 4); return v; }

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
  if (!base) { printf("not found\n"); return 1; }
  static const struct { int type; uint32_t slot; const char *n; } S[] = {
    {17, 16952, "coquette.pbft"}, {17, 16914, "coquette_hi.pbft"}, {17, 16924, "coquette_mid.pbft"},
    {17, 22423, "vimod590.pbft"}, {17, 22425, "vimod590_hi.pbft"}, {17, 22424, "vimod590_mid.pbft"},
    {3, 42226, "coquette.pft"}, {3, 41346, "coquette_hi.pft"}, {3, 41554, "coquette_mid.pft"},
    {3, 41571, "vimod590.pft"}, {3, 41126, "vimod590_hi.pft"}, {3, 41815, "vimod590_mid.pft"},
  };
  uint64_t ht = q(base + HT);
  for (unsigned i = 0; i < sizeof S / sizeof S[0]; i++) {
    uint64_t m = q(base + MODULES + 8ull * S[i].type);
    uint64_t arr = q(m + 0x38); uint32_t mbase = d(m + 8);
    uint32_t h = d(ht + 4ull * (mbase + S[i].slot));
    printf("  %-18s type %2d slot %5u handle %08x ptr %lx\n", S[i].n, S[i].type, S[i].slot, h,
           (unsigned long)q(arr + 8ull * S[i].slot));
  }
  return 0;
}
