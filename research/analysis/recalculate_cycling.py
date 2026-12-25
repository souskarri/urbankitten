import os,sys,time,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import geopandas as gpd
import networkx as nx
import common as C
import road_network as RN
import scenario_comparison as SC
from network_centrality_project import key_geom
if nx.__version__ != '3.7':
    raise RuntimeError('Для сопоставимости требуется NetworkX 3.7 (см. analysis/requirements.txt)')
start=time.time()
print('BUILD GRAPHS',flush=True)
g0=C.build_graph();g1=C.build_graph(include_project_roads=True,include_cycling=True)
ni0=C.NetworkIndex(g0,'walk');ni1=C.NetworkIndex(g1,'walk')
car0=C.NetworkIndex(C.build_graph(include_project_roads=True),'car').G
car1=C.NetworkIndex(g1,'car').G
assert car0.number_of_edges()==car1.number_of_edges()
assert abs(sum(d['length_m'] for _,_,d in car0.edges(data=True))-sum(d['length_m'] for _,_,d in car1.edges(data=True)))<.01
print('GRAPHS',g0.number_of_nodes(),g1.number_of_nodes(),'car edges',car1.number_of_edges(),flush=True)
old_path=C.IND_DIR/'road_network.json'; out=json.loads(old_path.read_text(encoding='utf-8'))
out['connectivity']['project']=RN.connectivity_stats(g1)
out['connectivity']['walk']['project']=RN.connectivity_stats(ni1.G)
print('EFFICIENCY',round(time.time()-start),flush=True)
rep=[{'road_index':i} for i in range(len(C.web_gdf('scenario_roads.geojson')))]
out['project_road_efficiency_walk']=RN.project_road_efficiency(g0,rep)
out['sources'].append('web/data/cycling_project.geojson')
out['cycling_method']='Велолинии разрешены для пешеходов, но не автомобилей; наземные пересечения считаются соединёнными, концы соединяются на расстоянии до 2 м.'
C.write_json(out,old_path)
print('ISOCHRONES',round(time.time()-start),flush=True)
iso=RN.isochrones(g1,C.key_objects(),mode='walk')
C.write_geojson(iso,C.AN_DIR/'isochrones_walk_project.geojson',source='дороги и проектная велодорожка',scenario='project',method=out['cycling_method'],limitations='Соединение наземных пересечений — модельное допущение; скорость 5 км/ч.')
print('CENTRALITY',round(time.time()-start),flush=True)
sub=ni1.G.subgraph(max(nx.connected_components(ni1.G),key=len)).copy()
cb=RN.centrality(sub);p90=cb.betweenness.quantile(.90);cb['b_norm']=(cb.betweenness/p90).clip(upper=1) if p90 else 0
gdf=RN.edge_frame_to_gdf(cb,ni1.G)
old=gpd.read_file(C.AN_DIR/'network_betweenness.geojson').to_crs(C.METRIC_CRS)
old_values={key_geom(g):v for g,v in zip(old.geometry,old.betweenness)}
gdf['betweenness_existing']=[old_values.get(key_geom(g)) for g in gdf.geometry]
gdf['betweenness_delta']=gdf['betweenness']-gdf['betweenness_existing']
C.write_geojson(gdf,C.AN_DIR/'network_betweenness_project.geojson',source='дороги и проектная велодорожка',scenario='project',method='NetworkX edge betweenness k=800 seed=42; '+out['cycling_method'],limitations='Модельная центральность, не фактический поток.')
print('SCENARIOS',round(time.time()-start),flush=True)
SC.main()
import shutil
for filename in ('road_network.json', 'scenario_comparison.json'):
    shutil.copyfile(C.IND_DIR / filename, C.AN_DIR / filename)
print('DONE',round(time.time()-start),flush=True)
