/* Read-only: check the loaded fragment objects in module 3 (+0x38) for coquette, coq_mid, vm590,
 * and scan coquette's loaded fragment/runtime struct for slot 41554 (coq_mid) / 41346 (coq_hi). */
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
#define HEAD_VA 0x84183A0ul
static const uint8_t HEAD[16] = {0x48,0x8d,0x05,0x6e,0x0b,0x85,0x01,0xc3,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc};
static int pid; static uint64_t base;
static int rd(uint64_t a, void *b, size_t n) { return mdbg_copyout(pid, a, b, n); }
static uint64_t q(uint64_t a) { uint64_t v = 0; rd(a, &v, 8); return v; }
static uint32_t d(uint64_t a) { uint32_t v = 0; rd(a, &v, 4); return v; }

static void dump(const char *tag, uint64_t a, int sz) {
  printf("=== %s @%lx ===\n", tag, (unsigned long)a);
  if (!a) return;
  for (int o = 0; o < sz; o += 16) {
    uint8_t buf[16] = {0}; rd(a + o, buf, 16);
    printf("  +%03x:", o);
    for (int z = 0; z < 16; z++) printf(" %02x", buf[z]);
    printf("\n");
  }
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
  if (!base) { printf("not found\n"); return 1; }
  uint64_t m3 = q(base + MODULES + 8 * 3);
  uint64_t arr = q(m3 + 0x38);
  uint32_t slots[] = {42226, 41346, 41554, 41571, 41126, 41815};
  const char *sn[] = {"coq", "coq_hi", "coq_mid", "vm590", "vm590_hi", "vm590_mid"};
  for (int k = 0; k < 6; k++) {
    uint64_t p = q(arr + 8ull * slots[k]);
    printf("slot %u (%s) -> %lx\n", slots[k], sn[k], (unsigned long)p);
    if (p) dump(sn[k], p, 0x40);
  }
  /* Also search module 3's +0x58 metadata / strInfo table if present at m3+0x58 */
  uint64_t m58 = q(m3 + 0x58);
  printf("m3+0x58 = %lx\n", (unsigned long)m58);
  if (m58) {
    /* Try stride 8 or 4 or 16: check coq/vm590 indices */
    for (int k = 0; k < 6; k++) {
      uint32_t s = slots[k];
      printf("  %s (slot %u): m58+4s=%08x  m58+8s=%016lx\n", sn[k], s, d(m58 + 4ull*s), (unsigned long)q(m58 + 8ull*s));
    }
  }
  /* Scan m3+0x0..0x200 for other pointers and check flag/refcount arrays for slots 42226, 41554, 41571, 41126, 41815 */
  /* Also read vehicle entity pool or check coq_mid's m3+0x38 handle */
  return 0;
}
