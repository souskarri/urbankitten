# -*- coding: utf-8 -*-
"""Графовый анализ дорожной сети: центральность, связность, эффективность проектных
дорог, сетевые изохроны.

Библиотеки: NetworkX, GeoPandas, PyProj. Скорости передвижения — модельные
(пешеход 5 км/ч; автомобиль по классам дорог, см. common.MODEL_SPEEDS_KMH),
фактические скорости и потоки не измерялись.
"""
from __future__ import annotations

import json
import math
import sys
import time
import pathlib

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import unary_union

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import common as C


def connectivity_stats(G: nx.Graph) -> dict:
    n, m = G.number_of_nodes(), G.number_of_edges()
    degs = [d for _, d in G.degree()]
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    dead = sum(1 for _, d in G.degree() if d == 1)
    # индексы альфа/гамма по определению для несвязного графа считаем на всей сети
    m_max = n * (n - 1) / 2
    gamma = m / m_max if m_max else None
    # коэффициент непрямолинейности: среднее отношение сетевой длины к евклидовой
    # по рёбрам крупнейшей компоненты (локальный detour ratio)
    sub = G.subgraph(comps[0]).copy()
    ratios = []
    for u, v, d in sub.edges(data=True):
        eu = math.dist((u[0], u[1]), (v[0], v[1]))
        if eu > 1:
            ratios.append(d['length_m'] / eu)
    # плотность перекрёстков: узлы степени >= 3 на км² покрытия буфера сети
    inter = [nd for nd, dg in G.degree() if dg >= 3]
    buff = unary_union([Point(n[:2]).buffer(30) for n in G.nodes]).area if len(G.nodes) < 60000 else None
    return {
        'nodes': n, 'edges': m,
        'components': len(comps),
        'largest_component_share': round(len(comps[0]) / n, 4),
        'dead_ends': dead,
        'avg_degree': round(float(np.mean(degs)), 3),
        'intersections_deg3plus': len(inter),
        'intersection_density_per_km2': round(len(inter) / (buff / 1e6), 3) if buff else None,
        'network_density_km_per_km2': round(sum(d['length_m'] for _, _, d in G.edges(data=True)) / 1e3 / (buff / 1e6), 2) if buff else None,
        'gamma_index': round(gamma, 6),
        'circuit_rank': m - n + len(comps),
        'detour_ratio_mean': round(float(np.mean(ratios)), 3) if ratios else None,
        'total_length_km': round(sum(d['length_m'] for _, _, d in G.edges(data=True)) / 1000, 2),
    }


def centrality(G: nx.Graph, seed: int = C.SEED, k: int = 800) -> pd.DataFrame:
    """Междуузловая центральность ребер (аппроксимация k источниками), степень узлов.
    Центральность — топологическая мера значимости, не транспортный поток."""
    edges = list(G.edges())
    bet = nx.edge_betweenness_centrality(G, k=min(k, G.number_of_nodes()), weight='length_m',
                                         seed=seed, normalized=True)
    deg = dict(G.degree())
    rows = []
    for (u, v), b in bet.items():
        d = G[u][v]
        rows.append({'u': u, 'v': v, 'betweenness': b, 'du': deg[u], 'dv': deg[v],
                     'length_m': d['length_m'], 'highway': d.get('highway')})
    return pd.DataFrame(rows)


def edge_frame_to_gdf(df: pd.DataFrame, G: nx.Graph) -> gpd.GeoDataFrame:
    geoms = [LineString([r.u[:2], r.v[:2]]) for r in df.itertuples()]
    return gpd.GeoDataFrame(df.drop(columns=['u', 'v']), geometry=geoms, crs=C.METRIC_CRS)


def od_matrix(G: nx.Graph, origins: list, targets: list | None = None,
              weight='length_m') -> np.ndarray:
    """Матрица кратчайших расстояний; np.inf при недостижимости."""
    targets = targets or origins
    idx = {n: i for i, n in enumerate(targets)}
    mat = np.full((len(origins), len(targets)), np.inf)
    for i, o in enumerate(origins):
        if o not in G:
            continue
        dist = nx.single_source_dijkstra_path_length(G, o, weight=weight)
        for t, j in idx.items():
            if t in dist:
                mat[i, j] = dist[t]
    return mat


def route_geometry(G: nx.Graph, o, t, weight='length_m'):
    try:
        path = nx.shortest_path(G, o, t, weight=weight)
    except nx.NetworkXNoPath:
        return None
    pts = [p[:2] for p in path]
    if len(pts) < 2:
        return None
    return LineString(pts)


