/** A typed C pointer handed out by {@link Mem}. Arithmetic is scaled by the pointee type, loads/stores are little-endian.
    Setters return the stored value so that C assignments can be used as expressions. Pointers to translated structs
    are instances of the struct's class (see {@link Struct}). */
public interface Ptr {
    long addr();
    CType type();                       // pointee type
    Ptr add(long n);                    // p + n (scaled by sizeof(*p))
    Ptr off(long bytes);                // byte offset, keeps the type (struct members)
    Ptr cast(CType t);                  // (T*)p
    long diff(Ptr o);                   // p - q in elements
    default boolean isNull() { return addr() == 0; }

    byte i8();     byte i8s(byte v);
    short i16();   short i16s(short v);
    int i32();     int i32s(int v);
    long i64();    long i64s(long v);
    float f32();   float f32s(float v);
    double f64();  double f64s(double v);
    Ptr ptr(CType pointee);             // load a pointer stored at this address
    <T extends Ptr> T ptrs(T v);
}
