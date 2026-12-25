# -*- coding: utf-8 -*-
"""Общие функции аналитического пайплайна цифрового мастер-плана Ладожских поселений.

Единая точка загрузки данных, систем координат и геокодирования по поселениям.
Правила проекта (AGENTS.md):
  - измерения выполняются в метрической CRS EPSG:32636 (UTM 36N);
  - GeoJSON для веба — OGC:CRS84;
  - производные результаты хранятся отдельно, с указанием источника и сценария;
  - допущения маркируются, отсутствующие данные не заменяются нулями.
"""
from __future__ import annotations

import json
import math
import pathlib
import zipfile

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely import STRtree
from shapely.geometry import LineString, MultiLineString, MultiPoint, MultiPolygon, Point, shape
from shapely.ops import nearest_points, unary_union

ROOT = pathlib.Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / 'Ладожское поселение-20261217T111905Z-1-001.zip'
WEB = ROOT / 'web'
WEB_DATA = WEB / 'data'
OUT_IND = ROOT / 'outputs' / 'indicators'
OUT_REP = ROOT / 'outputs' / 'reports'
AN_DIR = WEB_DATA / 'analytics'      # геоданные для сайта
AN_DIR.mkdir(parents=True, exist_ok=True)
IND_DIR = OUT_IND / 'analytics'      # машиночитаемые показатели
IND_DIR.mkdir(parents=True, exist_ok=True)

METRIC_CRS = 'EPSG:32636'
WEB_CRS = 'OGC:CRS84'
SEED = 42

_ZIP_CACHE: dict[str, bytes] = {}
_ZIP_HANDLE: zipfile.ZipFile | None = None


def zip_names() -> list[str]:
    global _ZIP_HANDLE
    if _ZIP_HANDLE is None:
        _ZIP_HANDLE = zipfile.ZipFile(ARCHIVE)
    return _ZIP_HANDLE.namelist()


def source_json(suffix: str) -> dict:
    """Загрузить GeoJSON/JSON из исходного архива по суффиксу пути."""
    global _ZIP_HANDLE
    if _ZIP_HANDLE is None:
        _ZIP_HANDLE = zipfile.ZipFile(ARCHIVE)
    name = next(n for n in _ZIP_HANDLE.namelist() if n.endswith(suffix))
    return json.loads(_ZIP_HANDLE.read(name))


def source_gdf(suffix: str, crs: str = WEB_CRS) -> gpd.GeoDataFrame:
    d = source_json(suffix)
    return gpd.GeoDataFrame.from_features(d['features'], crs=crs)


def web_json(name: str) -> dict:
    with open(WEB_DATA / name, encoding='utf-8') as f:
        return json.load(f)


def web_gdf(name: str, crs: str = WEB_CRS) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame.from_features(web_json(name)['features'], crs=crs)


def write_geojson(gdf: gpd.GeoDataFrame, path: pathlib.Path, source: str, scenario: str,
                  method: str = '', limitations: str = '') -> None:
    """Сохранить GeoDataFrame в CRS84 с метаданными источника и сценария."""
    g = gdf.to_crs(WEB_CRS)
    fc = json.loads(g.to_json())
    fc['metadata'] = {'source': source, 'scenario': scenario, 'method': method,
                      'limitations': limitations, 'crs': 'OGC:CRS84'}
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(fc, f, ensure_ascii=False)


def write_json(data, path: pathlib.Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1, allow_nan=False, default=float)


# ---------------------------------------------------------------- границы и геокодирование

_MUNI = None


def municipalities() -> gpd.GeoDataFrame:
    """OSM-контуры трёх муниципальных поселений (картографические приближения, не ЕГРН)."""
    global _MUNI
    if _MUNI is None:
        gdf = gpd.read_file(ROOT / 'data/processed/osm_boundaries_preliminary.geojson')
        _MUNI = gdf[gdf['boundary_kind'] == 'municipality'].to_crs(METRIC_CRS).copy()
    return _MUNI


def settlements() -> gpd.GeoDataFrame:
    gdf = gpd.read_file(ROOT / 'data/processed/osm_boundaries_preliminary.geojson')
    return gdf[gdf['boundary_kind'] == 'settlement'].to_crs(METRIC_CRS).copy()


SETTLEMENT_SHORT = {
    'Новоладожское городское поселение': 'novaya',
    'Староладожское сельское поселение': 'staraya',
    'Иссадское сельское поселение': 'issad',
}


