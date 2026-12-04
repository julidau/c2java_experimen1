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
| `c2java.py` | ~1450 lines Python | AST → Java: one class per folder, C functions as static methods, structs as nested classes with accessors and methods. |
| `runtime/` | ~270 lines Java | `Mem` (singleton pointer factory: malloc/calloc/realloc/free, stack frames, lookup table of live blocks), `Ptr` (typed pointer interface), `CType` (runtime type descriptors), `Struct` (base of the struct classes). |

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
* **Structs → nested classes.** Every struct/union defined at file scope of a translated
  folder becomes a `public static final class` inside that folder's class (`mathlib.Vec`),
  named after its typedef or tag. An instance is a *typed pointer* (`Vec extends Struct`,
  `Struct implements Ptr`): the bytes stay in `Mem`, so `&s.field`, casts, `memcpy`, unions and
  arrays of structs keep C semantics. Members become accessors: `v.x()` reads, `v.x(5)`
  writes; nested structs and arrays return views (`r.hi().x()`, `r.name()`). The class
  registers its `CType` with a view factory, so any pointer of that type the factory hands out
  (casts, loads, `malloc` results, `NULL`) is an instance of the class: `Vec.at(p)` is
  `(Vec*)p`, `Vec.NULL` is a typed null you can still call methods on, `Vec.alloca()` and
  `Vec.global()` allocate one.
* **Functions → methods.** A function defined in the struct's folder whose first parameter
  is a pointer to the struct becomes an instance method, with the struct name stripped from
  the function name where that is unambiguous: `vec_dot(&a, &b)` → `a.dot(b)`,
  `list_push(list, 1)` → `list.list_push(1)`. It is called the same way through any pointer,
  including from other folders. Everything else stays `static`.
* **External calls.** Functions defined in another translated folder are called on that class
  (`mathlib.vec_add(a, b)`); functions only declared in a header are called on a class named
  after the header (`printf` → `stdio.printf`, `strlen` → `string.strlen`). Those classes are
  *not* provided — only `malloc`/`calloc`/`realloc`/`free` are implemented (by `Mem`).
* **Comments** from the C source are carried into the Java output.

Example (`tests/generated/` has full outputs):

```c
typedef struct Node { int value; struct Node *next; } Node;
Node *list_push(Node *head, int v) { Node *n = malloc(sizeof *n); n->value = v; n->next = head; return n; }
int list_sum(const Node *n) { return n ? n->value + list_sum(n->next) : 0; }
/* caller */ Node *list = NULL; list = list_push(list, 4); printf("%d\n", list_sum(list));
```
```java
public final class mathlib {
    public static final class Node extends Struct {
        public static final CType TYPE = CType.struct("mathlib.Node", 16, Node::new);
        public static final Node NULL = at(Mem.NULL);
        public static Node at(Ptr p) { return (Node) p.cast(TYPE); }  // (Node*) p
        ...
        public int value() { return p.i32(); }
        public int value(int v) { return p.i32s(v); }
        public Node next() { return (Node) p.off(8).ptr(Node.TYPE); }
        public Node next(Node v) { return p.off(8).ptrs(v); }

        public Node list_push(int v) {
            Node n = Node.at(M.malloc(16L));
            n.value(v);
            n.next(this);
            return n;
        }

        public int list_sum() {
            return !this.isNull() ? this.value() + this.next().list_sum() : 0;
        }
    }
}
// caller (another folder)
mathlib.Node list = mathlib.Node.NULL;
list = list.list_push(4);
stdio.printf($s1, list.list_sum());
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
  bitset) and `tests/structs` (struct classes: nested structs, anonymous unions, an opaque
  type, arrays of structs, methods through function pointers, address-taken receivers) with gcc and through Java, and compares the output — identical, with bounds
  checking enabled. `tests/stubs/` holds minimal `stdio`/`string` classes used only by
  these tests. `tests/bugs` shows the memory checks; `tests/tricky` shows graceful
  degradation on unsupported constructs.
