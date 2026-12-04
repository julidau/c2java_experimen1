# c2java_experiment1

An experiment in compact compiler tooling: a tiny C preprocessor, a C parser that emits a
lossless JSON AST, a formatter that turns the AST back into the identical C program, and a
translator that turns folders of C files into Java classes.

```
file.c ──cpp──▶ preprocessed C ──cc2ast──▶ JSON AST ──ast2c.py──▶ identical C
   (comments kept)                                   └─c2java.py─▶ Java classes
```

| Tool | Size | What it does |
|------|------|--------------|
| `cpp.c` | ~140 lines C | C preprocessor: macros (incl. `#`, `##`, variadic), conditionals, `#include`, `-D`/`-I`. **Comments are kept verbatim** instead of being replaced by a space. Emits `# 1 "file"` line markers. |
| `cc2ast.c` | ~200 lines C | C11 + common GNU extensions parser → JSON AST. Each node keeps the whitespace/comments ("trivia") before the tokens it implies in a `w` array, so nothing is lost. |
| `ast2c.py` | ~110 lines Python | AST → C. Byte-identical round trip. `-p` prints every expression fully parenthesized (used to verify the tree structure). |
| `c2java.py` | ~1200 lines Python | AST → Java: one class per folder, every C function a static method. |
| `runtime/` | ~220 lines Java | `Mem` (singleton pointer factory: malloc/calloc/realloc/free, stack frames, lookup table of live blocks), `Ptr` (typed pointer interface), `CType` (runtime type descriptors). |

## Build and use

```sh
make                                   # builds ./cpp and ./cc2ast
./cpp -Iinclude file.c | ./cc2ast > file.json
python3 ast2c.py file.json             # prints the preprocessed source again, byte for byte

python3 c2java.py -o out/ path/to/mathlib path/to/app
javac -d classes out/*.java your/stdio.java ...   # you provide classes for external headers
java -cp classes app arg1 arg2
make test                              # C vs. Java output comparison + parser round trip
```

`c2java.py` uses `gcc -dM -E` for predefined macros and the gcc include directory when gcc is
available; the toolchain itself does not depend on gcc.

## The C → Java translation

* **Folders → classes.** All `.c` files in a folder become one `public final class <folder>`.
  `static` functions with clashing names in different files are renamed (`helper_vec`).
* **Pointers.** C memory is one flat little-endian address space owned by `Mem.get()`. Arrays,
  structs and variables whose address is taken live there; every other scalar stays a Java
  local/field. Pointers are `Ptr` handles (address + runtime `CType`), so arithmetic is scaled
  correctly and casts are tracked. Struct layouts follow gcc x86-64 (incl. bit-fields), so
  casts, unions, `char**`, `&local`, struct copies and function pointers behave like C.
  Run with `-Dcmem.check=true` to bounds-check every access against the block lookup table;
  invalid/double `free` is always reported.
* **External calls.** Functions defined in another translated folder are called on that class
  (`mathlib.vec_add(a, b)`); functions only declared in a header are called on a class named
  after the header (`printf` → `stdio.printf`, `strlen` → `string.strlen`). Those classes are
  *not* provided — only `malloc`/`calloc`/`realloc`/`free` are implemented (by `Mem`).
* **Comments** from the C source are carried into the Java output.

Example (`tests/generated/` has full outputs):

```c
long vec_dot(const Vec *a, const Vec *b) { return (long)a->x * b->x + (long)a->y * b->y; }
```
```java
public static long vec_dot(Ptr a, Ptr b) {
    return (long) a.i32() * (long) b.i32() + (long) a.off(4).i32() * (long) b.off(4).i32();
}
```

### Limitations

Not supported (the function gets a warning and a body that throws
`UnsupportedOperationException`): `goto`, `setjmp`, defining variadic functions, compound
literals, statement expressions, `switch` on `long`. External classes receive `Ptr` handles
into the factory's memory. Struct return values use a ring of 16 temporary buffers. Java
evaluates arguments left to right (C leaves the order unspecified). The output is C-shaped
Java, not idiomatic Java.

## Testing

* **Parser:** 195 real C files (≈888k preprocessed lines: glibc headers, Go cgo, Python, Ruby,
  X11 sources) round-trip byte for byte; their fully parenthesized versions compile to
  identical assembly with gcc, and `tests/parser/tricky.c` prints identical output when
  parenthesized (a deliberate associativity bug in the parser is caught).
* **Preprocessor:** the C11 §6.10.3.5 examples produce the standard's output
  (`tests/cpp/run.sh`); it preprocesses its own source with glibc headers and gcc compiles it.
* **Translator:** `tests/runall.sh` builds `tests/proj` (two folders: structs by value,
  linked lists, callbacks, bit-fields, unions, recursion, strings, argv) and `tests/algo`
  (generic `void*` sort, hash map with `struct entry **`, expression parser, matrices,
  bitset) with gcc and through Java, and compares the output — identical, with bounds
  checking enabled. `tests/stubs/` holds minimal `stdio`/`string` classes used only by
  these tests. `tests/bugs` shows the memory checks; `tests/tricky` shows graceful
  degradation on unsupported constructs.
