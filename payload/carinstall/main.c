/* VehicleMods_Cars.elf (vimod carinstall): puts modded cars on the console from car patches.
 *
 * Send it once; it stays running with a web page on port 9050 (open http://<console>:9050 on a phone):
 * the car patches in /data/vimod/cars/, Install / Remove / Delete per car, and an upload button.
 * Install (game running: its files are mounted only then) reads the stock car archive from the user's own
 * game files (levels_concat.rpf at the patch's offset), checks its sha256, applies the patch into the
 * ShadowMount+ backport path (temp file, then rename), checks the result's sha256 and lists the file in
 * ampr_emu.index with its size; installs the AMPR emulator (bundled bin/libSceAmpr.sprx) when missing.
 * Remove (game closed): index entry first, then the file. Refuses on any mismatch.
 * Sending it also does what it did before the page: installs every patch not on the console (game
 * running), and handles <car>.remove files and an "uninstall" flag file (game closed). Sent again while
 * running, it asks the running copy to do that and exits.
 * Log: /data/vimod/cars/install_log.txt, klog, notifications, the page.
 * Patch format: tools/import/make_patch.py. Build: OUT=VehicleMods_Cars sh payload/build.sh carinstall */
#include <arpa/inet.h>
#include <dirent.h>
#include <ifaddrs.h>
#include <netinet/in.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/mount.h>
#include <sys/param.h>
#include <sys/sysctl.h>
#include <sys/user.h>
#include "core.h"

#define CARS_DIR "/data/vimod/cars"
#define LOG_FILE CARS_DIR "/install_log.txt"
#define FAKELIB "/data/shadowmount/fakelib/libSceAmpr.sprx"
#define MAX_PATCHES 32

#ifndef SPRX_PATH /* the emulator to bundle; docker/build.sh passes the one it built */
#define SPRX_PATH "../../bin/libSceAmpr.sprx"
#endif
__asm__(".section .rodata\n.balign 16\n.global ampr_sprx\nampr_sprx:\n"
        ".incbin \"" SPRX_PATH "\"\n.global ampr_sprx_end\nampr_sprx_end:\n.previous\n");
extern const uint8_t ampr_sprx[], ampr_sprx_end[];
#ifndef MENU_PATH /* the menu, started before the game on a restart; docker/build.sh passes the one it built */
#define MENU_PATH "../VehicleMods_Menu.elf"
#endif
__asm__(".section .rodata\n.balign 16\n.global menu_elf\nmenu_elf:\n"
        ".incbin \"" MENU_PATH "\"\n.global menu_elf_end\nmenu_elf_end:\n.previous\n");
extern const uint8_t menu_elf[], menu_elf_end[];

typedef struct { uint32_t size, user_id, app_opt; uint64_t crash_report; uint32_t check_flag; } lnc_param_t;
int sceLncUtilLaunchApp(const char *title_id, const char **argv, lnc_param_t *param);
int sceSystemServiceGetAppIdOfRunningBigApp(void);
int sceSystemServiceKillApp(int app_id, int how, int reason, int core_dump);
int sceUserServiceInitialize(void *);
int sceUserServiceGetForegroundUser(int *);

typedef struct { char unused[45]; char message[3075]; } notify_request_t;
int sceKernelSendNotificationRequest(int, notify_request_t *, size_t, int);
int sceKernelDebugOutText(int, const char *);
int sceKernelSetProcessName(const char *);

static FILE *logf;
static void ring_add(const char *msg);
static void say(const char *fmt, ...) {
  char msg[1024];
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(msg, sizeof msg, fmt, ap);
  va_end(ap);
  printf("%s\n", msg);
  char k[1100];
  snprintf(k, sizeof k, "[vimod carinstall] %s\n", msg);
  sceKernelDebugOutText(0, k);
  if (logf) { fprintf(logf, "%s\n", msg); fflush(logf); }
  ring_add(msg);
}
static void notify(const char *fmt, ...) {
  notify_request_t req;
  memset(&req, 0, sizeof(req));
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(req.message, sizeof(req.message), fmt, ap);
  va_end(ap);
  say("%s", req.message);
  sceKernelSendNotificationRequest(0, &req, sizeof(req), 0);
}

static void own_comm(char *out, size_t cap) { /* this process's name, as other payloads see it */
  int mib[4] = {CTL_KERN, KERN_PROC, KERN_PROC_PID, getpid()};
  static char buf[8192]; /* the kernel's kinfo_proc can be bigger than the header's */
  size_t len = sizeof buf;
  snprintf(out, cap, "?");
  if (!sysctl(mib, 4, buf, &len, NULL, 0)) snprintf(out, cap, "%s", ((struct kinfo_proc *)buf)->ki_comm);
}

static int game_running(void) {
  int mib[4] = {CTL_KERN, KERN_PROC, KERN_PROC_PROC, 0};
  size_t len = 0;
  if (sysctl(mib, 4, NULL, &len, NULL, 0) || !len) return -1;
  len += len / 4;
  char *kp = malloc(len);
  if (!kp || sysctl(mib, 4, kp, &len, NULL, 0)) { free(kp); return -1; }
  size_t step = ((struct kinfo_proc *)kp)->ki_structsize;
  int found = 0;
  for (size_t i = 0; step && i < len / step; i++)
    if (!strcmp(((struct kinfo_proc *)(kp + i * step))->ki_comm, "eboot.bin")) found = 1;
  free(kp);
  return found;
}

static int mkdirs(const char *path) { /* every folder of path, not the last part */
  char p[1024];
  snprintf(p, sizeof p, "%s", path);
  for (char *s = p + 1; *s; s++) {
    if (*s != '/') continue;
    *s = 0;
    if (mkdir(p, 0777) && errno != EEXIST) return -1;
    *s = '/';
  }
  return 0;
}
static int file_size(const char *path, uint64_t *size) {
  struct stat st;
  if (stat(path, &st) || !S_ISREG(st.st_mode)) return -1;
  *size = (uint64_t)st.st_size;
  return 0;
}
static int ends_with(const char *s, const char *end) {
  size_t a = strlen(s), b = strlen(end);
  return a > b && !strcmp(s + a - b, end);
}

/* ---- index: build one from the game's files when the console has none -------------------- */
static int walk(index_t *x, const char *root, const char *rel) {
  char dir[1024];
  snprintf(dir, sizeof dir, "%s%s", root, rel);
  DIR *d = opendir(dir);
  if (!d) return -1;
  struct dirent *e;
  int rc = 0;
  while (!rc && (e = readdir(d))) {
    if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
    char sub[1024], full[1024];
    snprintf(sub, sizeof sub, "%s/%s", rel, e->d_name);
    snprintf(full, sizeof full, "%s%s", root, sub);
    struct stat st;
    if (lstat(full, &st)) continue;
    if (S_ISDIR(st.st_mode)) {
      rc = walk(x, root, sub);
    } else if (S_ISREG(st.st_mode)) {
      char ip[1100];
      snprintf(ip, sizeof ip, "/app0%s", sub);
      if (!strcasecmp(ip, "/app0/ampr_commands.bin") || !strcasecmp(ip, "/app0/apr_emu.log")) continue;
      rc = index_add(x, ip, (uint64_t)st.st_size, (int64_t)st.st_mtime);
    }
  }
  closedir(d);
  return rc;
}

