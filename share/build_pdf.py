"""Builds share/Resilient-Railway-Persona-UX.pdf : page 1 = clickable BPMN, then 9 role pages, all cross-linked."""
import json, subprocess, re, sys, os, glob
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import RectangleObject

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
TMP = '/tmp/combo'; os.makedirs(TMP, exist_ok=True)
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
PX = 0.75  # css px -> pt
ROLES = [('1','Maximo','01-maximo-detect'),('2','Alex','02-alex-judge'),('3','Sam','03-sam-plan'),('4','Jordan','04-jordan-deliver-mobile'),
         ('5','Alex','05-alex-reassess'),('6','Morgan','06-morgan-authorise'),('7','Maximo','07-maximo-closure'),('8','Riley','08-riley-learn'),('9','Taylor','09-taylor-invest')]
NAV_H, CHIP_W, MAP_W, X0 = 52, 118, 140, 10

def chrome_pdf(url, out, timeout=120):
    subprocess.run([CHROME,'--headless','--disable-gpu','--no-pdf-header-footer',f'--print-to-pdf={out}',url],
                   check=True, timeout=timeout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# ---------- role pages with a visible nav bar ----------
bar = ('<div style="height:%dpx;background:#032d42;display:flex;align-items:center;padding-left:%dpx;font:600 13px -apple-system,Segoe UI,sans-serif;color:#fff">' % (NAV_H, X0)
       + '<span style="width:%dpx;color:#62d84e">&#9664; PROCESS MAP</span>' % MAP_W
       + ''.join('<span style="width:%dpx">%s &middot; %s</span>' % (CHIP_W, n, r) for n, r, _ in ROLES) + '</div>')
for n, r, f in ROLES:
    h = open(f'{ROOT}/ux/{f}.html').read().replace('<body>', '<body>' + bar, 1)
    h = h.replace('href="styles.css"', f'href="file://{ROOT}/ux/styles.css"')
    probe = h.replace('</body>', '<script>document.title=document.documentElement.scrollHeight</script></body>')
    open(f'{TMP}/{f}_probe.html', 'w').write(probe)
    dom = subprocess.run([CHROME,'--headless','--disable-gpu','--window-size=1400,1000','--dump-dom',f'file://{TMP}/{f}_probe.html'],capture_output=True,text=True,timeout=60).stdout
    ph = int(re.search(r'<title>(\d+)</title>', dom).group(1)) + 4
    h = h.replace('</head>', f'<style>@page{{size:1400px {ph}px;margin:0}}html,body{{height:auto}}.app{{min-height:0!important}}</style></head>', 1)
    open(f'{TMP}/{f}.html', 'w').write(h)
    chrome_pdf(f'file://{TMP}/{f}.html', f'{TMP}/{f}.pdf')

# ---------- page 1: BPMN ----------
hs = json.load(open(f'{ROOT}/bpmn/hotspots.json'))
W, H, HEAD = int(hs['W']), int(hs['H']), 230
svg = open(f'{ROOT}/bpmn/resilient-railway.svg').read()
svg = svg[svg.index('<svg'):]
chips = ''.join('<div style="position:absolute;left:%dpx;top:140px;width:%dpx;height:64px;border-radius:10px;background:#0b4a6b;color:#fff;font:600 26px -apple-system,Segoe UI,sans-serif;display:flex;align-items:center;justify-content:center">%s &middot; %s</div>'
                % (40 + i * 330, 310, n, r) for i, (n, r, _) in enumerate(ROLES))
html = f'''<html><head><style>@page{{size:{W}px {H+HEAD}px;margin:0}}body{{margin:0;-webkit-print-color-adjust:exact}}</style></head><body>
<div style="position:relative;height:{HEAD}px;background:#032d42;color:#fff;font-family:-apple-system,Segoe UI,sans-serif">
<div style="position:absolute;left:40px;top:22px;font-size:54px;font-weight:700">Heat-risk event &rarr; resilient regime &middot; BPMN process map</div>
<div style="position:absolute;left:40px;top:92px;font-size:26px;color:#9fd0e6">Click any task, a lane label, the Jordan sub-process, or a role button to open that persona&rsquo;s UX screen. Every screen has a button bar to return here. (Zoom in to read.)</div>
{chips}</div>{svg}</body></html>'''
open(f'{TMP}/bpmn.html', 'w').write(html)
chrome_pdf(f'file://{TMP}/bpmn.html', f'{TMP}/bpmn.pdf', timeout=200)

# ---------- merge ----------
w = PdfWriter()
bp = PdfReader(f'{TMP}/bpmn.pdf'); assert len(bp.pages) == 1, len(bp.pages)
w.add_page(bp.pages[0]); first = {}
for n, r, f in ROLES:
    rd = PdfReader(f'{TMP}/{f}.pdf'); first[n] = len(w.pages)
    for pg in rd.pages: w.add_page(pg)
page_h = lambda i: float(w.pages[i].mediabox.height)
s1 = float(w.pages[0].mediabox.width) / W  # actual scale of page 1
# BPMN hotspots + header chips
for h in hs['hot']:
    x, y, ww, hh = h['x'] * s1, (HEAD + h['y']) * s1, h['w'] * s1, h['h'] * s1
    top = page_h(0) - y
    w.add_annotation(page_number=0, annotation=Link(rect=(x, top - hh, x + ww, top), target_page_index=first[str(h['p'])]))
for i, (n, r, f) in enumerate(ROLES):
    x, y = (40 + i * 330) * s1, 140 * s1
    top = page_h(0) - y
    w.add_annotation(page_number=0, annotation=Link(rect=(x, top - 64 * s1, x + 310 * s1, top), target_page_index=first[n]))
# nav bars on role pages (first page of each role; Jordan's second page has none)
for n, r, f in ROLES:
    pi = first[n]; sc = float(w.pages[pi].mediabox.width) / 1400.0; ph = page_h(pi)
    w.add_annotation(page_number=pi, annotation=Link(rect=(X0 * sc, ph - NAV_H * sc, (X0 + MAP_W) * sc, ph), target_page_index=0))
    for j, (n2, r2, f2) in enumerate(ROLES):
        x = (X0 + MAP_W + j * CHIP_W) * sc
        w.add_annotation(page_number=pi, annotation=Link(rect=(x, ph - NAV_H * sc, x + CHIP_W * sc, ph), target_page_index=first[n2]))
w.add_outline_item('BPMN process map', 0)
for n, r, f in ROLES: w.add_outline_item(f'{n} · {r}', first[n])
w.add_metadata({'/Title': 'Resilient Railway – BPMN and persona UX'})
w.page_mode = '/UseOutlines'
out = f'{ROOT}/share/Resilient-Railway-Persona-UX.pdf'
w.write(out); print(out, len(w.pages), 'pages', os.path.getsize(out) // 1024, 'KB; page1 scale', round(s1, 3))
