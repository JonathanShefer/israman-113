"""Builds site/app.json (coach app snapshot for the shareable site) from a folder of artifact db exports
(<dir>/<collection>/<doc_id>.json, as written by ArtifactData read with out_dir).
Usage: python3 export_app.py <dir> <out app.json>"""
import datetime as dt, json, os, sys
D, OUT = sys.argv[1], sys.argv[2]
DOCS = {'data', 'coach', 'fix'}          # single documents: data/acts, data/well, coach/main, fix/main
COLS = ['inc', 'laps', 'notes', 'chat', 'fuel', 'stitch', 'answers']
app = {'at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'docs': {}, 'cols': {c: [] for c in COLS}}
for c in sorted(os.listdir(D)):
    p = os.path.join(D, c)
    if not os.path.isdir(p):
        continue
    for f in sorted(os.listdir(p)):
        if not f.endswith('.json'):
            continue
        o = json.load(open(os.path.join(p, f), encoding='utf8'))
        i, data = o.get('id', f[:-5]), o.get('data', o)
        if c in DOCS:
            app['docs'][c + '/' + i] = data
        elif c in app['cols']:
            app['cols'][c].append({'id': i, 'data': data})
json.dump(app, open(OUT, 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
print('ok', OUT, os.path.getsize(OUT), {k: len(v) for k, v in app['cols'].items()}, sorted(app['docs']))