static int index_path(const patch_t *p, char *out, size_t n) {
  return snprintf(out, n, "/data/homebrew/backports/%s/ampr_emu.index", p->title_id) >= (int)n;
}
static void backport_path(const patch_t *p, char *out, size_t n) {
  snprintf(out, n, "/data/homebrew/backports/%s/%s", p->title_id, p->app0_path);
}

/* Lists the patch's archive in the index with its size (entry != NULL) or drops it. */
static int index_set(const patch_t *p, const char *root, int add) {
  char idx[512], entry[512];
  index_path(p, idx, sizeof idx);
  snprintf(entry, sizeof entry, "/app0/%s", p->app0_path);
  index_t x;
  int rc = index_load(idx, &x);
  if (rc == -1 && add) {
    if (!root) { say("no index and no game folder to build one"); return -1; }
    notify("Building the file index from %s (once)", root);
    memset(&x, 0, sizeof x);
    if (walk(&x, root, "") || x.n < 10) { say("could not list the game's files (%zu)", x.n); index_free(&x); return -1; }
    say("listed %zu game files", x.n);
  } else if (rc == -1) {
    say("no index: nothing to remove");
    return 0;
  } else if (rc) {
    say("cannot read %s (%d)", idx, rc);
    return -1;
  }
  long k = index_find(&x, entry);
  if (add && k >= 0 && x.rows[k].size == p->result_size) {
    say("index already lists %s (%llu bytes)", entry, (unsigned long long)p->result_size);
    index_free(&x);
    return 0;
  }
  if (!add && k < 0) {
    say("index does not list %s", entry);
    index_free(&x);
    return 0;
  }
  if (k >= 0) index_remove(&x, k);
  if (add && index_add(&x, entry, p->result_size, 0)) { index_free(&x); return -1; }
  if (mkdirs(idx) || index_save(&x, idx)) { say("cannot write %s", idx); index_free(&x); return -1; }
  say("index: %s %s, %zu files", add ? "listed" : "removed", entry, x.n);
  index_free(&x);
  return 0;
}

/* ---- the game's files ----------------------------------------------------------------------- */
static const char *ROOTS[] = {"/mnt/sandbox/%s_000/app0", "/mnt/sandbox/pfsmnt/%s-app0-patch0-union",
                              "/mnt/sandbox/pfsmnt/%s-app0"};
#define NROOTS (sizeof ROOTS / sizeof ROOTS[0])

static uint64_t last_pct;
static void progress(uint64_t done, uint64_t total) {
  uint64_t pct = done * 100 / total;
  if (pct / 25 != last_pct / 25) say("  %llu%%", (unsigned long long)pct);
  last_pct = pct;
}

/* Install without restart: write src over dst in place, only the 1 MiB blocks that differ, so a
 * reader that keeps dst open sees the new bytes. Same size only. Returns blocks written, or -1. */
static long inplace_copy(const char *src, const char *dst, uint64_t size) {
  int in = open(src, O_RDONLY), out = open(dst, O_RDWR);
  uint8_t *a = malloc(1u << 20), *b = malloc(1u << 20);
  long n = 0;
  if (in < 0 || out < 0 || !a || !b) n = -1;
  for (uint64_t pos = 0; n >= 0 && pos < size; pos += 1u << 20) {
    size_t take = size - pos < (1u << 20) ? (size_t)(size - pos) : (1u << 20);
    if (read_full(in, a, take, pos) || read_full(out, b, take, pos)) { n = -1; break; }
    if (!memcmp(a, b, take)) continue;
    if (pwrite(out, a, take, (off_t)pos) != (ssize_t)take) { n = -1; break; }
    n++;
  }
  if (n >= 0 && fsync(out)) n = -1;
  if (in >= 0) close(in);
  if (out >= 0) close(out);
  free(a);
  free(b);
  return n;
}

static int live_install; /* install_file: write in place (donor already served), no restart */

static int install_one(const patch_t *p, char *used_root, size_t rootlen) {
  char dst[1024], tmp[1100];
  backport_path(p, dst, sizeof dst);
  snprintf(tmp, sizeof tmp, "%s.vmtmp", dst);
  uint64_t have;
  if (!file_size(dst, &have) && have == p->result_size) {
    uint8_t d[32];
    int fd = open(dst, O_RDONLY);
    int same = fd >= 0 && !sha256_fd(fd, 0, have, d) && !memcmp(d, p->result_sha, 32);
    if (fd >= 0) close(fd);
    if (same) {
      say("%s: already on the console (sha256 matches)", p->car);
      return 0;
    }
  }
  struct statfs sf;
  if (!statfs("/data", &sf) && (uint64_t)sf.f_bavail * sf.f_bsize < p->result_size + (64u << 20)) {
    notify("Cars: not enough free space for %s (%llu MB needed)", p->car,
           (unsigned long long)(p->result_size >> 20) + 64);
    return -1;
  }
  int tried = 0;
  for (size_t i = 0; i < NROOTS; i++) {
    char root[256], src[600];
    snprintf(root, sizeof root, ROOTS[i], p->title_id);
    snprintf(src, sizeof src, "%s/%s", root, p->container);
    uint64_t csize;
    if (file_size(src, &csize) || csize < p->offset + p->stock_size) continue;
    tried++;
    say("%s: reading the stock archive from %s at %llu", p->car, src, (unsigned long long)p->offset);
    int in = open(src, O_RDONLY);
    if (in < 0) { say("  cannot open (%d)", errno); continue; }
    if (mkdirs(dst)) { close(in); notify("Cars: cannot make the folder for %s", dst); return -1; }
    int out = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (out < 0) { close(in); notify("Cars: cannot write %s (%d)", tmp, errno); return -1; }
    const char *why = "";
    last_pct = 0;
    int rc = patch_apply_fd(p, in, p->offset, out, &why, progress);
    close(in);
    if (!rc && fsync(out)) { rc = -1; why = "cannot flush the file"; }
    close(out);
    if (rc) {
      unlink(tmp);
      say("  %s", why);
      if (rc == -2) continue; /* this copy is not the stock archive: try the next place */
      notify("Cars: %s not installed: %s", p->car, why);
      return -1;
    }
    uint64_t old;
    if (live_install && !file_size(dst, &old) && old == p->result_size) {
      long blocks = inplace_copy(tmp, dst, p->result_size);
      unlink(tmp);
      uint8_t d[32];
      int fd = open(dst, O_RDONLY);
      int good = blocks >= 0 && fd >= 0 && !sha256_fd(fd, 0, p->result_size, d) && !memcmp(d, p->result_sha, 32);
      if (fd >= 0) close(fd);
      if (!good) { notify("Cars: writing in place failed: restart the game, then install again"); return -1; }
      say("%s: written in place, %ld MiB blocks changed (no restart)", p->car, blocks);
    } else if (rename(tmp, dst)) { unlink(tmp); notify("Cars: cannot rename to %s (%d)", dst, errno); return -1; }
    snprintf(used_root, rootlen, "%s", root);
    char hx[65];
    hex32(p->result_sha, hx);
    say("%s: written to %s, result sha256 %s matches", p->car, dst, hx);
    return 0;
  }
  notify(tried ? "Cars: %s not installed: the game's archive is not the one the patch was made for "
                 "(game %s %s needed)"
               : "Cars: %s not installed: game files not found (%s %s installed?)",
         p->car, p->title_id, p->version);
  return -1;
}

