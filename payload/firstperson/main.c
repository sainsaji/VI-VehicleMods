/* vimod firstperson: VI-Patch's first-person camera (group g2), for GTA VI PPSA38500 01.002.001.
 * In game: R3 + D-pad Right switches the view. Bytes as Vice Mod Menu applies them (vi_patches.hpp):
 * 156 bytes of code at eboot +0x08F692E0 (padding after the text segment, must be zero), then a
 * 19-byte jump at +0x04BBE045 (checked against the stock bytes). Undone by a game restart.
 * Build: sh payload/build.sh firstperson */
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

#define CAVE 0x08F692E0ul
#define HOOK 0x04BBE045ul
static const uint8_t CAVE_ON[156] = { 0x8B, 0x83, 0x98, 0x00, 0x00, 0x00, 0x80, 0xBB, 0xD4, 0x00, 0x00, 0x00, 0x01, 0x0F, 0x84, 0x5B, 0x5A, 0xC5, 0xFB, 0x48, 0x83, 0x7D, 0x80, 0x00, 0x0F, 0x84, 0x5A, 0x4D, 0xC5, 0xFB, 0x80, 0xBB, 0xD0, 0x00, 0x00, 0x00, 0x00, 0x0F, 0x85, 0x4D, 0x4D, 0xC5, 0xFB, 0x66, 0x83, 0xBB, 0xD6, 0x00, 0x00, 0x00, 0x00, 0x0F, 0x85, 0x3F, 0x4D, 0xC5, 0xFB, 0x8B, 0x0D, 0x41, 0xA3, 0x0F, 0x05, 0x81, 0xE1, 0x00, 0x24, 0x00, 0x00, 0x81, 0xF9, 0x00, 0x24, 0x00, 0x00, 0x0F, 0x85, 0x27, 0x4D, 0xC5, 0xFB, 0x8B, 0x0D, 0x2D, 0xA3, 0x0F, 0x05, 0x81, 0xE1, 0x00, 0x24, 0x00, 0x00, 0x81, 0xF9, 0x00, 0x24, 0x00, 0x00, 0x0F, 0x84, 0x0F, 0x4D, 0xC5, 0xFB, 0x81, 0x0D, 0x11, 0xA3, 0x0F, 0x05, 0x00, 0x24, 0x00, 0x00, 0x85, 0xC0, 0x0F, 0x84, 0x93, 0x5B, 0xC5, 0xFB, 0x83, 0xF8, 0x02, 0x0F, 0x85, 0xF4, 0x4C, 0xC5, 0xFB, 0x48, 0xB9, 0x00, 0x00, 0x00, 0x00, 0x02, 0x00, 0x00, 0x00, 0x48, 0x89, 0x8B, 0x98, 0x00, 0x00, 0x00, 0x31, 0xC0, 0xE9, 0xDC, 0x4C, 0xC5, 0xFB };
static const uint8_t HOOK_ON[19] = { 0xE9, 0x96, 0xB2, 0x3A, 0x04, 0x90, 0x90, 0x90, 0x90, 0x90, 0x90, 0x90, 0x90, 0x90, 0x90, 0x90, 0x90, 0x90, 0x90 };
static const uint8_t HOOK_OFF[19] = { 0x80, 0xBB, 0xD4, 0x00, 0x00, 0x00, 0x01, 0x8B, 0x83, 0x98, 0x00, 0x00, 0x00, 0x0F, 0x84, 0xF6, 0x0C, 0x00, 0x00 };

typedef struct { char unused[45]; char message[3075]; } notify_request_t;
int sceKernelSendNotificationRequest(int, notify_request_t *, size_t, int);
static void notify(const char *msg) {
  notify_request_t req;
  memset(&req, 0, sizeof(req));
  strncpy(req.message, msg, sizeof(req.message) - 1);
  sceKernelSendNotificationRequest(0, &req, sizeof(req), 0);
}

static int put(pid_t pid, intptr_t at, const void *src, size_t n) {
  int rc = mdbg_copyin(pid, src, at, n);
  if (rc) rc = kernel_proc_copyin(pid, src, at, n);
  uint8_t back[256];
  mdbg_copyout(pid, at, back, n);
  return rc ? rc : (memcmp(back, src, n) ? -2 : 0);
}

int main(void) {
  int mib[4] = {CTL_KERN, KERN_PROC, KERN_PROC_PROC, 0};
  size_t len = 0;
  if (sysctl(mib, 4, NULL, &len, NULL, 0) || !len) return 1;
  len += len / 4;
  char *kp = malloc(len);
  if (!kp || sysctl(mib, 4, kp, &len, NULL, 0)) return 1;
  size_t step = ((struct kinfo_proc *)kp)->ki_structsize;
  int done = 0;
  for (size_t i = 0; i < len / step && !done; i++) {
    struct kinfo_proc *p = (struct kinfo_proc *)(kp + i * step);
    if (strcmp(p->ki_comm, "eboot.bin")) continue;
    uint32_t h = 0;
    if (kernel_dynlib_handle(p->ki_pid, "eboot.bin", &h)) continue;
    intptr_t base = kernel_dynlib_mapbase_addr(p->ki_pid, h);
    uint8_t hook[19], cave[156];
    if (!base || mdbg_copyout(p->ki_pid, base + HOOK, hook, 19) || mdbg_copyout(p->ki_pid, base + CAVE, cave, 156)) continue;
    done = 1;
    if (!memcmp(hook, HOOK_ON, 19) && !memcmp(cave, CAVE_ON, 156)) {
      printf("pid %d: first person already on\n", p->ki_pid);
      notify("First person: already on (R3 + Right)");
      break;
    }
    int zero = 1;
    for (int k = 0; k < 156; k++) zero &= cave[k] == 0 || cave[k] == CAVE_ON[k];
    if (memcmp(hook, HOOK_OFF, 19) || !zero) {
      printf("pid %d: unexpected bytes (hook %s, cave %s), nothing written\n", p->ki_pid,
             memcmp(hook, HOOK_OFF, 19) ? "changed" : "stock", zero ? "free" : "in use");
      notify("First person: bytes not as expected, nothing written");
      break;
    }
    int rc = put(p->ki_pid, base + CAVE, CAVE_ON, 156);
    if (!rc) rc = put(p->ki_pid, base + HOOK, HOOK_ON, 19);
    printf("pid %d base 0x%lx: write rc=%d\n", p->ki_pid, (unsigned long)base, rc);
    notify(rc ? "First person: write failed" : "First person: on (R3 + Right)");
  }
  free(kp);
  if (!done) {
    printf("game not found (start GTA VI 01.002.001 first)\n");
    notify("First person: game not found");
  }
  return done ? 0 : 1;
}
