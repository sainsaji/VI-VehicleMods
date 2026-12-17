/* vimod memscan: search GTA VI's readable memory for a few byte patterns (read-only) and print where
 * they are and which mapping holds them. Build: sh payload/build.sh memscan */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <sys/types.h>
#include <sys/user.h>
#include <ps5/kernel.h>
#include <ps5/mdbg.h>

struct pat { const char *name; uint8_t b[16]; int n; int hits; };

int main(void) {
  int mib[4] = {CTL_KERN, KERN_PROC, KERN_PROC_PROC, 0}; size_t len = 0;
  sysctl(mib, 4, NULL, &len, NULL, 0); len += len / 4; char *kp = malloc(len);
  sysctl(mib, 4, kp, &len, NULL, 0); size_t step = ((struct kinfo_proc *)kp)->ki_structsize;
  int pid = 0;
  for (size_t i = 0; i < len / step; i++) {
    struct kinfo_proc *p = (struct kinfo_proc *)(kp + i * step);
    if (!strcmp(p->ki_comm, "eboot.bin")) pid = p->ki_pid;
  }
  if (!pid) { printf("game not found\n"); return 1; }
  struct pat P[4] = {
    {"str vimod590", "vimod590", 9, 0},
    {"h64 vimod590", {0x0a,0x34,0x6e,0x0f,0x39,0x19,0xce,0x85}, 8, 0},
    {"str coquette", "coquette", 9, 0},
    {"h64 vimod590/vehicleinfo", {0x12,0x45,0x05,0x43,0x5c,0x91,0x77,0xa7}, 8, 0},
  };
  int vm[4] = {CTL_KERN, KERN_PROC, 32 /* KERN_PROC_VMMAP */, pid}; size_t vl = 0;
  if (sysctl(vm, 4, NULL, &vl, NULL, 0)) { printf("vmmap size failed\n"); return 1; }
  vl += vl / 2; char *vb = malloc(vl);
  if (sysctl(vm, 4, vb, &vl, NULL, 0)) { printf("vmmap failed\n"); return 1; }
  size_t chunk = 1 << 20; uint8_t *buf = malloc(chunk + 16); uint64_t scanned = 0; int regions = 0;
  for (char *e = vb; e < vb + vl;) {
    struct kinfo_vmentry *k = (struct kinfo_vmentry *)e;
    if (k->kve_structsize <= 0) break;
    e += k->kve_structsize; regions++;
    if (!(k->kve_protection & 1)) continue; /* readable */
    uint64_t lo = k->kve_start, hi = k->kve_end;
    if (hi - lo > (8ull << 30)) continue;
    for (uint64_t a = lo; a < hi; a += chunk) {
      size_t n = (hi - a < chunk) ? hi - a : chunk;
      if (mdbg_copyout(pid, a, buf, n)) break;
      scanned += n;
      for (int p = 0; p < 4; p++)
        for (size_t i = 0; i + P[p].n <= n; i++)
          if (buf[i] == P[p].b[0] && !memcmp(buf + i, P[p].b, P[p].n)) {
            if (P[p].hits < 6) printf("%s at %lx (region %lx-%lx prot %d)\n", P[p].name,
                                      (unsigned long)(a + i), (unsigned long)lo, (unsigned long)hi, k->kve_protection);
            P[p].hits++;
          }
    }
  }
  for (int p = 0; p < 4; p++) printf("%s: %d hits\n", P[p].name, P[p].hits);
  printf("scanned %lu MB in %d regions\n", (unsigned long)(scanned >> 20), regions);
  return 0;
}