/* Put the stock car back without a restart: copy the stock archive out of the game's files (game running)
 * into the backport in place, so the donor stays in the emulator's list and keeps being served (now stock).
 * 0 = done, 1 = cannot here (game files not mounted, or no backport), -1 = failed. */
static int stock_inplace(const patch_t *p) {
  char dst[1024], tmp[1100];
  uint64_t have;
  backport_path(p, dst, sizeof dst);
  if (file_size(dst, &have) || have != p->stock_size) return 1;
  snprintf(tmp, sizeof tmp, "%s.vmtmp", dst);
  for (size_t i = 0; i < NROOTS; i++) {
    char root[256], src[600];
    uint64_t csize;
    snprintf(root, sizeof root, ROOTS[i], p->title_id);
    snprintf(src, sizeof src, "%s/%s", root, p->container);
    if (file_size(src, &csize) || csize < p->offset + p->stock_size) continue;
    int in = open(src, O_RDONLY), out = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    uint8_t *buf = malloc(4u << 20);
    sha256_t sh;
    sha256_init(&sh);
    int bad = in < 0 || out < 0 || !buf;
    for (uint64_t pos = 0; !bad && pos < p->stock_size;) {
      size_t take = p->stock_size - pos < (4u << 20) ? (size_t)(p->stock_size - pos) : (4u << 20);
      bad = read_full(in, buf, take, p->offset + pos) || write_full(out, buf, take);
      sha256_update(&sh, buf, take);
      pos += take;
    }
    free(buf);
    if (in >= 0) close(in);
    if (out >= 0) close(out);
    uint8_t d[32];
    sha256_final(&sh, d);
    if (bad || memcmp(d, p->stock_sha, 32)) { unlink(tmp); say("  %s: not the stock archive here", src); continue; }
    long blocks = inplace_copy(tmp, dst, p->stock_size);
    unlink(tmp);
    int fd = open(dst, O_RDONLY);
    int good = blocks >= 0 && fd >= 0 && !sha256_fd(fd, 0, p->stock_size, d) && !memcmp(d, p->stock_sha, 32);
    if (fd >= 0) close(fd);
    if (!good) { notify("Cars: writing the stock car failed: restart the game"); return -1; }
    say("%s: stock car written in place, %ld MiB blocks changed (no restart)", p->car, blocks);
    return 0;
  }
  return 1;
}

static int remove_one(const patch_t *p) {
  char dst[1024];
  backport_path(p, dst, sizeof dst);
  if (index_set(p, NULL, 0)) { notify("Cars: cannot update the index, %s left in place", p->car); return -1; }
  uint64_t have;
  if (file_size(dst, &have)) { say("%s: no file at %s (stock already)", p->car, dst); return 0; }
  if (unlink(dst)) { notify("Cars: cannot delete %s (%d)", dst, errno); return -1; }
  say("%s: deleted %s", p->car, dst);
  return 0;
}

static int ensure_emulator(void) {
  uint64_t have;
  if (!file_size(FAKELIB, &have) && have) { say("AMPR emulator present (%llu bytes)", (unsigned long long)have); return 0; }
  struct stat st;
  if (stat("/data/shadowmount", &st)) notify("Cars: /data/shadowmount not found: is ShadowMount+ installed?");
  size_t n = (size_t)(ampr_sprx_end - ampr_sprx);
  char tmp[256];
  snprintf(tmp, sizeof tmp, "%s.vmtmp", FAKELIB);
  if (mkdirs(FAKELIB)) return -1;
  /* the game's loader refuses a library without the execute bit ("mount flag / attribute error") */
  int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0777);
  int rc = fd < 0 || fchmod(fd, 0777) || write_full(fd, ampr_sprx, n) || fsync(fd) ? -1 : 0;
  if (fd >= 0) close(fd);
  if (!rc && rename(tmp, FAKELIB)) rc = -1;
  if (!rc && chmod(FAKELIB, 0777)) rc = -1;
  if (rc) { unlink(tmp); notify("Cars: cannot install the AMPR emulator"); return -1; }
  notify("Cars: AMPR emulator installed (%zu bytes)", n);
  return 0;
}

/* ---- the car list ----------------------------------------------------------------------------- */
typedef struct {
  char file[128];   /* name in CARS_DIR */
  int ok;           /* header readable */
  char why[96];
  patch_t h;        /* header fields only (raw/ranges unused) */
  int remove;       /* a .remove file */
} entry_t;

/* reads only the header of a patch (cheap enough to do on every page refresh) */
static int head_load(const char *path, patch_t *p, const char **why) {
  memset(p, 0, sizeof(*p));
  uint8_t r[2048];
  int fd = open(path, O_RDONLY);
  if (fd < 0) { *why = "cannot open"; return -1; }
  ssize_t n = read(fd, r, sizeof r);
  close(fd);
  if (n < PATCH_HEAD || memcmp(r, "VIMODPT1", 8)) { *why = "not a car patch"; return -1; }
  if (le32(r + 8) != 1) { *why = "patch format version is not 1"; return -1; }
  p->stock_size = le64(r + 16);
  p->result_size = le64(r + 24);
  memcpy(p->stock_sha, r + 32, 32);
  memcpy(p->result_sha, r + 64, 32);
  p->offset = le64(r + 96);
  p->count = le32(r + 104);
  char *dst[6] = {p->app0_path, p->container, p->car, p->donor, p->title_id, p->version};
  size_t cap[6] = {sizeof p->app0_path, sizeof p->container, sizeof p->car, sizeof p->donor,
                   sizeof p->title_id, sizeof p->version};
  size_t pos = PATCH_HEAD;
  for (int i = 0; i < 6; i++) {
    unsigned k = le16(r + 108 + 2 * i);
    if (k >= cap[i] || pos + k > (size_t)n) { *why = "bad header"; return -1; }
    memcpy(dst[i], r + pos, k);
    dst[i][k] = 0;
    pos += k;
  }
  return 0;
}

