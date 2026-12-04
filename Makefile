CC ?= cc
CFLAGS ?= -O2 -w

all: cpp cc2ast
cpp: cpp.c
	$(CC) $(CFLAGS) -o $@ $<
cc2ast: cc2ast.c
	$(CC) $(CFLAGS) -o $@ $<
test: all
	bash tests/runall.sh
	gcc -E -C tests/parser/tricky.c > /tmp/tricky.i && sh tests/parser/roundtrip.sh /tmp/tricky.i
clean:
	rm -f cpp cc2ast
.PHONY: all test clean
