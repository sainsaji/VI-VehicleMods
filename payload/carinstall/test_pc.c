/* PC test for core.h (not part of the payload):
 *   cc -O2 -o test_pc test_pc.c
 *   ./test_pc apply <patch> <stock.rpf> <out.rpf>        -> must equal make_patch.py apply / the build
 *   ./test_pc index <in.index> <out.index> [/app0/x=size | -/app0/x] ...  -> must equal add_ampr_index_entry.py */
#include "core.h"

int main(int argc, char **argv) {
  if (argc >= 5 && !strcmp(argv[1], "apply")) {
    patch_t p;
    const char *why = "";
    if (patch_load(argv[2], &p, &why)) { printf("patch: %s\n", why); return 1; }
    printf("%s on %s: %u ranges, %s %s\n", p.car, p.donor, p.count, p.app0_path, p.container);
    int src = open(argv[3], O_RDONLY), dst = open(argv[4], O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (src < 0 || dst < 0) { printf("open failed\n"); return 1; }
    int rc = patch_apply_fd(&p, src, 0, dst, &why, NULL);
    close(dst);
    printf(rc ? "FAIL: %s\n" : "ok%s\n", rc ? why : "");
    return rc ? 1 : 0;
  }
  if (argc >= 4 && !strcmp(argv[1], "index")) {
    index_t x;
    if (index_load(argv[2], &x)) { printf("cannot read index\n"); return 1; }
    for (int i = 4; i < argc; i++) {
      if (argv[i][0] == '-') {
        long k = index_find(&x, argv[i] + 1);
        if (k >= 0) index_remove(&x, k);
        continue;
      }
      char path[1024];
      snprintf(path, sizeof path, "%s", argv[i]);
      char *eq = strrchr(path, '=');
      if (!eq) return 1;
      *eq = 0;
      long k = index_find(&x, path);
      if (k >= 0) index_remove(&x, k);
      index_add(&x, path, strtoull(eq + 1, NULL, 10), 0);
    }
    if (index_save(&x, argv[3])) { printf("cannot write index\n"); return 1; }
    printf("%zu files\n", x.n);
    return 0;
  }
  printf("usage: see the top of test_pc.c\n");
  return 2;
}