static int list_cars(entry_t *out, int max) {
  int n = 0;
  DIR *d = opendir(CARS_DIR);
  struct dirent *e;
  while (d && (e = readdir(d)) && n < max) {
    int rm = ends_with(e->d_name, ".remove");
    if (!rm && !ends_with(e->d_name, ".vmpatch")) continue;
    entry_t *x = &out[n++];
    memset(x, 0, sizeof *x);
    snprintf(x->file, sizeof x->file, "%s", e->d_name);
    x->remove = rm;
    char path[512];
    snprintf(path, sizeof path, "%s/%s", CARS_DIR, e->d_name);
    const char *why = "";
    x->ok = !head_load(path, &x->h, &why);
    if (!x->ok) snprintf(x->why, sizeof x->why, "%s", why);
  }
  if (d) closedir(d);
  return n;
}

/* What is on the console for an archive: sha256 of the backport, cached by its size and mtime. */
typedef struct { char path[512]; uint64_t size; int64_t mtime; uint8_t sha[32]; int valid; } shacache_t;
static shacache_t cache[MAX_PATCHES];
static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;

/* 1 = this car is on the console, 0 = the stock car, 2 = another car, -1 = not checked yet */
static int car_state(const patch_t *p) {
  char dst[1024];
  backport_path(p, dst, sizeof dst);
  struct stat st;
  if (stat(dst, &st)) return 0;
  int r = -1;
  pthread_mutex_lock(&mu);
  for (int i = 0; i < MAX_PATCHES; i++)
    if (cache[i].valid && !strcmp(cache[i].path, dst) && cache[i].size == (uint64_t)st.st_size &&
        cache[i].mtime == (int64_t)st.st_mtime)
      r = !memcmp(cache[i].sha, p->result_sha, 32) ? 1 : !memcmp(cache[i].sha, p->stock_sha, 32) ? 0 : 2;
  pthread_mutex_unlock(&mu);
  return r;
}
static void cache_refresh(void) { /* worker thread: hash backports the cache does not know */
  entry_t es[MAX_PATCHES];
  int n = list_cars(es, MAX_PATCHES);
  for (int i = 0; i < n; i++) {
    if (!es[i].ok || car_state(&es[i].h) != -1) continue;
    char dst[1024];
    backport_path(&es[i].h, dst, sizeof dst);
    struct stat st;
    if (stat(dst, &st)) continue;
    uint8_t d[32];
    int fd = open(dst, O_RDONLY);
    if (fd < 0) continue;
    int bad = sha256_fd(fd, 0, (uint64_t)st.st_size, d);
    close(fd);
    if (bad) continue;
    pthread_mutex_lock(&mu);
    int slot = 0;
    for (int k = 0; k < MAX_PATCHES; k++)
      if (!cache[k].valid || !strcmp(cache[k].path, dst)) { slot = k; break; }
    snprintf(cache[slot].path, sizeof cache[slot].path, "%s", dst);
    cache[slot].size = (uint64_t)st.st_size;
    cache[slot].mtime = (int64_t)st.st_mtime;
    memcpy(cache[slot].sha, d, 32);
    cache[slot].valid = 1;
    pthread_mutex_unlock(&mu);
  }
}

static char busy_text[160];
/* ---- restarting the game -------------------------------------------------------------------- */
static int game_pid(void) {
  int mib[4] = {CTL_KERN, KERN_PROC, KERN_PROC_PROC, 0};
  size_t len = 0;
  if (sysctl(mib, 4, NULL, &len, NULL, 0) || !len) return -1;
  len += len / 4;
  char *kp = malloc(len);
  if (!kp || sysctl(mib, 4, kp, &len, NULL, 0)) { free(kp); return -1; }
  size_t step = ((struct kinfo_proc *)kp)->ki_structsize;
  int pid = 0;
  for (size_t i = 0; step && i < len / step; i++)
    if (!strcmp(((struct kinfo_proc *)(kp + i * step))->ki_comm, "eboot.bin")) pid = ((struct kinfo_proc *)(kp + i * step))->ki_pid;
  free(kp);
  return pid;
}

/* hands the bundled menu to the console's ELF loader (port 9021), as sending it from a PC does */
static int start_menu(void) {
  int s = socket(AF_INET, SOCK_STREAM, 0);
  struct sockaddr_in a = {0};
  a.sin_family = AF_INET;
  a.sin_port = htons(9021);
  a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  if (s < 0 || connect(s, (struct sockaddr *)&a, sizeof a)) {
    if (s >= 0) close(s);
    say("menu: the ELF loader does not answer on port 9021");
    return -1;
  }
  size_t n = (size_t)(menu_elf_end - menu_elf);
  for (size_t put = 0; put < n;) {
    ssize_t k = send(s, menu_elf + put, n - put, 0);
    if (k <= 0) { close(s); say("menu: send failed"); return -1; }
    put += (size_t)k;
  }
  shutdown(s, SHUT_WR);
  close(s);
  say("menu sent to the ELF loader (%zu bytes)", n);
  return 0;
}

static int close_game(void) {
  int pid = game_pid();
  if (pid <= 0) return 0;
  snprintf(busy_text, sizeof busy_text, "Closing GTA VI");
  int app = sceSystemServiceGetAppIdOfRunningBigApp();
  int rc = app > 0 ? sceSystemServiceKillApp(app, -1, 0, 0) : -1;
  say("closing the game: app id 0x%x, kill rc 0x%x", app, rc);
  for (int i = 0; i < 300 && game_pid() > 0; i++) usleep(100000);
  if (game_pid() > 0) { say("still running after 30 s: SIGKILL %d", pid); kill(pid, SIGKILL); }
  for (int i = 0; i < 100 && game_pid() > 0; i++) usleep(100000);
  if (game_pid() > 0) { notify("Cars: could not close GTA VI"); return -1; }
  sleep(2);
  return 0;
}

/* start the menu, then GTA VI (the menu patches the game as it starts) */
static int launch_game(const char *title_id) {
  snprintf(busy_text, sizeof busy_text, "Starting GTA VI");
  start_menu();
  sleep(3);
  int user = -1;
  sceUserServiceInitialize(NULL);
  sceUserServiceGetForegroundUser(&user);
  lnc_param_t prm = {sizeof prm, (uint32_t)user, 0, 0, 0};
  int rc = sceLncUtilLaunchApp(title_id, NULL, &prm);
  say("launching %s for user 0x%x: rc 0x%x", title_id, user, rc);
  for (int i = 0; i < 300 && game_pid() <= 0; i++) usleep(100000);
  if (game_pid() <= 0) { notify("Cars: GTA VI did not start (0x%x): start it from the home screen", rc); return -1; }
  return 0;
}