def project_road_efficiency(G0: nx.Graph, report: list[dict]) -> dict:
    """Эффект каждой проектной дороги по отдельности и всех совместно.

    Сравнение строго парное: только здания и пары ключевых объектов, достижимые
    в обоих сценариях. Доля вновь охваченных объектов сообщается отдельно."""
    key = C.key_objects()
    bld = C.buildings()
    att = C.attractions('existing')
    soc = C.social_services('existing')
    soc = soc[soc.feature_uid.str.match(r'сервисы_(school|kindergarten|polyclinic|hospital)')]

    def snap_all(G):
        ni = C.NetworkIndex(G, 'walk')
        pts = np.array([[p.x, p.y] for p in key.geometry.representative_point()])
        kd, ki, ok = ni.snap(pts, 300)
        key_nodes = [ni.nodes[i] if o else None for i, o in zip(ki, ok)]
        bpts = np.array([[p.x, p.y] for p in bld.geometry.representative_point()])
        bd, bi, bok = ni.snap(bpts, 300)
        ap = np.array([[p.x, p.y] for p in att.geometry])
        ad, ai, aok = ni.snap(ap, 300)
        sp = np.array([[p.x, p.y] for p in soc.geometry.representative_point()])
        sd_, si, sok = ni.snap(sp, 300)
        return ni, key_nodes, (bd, bi, bok), (ni.nodes, ad, ai, aok), (ni.nodes, sd_, si, sok)

    def metrics_for(G, snapped):
        """Словари расстояний по зданиям и таблица пар ключевых объектов."""
        ni, key_nodes, (bd, bi, bok), (nodes, ad, ai, aok), (_, sd_, si, sok) = snapped
        sub = ni.G
        valid = [(i, k) for i, k in enumerate(key_nodes) if k is not None]
        mat = od_matrix(sub, [k for _, k in valid])
        pairs = {}
        for a in range(len(valid)):
            for b_ in range(a + 1, len(valid)):
                d_ = mat[a, b_]
                na, nb = key.iloc[valid[a][0]]['name'], key.iloc[valid[b_][0]]['name']
                pairs[f'{na} — {nb}'] = float(d_) if np.isfinite(d_) else None
        att_nodes = [nodes[i] for i, o in zip(ai, aok) if o]
        soc_nodes = [nodes[i] for i, o in zip(si, sok) if o]
        min_att, min_soc = {}, {}
        for t in att_nodes:
            for n_, d_ in nx.single_source_dijkstra_path_length(sub, t, weight='length_m').items():
                if d_ < min_att.get(n_, math.inf):
                    min_att[n_] = d_
        for t in soc_nodes:
            for n_, d_ in nx.single_source_dijkstra_path_length(sub, t, weight='length_m').items():
                if d_ < min_soc.get(n_, math.inf):
                    min_soc[n_] = d_
        b_att, b_soc = {}, {}
        for j, (d_, i_, ok_) in enumerate(zip(bd, bi, bok)):
            if ok_:
                n_ = nodes[i_]
                leg = float(d_)
                da, ds = min_att.get(n_, math.inf), min_soc.get(n_, math.inf)
                if math.isfinite(da):
                    b_att[j] = da + leg
                if math.isfinite(ds):
                    b_soc[j] = ds + leg
        return {'key_pairs': pairs, 'b_att': b_att, 'b_soc': b_soc,
                'bldg_total': int(bok.sum())}

    def paired(base_m, scen_m):
        common = [k for k in base_m if k in scen_m]
        deltas = [scen_m[k] - base_m[k] for k in common]
        out = {
            'paired_n': len(common),
            'base_mean_m': round(float(np.mean([base_m[k] for k in common])), 1) if common else None,
            'scenario_mean_m': round(float(np.mean([scen_m[k] for k in common])), 1) if common else None,
            'mean_delta_m': round(float(np.mean(deltas)), 2) if common else None,
            'median_delta_m': round(float(np.median(deltas)), 2) if common else None,
            'max_shortening_m': round(float(np.min(deltas)), 2) if common else None,
            'base_coverage': len(base_m), 'scenario_coverage': len(scen_m),
            'newly_covered': len(set(scen_m) - set(base_m)),
        }
        return out

    def pair_table(base_p, scen_p):
        rows = []
        for k, v0 in base_p.items():
            v1 = scen_p.get(k)
            rows.append({'pair': k, 'baseline_m': None if v0 is None else round(v0, 1),
                         'project_m': None if v1 is None else round(v1, 1),
                         'delta_m': None if (v0 is None or v1 is None) else round(v1 - v0, 1)})
        return rows

    base = metrics_for(G0, snap_all(G0))
    results = {'baseline_coverage': {'key_pairs_reachable': sum(1 for v in base['key_pairs'].values() if v is not None),
                                     'buildings_to_attraction': len(base['b_att']),
                                     'buildings_to_social': len(base['b_soc']),
                                     'buildings_total': base['bldg_total']},
               'roads': []}
    pr_all = C.web_gdf('scenario_roads.geojson').to_crs(C.METRIC_CRS)
    for i in range(len(pr_all)):
        G = C.build_graph(include_project_roads=False)
        g1 = gpd.GeoDataFrame(pr_all.iloc[i:i + 1], geometry='geometry', crs=C.METRIC_CRS)
        m = _add_single_road(G, g1)
        met = metrics_for(G, snap_all(G))
        pa = paired(base['b_att'], met['b_att'])
        pa['shortening_per_road_km_m'] = (round(-pa['mean_delta_m'] / (m['length_m'] / 1000), 1)
                                          if pa['mean_delta_m'] is not None else None)
        results['roads'].append({'road_index': int(i), 'length_m': m['length_m'],
                                 'buildings_to_attraction': pa,
                                 'buildings_to_social': paired(base['b_soc'], met['b_soc']),
                                 'key_pairs': pair_table(base['key_pairs'], met['key_pairs'])})
        print(f"  дорога {i} ({m['length_m']} м): d_att={pa['mean_delta_m']} м, "
              f"новых охвачено={pa['newly_covered']}, пар={pa['paired_n']}")
    G1 = C.build_graph(include_project_roads=True, include_cycling=True)
    met_all = metrics_for(G1, snap_all(G1))
    pa = paired(base['b_att'], met_all['b_att'])
    pa['shortening_per_road_km_m'] = round(-pa['mean_delta_m'] / ((2238.54 + 31304.816) / 1000), 1) if pa['mean_delta_m'] is not None else None
    results['all_project_roads'] = {
        'buildings_to_attraction': pa,
        'buildings_to_social': paired(base['b_soc'], met_all['b_soc']),
        'key_pairs': pair_table(base['key_pairs'], met_all['key_pairs']),
    }
    results['method'] = ('Пеший граф (NetworkX, Dijkstra), парное сравнение: только здания и пары '
                         'ключевых объектов, достижимые в обоих сценариях; прямые подходы <=300 м '
                         'входят в расстояние. Доступность — не транспортный поток.')
    return results


