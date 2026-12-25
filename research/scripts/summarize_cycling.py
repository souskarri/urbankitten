"""Summarize the supplied project cycling lines without changing source geometry."""
import json
from math import hypot
from pathlib import Path
from pyproj import Transformer

web_data = Path(__file__).resolve().parents[1] / 'web' / 'data'
data = json.loads((web_data / 'cycling_project.geojson').read_text(encoding='utf-8-sig'))
transformer = Transformer.from_crs('OGC:CRS84', 'EPSG:32636', always_xy=True)
length_m = 0.0
for feature in data['features']:
    geometry = feature['geometry']
    if geometry['type'] != 'LineString':
        raise ValueError(f"Unsupported cycling geometry: {geometry['type']}")
    points = [transformer.transform(*p[:2]) for p in geometry['coordinates']]
    length_m += sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))
summary = {
    'source': 'cycling (1).geojson',
    'scenario': 'project',
    'feature_count': len(data['features']),
    'records_length_m': round(length_m, 3),
    'measurement_crs': 'EPSG:32636',
    'method': 'sum of source LineString lengths; overlaps not removed',
}
(web_data / 'cycling_project_summary.json').write_text(
    json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(summary, ensure_ascii=True))
