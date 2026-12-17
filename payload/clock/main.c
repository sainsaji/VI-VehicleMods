/* vimod clock: set the game clock's hour, for GTA VI PPSA38500 01.002.001.
 * The clock is 8 ints at eboot +0x0DCEC6D0 (Vice Mod Menu's GameClock): [4] hour, [5] minute.
 * Writes HOUR:00 there after checking the hour and minute are in range, then reads it back 2 s later.
 * Build: OUT=clock08 EXTRA=-DHOUR=8 sh payload/build.sh clock */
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

#ifndef HOUR
#define HOUR 8
#endif
#define RVA 0x0DCEC6D0ul

typedef struct { char unused[45]; char message[3075]; } notify_request_t;
int sceKernelSendNotificationRequest(int, notify_request_t *, size_t, int);
static void notify(const char *msg) {
  notify_request_t req;
  memset(&req, 0, sizeof(req));
  strncpy(req.message, msg, sizeof(req.message) - 1);
  sceKernelSendNotificationRequest(0, &req, sizeof(req), 0);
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
  char msg[128];
  for (size_t i = 0; i < len / step && !done; i++) {
    struct kinfo_proc *p = (struct kinfo_proc *)(kp + i * step);
    if (strcmp(p->ki_comm, "eboot.bin")) continue;
    uint32_t h = 0;
    if (kernel_dynlib_handle(p->ki_pid, "eboot.bin", &h)) continue;
    intptr_t base = kernel_dynlib_mapbase_addr(p->ki_pid, h);
    int c[8];
    if (!base || mdbg_copyout(p->ki_pid, base + RVA, c, sizeof(c))) continue;
    printf("pid %d clock before: %d %d %d %d [%d:%02d] %d %d\n", p->ki_pid, c[0], c[1], c[2], c[3], c[4], c[5], c[6], c[7]);
    if (c[4] < 0 || c[4] > 23 || c[5] < 0 || c[5] > 59) {
      printf("hour/minute out of range: not the clock, nothing written\n");
      notify("Clock: not found, nothing written");
      done = 1;
      break;
    }
    int hm[2] = {HOUR, 0};
    int rc = mdbg_copyin(p->ki_pid, hm, base + RVA + 16, sizeof(hm));
    if (rc) rc = kernel_proc_copyin(p->ki_pid, hm, base + RVA + 16, sizeof(hm));
    sleep(2);
    mdbg_copyout(p->ki_pid, base + RVA, c, sizeof(c));
    printf("write rc=%d; clock 2 s later: [%d:%02d]\n", rc, c[4], c[5]);
    snprintf(msg, sizeof(msg), c[4] == HOUR ? "Clock: %02d:%02d" : "Clock: game put it back (%02d:%02d)", c[4], c[5]);
    notify(msg);
    done = 1;
  }
  free(kp);
  if (!done) {
    printf("game not found (start GTA VI 01.002.001 first)\n");
    notify("Clock: game not found");
  }
  return done ? 0 : 1;
}
