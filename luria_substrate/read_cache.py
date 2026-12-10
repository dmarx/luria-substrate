"""Bounded approximate-memory LRU for immutable physical values.

Weights conservatively count the stored key/value objects and tuple
members, plus bookkeeping. Shared objects are charged independently.
The budget is not a measurement of Python allocator or process RSS.
"""
from collections import OrderedDict
from sys import getsizeof


def weight(value):
    if isinstance(value, tuple):
        return getsizeof(value) + sum(weight(v) for v in value)
    return getsizeof(value)


class WeightedLRU:
    def __init__(self, budget):
        self.budget = budget
        self.bytes = 0
        self.entries = OrderedDict()

    def get(self, key):
        found = self.entries.get(key)
        if found is None:
            return None
        self.entries.move_to_end(key)
        return found[0]

    def put(self, key, value):
        size = weight(key) + weight(value) + 160
        old = self.entries.pop(key, None)
        if old is not None:
            self.bytes -= old[1]
        if size > self.budget:
            return value
        while self.bytes + size > self.budget:
            _, (_, n) = self.entries.popitem(last=False)
            self.bytes -= n
        self.entries[key] = value, size
        self.bytes += size
        return value

    def clear(self):
        self.entries.clear()
        self.bytes = 0
