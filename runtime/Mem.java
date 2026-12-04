import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.*;

/** Pointer factory (singleton). Owns the C address space - one little-endian byte array - and implements
    malloc/calloc/realloc/free, stack frames for locals whose address is taken, string literals, function pointers
    and a lookup table of all live blocks (address -> size, kind, type). Run with -Dcmem.check=true to bounds-check
    every access against that table. */
public final class Mem {
    private static final Mem INSTANCE = new Mem();
    public static Mem get() { return INSTANCE; }
    private Mem() {}

    public static final boolean CHECK = Boolean.getBoolean("cmem.check");
    public static final Ptr NULL = new P(0, CType.VOID);
    static final VarHandle H16 = MethodHandles.byteArrayViewVarHandle(short[].class, ByteOrder.LITTLE_ENDIAN),
        H32 = MethodHandles.byteArrayViewVarHandle(int[].class, ByteOrder.LITTLE_ENDIAN),
        H64 = MethodHandles.byteArrayViewVarHandle(long[].class, ByteOrder.LITTLE_ENDIAN),
        HF = MethodHandles.byteArrayViewVarHandle(float[].class, ByteOrder.LITTLE_ENDIAN),
        HD = MethodHandles.byteArrayViewVarHandle(double[].class, ByteOrder.LITTLE_ENDIAN);

    byte[] heap = new byte[1 << 20];
    private long top = 64;                                       // addresses below 64 are never handed out
    private final TreeMap<Long, Block> live = new TreeMap<>();
    private final HashMap<Long, ArrayDeque<Long>> bins = new HashMap<>();
    private final ArrayList<Block> stack = new ArrayList<>();
    private final HashMap<Long, Fn> fns = new HashMap<>();
    private final HashMap<String, Ptr> strings = new HashMap<>();
    private final Block[] rets = new Block[16];
    private int ret;

    /** A live allocation. */
    public static final class Block {
        public final long addr, size, requested; public final String kind; public CType type;
        Block(long a, long s, long r, String k, CType t) { addr = a; size = s; requested = r; kind = k; type = t; }
        @Override public String toString() { return kind + " block 0x" + Long.toHexString(addr) + "[" + requested + "] of " + type; }
    }
    /** A C function reachable through a function pointer. */
    public interface Fn { Object call(Object... args); }

    private Block alloc(long n, CType t, String kind) {
        long sz = Math.max(16, (n + 15) & ~15L), a;
        ArrayDeque<Long> bin = bins.get(sz);
        if (bin != null && !bin.isEmpty()) { a = bin.pop(); Arrays.fill(heap, (int) a, (int) (a + sz), (byte) 0); }
        else {
            a = top; top += sz;
            if (top > heap.length) heap = Arrays.copyOf(heap, (int) Math.min(Integer.MAX_VALUE - 8, Math.max(top, heap.length * 2L)));
        }
        Block b = new Block(a, sz, n, kind, t);
        live.put(a, b);
        return b;
    }
    private void release(Block b) { live.remove(b.addr); bins.computeIfAbsent(b.size, k -> new ArrayDeque<>()).push(b.addr); }

    public Ptr malloc(long n) { return new P(alloc(n, CType.VOID, "heap").addr, CType.VOID); }
    public Ptr calloc(long n, long size) { return malloc(n * size); }
    public Ptr realloc(Ptr p, long n) {
        if (p.isNull()) return malloc(n);
        Block b = heapBlock(p, "realloc");
        Ptr q = malloc(n);
        System.arraycopy(heap, (int) b.addr, heap, (int) q.addr(), (int) Math.min(b.requested, n));
        release(b);
        return q;
    }
    public void free(Ptr p) { if (!p.isNull()) release(heapBlock(p, "free")); }
    private Block heapBlock(Ptr p, String op) {
        Block b = live.get(p.addr());
        if (b == null || !b.kind.equals("heap")) throw new IllegalStateException(op + "(): invalid pointer " + p);
        return b;
    }

    /** The live block containing {@code addr}, or null. */
    public Block lookup(long addr) {
        Map.Entry<Long, Block> e = live.floorEntry(addr);
        return e != null && addr < e.getKey() + e.getValue().size ? e.getValue() : null;
    }
    int check(long a, int n) {
        if (CHECK) { Block b = lookup(a); if (b == null || a + n > b.addr + Math.max(b.requested, 1)) throw new IllegalStateException("invalid access to 0x" + Long.toHexString(a) + (b == null ? " (no block)" : " beyond " + b)); }
        return (int) a;
    }

    // stack frames: locals that live in memory (arrays, structs, address-taken scalars)
    public int frame() { return stack.size(); }
    public void unframe(int f) { while (stack.size() > f) release(stack.remove(stack.size() - 1)); }
    public <T extends Ptr> T alloca(long n, CType t) { Block b = alloc(n, t, "stack"); stack.add(b); return make(b.addr, t); }
    public <T extends Ptr> T global(long n, CType t) { return make(alloc(n, t, "global").addr, t); }
    /** Copy of a struct returned by value; valid until 16 further struct returns. */
    public <T extends Ptr> T ret(T src, long n) {
        if (rets[ret] != null) release(rets[ret]);
        Block b = rets[ret] = alloc(n, src.type(), "return value"); ret = (ret + 1) % rets.length;
        return copy(make(b.addr, src.type()), src, n);
    }

