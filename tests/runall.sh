#!/bin/bash
# translate + compile + run the test projects, compare with gcc
S=${TMPDIR:-/tmp}; cd "$(dirname "$0")"; fail=0; gcc -w -o $S/proj proj/app/main.c proj/mathlib/*.c && $S/proj foo barbaz > $S/expected.txt; gcc -w -o $S/algo algo/algo.c && $S/algo > $S/aexp.txt; gcc -w -o $S/structs structs/structs.c && $S/structs > $S/sexp.txt
check() { # name expected-file java-main args... ; folders from $DIRS
  rm -rf $S/o_$1 $S/c_$1
  python3 ../c2java.py -o $S/o_$1 $DIRS 2>&1 | grep -v '^wrote' 
  javac -d $S/c_$1 $S/o_$1/*.java stubs/*.java 2>&1 | grep -v Picked
  java -Dcmem.check=true -cp $S/c_$1 $3 "${@:4}" 2>&1 | grep -v Picked > $S/act_$1.txt
  if diff -q $2 $S/act_$1.txt >/dev/null; then echo "PASS $1"; else echo "FAIL $1"; diff $2 $S/act_$1.txt | head; fail=1; fi
}
DIRS="proj/mathlib proj/app" check proj $S/expected.txt app foo barbaz
DIRS="algo" check algo $S/aexp.txt algo
DIRS="structs" check structs $S/sexp.txt structs
exit $fail