def _add_single_road(G: nx.Graph, gdf_road: gpd.GeoDataFrame) -> dict:
    """Добавить одну проектную линию из GeoDataFrame (код общий с common.add_project_roads)."""
    total = 0.0
    for _, row in gdf_road.iterrows():
        geom = row.geometry
        lines = geom.geoms if geom.geom_type == 'MultiLineString' else [geom]
        for line in lines:
            for a, b in zip(line.coords, line.coords[1:]):
                u, v = C._node_key(a[0], a[1], '0'), C._node_key(b[0], b[1], '0')
                d = math.dist((u[0], u[1]), (v[0], v[1]))
                if d <= 0:
                    continue
                total += d
                if not G.has_edge(u, v):
                    G.add_edge(u, v, length_m=d, highway='project', walk=True, car=True,
                               speed_kmh=20.0, level='0', source='project')
            for p in (line.coords[0], line.coords[-1]):
                best, bestd = None, math.inf
                for n in G.nodes:
                    dd = math.dist((n[0], n[1]), (p[0], p[1]))
                    if dd < bestd:
                        best, bestd = n, dd
                if best is not None and bestd <= 100:
                    k = C._node_key(p[0], p[1], '0')
                    if k != best and not G.has_edge(k, best):
                        G.add_edge(k, best, length_m=bestd, highway='connector', walk=True,
                                   car=True, speed_kmh=20.0, level='0', source='connector')
    return {'length_m': round(total, 1)}


def isochrones(G: nx.Graph, objects: gpd.GeoDataFrame, minutes=(5, 10, 15, 30),
               mode: str = 'walk', speed_kmh: float | None = None) -> gpd.GeoDataFrame:
    """Изохроны от объектов: сетевое время = length / скорость. Полигоны — concave hull
    достижимых узлов (shapely.concave_hull)."""
    ni = C.NetworkIndex(G, mode)
    frames = []
    for _, obj in objects.iterrows():
        p = obj.geometry.representative_point()
        d_, i_, ok_ = ni.snap(np.array([[p.x, p.y]]), 300)
        if not ok_[0]:
            continue
        node = ni.nodes[i_[0]]
        if mode == 'walk':
            time_w = 'time_s'
            if time_w not in next(iter(ni.G.edges(data=True)))[2]:
                for _, _, ed in ni.G.edges(data=True):
                    ed[time_w] = ed['length_m'] / (C.WALK_SPEED_KMH / 3.6)
        else:
            time_w = 'time_s'
            for _, _, ed in ni.G.edges(data=True):
                ed[time_w] = ed['length_m'] / ((speed_kmh or ed.get('speed_kmh', 40)) / 3.6)
        dist = ni.distances_from(node, weight=time_w)
        for m in minutes:
            reach = [n for n, t in dist.items() if t <= m * 60]
            if len(reach) < 4:
                continue
            pts = [Point(n[:2]) for n in reach]
            hull = unary_union(pts).convex_hull
            try:
                from shapely import concave_hull as ch
                hull = ch(unary_union(pts), ratio=0.5)
            except Exception:
                pass
            frames.append({'name': obj['name'], 'kind': obj.get('kind', 'object'),
                           'mode': mode, 'minutes': m, 'reachable_nodes': len(reach),
                           'geometry': hull})
    return gpd.GeoDataFrame(frames, geometry='geometry', crs=C.METRIC_CRS)