def assign_settlement(gdf: gpd.GeoDataFrame, point_geom: bool | None = None) -> pd.Series:
    """Код поселения по муниципальному контуру OSM; вне контуров — None (не 'unknown')."""
    muni = municipalities()
    g = gdf.to_crs(METRIC_CRS)
    geom = g.geometry if point_geom is None else g.geometry.representative_point()
    code = pd.Series([None] * len(g), index=gdf.index, dtype=object)
    for _, row in muni.iterrows():
        short = SETTLEMENT_SHORT.get(row['name'])
        mask = geom.within(row.geometry)
        code.loc[mask] = short
    return code


# ---------------------------------------------------------------- здания

_BUILDINGS = None


def buildings() -> gpd.GeoDataFrame:
    """Слой зданий с модельным населением и спросом (производный от building_with_children)."""
    global _BUILDINGS
    if _BUILDINGS is None:
        b = web_gdf('all_buildings.geojson').to_crs(METRIC_CRS)
        b['settlement'] = assign_settlement(b)
        _BUILDINGS = b
    return _BUILDINGS


# ---------------------------------------------------------------- графы

def _node_key(x: float, y: float, level: str) -> tuple:
    return (round(x, 7), round(y, 7), level)


WALK_EXCLUDE = {'trunk', 'trunk_link', 'motorway', 'motorway_link', 'rest_area', 'bus_stop'}
CAR_EXCLUDE = {'footway', 'path', 'steps', 'pedestrian', 'cycleway'}

# модельные скорости, км/ч (допущение, маркируется везде)
MODEL_SPEEDS_KMH = {
    'footway': 5.0, 'path': 5.0, 'steps': 3.0, 'pedestrian': 5.0,
    'living_street': 20.0, 'residential': 30.0, 'unclassified': 30.0, 'road': 30.0,
    'tertiary': 50.0, 'tertiary_link': 50.0, 'secondary': 60.0, 'secondary_link': 60.0,
    'primary': 60.0, 'primary_link': 60.0, 'trunk': 70.0, 'trunk_link': 60.0,
    'service': 20.0, 'track': 15.0,
}
WALK_SPEED_KMH = 5.0


def build_graph(include_project_roads: bool = False, include_cycling: bool = False) -> 'nx.Graph':
    """Построить планарный граф дорожной сети из OSM-слоя roads_highway.geojson.

    Линии разрезаются в общих точках только внутри одного уровня layer/bridge/tunnel.
    Мосты и тоннели сопрягаются с наземной сетью лишь при точном совпадении вершин,
    поэтому визуальное пересечение разноуровневых дорог связью не считается.
    Проектные дороги подключаются через концевые точки к ближайшим узлам сети
    (порог 100 м). Рёбра наследуют атрибуты highway/foot/access/maxspeed.
    """
    import networkx as nx
    roads = source_gdf('roads_highway.geojson').to_crs(METRIC_CRS)

    def _clean(v):
        return None if pd.isna(v) else v

    entries = []
    levels = {}
    for _, row in roads.iterrows():
        h = _clean(row.get('highway')) or 'unknown'
        foot, access = _clean(row.get('foot')), _clean(row.get('access'))
        bridge, tunnel = _clean(row.get('bridge')), _clean(row.get('tunnel'))
        layer_v = _clean(row.get('layer'))
        level = '0' if layer_v is None else str(layer_v)
        if bridge or tunnel:
            level = ('b' if bridge else 't') + level
        speed = MODEL_SPEEDS_KMH.get(h, 30.0)
        ms = _clean(row.get('maxspeed'))
        if ms:
            try:
                speed = min(speed, float(str(ms).split()[0]))
            except ValueError:
                pass
        attrs = {
            'highway': h,
            'walk': h not in WALK_EXCLUDE and foot not in ('no', 'private') and access not in ('no', 'private'),
            'car': h not in CAR_EXCLUDE and access not in ('no', 'private'),
            'speed_kmh': speed,
            'level': level,
            'source': 'existing',
        }
        geom = row.geometry
        lines = geom.geoms if geom.geom_type == 'MultiLineString' else [geom]
        for line in lines:
            entry = {'geometry': line, 'level': level, 'bridge': bool(bridge or tunnel), **attrs}
            entries.append(entry)
            levels.setdefault(level, []).append(entry)

    G = nx.Graph()
    # unary_union выполняет разбиение одноуровневых пересечений в узлах, включая
    # случаи, когда вершина есть только на одной из двух исходных OSM-линий.
    for level, group in levels.items():
        geometries = [entry['geometry'] for entry in group]
        tree = STRtree(geometries)
        noded = unary_union(geometries)
        parts = list(noded.geoms) if hasattr(noded, 'geoms') else [noded]
        for part in parts:
            if part.is_empty or part.geom_type != 'LineString':
                continue
            probe = part.interpolate(0.5, normalized=True)
            candidates = tree.query(probe, predicate='covers')
            if not len(candidates):
                candidates = tree.query(probe, predicate='intersects')
            if not len(candidates):
                # После unary_union средняя точка может отклоняться от исходной линии
                # на доли нанометра из-за округления координат с плавающей точкой.
                candidates, distances = tree.query_nearest(
                    probe, max_distance=1e-6, return_distance=True)
            if not len(candidates):
                nearest, distances = tree.query_nearest(probe, return_distance=True)
                raise RuntimeError(
                    f'Не удалось восстановить атрибуты сегмента уровня {level}: '
                    f'длина={part.length:.6f}, точка={probe.wkt}, '
                    f'ближайшая исходная линия={nearest.tolist()}, расстояния={distances.tolist()}'
                )
            attrs = group[int(candidates[0])]
            coords = list(part.coords)
            for a, b in zip(coords, coords[1:]):
                if a[:2] == b[:2]:
                    continue
                u, v = _node_key(a[0], a[1], level), _node_key(b[0], b[1], level)
                d = math.dist((u[0], u[1]), (v[0], v[1]))
                if d <= 0 or G.has_edge(u, v):
                    continue
                G.add_edge(u, v, length_m=d, highway=attrs['highway'], walk=attrs['walk'],
                           car=attrs['car'], speed_kmh=attrs['speed_kmh'], level=level,
                           source='existing')

    # Сопряжение выполняем после загрузки всех уровней: иначе результат зависел бы
    # от порядка объектов в GeoJSON и наземная вершина могла ещё не существовать.
    for entry in entries:
        if not entry['bridge']:
            continue
        for c in entry['geometry'].coords:
            gnd = _node_key(c[0], c[1], '0')
            top = _node_key(c[0], c[1], entry['level'])
            if gnd != top and gnd in G and top in G and not G.has_edge(gnd, top):
                G.add_edge(gnd, top, length_m=0.0, highway='junction',
                           walk=True, car=True, speed_kmh=entry['speed_kmh'], level='mixed',
                           source='junction')
    stitch_gaps(G)
    if include_project_roads:
        add_project_roads(G)
    if include_cycling:
        add_project_cycling(G)
    return G