static int restart_game(const char *title_id) {
  if (close_game() || launch_game(title_id)) return -1;
  notify("Cars: GTA VI restarted");
  return 0;
}

/* after a launch: wait until the game's files are mounted (needed to read the stock archive) */
static int wait_game_files(const patch_t *p) {
  snprintf(busy_text, sizeof busy_text, "Waiting for the game's files");
  for (int t = 0; t < 120; t++) {
    for (size_t i = 0; i < NROOTS; i++) {
      char root[256], src[600];
      uint64_t size;
      snprintf(root, sizeof root, ROOTS[i], p->title_id);
      snprintf(src, sizeof src, "%s/%s", root, p->container);
      if (!file_size(src, &size) && size >= p->offset + p->stock_size) return 0;
    }
    sleep(1);
  }
  notify("Cars: the game's files did not appear within 2 minutes");
  return -1;
}

/* ---- jobs (one at a time, on a worker thread) -------------------------------------------------- */
enum { JOB_NONE, JOB_AUTORUN, JOB_INSTALL, JOB_REMOVE, JOB_REFRESH, JOB_RESTART, JOB_CLOSE };
static volatile int job = JOB_NONE, busy = 0, quitting = 0;
static char job_file[128];
static pthread_cond_t job_cv = PTHREAD_COND_INITIALIZER;

static char ring[48][200];
static int ring_n = 0;
static void ring_add(const char *msg) {
  pthread_mutex_lock(&mu);
  snprintf(ring[ring_n % 48], sizeof ring[0], "%s", msg);
  ring_n++;
  pthread_mutex_unlock(&mu);
}

static int load_full(const char *file, patch_t *p) {
  char path[512];
  snprintf(path, sizeof path, "%s/%s", CARS_DIR, file);
  const char *why = "";
  if (patch_load(path, p, &why)) { notify("Cars: %s: %s", file, why); patch_free(p); return -1; }
  return 0;
}

/* The emulator reads its file list at game start and then streams a donor's file as the game asks: a donor
 * it already serves takes a new car in place, without a restart (seen 2026-12-22: Firebird -> i8). */
static int served_now(const patch_t *p) {
  char idx[512], entry[512], dst[1024];
  index_t x;
  uint64_t have;
  index_path(p, idx, sizeof idx);
  snprintf(entry, sizeof entry, "/app0/%s", p->app0_path);
  backport_path(p, dst, sizeof dst);
  long k = -1;
  if (!index_load(idx, &x)) {
    k = index_find(&x, entry);
    if (k >= 0 && x.rows[k].size != p->result_size) k = -1;
    index_free(&x);
  }
  uint64_t emu;
  return k >= 0 && !file_size(dst, &have) && have == p->result_size && !file_size(FAKELIB, &emu) && emu;
}

/* 0: nothing to do (already on), 1: written, the game must restart, 2: written in place, no restart */
static int install_file(const char *file) {
  patch_t p;
  if (load_full(file, &p)) return -1;
  /* the game's files can only be read while it runs: start it if needed */
  if (game_running() <= 0) {
    notify("Cars: starting GTA VI to read its files...");
    if (launch_game(p.title_id) || wait_game_files(&p)) { patch_free(&p); return -1; }
  }
  /* decided with the game running: its emulator has read the list this session */
  live_install = served_now(&p);
  notify("Cars: installing %s on %s...", p.car, p.donor);
  snprintf(busy_text, sizeof busy_text, "Installing %s", p.car);
  char used[256] = "";
  int rc = install_one(&p, used, sizeof used);
  int wrote = !rc && used[0]; /* install_one names the game folder only when it wrote the file */
  if (!rc && !used[0]) /* already on the console: a game folder in case the index must be built */
    for (size_t r = 0; r < NROOTS && !used[0]; r++) {
      char c[256];
      struct stat st;
      snprintf(c, sizeof c, ROOTS[r], p.title_id);
      if (!stat(c, &st)) snprintf(used, sizeof used, "%s", c);
    }
  if (!rc && index_set(&p, used[0] ? used : NULL, 1)) {
    notify("Cars: %s written but the index was not updated", p.car);
    rc = -1;
  }
  if (!rc && ensure_emulator()) rc = -1;
  if (!rc) notify("Cars: %s installed", p.car);
  int live = live_install;
  live_install = 0;
  patch_free(&p);
  return rc ? -1 : !wrote ? 0 : live ? 2 : 1;
}

static int remove_file(const char *file) {
  patch_t p;
  if (load_full(file, &p)) return -1;
  snprintf(busy_text, sizeof busy_text, "Removing %s", p.car);
  int was_running = game_running() > 0;
  if (was_running && served_now(&p)) { /* write the stock car into the served copy: no restart */
    int r = stock_inplace(&p);
    if (r == 0) {
      notify("Cars: stock car back for %s (%s), no restart. Get away from that car, then spawn it", p.car, p.donor);
      patch_free(&p);
      return 0;
    }
    if (r < 0) { patch_free(&p); return -1; }
  }
  /* else drop the copy: a listed file that disappears in play crashes the game, so close it first */
  if (was_running && close_game()) { patch_free(&p); return -1; }
  int rc = remove_one(&p);
  if (!rc) notify("Cars: stock car back for %s (%s)", p.car, p.donor);
  if (was_running) launch_game(p.title_id);
  patch_free(&p);
  return rc;
}

/* What sending the ELF did before the web page: install every patch that is not on the console (game
 * running), and handle .remove files and the "uninstall" flag (game closed). Quiet when nothing to do. */
static void autorun(void) {
  entry_t es[MAX_PATCHES];
  int n = list_cars(es, MAX_PATCHES), running = game_running();
  struct stat st;
  int uninstall = !stat(CARS_DIR "/uninstall", &st) || !stat(CARS_DIR "/uninstall.txt", &st);
  /* two patches for one donor: sending the ELF can't choose, so it leaves both alone (pick one on the page) */
  int clash[MAX_PATCHES] = {0};
  for (int i = 0; i < n; i++)
    for (int j = i + 1; j < n; j++)
      if (es[i].ok && es[j].ok && !es[i].remove && !es[j].remove && !strcmp(es[i].h.app0_path, es[j].h.app0_path))
        clash[i] = clash[j] = 1;
  for (int i = 0; i < n; i++) {
    if (clash[i]) continue;
    if (!es[i].ok) { notify("Cars: %s: %s", es[i].file, es[i].why); continue; }
    int st_ = car_state(&es[i].h);
    if (uninstall || es[i].remove) {
      if (st_ != 0 && !running) remove_file(es[i].file);
      else if (st_ != 0) notify("Cars: close GTA VI first to put the stock car back");
    } else if (st_ != 1 && running) {
      install_file(es[i].file);
    }
  }
}

