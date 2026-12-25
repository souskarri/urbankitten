import json,zipfile,collections,hashlib,pathlib
root=pathlib.Path(__file__).resolve().parents[1]; z=zipfile.ZipFile(root/'Ладожское поселение-20261217T111905Z-1-001.zip')
rows=[]; indicators=[]
for n in z.namelist():
 info=z.getinfo(n); row={'path':n,'bytes':info.file_size,'sha256':hashlib.sha256(z.read(n)).hexdigest(),'scenario':'project' if '/сценарии/' in n else 'existing_or_context'}
 if n.endswith('.geojson'):
  d=json.loads(z.read(n)); fs=d.get('features',[]); attrs=collections.Counter(); missing=collections.Counter(); types=collections.Counter(); hashes=collections.Counter(); coords=[]
  def walk(a):
   if isinstance(a,list) and len(a)>=2 and isinstance(a[0],(int,float)) and isinstance(a[1],(int,float)): coords.append(a[:2])
   elif isinstance(a,list):
    for x in a: walk(x)
  for f in fs:
   p=f.get('properties') or {};attrs.update(p.keys());missing.update(k for k,v in p.items() if v is None or v=='');g=f.get('geometry');types.update([g.get('type') if g else 'null']);hashes[json.dumps(g,sort_keys=True)]+=1
   if g: walk(g.get('coordinates',[]))
  row.update(count=len(fs),crs=d.get('crs','не указан; RFC 7946 предполагает CRS84'),geometry=dict(types),attributes=dict(attrs),null_or_empty=dict(missing),duplicate_geometries=sum(v-1 for v in hashes.values() if v>1),bbox=[min(x[0] for x in coords),min(x[1] for x in coords),max(x[0] for x in coords),max(x[1] for x in coords)] if coords else None)
  if '/сервисы/' in n or '/сценарии/' in n:
   indicators.append({'id':n,'name':'Количество записей слоя '+pathlib.PurePosixPath(n).name,'unit':'записей','existing':len(fs) if row['scenario']=='existing_or_context' else None,'project':len(fs) if row['scenario']=='project' else None,'absolute_change':None,'relative_change':None,'source':n,'method':'Число записей GeoJSON без дедупликации','reliability':'инвентаризация, не подтверждение действующего статуса','limitations':'Слои могут пересекаться; проектный слой может содержать существующие объекты.'})
  if 'аттракторы.geojson' in n or n.endswith('/kindergarten.geojson') or n.endswith('/существующие гостиницы.geojson') or n.endswith('/building_with_children.geojson'):
   out=root/('data/scenarios' if row['scenario']=='project' else 'data/processed')/pathlib.PurePosixPath(n).name;out.write_bytes(z.read(n))
 rows.append(row)
(root/'outputs/reports/inventory.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
(root/'outputs/indicators/layer_counts.json').write_text(json.dumps(indicators,ensure_ascii=False,indent=2))
lines=['# Каталог исходных данных','', 'Архив не распаковывается на место; пути ниже — внутри исходного ZIP. Полная машинная инвентаризация, поля, пропуски, охват и точные дубликаты геометрий: [inventory.json](outputs/reports/inventory.json). Геометрическая валидность и топология не проверены. Назначение определено по имени и требует проверки.', '', '| Путь | Тип / число | CRS | Статус | Атрибуты |','|---|---|---|---|---|']
for r in rows:
 attrs=', '.join(r.get('attributes',{})); crs=str(r.get('crs','не исследован')).replace('|','/');lines.append(f"| {r['path']} | {pathlib.PurePosixPath(r['path']).suffix} / {r.get('count','—')} | {crs} | {r['scenario']} | {attrs} |")
(root/'DATA_CATALOG.md').write_text('\n'.join(lines))
print('files',len(rows),'geojson',sum('count' in r for r in rows))
for r in rows:
 if any(r['path'].endswith('/'+x) for x in ['kindergarten.geojson','school.geojson','основные_существующие_аттракторы.geojson','существующие_+_предлагаемые_аттракторы.geojson','существующие гостиницы.geojson','building_with_children.geojson']): print(r['path'],r.get('count'),r.get('duplicate_geometries'),r.get('null_or_empty'))
