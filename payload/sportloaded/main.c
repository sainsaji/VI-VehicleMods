/* Read-only: check which module 3 slots are loaded right now, and check if module 3's
 * refcount/state table distinguishes coq_mid from vm590_hi / vm590_mid. */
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
  uint64_t m3 = q(base + MODULES + 8 * 3);
  uint64_t arr = q(m3 + 0x38);
  uint64_t ht = q(base + HT);
  uint32_t mbase = d(m3 + 8);
  /* Print all loaded slots whose handle cid == 3905 (vehicles_cars_sport.rpf) */
  int n = 0;
  for (uint32_t s = 40000; s < 44000; s++) {
    uint32_t h = d(ht + 4ull * (mbase + s));
    if ((h >> 16) != 3905) continue;
    uint64_t p = q(arr + 8ull * s);
    if (p) {
      printf("  sport off=%4u slot=%u ptr=%lx\n", h & 0xFFFF, s, (unsigned long)p);
      n++;
    }
  }
  printf("total loaded sport fragments: %d\n", n);
  return 0;
}
