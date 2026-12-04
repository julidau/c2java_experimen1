#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* ---- generic sort over void* with a comparator (like qsort) ---- */
typedef int (*cmp_fn)(const void *, const void *);
static void gsort(void *base, size_t n, size_t sz, cmp_fn cmp) {
    char *b = base, tmp[64];
    for (size_t i = 1; i < n; i++)
        for (size_t j = i; j > 0 && cmp(b + (j - 1) * sz, b + j * sz) > 0; j--) {
            memcpy(tmp, b + j * sz, sz); memcpy(b + j * sz, b + (j - 1) * sz, sz); memcpy(b + (j - 1) * sz, tmp, sz);
        }
}
static int cmp_int(const void *a, const void *b) { int x = *(const int *)a, y = *(const int *)b; return (x > y) - (x < y); }
struct person { char name[16]; int age; double score; };
static int cmp_person(const void *a, const void *b) {
    const struct person *p = a, *q = b;
    return p->age != q->age ? p->age - q->age : strcmp(p->name, q->name);
}

/* ---- hash map with chaining ---- */
struct entry { char *key; int value; struct entry *next; };
struct map { struct entry *buckets[17]; int size; };
static unsigned long djb2(const char *s) { unsigned long h = 5381; int c; while ((c = *s++)) h = h * 33 + c; return h; }
static void map_put(struct map *m, const char *k, int v) {
    struct entry **e = &m->buckets[djb2(k) % 17];
    for (; *e; e = &(*e)->next) if (!strcmp((*e)->key, k)) { (*e)->value = v; return; }
    *e = calloc(1, sizeof **e);
    (*e)->key = malloc(strlen(k) + 1); strcpy((*e)->key, k); (*e)->value = v; m->size++;
}
static int *map_get(struct map *m, const char *k) {
    for (struct entry *e = m->buckets[djb2(k) % 17]; e; e = e->next) if (strcmp(e->key, k) == 0) return &e->value;
    return NULL;
}

/* ---- recursive descent evaluator: + - * / ( ) and unary minus ---- */
static const char *pos;
static long expr(void);
static void skip(void) { while (*pos == ' ') pos++; }
static long atom(void) {
    skip();
    if (*pos == '(') { pos++; long v = expr(); skip(); pos++; return v; }
    if (*pos == '-') { pos++; return -atom(); }
    long v = 0;
    while (*pos >= '0' && *pos <= '9') v = v * 10 + (*pos++ - '0');
    return v;
}
static long term(void) {
    long v = atom();
    for (;;) { skip(); if (*pos == '*') { pos++; v *= atom(); } else if (*pos == '/') { pos++; v /= atom(); } else return v; }
}
static long expr(void) {
    long v = term();
    for (;;) { skip(); char op = *pos; if (op != '+' && op != '-') return v; pos++; v = op == '+' ? v + term() : v - term(); }
}
static long eval(const char *s) { pos = s; return expr(); }

/* ---- matrices and a bitset ---- */
#define N 3
static void matmul(double a[N][N], double b[N][N], double r[N][N]) {
    for (int i = 0; i < N; i++) for (int j = 0; j < N; j++) {
        double s = 0; for (int k = 0; k < N; k++) s += a[i][k] * b[k][j]; r[i][j] = s;
    }
}
typedef unsigned long word;
static int popcount(const word *bits, int nwords) {
    int c = 0;
    for (int i = 0; i < nwords; i++) for (word w = bits[i]; w; w &= w - 1) c++;
    return c;
}

int main(void) {
    int v[] = { 42, -7, 19, 0, 1000, 3, -7 };
    gsort(v, 7, sizeof(int), cmp_int);
    for (int i = 0; i < 7; i++) printf("%d ", v[i]);
    printf("\n");

    struct person ps[] = { { "carol", 31, 1.5 }, { "alice", 25, 2.25 }, { "bob", 31, 0.5 }, { "dave", 19, 3.0 } };
    gsort(ps, sizeof ps / sizeof *ps, sizeof ps[0], cmp_person);
    double total = 0;
    for (struct person *p = ps; p < ps + 4; p++) { printf("%s:%d ", p->name, p->age); total += p->score; }
    printf("total=%.2f\n", total);

    struct map m;
    memset(&m, 0, sizeof m);
    const char *words[] = { "the", "quick", "brown", "fox", "jumps", "over", "the", "lazy", "dog", "the", "fox" };
    for (int i = 0; i < 11; i++) { int *c = map_get(&m, words[i]); map_put(&m, words[i], c ? *c + 1 : 1); }
    printf("distinct=%d the=%d fox=%d cat=%s\n", m.size, *map_get(&m, "the"), *map_get(&m, "fox"), map_get(&m, "cat") ? "yes" : "no");

    const char *tests[] = { "1 + 2 * 3", "(1 + 2) * 3", "100 / 7 - -3", "-(4 - 10) * (2 + 3) / 2" };
    for (int i = 0; i < 4; i++) printf("%s = %ld\n", tests[i], eval(tests[i]));

    double a[N][N] = { { 1, 2, 3 }, { 4, 5, 6 }, { 7, 8, 9 } }, id[N][N] = { [0][0] = 2, [1][1] = 2, [2][2] = 2 }, r[N][N];
    matmul(a, id, r);
    printf("r: %.1f %.1f %.1f\n", r[0][0], r[1][2], r[2][1]);

    word bits[2] = { 0xF0F0F0F0F0F0F0F0UL, 0x8000000000000001UL };
    printf("popcount=%d top=%lu shifted=%lx\n", popcount(bits, 2), bits[1] >> 63, bits[0] >> 4);
    return 0;
}
