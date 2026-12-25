import json,pathlib
import geopandas as gpd,networkx as nx,numpy as np,pandas as pd
from scipy.spatial import cKDTree
from objectnat import get_service_provision,get_provision_buildings,get_provision_links
R=pathlib.Path(__file__).resolve().parents[1]
def graph(path):
 src=nx.read_graphml(R/path);g=nx.Graph();nodes={n:(float(d['x_m']),float(d['y_m'])) for n,d in src.nodes(data=True)}
 for u,v,d in src.edges(data=True):g.add_edge(nodes[u],nodes[v],weight=float(d['weight']))
 return g
A=graph('data/processed/walk_graph_planar_sensitivity.graphml');B=graph('data/scenarios/walk_graph_connected_sensitivity.graphml');nodes=list(A.nodes);tree=cKDTree(nodes)
def attach(df):
 p=df.to_crs(32636).representative_point();return tree.query(np.array([[p.x,p.y] for p in p]))
b=gpd.read_file(R/'data/processed/buildings_identified.geojson').set_index('stable_id',drop=False);bd,bi=attach(b);results=[]
for kind,demand,filename in [('kindergarten','kindergarten_children','kindergartens_identified.geojson'),('school','schoolchildren','schools_identified.geojson')]:
 s=gpd.read_file(R/'data/processed'/filename).set_index('stable_id',drop=False);s['capacity']=pd.to_numeric(s['capacity']);sd,si=attach(s)
 for scenario,g in [('existing',A),('conditional_project',B)]:
  m=np.full((len(b),len(s)),np.inf)
  for j,(d,k) in enumerate(zip(sd,si)):
   if d>100 or nodes[k] not in g:continue
   lengths=nx.single_source_dijkstra_path_length(g,nodes[k],cutoff=1000,weight='weight')
   for i,(db,ki) in enumerate(zip(bd,bi)):
    if db<=100 and nodes[ki] in lengths:m[i,j]=db+d+lengths[nodes[ki]]
  od=pd.DataFrame(m,index=b.index,columns=s.index);res=get_service_provision(buildings=b,services=s,distance_matrix=od,threshold=1000,buildings_demand_column=demand,services_capacity_column='capacity',seed=500);bp=get_provision_buildings(b,res)
  vals={'category':kind,'scenario':scenario,'demand':int(bp.demand.sum()),'within':int(bp.supplied_demands_within.sum()),'outside':int(bp.supplied_demands_without.sum()),'unallocated':int(bp.demand_left.sum())};assert vals['within']+vals['outside']+vals['unallocated']==vals['demand'];results.append(vals)
  bp.to_crs(4326).to_file(R/'data'/('processed' if scenario=='existing' else 'scenarios')/(kind+'_planar_'+scenario+'.geojson'),driver='GeoJSON',index=False)
  links=get_provision_links(b,s,res)
  if len(links):
   links=links[links['distance']<=1000]
   links.to_crs(4326).to_file(R/'data'/('processed' if scenario=='existing' else 'scenarios')/(kind+'_planar_'+scenario+'_links.geojson'),driver='GeoJSON',index=False)
report={'assumptions':'Планарный тест: все пересечения на одном уровне, проектные дороги пригодны для пешеходов, соединители до 2 м; привязка объектов до 100 м; 1000 м — исследовательский порог, не норматив. Разрывы и незаполненные теги влияют на результат. Положение и ёмкость нового детсада не заданы. Разница — условный эффект только добавления дорог, не фактический прогноз. ObjectNat seed=500.','results':results}
(R/'outputs/reports/provision_sensitivity.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))
