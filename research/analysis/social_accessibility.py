# -*- coding: utf-8 -*-
"""Расширение анализа социальной инфраструктуры.

Существующие результаты ObjectNat по школам и детским садам не изменяются.
Для остальных категорий рассчитывается СЕТЕВАЯ ДОСТУПНОСТЬ (не обеспеченность):
минимальное расстояние от здания до ближайшего объекта по пешему графу.
Зоны множественного дефицита — здания, для которых 3+ из 6 базовых категорий
недоступны в пределах 1000 м (включая отсутствие сетевого пути).
"""
from __future__ import annotations

import math
import pathlib
import sys
import time

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import common as C

CATEGORIES = {
    'school': ['school'],
    'kindergarten': ['kindergarten'],
    'polyclinic': ['polyclinic', 'hospital'],
    'library': ['library'],
    'museum': ['museum'],
    'sport': ['sport_centre', 'stadium', 'pitch'],
    'swimming_pool': ['swimming_pool'],
}
CORE = ['school', 'kindergarten', 'polyclinic', 'library', 'museum', 'sport']
THRESHOLD_M = 1000


def service_category(uid: str) -> str:
    raw = uid.replace('сервисы_', '').replace('сценарии_', '').rsplit('_', 1)[0]
    for cat, raws in CATEGORIES.items():
        if raw in raws:
            return cat
    return 'other'


def scenario_distances(scenario: str):
    G = C.build_graph(include_project_roads=(scenario == 'project'))
    ni = C.NetworkIndex(G, 'walk')
    b = C.buildings()
    bp = np.array([[p.x, p.y] for p in b.geometry.representative_point()])
    bd, bi, bok = ni.snap(bp, 300)
    services = C.social_services(scenario).copy()
    services['category'] = services.feature_uid.map(service_category)
    out = {}
    for cat in CATEGORIES:
        ss = services[services.category == cat]
        if not len(ss):
            continue
        out[cat] = {}
        sp = np.array([[p.x, p.y] for p in ss.geometry.representative_point()])
        sd, si, sok = ni.snap(sp, 300)
        min_d = {}
        for d_, i_, ok_ in zip(sd, si, sok):
            if not ok_:
                continue
            node = ni.nodes[i_]
            for n_, dist_ in nx.single_source_dijkstra_path_length(ni.G, node, weight='length_m').items():
                val = dist_ + d_
                if val < min_d.get(n_, math.inf):
                    min_d[n_] = val
        for j, (d_, i_, ok_) in enumerate(zip(bd, bi, bok)):
            if ok_:
                v = min_d.get(ni.nodes[i_], math.inf)
                if math.isfinite(v):
                    out[cat][b.iloc[j]['stable_id']] = v + d_
    return out, services


def category_summary(cat, base, proj, population):
    ids = sorted(set(base) | set(proj))
    both = [i for i in ids if i in base and i in proj]
    def stat(d, keys):
        vals = [d[k] for k in keys if k in d]
        pop = [population[k] for k in keys if k in d]
        return {
            'reachable_buildings': len(vals),
            'reachable_population': int(sum(pop)),
            'within_1000m_buildings': int(sum(v <= THRESHOLD_M for v in vals)),
            'within_1000m_population': int(sum(p for p, v in zip(pop, vals) if v <= THRESHOLD_M)),
            'mean_distance_m': round(float(np.mean(vals)), 1) if vals else None,
            'median_distance_m': round(float(np.median(vals)), 1) if vals else None,
        }
    deltas = [proj[k] - base[k] for k in both]
    return {
        'existing': stat(base, ids), 'project': stat(proj, ids),
        'paired_buildings': len(both),
        'paired_mean_delta_m': round(float(np.mean(deltas)), 2) if deltas else None,
        'newly_reachable_buildings': len(set(proj) - set(base)),
        'interpretation': 'доступность по сети; не нормативная обеспеченность и не вместимость',
    }


def main():
    t0 = time.time()
    b = C.buildings().reset_index(drop=True)
    population = dict(zip(b.stable_id, b.population.fillna(0)))
    settlement = dict(zip(b.stable_id, b.settlement))
    base, _ = scenario_distances('existing')
    proj, _ = scenario_distances('project')
    summary = {}
    for cat in CATEGORIES:
        item = category_summary(cat, base.get(cat, {}), proj.get(cat, {}), population)
        # Отсутствие слоя — не нулевая доступность. Например, существующих бассейнов
        # в исходных данных нет, поэтому базовые показатели и дельта не определены.
        for scenario, data in [('existing', base), ('project', proj)]:
            available = cat in data
            item[f'{scenario}_objects_available'] = available
            if not available:
                item[scenario] = {key: None for key in item[scenario]}
        if cat not in base or cat not in proj:
            item['paired_buildings'] = None
            item['paired_mean_delta_m'] = None
            item['newly_reachable_buildings'] = None
        summary[cat] = item

    rows = []
    for _, r in b.iterrows():
        sid = r.stable_id
        rec = {'stable_id': sid, 'settlement': r.settlement,
               'population': int(r.population) if pd.notna(r.population) else None}
        for scenario, data in [('existing', base), ('project', proj)]:
            deficit = 0
            known = 0
            for cat in CORE:
                dist = data.get(cat, {}).get(sid)
                rec[f'{cat}_{scenario}_m'] = round(dist, 1) if dist is not None else None
                if dist is None or dist > THRESHOLD_M:
                    deficit += 1
            rec[f'deficit_count_{scenario}'] = deficit
            rec[f'multi_deficit_{scenario}'] = deficit >= 3
        rec['geometry'] = r.geometry.representative_point()
        rows.append(rec)
    g = gpd.GeoDataFrame(rows, geometry='geometry', crs=C.METRIC_CRS)
    C.write_geojson(g, C.AN_DIR / 'buildings_social_accessibility.geojson',
                    source='архив/roads_highway.geojson + social_services.geojson + all_buildings.geojson',
                    scenario='existing+project',
                    method='NetworkX Dijkstra min distance + прямые подходы <=300 м; дефицит 3+ категорий >1000 м/недостижимо',
                    limitations='Доступность, не обеспеченность; недостижимость сети может отражать пробелы OSM.')
    deficit = {}
    for scenario in ('existing', 'project'):
        col = f'multi_deficit_{scenario}'
        by = g.groupby('settlement')[col].agg(['sum', 'size'])
        deficit[scenario] = {
            'buildings': int(g[col].sum()),
            'population': int(g.loc[g[col], 'population'].fillna(0).sum()),
            'by_settlement': {str(k): {'buildings': int(v['sum']), 'total': int(v['size'])}
                              for k, v in by.iterrows()},
        }
    out = {
        'categories': summary,
        'multi_deficit': deficit,
        'threshold_m': THRESHOLD_M,
        'core_categories': CORE,
        'objectnat_note': 'Исходные результаты ObjectNat для школ и детских садов сохранены без изменений.',
        'method': 'NetworkX Dijkstra; категории polyclinic включает hospital, sport включает sport_centre/stadium/pitch.',
        'limitations': ('Для поликлиник, библиотек, музеев, спорта и бассейнов нет подтверждённой '
                        'вместимости/спроса: показатели не являются обеспеченностью. '
                        'Пробелы OSM могут завышать недоступность.'),
    }
    C.write_json(out, C.IND_DIR / 'social_accessibility.json')
    print('готово за', round(time.time() - t0), 'с')
    print('дефицит:', deficit)


if __name__ == '__main__':
    main()
