import json,zipfile,io,pathlib,geopandas as gpd
R=pathlib.Path(__file__).resolve().parents[1];z=zipfile.ZipFile(R/'Ладожское поселение-20261217T111905Z-1-001.zip')
b=gpd.read_file(io.BytesIO(z.read(next(n for n in z.namelist() if n.endswith('/boundary.geojson'))))).to_crs(32636).geometry.union_all();rows=[]
for n in z.namelist():
 if not n.endswith('.geojson'):continue
 try:
  d=gpd.read_file(io.BytesIO(z.read(n)))
  if d.crs is None:rows.append({'path':n,'error':'CRS отсутствует'});continue
  d=d.to_crs(32636);g=d.geometry;usable=g.notna() & ~g.is_empty & g.is_valid
  pts=g[usable].representative_point();rows.append({'path':n,'features':len(d),'valid_nonempty':int(usable.sum()),'representative_points_outside_boundary':int((~pts.covered_by(b)).sum()),'method':'Representative point; пересечение или полное нахождение объекта в границе не проверяется.'})
 except Exception as e:rows.append({'path':n,'error':str(e)})
(R/'outputs/reports/coverage_check.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2));print('layers',len(rows),'errors',sum('error' in r for r in rows));print('layers with outside representative points',sum(r.get('representative_points_outside_boundary',0)>0 for r in rows))
