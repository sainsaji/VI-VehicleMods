/* vimod streamprobe: check, in the running game, the streaming functions and globals found statically
 * for Part 2 (a car of our own next to its donor, without the signature check). Read-only: it reads the
 * game's memory with mdbg_copyout and prints what it finds; it calls nothing and writes nothing.
 *   1. the first 16 bytes of each function match game/eboot.bin (same build, right addresses)
 *   2. RawStreamer::sm_Instance -> object whose vtable is eboot+0xA3DCE90; its loose-file entries
 *   3. the fiCollection registry, the streaming module table (type 3 = fragments .pft, 11 = .pmt)
 *   4. the stream-index -> handle table
 * Build: sh payload/build.sh streamprobe. Send with the game running (any time after the main menu). */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <sys/types.h>
#include <sys/user.h>
#include <ps5/kernel.h>
#include <ps5/mdbg.h>

#define RAW_INSTANCE   0x0E758090ul  /* RawStreamer::sm_Instance (InitClass 0x4010EB0) */
#define RAW_VTABLE     0x0A3DCE90ul  /* RawStreamer vtable (first function slot) */
#define COLL_REGISTRY  0x0E758088ul  /* fiCollection registry pointer (RegisterStreamingFile +0x3E) */
#define MODULES        0x0E555D70ul  /* strStreamingModule* by file type id */
#define HANDLES        0x0E7C3600ul  /* pointer to u32 handle per stream index */

struct fn { const char *name; uint64_t va; uint8_t head[16]; };
static const struct fn FNS[] = {
  {"RawStreamer_GetName", 0x84183A0UL, {0x48, 0x8d, 0x05, 0x6e, 0x0b, 0x85, 0x01, 0xc3, 0xcc, 0xcc, 0xcc, 0xcc, 0xcc, 0xcc, 0xcc, 0xcc}},
  {"RawStreamer_InitClass", 0x4010EB0UL, {0x8b, 0x05, 0xda, 0x51, 0x05, 0x0a, 0xff, 0xc0, 0x89, 0x05, 0xd2, 0x51, 0x05, 0x0a, 0x83, 0xf8}},
  {"RawStreamer_ctor", 0x4010F00UL, {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57, 0x41, 0x56, 0x53, 0x50, 0x48, 0x8d, 0x05, 0x7f, 0xbf, 0x3c}},
  {"RawStreamer_GetEntryIndex", 0x135C470UL, {0xb9, 0xff, 0x00, 0x00, 0x00, 0x31, 0xd2, 0xe9, 0x04, 0x00, 0x00, 0x00, 0xcc, 0xcc, 0xcc, 0xcc}},
  {"RawStreamer_GetEntryIndex_impl", 0x135C480UL, {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57, 0x41, 0x56, 0x41, 0x55, 0x41, 0x54, 0x53, 0x48, 0x81, 0xec}},
  {"RawStreamer_Hash32", 0x8418230UL, {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56, 0x53, 0x48, 0x81, 0xec, 0x10, 0x01, 0x00, 0x00, 0x4c, 0x8b}},
  {"RawStreamer_Hash64", 0x8D8BD0UL, {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56, 0x53, 0x48, 0x81, 0xec, 0x10, 0x01, 0x00, 0x00, 0x4c, 0x8b}},
  {"RawStreamer_FileTypeId", 0x1CC0CF0UL, {0x55, 0x48, 0x89, 0xe5, 0x53, 0x48, 0x81, 0xec, 0x08, 0x01, 0x00, 0x00, 0x48, 0x8b, 0x1d, 0xa5}},
  {"RawStreamer_Size", 0x84180D0UL, {0xb8, 0x0a, 0x06, 0x00, 0x00, 0xc4, 0xe2, 0x78, 0xf7, 0xc6, 0x81, 0xe6, 0xff, 0x03, 0x00, 0x00}},
  {"RawStreamer_IsResource", 0x8418120UL, {0xb8, 0x0a, 0x06, 0x00, 0x00, 0xc4, 0xe2, 0x78, 0xf7, 0xc6, 0x81, 0xe6, 0xff, 0x03, 0x00, 0x00}},
  {"RawStreamer_Info", 0x8418200UL, {0xb8, 0x0a, 0x06, 0x00, 0x00, 0xc4, 0xe2, 0x78, 0xf7, 0xc6, 0x81, 0xe6, 0xff, 0x03, 0x00, 0x00}},
  {"RegisterStreamingFile", 0x8ADCB80UL, {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57, 0x41, 0x56, 0x41, 0x55, 0x41, 0x54, 0x53, 0x48, 0x83, 0xec}},
  {"fiDevice_GetDevice", 0x1C9D9E0UL, {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57, 0x41, 0x56, 0x41, 0x55, 0x41, 0x54, 0x53, 0x48, 0x83, 0xec}},
};

static int pid; static uint64_t base;
static int rd(uint64_t a, void *b, size_t n) { return mdbg_copyout(pid, a, b, n); }
static uint64_t q(uint64_t a) { uint64_t v = 0; rd(a, &v, 8); return v; }
static uint32_t d(uint64_t a) { uint32_t v = 0; rd(a, &v, 4); return v; }
static long rel(uint64_t p) { return p >= base && p < base + 0x10000000ul ? (long)(p - base) : -1; }