def stitch_gaps(G: 'nx.Graph', tolerance_m: float = 2.0) -> int:
    """Сшить микроразрывы OSM: пары узлов ОДНОГО уровня в пределах tolerance.
    Дороги на разных уровнях (layer/bridge/tunnel) не соединяются. Возвращает число сшивок."""
    from scipy.spatial import cKDTree
    added = 0
    levels = {}
    for n in G.nodes:
        levels.setdefault(n[2], []).append(n)
    for lvl, nodes in levels.items():
        if lvl in ('mixed',) or str(lvl).startswith(('b', 't')):
            continue
        arr = np.array([(n[0], n[1]) for n in nodes])
        tree = cKDTree(arr)
        pairs = tree.query_pairs(tolerance_m)
        for i, j in pairs:
            a, b = nodes[i], nodes[j]
            if a == b or G.has_edge(a, b):
                continue
            d = math.dist((a[0], a[1]), (b[0], b[1]))
            if d <= 0.01:
                continue
            G.add_edge(a, b, length_m=d, highway='stitch', walk=True, car=True,
                       speed_kmh=20.0, level=lvl, source='stitch')
            added += 1
    return added


def add_project_roads(G: 'nx.Graph') -> list[dict]:
    """Добавить 6 проектных линий в граф, вернуть отчёт о подключении."""
    pr = web_gdf('scenario_roads.geojson').to_crs(METRIC_CRS)
    report = []
    for i, row in pr.iterrows():
        geom = row.geometry
        lines = geom.geoms if geom.geom_type == 'MultiLineString' else [geom]
        added_len = 0.0
        endpoints = []
        for line in lines:
            coords = [line.coords[0], line.coords[-1]]
            for c in coords:
                p = Point(c)
                # ближайший узел сети в радиусе 100 м
                best, bestd = None, math.inf
                for n in G.nodes:
                    d = math.dist((n[0], n[1]), (p.x, p.y))
                    if d < bestd:
                        best, bestd = n, d
                endpoints.append((p, best, bestd))
            prev = None
            for a, b in zip(line.coords, line.coords[1:]):
                u = _node_key(a[0], a[1], '0')
                v = _node_key(b[0], b[1], '0')
                d = math.dist((u[0], u[1]), (v[0], v[1]))
                if d <= 0:
                    continue
                added_len += d
                if not G.has_edge(u, v):
                    G.add_edge(u, v, length_m=d, highway='project', walk=True, car=True,
                               speed_kmh=20.0, level='0', source='project')
                prev = v
        # соединяем концевые точки с ближайшими узлами сети (коннекторы)
        connectors = 0
        for p, n, d in endpoints:
            if n is not None and d <= 100 and not G.has_edge(_node_key(p.x, p.y, '0'), n):
                G.add_edge(_node_key(p.x, p.y, '0'), n, length_m=d, highway='connector',
                           walk=True, car=True, speed_kmh=20.0, level='0', source='connector')
                connectors += 1
        report.append({'road_index': int(i), 'length_m': round(added_len, 1),
                       'connectors': connectors,
                       'endpoint_snap_m': [round(d, 1) for _, _, d in endpoints]})
    return report


