/* vimod archdump: read GTA VI's archetype map (eboot +0x0E561800) and say where some cars' hashes sit:
 * the bucket's fixed sorted arrays (keys +8, values +0x18, count +4) or its dynamic array (+0x48, count
 * +0x50, 16-byte {key, value}). Also totals over all buckets. Read-only. Build: sh payload/build.sh archdump */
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
static int pid; static intptr_t base;
static int rd(uint64_t a, void *b, size_t n) { return mdbg_copyout(pid, a, b, n); }

static void find(const char *name, uint64_t h, uint32_t buckets) {
  uint64_t b = base + MAP + 8 + (h % buckets) * 0x58;
  uint8_t bk[0x58]; rd(b, bk, sizeof bk);
  uint32_t n; uint64_t keys, vals, dyn; uint16_t dn;
  memcpy(&n, bk + 4, 4); memcpy(&keys, bk + 8, 8); memcpy(&vals, bk + 0x18, 8);
  memcpy(&dyn, bk + 0x48, 8); memcpy(&dn, bk + 0x50, 2);
  printf("%s %016lx bucket %lu: n=%u keys=%lx vals=%lx dyn=%lx dn=%u\n", name, (unsigned long)h,
         (unsigned long)(h % buckets), n, (unsigned long)keys, (unsigned long)vals, (unsigned long)dyn, dn);
  printf("  raw:"); for (int i = 0; i < 0x58; i++) printf("%02x", bk[i]); printf("\n");
  for (uint32_t i = 0; i < n && i < 8192; i++) {
    uint64_t k; rd(keys + 8 * i, &k, 8);
    if (k == h) { uint32_t v; rd(vals + 4 * i, &v, 4); printf("  FIXED at %u value %u\n", i, v); }
  }
  for (uint32_t i = 0; i < dn && i < 8192; i++) {
    uint64_t kv[2]; rd(dyn + 16 * i, kv, 16);
    if (kv[0] == h) printf("  DYNAMIC at %u value %lu\n", i, (unsigned long)kv[1]);
  }
}

int main(void) {
  int mib[4] = {CTL_KERN, KERN_PROC, KERN_PROC_PROC, 0}; size_t len = 0;
  sysctl(mib, 4, NULL, &len, NULL, 0); len += len / 4; char *kp = malloc(len);
  sysctl(mib, 4, kp, &len, NULL, 0); size_t step = ((struct kinfo_proc *)kp)->ki_structsize;
  for (size_t i = 0; i < len / step; i++) {
    struct kinfo_proc *p = (struct kinfo_proc *)(kp + i * step);
    if (strcmp(p->ki_comm, "eboot.bin")) continue;
    uint32_t hd = 0; if (kernel_dynlib_handle(p->ki_pid, "eboot.bin", &hd)) continue;
    pid = p->ki_pid; base = kernel_dynlib_mapbase_addr(pid, hd);
  }
  if (!base) { printf("game not found\n"); return 1; }
  uint8_t head[8]; rd(base + MAP, head, 8);
  uint32_t buckets; memcpy(&buckets, head + 4, 4);
  printf("pid %d base %lx map head %02x%02x%02x%02x buckets %u\n", pid, (unsigned long)base, head[0], head[1], head[2], head[3], buckets);
  uint64_t tn = 0, td = 0; uint32_t maxdn = 0;
  for (uint32_t i = 0; i < buckets && i < 100000; i++) {
    uint8_t bk[0x58]; rd(base + MAP + 8 + i * 0x58ul, bk, sizeof bk);
    uint32_t n; uint16_t dn; memcpy(&n, bk + 4, 4); memcpy(&dn, bk + 0x50, 2);
    tn += n; td += dn; if (dn > maxdn) maxdn = dn;
  }
  printf("totals: fixed %lu dynamic %lu (max dynamic per bucket %u)\n", (unsigned long)tn, (unsigned long)td, maxdn);
  static uint32_t hist[65536]; uint32_t shown = 0;
  for (uint32_t i = 0; i < buckets && i < 100000; i++) {
    uint8_t bk[0x58]; rd(base + MAP + 8 + i * 0x58ul, bk, sizeof bk);
    uint32_t n; uint64_t keys, vals; memcpy(&n, bk + 4, 4); memcpy(&keys, bk + 8, 8); memcpy(&vals, bk + 0x18, 8);
    if (!n || n > 4096) continue;
    uint64_t k[4096]; uint32_t v[4096]; rd(keys, k, 8 * n); rd(vals, v, 4 * n);
    for (uint32_t j = 0; j < n; j++) {
      hist[v[j] >> 16]++;
      if ((v[j] >> 16) == 0x0B00 && shown < 40) { printf("src0B00 key %016lx val %08x\n", (unsigned long)k[j], v[j]); shown++; }
    }
  }
  for (uint32_t h = 0; h < 65536; h++) if (hist[h] > 20) printf("source %04x: %u\n", h, hist[h]);
  find("coquette", 0xEAAF21F38026627Dul, buckets);
  find("coquette_hi", 0x62367F8C81ABAB61ul, buckets);
  find("tulip", 0x3D45E1E69EC09232ul, buckets);
  find("vimod590", 0x85CE19390F6E340Aul, buckets);
  find("vimod590_hi", 0x42EABB58D2F803C2ul, buckets);
  return 0;
}
