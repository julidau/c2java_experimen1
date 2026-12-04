#include <stdlib.h>
#include "mathlib.h"

static int helper(int v) { return v + 1; }

Node *list_push(Node *head, int v) {
    Node *n = malloc(sizeof *n);
    n->value = helper(v) - 1;
    n->next = head;
    return n;
}

int list_sum(const Node *n) { return n ? n->value + list_sum(n->next) : 0; }

void list_free(Node *n) {
    while (n) { Node *next = n->next; free(n); n = next; }
}
