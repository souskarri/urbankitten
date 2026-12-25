"""Build a self-contained HTML copy that opens directly from the filesystem."""
from pathlib import Path
import base64
import json
import re

root = Path(__file__).resolve().parents[1]
web = root / 'web'
read = lambda path: path.read_text(encoding='utf-8')
html = read(web / 'index.html')
hero_data = base64.b64encode((web / 'hero-collage.svg').read_bytes()).decode('ascii')
html = html.replace('src="hero-collage.svg"', 'src="data:image/svg+xml;base64,' + hero_data + '"')
for filename, mime in [('team.svg', 'image/svg+xml'), ('itmo-logo.png', 'image/png')]:
    encoded = base64.b64encode((web / filename).read_bytes()).decode('ascii')
    html = html.replace('src="' + filename + '"', 'src="data:' + mime + ';base64,' + encoded + '"')
for filename in ('frame-29.svg', 'frame-30.svg', 'frame-31.svg'):
    path = 'images/research/' + filename
    encoded = base64.b64encode((web / path).read_bytes()).decode('ascii')
    html = html.replace('src="' + path + '"', 'src="data:image/svg+xml;base64,' + encoded + '"')
gallery_script = read(web / 'research-gallery.js')
html = html.replace('<script src="research-gallery.js" defer></script>', '<script defer>' + gallery_script + '</script>')
leaflet_css = read(web / 'vendor/leaflet/leaflet.css')
# This site uses vector and div markers, not Leaflet's optional image assets.
leaflet_css = re.sub(r'url\(images/[^)]+\)', 'none', leaflet_css)
css = leaflet_css + '\n' + read(web / 'styles.css')
leaflet = read(web / 'vendor/leaflet/leaflet.js')
analytics = read(web / 'analytics.js')
app = read(web / 'app.js')
old = "function fetchData(name){if(!dataCache.has(name))dataCache.set(name,fetch(DATA+name).then(r=>{if(!r.ok)throw Error(`Не удалось загрузить ${name} (${r.status})`);return r.json()}));return dataCache.get(name)}"
new = "function fetchData(name){if(!dataCache.has(name))dataCache.set(name,Object.prototype.hasOwnProperty.call(window.LADOGA_DATA,name)?Promise.resolve(window.LADOGA_DATA[name]):Promise.reject(Error(`Нет встроенных данных: ${name}`)));return dataCache.get(name)}"
if old not in app:
    raise SystemExit('Изменилась функция загрузки данных — обновите сборщик')
app = app.replace(old, new)
data = {p.relative_to(web / 'data').as_posix(): json.loads(read(p))
        for p in (web / 'data').rglob('*') if p.suffix in ('.json', '.geojson')}
documents = {name: read(web / (name + '.html')) for name in ('methodology', 'instruction')}
serialize = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).replace('<', '\\u003c')
html = html.replace('<link rel="icon" href="favicon.svg" type="image/svg+xml">', '')
html = html.replace('<link rel="stylesheet" href="vendor/leaflet/leaflet.css"><link rel="stylesheet" href="styles.css">', '<style>\n' + css + '\n</style>')
html = html.replace('<script defer src="vendor/leaflet/leaflet.js"></script><script defer src="analytics.js"></script><script defer src="app.js"></script>', '')
html = html.replace('href="methodology.html"', 'href="#" data-embedded-document="methodology"')
html = html.replace('href="instruction.html"', 'href="#" data-embedded-document="instruction"')
app = app.replace('href="methodology.html" target="_blank" rel="noopener"', 'href="#" data-embedded-document="methodology"')
# Documents open from a user click; no file:// fetch or server is required.
listener = """document.addEventListener('click',function(e){const a=e.target.closest('[data-embedded-document]');if(!a)return;e.preventDefault();const name=a.dataset.embeddedDocument;const content=window.LADOGA_DOCS[name];if(content){const url=URL.createObjectURL(new Blob([content],{type:'text/html;charset=utf-8'}));window.open(url,'_blank','noopener');}});"""
for name, text in [('Leaflet', leaflet), ('analytics', analytics), ('app', app), ('listener', listener)]:
    if re.search(r'</script', text, flags=re.I):
        raise SystemExit(f'Недопустимый закрывающий тег script в {name}')
photos = {p.name: ('data:image/webp;base64,' if p.suffix.lower() == '.webp' else 'data:image/jpeg;base64,') + base64.b64encode(p.read_bytes()).decode('ascii') for p in (web / 'images/proposals').iterdir() if p.suffix.lower() in ('.jpg', '.webp')}
inline = '<script>window.LADOGA_PHOTOS=' + serialize(photos) + ';window.LADOGA_DATA=' + serialize(data) + ';window.LADOGA_DOCS=' + serialize(documents) + ';</script>\n<script>' + leaflet + '</script>\n<script>' + listener + '</script>\n<script>' + analytics + '</script>\n<script>' + app + '</script>'
html = html.replace('</body></html>', inline + '\n</body></html>')
out = root / 'Ладоги — сайт.html'
out.write_text(html, encoding='utf-8')
print(f'Создан {out}; встроено файлов данных: {len(data)}; размер: {out.stat().st_size / 1024 / 1024:.1f} МБ')
