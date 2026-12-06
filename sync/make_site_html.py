"""Builds the shareable site's site/index.html from the coach app's index.html (the claude.ai artifact source),
so the two never drift. Usage: python3 sync/make_site_html.py <app index.html> <site/index.html>
The only differences: no artifact manifest, a stub window.claude, and VIEW=true (read-only viewer)."""
import re, sys
s = open(sys.argv[1], encoding='utf8').read()
s = re.sub(r'<script type="application/json" id="claude-artifacts-manifest">.*?</script>', '', s, count=1)
assert s.count('const VIEW=false;') == 1, 'VIEW flag not found'
s = s.replace('const VIEW=false;', 'const VIEW=true;')
stub = '<script>window.claude=window.claude||{use:async()=>null};</script>\n'
if stub not in s:
    i = s.rfind('<script>', 0, s.find('const VIEW=true;'))
    s = s[:i] + stub + s[i:]
open(sys.argv[2], 'w', encoding='utf8').write(s)
print('ok', sys.argv[2])
