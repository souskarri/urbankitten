import json,zipfile,pathlib
import geopandas as gpd, networkx as nx, pandas as pd,numpy as np
from scipy.spatial import cKDTree
from pyproj import Transformer
from objectnat import get_service_provision,get_provision_buildings,get_provision_services,get_provision_links
R=pathlib.Path(__file__).resolve().parents[1];z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip')
b=gpd.read_file(R/'data/processed/buildings_identified.geojson').set_index('stable_id',drop=False)
f=json.loads(z.read(next(n for n in z.namelist() if n.endswith('сервисы/school.geojson'))))['features']
for i,x in enumerate(f):x['properties']['stable_id']=f'school_{i:05d}'
s=gpd.GeoDataFrame.from_features(f,crs='OGC:CRS84').set_index('stable_id',drop=False);s['capacity']=pd.to_numeric(s['capacity']);s.to_file(R/'data/processed/schools_identified.geojson',driver='GeoJSON',index=False)
G=nx.read_graphml(R/'data/processed/walk_graph_exploratory.graphml');nodes=list(G.nodes);t=Transformer.from_crs('OGC:CRS84','EPSG:32636',always_xy=True);coords=np.array([t.transform(float(G.nodes[n]['lon']),float(G.nodes[n]['lat'])) for n in nodes]);tree=cKDTree(coords)
def snap(gdf):
 p=gdf.to_crs(32636).representative_point();return tree.query(np.array([[p.x,p.y] for p in p]))
bd,bi=snap(b);sd,si=snap(s);b['snap_distance_m']=bd;s['snap_distance_m']=sd
m=np.full((len(b),len(s)),np.inf)
for j,(d,k) in enumerate(zip(sd,si)):
 if d>100:continue
 lengths=nx.single_source_dijkstra_path_length(G,nodes[k],cutoff=1000,weight='weight')
 for i,(db,ki) in enumerate(zip(bd,bi)):
  if db<=100 and nodes[ki] in lengths:m[i,j]=db+d+lengths[nodes[ki]]
od=pd.DataFrame(m,index=b.index,columns=s.index);od.replace(np.inf,np.nan).to_csv(R/'outputs/indicators/school_od_exploratory.csv',index_label='building_id')
res=get_service_provision(buildings=b,services=s,distance_matrix=od,threshold=1000,buildings_demand_column='schoolchildren',services_capacity_column='capacity',seed=500)
bp=get_provision_buildings(b,res);sp=get_provision_services(s,res);links=get_provision_links(b,s,res)
for name,df in [('school_buildings_exploratory.geojson',bp),('school_services_exploratory.geojson',sp),('school_links_exploratory.geojson',links)]:
 if len(df):df.to_crs(4326).to_file(R/'data/processed'/name,driver='GeoJSON',index=False)
report={'demand':int(bp.demand.sum()),'within':int(bp.supplied_demands_within.sum()),'outside':int(bp.supplied_demands_without.sum()),'unallocated':int(bp.demand_left.sum()),'school_capacity_sum':int(s.capacity.sum()),'school_count':len(s),'school_snap_m':[round(float(x),2) for x in sd],'children_in_buildings_over_100m':int(b.loc[bd>100,'schoolchildren'].sum()),'school_nodes_over_100m':int((sd>100).sum()),'warning':'Тестовый порог 1000 м, привязка до 100 м; неполный граф и неизвестные нормативы, значения не доказывают фактическую обеспеченность.'}
assert report['within']+report['outside']+report['unallocated']==report['demand']
(R/'outputs/reports/school_provision_exploratory.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))
