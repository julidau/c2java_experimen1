/** TEST STUB ONLY - a tiny subset of <stdio.h> so the generated classes can run. Not part of the translator. */
public final class stdio {
    public static int printf(Ptr fmt, Object... a) { String s = format(Mem.get().string(fmt), a); System.out.print(s); return s.length(); }
    public static int puts(Ptr s) { System.out.println(Mem.get().string(s)); return 0; }
    public static int putchar(int c) { System.out.print((char) (c & 0xFF)); return c; }
    static String format(String f, Object[] a) {
        StringBuilder o = new StringBuilder(); int ai = 0;
        for (int i = 0; i < f.length(); i++) {
            char c = f.charAt(i);
            if (c != '%') { o.append(c); continue; }
            int j = i + 1;
            while ("-+ #0".indexOf(f.charAt(j)) >= 0) j++;
            while (Character.isDigit(f.charAt(j)) || f.charAt(j) == '.') j++;
            String fl = f.substring(i + 1, j);
            while ("hlLqjzt".indexOf(f.charAt(j)) >= 0) j++;
            char cv = f.charAt(j); i = j;
            if (cv == '%') { o.append('%'); continue; }
            Object v = a[ai++];
            long u = v instanceof Integer x ? Integer.toUnsignedLong(x) : v instanceof Number n ? n.longValue() : 0;
            switch (cv) {
                case 'd', 'i' -> o.append(String.format("%" + fl + "d", ((Number) v).longValue()));
                case 'u' -> o.append(Long.toUnsignedString(u));
                case 'x' -> o.append(Long.toHexString(u));
                case 'X' -> o.append(Long.toHexString(u).toUpperCase());
                case 'c' -> o.append((char) (((Number) v).intValue() & 0xFF));
                case 's' -> o.append(String.format("%" + fl + "s", Mem.get().string((Ptr) v)));
                case 'p' -> o.append("0x").append(Long.toHexString(((Ptr) v).addr()));
                default -> o.append(String.format("%" + fl + cv, ((Number) v).doubleValue()));
            }
        }
        return o.toString();
    }
}
