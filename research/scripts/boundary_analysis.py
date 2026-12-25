import json,pathlib,collections
import geopandas as gpd
from shapely.geometry import shape,mapping
R=pathlib.Path(__file__).resolve().parents[1]
entries=[('novoladozhskoe','Новоладожское городское поселение','municipality'),('staroladozhskoe','Староладожское сельское поселение','municipality'),('issadskoe','Иссадское сельское поселение','municipality'),('novaya_ladoga','Новая Ладога','settlement'),('staraya_ladoga','Старая Ладога','settlement'),('issad','Иссад','settlement')]
bounds={}; features=[]
for slug,name,typ in entries:
 x=json.loads((R/'data/external/osm'/f'{slug}_candidates.json').read_text())[0];geom=shape(x['geojson']);assert geom.is_valid
 bounds[slug]=geom;features.append({'type':'Feature','properties':{'name':name,'boundary_kind':typ,'osm_type':x['osm_type'],'osm_id':x['osm_id'],'source':'OpenStreetMap via Nominatim, retrieved 2026-12-17','status':'предварительный контур, не официальная граница','licence':'ODbL 1.0'},'geometry':mapping(geom)})
(R/'data/processed/osm_boundaries_preliminary.geojson').write_text(json.dumps({'type':'FeatureCollection','features':features},ensure_ascii=False))
munis=entries[:3]; places=entries[3:]; summaries={}
for filename in ['buildings_identified.geojson','kindergartens_identified.geojson','schools_identified.geojson']:
 d=gpd.read_file(R/'data/processed'/filename);pt=d.geometry.representative_point();
 def assign(p,group):
  hits=[name for slug,name,_ in group if bounds[slug].covers(p)];return hits[0] if len(hits)==1 else ('не определено' if not hits else 'пересечение контуров')
 d['osm_municipality']=[assign(p,munis) for p in pt];d['osm_settlement']=[assign(p,places) for p in pt]
 out=d.groupby('osm_municipality',dropna=False).size().to_dict();v={'feature_count_by_municipality':out,'feature_count_by_settlement':d.groupby('osm_settlement',dropna=False).size().to_dict()}
 for col in ['population','schoolchildren','kindergarten_children','capacity']:
  if col in d.columns:
   d[col]=__import__('pandas').to_numeric(d[col],errors='coerce');v['sum_'+col+'_by_municipality']={k:float(x) for k,x in d.groupby('osm_municipality')[col].sum(min_count=1).items()}
 summaries[filename]=v;d.to_file(R/'data/processed'/('osm_area_'+filename),driver='GeoJSON',index=False)
(R/'outputs/reports/osm_boundary_analysis.json').write_text(json.dumps({'method':'Представительная точка объекта и покрытие полигонами OSM. Условные контуры не являются официальными границами; населённые пункты и муниципальные образования различаются. Границы за пределами трёх контуров не классифицируются.','sources':features and [f['properties'] for f in features],'summary':summaries},ensure_ascii=False,indent=2));print(json.dumps(summaries,ensure_ascii=False,indent=2))
