"""Conditional planar connectivity sensitivity; not a verified pedestrian network."""
import collections,json,math,pathlib,zipfile,itertools
import geopandas as gpd,networkx as nx,numpy as np
from scipy.spatial import cKDTree
from shapely import set_precision,unary_union
from shapely.geometry import LineString,Point,mapping,shape
from shapely.ops import transform,nearest_points
from pyproj import Transformer
R=pathlib.Path(__file__).resolve().parents[1];z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip')
def raw(s):return json.loads(z.read(next(n for n in z.namelist() if n.endswith(s))))['features']
T=Transformer.from_crs('OGC:CRS84','EPSG:32636',always_xy=True);W=Transformer.from_crs('EPSG:32636','OGC:CRS84',always_xy=True)
def parts(g):return list(g.geoms) if g.geom_type=='MultiLineString' else [g]
def project(geom):return set_precision(transform(T.transform,geom),0.01)
base=[];missing_access=0; bridge=0
for f in raw('/roads_highway.geojson'):
 p=f['properties']; h=p.get('highway')
 if h in ('trunk','trunk_link','motorway','motorway_link','rest_area','bus_stop') or p.get('foot') in ('no','private') or p.get('access') in ('no','private') or not f.get('geometry'): continue
 missing_access+=p.get('foot') is None;bridge+=p.get('bridge') not in (None,'no') or p.get('tunnel') not in (None,'no')
 base.extend(project(g) for g in parts(shape(f['geometry'])) if g.geom_type=='LineString' and not g.is_empty)
proposed=[]
for f in raw('сценарии/roads.geojson'):
 proposed.extend(project(g) for g in parts(shape(f['geometry'])) if g.geom_type=='LineString')
baseline_geom=unary_union(base);connectors=[];endpoints=[]
for i,l in enumerate(proposed):
 for which,c in [('start',l.coords[0]),('end',l.coords[-1])]:
  p=Point(c);nearest=nearest_points(p,baseline_geom)[1];distance=p.distance(nearest);used=0.01<distance<=2.0
  if used: connectors.append(set_precision(LineString([p,nearest]),0.01))
  endpoints.append({'road':i,'end':which,'distance_m':round(distance,3),'short_connector_added':used})
def build(geoms):
 union=unary_union(geoms);g=nx.Graph()
 for line in parts(union):
  if line.geom_type!='LineString':continue
  for a,b in zip(line.coords,line.coords[1:]):
   a=tuple(a[:2]);b=tuple(b[:2]);d=math.dist(a,b)
   if d:g.add_edge(a,b,weight=d)
 return g
A=build(base);B=build(base+proposed+connectors)
def stats(g):
 c=sorted((len(c) for c in nx.connected_components(g)),reverse=True);return dict(nodes=len(g),edges=g.number_of_edges(),components=len(c),largest_nodes=c[0],length_m=round(sum(d['weight'] for *_,d in g.edges(data=True)),2))
def save_graph(g,p):
 h=nx.convert_node_labels_to_integers(g,label_attribute='xy')
 for _,d in h.nodes(data=True):d['x_m'],d['y_m']=d.pop('xy')
 nx.write_graphml(h,R/p)
save_graph(A,'data/processed/walk_graph_planar_sensitivity.graphml');save_graph(B,'data/scenarios/walk_graph_connected_sensitivity.graphml')
pois=raw('сервисы/основные_существующие_аттракторы.geojson');nodes=list(A.nodes);tree=cKDTree(nodes);selected=[]
for f in pois:
 p=f['properties'];pt=project(shape(f['geometry'])).representative_point();dist,idx=tree.query([pt.x,pt.y]);node=nodes[int(idx)];selected.append({'name':p['name'],'city':p['city'],'node':node,'snap_m':float(dist),'usable':dist<=100 and node in B})
route_rows=[];routes=[]
for a,b in itertools.combinations(selected,2):
 if not a['usable'] or not b['usable']: continue
 try:
  old_path=nx.shortest_path(A,a['node'],b['node'],weight='weight');old=nx.path_weight(A,old_path,'weight')+a['snap_m']+b['snap_m']
 except nx.NetworkXNoPath:old=None
 try:
  new_path=nx.shortest_path(B,a['node'],b['node'],weight='weight');new=nx.path_weight(B,new_path,'weight')+a['snap_m']+b['snap_m']
 except nx.NetworkXNoPath:new=None
 if old is not None and new is not None and new > old+0.02:raise ValueError('Scenario must not increase shortest distance')
 row={'from':a['name'],'to':b['name'],'baseline_m':round(old,2) if old is not None else None,'scenario_m':round(new,2) if new is not None else None,'difference_m':round(new-old,2) if new is not None and old is not None else None,'baseline_minutes_at_5kmh':round(old/1000*12,2) if old is not None else None,'project_minutes_at_5kmh':round(new/1000*12,2) if new is not None else None};route_rows.append(row)
 if old is not None and new is not None and old-new>1:
  for scenario,path in [('existing',old_path),('conditional_project',new_path)]:
   routes.append({'type':'Feature','properties':{'from':a['name'],'to':b['name'],'scenario':scenario,'note':'Экспериментальная сеть: прямые подходы к графу не показаны'},'geometry':mapping(transform(W.transform,LineString(path)))})
largest=max(nx.connected_components(B),key=len)
road_connectivity=[]
for i,l in enumerate(proposed):
 ends=[tuple(l.coords[0]),tuple(l.coords[-1])]
 road_connectivity.append({'road':i,'both_ends_in_largest_component':all(x in largest for x in ends)})
report={'road_connectivity':road_connectivity,'assumptions':'Условная планарная модель: все геометрические пересечения приняты за переходы в одном уровне; пешеходная доступность дорог с отсутствующим foot предполагается; 6 проектных дорог считаются пешеходно проходимыми; концы привязаны к существующей линии соединителями до 2 м; уровни, переходы, препятствия и точность координат не подтверждены. Значения не являются доказанным эффектом.','base':stats(A),'project':stats(B),'endpoints':endpoints,'connectors_count':len(connectors),'access_unspecified_lines':missing_access,'bridge_or_tunnel_lines':bridge,'anchors':[{k:v for k,v in x.items() if k!='node'} for x in selected],'pairs_evaluated':len(route_rows),'pairs_connected_baseline':sum(r['baseline_m'] is not None for r in route_rows),'pairs_connected_scenario':sum(r['scenario_m'] is not None for r in route_rows),'pairs_shortened_over_1m':sum(r['difference_m'] is not None and r['difference_m'] < -1 for r in route_rows),'routes':route_rows}
(R/'data/scenarios/conditional_connectors.geojson').write_text(json.dumps({'type':'FeatureCollection','features':[{'type':'Feature','properties':{'status':'hypothetical','note':'Соединитель до 2 м требует проверки'},'geometry':mapping(transform(W.transform,line))} for line in connectors]},ensure_ascii=False))
(R/'outputs/reports/route_sensitivity.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));(R/'data/scenarios/conditional_shortened_routes.geojson').write_text(json.dumps({'type':'FeatureCollection','features':routes},ensure_ascii=False))
print(json.dumps({k:v for k,v in report.items() if k not in ('routes','anchors')},ensure_ascii=False,indent=2));print('largest changes',sorted((x for x in route_rows if x['difference_m'] is not None),key=lambda x:x['difference_m'])[:8])
