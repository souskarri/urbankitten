# -*- coding: utf-8 -*-
"""Оптимизация туристических маршрутов по сетевым расстояниям.

NetworkX: матрицы кратчайших расстояний/времени между аттракторами.
Google OR-Tools RoutingModel: открытая задача ориентирования (orienteering) без возврата
в начальную точку, максимизация числа посещаемых объектов при бюджете времени; при равном числе
объектов минимизируется время перемещений. Объекты имеют равную значимость, так как
подтверждённых весов в исходных данных нет. Время посещения — модельные 30 минут.
Пешеходные и автомобильные маршруты рассчитываются отдельно.
"""
from __future__ import annotations

import json
import math
import pathlib
import sys
import time

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from shapely.geometry import LineString

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import common as C

VISIT_MIN = 30
STARTS = {
    'novaya': 'Церковь Климента',
    'staraya': 'Староладожская крепость',
    'issad': 'Церковь Троицы Живоначальной',
}


def prepare(G, points: gpd.GeoDataFrame, mode: str):
    ni = C.NetworkIndex(G, mode)
    if mode == 'car':
        # В исходном слое есть короткие изолированные проезды. Для сквозного
        # автомобильного маршрута привязываем объекты только к главной компоненте;
        # порог остаётся прежним (300 м), поэтому новых сетевых рёбер не создаётся.
        ni.G = ni.subgraph()
        ni.nodes = list(ni.G.nodes)
        ni.xy = np.array([(n[0], n[1]) for n in ni.nodes], dtype=float)
        ni.tree = cKDTree(ni.xy)
    xy = np.array([[p.x, p.y] for p in points.geometry])
    leg_d, idx, ok = ni.snap(xy, 300)
    nodes = [ni.nodes[i] for i in idx]
    n = len(points)
    dist = np.full((n, n), np.inf)
    times = np.full((n, n), np.inf)
    # время по сети в секундах; пеший 5 км/ч, автомобиль — модельные скорости ребер
    for u, v, d in ni.G.edges(data=True):
        speed = C.WALK_SPEED_KMH if mode == 'walk' else float(d.get('speed_kmh') or 30)
        d['time_s'] = d['length_m'] / (speed / 3.6)
    leg_t = leg_d / (C.WALK_SPEED_KMH / 3.6) if mode == 'walk' else leg_d / (30 / 3.6)
    for i, node in enumerate(nodes):
        if not ok[i]:
            continue
        dd = nx.single_source_dijkstra_path_length(ni.G, node, weight='length_m')
        tt = nx.single_source_dijkstra_path_length(ni.G, node, weight='time_s')
        for j, target in enumerate(nodes):
            if not ok[j] or target not in dd:
                continue
            dist[i, j] = float(leg_d[i] + dd[target] + leg_d[j])
            times[i, j] = float(leg_t[i] + tt[target] + leg_t[j])
    return ni, nodes, ok, leg_d, dist, times


def solve_orienteering(times: np.ndarray, budget_s: int, start: int = 0,
                       visit_s: int = VISIT_MIN * 60, time_limit: float = 8.0):
    """OR-Tools RoutingModel: открытый orienteering, конец — фиктивная вершина.
    Пропуск объекта разрешён с большим штрафом, поэтому сначала максимизируется
    число посещений, затем минимизируется время. Визит включается в исходящую дугу."""
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    n = len(times)
    end = n
    size = n + 1
    manager = pywrapcp.RoutingIndexManager(size, 1, [start], [end])
    routing = pywrapcp.RoutingModel(manager)
    def transit(from_index, to_index):
        i = manager.IndexToNode(from_index)
        j = manager.IndexToNode(to_index)
        if j == end:
            travel = 0
        elif i == end:
            travel = 10 ** 8
        else:
            travel = int(round(times[i, j])) if np.isfinite(times[i, j]) else 10 ** 8
        visit = visit_s if i < n else 0
        return travel + visit
    cb = routing.RegisterTransitCallback(transit)
    routing.SetArcCostEvaluatorOfAllVehicles(cb)
    penalty = 10 ** 7
    for i in range(n):
        if i != start:
            routing.AddDisjunction([manager.NodeToIndex(i)], penalty)
    routing.AddDimension(cb, 0, int(budget_s), True, 'Time')
    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    params.time_limit.FromMilliseconds(int(time_limit * 1000))
    params.log_search = False
    started = time.time()
    solution = routing.SolveWithParameters(params)
    if solution is None:
        return None
    route = []
    index = routing.Start(0)
    while not routing.IsEnd(index):
        node = manager.IndexToNode(index)
        if node < n:
            route.append(node)
        index = solution.Value(routing.NextVar(index))
    travel_s = int(round(sum(times[route[k], route[k + 1]] for k in range(len(route) - 1)))) if len(route) > 1 else 0
    return {'route': route, 'travel_s': travel_s,
            'status': 'ROUTING_SUCCESS', 'objective': float(solution.ObjectiveValue()),
            'best_bound': None, 'wall_time_s': round(time.time() - started, 2)}

