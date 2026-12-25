from pathlib import Path
import zipfile,json,collections
base=Path(__file__).resolve().parents[1]
web=base/'web/data'
z=zipfile.ZipFile(base/'Ладожское поселение-20261217T111905Z-1-001.zip')
info=next(i for i in z.infolist() if i.filename.endswith('/blocks.geojson') and i.file_size>100000)
blocks=json.loads(z.read(info))
points=json.loads((web/'analytics/buildings_social_accessibility.geojson').read_text(encoding='utf-8'))['features']
analyses={}
for cat in ['school','kindergarten']:
 for scen in ['existing','project']:
  f=json.loads((web/f'{cat}_{scen}_analysis.geojson').read_text(encoding='utf-8'))['features']
  analyses[(cat,scen)]={x['properties']['stable_id']:x['properties'] for x in f}
def inside_ring(pt,ring):
 x,y=pt; inside=False
 for (x1,y1),(x2,y2) in zip(ring,ring[1:]):
  if (y1>y)!=(y2>y) and x < (x2-x1)*(y-y1)/(y2-y1)+x1:inside=not inside
 return inside
def inside_poly(pt, poly):
 return bool(poly) and inside_ring(pt,poly[0]) and not any(inside_ring(pt,h) for h in poly[1:])
geoms=[]
for b in blocks['features']:
 polygons=b['geometry']['coordinates']
 allpoints=[p for poly in polygons for ring in poly for p in ring]
 xs=[p[0] for p in allpoints];ys=[p[1] for p in allpoints]
 geoms.append((min(xs),min(ys),max(xs),max(ys),polygons))
assign=[[] for b in geoms]
overlap=outside=outside_population=0
for f in points:
 x,y=f['geometry']['coordinates'];matches=[]
 for i,(xmin,ymin,xmax,ymax,polys) in enumerate(geoms):
  if xmin<=x<=xmax and ymin<=y<=ymax and any(inside_poly((x,y),p) for p in polys):matches.append(i)
 if not matches:
  outside+=1
  outside_population+=f['properties'].get('population') or 0
  continue
 if len(matches)>1:overlap+=1
 assign[matches[0]].append(f['properties'])
def weighted(items,key,strict=False):
 if strict and any((p.get('population') or 0)>0 and p.get(key) is None for p in items):return None
 valid=[(p.get(key),p.get('population',0)) for p in items if p.get(key) is not None and (p.get('population') or 0)>0]
 weight=sum(w for _,w in valid)
 return round(sum(float(v)*w for v,w in valid)/weight,3) if weight else None
categories=['school','kindergarten','polyclinic','library','museum','sport']
for i,(f,items) in enumerate(zip(blocks['features'],assign)):
 population=sum(p.get('population') or 0 for p in items)
 props={'block_id':f'block_{i+1:04d}','building_count':len(items),'population':population}
 for scen in ['existing','project']:
  props['deficit_count_'+scen]=weighted(items,'deficit_count_'+scen)
  for cat in categories:props[f'{cat}_{scen}_m']=weighted(items,f'{cat}_{scen}_m',strict=True)
  for cat in ['school','kindergarten']:
   aa=[analyses[(cat,scen)].get(p['stable_id']) for p in items]
   aa=[p for p in aa if p and p.get('demand') is not None and p.get('demand_left') is not None]
   demand=sum(max(0,float(p['demand'])) for p in aa)
   left=sum(max(0,float(p['demand_left'])) for p in aa)
   props[f'{cat}_{scen}_demand']=round(demand,2)
   props[f'{cat}_{scen}_coverage']=round(max(0,min(1,1-left/demand)),4) if demand else None
 props['settlement']='all'
 settlements=collections.Counter(p.get('settlement') for p in items if p.get('settlement'))
 if settlements:props['settlement']=settlements.most_common(1)[0][0]
 f['properties']=props
out=web/'analytics/blocks_social_accessibility.geojson'
out.write_text(json.dumps(blocks,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
print('blocks',len(blocks['features']),'with buildings',sum(bool(v) for v in assign),'buildings outside',outside,'multiple matches',overlap,'population outside',outside_population)
