# -*- coding: utf-8 -*-
"""Печать схем производных GeoJSON для проверки веб-интеграции."""
import json
import pathlib
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
for path in sorted((ROOT / 'web/data/analytics').glob('*.geojson')):
    data = json.loads(path.read_text(encoding='utf-8'))
    features = data.get('features', [])
    properties = [f.get('properties') or {} for f in features]
    keys = sorted({key for p in properties for key in p})
    print('\n' + path.name, 'объектов', len(features), 'геометрии', dict(Counter(f.get('geometry', {}).get('type') for f in features)))
    print('поля:', keys)
    if properties:
        print('пример:', {key: properties[0].get(key) for key in keys[:25]})
