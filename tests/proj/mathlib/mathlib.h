#ifndef MATHLIB_H
#define MATHLIB_H
#include <stddef.h>
typedef struct Vec { int x, y; } Vec;
typedef struct Node { int value; struct Node *next; } Node;
typedef int (*binop)(int, int);
Vec vec_add(Vec a, Vec b);
long vec_dot(const Vec *a, const Vec *b);
void vec_scale(Vec *v, int k);
Node *list_push(Node *head, int v);
int list_sum(const Node *n);
void list_free(Node *n);
int fold(const int *a, size_t n, binop f, int init);
int add(int a, int b);
int mul(int a, int b);
unsigned hash(const char *s);
void sort_ints(int *a, int n);
#endif
