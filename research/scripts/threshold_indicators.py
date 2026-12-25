import json,pathlib
R=pathlib.Path(__file__).resolve().parents[1];r=json.loads((R/'outputs/reports/threshold_sensitivity.json').read_text());data=r['results'];out=[]
for base in [x for x in data if x['scenario']=='existing']:
 proj=next(x for x in data if x['scenario']=='conditional_project' and all(x[k]==base[k] for k in ['category','area','threshold_m']))
 for field,label,unit in [('within','Спрос, распределённый в пределах порога','человек'),('unallocated','Нераспределённый спрос','человек')]:
  a,b=base[field],proj[field];out.append({'id':f"osm.{base['category']}.{base['area']}.{base['threshold_m']}.{field}",'name':label,'unit':unit,'category':base['category'],'area':base['area'],'threshold_m':base['threshold_m'],'existing':a,'project':b,'absolute_change':b-a,'relative_change':(b-a)/a if a else None,'source':'outputs/reports/threshold_sensitivity.json','method':'ObjectNat, численность на основе модельного спроса, границы OSM; расчёт для всей территории с группировкой','reliability':'исследовательский расчёт','limitations':r['limitations']})
(R/'outputs/indicators/threshold_sensitivity.json').write_text(json.dumps(out,ensure_ascii=False,indent=2));print('indicators',len(out))
