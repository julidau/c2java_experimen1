/* vector helpers */
#include "mathlib.h"

static int helper(int v) { return v * 2; }   /* same name as in list.c */

Vec vec_add(Vec a, Vec b) {
    Vec r = { a.x + b.x, a.y + b.y };
    a.x = 999;                       // must not leak to caller (pass by value)
    return r;
}

long vec_dot(const Vec *a, const Vec *b) { return (long)a->x * b->x + (long)a->y * b->y; }

void vec_scale(Vec *v, int k) { v->x *= k; v->y = helper(v->y) * k / 2; }

int add(int a, int b) { return a + b; }
int mul(int a, int b) { return a * b; }

int fold(const int *a, size_t n, binop f, int init) {
    for (size_t i = 0; i < n; i++)
        init = f(init, a[i]);
    return init;
}

unsigned hash(const char *s) {        /* FNV-1a: unsigned overflow */
    unsigned h = 2166136261u;
    while (*s) { h ^= (unsigned char)*s++; h *= 16777619u; }
    return h;
}

void sort_ints(int *a, int n) {       /* insertion sort with pointer arithmetic */
    for (int *p = a + 1; p < a + n; p++) {
        int v = *p, *q = p;
        while (q > a && q[-1] > v) { *q = *(q - 1); q--; }
        *q = v;
    }
}
