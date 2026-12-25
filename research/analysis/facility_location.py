# -*- coding: utf-8 -*-
"""Пространственная оптимизация размещения гостиницы и хостела.

spopt: P-Median, MCLP, P-Center (p=1) по матрице пеших сетевых расстояний
от достопримечательностей до альтернативных площадок. Площадки — регулярная сетка
250 м внутри OSM-контуров поселений; исключены вода, существующие здания (+20 м),
ООПТ и заповедники. Это НЕ заключение о юридической/технической пригодности земли.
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
import pulp
from shapely.geometry import Point
from shapely.ops import unary_union
from spopt.locate import MCLP, PCenter, PMedian

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import common as C

GRID_M = 250
SNAP_M = 300
COVERAGE_M = 1000
BIG = 10_000_000.0


def candidate_sites():
    frames = []
    for _, s in C.settlements().iterrows():
        minx, miny, maxx, maxy = s.geometry.bounds
        for x in np.arange(minx + GRID_M / 2, maxx, GRID_M):
            for y in np.arange(miny + GRID_M / 2, maxy, GRID_M):
                p = Point(x, y)
                if s.geometry.contains(p):
                    frames.append({'geometry': p, 'settlement_name': s['name']})
    cand = gpd.GeoDataFrame(frames, geometry='geometry', crs=C.METRIC_CRS)
    water = pd.concat([C.web_gdf(f) for f in ('water.geojson', 'lake.geojson', 'river.geojson')],
                      ignore_index=True)
    water = gpd.GeoDataFrame(water, geometry='geometry', crs=C.WEB_CRS).to_crs(C.METRIC_CRS)
    water_u = water.union_all().buffer(10)
    buildings_u = C.buildings().union_all().buffer(20)
    protected = pd.concat([C.source_gdf('сервисы/oopt.geojson').to_crs(C.METRIC_CRS),
                           C.source_gdf('сервисы/reserve.geojson').to_crs(C.METRIC_CRS)],
                          ignore_index=True)
    protected_u = gpd.GeoDataFrame(protected, geometry='geometry', crs=C.METRIC_CRS).union_all()
    keep = []
    for i, p in enumerate(cand.geometry):
        if p.within(water_u) or p.within(buildings_u) or p.within(protected_u):
            continue
        keep.append(i)
    cand = cand.iloc[keep].reset_index(drop=True)
    cand['candidate_id'] = [f'cand_{i:04d}' for i in range(len(cand))]
    cand['settlement'] = C.assign_settlement(cand)
    return cand


def distance_matrix(cand, attractions, ni):
    cp = np.array([[p.x, p.y] for p in cand.geometry])
    cd, ci, cok = ni.snap(cp, SNAP_M)
    ap = np.array([[p.x, p.y] for p in attractions.geometry])
    ad, ai, aok = ni.snap(ap, SNAP_M)
    # клиенты — достопримечательности, facilities — площадки
    mat = np.full((len(attractions), len(cand)), np.inf)
    for j, (cdist, cidx, ok) in enumerate(zip(cd, ci, cok)):
        if not ok:
            continue
        node = ni.nodes[cidx]
        net = nx.single_source_dijkstra_path_length(ni.G, node, weight='length_m')
        for i, (adist, aidx, aok_i) in enumerate(zip(ad, ai, aok)):
            if aok_i and ni.nodes[aidx] in net:
                mat[i, j] = cdist + net[ni.nodes[aidx]] + adist
    return mat, (cd, ci, cok), (ad, ai, aok)


def evaluate(cost_col: np.ndarray):
    finite = cost_col[np.isfinite(cost_col)]
    return {
        'reachable_attractions': int(len(finite)),
        'mean_distance_m': round(float(finite.mean()), 1) if len(finite) else None,
        'max_distance_m': round(float(finite.max()), 1) if len(finite) else None,
        'within_500m': int(np.sum(finite <= 500)),
        'within_1000m': int(np.sum(finite <= 1000)),
        'within_2000m': int(np.sum(finite <= 2000)),
        'share_within_1000m': round(float(np.mean(finite <= 1000)), 3) if len(finite) else None,
    }


def solve_models(cost):
    weights = np.ones(cost.shape[0])
    aij = np.where(np.isfinite(cost), cost, BIG)
    solver = pulp.PULP_CBC_CMD(msg=False, timeLimit=60)
    out = {}
    for name, model in [
        ('p_median', PMedian.from_cost_matrix(aij, weights, p_facilities=1)),
        ('mclp', MCLP.from_cost_matrix(aij, weights, service_radius=COVERAGE_M, p_facilities=1)),
        ('p_center', PCenter.from_cost_matrix(aij, p_facilities=1)),
    ]:
        model.solve(solver)
        selected = [i for i, clients in enumerate(model.fac2cli) if len(clients) > 0]
        out[name] = selected
    return out


def main():
    t0 = time.time()
    cand_all = candidate_sites()
    print('кандидатов первоначально:', len(cand_all))
    att_all = C.attractions('existing').reset_index(drop=True)
    # обе проектные площадки находятся в Новой Ладоге: сравнение проводим
    # внутри неё, чтобы разрывы между поселениями не искажали P-Center.
    att = att_all[att_all.settlement == 'novaya'].reset_index(drop=True)
    G = C.build_graph()
    ni = C.NetworkIndex(G, 'walk')
    cost_all, _, _ = distance_matrix(cand_all, att, ni)
    eligible = np.all(np.isfinite(cost_all), axis=0)
    cand = cand_all[eligible].reset_index(drop=True)
    cost = cost_all[:, eligible]
    print('кандидатов со связью ко всем аттракторам Новой Ладоги:', len(cand))
    if not np.isfinite(cost).any():
        raise RuntimeError('Ни одна площадка не связана сетью с аттракторами')
    selected = solve_models(cost)
    print('выбрано:', selected)
    cand['mean_distance_m'] = [evaluate(cost[:, j])['mean_distance_m'] for j in range(len(cand))]
    cand['max_distance_m'] = [evaluate(cost[:, j])['max_distance_m'] for j in range(len(cand))]
    cand['within_1000m'] = [evaluate(cost[:, j])['within_1000m'] for j in range(len(cand))]
    cand['reachable_attractions'] = [evaluate(cost[:, j])['reachable_attractions'] for j in range(len(cand))]
    cand['selected_by'] = ''
    for model, ids in selected.items():
        for j in ids:
            cand.loc[j, 'selected_by'] = (cand.loc[j, 'selected_by'] + ';' + model).strip(';')

    # проектные точки добавляем как две дополнительные колонки
    proposed = C.lodging('project')
    proposed = proposed[proposed.scenario_status == 'proposed'].reset_index(drop=True)
    pp = np.array([[p.x, p.y] for p in proposed.geometry])
    pd_, pi, pok = ni.snap(pp, SNAP_M)
    ap = np.array([[p.x, p.y] for p in att.geometry])
    ad, ai, aok = ni.snap(ap, SNAP_M)
    project_rows = []
    for k, row in proposed.iterrows():
        vals = np.full(len(att), np.inf)
        if pok[k]:
            net = nx.single_source_dijkstra_path_length(ni.G, ni.nodes[pi[k]], weight='length_m')
            for i, (adist, aidx, ok) in enumerate(zip(ad, ai, aok)):
                if ok and ni.nodes[aidx] in net:
                    vals[i] = pd_[k] + net[ni.nodes[aidx]] + adist
        name = row.get('service_name') or row.get('name')
        rec = {'name': name, 'settlement': row['settlement'],
               'snap_to_network_m': round(float(pd_[k]), 1), **evaluate(vals)}
        project_rows.append(rec)

    models_out = {}
    for model, ids in selected.items():
        j = ids[0]
        ev = evaluate(cost[:, j])
        models_out[model] = {
            'candidate_id': cand.iloc[j]['candidate_id'],
            'settlement': cand.iloc[j]['settlement'],
            'settlement_name': cand.iloc[j]['settlement_name'],
            'coordinates_metric': [round(cand.geometry.iloc[j].x, 2), round(cand.geometry.iloc[j].y, 2)],
            **ev,
        }
    # сравнение проектных точек с каждым оптимумом по общим показателям
    comparisons = []
    for pr in project_rows:
        for model, opt in models_out.items():
            comparisons.append({
                'project_site': pr['name'], 'model': model,
                'project_mean_m': pr['mean_distance_m'], 'optimal_mean_m': opt['mean_distance_m'],
                'mean_difference_m': (round(pr['mean_distance_m'] - opt['mean_distance_m'], 1)
                                      if pr['mean_distance_m'] is not None and opt['mean_distance_m'] is not None else None),
                'project_max_m': pr['max_distance_m'], 'optimal_max_m': opt['max_distance_m'],
                'project_within_1000m': pr['within_1000m'], 'optimal_within_1000m': opt['within_1000m'],
                'project_reachable': pr['reachable_attractions'], 'optimal_reachable': opt['reachable_attractions'],
            })

    C.write_geojson(cand, C.AN_DIR / 'lodging_candidates.geojson',
                    source='OSM-контуры поселений + архив water/buildings/oopt/reserve',
                    scenario='existing',
                    method='сетка 250 м; исключения water+10м, buildings+20м, ООПТ/заповедник; NetworkX walk + spopt',
                    limitations='Теоретические альтернативы доступности, НЕ юридически пригодные участки.')
    out = {
        'candidates_initial': len(cand_all),
        'candidates_total': len(cand),
        'analysis_scope': 'Новая Ладога: обе проектные площадки расположены в ней; кандидаты связаны со всеми 15 аттракторами',
        'attractions': att['name'].tolist(),
        'coverage_radius_m': COVERAGE_M,
        'optimal_sites': models_out,
        'project_sites': project_rows,
        'comparison': comparisons,
        'method': ('spopt PMedian/MCLP/PCenter, p=1, равные веса 15 существующих аттракторов Новой Ладоги; '
                   'NetworkX Dijkstra по пешему графу; прямые подходы <=300 м. '
                   'MCLP максимизирует число аттракторов в 1000 м.'),
        'limitations': ('Сравнение внутри Новой Ладоги; кандидаты без полной сетевой связи исключены. '
                        'Оптимум одинаков для гостиницы и хостела при одинаковых весах; '
                        'это не означает целесообразность размещения обоих в одной точке. '
                        'Юридические ограничения, собственность, инженерия и реальный спрос не учитывались.'),
    }
    C.write_json(out, C.IND_DIR / 'facility_location.json')
    print(json.dumps(out['comparison'], ensure_ascii=False, indent=1))
    print('готово за', round(time.time() - t0), 'с')


if __name__ == '__main__':
    main()
