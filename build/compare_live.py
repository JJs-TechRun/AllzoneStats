#!/usr/bin/env python3
"""Exit 0 and print SAME if the newly built site/index.html carries the same data as LIVE.html
(the page currently on the site), apart from the build time. Otherwise print CHANGED and a summary.
Usage: compare_live.py LIVE.html [NEW=site/index.html]"""
import json, re, sys


def data(p):
    t = open(p).read()
    i = t.find('<!DOCTYPE html>')   # ignore any wrapper the host put around the page
    if i > 0:
        t = t[i:]
    m = re.search(r'<script[^>]*id="pwhl-data"[^>]*>(.*?)</script>', t, re.S)
    d = json.loads(m.group(1).replace('<\\/', '</'))
    d.pop('asOf', None)
    return d, t


live, lt = data(sys.argv[1])
new, nt = data(sys.argv[2] if len(sys.argv) > 2 else 'site/index.html')
strip = lambda t: re.sub(r'<script[^>]*id="pwhl-data"[^>]*>.*?</script>', '', t, flags=re.S)
if live == new and strip(lt) == strip(nt):
    print('SAME')
    sys.exit(0)
fin = lambda d: sorted(str(g.get('id')) for g in d['sched'] if g.get('f'))
print('CHANGED')
print('final games live/new:', len(fin(live)), len(fin(new)), 'new finals:', sorted(set(fin(new)) - set(fin(live))))
print('keys changed:', [k for k in new if new.get(k) != live.get(k)])
print('page template changed:', strip(lt) != strip(nt))
sys.exit(1)
