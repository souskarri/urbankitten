# -*- coding: utf-8 -*-
"""Единое сравнение аналитических сценариев развития.

Сценарии не заменяют авторский проект, а изолируют эффекты мероприятий:
existing, roads_only, attractions_only, lodging_only, project.
Все сетевые показатели считаются одним алгоритмом на одних исходных данных;
средние расстояния — по фиксированному набору зданий, достижимых во всех сценариях.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys
import time

import geopandas as gpd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import common as C
import tourist_routes as TR

SCENARIOS = {
    'existing': {'roads': False, 'attractions': False, 'lodging': False, 'social': False},
    'roads_only': {'roads': True, 'attractions': False, 'lodging': False, 'social': False},
    'attractions_only': {'roads': False, 'attractions': True, 'lodging': False, 'social': False},
    'lodging_only': {'roads': False, 'attractions': False, 'lodging': True, 'social': False},
    'project': {'roads': True, 'attractions': True, 'lodging': True, 'social': True},
}
CORE_RE = r'(сервисы|сценарии)_(school|kindergarten|polyclinic|hospital|library|museum|sport_centre|stadium|pitch)'


def min_distances(G, origins: gpd.GeoDataFrame, targets: gpd.GeoDataFrame):
    """Словарь origin stable_id/index -> минимальное сетевое расстояние до targets."""
    ni = C.NetworkIndex(G, 'walk')
    op = np.array([[p.x, p.y] for p in origins.geometry.representative_point()])
    od, oi, ook = ni.snap(op, 300)
    tp = np.array([[p.x, p.y] for p in targets.geometry.representative_point()])
    td, ti, tok = ni.snap(tp, 300)
    min_d = {}
    for d_, i_, ok_ in zip(td, ti, tok):
        if not ok_:
            continue
        for n_, dist_ in nx.single_source_dijkstra_path_length(ni.G, ni.nodes[i_], weight='length_m').items():
            v = dist_ + d_
            if v < min_d.get(n_, math.inf):
                min_d[n_] = v
    out = {}
    for j, (d_, i_, ok_) in enumerate(zip(od, oi, ook)):
        if ok_:
            v = min_d.get(ni.nodes[i_], math.inf)
            if math.isfinite(v):
                out[j] = v + d_
    return out


def route_metrics(G, att):
    out = {}
    points = att.reset_index(drop=True)
    for mode, hours, start_name in [('walk', 4, 'Церковь Климента'),
                                    ('car', 8, 'Староладожская крепость')]:
        ni, nodes, ok, legs, dist, times = TR.prepare(G, points, mode)
        matches = np.flatnonzero(points.name.to_numpy() == start_name)
        if not len(matches):
            continue
        sol = TR.solve_orienteering(times, hours * 3600, start=int(matches[0]), time_limit=6)
        out[f'{mode}_{hours}h_objects'] = len(sol['route']) if sol else None
        out[f'{mode}_{hours}h_length_m'] = (round(float(sum(
            dist[sol['route'][k], sol['route'][k + 1]] for k in range(len(sol['route']) - 1))), 1)
            if sol and len(sol['route']) > 1 else 0.0 if sol else None)
    return out


def main():
    t0 = time.time()
    b = C.buildings().reset_index(drop=True)
    intermediate = {}
    for name, flags in SCENARIOS.items():
        print('сценарий', name)
        G = C.build_graph(include_project_roads=flags['roads'], include_cycling=flags['roads'])
        att = C.attractions('project' if flags['attractions'] else 'existing')
        social = C.social_services('project' if flags['social'] else 'existing')
        social = social[social.feature_uid.str.match(CORE_RE)]
        lodging = C.lodging('project' if flags['lodging'] else 'existing')
        walk = C.NetworkIndex(G, 'walk').G
        comps = sorted(nx.connected_components(walk), key=len, reverse=True)
        b_att = min_distances(G, b, att)
        b_soc = min_distances(G, b, social)
        a_lod = min_distances(G, att, lodging)
        pts = np.array([[p.x, p.y] for p in att.geometry])
        labels = DBSCAN(eps=800, min_samples=2).fit_predict(pts)
        intermediate[name] = {
            'nodes': walk.number_of_nodes(), 'edges': walk.number_of_edges(),
            'components': len(comps),
            'largest_component_share': round(len(comps[0]) / walk.number_of_nodes(), 4),
            'dead_ends': sum(1 for _, d in walk.degree() if d == 1),
            'avg_degree': round(float(np.mean([d for _, d in walk.degree()])), 3),
            'total_length_km': round(sum(d['length_m'] for _, _, d in walk.edges(data=True)) / 1000, 2),
            'attractions': len(att), 'lodging_records': len(lodging),
            'attraction_clusters_eps800': len(set(labels)) - (1 if -1 in labels else 0),
            'attraction_noise_eps800': int(np.sum(labels == -1)),
            'b_att': b_att, 'b_soc': b_soc, 'a_lod': a_lod,
        }
        intermediate[name].update(route_metrics(G, att))

    common_att = set.intersection(*[set(v['b_att']) for v in intermediate.values()])
    common_soc = set.intersection(*[set(v['b_soc']) for v in intermediate.values()])
    common_lod = set.intersection(*[set(v['a_lod']) for v in intermediate.values()])
    rows = []
    for name, v in intermediate.items():
        att_vals = [v['b_att'][i] for i in sorted(common_att)]
        soc_vals = [v['b_soc'][i] for i in sorted(common_soc)]
        lod_vals = [v['a_lod'][i] for i in sorted(common_lod)]
        row = {k: val for k, val in v.items() if not isinstance(val, dict)}
        row.update({
            'scenario': name,
            'paired_buildings_attraction': len(common_att),
            'mean_building_to_attraction_m': round(float(np.mean(att_vals)), 1),
            'share_buildings_attraction_15min': round(float(np.mean(np.array(att_vals) <= 1250)), 3),
            'coverage_buildings_attraction': len(v['b_att']),
            'paired_buildings_social': len(common_soc),
            'mean_building_to_social_m': round(float(np.mean(soc_vals)), 1),
            'share_buildings_social_15min': round(float(np.mean(np.array(soc_vals) <= 1250)), 3),
            'coverage_buildings_social': len(v['b_soc']),
            'paired_attractions_lodging': len(common_lod),
            'mean_attraction_to_lodging_m': round(float(np.mean(lod_vals)), 1) if lod_vals else None,
            'share_attractions_lodging_1000m': round(float(np.mean(np.array(lod_vals) <= 1000)), 3) if lod_vals else None,
        })
        # эффект по поселениям: доступность аттракторов для фиксированного набора зданий
        by_settlement = {}
        for s in ('novaya', 'staraya', 'issad'):
            ids = [i for i in common_att if b.iloc[i].settlement == s]
            vals = [v['b_att'][i] for i in ids]
            if vals:
                by_settlement[s] = {'paired_buildings': len(vals),
                                    'mean_to_attraction_m': round(float(np.mean(vals)), 1),
                                    'share_15min': round(float(np.mean(np.array(vals) <= 1250)), 3)}
        row['by_settlement'] = by_settlement
        rows.append(row)

    baseline = rows[0]
    metrics = ['components', 'dead_ends', 'attractions', 'attraction_clusters_eps800',
               'mean_building_to_attraction_m', 'share_buildings_attraction_15min',
               'mean_building_to_social_m', 'share_buildings_social_15min',
               'mean_attraction_to_lodging_m', 'walk_4h_objects', 'car_8h_objects']
    deltas = []
    for row in rows[1:]:
        deltas.append({'scenario': row['scenario'],
                       **{m: (None if row.get(m) is None or baseline.get(m) is None
                              else round(row[m] - baseline[m], 3)) for m in metrics}})
    # автоматические, проверяемые выводы по изменениям
    observations = []
    for row, delta in zip(rows[1:], deltas):
        effects = []
        for m in metrics:
            d = delta.get(m)
            if d is not None and abs(d) > 1e-9:
                effects.append(f'{m}: {d:+.3g}')
        observations.append({'scenario': row['scenario'],
                             'changed_metrics': effects,
                             'unchanged_metrics': [m for m in metrics if delta.get(m) == 0]})
    out = {
        'scenarios': rows, 'deltas_vs_existing': deltas, 'observations': observations,
        'paired_sets': {'buildings_attraction': len(common_att), 'buildings_social': len(common_soc),
                        'attractions_lodging': len(common_lod)},
        'method': ('Проектная пешеходная сеть включает велодорожку; автомобильная не включает. Единый NetworkX-алгоритм; средние по зданиям/аттракторам, достижимым во всех '
                   'сценариях; 15 минут пешком=1250 м; DBSCAN eps=800,min_samples=2; '
                   'OR-Tools 4ч пешком из Новой Ладоги и 8ч на автомобиле из Старой Ладоги.'),
        'limitations': ('Сценарии изолируют эффекты, не являются новыми градостроительными предложениями. '
                        'Разрывы OSM ограничивают охват; доступность не равна потоку или обеспеченности.'),
    }
    C.write_json(out, C.IND_DIR / 'scenario_comparison.json')
    pd.DataFrame([{k: v for k, v in r.items() if k != 'by_settlement'} for r in rows]).to_csv(
        C.IND_DIR / 'scenario_comparison.csv', index=False)

    # сравнительная диаграмма
    labels = list(SCENARIOS)
    fig, axes = plt.subplots(2, 2, figsize=(13, 8))
    plots = [('share_buildings_attraction_15min', 'Здания в 15 мин от аттрактора'),
             ('mean_building_to_attraction_m', 'Среднее расстояние до аттрактора, м'),
             ('walk_4h_objects', 'Объектов в маршруте 4 ч'),
             ('components', 'Компоненты пешей сети')]
    for ax, (m, title) in zip(axes.ravel(), plots):
        vals = [next(r[m] for r in rows if r['scenario'] == s) for s in labels]
        ax.bar(labels, vals)
        ax.set_title(title)
        ax.tick_params(axis='x', rotation=25)
    plt.tight_layout()
    out_img = C.WEB / 'img' / 'analytics'
    out_img.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_img / 'scenario_comparison.png', dpi=130)
    plt.close()
    print('готово за', round(time.time() - t0), 'с')


if __name__ == '__main__':
    main()
