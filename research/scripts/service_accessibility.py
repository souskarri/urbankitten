"""Sensitivity analysis only; works from provided archive, without administrative or external data."""
import json,pathlib,zipfile,math
import geopandas as gpd,networkx as nx,numpy as np
from scipy.spatial import cKDTree
R=pathlib.Path(__file__).resolve().parents[1];z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip')
def graph(path):
 src=nx.read_graphml(R/path);g=nx.Graph();d={n:(float(p['x_m']),float(p['y_m'])) for n,p in src.nodes(data=True)}
 for u,v,p in src.edges(data=True):g.add_edge(d[u],d[v],weight=float(p['weight']))
 return g
A=graph('data/processed/walk_graph_planar_sensitivity.graphml');B=graph('data/scenarios/walk_graph_connected_sensitivity.graphml');nodes=list(A.nodes);tree=cKDTree(nodes)
def source(sub,cat):
 name=next((x for x in z.namelist() if x.endswith(f'/{sub}/{cat}.geojson')),None)
 if not name:return None
 d=json.loads(z.read(name));out=[]
 for i,f in enumerate(d['features']):
  f['properties']['feature_uid']=f'{sub}_{cat}_{i:04d}';f['properties']['scenario_status']='existing' if sub=='сервисы' else 'proposed';out.append(f)
 return gpd.GeoDataFrame.from_features(out,crs='OGC:CRS84') if out else gpd.GeoDataFrame(geometry=[],crs='OGC:CRS84')
def attach(gdf):
 p=gdf.to_crs(32636).representative_point();return tree.query(np.column_stack((p.x,p.y)))
b=gpd.read_file(R/'data/processed/buildings_identified.geojson');bd,bi=attach(b);population=np.asarray(b.population.fillna(0),dtype=float); categories=['kindergarten','school','hospital','polyclinic','emergency','dentist','extra_education','library','community_centre','sport_centre','stadium','pitch','playground','museum','swimming_pool'];results=[];layers=[]
for cat in categories:
 baseline=source('сервисы',cat); proposed=source('сценарии',cat)
 if baseline is None and proposed is None:continue
 for df in [baseline,proposed]:
  if df is not None:
   for _,row in df.iterrows():
    p=row.drop(labels=['geometry']).to_dict();layers.append({'type':'Feature','properties':p,'geometry':row.geometry.__geo_interface__})
 cases=([('existing',A,[baseline]),('conditional_project',B,[baseline,proposed])] if baseline is not None else [('project_proposed_only',B,[proposed])])
 for scenario,g,frames in cases:
  distances={};attached=0;skipped=0
  for frame in frames:
   if frame is None or len(frame)==0:continue
   sd,si=attach(frame)
   for d,k in zip(sd,si):
    if d>100 or nodes[k] not in g:skipped+=1;continue
    attached+=1;n=nodes[k];distances[n]=min(distances.get(n,math.inf),float(d))
  hub=('virtual',cat,scenario);g.add_node(hub)
  for n,d in distances.items():g.add_edge(hub,n,weight=d)
  lengths=nx.single_source_dijkstra_path_length(g,hub,cutoff=1000,weight='weight');g.remove_node(hub)
  mindist=np.array([lengths.get(nodes[k],math.inf)+d if d<=100 else math.inf for d,k in zip(bd,bi)])
  for threshold in (500,1000):
   covered=mindist<=threshold;results.append({'category':cat,'scenario':scenario,'threshold_m':threshold,'existing_layer_records':len(baseline) if baseline is not None else None,'project_layer_records':len(proposed) if proposed is not None else None,'attached_destinations':attached,'unattached_destinations':skipped,'residential_buildings_with_population_in_range':int(((population>0)&covered).sum()),'model_population_in_range':int(population[covered].sum()),'total_model_population':int(population.sum())})
(R/'outputs/reports/service_accessibility.json').write_text(json.dumps({'method':'Групповая сетевая доступность до ближайшей точки категории; существующие и условно проектные дороги, пороги 500 и 1000 м, привязка объектов до 100 м; прямой подход учтён. Существующий и проектный слой услуг объединяются без проверки дублей. Если существующий слой отсутствует, рассчитана доступность только до проектных точек; сравнение не выполнено. Пустое значение project_layer_records означает отсутствие слоя, не ноль.','limitations':'Всё население здания взято только как технический вес, не оценка потребителей услуги. Нет учёта вместимости, возраста, фактического посещения и норматива. Исключения из сети, неподтверждённые переходы и проходимость и геометрические приближения влияют на результат. Нет изменений расположения зданий. Проектные дороги и объекты условные.','results':results},ensure_ascii=False,indent=2))
(R/'data/processed/social_service_layers.geojson').write_text(json.dumps({'type':'FeatureCollection','features':layers},ensure_ascii=False))
print('categories',len(categories),'records',len(results),'total pop',int(population.sum()));
for x in results:
 if x['threshold_m']==1000 and x['scenario']=='existing':print(x['category'],x['existing_layer_records'],x['model_population_in_range'])
