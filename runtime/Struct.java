/** Base of the classes generated for C structs and unions. An instance is a typed pointer to the struct in
    {@link Mem}'s memory - it owns no data itself, so taking addresses of members, casts, memcpy and arrays of structs
    keep working. Members are reached through generated accessors ({@code v.x()} reads, {@code v.x(5)} writes), and
    C functions whose first parameter is a pointer to the struct become instance methods. */
public abstract class Struct implements Ptr {
    protected final Ptr p;
    protected Struct(Ptr p) { this.p = p instanceof Struct s ? s.p : p; }

    public long addr() { return p.addr(); }
    public CType type() { return p.type(); }
    public Ptr add(long n) { return p.add(n); }
    public Ptr off(long bytes) { return p.off(bytes); }
    public Ptr cast(CType t) { return p.cast(t); }
    public long diff(Ptr o) { return p.diff(o); }
    public byte i8() { return p.i8(); }
    public byte i8s(byte v) { return p.i8s(v); }
    public short i16() { return p.i16(); }
    public short i16s(short v) { return p.i16s(v); }
    public int i32() { return p.i32(); }
    public int i32s(int v) { return p.i32s(v); }
    public long i64() { return p.i64(); }
    public long i64s(long v) { return p.i64s(v); }
    public float f32() { return p.f32(); }
    public float f32s(float v) { return p.f32s(v); }
    public double f64() { return p.f64(); }
    public double f64s(double v) { return p.f64s(v); }
    public Ptr ptr(CType t) { return p.ptr(t); }
    public <T extends Ptr> T ptrs(T v) { return p.ptrs(v); }

    @Override public boolean equals(Object o) { return o instanceof Ptr q && q.addr() == addr(); }
    @Override public int hashCode() { return Long.hashCode(addr()); }
    @Override public String toString() { return p.toString(); }
}
