import json,zipfile,io,pathlib
import geopandas as gpd
from shapely import STRtree,unary_union
R=pathlib.Path(__file__).resolve().parents[1];z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip')
def read(n):return gpd.read_file(io.BytesIO(z.read(next(x for x in z.namelist() if x.endswith(n))))).to_crs(32636)
a=read('Ладожское поселение/roads.geojson');b=read('сценарии/roads.geojson');geoms=list(a.geometry);tree=STRtree(geoms);details=[]
for i,l in enumerate(b.geometry):
 c=tree.query(l.buffer(1));u=unary_union([geoms[int(j)] for j in c]);overlap=l.intersection(u.buffer(1)).length if len(c) else 0;details.append({'id':i,'length_m':round(l.length,2),'within_1m_of_existing_m':round(overlap,2)})
r={'baseline_records':len(a),'existing_records_length_m':round(float(a.length.sum()),2),'project_new_records':len(b),'proposed_records_length_m':round(float(b.length.sum()),2),'project_total_m':None,'absolute_change_m':None,'relative_change':None,'proposal_details':details,'method':'Сумма длин исходных линий EPSG:32636, без устранения совпадающих или дублированных участков. Дополнительно измерено нахождение проектных линий в 1 м от существующих.','limitations':'Слои могут содержать общие или дублирующиеся участки. Без верификации совмещений нельзя складывать длины и трактовать их как прирост единой сети. Режимы движения и корректные время/скорости неизвестны.'}
(R/'outputs/reports/road_length_summary.json').write_text(json.dumps(r,ensure_ascii=False,indent=2));print(json.dumps(r,ensure_ascii=False,indent=2))
