/* Read-only: compare coquette vs vimod590 archetype sub-pointers (+0x10, +0x18, +0x100)
 * and search archetype +0x10/+0x18/+0x100 for LOD slot/hash refs. */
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
  if (!a) return;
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
  if (!base) { printf("archdiff: game not found\n"); return 1; }
  struct { const char *n; uint64_t h; } cars[] = {
    {"coquette", 0xEAAF21F38026627Dull},
    {"vimod590", 0x85CE19390F6E340Aull},
  };
  for (int i = 0; i < 2; i++) {
    uint64_t a = get_arch(cars[i].h);
    printf("=== %s arch=%lx ===\n", cars[i].n, (unsigned long)a);
    if (!a) continue;
    dump_hex("+0x10", q(a + 0x10), 0x80);
    dump_hex("+0x18", q(a + 0x18), 0x80);
    dump_hex("+0x100", q(a + 0x100), 0x80);
  }
  /* Also check module 3 raw state bits for slots 42226, 41346, 41554, 41571, 41126, 41815 */
  #define MODULES 0x0E555D70ul
  uint64_t m = q(base + MODULES + 8 * 3);
  printf("=== module 3 @%lx ===\n", (unsigned long)m);
  for (int o = 0; o < 0xa0; o += 16) {
    uint8_t buf[16] = {0}; rd(m + o, buf, 16);
    printf("  m+%02x:", o);
    for (int z = 0; z < 16; z++) printf(" %02x", buf[z]);
    printf("\n");
  }
  for (int ti = 0; ti < 2; ti++) {
    int t = ti == 0 ? 3 : 17;
    uint64_t m = q(base + MODULES + 8 * t);
    uint32_t mbase = d(m + 8);
    uint64_t arr2 = q(m + 0x38);
    uint32_t s3[] = {42226, 41346, 41554, 41571, 41126, 41815};
    uint32_t s17[] = {16952, 16914, 16924, 22423, 22425, 22424};
    uint32_t *slots = ti == 0 ? s3 : s17;
    const char *sn[] = {"coq", "coq_hi", "coq_mid", "vm590", "vm590_hi", "vm590_mid"};
    printf("=== module %d m+0x38=%lx mbase=%u ===\n", t, (unsigned long)arr2, mbase);
    for (int k = 0; k < 6; k++) {
      uint32_t s = slots[k], idx = mbase + s;
      uint32_t h = d(q(base + 0x0E7C3600ul) + 4ull * idx);
      uint64_t p_m38 = arr2 ? q(arr2 + 8ull * s) : 0;
      printf("  %-10s slot=%u idx=%u h=%08x *(m+38)[s]=%lx\n", sn[k], s, idx, h, (unsigned long)p_m38);
    }
  }
  return 0;
}
