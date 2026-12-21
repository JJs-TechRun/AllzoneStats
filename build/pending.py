#!/usr/bin/env python3
"""List finished games that have no replay video yet, with the YouTube title to look for.
Usage: pending.py  (reads raw.json and videos.json next to this script; prints JSON lines)"""
import json, os, datetime
HERE = os.path.dirname(os.path.abspath(__file__))
raw = json.load(open(os.path.join(HERE, 'raw.json')))
vids = json.load(open(os.path.join(HERE, 'videos.json')))
names = {str(t['id']): t['name'] for t in raw['teams']}
for g in raw['sched']:
    gid = str(g['game_id'])
    if gid not in raw['games'] or gid in vids:
        continue
    d = datetime.date.fromisoformat(g['date_played'])
    title = f"PWHL: {names[str(g['visiting_team'])]} at {names[str(g['home_team'])]} | {d.strftime('%B')} {d.day}, {d.year}"
    print(json.dumps({'gid': gid, 'date': g['date_played'], 'title': title,
                      'overtime': str(g.get('overtime', '0')) == '1', 'shootout': str(g.get('shootout', '0')) == '1'}, ensure_ascii=False))
