import json,pathlib,zipfile,collections
R=pathlib.Path(__file__).resolve().parents[1];z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip')
def read(s):return json.loads(z.read(next(n for n in z.namelist() if n.endswith(s))))['features']
existing=read('сервисы/существующие гостиницы.geojson');proposed=[]
for kind in ['hotel','hostel']:
 for f in read('сценарии/'+kind+'.geojson'):proposed.append({'category':kind,'capacity_attribute':f['properties'].get('capacity'),'capacity_unit':None,'source':'сценарии/'+kind+'.geojson'})
groups=collections.defaultdict(list)
for f in existing:groups[f['properties'].get('settlement','не указано')].append(f['properties'])
areas=[]
for name,rows in groups.items():
 beds=[r['beds'] for r in rows if isinstance(r.get('beds'),(float,int))];rooms=[r['rooms'] for r in rows if isinstance(r.get('rooms'),(float,int))]
 areas.append({'settlement':name,'records':len(rows),'beds_attribute_sum':sum(beds) if beds else None,'beds_nonmissing':len(beds),'rooms_attribute_sum':sum(rooms) if rooms else None,'rooms_nonmissing':len(rooms)})
report={'existing_records':len(existing),'beds_attribute_sum':sum(x['properties']['beds'] for x in existing if isinstance(x['properties'].get('beds'),(int,float))),'beds_nonmissing':sum(isinstance(x['properties'].get('beds'),(int,float)) for x in existing),'project_records':len(proposed),'project_capacity_attributes':proposed,'by_settlement_source_field':areas,'project_total_beds':None,'project_absolute_change_beds':None,'limitations':'Сумма существующих мест включает модельные оценки, возможные дубли и неработающий объект. Для проектных значений capacity единица не установлена, не складывается с beds. Фактическая загрузка, сезонность и длительность проживания отсутствуют; расчёт турпотока невозможен.'}
(R/'outputs/reports/lodging_scenarios.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))

indicators=[{'id':'lodging.existing_records','name':'Записи о существующих средствах размещения','unit':'объект','existing':report['existing_records'],'project':None,'absolute_change':None,'relative_change':None,'source':'сервисы/существующие гостиницы.geojson','method':'Подсчёт записей исходного слоя','reliability':'предварительные данные','limitations':report['limitations']},{'id':'lodging.beds','name':'Указанное число мест','unit':'место','existing':report['beds_attribute_sum'],'project':None,'absolute_change':None,'relative_change':None,'source':'сервисы/существующие гостиницы.geojson','method':'Сумма поля beds','reliability':'частично модельные оценки','limitations':report['limitations']},{'id':'lodging.proposed_records','name':'Предлагаемые гостиница и хостел','unit':'объект','existing':None,'project':report['project_records'],'absolute_change':None,'relative_change':None,'source':'сценарии/hotel.geojson и сценарии/hostel.geojson','method':'Подсчёт предлагаемых записей','reliability':'проектное предложение','limitations':report['limitations']} ]
(R/'outputs/indicators/lodging_scenarios.json').write_text(json.dumps(indicators,ensure_ascii=False,indent=2))
