#!/usr/bin/env python3
"""Compare two data files ignoring the build time. Prints SAME or CHANGED; exit 0 when the same.
usage: compare_data.py OLD.json NEW.json"""
import json, sys
try:
    a, b = (json.load(open(p, encoding='utf-8')) for p in sys.argv[1:3])
except Exception:
    print('CHANGED'); sys.exit(1)
for d in (a, b):
    d.pop('asOf', None)
same = a == b
print('SAME' if same else 'CHANGED')
sys.exit(0 if same else 1)
