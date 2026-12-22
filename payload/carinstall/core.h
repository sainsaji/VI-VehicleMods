/* vimod carinstall core: SHA-256, zlib inflate, car patch (VIMODPT1) apply, AMPRIDX3 index edit.
 * Plain C and POSIX only, so the same code runs on the PS5 (main.c) and on the PC (test_pc.c).
 * Patch format: tools/import/make_patch.py. Index format: third_party/ampr_emu/tools/build_ampr_index.py. */
#ifndef VIMOD_CARINSTALL_CORE_H
#define VIMOD_CARINSTALL_CORE_H
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

/* ---- SHA-256 ------------------------------------------------------------------------------ */
typedef struct { uint32_t h[8]; uint64_t len; uint8_t buf[64]; size_t n; } sha256_t;
static const uint32_t SHA_K[64] = {
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
#define ROR(x, n) (((x) >> (n)) | ((x) << (32 - (n))))
static void sha256_block(sha256_t *s, const uint8_t *p) {
  uint32_t w[64], a, b, c, d, e, f, g, h;
  for (int i = 0; i < 16; i++) w[i] = (uint32_t)p[4 * i] << 24 | p[4 * i + 1] << 16 | p[4 * i + 2] << 8 | p[4 * i + 3];
  for (int i = 16; i < 64; i++) {
    uint32_t s0 = ROR(w[i - 15], 7) ^ ROR(w[i - 15], 18) ^ (w[i - 15] >> 3);
    uint32_t s1 = ROR(w[i - 2], 17) ^ ROR(w[i - 2], 19) ^ (w[i - 2] >> 10);
    w[i] = w[i - 16] + s0 + w[i - 7] + s1;
  }
  a = s->h[0]; b = s->h[1]; c = s->h[2]; d = s->h[3]; e = s->h[4]; f = s->h[5]; g = s->h[6]; h = s->h[7];
  for (int i = 0; i < 64; i++) {
    uint32_t t1 = h + (ROR(e, 6) ^ ROR(e, 11) ^ ROR(e, 25)) + ((e & f) ^ (~e & g)) + SHA_K[i] + w[i];
    uint32_t t2 = (ROR(a, 2) ^ ROR(a, 13) ^ ROR(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
    h = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
  }
  s->h[0] += a; s->h[1] += b; s->h[2] += c; s->h[3] += d; s->h[4] += e; s->h[5] += f; s->h[6] += g; s->h[7] += h;
}
static void sha256_init(sha256_t *s) {
  static const uint32_t iv[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                                 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
  memcpy(s->h, iv, sizeof(iv));
  s->len = 0;
  s->n = 0;
}
static void sha256_update(sha256_t *s, const uint8_t *p, size_t n) {
  s->len += n;
  if (s->n) {
    size_t take = 64 - s->n < n ? 64 - s->n : n;
    memcpy(s->buf + s->n, p, take);
    s->n += take; p += take; n -= take;
    if (s->n < 64) return;
    sha256_block(s, s->buf);
    s->n = 0;
  }
  for (; n >= 64; p += 64, n -= 64) sha256_block(s, p);
  memcpy(s->buf, p, n);
  s->n = n;
}
static void sha256_final(sha256_t *s, uint8_t out[32]) {
  uint64_t bits = s->len * 8;
  uint8_t pad = 0x80, zero = 0, lenb[8];
  sha256_update(s, &pad, 1);
  while (s->n != 56) sha256_update(s, &zero, 1);
  for (int i = 0; i < 8; i++) lenb[i] = (uint8_t)(bits >> (56 - 8 * i));
  sha256_update(s, lenb, 8);
  for (int i = 0; i < 8; i++) {
    out[4 * i] = s->h[i] >> 24; out[4 * i + 1] = s->h[i] >> 16; out[4 * i + 2] = s->h[i] >> 8; out[4 * i + 3] = s->h[i];
  }
}
static void hex32(const uint8_t *d, char out[65]) {
  for (int i = 0; i < 32; i++) snprintf(out + 2 * i, 3, "%02x", d[i]);
}

/* ---- inflate (RFC 1950/1951), canonical Huffman decoding ----------------------------------- */
typedef struct {
  const uint8_t *in; size_t inlen, inpos;
  uint32_t bitbuf; int bitcnt;
  uint8_t *out; size_t outlen, outpos;
  int err;
} inf_t;
typedef struct { short count[16]; short symbol[320]; } huff_t;

static int inf_bits(inf_t *s, int need) {
  uint64_t val = s->bitbuf;
  while (s->bitcnt < need) {
    if (s->inpos >= s->inlen) { s->err = 1; return 0; }
    val |= (uint64_t)s->in[s->inpos++] << s->bitcnt;
    s->bitcnt += 8;
  }
  s->bitbuf = (uint32_t)(val >> need);
  s->bitcnt -= need;
  return (int)(val & ((1u << need) - 1));
}
static int inf_decode(inf_t *s, const huff_t *h) {
  int code = 0, first = 0, index = 0;
  for (int len = 1; len <= 15; len++) {
    code |= inf_bits(s, 1);
    if (s->err) return -1;
    int count = h->count[len];
    if (code - count < first) return h->symbol[index + (code - first)];
    index += count; first += count; first <<= 1; code <<= 1;
  }
  return -1;
}
static int inf_construct(huff_t *h, const short *length, int n) {
  short offs[16];
  for (int len = 0; len <= 15; len++) h->count[len] = 0;
  for (int sym = 0; sym < n; sym++) h->count[length[sym]]++;
  if (h->count[0] == n) return 0;
  int left = 1;
  for (int len = 1; len <= 15; len++) {
    left <<= 1;
    left -= h->count[len];
    if (left < 0) return -1;
  }
  offs[1] = 0;
  for (int len = 1; len < 15; len++) offs[len + 1] = offs[len] + h->count[len];
  for (int sym = 0; sym < n; sym++)
    if (length[sym]) h->symbol[offs[length[sym]]++] = (short)sym;
  return left;
}
static int inf_codes(inf_t *s, const huff_t *lencode, const huff_t *distcode) {
  static const short lbase[29] = {3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
                                  35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258};
  static const short lext[29] = {0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0};
  static const short dbase[30] = {1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769,
                                  1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577};
  static const short dext[30] = {0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13};
  for (;;) {
    int sym = inf_decode(s, lencode);
    if (sym < 0) return -1;
    if (sym < 256) {
      if (s->outpos >= s->outlen) return -2;
      s->out[s->outpos++] = (uint8_t)sym;
    } else if (sym == 256) {
      return 0;
    } else {
      sym -= 257;
      if (sym >= 29) return -3;
      size_t len = lbase[sym] + inf_bits(s, lext[sym]);
      int dsym = inf_decode(s, distcode);
      if (dsym < 0 || dsym >= 30) return -4;
      size_t dist = dbase[dsym] + inf_bits(s, dext[dsym]);
      if (s->err) return -1;
      if (dist > s->outpos) return -5;
      if (s->outpos + len > s->outlen) return -2;
      for (; len; len--, s->outpos++) s->out[s->outpos] = s->out[s->outpos - dist];
    }
  }
}
static int inf_stored(inf_t *s) {
  s->bitbuf = 0;
  s->bitcnt = 0;
  if (s->inpos + 4 > s->inlen) return -1;
  unsigned len = s->in[s->inpos] | s->in[s->inpos + 1] << 8;
  unsigned nlen = s->in[s->inpos + 2] | s->in[s->inpos + 3] << 8;
  s->inpos += 4;
  if (len != (~nlen & 0xffff)) return -6;
  if (s->inpos + len > s->inlen) return -1;
  if (s->outpos + len > s->outlen) return -2;
  memcpy(s->out + s->outpos, s->in + s->inpos, len);
  s->inpos += len;
  s->outpos += len;
  return 0;
}
static int inf_fixed(inf_t *s) {
  static huff_t lencode, distcode;
  static int built = 0;
  if (!built) {
    short lengths[288];
    int sym = 0;
    for (; sym < 144; sym++) lengths[sym] = 8;
    for (; sym < 256; sym++) lengths[sym] = 9;
    for (; sym < 280; sym++) lengths[sym] = 7;
    for (; sym < 288; sym++) lengths[sym] = 8;
    inf_construct(&lencode, lengths, 288);
    for (sym = 0; sym < 30; sym++) lengths[sym] = 5;
    inf_construct(&distcode, lengths, 30);
    built = 1;
  }
  return inf_codes(s, &lencode, &distcode);
}
static int inf_dynamic(inf_t *s) {
  static const short order[19] = {16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15};
  short lengths[320];
  huff_t lencode, distcode;
  int nlen = inf_bits(s, 5) + 257, ndist = inf_bits(s, 5) + 1, ncode = inf_bits(s, 4) + 4;
  if (s->err || nlen > 286 || ndist > 30) return -7;
  int index = 0;
  for (; index < ncode; index++) lengths[order[index]] = (short)inf_bits(s, 3);
  for (; index < 19; index++) lengths[order[index]] = 0;
  if (s->err || inf_construct(&lencode, lengths, 19) != 0) return -8;
  index = 0;
  while (index < nlen + ndist) {
    int sym = inf_decode(s, &lencode);
    if (sym < 0) return -9;
    if (sym < 16) {
      lengths[index++] = (short)sym;
    } else {
      short len = 0;
      if (sym == 16) {
        if (index == 0) return -10;
        len = lengths[index - 1];
        sym = 3 + inf_bits(s, 2);
      } else if (sym == 17) {
        sym = 3 + inf_bits(s, 3);
      } else {
        sym = 11 + inf_bits(s, 7);
      }
      if (s->err || index + sym > nlen + ndist) return -11;
      while (sym--) lengths[index++] = len;
    }
  }
  if (lengths[256] == 0) return -12;
  int err = inf_construct(&lencode, lengths, nlen);
  if (err && (err < 0 || nlen != lencode.count[0] + lencode.count[1])) return -13;
  err = inf_construct(&distcode, lengths + nlen, ndist);
  if (err && (err < 0 || ndist != distcode.count[0] + distcode.count[1])) return -14;
  return inf_codes(s, &lencode, &distcode);
}
/* zlib stream -> out (exactly outlen bytes expected). 0 = ok. */
static int zlib_inflate(const uint8_t *in, size_t inlen, uint8_t *out, size_t outlen) {
  if (inlen < 6 || (in[0] & 15) != 8 || ((in[0] << 8) | in[1]) % 31 || (in[1] & 0x20)) return -20;
  inf_t s = {in, inlen, 2, 0, 0, out, outlen, 0, 0};
  int last, err;
  do {
    last = inf_bits(&s, 1);
    int type = inf_bits(&s, 2);
    if (s.err) return -1;
    err = type == 0 ? inf_stored(&s) : type == 1 ? inf_fixed(&s) : type == 2 ? inf_dynamic(&s) : -15;
    if (err) return err;
  } while (!last);
  if (s.outpos != outlen) return -21;
  if (s.inpos + 4 > inlen) return -22;
  uint32_t a = 1, b = 0;
  for (size_t i = 0; i < outlen; i++) {
    a = (a + out[i]) % 65521;
    b = (b + a) % 65521;
  }
  uint32_t want = (uint32_t)in[s.inpos] << 24 | in[s.inpos + 1] << 16 | in[s.inpos + 2] << 8 | in[s.inpos + 3];
  return (b << 16 | a) == want ? 0 : -23;
}

/* ---- car patch ----------------------------------------------------------------------------- */
#define PATCH_HEAD 120
#define MAX_RANGE (1u << 20)
typedef struct { uint64_t off; uint32_t len, stored; const uint8_t *data; } prange_t;
typedef struct {
  uint8_t *raw; size_t rawlen;
  uint64_t stock_size, result_size, offset;
  uint8_t stock_sha[32], result_sha[32];
  char app0_path[256], container[256], car[64], donor[64], title_id[16], version[16];
  uint32_t count;
  prange_t *ranges;
} patch_t;

static uint64_t le64(const uint8_t *p) { uint64_t v = 0; for (int i = 7; i >= 0; i--) v = v << 8 | p[i]; return v; }
static uint32_t le32(const uint8_t *p) { return (uint32_t)p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static unsigned le16(const uint8_t *p) { return p[0] | p[1] << 8; }

static void patch_free(patch_t *p) { free(p->raw); free(p->ranges); memset(p, 0, sizeof(*p)); }

/* Reads and checks a patch file's structure. 0 = ok; else *why says what is wrong. */
static int patch_load(const char *path, patch_t *p, const char **why) {
  memset(p, 0, sizeof(*p));
  int fd = open(path, O_RDONLY);
  struct stat st;
  if (fd < 0 || fstat(fd, &st)) { *why = "cannot open"; if (fd >= 0) close(fd); return -1; }
  p->rawlen = (size_t)st.st_size;
  p->raw = malloc(p->rawlen ? p->rawlen : 1);
  size_t got = 0;
  while (p->raw && got < p->rawlen) {
    ssize_t n = read(fd, p->raw + got, p->rawlen - got);
    if (n <= 0) break;
    got += (size_t)n;
  }
  close(fd);
  if (!p->raw || got != p->rawlen) { *why = "cannot read"; return -1; }
  const uint8_t *r = p->raw;
  if (p->rawlen < PATCH_HEAD || memcmp(r, "VIMODPT1", 8)) { *why = "not a car patch"; return -1; }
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
    unsigned n = le16(r + 108 + 2 * i);
    if (n >= cap[i] || pos + n > p->rawlen) { *why = "bad header string"; return -1; }
    memcpy(dst[i], r + pos, n);
    dst[i][n] = 0;
    pos += n;
  }
  if (strstr(p->app0_path, "..") || p->app0_path[0] == '/' || strstr(p->container, "..") ||
      strchr(p->container, '/') || strchr(p->title_id, '/') || !p->title_id[0]) {
    *why = "bad path in header";
    return -1;
  }
  if (p->result_size != p->stock_size) { *why = "result size differs from stock (only in-place patches)"; return -1; }
  p->ranges = calloc(p->count ? p->count : 1, sizeof(prange_t));
  if (!p->ranges) { *why = "out of memory"; return -1; }
  uint64_t last = 0;
  for (uint32_t i = 0; i < p->count; i++) {
    if (pos + 16 > p->rawlen) { *why = "truncated"; return -1; }
    prange_t *g = &p->ranges[i];
    g->off = le64(r + pos);
    g->len = le32(r + pos + 8);
    g->stored = le32(r + pos + 12);
    pos += 16;
    if (!g->len || g->len > MAX_RANGE || g->stored > g->len || g->off < last ||
        g->off + g->len > p->result_size || pos + g->stored > p->rawlen) {
      *why = "bad range";
      return -1;
    }
    g->data = r + pos;
    pos += g->stored;
    last = g->off + g->len;
  }
  if (pos != p->rawlen) { *why = "bytes past the last range"; return -1; }
  return 0;
}

static int read_full(int fd, uint8_t *buf, size_t n, uint64_t off) {
  size_t got = 0;
  while (got < n) {
    ssize_t k = pread(fd, buf + got, n - got, (off_t)(off + got));
    if (k <= 0) return -1;
    got += (size_t)k;
  }
  return 0;
}
static int write_full(int fd, const uint8_t *buf, size_t n) {
  size_t put = 0;
  while (put < n) {
    ssize_t k = write(fd, buf + put, n - put);
    if (k <= 0) return -1;
    put += (size_t)k;
  }
  return 0;
}

/* sha256 of n bytes of fd from off. 0 = ok. */
static int sha256_fd(int fd, uint64_t off, uint64_t n, uint8_t out[32]) {
  size_t chunk = 4u << 20;
  uint8_t *buf = malloc(chunk);
  if (!buf) return -1;
  sha256_t s;
  sha256_init(&s);
  for (uint64_t done = 0; done < n;) {
    size_t take = n - done < chunk ? (size_t)(n - done) : chunk;
    if (read_full(fd, buf, take, off + done)) { free(buf); return -1; }
    sha256_update(&s, buf, take);
    done += take;
  }
  free(buf);
  sha256_final(&s, out);
  return 0;
}

/* Streams the stock bytes (src at src_off) through the patch into dst (from its start).
 * Checks the stock and the result sha256 on the way. 0 = ok, else *why. */
static int patch_apply_fd(const patch_t *p, int src, uint64_t src_off, int dst, const char **why,
                          void (*progress)(uint64_t done, uint64_t total)) {
  size_t chunk = 4u << 20;
  uint8_t *buf = malloc(chunk), *rbuf = malloc(MAX_RANGE);
  if (!buf || !rbuf) { free(buf); free(rbuf); *why = "out of memory"; return -1; }
  sha256_t ss, rs;
  sha256_init(&ss);
  sha256_init(&rs);
  uint32_t ri = 0, rdone = (uint32_t)-1; /* range index; index of the range decoded in rbuf */
  int rc = 0;
  for (uint64_t pos = 0; pos < p->stock_size && !rc;) {
    size_t take = p->stock_size - pos < chunk ? (size_t)(p->stock_size - pos) : chunk;
    if (read_full(src, buf, take, src_off + pos)) { *why = "cannot read the game's archive"; rc = -1; break; }
    sha256_update(&ss, buf, take);
    while (ri < p->count && p->ranges[ri].off < pos + take) {
      const prange_t *g = &p->ranges[ri];
      if (rdone != ri) {
        if (g->stored < g->len) {
          if (zlib_inflate(g->data, g->stored, rbuf, g->len)) { *why = "patch data does not unpack"; rc = -1; break; }
        } else {
          memcpy(rbuf, g->data, g->len);
        }
        rdone = ri;
      }
      uint64_t a = g->off > pos ? g->off : pos;
      uint64_t b = g->off + g->len < pos + take ? g->off + g->len : pos + take;
      memcpy(buf + (a - pos), rbuf + (a - g->off), (size_t)(b - a));
      if (g->off + g->len <= pos + take) ri++;
      else break; /* the range goes on in the next chunk */
    }
    if (rc) break;
    sha256_update(&rs, buf, take);
    if (write_full(dst, buf, take)) { *why = "cannot write (disk full?)"; rc = -1; break; }
    pos += take;
    if (progress) progress(pos, p->stock_size);
  }
  free(buf);
  free(rbuf);
  if (rc) return rc;
  uint8_t sd[32], rd[32];
  sha256_final(&ss, sd);
  sha256_final(&rs, rd);
  if (memcmp(sd, p->stock_sha, 32)) { *why = "the game's archive is not the one the patch was made for (game version?)"; return -2; }
  if (memcmp(rd, p->result_sha, 32)) { *why = "result sha256 does not match"; return -3; }
  return 0;
}

/* ---- AMPRIDX3 index ------------------------------------------------------------------------ */
typedef struct { char *path; uint64_t size; int64_t mtime; } irow_t;
typedef struct { irow_t *rows; size_t n, cap; } index_t;

static void index_free(index_t *x) {
  for (size_t i = 0; i < x->n; i++) free(x->rows[i].path);
  free(x->rows);
  memset(x, 0, sizeof(*x));
}
static int index_add(index_t *x, const char *path, uint64_t size, int64_t mtime) {
  if (x->n == x->cap) {
    size_t cap = x->cap ? x->cap * 2 : 256;
    irow_t *r = realloc(x->rows, cap * sizeof(irow_t));
    if (!r) return -1;
    x->rows = r;
    x->cap = cap;
  }
  x->rows[x->n].path = strdup(path);
  if (!x->rows[x->n].path) return -1;
  x->rows[x->n].size = size;
  x->rows[x->n].mtime = mtime;
  x->n++;
  return 0;
}
static int index_load(const char *file, index_t *x) {
  memset(x, 0, sizeof(*x));
  int fd = open(file, O_RDONLY);
  struct stat st;
  if (fd < 0) return -1;
  if (fstat(fd, &st) || st.st_size < 48) { close(fd); return -2; }
  uint8_t *d = malloc((size_t)st.st_size);
  if (!d || read_full(fd, d, (size_t)st.st_size, 0)) { close(fd); free(d); return -2; }
  close(fd);
  uint64_t count = le64(d + 16), pathbytes = le64(d + 24);
  if (memcmp(d, "AMPRIDX3", 8) || le32(d + 8) != 3 || le32(d + 12) != 24 ||
      0x30 + count * 24 + pathbytes > (uint64_t)st.st_size) { free(d); return -3; }
  const uint8_t *paths = d + 0x30 + count * 24;
  for (uint64_t i = 0; i < count; i++) {
    const uint8_t *e = d + 0x30 + i * 24;
    uint32_t off = le32(e), len = le32(e + 4);
    if ((uint64_t)off + len > pathbytes || len > 1023) { free(d); index_free(x); return -3; }
    char path[1024];
    memcpy(path, paths + off, len);
    path[len] = 0;
    if (index_add(x, path, le64(e + 8), (int64_t)le64(e + 16))) { free(d); index_free(x); return -4; }
  }
  free(d);
  return 0;
}
static long index_find(const index_t *x, const char *path) {
  for (size_t i = 0; i < x->n; i++)
    if (!strcmp(x->rows[i].path, path)) return (long)i;
  return -1;
}
static void index_remove(index_t *x, long i) {
  free(x->rows[i].path);
  memmove(x->rows + i, x->rows + i + 1, (x->n - (size_t)i - 1) * sizeof(irow_t));
  x->n--;
}
/* key_for: '\' -> '/', fold ASCII A-Z only; compared as bytes (Python bytes order) */
static int index_keycmp(const char *a, const char *b) {
  for (;; a++, b++) {
    unsigned ca = (unsigned char)(*a == '\\' ? '/' : *a), cb = (unsigned char)(*b == '\\' ? '/' : *b);
    if (ca >= 'A' && ca <= 'Z') ca += 0x20;
    if (cb >= 'A' && cb <= 'Z') cb += 0x20;
    if (ca != cb || !ca) return (int)ca - (int)cb;
  }
}
static int index_rowcmp(const void *a, const void *b) {
  return index_keycmp(((const irow_t *)a)->path, ((const irow_t *)b)->path);
}
static uint64_t index_hash(const char *p) {
  uint64_t h = 1469598103934665603ull;
  for (; *p; p++) {
    unsigned c = (unsigned char)(*p == '\\' ? '/' : *p);
    if (c >= 'A' && c <= 'Z') c += 0x20;
    h ^= c;
    h *= 1099511628211ull;
  }
  return h ? h : 1;
}
static void put32(uint8_t *p, uint32_t v) { for (int i = 0; i < 4; i++) p[i] = (uint8_t)(v >> 8 * i); }
static void put64(uint8_t *p, uint64_t v) { for (int i = 0; i < 8; i++) p[i] = (uint8_t)(v >> 8 * i); }
/* Sorts and writes the index to file (temp, then rename), as build_ampr_index.write_index does. */
static int index_save(index_t *x, const char *file) {
  if (!x->n) return -1;
  qsort(x->rows, x->n, sizeof(irow_t), index_rowcmp);
  size_t pathbytes = 0;
  for (size_t i = 0; i < x->n; i++) pathbytes += strlen(x->rows[i].path) + 1;
  size_t slots = 2;
  while (slots < x->n * 2) slots <<= 1;
  size_t path_end = 48 + x->n * 24 + pathbytes, hash_off = (path_end + 15) & ~(size_t)15;
  size_t total = hash_off + slots * 16;
  uint8_t *d = calloc(1, total);
  if (!d) return -1;
  memcpy(d, "AMPRIDX3", 8);
  put32(d + 8, 3); put32(d + 12, 24); put64(d + 16, x->n); put64(d + 24, pathbytes);
  put64(d + 32, hash_off); put32(d + 40, 16); put32(d + 44, (uint32_t)slots);
  size_t poff = 0;
  for (size_t i = 0; i < x->n; i++) {
    uint8_t *e = d + 48 + i * 24;
    size_t len = strlen(x->rows[i].path);
    put32(e, (uint32_t)poff); put32(e + 4, (uint32_t)len); put64(e + 8, x->rows[i].size); put64(e + 16, (uint64_t)x->rows[i].mtime);
    memcpy(d + 48 + x->n * 24 + poff, x->rows[i].path, len + 1);
    poff += len + 1;
  }
  uint8_t *hs = d + hash_off;
  size_t mask = slots - 1;
  for (size_t i = 0; i < x->n; i++) {
    uint64_t h = index_hash(x->rows[i].path);
    size_t pos = (size_t)(h & mask);
    int dup = 0;
    while (le32(hs + pos * 16 + 8)) {
      if (le64(hs + pos * 16) == h) {
        put32(hs + pos * 16 + 12, le32(hs + pos * 16 + 12) | 1);
        dup = 1;
      }
      pos = (pos + 1) & mask;
    }
    put64(hs + pos * 16, h); put32(hs + pos * 16 + 8, (uint32_t)(i + 1)); put32(hs + pos * 16 + 12, dup ? 1 : 0);
  }
  char tmp[1100];
  snprintf(tmp, sizeof tmp, "%s.vmtmp", file);
  int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0666);
  int rc = fd < 0 || write_full(fd, d, total) || fsync(fd) ? -1 : 0;
  if (fd >= 0) close(fd);
  free(d);
  if (rc || rename(tmp, file)) { unlink(tmp); return -1; }
  return 0;
}
#endif