static void *worker(void *arg) {
  (void)arg;
  for (;;) {
    pthread_mutex_lock(&mu);
    while (job == JOB_NONE && !quitting) pthread_cond_wait(&job_cv, &mu);
    if (quitting) { pthread_mutex_unlock(&mu); return NULL; }
    int j = job;
    char file[128];
    snprintf(file, sizeof file, "%s", job_file);
    busy = 1;
    snprintf(busy_text, sizeof busy_text, "Checking the cars on the console");
    pthread_mutex_unlock(&mu);
    if (j != JOB_REFRESH) cache_refresh();
    if (j == JOB_AUTORUN) autorun();
    else if (j == JOB_INSTALL) {
      int r = install_file(file);
      if (r == 1) { cache_refresh(); restart_game("PPSA38500"); }
      if (r == 2) notify("Cars: ready without a restart. Get away from that car (so the game unloads it), then spawn it");
    }
    else if (j == JOB_REMOVE) remove_file(file);
    else if (j == JOB_RESTART) restart_game("PPSA38500");
    else if (j == JOB_CLOSE && !close_game()) notify("Cars: GTA VI closed");
    snprintf(busy_text, sizeof busy_text, "Checking the cars on the console");
    cache_refresh();
    pthread_mutex_lock(&mu);
    job = JOB_NONE;
    busy = 0;
    pthread_mutex_unlock(&mu);
  }
}
static int start_job(int j, const char *file) {
  pthread_mutex_lock(&mu);
  int ok = !busy && job == JOB_NONE;
  if (ok) {
    job = j;
    snprintf(job_file, sizeof job_file, "%s", file ? file : "");
    pthread_cond_signal(&job_cv);
  }
  pthread_mutex_unlock(&mu);
  return ok;
}

/* ---- HTTP ------------------------------------------------------------------------------------- */
#define PORT 9050
#define MAX_UPLOAD (64u << 20)

static const char PAGE[] =
#include "page.h"
    ;

static void send_all(int s, const char *b, size_t n) {
  while (n) {
    ssize_t k = send(s, b, n, 0);
    if (k <= 0) return;
    b += k;
    n -= (size_t)k;
  }
}
static void reply(int s, int code, const char *type, const char *body, size_t n) {
  char h[256];
  int k = snprintf(h, sizeof h,
                   "HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %zu\r\nCache-Control: no-store\r\n"
                   "Connection: close\r\n\r\n",
                   code, code == 200 ? "OK" : code == 409 ? "Conflict" : code == 404 ? "Not Found" : "Bad Request",
                   type, n);
  send_all(s, h, (size_t)k);
  send_all(s, body, n);
}
static void reply_json(int s, int code, const char *json) { reply(s, code, "application/json", json, strlen(json)); }

static void jesc(char *out, size_t cap, const char *in) { /* JSON string body */
  size_t o = 0;
  for (; *in && o + 7 < cap; in++) {
    unsigned char c = (unsigned char)*in;
    if (c == '"' || c == '\\') { out[o++] = '\\'; out[o++] = (char)c; }
    else if (c < 0x20) o += (size_t)snprintf(out + o, cap - o, "\\u%04x", c);
    else out[o++] = (char)c;
  }
  out[o] = 0;
}

static int good_name(const char *f) { /* a file name in CARS_DIR: letters, digits, . _ - */
  if (!*f || *f == '.' || strlen(f) > 100) return 0;
  for (const char *c = f; *c; c++)
    if (!((*c >= 'a' && *c <= 'z') || (*c >= 'A' && *c <= 'Z') || (*c >= '0' && *c <= '9') || *c == '.' ||
          *c == '_' || *c == '-'))
      return 0;
  return ends_with(f, ".vmpatch") || ends_with(f, ".remove");
}

static int port_open(int port) { /* something listens on 127.0.0.1:port */
  int s = socket(AF_INET, SOCK_STREAM, 0);
  struct sockaddr_in a = {0};
  a.sin_family = AF_INET;
  a.sin_port = htons((uint16_t)port);
  a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  int ok = s >= 0 && !connect(s, (struct sockaddr *)&a, sizeof a);
  if (s >= 0) close(s);
  return ok;
}

/* The checklist on the page: what the console needs. 1 ok, 0 missing, 2 fine for now (done later by itself). */
static size_t checks_json(char *out, size_t cap, int running) {
  struct stat st;
  struct statfs sf;
  uint64_t size = 0;
  int sm = !stat("/data/shadowmount", &st);
  int sm_up = port_open(10101);
  int game = !stat("/user/app/PPSA38500", &st);
  int emu = !file_size(FAKELIB, &size) && size;
  int idx = !file_size("/data/homebrew/backports/PPSA38500/ampr_emu.index", &size);
  uint64_t free_mb = !statfs("/data", &sf) ? (uint64_t)sf.f_bavail * sf.f_bsize >> 20 : 0;
  int menu = running > 0 && port_open(9045);
  struct { const char *name; int ok; const char *hint; } c[] = {
    {"ShadowMount+ installed", sm, "Install ShadowMount+ (it serves the cars to the game)."},
    {"ShadowMount+ running", sm_up ? 1 : 0, "Start ShadowMount+ (load its payload), then restart the game."},
    {"GTA VI installed (PPSA38500)", game, "Install GTA VI 01.002.001."},
    {"AMPR emulator", emu ? 1 : 2, "Installed with your first car; then restart the game once."},
    {"Game file index", idx ? 1 : 2, "Made with your first car."},
    {"Free space (1 GB per car)", free_mb >= 1024 ? 1 : 0, "Free up space on the console."},
    {"Mod menu", menu ? 1 : 2, running > 0 ? "Starts about a minute after the game. If not: tap Restart GTA VI."
                                           : "Starts with the game (Install and Restart start it for you)."},
  };
  size_t o = 0;
  for (size_t i = 0; i < sizeof c / sizeof c[0] && o < cap - 300; i++)
    o += (size_t)snprintf(out + o, cap - o, "%s{\"name\":\"%s\",\"ok\":%d,\"hint\":\"%s\"}", i ? "," : "",
                          c[i].name, c[i].ok, c[i].ok == 1 ? "" : c[i].hint);
  o += (size_t)snprintf(out + o, cap - o, "],\"free_mb\":%llu", (unsigned long long)free_mb);
  return o;
}

