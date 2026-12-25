import json,pathlib,itertools
import geopandas as gpd,networkx as nx,numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import LineString,mapping
from shapely.ops import transform
from pyproj import Transformer
R=pathlib.Path(__file__).resolve().parents[1]
def graph(path):
 src=nx.read_graphml(R/path);g=nx.Graph();d={n:(float(p['x_m']),float(p['y_m'])) for n,p in src.nodes(data=True)}
 for u,v,p in src.edges(data=True):g.add_edge(d[u],d[v],weight=float(p['weight']))
 return g
A=graph('data/processed/walk_graph_planar_sensitivity.graphml');B=graph('data/scenarios/walk_graph_connected_sensitivity.graphml');nodes=list(A.nodes);tree=cKDTree(nodes);d=gpd.read_file(R/'data/processed/основные_существующие_аттракторы.geojson');names=['Церковь Климента','Староладожская крепость','Церковь Троицы Живоначальной'];rows=[];W=Transformer.from_crs(32636,4326,always_xy=True).transform
for name in names:
 sub=d[d['name']==name];assert len(sub)==1;p=sub.to_crs(32636).representative_point().iloc[0];distance,idx=tree.query([p.x,p.y]);assert distance<=100;rows.append((name,nodes[int(idx)],float(distance)))
features=[]
for a,b in itertools.combinations(rows,2):
 for status,g in [('existing',A),('conditional_project',B)]:
  try:p=nx.shortest_path(g,a[1],b[1],weight='weight')
  except nx.NetworkXNoPath:continue
  length=nx.path_weight(g,p,'weight')+a[2]+b[2];features.append({'type':'Feature','properties':{'origin':a[0],'destination':b[0],'scenario':status,'distance_m':round(length,1),'minutes_5kmh':round(length/1000*12,1),'warning':'Условный граф; прямые подходы до ближайших вершин в длине учтены, но в геометрии не показаны.'},'geometry':mapping(transform(W,LineString(p)))})
(R/'data/processed/example_routes_exploratory.geojson').write_text(json.dumps({'type':'FeatureCollection','features':features},ensure_ascii=False));print('paths',len(features))
