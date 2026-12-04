#define SQ(x) ((x) * (x)) /* square */
int f(int n) {
  // sum of squares
  int s = 0;
  for (int i = 0; i < n; i++) s += SQ(i);
  return s;
}
