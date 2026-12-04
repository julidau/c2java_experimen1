/** TEST STUB ONLY - a tiny subset of <string.h>. Not part of the translator. */
public final class string {
    public static long strlen(Ptr s) { long n = 0; while (s.add(n).i8() != 0) n++; return n; }
    public static Ptr strcpy(Ptr d, Ptr s) { long i = 0; byte b; do { b = s.add(i).i8(); d.add(i).i8s(b); i++; } while (b != 0); return d; }
    public static int strcmp(Ptr a, Ptr b) {
        for (long i = 0; ; i++) { int x = a.add(i).i8() & 0xFF, y = b.add(i).i8() & 0xFF; if (x != y || x == 0) return x - y; }
    }
    public static Ptr memcpy(Ptr d, Ptr s, long n) { return Mem.get().copy(d, s, n); }
    public static Ptr memset(Ptr d, int c, long n) { for (long i = 0; i < n; i++) d.off(i).i8s((byte) c); return d; }
}
