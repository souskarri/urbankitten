import json,pathlib,zipfile,collections
R=pathlib.Path(__file__).resolve().parents[1];z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip')
def fs(n):return json.loads(z.read(n))['features']
out=[]
for category in ['kindergarten','school','hospital','polyclinic','dentist','extra_education','library','community_centre','sport_centre','pitch','stadium','museum']:
 paths={k:next((n for n in z.namelist() if n.endswith('/'+k+'/'+category+'.geojson')),None) for k in ['сервисы','сценарии']};base=len(fs(paths['сервисы'])) if paths['сервисы'] else None;new=len(fs(paths['сценарии'])) if paths['сценарии'] else None
 out.append({'id':'social_layer.'+category,'name':'Количество записей слоя '+category,'unit':'записей','existing':base,'project':None,'absolute_change':None,'relative_change':None,'scenario_layer_records':new,'source':paths,'method':'Подсчёт записей по исходным слоям; предлагаемые записи не суммируются без проверки дублей и статуса','reliability':'предварительная инвентаризация','limitations':'Отсутствие слоя не означает отсутствие объектов; корректность категории, дубли и работоспособность не проверены.'})
hotels=json.loads((R/'data/processed/существующие гостиницы.geojson').read_text())['features'];group=collections.defaultdict(list)
for f in hotels:group[f['properties']['settlement']].append(f['properties'])
for settlement,items in group.items():
 for field in ('beds','rooms'):
  vals=[p.get(field) for p in items];known=[v for v in vals if isinstance(v,(int,float))]
  out.append({'id':'lodging.'+settlement+'.'+field,'name':'Указанные '+('места' if field=='beds' else 'номера'),'unit':'мест' if field=='beds' else 'номеров','settlement':settlement,'existing':sum(known) if known else None,'project':None,'absolute_change':None,'relative_change':None,'known_records':len(known),'total_records':len(items),'source':'сервисы/существующие гостиницы.geojson','method':'Сумма непустых исходных значений','reliability':'смешанные источники и модельные значения','limitations':'Возможны дубли, закрытые объекты, модельные оценки, отсутствующие значения; не измерение фактически доступной вместимости.'})
(R/'outputs/indicators/territory_inventory.json').write_text(json.dumps(out,ensure_ascii=False,indent=2));print('indicators',len(out))
