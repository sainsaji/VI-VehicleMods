/* VehicleMods_Cars.elf (vimod carinstall): puts modded cars on the console from car patches.
 *
 * Send it with the game at its main menu (its files are mounted only while it runs). For every <car>.vmpatch in /data/vimod/cars/ it reads
 * the stock car archive from the user's own game files (levels_concat.rpf at the patch's offset), checks
 * its sha256, applies the patch into the ShadowMount+ backport path (temp file, then rename), checks the
 * result's sha256 and lists the file in ampr_emu.index with its size. Installs the AMPR emulator
 * (bundled bin/libSceAmpr.sprx) when /data/shadowmount/fakelib has none. Refuses everything on any
 * mismatch. Then close the game, send the menu and start the game again. Removing (game closed):
 * a file named "uninstall" in the folder puts the stock car back for every patch
 * there; <car>.remove (a patch renamed) does it for that car's archive. Index entry first, then the file.
 * Log: /data/vimod/cars/install_log.txt, klog and notifications.
 * Patch format: tools/import/make_patch.py. Build: OUT=VehicleMods_Cars sh payload/build.sh carinstall */
#include <dirent.h>
#include <stdarg.h>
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

typedef struct { char unused[45]; char message[3075]; } notify_request_t;
int sceKernelSendNotificationRequest(int, notify_request_t *, size_t, int);
int sceKernelDebugOutText(int, const char *);

static FILE *logf;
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
    if (rename(tmp, dst)) { unlink(tmp); notify("Cars: cannot rename to %s (%d)", dst, errno); return -1; }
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
  int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0666);
  int rc = fd < 0 || write_full(fd, ampr_sprx, n) || fsync(fd) ? -1 : 0;
  if (fd >= 0) close(fd);
  if (rc || rename(tmp, FAKELIB)) { unlink(tmp); notify("Cars: cannot install the AMPR emulator"); return -1; }
  notify("Cars: AMPR emulator installed (%zu bytes)", n);
  return 0;
}

int main(void) {
  mkdir("/data/vimod", 0777);
  mkdir(CARS_DIR, 0777);
  logf = fopen(LOG_FILE, "w");
  say("VehicleMods_Cars (car patch v1)");
  static patch_t patches[MAX_PATCHES];
  static int removing[MAX_PATCHES];
  int n = 0, uninstall = 0;
  DIR *d = opendir(CARS_DIR);
  struct dirent *e;
  while (d && (e = readdir(d))) {
    if (!strcasecmp(e->d_name, "uninstall") || !strcasecmp(e->d_name, "uninstall.txt")) uninstall = 1;
    int rm = ends_with(e->d_name, ".remove");
    if (!rm && !ends_with(e->d_name, ".vmpatch")) continue;
    if (n == MAX_PATCHES) { notify("Cars: more than %d patches: nothing done", MAX_PATCHES); return 1; }
    char path[512];
    snprintf(path, sizeof path, "%s/%s", CARS_DIR, e->d_name);
    const char *why = "";
    if (patch_load(path, &patches[n], &why)) {
      notify("Cars: %s: %s. Nothing done", e->d_name, why);
      return 1;
    }
    removing[n] = rm;
    say("%s: %s on %s (%s), %u ranges", e->d_name, patches[n].car, patches[n].donor, patches[n].app0_path,
        patches[n].count);
    n++;
  }
  if (d) closedir(d);
  if (!n) {
    notify("Cars: no car patches in %s", CARS_DIR);
    return 1;
  }
  for (int i = 0; i < n; i++)
    for (int j = i + 1; j < n; j++)
      if (!strcmp(patches[i].title_id, patches[j].title_id) && !strcmp(patches[i].app0_path, patches[j].app0_path)) {
        notify("Cars: %s and %s both replace %s: keep one. Nothing done", patches[i].car, patches[j].car,
               patches[i].app0_path);
        return 1;
      }
  /* The game's files are mounted (/mnt/sandbox) only while it runs, so installing needs it running
   * (at the main menu); removing needs no game files and is done with the game closed. */
  int any_install = 0, any_remove = 0;
  for (int i = 0; i < n; i++) {
    if (uninstall || removing[i]) any_remove = 1;
    else any_install = 1;
  }
  int running = game_running();
  if (running < 0) { notify("Cars: cannot tell whether the game runs: nothing done"); return 1; }
  if (any_remove && running) {
    notify("Cars: close GTA VI first to remove cars, then send VehicleMods_Cars.elf again");
    return 1;
  }
  if (any_install && !running) {
    notify("Cars: start GTA VI and wait at the main menu, then send VehicleMods_Cars.elf again "
           "(the game's files can only be read while it runs)");
    return 1;
  }
  int failed = 0, done = 0;
  char root[256] = "";
  for (int i = 0; i < n; i++) {
    patch_t *p = &patches[i];
    if (uninstall || removing[i]) {
      notify("Cars: putting the stock car back for %s (%s)", p->car, p->donor);
      if (remove_one(p)) failed++;
      else done++;
      continue;
    }
    notify("Cars: installing %s on %s...", p->car, p->donor);
    char used[256] = "";
    if (install_one(p, used, sizeof used)) { failed++; continue; }
    if (used[0]) snprintf(root, sizeof root, "%s", used);
    if (!root[0]) /* already installed: a root for building an index, if one is needed */
      for (size_t r = 0; r < NROOTS && !root[0]; r++) {
        char c[256];
        struct stat st;
        snprintf(c, sizeof c, ROOTS[r], p->title_id);
        if (!stat(c, &st)) snprintf(root, sizeof root, "%s", c);
      }
    if (index_set(p, root[0] ? root : NULL, 1)) {
      /* the file is there but not served: harmless (the emulator serves only listed files) */
      notify("Cars: %s written but the index was not updated", p->car);
      failed++;
      continue;
    }
    notify("Cars: %s installed", p->car);
    done++;
  }
  if (!uninstall && done && ensure_emulator()) failed++;
  if (failed) notify("Cars: %d done, %d FAILED (see %s)", done, failed, LOG_FILE);
  else if (uninstall) notify("Cars: %d stock car(s) back. Delete %s/uninstall to install again", done, CARS_DIR);
  else notify("Cars: %d done. Close the game, send VehicleMods_Menu.elf, then start the game again", done);
  for (int i = 0; i < n; i++) patch_free(&patches[i]);
  if (logf) fclose(logf);
  return failed ? 1 : 0;
}