static void str(uint64_t a, char *out, size_t n) {
  memset(out, 0, n);
  if (a) rd(a, out, n - 1);
  out[n - 1] = 0;
}

int main(void) {
  int mib[4] = {CTL_KERN, KERN_PROC, KERN_PROC_PROC, 0}; size_t len = 0;
  sysctl(mib, 4, NULL, &len, NULL, 0); len += len / 4; char *kp = malloc(len);
  sysctl(mib, 4, kp, &len, NULL, 0); size_t step = ((struct kinfo_proc *)kp)->ki_structsize;
  for (size_t i = 0; i < len / step; i++) {
    struct kinfo_proc *p = (struct kinfo_proc *)(kp + i * step);
    /* Any process with an eboot.bin module: under ShadowMount+ the game's process name can differ. */
    if (p->ki_pid < 10) continue;
    uint32_t hd = 0; if (kernel_dynlib_handle(p->ki_pid, "eboot.bin", &hd)) continue;
    /* Other homebrew apps run as eboot.bin too: take the one whose code matches the game's. */
    uint64_t b0 = kernel_dynlib_mapbase_addr(p->ki_pid, hd); uint8_t h0[16] = {0};
    mdbg_copyout(p->ki_pid, b0 + FNS[0].va, h0, 16);
    int match = !memcmp(h0, FNS[0].head, 16);
    printf("candidate pid %d (%s) base %lx %s\n", p->ki_pid, p->ki_comm, (unsigned long)b0, match ? "is the game" : "not the game");
    if (match) { pid = p->ki_pid; base = b0; }
  }
  if (!base) { printf("streamprobe: game not found\n"); return 1; }
  printf("streamprobe: pid %d base %lx\n", pid, (unsigned long)base);
  int bad = 0;
  for (size_t i = 0; i < sizeof FNS / sizeof FNS[0]; i++) {
    uint8_t h[16]; rd(base + FNS[i].va, h, 16);
    int ok = !memcmp(h, FNS[i].head, 16); bad += !ok;
    printf("fn %-32s %08lx %s\n", FNS[i].name, (unsigned long)FNS[i].va, ok ? "ok" : "DIFFERS");
  }

  uint64_t raw = q(base + RAW_INSTANCE);
  uint64_t vt = raw ? q(raw) : 0;
  printf("RawStreamer %lx vtable +%lx (%s)\n", (unsigned long)raw, rel(vt), vt == base + RAW_VTABLE ? "ok" : "UNEXPECTED");
  if (raw && vt == base + RAW_VTABLE) {
    uint32_t count = d(raw + 0x27a8), cap = d(raw + 0x27b0);
    printf("  entries %u, map capacity %u\n", count, cap);
    for (uint32_t i = 0; i < count && i < 65536; i++) {
      uint64_t page = q(raw + 0x25a8 + 8ul * (i >> 10));
      uint64_t e = page + 48ul * (i & 0x3ff);
      uint8_t ent[48]; rd(e, ent, 48);
      uint64_t name; memcpy(&name, ent + 0x20, 8);
      char s[96]; str(name, s, sizeof s);
      uint32_t magic, ver; memcpy(&magic, ent, 4); memcpy(&ver, ent + 4, 4);
      if (i < 12 || strstr(s, "core_bvh") || strstr(s, "concat") || strstr(s, "pack/"))
        printf("  [%u] type %u %s%s\n", i, ent[0x28], magic == 0x38435352 ? "RSC8 " : "", s);
    }
  }

  uint64_t reg = q(base + COLL_REGISTRY);
  printf("collection registry %lx\n", (unsigned long)reg);
  if (reg) {
    uint64_t t0 = q(reg + 0x10), t1 = q(reg + 0x20);
    printf("  tables %lx %lx\n", (unsigned long)t0, (unsigned long)t1);
    for (int i = 0; i < 6 && t0; i++) {
      uint64_t c = q(t0 + 8ul * i), cv = c ? q(c) : 0;
      printf("  collection %d: %lx vtable +%lx vt[0x78] +%lx inner(+0x58) %lx\n", i, (unsigned long)c, rel(cv),
             cv ? rel(q(cv + 0x78)) : -1, c ? (unsigned long)q(c + 0x58) : 0ul);
    }
  }

  for (int t = 0; t < 24; t++) {
    uint64_t m = q(base + MODULES + 8ul * t);
    if (!m) continue;
    uint64_t mv = q(m);
    printf("module type %2d: %lx vtable +%lx base %u version %u find(vt+0x18) +%lx add(vt+0xe8) +%lx\n", t,
           (unsigned long)m, rel(mv), d(m + 8), d(m + 0x2c), mv ? rel(q(mv + 0x18)) : -1, mv ? rel(q(mv + 0xe8)) : -1);
  }
  uint64_t ht = q(base + HANDLES);
  printf("handle table %lx: [0..3] %08x %08x %08x %08x\n", (unsigned long)ht, ht ? d(ht) : 0, ht ? d(ht + 4) : 0,
         ht ? d(ht + 8) : 0, ht ? d(ht + 12) : 0);
  printf("streamprobe: %s\n", bad ? "SOME FUNCTIONS DIFFER (other game build?)" : "all functions match");
  return 0;
}