def add_project_cycling(G: 'nx.Graph', endpoint_tolerance_m: float = 2.0) -> dict:
    """Включить велодорожки в пешую сеть, не добавляя автомобильный проезд.

    Наземные пешеходные рёбра и велолинии разрезаются в пересечениях.
    Концы велолиний на расстоянии до 2 м от пешей сети соединяются с ней;
    соединение на пересечениях является допущением об одном уровне.
    """
    cycle = list(web_gdf('cycling_project.geojson').to_crs(METRIC_CRS).geometry)
    selected = [(u, v, dict(a)) for u, v, a in G.edges(data=True)
                if a.get('walk') and a.get('level') == '0' and u != v]
    roads = [LineString([u[:2], v[:2]]) for u, v, _ in selected]
    road_tree = STRtree(roads)
    connectors = []
    for line in cycle:
        for coord in (line.coords[0], line.coords[-1]):
            pt = Point(coord)
            ids, distances = road_tree.query_nearest(pt, max_distance=endpoint_tolerance_m,
                                                      return_distance=True)
            if len(ids) and 1e-5 < distances[0] <= endpoint_tolerance_m:
                closest = nearest_points(pt, roads[int(ids[0])])[1]
                connectors.append(LineString([pt, closest]))
    cycle_sources = cycle + connectors
    cycle_tree = STRtree(cycle_sources)
    noded = unary_union(roads + cycle_sources)
    parts = list(noded.geoms) if hasattr(noded, 'geoms') else [noded]
    # Сохраняем исходные автомобильные рёбра целыми: нодирование относится
    # только к пешеходной сети и не должно менять автомобильные маршруты.
    for u, v, attrs in selected:
        if attrs.get('car'):
            G[u][v]['walk'] = False
        else:
            G.remove_edge(u, v)
    inserted = 0
    for part in parts:
        if part.is_empty or part.geom_type != 'LineString':
            continue
        for a, b in zip(part.coords, list(part.coords)[1:]):
            u, v = _node_key(a[0], a[1], '0'), _node_key(b[0], b[1], '0')
            length = math.dist(u[:2], v[:2])
            if length <= 1e-6:
                continue
            probe = LineString([a, b]).interpolate(0.5, normalized=True)
            road_ids = road_tree.query(probe, predicate='intersects')
            if not len(road_ids):
                road_ids = road_tree.query_nearest(probe, max_distance=1e-5)
            cycle_ids = cycle_tree.query(probe, predicate='intersects')
            if not len(cycle_ids):
                cycle_ids = cycle_tree.query_nearest(probe, max_distance=1e-5)
            if len(road_ids):
                attrs = dict(selected[int(road_ids[0])][2])
                attrs['length_m'] = length
                attrs['car'] = False
                if len(cycle_ids):
                    attrs['cycle_project'] = True
            elif len(cycle_ids):
                attrs = {'length_m': length, 'highway': 'cycleway', 'walk': True,
                         'car': False, 'speed_kmh': 5.0, 'level': '0',
                         'source': 'cycling_project', 'cycle_project': True}
            else:
                raise RuntimeError(f'Не определён источник сегмента: {probe.wkt}')
            if G.has_edge(u, v):
                existing = G[u][v]
                existing['walk'] = True
                if len(cycle_ids):
                    existing['cycle_project'] = True
            else:
                G.add_edge(u, v, **attrs)
            inserted += 1
    return {'source_lines': len(cycle), 'short_connectors': len(connectors),
            'connector_threshold_m': endpoint_tolerance_m, 'noded_segments': inserted}