    public Ptr ptr(long addr, CType t) { return addr == 0 && t.view == null ? NULL : make(addr, t); }
    /** A pointer of type t; for a struct class type, an instance of that class (the type's view). */
    @SuppressWarnings("unchecked")
    static <T extends Ptr> T make(long addr, CType t) { P p = new P(addr, t); return (T) (t.view == null ? p : t.view.apply(p)); }
    public Ptr str(String s) {                                 // string literal (chars are ISO-8859-1 bytes)
        return strings.computeIfAbsent(s, k -> {
            byte[] b = k.getBytes(StandardCharsets.ISO_8859_1);
            Block blk = alloc(b.length + 1, CType.arr(CType.I8, b.length + 1), "string");
            System.arraycopy(b, 0, heap, (int) blk.addr, b.length);
            return new P(blk.addr, CType.I8);
        });
    }
    public <T extends Ptr> T copy(T dst, Ptr src, long n) { System.arraycopy(heap, check(src.addr(), (int) n), heap, check(dst.addr(), (int) n), (int) n); return dst; }
    public String string(Ptr p) {                               // C string -> Java String
        int a = (int) p.addr(), e = a;
        while (heap[e] != 0) e++;
        return new String(heap, a, e - a, StandardCharsets.ISO_8859_1);
    }
    public Ptr argv(String prog, String[] args) {
        Ptr v = alloca(8L * (args.length + 2), CType.ptr(CType.I8));
        v.ptrs(str(prog));
        for (int i = 0; i < args.length; i++) v.add(i + 1).ptrs(str(args[i]));
        return v;
    }

    // function pointers
    public Ptr fn(String name, Fn f) { Block b = alloc(1, CType.FN, "function " + name); fns.put(b.addr, f); return new P(b.addr, CType.FN); }
    public Object call(Ptr p, Object... args) {
        Fn f = fns.get(p.addr());
        if (f == null) throw new IllegalStateException("call through invalid function pointer " + p);
        return f.call(args);
    }

    // helpers used by generated code
    public static boolean eq(Ptr a, Ptr b) { return a.addr() == b.addr(); }
    public static int cmp(Ptr a, Ptr b) { return Long.compareUnsigned(a.addr(), b.addr()); }
    public static byte first(byte a, Object b) { return a; }
    public static short first(short a, Object b) { return a; }
    public static int first(int a, Object b) { return a; }
    public static long first(long a, Object b) { return a; }
    public static float first(float a, Object b) { return a; }
    public static double first(double a, Object b) { return a; }
    public static <T extends Ptr> T first(T a, Object b) { return a; }
    public static <T> T seq(Object a, T b) { return b; }
    public static void eval(Object o) {}
    public static double u2d(long v) { return v >= 0 ? v : ((v >>> 1) | (v & 1)) * 2.0; }
    public static long d2u(double d) { return d < 9.223372036854775807E18 ? (long) d : (long) (d - 9.223372036854775807E18) ^ Long.MIN_VALUE; }
}

final class P implements Ptr {
    private final long a; private final CType t;
    P(long a, CType t) { this.a = a; this.t = t; }
    private static byte[] h() { return Mem.get().heap; }
    private int at(int n) { return Mem.get().check(a, n); }
    public long addr() { return a; }
    public CType type() { return t; }
    public Ptr add(long n) { return Mem.make(a + n * t.size, t); }
    public Ptr off(long b) { return Mem.make(a + b, t); }
    public Ptr cast(CType nt) { return Mem.make(a, nt); }
    public long diff(Ptr o) { return (a - o.addr()) / t.size; }
    public byte i8() { return h()[at(1)]; }
    public byte i8s(byte v) { h()[at(1)] = v; return v; }
    public short i16() { return (short) Mem.H16.get(h(), at(2)); }
    public short i16s(short v) { Mem.H16.set(h(), at(2), v); return v; }
    public int i32() { return (int) Mem.H32.get(h(), at(4)); }
    public int i32s(int v) { Mem.H32.set(h(), at(4), v); return v; }
    public long i64() { return (long) Mem.H64.get(h(), at(8)); }
    public long i64s(long v) { Mem.H64.set(h(), at(8), v); return v; }
    public float f32() { return (float) Mem.HF.get(h(), at(4)); }
    public float f32s(float v) { Mem.HF.set(h(), at(4), v); return v; }
    public double f64() { return (double) Mem.HD.get(h(), at(8)); }
    public double f64s(double v) { Mem.HD.set(h(), at(8), v); return v; }
    public Ptr ptr(CType pt) { return Mem.get().ptr(i64(), pt); }
    public <T extends Ptr> T ptrs(T v) { i64s(v.addr()); return v; }
    @Override public boolean equals(Object o) { return o instanceof Ptr p && p.addr() == a; }
    @Override public int hashCode() { return Long.hashCode(a); }
    @Override public String toString() { Mem.Block b = Mem.get().lookup(a); return "(" + t + "*)0x" + Long.toHexString(a) + (b == null ? "" : " in " + b); }
}
