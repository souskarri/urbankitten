"""Compute 1 km network proximity by service category for source blocks."""
import os
os.environ.setdefault('PROJ_LIB',r'C:\Program Files\QGIS 3.40.11\share\proj')
import json, math, re, heapq
from pathlib import Path
import networkx as nx
import numpy as np
from scipy.spatial import cKDTree
from pyproj import Transformer
from shapely.geometry import shape

root=Path(__file__).resolve().parents[1]
data=root/'web/data'
buildings=json.loads((data/'analytics/buildings_social_accessibility.geojson').read_text(encoding='utf-8'))['features']
blocks=json.loads((data/'analytics/blocks_social_accessibility.geojson').read_text(encoding='utf-8'))
services=json.loads((data/'social_services.geojson').read_text(encoding='utf-8'))['features']
cats=['kindergarten','school','polyclinic','hospital','emergency','dentist','extra_education','library','community_centre','sport_centre','stadium','pitch','playground','museum','swimming_pool']
transform=Transformer.from_crs(4326,32636,always_xy=True)
def graph(path):
 src=nx.read_graphml(root/path)
 g=nx.Graph()
 coords={n:(float(p['x_m']),float(p['y_m'])) for n,p in src.nodes(data=True)}
 for u,v,p in src.edges(data=True):g.add_edge(coords[u],coords[v],weight=float(p['weight']))
 return g
graphs={'existing':graph('data/processed/walk_graph_planar_sensitivity.graphml'),'project':graph('data/scenarios/walk_graph_connected_sensitivity.graphml')}
nodes=list(graphs['existing'].nodes)
tree=cKDTree(nodes)
def snap(features):
 coords=[]
 for f in features:
  p=shape(f['geometry']).representative_point()
  coords.append(transform.transform(p.x,p.y))
 return tree.query(np.array(coords)) if coords else ([],[])
bd,bi=snap(buildings)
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
assignment=[]
for f in buildings:
 x,y=f['geometry']['coordinates'];found=None
 for i,(xmin,ymin,xmax,ymax,polys) in enumerate(geoms):
  if xmin<=x<=xmax and ymin<=y<=ymax and any(inside_poly((x,y),p) for p in polys):found=i;break
 assignment.append(found)
results={}
for cat in cats:
 features=[f for f in services if re.sub(r'_\d+$','',f['properties']['feature_uid']).split('_',1)[1]==cat]
 for scenario,g in graphs.items():
  selected=[f for f in features if scenario=='project' or f['properties']['scenario_status']=='existing']
  key=f'near_{cat}_{scenario}'
  if not selected:
   for block in blocks['features']:block['properties'][key]=None
   results[key]={'status':'no_source','population':None}
   continue
  ds,ix=snap(selected)
  sources={}
  for d,k in zip(ds,ix):
   n=nodes[k]
   if d<=100 and n in g:sources[n]=min(sources.get(n,math.inf),float(d))
  if not sources:
   for block in blocks['features']:block['properties'][key]=None
   results[key]={'status':'no_attached_objects','population':None}
   continue
  hub=('virtual',cat,scenario);g.add_node(hub)
  for n,d in sources.items():g.add_edge(hub,n,weight=d)
  distances=nx.single_source_dijkstra_path_length(g,hub,cutoff=1000,weight='weight')
  g.remove_node(hub)
  accum=[[0.,0.,0.] for _ in blocks['features']]
  covered=0
  for j,f in enumerate(buildings):
   pop=float(f['properties'].get('population') or 0)
   if not pop:continue
   k=assignment[j]
   if k is None:continue
   accum[k][2]+=pop
   node=nodes[bi[j]]
   if bd[j]>100 or node not in g:continue
   accum[k][1]+=pop
   if distances.get(node,math.inf)+bd[j]<=1000:
    accum[k][0]+=pop;covered+=pop
  for block,(near,valid,total) in zip(blocks['features'],accum):
   # A partial network attachment cannot represent the whole block.
   block['properties'][key]=round(near/valid,4) if valid and abs(valid-total)<1e-8 else None
  results[key]={'status':'ok','population':int(covered),'attached_objects':len(sources),'records':len(selected)}
out=data/'analytics/blocks_social_accessibility.geojson'
out.write_text(json.dumps(blocks,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
(root/'outputs/reports/block_category_network_access.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
for k,v in results.items():print(k,v)
