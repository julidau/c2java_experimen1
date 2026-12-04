#!/usr/bin/env python3
"""ast2c.py - turn the JSON AST from cc2ast back into C.  Usage: ast2c.py [ast.json] > out.c"""
import json, sys
def F(n, o):
    if n is None: return
    if isinstance(n, list):
        for x in n: F(x, o)
        return
    w = iter(n.get('w', ())); g = n.get; k = n['k']
    if PAREN and k in PK:
        o.append('('); F(dict(n, k=k + '_'), o); o.append(')'); return
    k = k.rstrip('_')
    def T(s): o.extend((next(w, ''), s))         # fixed token, preceded by its trivia
    def L(a):                                     # comma separated list
        for i, x in enumerate(a or ()):
            if i: T(',')
            F(x, o)
    def f(*ks):                                   # emit fields in order
        for x in ks: F(g(x), o)
    if k in ('kw', 'tname', 'name', 'id', 'num', 'chr', 'dir', 'attr'): T(g('v'))
    elif k == 'str': [T(s) for s in g('v')]
    elif k == 'unit': f('items'); T('')
    elif k in ('bin', 'assign', 'comma'): f('l'); T(g('op', ',')); f('r')
    elif k in ('unary',): T(g('op')); f('e')
    elif k == 'sizeof':
        T(g('op'))
        if 'type' in n: T('('); f('type'); T(')')
        else: f('e')
    elif k == 'post': f('e'); T(g('op'))
    elif k == 'call': f('f'); T('('); L(g('args')); T(')')
    elif k == 'index': f('e'); T('['); f('i'); T(']')
    elif k == 'member': f('e'); T(g('op')); T(g('m'))
    elif k == 'cond': f('c'); T('?'); f('t'); T(':'); f('f')
    elif k in ('cast', 'compound'): T('('); f('type'); T(')'); f('e', 'init')
    elif k == 'paren': T('('); f('e'); T(')')
    elif k == 'stmtexpr': T('('); f('body'); T(')')
    elif k == 'generic':
        T('_Generic'); T('('); f('e')
        for a in g('assoc'): T(','); F(a, o)
        T(')')
    elif k == 'assoc':
        if 'type' in n: f('type')
        else: T('default')
        T(':'); f('e')
    elif k in ('typename', 'param'): f('spec', 'd', 'attrs')
    elif k in ('initlist', 'enum', 'struct'):
        if k == 'struct': T(g('tag'))
        if k == 'enum': T('enum')
        f('attrs')
        if 'name' in n: T(g('name'))
        if 'items' in n or 'fields' in n or k == 'initlist':
            T('{')
            if k == 'struct': f('fields')
            else: L(g('items'))
            if g('trail'): T(',')
            T('}')
    elif k == 'item':
        f('des')
        if 'des' in n: T('=')
        f('v')
    elif k == 'enumerator':
        T(g('name')); f('attrs')
        if 'v' in n: T('='); f('v')
    elif k == 'dfield': T('.'); T(g('m'))
    elif k == 'didx':
        T('['); f('e')
        if 'hi' in n: T('...'); f('hi')
        T(']')
    elif k == 'decl': f('spec'); L(g('items')); T(';')
    elif k == 'init':
        f('d', 'attrs')
        if 'bits' in n: T(':'); f('bits')
        if 'v' in n: T('='); f('v')
    elif k == 'func': f('spec', 'd', 'attrs', 'kr', 'body')
    elif k == 'sassert':
        T('_Static_assert'); T('('); f('e')
        if 'msg' in n: T(','); f('msg')
        T(')'); T(';')
    elif k == 'typeof': T(g('op')); T('('); f('type', 'e'); T(')')
    elif k == 'ptr': T('*'); f('q', 'd')
    elif k == 'pd': T('('); f('d'); T(')')
    elif k == 'arr': f('d'); T('['); f('q', 'n'); T(']')
    elif k == 'fn':
        f('d'); T('('); L(g('params'))
        if g('va'):
            if g('params'): T(',')
            T('...')
        T(')')
    elif k == 'block': T('{'); f('items'); T('}')
    elif k == 'expr': f('e'); T(';')
    elif k == 'empty': T(';')
    elif k == 'if':
        T('if'); T('('); f('c'); T(')'); f('t')
        if 'e' in n: T('else'); f('e')
    elif k in ('while', 'switch'): T(k); T('('); f('c'); T(')'); f('body')
    elif k == 'do': T('do'); f('body'); T('while'); T('('); f('c'); T(')'); T(';')
    elif k == 'for': T('for'); T('('); f('init', 'c'); T(';'); f('step'); T(')'); f('body')
    elif k == 'case':
        T('case'); f('e')
        if 'hi' in n: T('...'); f('hi')
        T(':'); f('s')
    elif k == 'default': T('default'); T(':'); f('s')
    elif k == 'label': T(g('name')); T(':'); f('s')
    elif k in ('goto', 'return'): T(k); f('e'); T(';')
    elif k in ('break', 'continue'): T(k); T(';')
    elif k == 'asm': T(g('v')); T(';')
    else: raise ValueError('unknown node ' + k)
PAREN = False
PK = 'bin assign comma cond unary sizeof cast post call index member compound'.split()
if __name__ == '__main__':
    PAREN = sys.argv[1:2] == ['-p']; sys.argv[1:] = sys.argv[1 + PAREN:]
    o = []
    F(json.load(open(sys.argv[1]) if len(sys.argv) > 1 else sys.stdin), o)
    sys.stdout.write(''.join(o))
