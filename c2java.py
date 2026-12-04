#!/usr/bin/env python3
"""c2java.py - translate C into Java. Every folder becomes one class named after the folder, every C function a
static method (or struct method, below). Pipeline per .c file: cpp (with line markers) -> cc2ast (JSON AST) -> this translator.

Memory model (runtime/*.java): one flat C address space owned by the Mem singleton (malloc/free, stack frames,
lookup table of live blocks). Pointers are Ptr handles (address + runtime CType); arrays, structs and variables
whose address is taken live in that memory, all other scalars are plain Java locals/fields.
Calls to functions defined in another translated folder go to that folder's class; calls to functions that are
only declared in a header go to a class named after the header (printf -> stdio.printf). Only malloc, calloc,
realloc and free are implemented here (by Mem).

Structs and unions defined in a translated folder become nested classes of the folder class (typed views of the
struct in Mem, see runtime/Struct.java); a function whose first parameter points to such a struct becomes an
instance method of it.

Usage: c2java.py [-o outdir] [-I dir]... folder [folder...]"""
import json, os, re, subprocess, sys, tempfile
from collections import deque
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ast2c


class Unsup(Exception): pass


JKW = set('''abstract assert boolean break byte case catch char class const continue default do double else enum
extends final finally float for goto if implements import instanceof int interface long native new package private
protected public return short static strictfp super switch synchronized this throw throws transient try void volatile
while true false null var record yield sealed permits M Mem Ptr CType String Object System Math Integer Long'''.split())
def jid(n): return n + '_' if n in JKW else n


# ------------------------------------------------------------------ C types
def I(n, u=0): return ('i', n, u)
INT, UINT, LONG, ULONG, CHAR, UCHAR = I(4), I(4, 1), I(8), I(8, 1), I(1), I(1, 1)
FLT, DBL, LDBL, VOID, CBOOL, Z = ('f', 4), ('f', 8), ('f', 16), ('v',), ('B',), ('z',)   # Z: Java boolean


