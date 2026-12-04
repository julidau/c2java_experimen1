/* struct classes: accessors, methods, nesting, unions, arrays, function pointers */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { int x, y; } Point;               /* anonymous struct named by its typedef */
typedef struct rect_s { Point lo, hi; char name[8]; } Rect;
struct Shape { int kind; union { Rect r; struct { Point c; int radius; }; }; int type, add; };
typedef struct Stack Stack;                       /* opaque until defined below */
Stack *stack_new(int cap);
void stack_push(Stack *s, int v);
int stack_pop(Stack *s);
void stackFree(Stack *s);
struct Stack { int *data; int n, cap; struct Stack *self; };

Point origin = { 0, 0 };
static Rect unit = { { 0, 0 }, { 1, 1 }, "unit" };

int point_dist2(const Point *a, const Point *b) { int dx = a->x - b->x, dy = a->y - b->y; return dx * dx + dy * dy; }
Point point_mid(const Point *a, const Point *b) { Point m = { (a->x + b->x) / 2, (a->y + b->y) / 2 }; return m; }
void point_move(Point *p, int dx, int dy) { p->x += dx; p->y += dy; }
int rect_area(const Rect *r) { return (r->hi.x - r->lo.x) * (r->hi.y - r->lo.y); }
void rect_grow(Rect *r, int d) { point_move(&r->lo, -d, -d); point_move(&r->hi, d, d); }
static int *rect_xref(Rect *r) { return &r->hi.x; }

Stack *stack_new(int cap) {
    Stack *s = malloc(sizeof *s);
    s->data = calloc(cap, sizeof(int)); s->n = 0; s->cap = cap; s->self = s;
    return s;
}
void stack_push(Stack *s, int v) {
    if (s->n == s->cap) { s->cap *= 2; s->data = realloc(s->data, s->cap * sizeof(int)); }
    s->data[s->n++] = v;
}
int stack_pop(Stack *s) { return s->data[--s->n]; }
void stackFree(Stack *s) { free(s->data); free(s); }
int stack_sum(Stack *s) { int t = 0; while (s->n) t += stack_pop(s); return t; }
void stack_swap(Stack **a, Stack **b) { Stack *t = *a; *a = *b; *b = t; }
int shape_area(struct Shape *sh) {
    switch (sh->kind) {
    case 0: return rect_area(&sh->r);
    default: return 3 * sh->radius * sh->radius;
    }
}
static void addr_recv(Point *p) { Point **pp = &p; (*pp)->x = 42; }
static void walk(Point *p, int n) { while (n--) { p->y = n; p++; } }

int main(void) {
    Point a = { 1, 2 }, b = { .y = 10, .x = 7 };
    printf("dist2 %d\n", point_dist2(&a, &b));
    Point m = point_mid(&a, &b);
    printf("mid %d %d\n", m.x, m.y);
    point_move(&m, 1, -1); m.x++; ++m.y; m.y *= 2;
    printf("moved %d %d\n", m.x, m.y);

    Rect r = { { 0, 0 }, { 3, 4 }, "box" };
    rect_grow(&r, 1);
    printf("rect %s %d lo=%d,%d\n", r.name, rect_area(&r), r.lo.x, r.lo.y);
    *rect_xref(&r) = 10;
    printf("xref %d area %d unit %s %d\n", r.hi.x, rect_area(&r), unit.name, rect_area(&unit));
    Rect r2 = r; r2.lo = origin; r2.name[0] = 'B';
    printf("copy %s %s %d %d\n", r.name, r2.name, r.lo.x, r2.lo.x);

    struct Shape shapes[3];
    memset(shapes, 0, sizeof shapes);
    shapes[0].kind = 0; shapes[0].r = r;
    shapes[1].kind = 1; shapes[1].radius = 2; shapes[1].c = a;
    shapes[2].kind = 1; shapes[2].radius = 1; shapes[2].type = 7; shapes[2].add = 8;
    int total = 0;
    for (struct Shape *sh = shapes; sh < shapes + 3; sh++) total += shape_area(sh);
    printf("shapes %d %d %d c=%d,%d\n", total, shapes[2].type + shapes[2].add, (int)sizeof(struct Shape), shapes[1].c.x, shapes[1].c.y);

    Stack *s = stack_new(2), *t = stack_new(1);
    for (int i = 1; i <= 5; i++) stack_push(s, i * i);
    stack_push(t, 100);
    stack_swap(&s, &t);
    int top = stack_pop(t);
    printf("stack %d %d self=%d\n", top, stack_sum(t), s->self == s);
    printf("stack2 %d\n", stack_sum(s));
    void (*fp)(Stack *, int) = stack_push;
    fp(s, 9); fp(s, 1);
    printf("fp %d\n", stack_sum(s));
    stackFree(s); stackFree(t);

    Point pts[4] = { { 1, 1 }, { 2, 2 }, { 3, 3 }, { 4, 4 } };
    walk(pts, 4);
    Point *q = pts;
    q++->x += 100; (q++)->x++;
    printf("pts %d %d %d %d | %d %d %d\n", pts[0].x, pts[1].x, pts[2].x, pts[3].x, pts[0].y, pts[3].y, q->x);
    addr_recv(&pts[3]);
    printf("addr %d %ld\n", pts[3].x, (long)(&pts[3] - pts));
    return 0;
}
