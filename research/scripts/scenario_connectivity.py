import json, zipfile, pathlib, collections
import networkx as nx, geopandas as gpd
from shapely.geometry import shape, Point
from shapely import STRtree
from pyproj import Transformer
R=pathlib.Path(__file__).resolve().parents[1]
z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip')
def raw(s): return json.loads(z.read(next(n for n in z.namelist() if n.endswith(s))))['features']
roads=raw('/roads_highway.geojson'); scenario=raw('сценарии/roads.geojson'); T=Transformer.from_crs('OGC:CRS84','EPSG:32636',always_xy=True)
base=nx.read_graphml(R/'data/processed/walk_graph_exploratory.graphml');G=nx.Graph();
for _,p in base.nodes(data=True): G.add_node((round(float(p['lon']),7),round(float(p['lat']),7)))
lookup={i:(round(float(p['lon']),7),round(float(p['lat']),7)) for i,p in base.nodes(data=True)}
for u,v,p in base.edges(data=True):G.add_edge(lookup[u],lookup[v],weight=float(p['weight']))
base_nodes=set(G.nodes);base_components={n:i for i,c in enumerate(nx.connected_components(G)) for n in c}
# For exact geometric contact we separately index all eligible input line segments in metric CRS.
from shapely.ops import transform
lines=[]
for f in roads:
 p=f['properties']; h=p.get('highway')
 if h in ('trunk','trunk_link','motorway','motorway_link','rest_area','bus_stop') or p.get('foot') in ('no','private') or p.get('access') in ('no','private') or not f.get('geometry'): continue
 geom=shape(f['geometry']);lines.extend([transform(T.transform,x) for x in (geom.geoms if geom.geom_type=='MultiLineString' else [geom]) if x.geom_type=='LineString'])
tree=STRtree(lines);details=[]
for i,f in enumerate(scenario):
 geom=shape(f['geometry']);parts=list(geom.geoms) if geom.geom_type=='MultiLineString' else [geom]
 for j,part in enumerate(parts):
  coords=[tuple(round(float(x),7) for x in c[:2]) for c in part.coords];endpoints=[coords[0],coords[-1]];metric=transform(T.transform,part); endpoint_info=[]
  for p in endpoints:
   pt=transform(T.transform,Point(p));near=lines[int(tree.nearest(pt))];endpoint_info.append({'distance_to_nearest_eligible_line_m':round(pt.distance(near),3),'coincides_with_graph_vertex':p in base_nodes,'component':base_components.get(p)})
  candidates=tree.query(metric,predicate='intersects'); intersections=len(candidates)
  for a,b in zip(coords,coords[1:]):
   if a==b:continue
   ax,ay=T.transform(*a);bx,by=T.transform(*b);length=((ax-bx)**2+(ay-by)**2)**0.5
   if not G.has_edge(a,b):G.add_edge(a,b,weight=length,scenario=True)
  details.append({'id':f'scenario_road_{i:05d}_{j}','length_m':round(metric.length,2),'endpoints':endpoint_info,'intersecting_existing_lines':intersections,'shared_existing_vertices':sum(x in base_nodes for x in coords)})
def stats(graph):
 comps=sorted((len(x) for x in nx.connected_components(graph)),reverse=True)
 return {'nodes':graph.number_of_nodes(),'edges':graph.number_of_edges(),'components':len(comps),'largest_component_nodes':comps[0],'edge_length_m':round(sum(d['weight'] for *_,d in graph.edges(data=True)),2)}
scenario_graph=nx.convert_node_labels_to_integers(G,label_attribute='coords')
for _,d in scenario_graph.nodes(data=True):d['lon'],d['lat']=d.pop('coords')
nx.write_graphml(scenario_graph,R/'data/scenarios/graph_scenario_exact_vertices_exploratory.graphml')
existing=raw('сервисы/основные_существующие_аттракторы.geojson');combined=raw('сценарии/существующие_+_предлагаемые_аттракторы.geojson')
def key(f):
 p=f['properties'];return (p.get('name'),p.get('city'),p.get('category'),json.dumps(f.get('geometry'),sort_keys=True,ensure_ascii=False))
a=collections.Counter(key(f) for f in existing);b=collections.Counter(key(f) for f in combined if f['properties'].get('status')=='существующий');status=collections.Counter(f['properties'].get('status') for f in combined)
report={'baseline':stats(nx.Graph(base)),'scenario_exact_vertices_assuming_roads_walkable':stats(G),'scenario_roads':details,'interpretation':'Технический тест при условии пешеходной проходимости шести линий; их режим не указан. Соединение только по совпадающим вершинам, пересечения внутри сегментов не разделяются. Различия не являются подтвержденным эффектом проекта.','attractions':{'existing_layer_count':len(existing),'mixed_scenario_status_counts':dict(status),'existing_records_missing_from_scenario':sum((a-b).values()),'existing_records_added_in_scenario':sum((b-a).values()),'by_city_status':dict(collections.Counter(f["properties"].get('city','?')+' / '+f['properties'].get('status','?') for f in combined))}}
(R/'outputs/reports/scenario_connectivity.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))