def main():
    t0 = time.time()
    print('строим существующий граф...')
    G0 = C.build_graph()
    print('узлов:', G0.number_of_nodes(), 'рёбер:', G0.number_of_edges(), f'({time.time()-t0:.0f} с)')
    print('строим проектный граф...')
    G1 = C.build_graph(include_project_roads=True, include_cycling=True)
    conn_report = C.add_project_roads.__doc__ or ''

    stats = {'existing': connectivity_stats(G0), 'project': connectivity_stats(G1)}

    # связность: динамика проектных дорог
    ni0, ni1 = C.NetworkIndex(G0, 'walk'), C.NetworkIndex(G1, 'walk')
    stats['walk'] = {
        'existing': connectivity_stats(ni0.G),
        'project': connectivity_stats(ni1.G),
    }

    print('центральность (аппроксимация k=800)...')
    cb = centrality(ni0.G.subgraph(max(nx.connected_components(ni0.G), key=len)).copy())
    # нормировка по 90-му процентилю для отображения
    p90 = cb.betweenness.quantile(0.90)
    cb['b_norm'] = (cb.betweenness / p90).clip(upper=1)
    bet_gdf = edge_frame_to_gdf(cb, ni0.G)
    C.write_geojson(bet_gdf[['betweenness', 'b_norm', 'length_m', 'highway', 'du', 'dv', 'geometry']],
                    C.AN_DIR / 'network_betweenness.geojson',
                    source='архив/roads_highway.geojson', scenario='existing',
                    method='NetworkX edge_betweenness_centrality, k=800, seed=42, weight=length_m',
                    limitations='Аппроксимация и нормировка; центральность — не транспортный поток.')

    print('изохроны...')
    key = C.key_objects()
    iso_w0 = isochrones(G0, key, mode='walk')
    iso_w1 = isochrones(G1, key, mode='walk')
    iso_c0 = isochrones(G0, key, mode='car')
    iso_c1 = isochrones(G1, key, mode='car')
    for g, name in [(iso_w0, 'isochrones_walk_existing.geojson'),
                    (iso_w1, 'isochrones_walk_project.geojson'),
                    (iso_c0, 'isochrones_car_existing.geojson'),
                    (iso_c1, 'isochrones_car_project.geojson')]:
        C.write_geojson(g, C.AN_DIR / name, source='архив/roads_highway.geojson + сценарии/roads.geojson',
                        scenario='existing' if 'existing' in name else 'project',
                        method='NetworkX Dijkstra по времени (пешком 5 км/ч; авто — модельные скорости по классам); полигон — concave_hull достижимых узлов',
                        limitations='Модельные скорости, не фактическое время. Hull упрощает форму достижимой области.')

    print('эффективность проектных дорог (пеший режим)...')
    pr = C.web_gdf('scenario_roads.geojson').to_crs(C.METRIC_CRS)
    rep = [{'road_index': i} for i in range(len(pr))]
    eff = project_road_efficiency(G0, rep)

    out = {
        'connectivity': stats,
        'project_road_efficiency_walk': eff,
        'isochrone_method': 'пешком 5 км/ч; авто — модельные скорости по классам дорог',
        'graph_rules': ('Для каждого уровня layer/bridge/tunnel линии планаризуются отдельно: '
                        'одноуровневые пересечения становятся узлами. Разноуровневые дороги '
                        'сопрягаются только при точном совпадении вершин после загрузки всех '
                        'уровней. Микроразрывы до 2 м сшиваются только на одном уровне. '
                        'Пешеходный субграф исключает trunk/motorway и foot/access=no/private; '
                        'автомобильный — footway/path/steps. Проектные дороги подключаются '
                        'концевыми точками к ближайшим узлам <=100 м. Велодорожка входит только в пешую сеть; наземные пересечения нодированы, концы могут присоединяться в пределах 2 м.'),
        'sources': ['архив/roads_highway.geojson', 'web/data/scenario_roads.geojson', 'web/data/cycling_project.geojson',
                    'data/processed/osm_boundaries_preliminary.geojson'],
    }
    C.write_json(out, C.IND_DIR / 'road_network.json')
    print(f'готово за {time.time()-t0:.0f} с')


if __name__ == '__main__':
    main()
