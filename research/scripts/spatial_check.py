import json,zipfile,io,pathlib,geopandas as gpd
R=pathlib.Path(__file__).resolve().parents[1]; z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip'); out=[]
for n in z.namelist():
 if not n.endswith('.geojson'): continue
 try:
  g=gpd.read_file(io.BytesIO(z.read(n))); out.append(dict(path=n,count=len(g),crs=str(g.crs),invalid=int((~g.geometry.is_valid).sum()),empty=int(g.geometry.is_empty.sum()),missing_geometry=int(g.geometry.isna().sum()),bounds=[float(x) for x in g.total_bounds] if len(g) else None))
 except Exception as e: out.append(dict(path=n,error=str(e)))
(R/'outputs/reports/spatial_check.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
print('layers',len(out),'errors',sum('error' in x for x in out),'invalid geometries',sum(x.get('invalid',0) for x in out)); print('affected',[(x['path'],x.get('invalid'),x.get('error')) for x in out if x.get('invalid') or 'error' in x])
