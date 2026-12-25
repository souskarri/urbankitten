# -*- coding: utf-8 -*-
"""Сравнение исходных дорожных слоёв без изменения архива."""
import pathlib
import sys
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import common as C

print('Дорожные файлы архива:')
for name in C.zip_names():
    if 'road' in name.lower():
        print(name)
for suffix in ('roads_highway.geojson', 'roads.geojson'):
    g = C.source_gdf(suffix).to_crs(C.METRIC_CRS)
    print('\n', suffix, 'объектов', len(g), 'длина, км', round(g.length.sum() / 1000, 2))
    print('поля', list(g.columns))
    print('геометрии', Counter(g.geom_type))
    for field in ('highway', 'foot', 'access', 'bridge', 'tunnel', 'layer'):
        if field in g:
            print(field, Counter(g[field].fillna('<пусто>')).most_common(20))
    print('пример свойств', g.drop(columns='geometry').iloc[0].to_dict())
