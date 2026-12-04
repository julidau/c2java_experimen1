#include <stdio.h>
#include <stddef.h>
/* typedef shadowing, casts vs. parenthesized exprs, declarators */
typedef int T;
typedef struct P { int x, y : 4; unsigned : 0; struct { int a; }; } P;
enum E { A, B = 5, C, };
static int (*fp)(int);                 // pointer to function
int (*(*g)(int))[3];                   /* ptr to fn returning ptr to array */
static int sq(int v) { return v * v; }
int kr(a, b) int a; char b; { return a - b; }   /* K&R */
#define SHOW(e) printf("%-28s = %ld\n", #e, (long)(e))
int main(void) {
  int a = 7, b = 3, c = 2, *p = &a, arr[] = { [2] = 9, [0] = 1, };
  T x = (T)-1;                         /* cast */
  SHOW(a - b - c); SHOW(a / b * c); SHOW(a << b >> c); SHOW(a - -b);
  SHOW(a ? b : c ? 4 : 5); SHOW((a) * *p); SHOW((T) * p); SHOW(sizeof (T) * 2);
  SHOW(sizeof a + 1); SHOW(a & b | c ^ a); SHOW(a || b && 0); SHOW(!a == 0);
  SHOW(a = b = 4); SHOW(a += b -= 1); SHOW((a, b, c)); SHOW(a ?: 99);
  SHOW(arr[2] + 2[arr] + arr[1]); SHOW(x); SHOW(-~a++ + --b);
  { T T = 5; SHOW(T * 2); }            /* variable shadows typedef */
  SHOW(((P){ .x = 3, .y = -2 }).x + ((P){ 1, 1 }).y);
  SHOW(({ int t = a; t * 10; }));     /* statement expression */
  SHOW(_Generic(a, int: 1, default: 2) + _Generic(1.0, int: 10, default: 20));
  SHOW(offsetof(P, x) + sizeof(P)); SHOW(C); SHOW(kr(100, 'a'));
  fp = sq; SHOW((*fp)(5) + fp(2)); SHOW((int)sizeof(int[3]) / (int)sizeof *p);
  SHOW(c > b > a); SHOW(a % b * c / 1); SHOW(1 ? 2 : 3 ? 4 : 5);
  for (int i = 0, j = 10; i < j; i += 3, j--) if (i & 1) continue; else a++;
  switch (a) { case 0 ... 3: b = 1; break; default: lab: b = 2; }
  SHOW(a); SHOW(b);
  return 0;
}
