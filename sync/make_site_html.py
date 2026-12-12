"""Builds the shareable site's site/index.html from the coach app's index.html (the claude.ai artifact source),
so the two never drift. Usage: python3 sync/make_site_html.py <app index.html> <site/index.html>
The only differences: no artifact manifest, a stub window.claude, VIEW=true (read-only viewer),
and the home-screen app bits (manifest, icon, service worker, "enable notifications" bar) for iPhone push."""
import re, sys
s = open(sys.argv[1], encoding='utf8').read()
s = re.sub(r'<script type="application/json" id="claude-artifacts-manifest">.*?</script>', '', s, count=1)
assert s.count('const VIEW=false;') == 1, 'VIEW flag not found'
s = s.replace('const VIEW=false;', 'const VIEW=true;')
stub = '<script>window.claude=window.claude||{use:async()=>null};</script>\n'
if stub not in s:
    i = s.rfind('<script>', 0, s.find('const VIEW=true;'))
    s = s[:i] + stub + s[i:]
VAPID_PUBLIC = 'BIuKvYcApyVXxG3Kh03BsjO5yBT8bk9XVi-rztVVJDdz7v4ZJ8uBVPHFJ8eDdzqDNrdLU1YV-VeILliTHmHXZ5E'
PWA_HEAD = ('<link rel="manifest" href="manifest.webmanifest">\n<link rel="apple-touch-icon" href="img/icon-180.png">\n'
            '<meta name="apple-mobile-web-app-capable" content="yes">\n<meta name="apple-mobile-web-app-title" content="ISRAMAN 113">\n'
            '<meta name="theme-color" content="#0d0f13">\n')
PWA_BODY = r"""<div id="pushbar" hidden><span id="pushtxt"></span><button id="pushbtn" type="button"></button></div>
<style>#pushbar{position:fixed;left:12px;right:12px;bottom:calc(76px + env(safe-area-inset-bottom,0px));z-index:60;display:flex;gap:10px;align-items:center;justify-content:space-between;padding:10px 12px;border-radius:14px;background:rgba(22,25,31,.94);-webkit-backdrop-filter:blur(20px);backdrop-filter:blur(20px);box-shadow:0 0 0 1px rgba(255,255,255,.08);color:#fff;font:14px Heebo,sans-serif}#pushbar[hidden]{display:none}#pushbtn{flex:none;background:#e5202e;color:#fff;border:0;border-radius:10px;padding:8px 14px;font:600 14px Heebo,sans-serif}</style>
<script>
/* home-screen app: service worker + one-time "enable notifications" (iPhone needs the site on the home screen) */
(()=>{const KEY='__VAPID__';if(!('serviceWorker' in navigator))return;navigator.serviceWorker.register('sw.js').catch(()=>{});
 const solo=matchMedia('(display-mode: standalone)').matches||navigator.standalone;if(!solo||!('PushManager' in window)||!('Notification' in window))return;
 const bar=document.getElementById('pushbar'),txt=document.getElementById('pushtxt'),btn=document.getElementById('pushbtn');
 const b64=s=>{s=s.replace(/-/g,'+').replace(/_/g,'/');const r=atob(s+'='.repeat((4-s.length%4)%4));return Uint8Array.from(r,c=>c.charCodeAt(0))};
 const show=(t,b,f)=>{txt.textContent=t;btn.textContent=b;btn.onclick=f;bar.hidden=false},close=()=>{bar.hidden=true};
 const copy=async sub=>{try{await navigator.clipboard.writeText(JSON.stringify(sub));localStorage.setItem('pushsent','1');show('הקוד הועתק. שלח אותו ל-Claude','סגור',close)}catch(e){show('לא הצלחתי להעתיק','נסה שוב',()=>copy(sub))}};
 const on=async()=>{try{if(await Notification.requestPermission()!=='granted'){show('ההתראות חסומות. אפשר לפתוח בהגדרות של האייפון','סגור',close);return}
  const reg=await navigator.serviceWorker.ready,sub=(await reg.pushManager.getSubscription())||(await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:b64(KEY)}));
  show('ההתראות פעילות. עכשיו להעתיק את הקוד','העתק',()=>copy(sub))}catch(e){show('שגיאה: '+(e.message||e),'סגור',close)}};
 if(Notification.permission!=='granted')show('לקבל את מוכנות הבוקר כהתראה?','הפעל',on);
 else if(!localStorage.getItem('pushsent')||location.search.indexOf('push')>=0)show('להעתיק את קוד ההתראות?','העתק',on);
})();
/* a push link ?s=YYYY-MM-DD_HH_SP opens that session's drawer once the sessions view has drawn its cards (ids: date_hour_sport_index) */
(()=>{const q=new URLSearchParams(location.search).get('s');if(!q)return;const[d,h,sp]=q.split('_');let n=0;
 if(location.hash!=='#sessions')location.hash='#sessions';
 const t=setInterval(()=>{n++;const el=document.querySelector('[data-id^="'+d+'_'+h+'_'+sp+'_"]')||[...document.querySelectorAll('[data-id^="'+d+'_"]')].find(e=>e.dataset.id.split('_')[2]===sp);
  if(!el&&n<120)return;clearInterval(t);history.replaceState(null,'',location.pathname+'#sessions');if(el&&typeof openS==='function')openS(el.dataset.id)},250)})();
/* the link sw.js saved when a push was tapped (an iPhone app opens on its start page or just comes to the front): go there once */
(()=>{if(!('caches' in window))return;const go=u=>{try{const x=new URL(u,location.href);if(x.origin===location.origin&&x.search&&x.href!==location.href)location.replace(x.href)}catch(e){}};
 const take=()=>caches.open('push-link').then(c=>c.match('pending').then(r=>r&&r.json().then(o=>c.delete('pending').then(()=>{if(Date.now()-o.t<120000)go(o.url)})))).catch(()=>{});
 take();document.addEventListener('visibilitychange',()=>{if(!document.hidden)take()});
 if(navigator.serviceWorker)navigator.serviceWorker.addEventListener('message',e=>{if(e.data&&e.data.pushLink)take()})})();
</script>
""".replace('__VAPID__', VAPID_PUBLIC)
if 'rel="manifest"' not in s:
    assert s.count('</head>') == 1 and s.count('</body>') == 1, 'head/body anchors'
    s = s.replace('</head>', PWA_HEAD + '</head>').replace('</body>', PWA_BODY + '</body>')
open(sys.argv[2], 'w', encoding='utf8').write(s)
print('ok', sys.argv[2])
