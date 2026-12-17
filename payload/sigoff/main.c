/* vimod sigoff: make GTA VI's RSA signature verifier always answer "valid", for PPSA38500 01.002.001.
 * The verifier object (vtable 0xA396AD8) has verify() at eboot +0x0840B5E0; it ends with
 *   call <rsa>; add rsp,0x10; test eax,eax; sete al; pop rbp; ret
 * and its two users (0x1CC0A89, 0x1CC257A) check a 256-byte signature over a SHA-256 digest with the
 * key embedded at +0x09E7EF90. `sete al` (0F 94 C0) at +0x0840B62D becomes `mov al,1; nop` (B0 01 90).
 * Send it BEFORE starting the game: it waits up to 10 minutes for eboot.bin, checks 16 bytes against the
 * stock eboot and writes the moment the game appears, before the archives mount. Undone by a restart.
 * Build: sh payload/build.sh sigoff */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <sys/types.h>
#include <sys/user.h>
#include <unistd.h>
#include <ps5/kernel.h>
#include <ps5/mdbg.h>

#define AT 0x0840B625ul /* 16 bytes checked from here; the patch is at +8 */
static const uint8_t STOCK[16] = {0xd1, 0xf9, 0x48, 0x83, 0xc4, 0x10, 0x85, 0xc0,
                                  0x0f, 0x94, 0xc0, 0x5d, 0xc3, 0x31, 0xc0, 0xc3};
static const uint8_t PATCH[3] = {0xb0, 0x01, 0x90};

typedef struct { char unused[45]; char message[3075]; } notify_request_t;
int sceKernelSendNotificationRequest(int, notify_request_t *, size_t, int);
static void notify(const char *msg) {
  notify_request_t req;
  memset(&req, 0, sizeof(req));
  strncpy(req.message, msg, sizeof(req.message) - 1);
  sceKernelSendNotificationRequest(0, &req, sizeof(req), 0);
}

/* 1 patched, 2 already patched, 0 not there yet, -1 bytes differ */
static int try_patch(void) {
  int mib[4] = {CTL_KERN, KERN_PROC, KERN_PROC_PROC, 0};
  size_t len = 0;
  if (sysctl(mib, 4, NULL, &len, NULL, 0) || !len) return 0;
  len += len / 4;
  char *kp = malloc(len);
  if (!kp) return 0;
  if (sysctl(mib, 4, kp, &len, NULL, 0)) { free(kp); return 0; }
  size_t step = ((struct kinfo_proc *)kp)->ki_structsize;
  int result = 0;
  for (size_t i = 0; i < len / step; i++) {
    struct kinfo_proc *p = (struct kinfo_proc *)(kp + i * step);
    if (strcmp(p->ki_comm, "eboot.bin")) continue;
    uint32_t h = 0;
    if (kernel_dynlib_handle(p->ki_pid, "eboot.bin", &h)) continue;
    intptr_t base = kernel_dynlib_mapbase_addr(p->ki_pid, h);
    uint8_t b[16];
    if (!base || mdbg_copyout(p->ki_pid, base + AT, b, sizeof(b))) continue;
    if (!memcmp(b + 8, PATCH, 3) && !memcmp(b, STOCK, 8) && !memcmp(b + 11, STOCK + 11, 5)) {
      printf("pid %d: already patched\n", p->ki_pid);
      result = 2;
      break;
    }
    if (memcmp(b, STOCK, 16)) {
      printf("pid %d: bytes differ, nothing written:", p->ki_pid);
      for (int k = 0; k < 16; k++) printf(" %02x", b[k]);
      printf("\n");
      result = -1;
      continue;
    }
    int rc = mdbg_copyin(p->ki_pid, PATCH, base + AT + 8, 3);
    if (rc) rc = kernel_proc_copyin(p->ki_pid, PATCH, base + AT + 8, 3);
    uint8_t now[3] = {0};
    mdbg_copyout(p->ki_pid, base + AT + 8, now, 3);
    int ok = !memcmp(now, PATCH, 3);
    printf("pid %d base 0x%lx: write rc=%d, now %02x %02x %02x\n", p->ki_pid, (unsigned long)base, rc,
           now[0], now[1], now[2]);
    result = ok ? 1 : -1;
    break;
  }
  free(kp);
  return result;
}

int main(void) {
  notify("Signature check off: waiting for GTA VI");
  int bad = 0;
  for (int t = 0; t < 10 * 60 * 50; t++) { /* 20 ms steps, 10 minutes */
    int r = try_patch();
    if (r < 0 && ++bad < 500) { usleep(20000); continue; } /* the image may still be loading: 10 s grace */
    if (r == 1) { notify("Signature check off: patched"); return 0; }
    if (r == 2) { notify("Signature check off: already patched"); return 0; }
    if (r < 0) { notify("Signature check off: unexpected bytes, nothing written"); return 1; }
    usleep(20000);
  }
  notify("Signature check off: game not seen in 10 minutes");
  return 1;
}
