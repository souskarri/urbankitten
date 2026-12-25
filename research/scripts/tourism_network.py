import json,pathlib,itertools,math
import geopandas as gpd,networkx as nx,numpy as np
from scipy.spatial import cKDTree
R=pathlib.Path(__file__).resolve().parents[1]
def graph(path):
 src=nx.read_graphml(R/path);g=nx.Graph();d={n:(float(p['x_m']),float(p['y_m'])) for n,p in src.nodes(data=True)}
 for u,v,p in src.edges(data=True):g.add_edge(d[u],d[v],weight=float(p['weight']))
 return g
A=graph('data/processed/walk_graph_planar_sensitivity.graphml');B=graph('data/scenarios/walk_graph_connected_sensitivity.graphml');nodes=list(A.nodes);tree=cKDTree(nodes)
d=gpd.read_file(R/'data/scenarios/существующие_+_предлагаемые_аттракторы.geojson');pts=d.to_crs(32636).representative_point();dist,idx=tree.query(np.column_stack([pts.x,pts.y]));anchors=[]
for i,r in d.iterrows():anchors.append({'id':f'attractor_{i:03d}','name':r['name'],'city':r['city'],'status':r['status'],'node':nodes[int(idx[i])],'snap_m':float(dist[i]),'usable':float(dist[i])<=100 and nodes[int(idx[i])] in B})
paths={};
for i,a in enumerate(anchors):
 if not a['usable']:continue
 for label,g in [('existing',A),('conditional_project',B)]:
  if label=='existing' and a['status']!='существующий':continue
  paths[i,label]=nx.single_source_dijkstra_path_length(g,a['node'],weight='weight')
rows=[]
for i,j in itertools.combinations(range(len(anchors)),2):
 x,y=anchors[i],anchors[j];old=None;new=None
 if x['usable'] and y['usable']:
  if x['status']==y['status']=='существующий':old=paths.get((i,'existing'),{}).get(y['node'])
  new=paths.get((i,'conditional_project'),{}).get(y['node'])
  if old is not None:old+=x['snap_m']+y['snap_m']
  if new is not None:new+=x['snap_m']+y['snap_m']
 if old is not None and new is not None:assert new<=old+.02
 rows.append({'origin':x['id'],'destination':y['id'],'existing_m':round(old,2) if old is not None else None,'project_m':round(new,2) if new is not None else None,'existing_applicable':x['status']==y['status']=='существующий','note':'null может означать недоступность модели, непривязанный объект или отсутствие проектной точки в базовом сценарии'})
report={'assumptions':'Условные пешеходные планарные графы, проектные дороги и переходы не проверены; точки притяжения привязаны к ближайшей вершине исходного графа до 100 м по прямой, подход не проверен. Новые объекты не входят в базовый сценарий; статус не гарантирует реализации. Маршрут не доказывает туристический поток.','anchors':[{k:v for k,v in x.items() if k!='node'} for x in anchors],'existing_attractions':sum(x['status']=='существующий' for x in anchors),'proposed_attractions':sum(x['status']=='предлагаемый' for x in anchors),'unattached_attractions':sum(not x['usable'] for x in anchors),'baseline_pairs_applicable':sum(x['existing_applicable'] for x in rows),'baseline_connected_pairs':sum(x['existing_m'] is not None for x in rows),'project_pairs_applicable':len(rows),'project_connected_pairs':sum(x['project_m'] is not None for x in rows),'routes':rows}
(R/'outputs/reports/tourism_network_sensitivity.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in report.items() if k not in ('routes','anchors')},ensure_ascii=False,indent=2))
