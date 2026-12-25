"""15-minute pedestrian coverage of attractions with ObjectNat 2.1 / IduEdu 2.2."""
from pathlib import Path
import sys, json
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.python/win-deps'))
import geopandas as gpd, networkx as nx, pandas as pd, numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import Point, LineString
from iduedu import UrbanGraph
from objectnat import get_graph_coverage

SPEED=5000/60
report={}
for scenario in ('existing','project'):
 graphfile=ROOT/('data/processed/walk_graph_planar_sensitivity.graphml' if scenario=='existing' else 'data/scenarios/walk_graph_connected_sensitivity.graphml')
 g=nx.read_graphml(graphfile)
 node_rows=[{'id':str(n),'geometry':Point(float(a['x_m']),float(a['y_m']))} for n,a in g.nodes(data=True)]
 nodes=gpd.GeoDataFrame(node_rows,geometry='geometry',crs='EPSG:32636').set_index('id')
 edge_rows=[]
 for u,v,a in g.edges(data=True):
  length=float(a['weight'])
  if length>0:edge_rows.append({'u':str(u),'v':str(v),'length_meter':length,'time_min':length/SPEED,'geometry':LineString([nodes.loc[str(u)].geometry,nodes.loc[str(v)].geometry])})
 destinations=gpd.read_file(ROOT/'web/data/attractions_existing.geojson').to_crs(nodes.crs)
 destinations['scenario_status']='existing'
 if scenario=='project':
  prop=gpd.read_file(ROOT/'web/data/attractions_proposed.geojson').to_crs(nodes.crs);prop['scenario_status']='proposed';destinations=gpd.GeoDataFrame(pd.concat([destinations,prop],ignore_index=True),crs=nodes.crs)
 destinations=destinations.reset_index(drop=True)
 coords=np.array([(p.x,p.y) for p in nodes.geometry]); ids=np.array(nodes.index); ds,ix=cKDTree(coords).query(np.array([(p.x,p.y) for p in destinations.geometry]))
 keep=ds<=300;skipped=destinations.loc[~keep,'name'].tolist(); valid=destinations.loc[keep].copy();valid['graph_node_id']=pd.Series(index=valid.index,dtype='object')
 appended=[]
 for rowpos in np.flatnonzero(keep):
  feature=destinations.loc[rowpos]; node=str(ids[ix[rowpos]]); nodeid='attraction_'+str(rowpos); geom=feature.geometry; dist=float(ds[rowpos]);
  appended.append({'id':nodeid,'geometry':geom});valid.loc[rowpos,'graph_node_id']=nodeid
  edge_rows.append({'u':nodeid,'v':node,'length_meter':max(dist,.01),'time_min':max(dist,.01)/SPEED,'geometry':LineString([geom,nodes.loc[node].geometry])})
 nodes=gpd.GeoDataFrame(pd.concat([nodes.reset_index(),gpd.GeoDataFrame(appended,geometry='geometry',crs=nodes.crs)],ignore_index=True),geometry='geometry',crs=nodes.crs).set_index('id')
 edges=gpd.GeoDataFrame(edge_rows,geometry='geometry',crs=nodes.crs)
 ug=UrbanGraph(nodes,edges,is_multigraph=False,is_directed=False,graph_type='walk')
 print(scenario,'network',len(nodes),len(edges),'sources',len(valid),'skipped',skipped,flush=True)
 coverage=get_graph_coverage(ug,gdf_destinations=valid,weight_type='time_min',geometry_type='radius',weight_value_cutoff=15.0)
 valid.index.name=coverage.index.name
 coverage=coverage.join(valid[['name','city','scenario_status']],how='left')
 coverage['minutes']=15;coverage['scenario']=scenario
 outfile=ROOT/'web/data/analytics'/f'attraction_walk_coverage_{scenario}.geojson'
 coverage.to_crs(4326).to_file(outfile,driver='GeoJSON',index=False)
 report[scenario]={'sources_total':len(destinations),'attached':len(valid),'excluded_names':skipped,'coverage_features':len(coverage),'speed_kmh':5,'cutoff_minutes':15,'max_snap_m':300,'method':'ObjectNat get_graph_coverage radius; source approach in graph; nearest-source Voronoi; residual-radius geometry','graph':str(graphfile.relative_to(ROOT))}
 print(scenario,'finished',len(coverage),flush=True)
(ROOT/'outputs/reports/attraction_walk_coverage.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
