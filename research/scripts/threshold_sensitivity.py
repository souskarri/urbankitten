import json,pathlib
import geopandas as gpd,networkx as nx,numpy as np,pandas as pd
from scipy.spatial import cKDTree
from objectnat import get_service_provision,get_provision_buildings
R=pathlib.Path(__file__).resolve().parents[1]
def graph(path):
 src=nx.read_graphml(R/path);g=nx.Graph();d={n:(float(p['x_m']),float(p['y_m'])) for n,p in src.nodes(data=True)}
 for u,v,p in src.edges(data=True):g.add_edge(d[u],d[v],weight=float(p['weight']))
 return g
A=graph('data/processed/walk_graph_planar_sensitivity.graphml');B=graph('data/scenarios/walk_graph_connected_sensitivity.graphml');nodes=list(A.nodes);tree=cKDTree(nodes)
def attach(df):
 pts=df.to_crs(32636).representative_point();return tree.query(np.array([[pts.x,pts.y] for pts in pts]))
b=gpd.read_file(R/'data/processed/osm_area_buildings_identified.geojson').set_index('stable_id',drop=False);bd,bi=attach(b);results=[]
for cat,demand,file in [('kindergarten','kindergarten_children','osm_area_kindergartens_identified.geojson'),('school','schoolchildren','osm_area_schools_identified.geojson')]:
 s=gpd.read_file(R/'data/processed'/file).set_index('stable_id',drop=False);s['capacity']=pd.to_numeric(s['capacity']);sd,si=attach(s)
 for scenario,g in [('existing',A),('conditional_project',B)]:
  m=np.full((len(b),len(s)),np.inf)
  for j,(d,k) in enumerate(zip(sd,si)):
   if d>100 or nodes[k] not in g:continue
   paths=nx.single_source_dijkstra_path_length(g,nodes[k],cutoff=1000,weight='weight')
   for i,(db,ki) in enumerate(zip(bd,bi)):
    if db<=100 and nodes[ki] in paths:m[i,j]=db+d+paths[nodes[ki]]
  od=pd.DataFrame(m,index=b.index,columns=s.index)
  for threshold in (500,1000):
   res=get_service_provision(buildings=b,services=s,distance_matrix=od,threshold=threshold,buildings_demand_column=demand,services_capacity_column='capacity',seed=500);bp=get_provision_buildings(b,res);bp['osm_municipality']=b['osm_municipality']
   for area,group in [('Территория',bp),*list(bp.groupby('osm_municipality'))]:
    row={'category':cat,'scenario':scenario,'threshold_m':threshold,'area':area,'demand':int(group.demand.sum()),'within':int(group.supplied_demands_within.sum()),'outside':int(group.supplied_demands_without.sum()),'unallocated':int(group.demand_left.sum())};assert row['within']+row['outside']+row['unallocated']==row['demand'];results.append(row)
   output=R/'data'/('processed' if scenario=='existing' else 'scenarios')/f'{cat}_{scenario}_{threshold}m_osm.geojson';bp.to_crs(4326).to_file(output,driver='GeoJSON',index=False)
report={'limitations':'Чувствительность к 500 и 1000 м без утверждения нормативного соответствия. Группы по предварительным муниципальным границам OSM, а не по границам населённых пунктов. ObjectNat распределяет спрос по всей территории, в том числе через границы. Не доказаны проходимость сети, единицы и актуальность вместимости, происхождение модельного спроса; OD ограничена 1000 м по рёбрам до учёта прямых подходов. Возможности распределения за пределами порога неполны. Проектная сеть условная, новый детский сад отсутствует.','results':results}
(R/'outputs/reports/threshold_sensitivity.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps([r for r in results if r['area']=='Территория'],ensure_ascii=False,indent=2))
