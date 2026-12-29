"""Prints the version being built (changelog.VERSION), after checking that it makes sense."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import changelog as C

numbers = [C.number(v) for v, _day, _items in C.VERSIONS]
if len(C.number(C.VERSION)) != 3:
    sys.exit(f"VERSION should look like 2.1.0, not {C.VERSION}")
if numbers != sorted(set(numbers), reverse=True):
    sys.exit("changelog.py: the versions aren't newest first")
if numbers[0] > C.number(C.VERSION):
    sys.exit(f"changelog.py: VERSION is {C.VERSION}, but the newest entry is {C.VERSIONS[0][0]}")
print(C.VERSION)
