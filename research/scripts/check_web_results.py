"""Checks relationships and indicator provenance needed by the interactive map."""
import collections,json,pathlib,zipfile
R=pathlib.Path(__file__).resolve().parents[1];D=R/'web/data'
def read(name):return json.loads((D/name).read_text())
b=read('all_buildings.geojson')['features'];ids={f['properties']['stable_id'] for f in b};assert len(ids)==len(b)==4911
services=read('social_services.geojson')['features']
for cat in ['school','kindergarten']:
 matches=[f for f in services if f['properties']['feature_uid'].startswith(f'сервисы_{cat}_')];service_ids={f"{cat}_{int(f['properties']['feature_uid'].rsplit('_',1)[1]):05d}" for f in matches}
 for scenario in ['existing','project']:
  links=read(f'{cat}_{scenario}_links.geojson')['features'];analysis=read(f'{cat}_{scenario}_analysis.geojson')['features'];flows=collections.Counter();
  for f in links:
   p=f['properties'];assert p['building_index'] in ids and p['service_index'] in service_ids and 0<=p['distance']<=1000;flows[p['building_index']]+=p['demand']
  expected={f['properties']['stable_id']:f['properties']['supplied_demands_within'] for f in analysis};assert set(expected)==ids
  assert all(expected[k]==v for k,v in flows.items()) and sum(expected.values())==sum(flows.values())
  print(cat,scenario,'учреждений',len(matches),'связей',len(links),'спрос по связям',sum(flows.values()))
z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip')
for source,exported in [('Ладожское поселение/roads.geojson','existing_roads.geojson'),('Ладожское поселение/сценарии/roads.geojson','scenario_roads.geojson')]:
 assert json.loads(z.read(source))['features']==read(exported)['features']
print('Геометрии и атрибуты существующих и проектных дорог совпадают с исходными слоями.')
a=read('summary.json')['metrics'];at=next(x for x in a if x['id']=='attractions');assert at['project']-at['existing']==at['absolute_change']
r=read('service_accessibility.json')['results'];den={x['total_model_population'] for x in r};assert len(den)==1
for x in r:assert 0<=x['model_population_in_range']<=x['total_model_population']
print('Сценарные показатели и знаменатель проверены.')