def build_geometry(route, points, ni, nodes, dist):
    coords = []
    seq = list(route)
    for k in range(len(seq) - 1):
        i, j = seq[k], seq[k + 1]
        p_i, p_j = points.geometry.iloc[i], points.geometry.iloc[j]
        if not coords:
            coords.append((p_i.x, p_i.y))
        try:
            path = nx.shortest_path(ni.G, nodes[i], nodes[j], weight='length_m')
            # Включаем оба сетевых конца: между ними и точками объектов —
            # прямые коннекторы привязки, учтённые также в матрице расстояний.
            coords.extend([(n[0], n[1]) for n in path])
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            pass
        coords.append((p_j.x, p_j.y))
    if len(coords) < 2:
        coords = [(points.geometry.iloc[route[0]].x, points.geometry.iloc[route[0]].y)] * 2
    return LineString(coords)


def scenario_routes(scenario: str):
    points = C.attractions(scenario).reset_index(drop=True)
    G = C.build_graph(include_project_roads=(scenario == 'project'))
    features, summaries = [], []
    # пешие маршруты из трёх поселений
    for mode, durations in [('walk', [1, 2, 4]), ('car', [8])]:
        ni, nodes, ok, legs, dist, times = prepare(G, points, mode)
        starts = STARTS.items() if mode == 'walk' else [('day', 'Староладожская крепость')]
        for start_key, start_name in starts:
            matches = np.flatnonzero(points['name'].to_numpy() == start_name)
            if not len(matches):
                continue
            start = int(matches[0])
            for hours in durations:
                budget = hours * 3600
                sol = solve_orienteering(times, budget, start=start)
                if sol is None:
                    continue
                route = sol['route']
                if mode == 'car' and len(route) < 2:
                    raise RuntimeError(f'{scenario}: автомобильный маршрут содержит менее двух объектов')
                visits = route[1:] if len(route) > 1 else []
                names = points.iloc[route]['name'].tolist()
                settlements = sorted(set(points.iloc[route]['settlement'].dropna()))
                length = float(sum(dist[route[k], route[k + 1]] for k in range(len(route) - 1)))
                travel_s = sol['travel_s']
                visit_s = len(route) * VISIT_MIN * 60
                rid = f'{scenario}_{mode}_{start_key}_{hours}h'
                summary = {
                    'id': rid, 'scenario': scenario, 'mode': mode,
                    'start': start_name, 'duration_h': hours,
                    'object_count': len(route), 'objects': names,
                    'settlements': settlements, 'settlement_count': len(settlements),
                    'length_m': round(length, 1),
                    'travel_time_min': round(travel_s / 60, 1),
                    'visit_time_min': len(route) * VISIT_MIN,
                    'total_time_min': round((travel_s + visit_s) / 60, 1),
                    'solver_status': sol['status'], 'solver_time_s': sol['wall_time_s'],
                    'visit_time_model_min_per_object': VISIT_MIN,
                    'speed_model': '5 км/ч пешком' if mode == 'walk' else 'модельные скорости по классам дорог',
                    'network_component_policy': ('главная связная компонента; прямая привязка объектов ≤300 м'
                                                 if mode == 'car' else 'все компоненты; прямая привязка объектов ≤300 м'),
                }
                geom = build_geometry(route, points, ni, nodes, dist)
                features.append({'type': 'Feature', 'properties': summary,
                                 'geometry': geom.__geo_interface__})
                summaries.append(summary)
                print(rid, len(route), 'объектов', round(length / 1000, 1), 'км', sol['status'])
    return features, summaries


def main():
    t0 = time.time()
    all_features, all_summaries = [], []
    for scenario in ('existing', 'project'):
        print('\nсценарий', scenario)
        f, s = scenario_routes(scenario)
        all_features.extend(f)
        all_summaries.extend(s)
    fc = {'type': 'FeatureCollection', 'features': all_features,
          'metadata': {'source': 'архив/roads_highway.geojson + web/data/attractions_*.geojson',
                       'scenario': 'existing+project',
                       'method': 'NetworkX shortest paths + OR-Tools RoutingModel orienteering, equal prizes, seed=42',
                       'limitations': 'Модельные скорости и 30 минут посещения; равная значимость объектов; маршрут открытый, возврат в начало не требуется. Автомобильные объекты привязаны к главной связной компоненте в пределах 300 м; направления движения и запреты поворотов не моделируются.'}}
    with open(C.AN_DIR / 'tourist_routes.geojson', 'w', encoding='utf-8') as f:
        json.dump(fc, f, ensure_ascii=False)
    C.write_json({'routes': all_summaries,
                  'method': 'OR-Tools RoutingModel, максимум объектов, затем минимум времени; свободный конец; визит 30 мин.',
                  'limitations': 'Недостижимые пары не участвуют; автомобильный расчёт ограничен главной связной компонентой с привязкой ≤300 м; направления движения и запреты поворотов не моделируются; модель не прогнозирует фактический туристический поток.'},
                 C.IND_DIR / 'tourist_routes.json')
    print('готово', len(all_summaries), 'маршрутов за', round(time.time() - t0), 'с')


if __name__ == '__main__':
    main()
