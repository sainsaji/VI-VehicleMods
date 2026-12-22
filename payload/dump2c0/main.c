/* Read-only: dump coquette +0x2c0/+0x2d0/+0x2e0 arrays and verify vimod590 loaded fragment header */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <sys/types.h>
#include <sys/user.h>
#include <ps5/kernel.h>
#include <ps5/mdbg.h>

#define MAP     0x0E561800ul
#define HEAD_VA 0x84183A0ul
static const uint8_t HEAD[16] = {0x48,0x8d,0x05,0x6e,0x0b,0x85,0x01,0xc3,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc,0xcc};
static int pid; static uint64_t base;
static int rd(uint64_t a, void *b, size_t n) { return mdbg_copyout(pid, a, b, n); }
static uint64_t q(uint64_t a) { uint64_t v = 0; rd(a, &v, 8); return v; }
static uint32_t d(uint64_t a) { uint32_t v = 0; rd(a, &v, 4); return v; }

static uint64_t get_arch(uint64_t h) {
  uint32_t buckets = d(base + MAP + 4);
  uint64_t arr = q(base + 0xE758058ul); uint32_t stride = d(base + 0xE758060ul);
  uint64_t b = base + MAP + 8 + (h % buckets) * 0x58;
  uint32_t n = d(b + 4); uint64_t keys = q(b + 8), vals = q(b + 0x18), dyn = q(b + 0x48); uint16_t dn = 0;
  rd(b + 0x50, &dn, 2);
  long val = -1;
  for (uint32_t k = 0; k < n && k < 8192; k++) if (q(keys + 8 * k) == h) val = d(vals + 4 * k);
  for (uint32_t k = 0; k < dn && k < 8192; k++) if (q(dyn + 16 * k) == h) val = (uint32_t)q(dyn + 16 * k + 8);
  if (val < 0) return 0;
  return q(arr + (uint64_t)((uint32_t)val & 0x3FFFFF) * stride);
}

static void dump_hex(const char *tag, uint64_t a, int sz) {
  printf("  %s @%lx:\n", tag, (unsigned long)a);
  for (int o = 0; o < sz; o += 16) {
    uint8_t buf[16] = {0}; rd(a + o, buf, 16);
    printf("    +%03x:", o);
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
  uint64_t ca = get_arch(0xEAAF21F38026627Dull);
  printf("coquette arch=%lx\n", (unsigned long)ca);
  dump_hex("+2c0[3*0x18]", q(ca + 0x2c8), 0x48);
  dump_hex("+2d0[33*2]", q(ca + 0x2d8), 0x50);
  dump_hex("+2e0[3*0x10]", q(ca + 0x2e8), 0x30);
  /* Also dump the nested pointers in +2c0 if non-null */
  uint64_t p2c8 = q(ca + 0x2c8);
  for (int i = 0; i < 3; i++) {
    uint64_t sub = q(p2c8 + i * 0x18 + 0x10);
    if (sub) dump_hex("  +2c0[i].ptr", sub, 0x30);
  }
  return 0;
}