class Struct:
    anon = 0
    def __init__(s, tag, union):
        s.named = bool(tag)
        if not tag: Struct.anon += 1; tag = 'anon%d' % Struct.anon
        s.tag, s.union, s.fields, s.size, s.align, s.done, s.why = tag, union, [], 0, 1, False, ''
        s.home = s.jname = None                  # folder class and nested class name of a struct translated to a class
    def layout(s, members):                      # gcc x86-64 rules, including bit-fields
        bit = 0
        for name, t, w in members:
            a, sz = align(t), size(t)
            if w is None:
                off = 0 if s.union else (bit + 8 * a - 1) // (8 * a) * a
                s.fields.append((name, t, off, None))
                bit = max(bit, (off + sz) * 8)
                s.align = max(s.align, a)
                continue
            B = 8 * sz
            if w == 0: bit = (bit + B - 1) // B * B; continue
            pos = 0 if s.union else bit if bit // B == (bit + w - 1) // B else (bit + B - 1) // B * B
            s.fields.append((name, t, pos // B * sz, (pos % B, w)))
            bit = max(bit, pos + w)
            if name: s.align = max(s.align, a)
        s.size = ((bit + 7) // 8 + s.align - 1) // s.align * s.align
        s.done = True
    def field(s, n):
        for name, t, off, bf in s.fields:
            if name == n: return t, off, bf
            if name is None and t[0] == 's':
                r = t[1].field(n)
                if r: return r[0], off + r[1], r[2]
        return None
    def flat(s, base=0):                         # named members, anonymous struct/union members flattened
        for name, t, off, bf in s.fields:
            if name is None and t[0] == 's': yield from t[1].flat(base + off)
            elif name is not None: yield name, t, base + off, bf
    def byoff(s, off, t, bf):
        for name, ft, o, b in s.flat():
            if o == off and ft == t and b == bf: return name


# names a struct class must not use for accessors/methods (Ptr, Struct and Object members, generated statics)
RESERVED = set('''addr type add off cast diff isNull i8 i8s i16 i16s i32 i32s i64 i64s f32 f32s f64 f64s ptr ptrs equals
hashCode toString getClass notify notifyAll wait clone finalize at alloca global'''.split())
JTYPES = set('Struct Mem Ptr CType P String Object Math System Integer Long Short Byte Double Float Boolean Character '
             'Override Function Number Class Void Thread Exception Error Runtime'.split())
def accn(n): j = jid(n); return j + '_' if j in RESERVED else j    # accessor name of a struct member
def sclass(t):                                   # the class-struct a C type stands for (struct value or pointer to one)
    if t[0] == 'p': t = t[1]
    return t[1] if t[0] == 's' and t[1].home else None
def sref(st): return st.jname if CUR is not None and CUR.name == st.home else st.home + '.' + st.jname


def size(t):
    k = t[0]
    if k in 'if': return t[1]
    if k in 'Bvz': return {'B': 1, 'v': 1, 'z': 4}[k]
    if k == 'p': return 8
    if k == 'a': return size(t[1]) * (t[2] or 0)
    if k == 's':
        if not t[1].done: raise Unsup('incomplete struct %s %s' % (t[1].tag, t[1].why))
        return t[1].size
    if k == 'fn': return 1
    raise Unsup('unsupported type (%s)' % k)
def align(t):
    if t[0] == 'a': return align(t[1])
    if t[0] == 's': size(t); return t[1].align
    return 1 if t[0] == 'fn' else min(size(t), 16)
def jt(t):
    k = t[0]
    if k == 'i':
        if t[1] > 8: raise Unsup('128-bit integers')
        return {1: 'byte', 2: 'short', 4: 'int', 8: 'long'}[t[1]]
    if k == 'f': return 'float' if t[1] == 4 else 'double'
    if k in 'ps' and sclass(t) and (k == 's' or t[1][0] == 's'): return sref(sclass(t))
    if k in 'pasf' or k == 'fn': return 'Ptr'
    if k in 'Bzv': return {'B': 'byte', 'z': 'boolean', 'v': 'void'}[k]
    raise Unsup('unsupported type (%s)' % k)
def acc(t):                                     # Ptr accessor for a scalar type
    if t[0] in 'iB': jt(t); return {1: 'i8', 2: 'i16', 4: 'i32', 8: 'i64'}[size(t)]
    if t[0] == 'f': return 'f32' if t[1] == 4 else 'f64'
    if t[0] == 'p': return 'ptr'
    raise Unsup('no memory accessor for type ' + t[0])
CUR = None                                      # class being generated: composite CTypes become constants in it
def tn(t):
    k = t[0]
    if k == 'i': return ('U' if t[2] else 'I') + str(8 * t[1])
    if k == 'p': return tn(t[1]) + '_p'
    if k == 'a': return '%s_%d' % (tn(t[1]), t[2] or 0)
    if k == 's': return t[1].jname or re.sub(r'\W', '_', t[1].tag)
    return {'f': 'F%d' % (8 * t[1]) if k == 'f' else '', 'B': 'BOOL', 'v': 'VOID', 'fn': 'FN'}.get(k, k)
def rt(t):
    c = rt0(t)
    if CUR is None or not c.startswith('CType.') or re.fullmatch(r'CType\.\w+', c): return c
    return CUR.ctype(tn(t), c)
def rt0(t):                                     # Java expression for the runtime CType
    k = t[0]
    if k == 'i': jt(t); return 'CType.%s%d' % ('U' if t[2] else 'I', 8 * t[1])
    if k == 'f': return {4: 'CType.F32', 8: 'CType.F64', 16: 'CType.F128'}[t[1]]
    if k in 'Bv': return {'B': 'CType.BOOL', 'v': 'CType.VOID'}[k]
    if k == 'fn': return 'CType.FN'
    if k == 'p': return 'CType.ptr(%s)' % rt(t[1])
    if k == 'a': return 'CType.arr(%s, %d)' % (rt(t[1]), t[2] or 0)
    if k == 's' and t[1].home: return sref(t[1]) + '.TYPE'
    if k == 's': return 'CType.named("%s %s", %d)' % ('union' if t[1].union else 'struct', t[1].tag, size(t))
    raise Unsup('unsupported type (%s)' % k)
def promote(t): return INT if t[0] in 'Bz' or t[0] == 'i' and t[1] < 4 else t
def arith(a, b):
    a, b = promote(a), promote(b)
    if a[0] == 'f' or b[0] == 'f': return max((x for x in (a, b) if x[0] == 'f'), key=lambda x: x[1])
    if a[0] != 'i' or b[0] != 'i': raise Unsup('arithmetic on non-arithmetic types')
    if a == b: return a
    if a[1] == b[1]: return I(a[1], 1)
    return a if a[1] > b[1] else b
def wrap(v, t):
    if t[0] in 'zB': return int(bool(v))
    bits = 8 * size(t); v &= (1 << bits) - 1
    return v - (1 << bits) if not t[2] and v >> (bits - 1) else v
def default(t):
    if t[0] in 'ps': return sref(sclass(t)) + '.NULL' if sclass(t) else 'Mem.NULL'
    return {'boolean': 'false'}.get(jt(t), '0')
def spath(code, t, off, ft, bf):                 # accessor chain reaching the member at byte offset off of object t
    if t[0] == 'a' and sclass(t[1]) and t[1][0] == 's' and size(t[1]):
        i, off = divmod(off, size(t[1]))
        return spath(code if i == 0 else '%s.add(%d)' % (code, i), t[1], off, ft, bf)
    st = sclass(t) if t[0] == 's' else None
    if not st or not st.done: return None
    for name, mt, o, b in st.flat():
        if o == off and mt == ft and b == bf: return Field(code, st, name, True)
    for name, mt, o, b in st.flat():
        if mt[0] in 'as' and b is None and o <= off < o + size(mt):
            r = spath('%s.%s()' % (code, accn(name)), mt, off - o, ft, bf)
            if r: return r
def castp(c, t):                                 # Java code of pointer c converted to C pointer type t
    st = sclass(t)
    if st and t[1][0] == 's': return X('%s.at(%s)' % (sref(st), c), t)
    return X('%s.cast(%s)' % (c, rt(t[1])), t)
def alloc(t, kind):                              # (Java code, Java type) allocating an object of type t (alloca/global)
    st = sclass(t) if t[0] == 's' else sclass(t[1]) if t[0] == 'a' and t[1][0] == 's' else None
    if st: return '%s.%s(%s)' % (sref(st), kind, '' if t[0] == 's' else t[2] or 0), sref(st)
    return 'M.%s(%d, %s)' % (kind, size(t), rt(t[1] if t[0] == 'a' else t)), 'Ptr'
def adjust(t): return ('p', t[1]) if t[0] == 'a' else ('p', t) if t[0] == 'fn' else t


class X:
    """A translated expression: Java code, C type, constant value (ints), Java precedence of the code, Java type."""
    __slots__ = 'c', 't', 'k', 'p', 'j'
    def __init__(s, c, t, k=None, p=15, j=None):
        s.c, s.t, s.k, s.p = c, t, k, p
        s.j = j or (jt(t) if t[0] not in 'av' else 'void' if t[0] == 'v' else 'Ptr')
def w(x, q): return x.c if x.p >= q else '(' + x.c + ')'
def K(v, t):
    v = wrap(v, t)
    if t[0] == 'z': return X('true' if v else 'false', Z, v)
    s = size(t); jv = wrap(v, I(s))
    c = '%d%s' % (jv, 'L' if s == 8 else '')
    if s < 4: c = '(%s) %s' % (jt(t), c)
    return X(c, t, v, 13 if c[0] in '-(' else 15)
PREC = {'*': 12, '/': 12, '%': 12, '+': 11, '-': 11, '<<': 10, '>>': 10, '<': 9, '>': 9, '<=': 9, '>=': 9,
        '==': 8, '!=': 8, '&': 7, '^': 6, '|': 5, '&&': 4, '||': 3}
FLIP = {'<': '>', '>': '<', '<=': '>=', '>=': '<=', '==': '==', '!=': '!='}


# ------------------------------------------------------------------ literals
def cbytes(body):
    out, i = [], 0
    while i < len(body):
        c = body[i]
        if c != '\\': out.extend(c.encode('utf-8')); i += 1; continue
        n = body[i + 1]
        if n in 'xX':
            m = re.match(r'[0-9a-fA-F]+', body[i + 2:]); out.append(int(m.group(), 16) & 255); i += 2 + len(m.group())
        elif n in '01234567':
            m = re.match(r'[0-7]{1,3}', body[i + 1:]); out.append(int(m.group(), 8) & 255); i += 1 + len(m.group())
        else:
            out.append({'n': 10, 't': 9, 'r': 13, 'a': 7, 'b': 8, 'f': 12, 'v': 11, 'e': 27}.get(n, ord(n))); i += 2
    return out
def strbytes(pieces):
    b = []
    for s in pieces:
        if s[0] in 'LUu' and not s.startswith('u8'): raise Unsup('wide string literals')
        b += cbytes(s[s.index('"') + 1:-1])
    return bytes(b)
def chrval(s):
    b = cbytes(s[s.index("'") + 1:-1])
    if s[0] in 'LUu': return int.from_bytes(bytes(b), 'big') if len(b) > 1 else b[0]
    v = 0
    for x in b: v = v << 8 | x
    return wrap(v, CHAR) if len(b) == 1 else wrap(v, INT)
def parse_num(s):
    t = s.lower()
    if t.startswith('0x') and 'p' in t or not t.startswith('0x') and ('.' in t or 'e' in t):
        suf = t[-1] if t[-1] in 'fl' else ''
        body = t[:-1] if suf else t
        return float.fromhex(body) if body.startswith('0x') else float(body), FLT if suf == 'f' else LDBL if suf else DBL
    m = re.fullmatch(r'(0x[0-9a-f]+|0b[01]+|0[0-7]*|[1-9][0-9]*)([ul]*)', t)
    if not m: raise Unsup('bad number ' + s)
    d, suf = m.groups()
    v = int(d, 16) if d.startswith('0x') else int(d[2:], 2) if d.startswith('0b') else int(d, 8) if d[0] == '0' else int(d)
    cands = [UINT, ULONG] if 'u' in suf else [INT, LONG, ULONG] if d[0] in '123456789' else [INT, UINT, LONG, ULONG]
    if 'l' in suf: cands = [c for c in cands if c[1] == 8]
    for c in cands:
        if v < 1 << (8 * c[1] - (0 if c[2] else 1)): return v, c
    return v, ULONG
def jstr(b): return '"' + ''.join(chr(c) if 32 <= c < 127 and c not in (34, 92) else '\\%03o' % c for c in b) + '"'


# ------------------------------------------------------------------ AST helpers
MARK = re.compile(r'^#\s*\d+\s+"([^"]*)"[^\n]*', re.M)
COM = re.compile(r'/\*.*?\*/|//[^\n]*', re.S)
class _First(Exception): pass
class _Grab(list):
    def extend(self, x): raise _First(x[0])
def first_trivia(n):
    try: ast2c.F(n, _Grab())
    except _First as e: return e.args[0]
    except Exception: pass
    return ''
def items(unit, main):                           # top-level items with the file they come from (line markers)
    cur = main
    for it in unit.get('items') or ():
        for m in MARK.finditer(first_trivia(it)): cur = os.path.abspath(m.group(1))
        yield cur, it
def walk(n):
    if isinstance(n, dict):
        yield n
        for k, v in n.items():
            if k != 'w' and isinstance(v, (dict, list)): yield from walk(v)
    elif isinstance(n, list):
        for x in n: yield from walk(x)
def strip(e):
    while e['k'] == 'paren': e = e['e']
    return e
def pure(e): return not any(n.get('k') in ('assign', 'call', 'post', 'stmtexpr') or n.get('k') == 'unary' and
                            n.get('op') in ('++', '--') for n in walk(e))
def addr_taken(n): return {strip(x['e'])['v'] for x in walk(n) if x.get('k') == 'unary' and x.get('op') == '&'
                           and strip(x['e'])['k'] == 'id'}
def dname(d):
    while d and d['k'] != 'name': d = d.get('d')
    return d['v'] if d else None
def inner(d):                                     # declarator node closest to the name (decides array/pointer/fn)
    last = None
    while d and d['k'] != 'name':
        if d['k'] != 'pd': last = d['k']
        d = d.get('d')
    return last
def kws(spec): return [s['v'] for s in spec or () if s['k'] == 'kw']
def jcom(c): return c.replace('\\u', '\\\\u').split('\n')
def terminates(s):                                # Java: "cannot complete normally"
    k = s['k']
    if k in ('return', 'break', 'continue', 'goto'): return True
    if k == 'block':
        it = [i for i in s.get('items') or () if i['k'] not in ('decl', 'dir', 'empty', 'sassert')]
        return bool(it) and terminates(it[-1])
    if k == 'if': return 'e' in s and terminates(s['t']) and terminates(s['e'])
    if k in ('while', 'for', 'do'):
        c = s.get('c')
        return (c is None or strip(c)['k'] == 'num' and strip(c)['v'].strip('0uUlL') != '') and not breaks(s['body'])
    if k == 'switch':
        b = s['body'].get('items') or [] if s['body']['k'] == 'block' else [s['body']]
        return bool(b) and any(chain_has(i, 'default') for i in b) and not breaks(s['body']) and terminates(b[-1])
    if k in ('label', 'case', 'default'): return s.get('s') is not None and terminates(s['s'])
    return False
def chain_has(s, kind):
    while s and s['k'] in ('case', 'default', 'label'):
        if s['k'] == kind: return True
        s = s.get('s')
    return False
def assigned(body, n):                           # is variable n modified in body?
    for x in walk(body):
        k, l = x.get('k'), x.get('l') if x.get('k') == 'assign' else x.get('e')
        if (k == 'assign' or k == 'post' or k == 'unary' and x.get('op') in ('++', '--')) and \
                strip(l).get('k') == 'id' and strip(l)['v'] == n: return True
    return False
def breaks(s):
    if not isinstance(s, dict): return False
    if s.get('k') == 'break': return True
    if s.get('k') in ('while', 'for', 'do', 'switch'): return False
    return any(breaks(x) for k, v in s.items() if k != 'w' for x in (v if isinstance(v, list) else [v]))


# ------------------------------------------------------------------ lvalues
class Var:
    def __init__(s, kind, code, t, own=False): s.kind, s.code, s.t, s.own = kind, code, t, own   # own: field of this class
class Fun:
    def __init__(s, name, t, cls, jname): s.name, s.t, s.cls, s.jname = name, t, cls, jname

class Reg:                                        # scalar held in a Java local or static field
    def __init__(s, name, t): s.name, s.t = name, t
    def get(s, g): return X(s.name, s.t)
    def addr(s, g): raise Unsup('address of register variable ' + s.name)
    def assign(s, g, v): return X('%s = %s' % (s.name, g.conv(v, s.t).c), s.t, p=1)
    def update(s, g, f): return X('%s = %s' % (s.name, f(X(s.name, s.t)).c), s.t, p=1)
    def incdec(s, g, op, post):
        if s.t[0] == 'p':
            n = '%s = %s.add(%s)' % (s.name, s.name, '1' if op == '++' else '-1')
            return X('Mem.first(%s, %s)' % (s.name, n), s.t) if post else X(n, s.t, p=1)
        return X(s.name + op if post else op + s.name, s.t, p=14 if post else 13)

class Memv:                                       # object in C memory: a = Java code of a Ptr to it
    def __init__(s, a, t, rty, pure, bf=None): s.a, s.t, s.rty, s.pure, s.bf = a, t, rty, pure, bf
    def split(s, g):
        if s.pure: return s.a, s.a
        tmp = g.tmp()
        return '(%s = %s)' % (tmp, s.a), tmp
    def load(s, a):
        c = '%s.%s(%s)' % (a, acc(s.t), rt(s.t[1]) if s.t[0] == 'p' else '')
        return '(%s) %s' % (jt(s.t), c) if sclass(s.t) else c
    def lx(s, a): return X(s.load(a), s.t, p=13 if sclass(s.t) else 15)
    def store(s, a, v): return '%s.%ss(%s)' % (a, acc(s.t), v)
    def get(s, g):
        t = s.t
        if t[0] == 'a': return X(s.a, ('p', t[1])) if s.rty == t[1] else castp(s.a, ('p', t[1]))
        if t[0] == 's': return X(s.a, t) if s.rty == t else X(castp(s.a, ('p', t)).c, t)
        if t[0] == 'fn': raise Unsup('function used as object')
        return s.bfget(s.a) if s.bf else s.lx(s.a)
    def addr(s, g):
        if s.bf: raise Unsup('address of bit-field')
        return X(s.a, ('p', s.t)) if s.rty == s.t else castp(s.a, ('p', s.t))
    def assign(s, g, v):
        if s.t[0] == 's': return X('M.copy(%s, %s, %d)' % (s.addr(g).c, g.conv(v, s.t).c, size(s.t)), s.t)
        if s.t[0] == 'a': raise Unsup('array assignment')
        if s.bf: a1, a2 = s.split(g); return s.bfset(a1, a2, g.conv(v, s.t))
        return X(s.store(s.a, g.conv(v, s.t).c), s.t)
    def update(s, g, f):
        a1, a2 = s.split(g)
        if s.bf: return s.bfset(a1, a2, f(s.bfget(a2)))
        return X(s.store(a1, f(s.lx(a2)).c), s.t)
    def incdec(s, g, op, post):
        one = K(1, INT)
        if not post: return s.update(g, lambda cur: g.conv(g.binop(op[0], cur, one), s.t))
        if s.bf: raise Unsup('post-increment of a bit-field')
        a1, a2 = s.split(g)
        new = g.conv(g.binop(op[0], s.lx(a2), one), s.t)
        return X('Mem.first(%s, %s)' % (s.load(a1), s.store(a2, new.c)), s.t)
    def masks(s):
        sh, wd = s.bf; L = 'L' if size(s.t) == 8 else ''
        return sh, wd, '0x%x%s' % ((1 << wd) - 1, L), 64 if L else 32
    def bfget(s, a):
        sh, wd, m, B = s.masks()
        u = s.load(a)
        if s.t[0] == 'B' or s.t[2]: return X('%s >>> %d & %s' % (u, sh, m), INT if B == 32 else s.t, p=7)
        return X('%s << %d >> %d' % (u, B - sh - wd, B - wd), INT if B == 32 else s.t, p=10)
    def bfset(s, a1, a2, v):
        sh, wd, m, B = s.masks()
        clr = K(~(((1 << wd) - 1) << sh), I(B // 8)).c
        c = '(%s & %s) | ((%s & %s) << %d)' % (s.load(a2), clr, w(v, 8), m, sh)
        return X(s.store(a1, '(%s) (%s)' % (jt(s.t), c) if size(s.t) < (B // 8) or size(s.t) < 4 else c), s.t)


class Field:                                      # member of a class-struct, reached through its accessors
    def __init__(s, b, st, name, pure):
        s.b, s.st, s.name, s.pure = b, st, accn(name), pure
        s.t, s.off, s.bf = st.field(name)
    def gt(s): return ('p', s.t[1]) if s.t[0] == 'a' else (INT if size(s.t) < 8 else s.t) if s.bf else s.t
    def split(s, g):
        if s.pure: return s.b, s.b
        tmp = g.tmp(sref(s.st))
        return '(%s = %s)' % (tmp, s.b), tmp
    def get(s, g, b=None): return X('%s.%s()' % (b or s.b, s.name), s.gt())
    def addr(s, g):
        if s.bf: raise Unsup('address of bit-field')
        if s.t[0] == 's': return X(s.get(g).c, ('p', s.t))
        return castp(s.b if s.off == 0 else '%s.off(%d)' % (s.b, s.off), ('p', s.t))
    def assign(s, g, v):
        if s.t[0] == 's': return X('M.copy(%s, %s, %d)' % (s.get(g).c, g.conv(v, s.t).c, size(s.t)), s.t)
        if s.t[0] == 'a': raise Unsup('array assignment')
        return X('%s.%s(%s)' % (s.b, s.name, g.conv(v, s.t).c), s.t)
    def update(s, g, f):
        b1, b2 = s.split(g)
        return X('%s.%s(%s)' % (b1, s.name, g.conv(f(s.get(g, b2)), s.t).c), s.t)
    def incdec(s, g, op, post):
        one = K(1, INT)
        if not post: return s.update(g, lambda cur: g.binop(op[0], cur, one))
        b1, b2 = s.split(g)
        new = g.conv(g.binop(op[0], s.get(g, b2), one), s.t)
        return X('Mem.first(%s, %s.%s(%s))' % (s.get(g, b1).c, b2, s.name, new.c), s.t)


# ------------------------------------------------------------------ class output
class Cls:
    def __init__(s, name, folder):
        s.name, s.folder, s.files = name, folder, []
        s.strings, s.fnrefs, s.fnlines, s.fields, s.init, s.methods = {}, {}, [], [], [], []
        s.defined, s.main, s.ctypes = set(), None, {}
        s.smethods, s.nested = {}, []            # struct jname -> instance methods; rendered struct classes
    def ctype(s, name, expr):
        n = '$T_' + name
        while s.ctypes.get(n, expr) != expr: n += '_'
        s.ctypes[n] = expr
        return n
    def string(s, b):
        if b not in s.strings: s.strings[b] = '$s%d' % (len(s.strings) + 1)
        return s.strings[b]
    def fnref(s, fi, meth):
        key = (fi.cls, fi.jname)
        if key not in s.fnrefs:
            ret, ps, va = fi.t[1:4]
            if va: raise Unsup('pointer to variadic function ' + fi.name)
            tgt = fi.jname if fi.cls == s.name else fi.cls + '.' + fi.jname
            a = ['(%s) a[%d]' % (jt(p), i) for i, p in enumerate(ps)]
            if meth: tgt, a = '(%s).%s' % (a[0], meth), a[1:]
            call = '%s(%s)' % (tgt, ', '.join(a))
            name = s.fnrefs[key] = '$f_' + ('' if fi.cls == s.name else fi.cls + '_') + fi.jname
            s.fnlines.append('    static final Ptr %s = M.fn("%s.%s", a -> %s);' % (
                name, fi.cls, fi.jname, '{ %s; return null; }' % call if ret[0] == 'v' else call))
        return s.fnrefs[key]
    def render(s):
        L = ['// Generated by c2java from %s/ (%s).' % (os.path.basename(s.folder), ', '.join(s.files)),
             '// C functions are static methods, structs nested classes (typed pointers into Mem) whose methods are the',
             '// functions taking a pointer to them as first argument; other pointers are Ptr handles from the Mem factory.',
             'public final class %s {' % s.name, '    private %s() {}' % s.name, '', '    static final Mem M = Mem.get();']
        L += ['    static final Ptr %s = M.str(%s);' % (n, jstr(b)) for b, n in s.strings.items()]
        L += ['    static final CType %s = %s;' % (n, e) for n, e in s.ctypes.items()]
        L += s.fnlines + s.fields
        if s.init: L += ['    static {'] + s.init + ['    }']
        for n in s.nested: L += [''] + n
        for m in s.methods: L += [''] + m
        if s.main is not None:
            call = 'main(args.length + 1, M.argv("%s", args))' % s.name if s.main[1] else 'main()'
            L += ['', '    public static void main(String[] args) {',
                  '        %s;' % ('int rc = ' + call if s.main[0] else call),
                  '        System.out.flush();', '        System.exit(%s);' % ('rc' if s.main[0] else '0'), '    }']
        return '\n'.join(L + ['}', ''])


def render_struct(cls, st, meths):
    """Nested class for a C struct/union: a typed view of the struct in Mem's memory with member accessors."""
    j, n = st.jname, st.size
    L = ['    /** C %s %s (%d bytes): typed pointer into Mem; members are accessors, functions taking a %s* are methods. */'
         % ('union' if st.union else 'struct', st.tag if not st.tag.startswith('anon') else j, n, j),
         '    public static final class %s extends Struct {' % j,
         '        public static final CType TYPE = CType.struct("%s.%s", %d, %s::new);' % (cls.name, j, n, j),
         '        public static final %s NULL = at(Mem.NULL);' % j,
         '        private %s(Ptr p) { super(p); }' % j,
         '        public static %s at(Ptr p) { return (%s) p.cast(TYPE); }  // (%s*) p' % (j, j, j),
         '        public static %s alloca() { return M.alloca(%d, TYPE); }  // on the C stack, freed on return' % (j, n),
         '        public static %s alloca(long n) { return M.alloca(n * %d, TYPE); }' % (j, n),
         '        public static %s global() { return M.global(%d, TYPE); }  // static storage' % (j, n),
         '        public static %s global(long n) { return M.global(n * %d, TYPE); }' % (j, n),
         '        @Override public %s add(long n) { return (%s) p.add(n); }' % (j, j), '']
    for name, t, off, bf in st.flat():
        a, P = accn(name), 'p' if off == 0 else 'p.off(%d)' % off
        if bf:
            m = Memv(P, t, None, True, bf)
            g = m.bfget(P)
            L.append('        public %s %s() { return %s; }' % (jt(g.t), a, g.c))
            L.append('        public %s %s(%s v) { %s; return v; }' % (jt(t), a, jt(t), m.bfset(P, P, X('v', t)).c))
        elif t[0] == 'a':
            L.append('        public %s %s() { return %s; }' % (jt(('p', t[1])), a, castp(P, ('p', t[1])).c))
        elif t[0] == 's':
            L.append('        public %s %s() { return %s; }' % (jt(t), a, castp(P, ('p', t)).c))
        else:
            m = Memv(P, t, None, True)
            L.append('        public %s %s() { return %s; }' % (jt(t), a, m.load(P)))
            L.append('        public %s %s(%s v) { return %s; }' % (jt(t), a, jt(t), m.store(P, 'v')))
    for m in meths: L += [''] + ['    ' + l if l else l for l in m]
    return L + ['    }']


# ------------------------------------------------------------------ the translator (one per C file)
class FnState:
    def __init__(s, name, ret, addr):
        s.name, s.ret, s.addr, s.temps, s.used, s.n, s.alloca = name, ret, addr, [], set(), 0, False
        s.meth = False                            # generating an instance method of a struct class
    def new(s, p): s.n += 1; return '%s%d' % (p, s.n)


class Gen:
    def __init__(s, prog, cls, file):
        s.prog, s.cls, s.file, s.origin = prog, cls, file, file
        s.scopes, s.tags, s.fn, s.o, s.ind = [{}], [{}], None, [], 2

    # ---- scopes
    def lookup(s, n):
        for sc in reversed(s.scopes):
            if n in sc: return sc[n]
    def declare(s, n, v): s.scopes[-1][n] = v
    def emit(s, line): s.o.append('    ' * s.ind + line)
    def tmp(s, jty='Ptr'):
        if not s.fn: raise Unsup('expression too complex for a static initializer')
        t = s.fn.new('$t'); s.fn.temps.append((jty, t)); return t
    def newlocal(s, n):
        base = jn = jid(n); i = 1
        while jn in s.fn.used: i += 1; jn = '%s_%d' % (base, i)
        s.fn.used.add(jn); return jn

    # ---- types from declarations
    def base(s, spec):
        ks, t, vec = [], None, False
        for x in spec or ():
            k = x['k']
            if k == 'kw': ks.append(x['v'])
            elif k == 'tname':
                d = s.lookup(x['v'])
                if not d or d[0] != 'typedef': raise Unsup('unknown type ' + x['v'])
                t = d[1]
            elif k == 'struct': t = s.struct(x)
            elif k == 'enum': t = s.enum(x)
            elif k == 'typeof':
                if x['op'] in ('_Alignas',): continue
                t = s.tyname(x['type']) if 'type' in x else s.typeof(x['e'])
            elif k == 'attr' and re.search(r'vector_size|__mode__|\bmode\b', x['v']): vec = True
        k = set(ks); nl = ks.count('long')
        if vec: t = ('vector',)
        elif t is None:
            if 'void' in k: t = VOID
            elif '_Bool' in k: t = CBOOL
            elif 'float' in k or '_Float32' in k: t = FLT
            elif 'double' in k: t = LDBL if nl else DBL
            elif k & {'_Float64', '_Float32x'}: t = DBL
            elif k & {'_Float128', '__float128', '_Float64x'}: t = LDBL
            elif k & {'_Float16', '__fp16', '__bf16', '__builtin_va_list', '__auto_type'}: t = ('unsupported',)
            elif '__int128' in k: t = I(16, 'unsigned' in k)
            else:
                u = 'unsigned' in k
                t = I(1, u) if 'char' in k else I(2, u) if 'short' in k else I(8, u) if nl else I(4, u)
        if k & {'_Complex', '__complex__'}: t = ('complex',)
        return t, ks
    def dtype(s, d, t):
        while d:
            k = d['k']
            if k == 'name': return d['v'], t
            if k == 'ptr': t = ('p', t)
            elif k == 'arr': t = ('a', t, s.const(d['n']) if 'n' in d else None)
            elif k == 'fn': t = ('fn', t) + s.params(d)[0]
            d = d.get('d')
        return None, t
    def params(s, fn, kr=None):
        ps, names = [], []
        plist = fn.get('params') or []
        for p in plist:
            if not p.get('spec') and kr is not None:       # K&R definition: types come from the declaration list
                n = dname(p.get('d')); t = kr.get(n, INT)
            else:
                bt, _ = s.base(p.get('spec'))
                n, t = s.dtype(p.get('d'), bt)
            if t == VOID and n is None and len(plist) == 1: break
            ps.append(adjust(t)); names.append(n)
        return (tuple(ps), bool(fn.get('va'))), names
    def tyname(s, n): return s.dtype(n.get('d'), s.base(n.get('spec'))[0])[1]
    def struct(s, x):
        union, tag = x['tag'] == 'union', x.get('name')
        if 'fields' not in x:
            for sc in reversed(s.tags):
                if tag in sc: return ('s', sc[tag])
            st = s.tags[0][tag] = Struct(tag, union)          # forward reference
            s.prog.name_struct(st, None, s.origin)
            return ('s', st)
        st = s.tags[-1].get(tag) if tag else None
        if st is None or st.done: st = Struct(tag, union)
        if tag: s.tags[-1][tag] = st
        if tag and len(s.tags) == 1: s.prog.name_struct(st, 'tag:' + tag, s.origin)
        try:
            mem = []
            for f in x['fields']:
                if f['k'] != 'decl': continue
                bt, _ = s.base(f.get('spec'))
                if not f.get('items'): mem.append((None, bt, None)); continue
                for it in f['items']:
                    n, t = s.dtype(it.get('d'), bt)
                    mem.append((n, t, s.const(it['bits']) if 'bits' in it else None))
            st.layout(mem)
        except Unsup as e: st.why = '(%s)' % e
        s.prog.register(st)
        return ('s', st)
    def enum(s, x):
        v = -1
        for e in x.get('items') or ():
            v = s.const(e['v']) if 'v' in e else v + 1
            s.declare(e['name'], ('enum', v))
        return INT
    def complete(s, t, init):                    # int a[] = {...}
        if init['k'] == 'str' and t[1][0] == 'i' and t[1][1] == 1: return ('a', t[1], len(strbytes(init['v'])) + 1)
        if init['k'] != 'initlist': raise Unsup('array size missing')
        its = init.get('items') or []
        if t[1][0] in 'as' and any(i['v']['k'] != 'initlist' for i in its):
            n = 1
            for x in (t[1],):
                n = max(1, size(t[1]) // max(1, size(s.scalar0(t[1]))))
            return ('a', t[1], -(-len(its) // n))
        pos = mx = 0
        for i in its:
            if i.get('des') and i['des'][0]['k'] == 'didx': pos = s.const(i['des'][0]['e'])
            pos += 1; mx = max(mx, pos)
        return ('a', t[1], mx)
    def scalar0(s, t):
        while t[0] in 'as': t = t[1] if t[0] == 'a' else t[1].fields[0][1]
        return t

    # ---- constant expressions
    def const(s, e):
        k = e['k']
        if k == 'num':
            v, t = parse_num(e['v'])
            if t[0] != 'i': raise Unsup('floating constant in integer constant expression')
            return v
        if k == 'chr': return chrval(e['v'])
        if k == 'paren': return s.const(e['e'])
        if k == 'id':
            d = s.lookup(e['v'])
            if d and d[0] == 'enum': return d[1]
        if k in ('sizeof', 'cast', 'bin', 'unary', 'cond', 'call'):
            x = s.rv(e)
            if x.k is not None: return x.k
        raise Unsup('not a constant expression')

    # ---- conversions
    def tobool(s, x):
        f = x.t
        if f[0] == 'z': return x
        if x.k is not None: return X('true' if x.k else 'false', Z, int(bool(x.k)))
        if f[0] in 'iBf': return X('%s != 0' % w(x, 9), Z, p=8)
        if f[0] == 'p': return X('!%s.isNull()' % w(x, 15), Z, p=13)
        raise Unsup('cannot use this type as a condition')
    def cond(s, e): return s.tobool(s.rv(e))
    def conv(s, x, t, box=False):
        f = x.t
        if t[0] == 'v': return X(x.c, VOID, None, x.p)
        if t[0] == 'a': t = ('p', t[1])
        if f == t: return x
        if t[0] == 'z': return s.tobool(x)
        if f[0] == 'z':
            x = K(x.k, INT) if x.k is not None else X('%s ? 1 : 0' % w(x, 3), INT, p=2); f = INT
            if f == t: return x
        if t[0] == 'B':
            b = s.tobool(x)
            return K(b.k, CBOOL) if b.k is not None else X('(byte) (%s ? 1 : 0)' % w(b, 3), CBOOL, p=13)
        if f[0] == 'B': f = UCHAR; x = X(x.c, UCHAR, x.k, x.p, x.j)
        if t[0] == 'p':
            if f[0] == 'p':
                if f[1] == t[1] or t[1] == VOID: return X(x.c, t, None, x.p)
                if x.c == 'Mem.NULL': return X(default(t), t)
                return castp(w(x, 15), t)
            if f[0] == 'i':
                if x.k == 0: return X(default(t), t)
                c = 'M.ptr(%s, %s)' % (s.conv(x, LONG).c, rt(t[1]))
                return X('(%s) %s' % (jt(t), c), t, p=13) if sclass(t) else X(c, t)
            raise Unsup('invalid conversion to pointer')
        if f[0] == 'p':
            if t[0] == 'i': return s.conv(X('%s.addr()' % w(x, 15), ULONG), t, box)
            raise Unsup('invalid conversion of pointer')
        if t[0] not in 'if' or f[0] not in 'if': raise Unsup('invalid conversion')
        jto = jt(t)
        if x.k is not None and f[0] == 'i':
            return K(x.k, t) if t[0] == 'i' else X(repr(float(x.k)) + ('f' if t[1] == 4 else ''), t)
        cast = lambda: X('(%s) %s' % (jto, w(x, 13)), t, p=13)
        if t[0] == 'i' and f[0] == 'i':
            if t[1] < f[1]: return cast()
            if t[1] == f[1]: return X(x.c, t, None, x.p, x.j)
            if f[2]:
                if f[1] == 4: return X('Integer.toUnsignedLong(%s)' % x.c, t)
                c = X('%s & 0x%s%s' % (w(x, 8), 'FF' if f[1] == 1 else 'FFFF', 'L' if t[1] == 8 else ''), t, p=7)
                return X('(short) (%s)' % c.c, t, p=13) if t[1] == 2 else c
            return cast() if box else X(x.c, t, None, x.p, x.j)
        if t[0] == 'f' and f[0] == 'f':
            if jto == x.j or t[1] > f[1] and not box: return X(x.c, t, None, x.p, x.j)
            return cast()
        if t[0] == 'f':
            if f[2] and f[1] == 8: c = 'Mem.u2d(%s)' % x.c; return X('(float) ' + c, t, p=13) if t[1] == 4 else X(c, t)
            if f[2]: return X('(%s) %s' % (jto, w(s.conv(x, LONG), 13)), t, p=13)
            return cast()
        if t[2] and t[1] == 8: return X('Mem.d2u(%s)' % x.c, t)
        if t[2] and t[1] == 4: return X('(int) (long) %s' % w(x, 13), t, p=13)
        return cast()
    def num(s, x, t):                                  # operand of a Java operator computing in type t
        x = s.conv(x, t)
        if x.k is None and jt(t) in ('long', 'float', 'double') and x.j != jt(t): x = X('(%s) %s' % (jt(t), w(x, 13)), t, p=13)
        return x
    def box(s, x):                                     # value passed as Object (varargs, function pointers)
        t = promote(x.t) if x.t[0] != 'f' else DBL if x.t[1] == 4 else x.t
        x = s.conv(x, t, True)
        return x.c if x.j == jt(t) else '(%s) %s' % (jt(t), w(x, 13))

    # ---- expressions
    def rv(s, e):
        k = e['k']
        if k == 'id':
            n = e['v']; d = s.lookup(n)
            if d is None:
                if n in ('__func__', '__FUNCTION__', '__PRETTY_FUNCTION__') and s.fn:
                    return X(s.cls.string(s.fn.name.encode()), ('p', CHAR))
                raise Unsup("undeclared identifier '%s'" % n)
            if d[0] == 'enum': return K(d[1], INT)
            if d[0] == 'func': return X(s.cls.fnref(d[1], s.prog.meth(d[1])), ('p', d[1].t))
            if d[0] == 'typedef': raise Unsup('type name used as a value')
            return s.lv(e).get(s)
        if k == 'paren': return s.rv(e['e'])
        if k == 'unary' and e['op'] == '*':
            p = s.rv(e['e'])
            if p.t[0] == 'p' and p.t[1][0] == 'fn': return p
            if p.t[0] != 'p': raise Unsup('dereferencing a non-pointer')
            return Memv(w(p, 15), p.t[1], p.t[1], pure(e)).get(s)
        if k in ('index', 'member'): return s.lv(e).get(s)
        if k == 'unary' and e['op'] == '&':
            o = strip(e['e'])
            if o['k'] == 'id' and (s.lookup(o['v']) or ('',))[0] == 'func': return s.rv(o)
            if o['k'] == 'unary' and o['op'] == '*': return s.rv(o['e'])
            return s.lv(o).addr(s)
        m = getattr(s, 'x_' + k, None)
        if not m: raise Unsup('unsupported expression (%s)' % k)
        return m(e)
    def lv(s, e):
        k = e['k']
        if k == 'paren': return s.lv(e['e'])
        if k == 'id':
            d = s.lookup(e['v'])
            if not d or d[0] != 'var': raise Unsup("'%s' is not a variable" % e['v'])
            v = d[1]
            code = s.cls.name + '.' + v.code if v.own and s.fn and s.fn.meth else v.code
            return Reg(code, v.t) if v.kind == 'reg' else Memv(code, v.t, v.t[1] if v.t[0] == 'a' else v.t, True)
        if k == 'unary' and e['op'] == '*':
            p = s.rv(e['e'])
            if p.t[0] != 'p': raise Unsup('dereferencing a non-pointer')
            return Memv(w(p, 15), p.t[1], p.t[1], pure(e))
        if k == 'index':
            a, i = s.rv(e['e']), s.rv(e['i'])
            if a.t[0] != 'p': a, i = i, a
            if a.t[0] != 'p': raise Unsup('subscript of a non-pointer')
            return Memv(w(s.binop('+', a, i), 15), a.t[1], a.t[1], pure(e))
        if k == 'member':
            b = s.rv(e['e'])
            st = b.t[1] if e['op'] == '->' and b.t[0] == 'p' else b.t
            if st[0] != 's': raise Unsup('member access on a non-struct')
            f = st[1].field(e['m'])
            if not f: raise Unsup('no member %s in struct %s' % (e['m'], st[1].tag))
            base = w(b, 15)
            if st[1].home: return Field(base, st[1], e['m'], pure(e))
            return Memv(base if f[1] == 0 else '%s.off(%d)' % (base, f[1]), f[0], st, pure(e), f[2])
        raise Unsup('not an lvalue (%s)' % k)
    def x_num(s, e):
        v, t = parse_num(e['v'])
        if t[0] == 'i': return K(v, t)
        c = repr(v)
        if c in ('inf', 'nan'): c = 'Double.' + {'inf': 'POSITIVE_INFINITY', 'nan': 'NaN'}[c]
        return X(c + ('f' if t[1] == 4 else ''), t)
    def x_chr(s, e): return K(chrval(e['v']), INT)
    def x_str(s, e): return X(s.cls.string(strbytes(e['v'])), ('p', CHAR))
    def x_unary(s, e):
        op = e['op']
        if op == '!':
            x = s.rv(e['e'])
            if x.k is None and x.t[0] in 'iB': return X('%s == 0' % w(x, 9), Z, p=8)
            if x.t[0] == 'p': return X('%s.isNull()' % w(x, 15), Z)
            c = s.tobool(x)
            return X('false' if c.k else 'true', Z, 1 - c.k) if c.k is not None else X('!' + w(c, 13), Z, p=13)
        if op in ('++', '--'): return s.lv(e['e']).incdec(s, op, False)
        if op == '__extension__': return s.rv(e['e'])
        if op in ('-', '+', '~'):
            a = s.rv(e['e']); t = promote(a.t); a = s.conv(a, t)
            if a.k is not None: return K(-a.k if op == '-' else ~a.k if op == '~' else a.k, t)
            if op == '+': return a
            c = w(a, 13)
            return X(op + (' ' + c if c[0] in '+-' else c), t, p=13)
        raise Unsup('unary operator ' + op)
    def x_post(s, e): return s.lv(e['e']).incdec(s, e['op'], True)
    def x_assign(s, e):
        l = s.lv(e['l'])
        if e['op'] == '=': return l.assign(s, s.rv(e['r']))
        r = s.rv(e['r'])
        return l.update(s, lambda cur: s.conv(s.binop(e['op'][:-1], cur, r), l.t))
    def x_bin(s, e):
        op = e['op']
        if op in ('&&', '||'):
            a, b = s.cond(e['l']), s.cond(e['r'])
            if a.k is not None: return b if (a.k != 0) == (op == '&&') else a
            q = PREC[op]
            return X('%s %s %s' % (w(a, q), op, w(b, q + 1)), Z, p=q)
        return s.binop(op, s.rv(e['l']), s.rv(e['r']))
    def binop(s, op, a, b):
        if op in FLIP: return s.compare(op, a, b)
        if op in '+-' and (a.t[0] == 'p' or b.t[0] == 'p'):
            if op == '+' and b.t[0] == 'p': a, b = b, a
            if b.t[0] == 'p': return X('%s.diff(%s)' % (w(a, 15), b.c), LONG)
            n = s.conv(b, LONG)
            if n.k is not None:
                if n.k == 0: return a
                arg = K(-n.k if op == '-' else n.k, LONG).c
            else: arg = n.c if op == '+' else '-' + w(n, 13)
            return X('%s.add(%s)' % (w(a, 15), arg), a.t)
        if op in ('<<', '>>'):
            t = promote(a.t); a2 = s.num(a, t); b2 = s.conv(b, promote(b.t))
            if a2.k is not None and b2.k is not None: return K(a2.k << b2.k if op == '<<' else a2.k >> b2.k, t)
            return X('%s %s %s' % (w(a2, 10), '>>>' if op == '>>' and t[2] else op, w(b2, 11)), t, p=10)
        t = arith(a.t, b.t); a2, b2 = s.num(a, t), s.num(b, t)
        if t[0] == 'i' and a2.k is not None and b2.k is not None and not (op in '/%' and b2.k == 0):
            x, y = a2.k, b2.k
            q = abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1) if op in '/%' else 0
            return K({'+': x + y, '-': x - y, '*': x * y, '/': q, '%': x - y * q, '&': x & y, '|': x | y, '^': x ^ y}[op], t)
        if t[0] == 'i' and t[2] and op in '/%':
            return X('%s.%sUnsigned(%s, %s)' % ('Integer' if t[1] == 4 else 'Long', 'divide' if op == '/' else 'remainder',
                                                a2.c, b2.c), t)
        q = PREC[op]
        return X('%s %s %s' % (w(a2, q), op, w(b2, q + 1)), t, p=q)
    def compare(s, op, a, b):
        q = PREC[op]
        if a.t[0] == 'p' or b.t[0] == 'p':
            if b.t[0] != 'p': a, b, op = b, a, FLIP[op]
            if a.t[0] != 'p':
                if a.k == 0 and op in ('==', '!='): return X(('!' if op == '!=' else '') + w(b, 15) + '.isNull()', Z, p=13)
                a = s.conv(a, b.t)
            if op in ('==', '!='): return X('%sMem.eq(%s, %s)' % ('!' if op == '!=' else '', a.c, b.c), Z, p=13)
            return X('Mem.cmp(%s, %s) %s 0' % (a.c, b.c, op), Z, p=9)
        t = arith(a.t, b.t); a2, b2 = s.num(a, t), s.num(b, t)
        if a2.k is not None and b2.k is not None:
            return K(eval('%d %s %d' % (a2.k, op, b2.k)), Z)
        if t[0] == 'i' and t[2] and op not in ('==', '!='):
            return X('%s.compareUnsigned(%s, %s) %s 0' % ('Integer' if t[1] == 4 else 'Long', a2.c, b2.c, op), Z, p=9)
        return X('%s %s %s' % (w(a2, q), op, w(b2, q + 1)), Z, p=q)
    def x_comma(s, e):
        a, b = s.rv(e['l']), s.rv(e['r'])
        if pure(e['l']): return b
        if a.t[0] == 'v': raise Unsup('void expression inside a comma expression')
        return X('Mem.seq(%s, %s)' % (s.box(a), b.c), b.t)
    def x_cond(s, e):
        c = s.cond(e['c'])
        if 't' not in e and not pure(e['c']): raise Unsup('?: with side effects')
        a, b = s.rv(e.get('t', e['c'])), s.rv(e['f'])
        if a.t[0] in 'ifBz' and b.t[0] in 'ifBz': t = arith(a.t, b.t)
        elif a.t[0] == 'p' or b.t[0] == 'p': t = a.t if a.t[0] == 'p' else b.t
        elif a.t[0] == 'v' or b.t[0] == 'v': t = VOID
        else: t = a.t
        a2, b2 = s.conv(a, t), s.conv(b, t)
        if c.k is not None: return a2 if c.k else b2
        return X('%s ? %s : %s' % (w(c, 3), w(a2, 3), w(b2, 2)), t, p=2)
    def x_cast(s, e): return s.conv(s.rv(e['e']), s.tyname(e['type']))
    def typeof(s, e):
        k = strip(e)['k']; e = strip(e)
        if k == 'str': return ('a', CHAR, len(strbytes(e['v'])) + 1)
        if k == 'id' and (s.lookup(e['v']) or ('',))[0] == 'var' or k in ('index', 'member') or \
                k == 'unary' and e['op'] == '*':
            l = s.lv(e)
            return l.t
        t = s.rv(e).t
        return INT if t[0] == 'z' else t
    def x_sizeof(s, e):
        t = s.tyname(e['type']) if 'type' in e else s.typeof(e['e'])
        return K(size(t) if e['op'] == 'sizeof' else align(t), ULONG)
    def x_generic(s, e):
        t = s.rv(e['e']).t; dflt = None
        for a in e['assoc']:
            if 'type' not in a: dflt = a
            elif s.tyname(a['type']) == t: return s.rv(a['e'])
        if dflt: return s.rv(dflt['e'])
        raise Unsup('_Generic without matching association')
    def offsetof(s, ty, m):
        t = s.tyname(ty); m = strip(m)
        if m['k'] == 'id':
            f = t[1].field(m['v']) if t[0] == 's' else None
            if not f: raise Unsup('bad offsetof')
            return f[1]
        raise Unsup('complex offsetof')
    def x_call(s, e, discard=False):
        f, args = strip(e['f']), e.get('args') or []
        if f['k'] == 'unary' and f['op'] == '*': f = strip(f['e'])
        if f['k'] == 'id':
            n = f['v']; d = s.lookup(n)
            if n in ('__builtin_expect', '__builtin_expect_with_probability'): return s.rv(args[0])
            if n == '__builtin_offsetof': return K(s.offsetof(args[0], args[1]), ULONG)
            if n in ('malloc', 'calloc', 'realloc', 'free') and (d is None or d[0] == 'func' and d[1].cls != s.cls.name):
                a = [s.rv(x) for x in args]
                if n == 'free': return X('M.free(%s)' % s.conv(a[0], ('p', VOID)).c, VOID)
                c = ', '.join(s.conv(x, ('p', VOID) if x.t[0] == 'p' else ULONG).c for x in a)
                return X('M.%s(%s)' % (n, c), ('p', VOID))
            if d is None:
                print('c2java: warning: implicit declaration of %s' % n, file=sys.stderr)
                d = ('func', Fun(n, ('fn', INT, (), False), 'Extern', jid(n)))
            if d[0] == 'func':
                fi = d[1]; ret, ps, va = fi.t[1:4]
                if len(args) < len(ps): raise Unsup('too few arguments to ' + n)
                a = [s.conv(s.rv(x), ps[i]) if i < len(ps) else X(s.box(s.rv(x)), VOID) for i, x in enumerate(args)]
                m = s.prog.meth(fi)
                if m: return X('%s.%s(%s)' % (w(a[0], 15), m, ', '.join(x.c for x in a[1:])), ret)
                own = fi.cls == s.cls.name and not (s.fn and s.fn.meth)
                return X('%s(%s)' % (fi.jname if own else fi.cls + '.' + fi.jname, ', '.join(x.c for x in a)), ret)
        fp = s.rv(f)
        if fp.t[0] != 'p' or fp.t[1][0] != 'fn': raise Unsup('call of a non-function')
        ret, ps, va = fp.t[1][1:4]
        a = ''.join(', ' + s.box(s.conv(s.rv(x), ps[i]) if i < len(ps) else s.rv(x)) for i, x in enumerate(args))
        c = 'M.call(%s%s)' % (fp.c, a)
        if discard or ret[0] == 'v': return X(c, VOID)
        return X('(%s) %s' % (jt(ret), c), ret, p=13)
    def x_compound(s, e): raise Unsup('compound literals')
    def x_stmtexpr(s, e): raise Unsup('statement expressions')

    # ---- statements
    def sexprs(s, e):                                  # Java statement expressions for a C expression statement
        k = e['k']
        if k == 'paren': return s.sexprs(e['e'])
        if k == 'comma': return s.sexprs(e['l']) + s.sexprs(e['r'])
        if k == 'cast' and s.tyname(e['type']) == VOID: return s.sexprs(e['e'])
        if k in ('post', 'unary') and e['op'] in ('++', '--'):
            l = s.lv(e['e'])
            if isinstance(l, Reg): return [l.incdec(s, e['op'], k == 'post' and l.t[0] != 'p').c]
            return [l.incdec(s, e['op'], False).c]
        if k == 'call': return [s.x_call(e, True).c]
        if k == 'assign': return [s.rv(e).c]
        if pure(e): return []
        if k == 'cond': raise Unsup('conditional expression as a for-loop step')
        return ['Mem.eval(%s)' % s.box(s.rv(e))]
    def estmt(s, e):
        e = strip(e)
        if e['k'] == 'cond' and not pure(e):
            s.emit('if (%s) {' % s.cond(e['c']).c); s.ind += 1; s.estmt(e['t']); s.ind -= 1
            s.emit('} else {'); s.ind += 1; s.estmt(e['f']); s.ind -= 1; s.emit('}')
            return
        for x in s.sexprs(e): s.emit(x + ';')
    def comments(s, n, trailing=True):
        tr = MARK.sub('', first_trivia(n))
        head, rest = tr.split('\n', 1) if '\n' in tr else (tr, '')
        if not trailing: head, rest = '', tr
        for c in COM.findall(head):
            if s.o: s.o[-1] += ' ' + ' '.join(x.strip() for x in jcom(c))
        for c in COM.findall(rest):
            for i, l in enumerate(jcom(c)): s.emit(l if i == 0 else ' ' + l.strip() if l.strip().startswith('*') else l.strip())
    def closing(s, b):
        if b.get('w'):
            for c in COM.findall(MARK.sub('', b['w'][-1])):
                for i, l in enumerate(jcom(c)): s.emit(l if i == 0 else ' ' + l.strip() if l.strip().startswith('*') else l.strip())
    def decl_mem(s, d):                             # does a local declaration need C memory?
        ks = kws(d.get('spec'))
        if {'static', 'extern', 'typedef'} & set(ks): return False
        sk = None
        for x in d.get('spec') or ():
            if x['k'] == 'struct': sk = 's'
            if x['k'] == 'tname': sk = ((s.lookup(x['v']) or (0, ('',)))[1] or ('',))[0]
        for it in d.get('items') or ():
            i = inner(it.get('d'))
            if i == 'arr' or dname(it.get('d')) in s.fn.addr or i is None and sk in ('s', 'a'): return True
        return False
    def block(s, b, prologue=(), mem=False, ret=None):
        its = b.get('items') or []
        s.scopes.append({}); s.tags.append({})
        mem = mem or any(s.decl_mem(i) for i in its if i['k'] == 'decl')
        if mem:
            fp = s.fn.new('$fp'); s.emit('int %s = M.frame();' % fp); s.emit('try {'); s.ind += 1
        for l in prologue: s.emit(l)
        wrap = ret is not None and ret[0] != 'v' and not (its and terminates(its[-1]))
        if wrap: s.emit('if (true) {'); s.ind += 1
        s.stmts(its)
        s.closing(b)
        if wrap: s.ind -= 1; s.emit('}'); s.emit('return %s;' % default(ret))
        if mem: s.ind -= 1; s.emit('} finally {'); s.emit('    M.unframe(%s);' % fp); s.emit('}')
        s.scopes.pop(); s.tags.pop()
    def body(s, st):
        s.ind += 1
        s.block(st if st['k'] == 'block' else {'items': [st]})
        s.ind -= 1
    def stmts(s, its):
        dead = False
        for st in its:
            if dead and st['k'] not in ('label', 'case', 'default'): continue
            s.stmt(st)
            dead = terminates(st)
    def stmt(s, st):
        s.comments(st)
        m = getattr(s, 's_' + st['k'], None)
        if not m: raise Unsup('unsupported statement (%s)' % st['k'])
        m(st)
    def s_block(s, st): s.emit('{'); s.body(st); s.emit('}')
    def s_expr(s, st): s.estmt(st['e'])
    def s_empty(s, st): pass
    def s_sassert(s, st): pass
    def s_dir(s, st): s.emit('// ' + st['v'])
    def s_decl(s, st):
        for p in s.local_parts(st): s.emit(p[1] if p[0] == 'stmt' else '%s %s = %s;' % p[1:])
    def s_if(s, st):
        s.emit('if (%s) {' % s.cond(st['c']).c); s.body(st['t'])
        e = st.get('e')
        while e is not None and e['k'] == 'if':
            s.emit('} else if (%s) {' % s.cond(e['c']).c); s.body(e['t']); e = e.get('e')
        if e is not None: s.emit('} else {'); s.body(e)
        s.emit('}')
    def s_while(s, st):
        c = s.cond(st['c'])
        if c.k == 0: return
        s.emit('while (%s) {' % c.c); s.body(st['body']); s.emit('}')
    def s_do(s, st): s.emit('do {'); s.body(st['body']); s.emit('} while (%s);' % s.cond(st['c']).c)
    def s_for(s, st):
        s.scopes.append({}); s.tags.append({})
        init, opened, ini = st['init'], False, ''
        if init['k'] == 'decl':
            parts = s.local_parts(init)
            if parts and all(p[0] == 'reg' and p[1] == parts[0][1] for p in parts):
                ini = parts[0][1] + ' ' + ', '.join('%s = %s' % p[2:] for p in parts)
            elif parts:
                s.emit('{'); s.ind += 1; opened = True
                for p in parts: s.emit(p[1] if p[0] == 'stmt' else '%s %s = %s;' % p[1:])
        elif init['k'] == 'expr': ini = ', '.join(s.sexprs(init['e']))
        c = s.cond(st['c']).c if 'c' in st else ''
        step = ', '.join(s.sexprs(st['step'])) if 'step' in st else ''
        s.emit('for (%s) {' % ('%s; %s; %s' % (ini, c, step)).strip() if ini or c or step else 'for (;;) {')
        s.body(st['body']); s.emit('}')
        if opened: s.ind -= 1; s.emit('}')
        s.scopes.pop(); s.tags.pop()
    def s_switch(s, st):
        x = s.rv(st['c']); t = promote(x.t)
        if t[0] != 'i' or t[1] != 4: raise Unsup('switch on a non-int type')
        s.emit('switch (%s) {' % s.conv(x, t).c)
        b = st['body']; its = b['items'] if b['k'] == 'block' else [b]
        s.scopes.append({}); s.tags.append({})
        if any(s.decl_mem(i) for i in its if i['k'] == 'decl'): raise Unsup('arrays/structs declared inside a switch')
        s.ind += 1; dead = started = False
        for i in its:
            if i['k'] in ('case', 'default'):
                if not dead and started: s.emit('    // fall through')
                while i is not None and i['k'] in ('case', 'default'):
                    s.comments(i)
                    if i['k'] == 'default': s.emit('default:')
                    else:
                        lo = s.const(i['e']); hi = s.const(i['hi']) if 'hi' in i else lo
                        if hi - lo > 256: raise Unsup('huge case range')
                        for v in range(lo, hi + 1): s.emit('case %s:' % K(v, t).c)
                    i = i.get('s')
                dead = False
                if i is None: continue
            if dead: continue
            s.ind += 1; s.stmt(i); s.ind -= 1
            dead, started = terminates(i), True
        s.ind -= 1; s.scopes.pop(); s.tags.pop(); s.emit('}')
    def s_break(s, st): s.emit('break;')
    def s_continue(s, st): s.emit('continue;')
    def s_return(s, st):
        r = s.fn.ret
        if 'e' not in st: s.emit('return;' if r[0] == 'v' else 'return %s;' % default(r)); return
        x = s.rv(st['e'])
        if r[0] == 'v':
            s.estmt(st['e']); s.emit('return;')
        elif r[0] == 's': s.emit('return M.ret(%s, %d);' % (x.c, size(r)))
        else: s.emit('return %s;' % s.conv(x, r).c)
    def s_label(s, st):
        s.emit('// %s:' % st['name'])
        if st.get('s'): s.stmt(st['s'])
    def s_goto(s, st): raise Unsup('goto')
    def s_case(s, st): raise Unsup('case label outside the top level of a switch body')
    s_default = s_case
    def s_asm(s, st): raise Unsup('inline assembly')
    def s_func(s, st): raise Unsup('nested functions')

    # ---- declarations
    def init_lines(s, a, t, init):                  # statements initialising the object at Ptr code a
        saved, s.o, s.iroot = s.o, [], (a, t)
        ind, s.ind = s.ind, 0
        try:
            if init['k'] == 'initlist': s.ilist(a, t, deque((i.get('des') or [], i['v']) for i in init.get('items') or ()), True, 0)
            else: s.store(a, 0, t, init, None)
            return s.o
        finally: s.o, s.ind = saved, ind
    def store(s, a, off, t, v, bf):
        p = a if off == 0 else '%s.off(%d)' % (a, off)
        ra, rt_ = getattr(s, 'iroot', (None, None))
        f = spath(a, rt_, off, t, bf) if ra == a else None
        if t[0] == 'a' and v['k'] == 'str' and t[1][0] == 'i' and t[1][1] == 1:
            b = strbytes(v['v'])
            if f: p = f.get(s).c
            s.emit('M.copy(%s, %s, %d);' % (p, s.cls.string(b), min(len(b) + 1, size(t)))); return
        if t[0] == 'a': raise Unsup('array initialised from an expression')
        x = (f or Memv(p, t, t if (ra, off) == (a, 0) and rt_ == t else None, True, bf)).assign(s, s.rv(v))
        s.emit(x.c + ';')
    def members(s, t):
        if t[0] == 'a': return lambda i: (t[1], i * size(t[1]), None) if t[2] is None or i < t[2] else None
        fs = [f for f in t[1].fields if f[0] is not None or f[1][0] == 's']
        if t[1].union: fs = fs[:1]
        return lambda i: (fs[i][1], fs[i][2], fs[i][3]) if i < len(fs) else None
    def ilist(s, a, t, its, top, off):
        if t[0] not in 'as':
            des, v = its.popleft()
            if v['k'] == 'initlist': v = (v.get('items') or [{'v': {'k': 'num', 'v': '0'}}])[0]['v']
            s.store(a, off, t, v, None); return
        mem, pos = s.members(t), 0
        while its:
            des, v = its[0]
            if des:
                if not top: return
                d = des[0]
                if d['k'] == 'didx': pos = s.const(d['e'])
                else:
                    fs = [f[0] for f in t[1].fields if f[0] is not None or f[1][0] == 's']
                    if d['m'] not in fs: raise Unsup('designator .%s' % d['m'])
                    pos = fs.index(d['m']) if not t[1].union else 0
                    if t[1].union:
                        f = t[1].field(d['m']); its.popleft(); s.member_init(a, f[0], off + f[1], f[2], des[1:], v); return
                its.popleft()
                m = mem(pos)
                if m is None: raise Unsup('designator out of range')
                s.member_init(a, m[0], off + m[1], m[2], des[1:], v); pos += 1; continue
            m = mem(pos)
            if m is None: return
            mt, mo, bf = m
            if v['k'] == 'initlist':
                its.popleft(); s.ilist(a, mt, deque((i.get('des') or [], i['v']) for i in v.get('items') or ()), True, off + mo)
            elif mt[0] in 'as' and not (mt[0] == 'a' and v['k'] == 'str'): s.ilist(a, mt, its, False, off + mo)
            else: its.popleft(); s.store(a, off + mo, mt, v, bf)
            pos += 1
    def member_init(s, a, mt, mo, bf, des, v):
        if des: s.ilist(a, mt, deque([(des, v)]), True, mo)
        elif v['k'] == 'initlist': s.ilist(a, mt, deque((i.get('des') or [], i['v']) for i in v.get('items') or ()), True, mo)
        elif mt[0] in 'as' and not (mt[0] == 'a' and v['k'] == 'str'): s.ilist(a, mt, deque([([], v)]), False, mo)
        else: s.store(a, mo, mt, v, bf)
    def local_parts(s, d):
        bt, ks = s.base(d.get('spec'))
        out = []
        for it in d.get('items') or ():
            name, t = s.dtype(it.get('d'), bt)
            if name is None: continue
            if 'typedef' in ks: s.declare(name, ('typedef', t)); continue
            if t[0] == 'fn' or 'extern' in ks: s.global_ref(name, t, ks); continue
            init = it.get('v')
            if t[0] == 'a' and t[2] is None and init: t = s.complete(t, init)
            if 'static' in ks: s.define_global(name, '%s$%s' % (jid(name), s.fn.name), t, init, True, local=True); continue
            jn = s.newlocal(name)
            if t[0] in 'as' or name in s.fn.addr:
                code, jty = alloc(t, 'alloca')
                out.append(('stmt', '%s %s = %s;' % (jty, jn, code)))
                s.fn.alloca = True
                s.declare(name, ('var', Var('mem', jn, t)))
                if init: out += [('stmt', l) for l in s.init_lines(jn, t, init)]
            else:
                s.declare(name, ('var', Var('reg', jn, t)))
                if init and init['k'] == 'initlist': init = (init.get('items') or [{'v': {'k': 'num', 'v': '0'}}])[0]['v']
                out.append(('reg', jt(t), jn, s.conv(s.rv(init), t).c if init else default(t)))
        return out
    def global_ref(s, name, t, ks):
        if t[0] == 'fn': return s.declare_func(name, t, ks)
        cls, jn = s.prog.resolve(name, s.file, s.origin)
        mem = t[0] in 'as' or name in s.prog.addr
        s.scopes[0][name] = ('var', Var('mem' if mem else 'reg', jn if cls == s.cls.name else cls + '.' + jn, t, cls == s.cls.name))
    def declare_func(s, name, t, ks):
        d = s.scopes[0].get(name)
        if d and d[0] == 'func':
            if t[2] or not d[1].t[2]: d[1].t = t
            return d[1]
        cls, jn = s.prog.resolve(name, s.file, s.origin)
        fi = Fun(name, t, cls, jn); s.scopes[0][name] = ('func', fi)
        return fi
    def global_decl(s, d, own):
        bt, ks = s.base(d.get('spec'))
        for it in d.get('items') or ():
            name, t = s.dtype(it.get('d'), bt)
            if not name: continue
            if 'typedef' in ks:
                if t[0] == 's' and not t[1].named and not t[1].home: s.prog.name_struct(t[1], 'typedef:' + name, s.origin)
                s.declare(name, ('typedef', t)); continue
            init = it.get('v')
            if t[0] == 'a' and t[2] is None and init: t = s.complete(t, init)
            s.global_ref(name, t, ks)
            if own and t[0] != 'fn' and 'extern' not in ks:
                d2 = s.scopes[0][name][1]
                if d2.code == d2.code.split('.')[-1]: s.define_global(name, d2.code, t, init, 'static' in ks)
    def define_global(s, name, jn, t, init, static, local=False):
        cls = s.cls
        mem = t[0] in 'as' or name in s.prog.addr or local and name in s.fn.addr
        if local: s.declare(name, ('var', Var('mem' if mem else 'reg', jn, t, True)))
        if jn in cls.defined and not init: return
        first = jn not in cls.defined; cls.defined.add(jn)
        mod = 'private static' if static else 'public static'
        saved = s.fn, s.o, s.ind
        s.fn, s.o, s.ind = None, [], 2
        try:
            if mem:
                code, jty = alloc(t, 'global')
                if first: cls.fields.append('    %s final %s %s = %s;' % (mod, jty, jn, code))
                if init:
                    for l in s.init_lines(jn, t, init): s.emit(l)
            else:
                if init and init['k'] == 'initlist': init = (init.get('items') or [{'v': {'k': 'num', 'v': '0'}}])[0]['v']
                x = s.conv(s.rv(init), t) if init else None
                if first: cls.fields.append('    %s %s %s = %s;' % (mod, jt(t), jn, x.c if x and x.k is not None else default(t)))
                if x and x.k is None: s.emit('%s = %s;' % (jn, x.c))
            cls.init += s.o
        finally: s.fn, s.o, s.ind = saved
    def function(s, it, name, t, ks):
        fi = s.declare_func(name, t, ks)
        fd = it['d']
        while not (fd['k'] == 'fn' and inner(fd.get('d')) is None): fd = fd['d']
        kr = {}
        for d in it.get('kr') or ():
            bt, _ = s.base(d.get('spec'))
            for x in d.get('items') or (): n, ty = s.dtype(x.get('d'), bt); kr[n] = ty
        (ps, va), names = s.params(fd, kr)
        fi.t = ('fn', t[1], ps, va)
        ret = t[1]
        s.fn = FnState(name, ret, addr_taken(it['body']))
        meth = s.prog.meth(fi)                    # first parameter points to a struct class: instance method
        s.fn.meth = bool(meth)
        out = s.cls.smethods.setdefault(sclass(ps[0]).jname, []) if meth else s.cls.methods
        s.scopes.append({}); s.tags.append({})
        sig, pro, mem = [], [], False
        try:
            for i, (n, pt) in enumerate(zip(names, ps)):
                if n is None: n = 'unused'
                recv = meth and i == 0
                if recv and n not in s.fn.addr and not assigned(it['body'], n):
                    s.declare(n, ('var', Var('reg', 'this', pt))); continue
                jn = s.newlocal(n)
                src = 'this' if recv else jn + '$in'
                if pt[0] == 's' or n in s.fn.addr:
                    mem = True
                    if not recv: sig.append('%s %s$in' % (jt(pt), jn))
                    code, jty = alloc(pt, 'alloca')
                    if pt[0] == 's': pro.append('%s %s = M.copy(%s, %s, %d);' % (jty, jn, code, src, size(pt)))
                    else: pro += ['%s %s = %s;' % (jty, jn, code), '%s.%ss(%s);' % (jn, acc(pt), src)]
                    s.declare(n, ('var', Var('mem', jn, pt)))
                else:
                    if recv: pro.append('%s %s = this;' % (jt(pt), jn))
                    else: sig.append('%s %s' % (jt(pt), jn))
                    s.declare(n, ('var', Var('reg', jn, pt)))
            if va: sig.append('Object... va')
            head = '    %s %s%s %s(%s) {' % ('private' if 'static' in ks else 'public', '' if meth else 'static ', jt(ret),
                                          meth or fi.jname, ', '.join(sig))
            s.o, s.ind = [], 2
            tr = MARK.split(first_trivia(it))[-1]
            hd, rest = tr.split('\n', 1) if '\n' in tr else (tr, '')
            if out and COM.findall(hd): out[-1][-1] += ' ' + ' '.join(COM.findall(hd))
            doc = ['    ' + (l if i == 0 or not l.strip().startswith('*') else ' ' + l.strip()) for c in COM.findall(rest) for i, l in enumerate(jcom(c))]
            if va: raise Unsup('definition of a variadic function')
            s.block(it['body'], pro, mem, ret)
            body = s.o
            if s.fn.alloca and not mem and not any('M.frame()' in l for l in body[:1]):
                body = ['        int $fp0 = M.frame();', '        try {'] + ['    ' + l for l in body] + \
                       ['        } finally {', '            M.unframe($fp0);', '        }']
            out.append(doc + [head] + ['        %s %s = null;' % x for x in s.fn.temps] + body + ['    }'])
            if name == 'main': s.cls.main = (ret[0] != 'v', len(ps) >= 2)
        except Unsup as e:
            if 'head' not in locals(): raise
            print('c2java: %s: %s: %s' % (os.path.basename(s.file), name, e), file=sys.stderr)
            out.append(doc + [head, '        throw new UnsupportedOperationException("c2java: %s");' % e, '    }'])
        finally:
            s.fn = None; s.scopes.pop(); s.tags.pop()

    def run(s, unit):
        for origin, it in items(unit, s.file):
            s.origin = origin
            own = os.path.dirname(origin) == s.cls.folder
            segs = MARK.split(first_trivia(it))           # comments that follow a line marker of one of our files
            for f, txt in zip(segs[1::2], segs[2::2]):
                if os.path.dirname(os.path.abspath(f)) == s.cls.folder and it is not None:
                    cs = COM.findall(txt if f != origin or segs[-1] != txt else '')
                    if cs: s.cls.methods.append(['    ' + l for c in cs for l in jcom(c)])
            try:
                if it['k'] == 'func':
                    bt, ks = s.base(it.get('spec'))
                    name, t = s.dtype(it['d'], bt)
                    if own: s.function(it, name, t, ks)
                    else: s.declare_func(name, t, ks)
                elif it['k'] == 'decl': s.global_decl(it, own)
            except Unsup as e:
                if own: print('c2java: %s: %s' % (os.path.basename(s.file), e), file=sys.stderr)


# ------------------------------------------------------------------ program level
class Prog:
    def __init__(s, folders):
        s.folders = {os.path.abspath(f): jid(re.sub(r'\W', '_', os.path.basename(os.path.abspath(f)))) for f in folders}
        s.defs, s.statics, s.addr = {}, {}, set()
        s.skeys, s.sinfo, s.tagmap, s.sobjs, s.mnames = {}, {}, {}, {}, {}   # struct classes (see scan_structs)
    def hclass(s, origin):
        d = os.path.dirname(origin)
        if d in s.folders and not origin.endswith('.h'): return 'Extern'
        if d in s.folders: return s.folders[d]
        b = os.path.basename(origin)
        return jid(re.sub(r'\W', '_', b[:-2] if b.endswith('.h') else b)) if b.endswith('.h') else 'Extern'
    def resolve(s, name, file, origin):
        return s.statics.get((file, name)) or s.defs.get(name) or (s.hclass(origin), jid(name))
    def analyze(s, asts):
        raw = []
        for f, unit in asts.items():
            for origin, it in items(unit, f):
                cls = s.folders.get(os.path.dirname(origin))
                if not cls: continue
                s.addr |= addr_taken(it)
                ks = kws(it.get('spec'))
                defs = [dname(it['d'])] if it['k'] == 'func' else [
                    dname(x.get('d')) for x in it.get('items') or () if inner(x.get('d')) != 'fn'
                    and not {'extern', 'typedef'} & set(ks)] if it['k'] == 'decl' else []
                for n in filter(None, defs):
                    if 'static' in ks: raw.append((f, n, cls))
                    else: s.defs[n] = (cls, jid(n))
                s.scan_structs(it, origin, cls)
        count = {}
        for f, n, c in set(raw): count[(c, n)] = count.get((c, n), 0) + 1
        for f, n, c in raw:
            clash = count[(c, n)] > 1 or s.defs.get(n, ('',))[0] == c
            s.statics[(f, n)] = (c, jid(n) + ('_' + re.sub(r'\W', '_', os.path.basename(f)[:-2]) if clash else ''))
        s.defined = set(s.defs.values()) | set(s.statics.values())
        s.fnames = {}
        for c, jn in s.defined: s.fnames.setdefault(c, set()).add(jn)

    # ---- struct classes: every struct/union defined at file scope of a translated folder becomes a nested class
    def scan_structs(s, it, origin, home):
        spec = it.get('spec') or []
        td = [dname(x.get('d')) for x in it.get('items') or () if inner(x.get('d')) is None] \
            if it['k'] == 'decl' and 'typedef' in kws(spec) else []
        def fieldnames(n):
            for f in n.get('fields') or ():
                if f.get('k') != 'decl': continue
                if f.get('items'): yield from filter(None, (dname(x.get('d')) for x in f['items']))
                else:
                    for x in f.get('spec') or ():
                        if x.get('k') == 'struct' and 'fields' in x: yield from fieldnames(x)
        for n in walk(spec):
            if n.get('k') != 'struct' or 'fields' not in n: continue
            tag, names = n.get('name'), td if any(n is x for x in spec) else []
            key = 'tag:' + tag if tag else 'typedef:' + names[0] if names else None
            if not key: continue
            if origin.endswith('.c'): key += '@' + origin
            if (home, key) in s.skeys: continue
            j = re.sub(r'^_+', '', (names or [tag])[0]) or 'S'
            j = j[0].upper() + j[1:]
            while (home, j) in s.sinfo or j == home or j in JKW or j in JTYPES or j in s.folders.values(): j += '_'
            s.skeys[(home, key)] = j
            s.sinfo[(home, j)] = {'prefixes': list(dict.fromkeys([j] + names + ([tag] if tag else []))),
                                  'accs': {accn(x) for x in fieldnames(n)}}
            if tag: s.tagmap.setdefault(tag, set()).add((home, j))
    def name_struct(s, st, key, origin):            # give a C struct its class (home folder class, nested name)
        if key is None:
            c = s.tagmap.get(st.tag, ())
            if len(c) == 1: st.home, st.jname = next(iter(c))
            return
        home = s.folders.get(os.path.dirname(origin))
        if not home: return
        if origin.endswith('.c'): key += '@' + origin
        j = s.skeys.get((home, key))
        if j: st.home, st.jname = home, j; s.register(st)
    def register(s, st):
        k = (st.home, st.jname)
        if st.home and (k not in s.sobjs or st.done and not s.sobjs[k].done): s.sobjs[k] = st
    def meth(s, fi):                                # method name if C function fi becomes an instance method
        ret, ps, va = fi.t[1:4]
        if va or not ps or fi.name == 'main' or (fi.cls, fi.jname) not in s.defined or ps[0][0] != 'p': return None
        st = sclass(ps[0])
        if not st or st.home != fi.cls: return None
        key = (st.home, st.jname, fi.jname)
        if key not in s.mnames:
            info, fn = s.sinfo[(st.home, st.jname)], fi.jname
            bad = lambda n: not re.fullmatch(r'[A-Za-z_]\w*', n) or n in info['accs'] or n in RESERVED or jid(n) != n \
                or n == st.jname
            r = None
            for p in info['prefixes']:
                if fn.lower().startswith(p.lower() + '_'): r = fn[len(p) + 1:]
                elif fn.startswith(p[0].lower() + p[1:]) and fn[len(p):len(p) + 1].isupper(): r = fn[len(p)].lower() + fn[len(p) + 1:]
                else: continue
                if bad(r) or r in s.fnames.get(st.home, ()): r = None
                else: break
            if r is None:
                r = fn
                while bad(r): r += '_'
            s.mnames[key] = r
        return s.mnames[key]


def parse(path, incs, predef):
    with tempfile.NamedTemporaryFile('w', suffix='.c', delete=False) as wr:
        wr.write('#include "%s"\n#include "%s"\n' % (predef, path))
    try:
        pp = subprocess.run([os.path.join(HERE, 'cpp')] + ['-I' + i for i in incs] + [wr.name], capture_output=True, text=True)
        if pp.returncode: sys.exit('cpp failed on %s:\n%s' % (path, pp.stderr))
        ast = subprocess.run([os.path.join(HERE, 'cc2ast')], input=pp.stdout, capture_output=True, text=True)
        if ast.returncode: sys.exit('cc2ast failed on %s:\n%s' % (path, ast.stderr))
        return json.loads(ast.stdout)
    finally: os.unlink(wr.name)


def main(argv):
    out, incs, folders, i = 'java_out', [], [], 0
    while i < len(argv):
        a = argv[i]
        if a == '-o': out = argv[i + 1]; i += 2; continue
        if a.startswith('-I'): incs.append(a[2:] or argv[i + 1]); i += 1 + (a == '-I'); continue
        folders.append(a); i += 1
    if not folders: sys.exit(__doc__)
    predef = os.path.join(tempfile.gettempdir(), 'c2java_predef.h')
    try: defs = subprocess.run(['gcc', '-dM', '-E', '-x', 'c', '/dev/null'], capture_output=True, text=True).stdout
    except OSError: defs = '#define __x86_64__ 1\n#define __linux__ 1\n#define __LP64__ 1\n#define __CHAR_BIT__ 8\n'
    open(predef, 'w').write(defs)
    try: gi = [subprocess.run(['gcc', '-print-file-name=include'], capture_output=True, text=True).stdout.strip()]
    except OSError: gi = []
    sysinc = gi + ['/usr/local/include', '/usr/include/x86_64-linux-gnu', '/usr/include']
    prog = Prog(folders)
    files = {f: sorted(os.path.join(f, x) for x in os.listdir(f) if x.endswith('.c')) for f in prog.folders}
    asts = {c: parse(c, [f] + [os.path.abspath(x) for x in incs] + sysinc, predef) for f in files for c in files[f]}
    prog.analyze(asts)
    os.makedirs(out, exist_ok=True)
    global CUR
    classes = []
    for f, name in prog.folders.items():
        cls = CUR = Cls(name, f)
        for c in files[f]:
            cls.files.append(os.path.basename(c))
            Gen(prog, cls, c).run(asts[c])
        classes.append(cls)
    for cls in classes:
        CUR = cls
        for (home, j), st in prog.sobjs.items():
            if home == cls.name:
                if not st.done: st.fields, st.size = [], 0
                cls.nested.append(render_struct(cls, st, cls.smethods.get(j, [])))
        open(os.path.join(out, cls.name + '.java'), 'w').write(cls.render())
        print('wrote %s/%s.java' % (out, cls.name), file=sys.stderr)
    for r in ('Mem', 'Ptr', 'CType', 'Struct'):
        open(os.path.join(out, r + '.java'), 'w').write(open(os.path.join(HERE, 'runtime', r + '.java')).read())


if __name__ == '__main__':
    main(sys.argv[1:])
