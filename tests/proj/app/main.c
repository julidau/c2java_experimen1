#include <stdio.h>
#include <string.h>
#include "../mathlib/mathlib.h"

enum Color { RED, GREEN = 5, BLUE };
struct Flags { unsigned a : 3, b : 5; int c : 4; };
union Pun { float f; unsigned u; };

int counter = 10;
static const char *names[] = { "zero", "one", "two" };
int grid[3][4];
char buf[32] = "hi";

static int fib(int n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }

static int next_id(void) { static int id = 100; return id++; }

static const char *color_name(enum Color c) {
    switch (c) {
    case RED: return "red";
    case GREEN: return "green";
    default: return "other";
    }
}

static void swap(int *a, int *b) { int t = *a; *a = *b; *b = t; }

static int count_args(int argc, char **argv) {
    int n = 0;
    for (char **p = argv + 1; p < argv + argc; p++) n += (int)strlen(*p);
    return n;
}

int main(int argc, char **argv) {
    Vec a = { 1, 2 }, b = { 3, 4 };
    Vec c = vec_add(a, b);
    printf("vec_add: (%d,%d) a.x=%d\n", c.x, c.y, a.x);
    printf("dot: %ld\n", vec_dot(&a, &b));
    vec_scale(&c, 3);
    printf("scaled: (%d,%d)\n", c.x, c.y);

    Node *list = NULL;
    for (int i = 1; i <= 10; i++) list = list_push(list, i * i);
    printf("list sum: %d\n", list_sum(list));
    list_free(list);

    int arr[] = { 5, 3, 9, 1, 7, 2 };
    int n = sizeof arr / sizeof arr[0];
    printf("sum=%d product=%d\n", fold(arr, n, add, 0), fold(arr, n, mul, 1));
    sort_ints(arr, n);
    for (int i = 0; i < n; i++) printf("%d%c", arr[i], i == n - 1 ? '\n' : ' ');
    binop ops[2] = { add, mul };
    printf("ops: %d %d\n", ops[0](6, 7), (*ops[1])(6, 7));

    printf("hash: %u\n", hash("hello world"));
    unsigned u = 3000000000u;
    printf("unsigned: %u %u %d\n", u / 7, u >> 28, u > 5);
    int neg = -17;
    printf("signed: %d %d %d\n", neg / 5, neg % 5, neg >> 1);
    unsigned char uc = 250; uc += 10; signed char sc = 127; sc++;
    printf("chars: %d %d\n", uc, sc);
    long long big = 1LL << 40;
    printf("big: %lld\n", big + 1);
    double d = 1.0 / 3;
    printf("double: %.6f %d\n", d * 3, (int)(d * 100));

    for (int i = 0; i < 3; i++) for (int j = 0; j < 4; j++) grid[i][j] = i * 10 + j;
    int (*row)[4] = grid + 1;
    printf("grid: %d %d %zu\n", grid[2][3], row[1][2], sizeof grid);

    struct Flags f = { 5, 17, -3 };
    f.b += 20;
    printf("bits: %d %d %d %zu\n", f.a, f.b, f.c, sizeof f);
    union Pun pun; pun.f = 1.0f;
    printf("pun: %x\n", pun.u);

    printf("fib: %d\n", fib(20));
    int id1 = next_id(), id2 = next_id(), id3 = next_id() + counter++;
    printf("ids: %d %d %d\n", id1, id2, id3);
    printf("colors: %s %s %s %d\n", color_name(RED), color_name(GREEN), color_name(BLUE), BLUE);
    printf("names: %s %s\n", names[1], names[2]);

    int x = 1, y = 2;
    swap(&x, &y);
    printf("swap: %d %d\n", x, y);
    strcpy(buf + 2, " there");
    printf("buf: %s (%zu)\n", buf, strlen(buf));
    char *s = buf;
    int vowels = 0;
    while (*s) { switch (*s++) { case 'a': case 'e': case 'i': case 'o': case 'u': vowels++; } }
    printf("vowels: %d\n", vowels);
    int k = 0, total = 0;
    do { total += k; } while (++k < 5);
    printf("loop: %d %d %d\n", total, k, (k > 3) && (total < 100));
    printf("args: %d %d\n", argc, count_args(argc, argv));
    return counter == 11 ? 0 : 1;
}
