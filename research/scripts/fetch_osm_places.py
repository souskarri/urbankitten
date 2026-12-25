import json,pathlib,time,urllib.request,urllib.parse,ssl,certifi
R=pathlib.Path(__file__).resolve().parents[1]
for slug,q in [('novaya_ladoga','Новая Ладога Волховский район Ленинградская область'),('staraya_ladoga','Старая Ладога Волховский район Ленинградская область'),('issad','Иссад Волховский район Ленинградская область')]:
 u='https://nominatim.openstreetmap.org/search?'+urllib.parse.urlencode({'q':q,'format':'jsonv2','polygon_geojson':1,'addressdetails':1,'limit':5});req=urllib.request.Request(u,headers={'User-Agent':'LadogaMasterplanResearch/1.0 (academic spatial analysis)'})
 with urllib.request.urlopen(req,timeout=45,context=ssl.create_default_context(cafile=certifi.where())) as response:data=json.load(response)
 (R/'data/external/osm'/f'{slug}_candidates.json').write_text(json.dumps(data,ensure_ascii=False,indent=2));print(slug,[(x.get('display_name'),x.get('osm_type'),x.get('osm_id'),x.get('type'),x.get('geojson',{}).get('type')) for x in data]);time.sleep(1.2)
