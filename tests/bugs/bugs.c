#include <stdlib.h>
#include <stdio.h>
int overflow(void) {
    int *a = malloc(4 * sizeof(int));
    int s = 0;
    for (int i = 0; i <= 4; i++) s += a[i];   /* off by one */
    free(a);
    return s;
}
void double_free(void) { char *p = malloc(10); free(p); free(p); }
int uses_goto(int n) { if (n < 0) goto fail; return n; fail: return -1; }
int main(int argc, char **argv) {
    if (argc > 1 && argv[1][0] == 'g') printf("%d\n", uses_goto(3));
    if (argc > 1 && argv[1][0] == 'o') printf("%d\n", overflow());
    if (argc > 1 && argv[1][0] == 'd') double_free();
    return 0;
}
