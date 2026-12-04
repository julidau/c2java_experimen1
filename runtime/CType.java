import java.util.HashMap;
import java.util.Map;
import java.util.function.Function;

/** Runtime C type descriptor carried by every {@link Ptr}: name, size in bytes, and the element type for pointers/arrays.
    A struct translated to a Java class registers itself with {@link #struct}: every pointer created with that type
    (casts, loads, malloc results, NULL) is then handed out as an instance of that class. */
public final class CType {
    private static final Map<String, CType> POOL = new HashMap<>();
    public final String name;
    public final long size;
    public final CType of;
    /** Typed view factory: wraps a raw pointer of this type into its struct class (null for other types). */
    Function<Ptr, ? extends Ptr> view;

    private CType(String name, long size, CType of) { this.name = name; this.size = size; this.of = of; }

    private static CType intern(String name, long size, CType of) {
        CType t = POOL.get(name);
        if (t == null) POOL.put(name, t = new CType(name, size, of));
        return t;
    }
    public static CType named(String name, long size) { return intern(name, size, null); }
    public static CType ptr(CType t) { return intern(t.name + "*", 8, t); }
    public static CType arr(CType t, long n) { return intern(t.name + "[" + n + "]", t.size * n, t); }
    /** The type of a struct class; {@code view} turns a raw pointer into an instance of that class. */
    public static CType struct(String name, long size, Function<Ptr, ? extends Ptr> view) {
        CType t = named(name, size);
        if (t.view == null) t.view = view;
        return t;
    }

    public static final CType VOID = named("void", 1), FN = named("function", 1), BOOL = named("_Bool", 1),
        I8 = named("char", 1), U8 = named("unsigned char", 1), I16 = named("short", 2), U16 = named("unsigned short", 2),
        I32 = named("int", 4), U32 = named("unsigned int", 4), I64 = named("long", 8), U64 = named("unsigned long", 8),
        F32 = named("float", 4), F64 = named("double", 8), F128 = named("long double", 16);

    @Override public String toString() { return name; }
}