class NetworkIndex:
    """Индекс для привязки точек к графу и расчёта сетевых расстояний."""

    def __init__(self, G: 'nx.Graph', mode: str = 'walk'):
        import networkx as nx
        if mode == 'walk':
            self.G = nx.Graph([(u, v, d) for u, v, d in G.edges(data=True) if d.get('walk')])
        elif mode == 'car':
            self.G = nx.Graph([(u, v, d) for u, v, d in G.edges(data=True) if d.get('car')])
        else:
            self.G = G
        self.mode = mode
        self.nodes = list(self.G.nodes)
        self.xy = np.array([(n[0], n[1]) for n in self.nodes], dtype=float)
        self.tree = cKDTree(self.xy)
        self._largest = None

    def snap(self, points: np.ndarray, max_dist: float = 300.0):
        """Привязка массива координат [[x,y]...] (метры) к узлам графа."""
        dist, idx = self.tree.query(points)
        ok = dist <= max_dist
        return dist, idx, ok

    def subgraph(self):
        """Крупнейшая связная компонента."""
        import networkx as nx
        if self._largest is None:
            comps = nx.connected_components(self.G)
            self._largest = max(comps, key=len)
        return self.G.subgraph(self._largest).copy()

    def distances_from(self, node, cutoff: float | None = None, weight: str = 'length_m'):
        import networkx as nx
        return nx.single_source_dijkstra_path_length(self.G, node, cutoff=cutoff, weight=weight)


# ---------------------------------------------------------------- слои проекта

def attractions(scenario: str = 'existing') -> gpd.GeoDataFrame:
    """Точки притяжения: existing | project (40 точек) | proposed (10 новых)."""
    base = web_gdf('attractions_existing.geojson')
    base['scenario_status'] = 'existing'
    if scenario == 'existing':
        gdf = base
    else:
        prop = web_gdf('attractions_proposed.geojson')
        prop['scenario_status'] = 'proposed'
        gdf = pd.concat([base, prop], ignore_index=True)
        gdf = gpd.GeoDataFrame(gdf, geometry='geometry', crs=WEB_CRS)
    g = gdf.to_crs(METRIC_CRS)
    g['settlement'] = assign_settlement(g)
    return g


def social_services(scenario: str = 'existing') -> gpd.GeoDataFrame:
    gdf = web_gdf('social_services.geojson')
    if scenario == 'existing':
        gdf = gdf[gdf.scenario_status == 'existing']
    return gdf.to_crs(METRIC_CRS)


def lodging(scenario: str = 'existing') -> gpd.GeoDataFrame:
    frames = [web_gdf('lodging_existing.geojson')]
    frames[0]['scenario_status'] = 'existing'
    if scenario == 'project':
        for f in ('lodging_proposed_hotels.geojson', 'lodging_proposed_hostels.geojson'):
            g = web_gdf(f)
            g['scenario_status'] = 'proposed'
            g['settlement'] = None
            frames.append(g)
    gdf = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=WEB_CRS)
    g = gdf.to_crs(METRIC_CRS)
    if 'settlement' not in g.columns:
        g['settlement'] = None
    prop_mask = g['scenario_status'] == 'proposed'
    g.loc[prop_mask, 'settlement'] = assign_settlement(g[prop_mask])
    return g


def key_objects() -> gpd.GeoDataFrame:
    """Ключевые объекты для расчёта маршрутов и изохрон."""
    a = attractions('project')
    keep = ['Староладожская крепость', 'Церковь Климента', 'Церковь Троицы Живоначальной',
            'Юрьев монастырь', 'Музей «Старая Ладога»']
    a = a[a['name'].isin(keep)].copy()
    a['kind'] = 'attraction'
    s = social_services('existing')
    sch = s[s.feature_uid.str.startswith('сервисы_school')].copy()
    sch['kind'] = 'school'
    sch = sch.rename(columns={'service_name': 'name'})
    hosp = s[s.feature_uid.str.startswith('сервисы_hospital')].copy()
    hosp['kind'] = 'hospital'
    hosp = hosp.rename(columns={'service_name': 'name'})
    out = pd.concat([a[['name', 'kind', 'geometry', 'settlement']],
                     sch[['name', 'kind', 'geometry']],
                     hosp[['name', 'kind', 'geometry']]],
                    ignore_index=True)
    g = gpd.GeoDataFrame(out, geometry='geometry', crs=METRIC_CRS)
    g['settlement'] = g['settlement'].fillna(assign_settlement(g))
    return g


if __name__ == '__main__':
    b = buildings()
    print('buildings:', len(b), 'with settlement:', b.settlement.notna().sum())
    print(b.groupby('settlement').population.sum())
