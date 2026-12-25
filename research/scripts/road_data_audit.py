import json,zipfile,tempfile,pathlib,collections
import geopandas as gpd,pandas as pd
R=pathlib.Path(__file__).resolve().parents[1];z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip');n=next(n for n in z.namelist() if n.endswith('roads_highway_new_1.gpkg'))
with tempfile.NamedTemporaryFile(suffix='.gpkg') as f:
 f.write(z.read(n));f.flush();d=gpd.read_file(f.name)
metric=d.to_crs(32636);d['computed_length_m']=metric.length
counts={}
for col in ['path','highway','foot','access','bicycle','bridge','tunnel','layer','route_before','route_after']:
 if col in d: counts[col]={str(k):int(v) for k,v in d[col].value_counts(dropna=False).items()}
subset=d[d.route_before.notna() & d.route_after.notna()];transitions=[]
for (a,b),group in subset.groupby(['route_before','route_after']):transitions.append({'route_before':int(a),'route_after':int(b),'features':len(group),'length_m':round(float(group.computed_length_m.sum()),2)})
report={'source':n,'layers':len(d),'crs':str(d.crs),'missing_route_labels':int((d.route_before.isna() | d.route_after.isna()).sum()),'counts':counts,'route_flag_transitions':transitions,'limitations':'Смысл флагов route_before и route_after, вид движения и правила их формирования документально не установлены; длина суммирует записи без дедупликации и не является длиной проверенного маршрута. Режим шести добавленных дорог не указан.'}
(R/'outputs/reports/road_data_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({'feature_count':len(d),'route_flags':transitions,'missing_flags':report['missing_route_labels'],'foot_tags':counts.get('foot'),'access_tags':counts.get('access')},ensure_ascii=False,indent=2))
