"""Validate and assemble the static site without a JavaScript package manager."""
import json
import os
import pathlib
import shutil
import subprocess

R = pathlib.Path(__file__).resolve().parents[1]
web = R / 'web'
out = R / 'dist'
node = os.environ.get('KIMI_DESKTOP_RUNTIME_NODE') or shutil.which('node') or shutil.which('node.exe')
if not node:
    raise FileNotFoundError('Node.js не найден: проверка JavaScript невозможна')
subprocess.run([node, '--check', str(web / 'app.js')], check=True)
subprocess.run([node, '--check', str(web / 'analytics.js')], check=True)


def reject_constant(value):
    raise ValueError(f'Некорректное значение JSON: {value}')


def load_json(path):
    with path.open(encoding='utf-8') as stream:
        return json.load(stream, parse_constant=reject_constant)


data_files = [p for p in (web / 'data').rglob('*') if p.suffix in ('.json', '.geojson')]
for file in data_files:
    data = load_json(file)
    if file.suffix == '.geojson' and data.get('type') != 'FeatureCollection':
        raise ValueError(f'Ожидается FeatureCollection: {file}')

manifest = load_json(web / 'data/manifest.json')
required = ([x['file'] for x in manifest['layers']] + manifest['indicator_files'] + manifest.get('reports', []) +
            ['water.geojson', 'river.geojson', 'lake.geojson', 'summary.json', 'conditional_scenarios.json',
             'attraction_scenarios.json', 'lodging_scenarios.json'])
analytics_required = [
    'morphology.json', 'road_network.json', 'network_centrality_comparison.json', 'attractions.json',
    'tourist_routes.json', 'facility_location.json', 'social_accessibility.json',
    'development_potential.json', 'scenario_comparison.json',
    'buildings_morphology.geojson', 'blocks_morphology.geojson', 'tessellation.geojson',
    'network_betweenness.geojson', 'network_betweenness_project.geojson', 'network_node_centrality.geojson',
    'isochrones_walk_existing.geojson', 'isochrones_walk_project.geojson',
    'isochrones_car_existing.geojson', 'isochrones_car_project.geojson',
    'kde_attractions.geojson', 'attraction_clusters.geojson', 'attraction_voronoi.geojson',
    'tourist_routes.geojson', 'lodging_candidates.geojson',
    'buildings_social_accessibility.geojson', 'development_potential.geojson'
]
required += [f'analytics/{name}' for name in analytics_required]
missing = [f for f in required if not (web / 'data' / f).exists()]
if missing:
    raise FileNotFoundError(f'Отсутствуют файлы данных: {missing}')

routes = load_json(web / 'data/analytics/tourist_routes.geojson')['features']
route_ids = [f['properties']['id'] for f in routes]
if len(route_ids) != len(set(route_ids)):
    raise ValueError('Идентификаторы туристических маршрутов не уникальны')
for feature in routes:
    p = feature['properties']
    if p['mode'] == 'car' and p['object_count'] < 2:
        raise ValueError(f"Одноточечный автомобильный маршрут не допускается: {p['id']}")
    if p['total_time_min'] > p['duration_h'] * 60 + .2:
        raise ValueError(f"Маршрут превышает бюджет времени: {p['id']}")

scenarios = load_json(web / 'data/analytics/scenario_comparison.json')['scenarios']
expected = {'existing', 'roads_only', 'attractions_only', 'lodging_only', 'project'}
if {row['scenario'] for row in scenarios} != expected:
    raise ValueError('Сравнение должно содержать ровно пять заданных сценариев')

shutil.copytree(web, out, dirs_exist_ok=True)
print(f'Сайт собран в {out}. Проверено файлов данных: {len(data_files)}; ссылок: {len(required)}; маршрутов: {len(routes)}.')