static void state_json(int s) {
  static char out[65536];
  entry_t es[MAX_PATCHES];
  int n = list_cars(es, MAX_PATCHES);
  int running = game_running();
  uint64_t emu = 0;
  int has_emu = !file_size(FAKELIB, &emu) && emu;
  char bt[400];
  jesc(bt, sizeof bt, busy_text);
  char comm[64];
  own_comm(comm, sizeof comm);
  size_t o = (size_t)snprintf(out, sizeof out, "{\"comm\":\"%s\",\"game\":%d,\"busy\":%d,\"busy_text\":\"%s\",\"emulator\":%d,\"cars\":[",
                              comm, running, busy, busy ? bt : "", has_emu);
  for (int i = 0; i < n && o < sizeof out - 2048; i++) {
    char f[300], car[200], donor[200], why[200], arc[600], ver[64];
    jesc(f, sizeof f, es[i].file);
    jesc(car, sizeof car, es[i].h.car);
    jesc(donor, sizeof donor, es[i].h.donor);
    jesc(why, sizeof why, es[i].why);
    jesc(arc, sizeof arc, es[i].h.app0_path);
    jesc(ver, sizeof ver, es[i].h.version);
    o += (size_t)snprintf(out + o, sizeof out - o,
                          "%s{\"file\":\"%s\",\"ok\":%d,\"why\":\"%s\",\"car\":\"%s\",\"donor\":\"%s\",\"archive\":\"%s\","
                          "\"version\":\"%s\",\"remove\":%d,\"state\":%d}",
                          i ? "," : "", f, es[i].ok, why, car, donor, arc, ver, es[i].remove,
                          es[i].ok ? car_state(&es[i].h) : -1);
  }
  o += (size_t)snprintf(out + o, sizeof out - o, "],\"checks\":[");
  o += checks_json(out + o, sizeof out - o, running);
  o += (size_t)snprintf(out + o, sizeof out - o, ",\"log\":[");
  pthread_mutex_lock(&mu);
  int first = ring_n > 48 ? ring_n - 48 : 0;
  for (int i = first; i < ring_n && o < sizeof out - 512; i++) {
    char l[420];
    jesc(l, sizeof l, ring[i % 48]);
    o += (size_t)snprintf(out + o, sizeof out - o, "%s\"%s\"", i > first ? "," : "", l);
  }
  pthread_mutex_unlock(&mu);
  snprintf(out + o, sizeof out - o, "]}");
  reply_json(s, 200, out);
}

/* body already partly in buf (have bytes); streams the rest into CARS_DIR/<name>, checking the patch */
static void upload(int s, const char *name, size_t len, const char *buf, size_t have) {
  if (!good_name(name) || !ends_with(name, ".vmpatch")) { reply_json(s, 400, "{\"error\":\"the file must be a .vmpatch\"}"); return; }
  if (!len || len > MAX_UPLOAD) { reply_json(s, 400, "{\"error\":\"empty or too big for a car patch\"}"); return; }
  char tmp[512], dst[512];
  snprintf(tmp, sizeof tmp, "%s/.upload.vmtmp", CARS_DIR);
  snprintf(dst, sizeof dst, "%s/%s", CARS_DIR, name);
  int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0666);
  if (fd < 0) { reply_json(s, 400, "{\"error\":\"cannot write on the console\"}"); return; }
  size_t got = 0;
  int bad = 0;
  if (have) { size_t k = have > len ? len : have; bad |= write_full(fd, (const uint8_t *)buf, k); got += k; }
  char b[65536];
  while (!bad && got < len) {
    ssize_t k = recv(s, b, sizeof b < len - got ? sizeof b : len - got, 0);
    if (k <= 0) { bad = 1; break; }
    bad |= write_full(fd, (const uint8_t *)b, (size_t)k);
    got += (size_t)k;
  }
  close(fd);
  patch_t p;
  const char *why = "upload cut off";
  if (bad || patch_load(tmp, &p, &why)) {
    unlink(tmp);
    char j[200];
    snprintf(j, sizeof j, "{\"error\":\"%s\"}", why);
    reply_json(s, 400, j);
    return;
  }
  say("uploaded %s: %s on %s (%zu bytes)", name, p.car, p.donor, len);
  patch_free(&p);
  if (rename(tmp, dst)) { unlink(tmp); reply_json(s, 400, "{\"error\":\"cannot save it\"}"); return; }
  start_job(JOB_REFRESH, NULL); /* see what is on the console for its donor (when busy, the job's end does it) */
  reply_json(s, 200, "{\"ok\":1}");
}

static const char *query(const char *path, const char *key, char *out, size_t cap) {
  const char *q = strchr(path, '?');
  out[0] = 0;
  size_t kl = strlen(key);
  for (q = q ? q + 1 : NULL; q && *q;) {
    if (!strncmp(q, key, kl) && q[kl] == '=') {
      size_t o = 0;
      for (const char *v = q + kl + 1; *v && *v != '&' && o + 1 < cap; v++) {
        if (*v == '%' && v[1] && v[2]) { char h[3] = {v[1], v[2], 0}; out[o++] = (char)strtol(h, NULL, 16); v += 2; }
        else out[o++] = *v == '+' ? ' ' : *v;
      }
      out[o] = 0;
      return out;
    }
    q = strchr(q, '&');
    if (q) q++;
  }
  return out;
}

static int menu_cmd(const char *cmd, char *out, size_t cap);
static void handle(int s) {
  char buf[8192];
  size_t n = 0;
  char *end = NULL;
  while (n < sizeof buf - 1) {
    ssize_t k = recv(s, buf + n, sizeof buf - 1 - n, 0);
    if (k <= 0) return;
    n += (size_t)k;
    buf[n] = 0;
    if ((end = strstr(buf, "\r\n\r\n"))) break;
  }
  if (!end) return;
  char method[8] = "", path[512] = "";
  sscanf(buf, "%7s %511s", method, path);
  size_t len = 0;
  for (char *h = strstr(buf, "\r\n"); h && h < end; h = strstr(h + 2, "\r\n"))
    if (!strncasecmp(h + 2, "Content-Length:", 15)) len = strtoull(h + 17, NULL, 10);
  char *body = end + 4;
  size_t have = n - (size_t)(body - buf);
  char file[128];
  int post = !strcmp(method, "POST");
  if (!strcmp(method, "GET") && (!strcmp(path, "/") || !strncmp(path, "/?", 2))) {
    reply(s, 200, "text/html; charset=utf-8", PAGE, sizeof PAGE - 1);
  } else if (!strncmp(path, "/api/state", 10)) {
    state_json(s);
  } else if (post && !strncmp(path, "/api/upload", 11)) {
    upload(s, query(path, "name", file, sizeof file), len, body, have);
  } else if (post && (!strncmp(path, "/api/install", 12) || !strncmp(path, "/api/remove", 11))) {
    query(path, "file", file, sizeof file);
    if (!good_name(file)) { reply_json(s, 400, "{\"error\":\"no such car patch\"}"); return; }
    int j = path[5] == 'i' ? JOB_INSTALL : JOB_REMOVE;
    if (!start_job(j, file)) reply_json(s, 409, "{\"error\":\"busy: wait for the running step\"}");
    else reply_json(s, 200, "{\"ok\":1}");
  } else if (post && !strncmp(path, "/api/delete", 11)) {
    query(path, "file", file, sizeof file);
    char p[512];
    snprintf(p, sizeof p, "%s/%s", CARS_DIR, file);
    if (!good_name(file) || unlink(p)) reply_json(s, 400, "{\"error\":\"cannot delete it\"}");
    else { say("deleted %s", file); reply_json(s, 200, "{\"ok\":1}"); }
  } else if (post && !strncmp(path, "/api/spawn", 10)) {
    char model[64], cmd[96], ans[4096];
    query(path, "model", model, sizeof model);
    int okm = model[0] && strlen(model) <= 30;
    for (char *c = model; *c; c++)
      if (!((*c >= 'a' && *c <= 'z') || (*c >= 'A' && *c <= 'Z') || (*c >= '0' && *c <= '9') || *c == '_')) okm = 0;
    if (!okm) { reply_json(s, 400, "{\"error\":\"bad model name\"}"); return; }
    snprintf(cmd, sizeof cmd, "spawn %s", model);
    if (menu_cmd(cmd, ans, sizeof ans))
      reply_json(s, 409, "{\"error\":\"the menu does not answer yet: it starts about a minute after the game\"}");
    else { say("spawn %s: %.120s", model, ans); reply_json(s, 200, "{\"ok\":1}"); }
  } else if (post && !strncmp(path, "/api/close", 10)) {
    if (!start_job(JOB_CLOSE, NULL)) reply_json(s, 409, "{\"error\":\"busy: wait for the running step\"}");
    else reply_json(s, 200, "{\"ok\":1}");
  } else if (post && !strncmp(path, "/api/restart", 12)) {
    if (!start_job(JOB_RESTART, NULL)) reply_json(s, 409, "{\"error\":\"busy: wait for the running step\"}");
    else reply_json(s, 200, "{\"ok\":1}");
  } else if (post && !strncmp(path, "/api/autorun", 12)) {
    reply_json(s, start_job(JOB_AUTORUN, NULL) ? 200 : 409, "{}");
  } else if (post && !strncmp(path, "/api/quit", 9)) {
    reply_json(s, 200, "{\"ok\":1}");
    quitting = 1;
  } else {
    reply_json(s, 404, "{\"error\":\"not found\"}");
  }
}

