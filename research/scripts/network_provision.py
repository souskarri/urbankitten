import json,zipfile,collections,math,pathlib
import numpy as np,pandas as pd,geopandas as gpd,networkx as nx
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely.geometry import shape, mapping
from shapely.validation import explain_validity
from objectnat import get_service_provision,get_provision_buildings,get_provision_services,get_provision_links
R=pathlib.Path(__file__).resolve().parents[1]; z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip')
def source(s):
 n=next(n for n in z.namelist() if n.endswith(s));return json.loads(z.read(n))
def write(path,d): (R/path).write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False))
blocks=source('сценарии/blocks.geojson');good=[];bad=[]
for i,f in enumerate(blocks['features']):
 geom=shape(f['geometry']) if f['geometry'] else None
 if geom is None or not geom.is_valid or geom.is_empty:
  bad.append({'source_index_zero_based':i,'reason':explain_validity(geom) if geom else 'геометрия отсутствует','original_geometry':f['geometry']});continue
 f['properties']['stable_id']=f'scenario_block_{i:04d}';good.append(f)
write('data/scenarios/blocks_valid.geojson',{'type':'FeatureCollection','features':good});write('outputs/reports/blocks_excluded.json',bad)
def frame(s,prefix):
 fs=source(s)['features'];
 for i,f in enumerate(fs):f['properties']['stable_id']=f'{prefix}_{i:05d}'
 d=gpd.GeoDataFrame.from_features(fs,crs='OGC:CRS84').set_index('stable_id',drop=False);return d
b=frame('building_with_children.geojson','building').rename(columns={'id':'source_building_id'});s=frame('сервисы/kindergarten.geojson','kindergarten');s['capacity']=pd.to_numeric(s['capacity']);b.to_file(R/'data/processed/buildings_identified.geojson',driver='GeoJSON',index=False);s.to_file(R/'data/processed/kindergartens_identified.geojson',driver='GeoJSON',index=False)
roads=source('/roads_highway.geojson')['features'];project=Transformer.from_crs('OGC:CRS84','EPSG:32636',always_xy=True);G=nx.Graph(); excluded=collections.Counter();
for f in roads:
 p=f['properties']; h=p.get('highway');foot=p.get('foot');access=p.get('access');
 if h in ('trunk','trunk_link','motorway','motorway_link','rest_area','bus_stop') or foot in ('no','private') or access in ('no','private'):
  excluded[h]+=1;continue
 geom=f.get('geometry');
 if not geom:continue
 lines=geom['coordinates'] if geom['type']=='MultiLineString' else [geom['coordinates']] if geom['type']=='LineString' else []
 for line in lines:
  for a,c in zip(line,line[1:]):
   u=tuple(round(float(x),7) for x in a[:2]);v=tuple(round(float(x),7) for x in c[:2]);
   if u==v:continue
   x,y=project.transform(*u);xx,yy=project.transform(*v);d=math.hypot(x-xx,y-yy)
   if d>0:G.add_edge(u,v,weight=d)
export_graph=nx.convert_node_labels_to_integers(G, label_attribute='original_coordinates')
for _,attrs in export_graph.nodes(data=True):
 lon,lat=attrs.pop('original_coordinates');attrs.update(lon=lon,lat=lat)
nx.write_graphml(export_graph, R/'data/processed/walk_graph_exploratory.graphml')
nodes=list(G.nodes);xy=np.array([project.transform(*n) for n in nodes]);tree=cKDTree(xy)
def snap(gdf):
 p=gdf.to_crs(32636).geometry.representative_point();return tree.query(np.array([[p.x,p.y] for p in p]))
bd,bi=snap(b);sd,si=snap(s); b['snap_distance_m']=bd;s['snap_distance_m']=sd
# OD includes straight access legs. No connector is allowed over 100 m.
mat=np.full((len(b),len(s)),np.inf)
for j,(dist,k) in enumerate(zip(sd,si)):
 if dist>100:continue
 lengths=nx.single_source_dijkstra_path_length(G,nodes[k],cutoff=1000,weight='weight')
 for i,(db,ki) in enumerate(zip(bd,bi)):
  if db<=100 and nodes[ki] in lengths:mat[i,j]=db+dist+lengths[nodes[ki]]
# ObjectNat expects unreachable as infinity
od=pd.DataFrame(mat,index=b.index,columns=s.index)
od.replace([np.inf,-np.inf],np.nan).to_csv(R/'outputs/indicators/kindergarten_od_exploratory.csv',index_label='building_id')
result=get_service_provision(buildings=b,services=s,distance_matrix=od,threshold=1000,buildings_demand_column='kindergarten_children',services_capacity_column='capacity',seed=500)
bp=get_provision_buildings(b,result);sp=get_provision_services(s,result);links=get_provision_links(b,s,result)
for name,df in [('kindergarten_buildings_exploratory.geojson',bp),('kindergarten_services_exploratory.geojson',sp),('kindergarten_links_exploratory.geojson',links)]:
 if len(df):df.to_crs(4326).to_file(R/'data/processed'/name,driver='GeoJSON',index=False)
scenario=frame('сценарии/roads.geojson','scenario_road').to_crs(32636)
scenario_stats=[]
for _,row in scenario.iterrows():
 geom=row.geometry; parts=list(geom.geoms) if geom.geom_type=='MultiLineString' else [geom]
 for part in parts:
  start,end=part.coords[0],part.coords[-1];dist,_=tree.query(np.array([start[:2],end[:2]]));scenario_stats.append({'stable_id':row.stable_id,'length_m':round(part.length,2),'endpoint_distance_to_existing_vertex_m':[round(float(x),2) for x in dist]})
components=sorted((len(c) for c in nx.connected_components(G)),reverse=True)
report={'network':{'model':'неориентированный экспериментальный граф по совпадающим вершинам исходных линий; без пересечения линий и уровней','nodes':len(G),'edges':G.number_of_edges(),'components':len(components),'largest_component_nodes':components[0] if components else 0,'total_edge_length_m':sum(e['weight'] for _,_,e in G.edges(data=True)),'excluded_highway_counts':dict(excluded),'crs_for_length':'EPSG:32636'},'scenario_roads_diagnostic':{'parts':scenario_stats,'warning':'Категория движения не указана; расстояния до вершин не доказывают соединение или доступность. Маршрутный сценарий не рассчитан.'},'attachment':{'maximum_m':100,'buildings_over_limit':int((bd>100).sum()),'children_in_buildings_over_limit':int(b.loc[bd>100,'kindergarten_children'].sum()),'kindergartens_over_limit':int((sd>100).sum()),'kindergarten_snap_m':[round(float(x),2) for x in sd]},'provision_experimental':{'threshold_m':1000,'seed':500,'total_demand':int(bp.demand.sum()),'supplied_within':int(bp.supplied_demands_within.sum()),'supplied_outside':int(bp.supplied_demands_without.sum()),'demand_left':int(bp.demand_left.sum()),'units':'дети','warning':'Исследовательская модель, порог 1000 м и допустимое расстояние привязки 100 м — допущения, не норматив; граф неполон; прямые отрезки привязки могут проходить через препятствия. Недоступность графа не доказывает необеспеченность.'},'blocks':{'usable':len(good),'excluded':bad}}
write('outputs/reports/network_provision_exploratory.json',report)
print(json.dumps({k:v for k,v in report.items() if k!='blocks'},ensure_ascii=False,indent=2))