/* one command to our menu's remote control (port 9045: "spawn <model>", ...); 0 = it answered */
static int menu_cmd(const char *cmd, char *out, size_t cap) {
  out[0] = 0;
  int s = socket(AF_INET, SOCK_STREAM, 0);
  struct sockaddr_in a = {0};
  a.sin_family = AF_INET;
  a.sin_port = htons(9045);
  a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  if (s < 0 || connect(s, (struct sockaddr *)&a, sizeof a)) { if (s >= 0) close(s); return -1; }
  struct timeval to = {5, 0};
  setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &to, sizeof to);
  char line[96];
  int n = snprintf(line, sizeof line, "%s\n", cmd);
  send_all(s, line, (size_t)n);
  size_t got = 0;
  while (got + 1 < cap) {
    ssize_t k = recv(s, out + got, cap - 1 - got, 0);
    if (k <= 0) break;
    got += (size_t)k;
    if (memchr(out, '\n', got)) break;
  }
  out[got] = 0;
  close(s);
  return got ? 0 : -1;
}

static void my_ip(char *out, size_t cap) {
  snprintf(out, cap, "<console IP>");
  struct ifaddrs *ifa = NULL;
  if (getifaddrs(&ifa)) return;
  for (struct ifaddrs *i = ifa; i; i = i->ifa_next) {
    if (!i->ifa_addr || i->ifa_addr->sa_family != AF_INET) continue;
    struct sockaddr_in *a = (struct sockaddr_in *)i->ifa_addr;
    if ((ntohl(a->sin_addr.s_addr) >> 24) == 127) continue;
    inet_ntop(AF_INET, &a->sin_addr, out, (socklen_t)cap);
    break;
  }
  freeifaddrs(ifa);
}

/* Another copy is serving already: ask it to do the send-time install, then leave. */
static int poke_running(void) {
  int s = socket(AF_INET, SOCK_STREAM, 0);
  struct sockaddr_in a = {0};
  a.sin_family = AF_INET;
  a.sin_port = htons(PORT);
  a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  if (s < 0 || connect(s, (struct sockaddr *)&a, sizeof a)) { if (s >= 0) close(s); return -1; }
  const char *req = "POST /api/autorun HTTP/1.1\r\nHost: x\r\nContent-Length: 0\r\n\r\n";
  send_all(s, req, strlen(req));
  char b[256];
  recv(s, b, sizeof b, 0);
  close(s);
  return 0;
}

int main(void) {
  mkdir("/data/vimod", 0777);
  mkdir(CARS_DIR, 0777);
  logf = fopen(LOG_FILE, "a");
  /* The menu ends processes named payload.elf when it starts (vice-mod-menu injector.cpp): another name
   * keeps this page alive when the menu is sent after it. */
  sceKernelSetProcessName("VehicleModsCars");
  say("VehicleMods_Cars (car patch v1, web page on port %d)", PORT);
  int ls = socket(AF_INET, SOCK_STREAM, 0);
  int one = 1;
  setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  struct sockaddr_in a = {0};
  a.sin_family = AF_INET;
  a.sin_port = htons(PORT);
  a.sin_addr.s_addr = htonl(INADDR_ANY);
  char ip[64];
  my_ip(ip, sizeof ip);
  if (ls < 0 || bind(ls, (struct sockaddr *)&a, sizeof a) || listen(ls, 8)) {
    if (!poke_running()) {
      notify("Cars: already running. Open http://%s:%d on your phone", ip, PORT);
      return 0;
    }
    notify("Cars: cannot open port %d (%d)", PORT, errno);
    return 1;
  }
  pthread_t th;
  pthread_attr_t at; /* the default thread stack is too small for the car list (about 32 KB) */
  pthread_attr_init(&at);
  pthread_attr_setstacksize(&at, 2u << 20);
  if (pthread_create(&th, &at, worker, NULL)) { notify("Cars: cannot start the worker thread"); return 1; }
  start_job(JOB_AUTORUN, NULL);
  notify("Cars: open http://%s:%d on your phone to add or remove cars", ip, PORT);
  while (!quitting) {
    fd_set rf;
    FD_ZERO(&rf);
    FD_SET(ls, &rf);
    struct timeval tv = {1, 0};
    if (select(ls + 1, &rf, NULL, NULL, &tv) <= 0) continue;
    int c = accept(ls, NULL, NULL);
    if (c < 0) continue;
    struct timeval to = {20, 0};
    setsockopt(c, SOL_SOCKET, SO_RCVTIMEO, &to, sizeof to);
    handle(c);
    close(c);
  }
  close(ls);
  pthread_mutex_lock(&mu);
  pthread_cond_signal(&job_cv);
  pthread_mutex_unlock(&mu);
  pthread_join(th, NULL);
  notify("Cars: web page stopped");
  if (logf) fclose(logf);
  return 0;
}
