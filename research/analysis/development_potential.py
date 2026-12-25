# -*- coding: utf-8 -*-
"""Интегральный многокритериальный анализ потенциала развития территории.

Регулярная сетка 100×100 м внутри OSM-контуров трёх поселений.
Сетевые показатели — NetworkX; евклидовы расстояния — GeoPandas/Shapely;
нормирование — NumPy. Три системы весов: социальная, туристическая, комплексная.
Для ячеек с частично отсутствующими показателями веса имеющихся критериев
перенормируются; отсутствие данных НЕ заменяется нулём.
"""
from __future__ import annotations

import pathlib
import sys
import time

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from shapely.geometry import box

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import common as C

CELL = 100
INDICATORS = ['transport', 'attraction', 'social', 'density', 'center', 'lodging', 'recreation']
WEIGHTS = {
    'social': {'transport': .15, 'attraction': .05, 'social': .30, 'density': .15,
               'center': .10, 'lodging': .05, 'recreation': .20},
    'tourism': {'transport': .15, 'attraction': .30, 'social': .05, 'density': .05,
                'center': .10, 'lodging': .15, 'recreation': .20},
    'complex': {'transport': .15, 'attraction': .15, 'social': .15, 'density': .10,
                'center': .10, 'lodging': .15, 'recreation': .20},
}


def make_grid():
    cells = []
    for _, s in C.settlements().iterrows():
        minx, miny, maxx, maxy = s.geometry.bounds
        for x in np.arange(minx, maxx, CELL):
            for y in np.arange(miny, maxy, CELL):
                g = box(x, y, x + CELL, y + CELL)
                inter = g.intersection(s.geometry)
                if not inter.is_empty and inter.area >= CELL * CELL * .15:
                    cells.append({'geometry': inter, 'settlement_name': s['name']})
    grid = gpd.GeoDataFrame(cells, geometry='geometry', crs=C.METRIC_CRS)
    grid['cell_id'] = [f'cell_{i:05d}' for i in range(len(grid))]
    grid['settlement'] = C.assign_settlement(grid)
    return grid


def network_distance(grid, targets, G):
    ni = C.NetworkIndex(G, 'walk')
    gp = np.array([[p.x, p.y] for p in grid.geometry.representative_point()])
    gd, gi, gok = ni.snap(gp, 300)
    tp = np.array([[p.x, p.y] for p in targets.geometry.representative_point()])
    td, ti, tok = ni.snap(tp, 300)
    min_d = {}
    for d_, i_, ok_ in zip(td, ti, tok):
        if not ok_:
            continue
        node = ni.nodes[i_]
        for n_, dist_ in nx.single_source_dijkstra_path_length(ni.G, node, weight='length_m').items():
            v = dist_ + d_
            if v < min_d.get(n_, np.inf):
                min_d[n_] = v
    out = np.full(len(grid), np.nan)
    for j, (d_, i_, ok_) in enumerate(zip(gd, gi, gok)):
        if ok_:
            v = min_d.get(ni.nodes[i_], np.inf)
            if np.isfinite(v):
                out[j] = v + d_
    return out


def nearest_distance(grid, targets):
    if not len(targets):
        return np.full(len(grid), np.nan)
    left = grid[['geometry']].copy()
    left.geometry = left.geometry.representative_point()
    j = gpd.sjoin_nearest(left, targets[['geometry']], how='left', distance_col='dist')
    # возможны дубли при равных расстояниях
    return j.groupby(j.index)['dist'].min().reindex(grid.index).to_numpy()


def density(grid):
    b = C.buildings()
    p = b[['footprint_area', 'geometry']].copy()
    p = p.set_geometry(p.geometry.representative_point())
    j = gpd.sjoin(p, grid[['geometry']], predicate='within', how='inner')
    area = j.groupby('index_right').footprint_area.sum()
    return (area.reindex(grid.index).fillna(0) / (CELL * CELL)).clip(upper=1).to_numpy()


def normalize_distance(values):
    """0–1, близость лучше; 2–98 перцентили для устойчивости к выбросам."""
    v = np.asarray(values, dtype=float)
    finite = v[np.isfinite(v)]
    if not len(finite):
        return np.full(len(v), np.nan)
    lo, hi = np.percentile(finite, [2, 98])
    if hi <= lo:
        return np.where(np.isfinite(v), 1.0, np.nan)
    x = 1 - (v - lo) / (hi - lo)
    return np.clip(x, 0, 1)


def normalize_direct(values):
    v = np.asarray(values, dtype=float)
    finite = v[np.isfinite(v)]
    if not len(finite):
        return np.full(len(v), np.nan)
    lo, hi = np.percentile(finite, [2, 98])
    if hi <= lo:
        return np.where(np.isfinite(v), 1.0, np.nan)
    return np.clip((v - lo) / (hi - lo), 0, 1)


def weighted_scores(norm, weights):
    w = np.array([weights[k] for k in INDICATORS])
    valid = np.isfinite(norm)
    numerator = np.nansum(norm * w, axis=1)
    denominator = (valid * w).sum(axis=1)
    score = np.divide(numerator, denominator, out=np.full(len(norm), np.nan), where=denominator > 0)
    return score, denominator


def main():
    t0 = time.time()
    grid = make_grid()
    print('ячеек:', len(grid))
    dens = density(grid)
    b = C.buildings()
    # рекреационные объекты: вода, парки, пляжи
    rec = pd.concat([C.web_gdf(f).to_crs(C.METRIC_CRS) for f in ('water.geojson', 'lake.geojson', 'river.geojson')] +
                    [C.source_gdf(f).to_crs(C.METRIC_CRS) for f in ('сервисы/park.geojson', 'сервисы/beach.geojson')],
                    ignore_index=True)
    rec = gpd.GeoDataFrame(rec, geometry='geometry', crs=C.METRIC_CRS)
    rec_dist = nearest_distance(grid, rec)
    centers = C.attractions('existing')
    centers = centers[centers.name.isin(['Церковь Климента', 'Староладожская крепость',
                                         'Церковь Троицы Живоначальной'])]
    center_dist = nearest_distance(grid, centers)
    norm_by_scenario = {}
    raw_by_scenario = {}
    for scenario in ('existing', 'project'):
        print('сценарий', scenario)
        G = C.build_graph(include_project_roads=(scenario == 'project'))
        att = C.attractions(scenario)
        social = C.social_services(scenario)
        social = social[social.feature_uid.str.match(
            r'(сервисы|сценарии)_(school|kindergarten|polyclinic|hospital|library|museum|sport_centre|stadium|pitch)')]
        lodging = C.lodging(scenario)
        roads = C.source_gdf('roads_highway.geojson').to_crs(C.METRIC_CRS)
        if scenario == 'project':
            roads = pd.concat([roads, C.web_gdf('scenario_roads.geojson').to_crs(C.METRIC_CRS)],
                              ignore_index=True)
            roads = gpd.GeoDataFrame(roads, geometry='geometry', crs=C.METRIC_CRS)
        raw = {
            'transport': nearest_distance(grid, roads),
            'attraction': network_distance(grid, att, G),
            'social': network_distance(grid, social, G),
            'density': dens,
            'center': center_dist,
            'lodging': nearest_distance(grid, lodging),
            'recreation': rec_dist,
        }
        norm = np.column_stack([
            normalize_distance(raw['transport']), normalize_distance(raw['attraction']),
            normalize_distance(raw['social']), normalize_direct(raw['density']),
            normalize_distance(raw['center']), normalize_distance(raw['lodging']),
            normalize_distance(raw['recreation']),
        ])
        raw_by_scenario[scenario] = raw
        norm_by_scenario[scenario] = norm
        for i, ind in enumerate(INDICATORS):
            grid[f'{ind}_raw_{scenario}'] = np.round(raw[ind], 3)
            grid[f'{ind}_norm_{scenario}'] = np.round(norm[:, i], 4)
        for mode, weights in WEIGHTS.items():
            score, coverage = weighted_scores(norm, weights)
            grid[f'score_{mode}_{scenario}'] = np.round(score, 4)
            grid[f'weight_coverage_{mode}_{scenario}'] = np.round(coverage, 3)

    # чувствительность: Dirichlet вокруг базовых весов; ранги и совпадение верхних 10%
    rng = np.random.default_rng(C.SEED)
    sensitivity = {}
    n_cells = len(grid)
    top_n = max(1, int(n_cells * .1))
    for scenario in ('existing', 'project'):
        norm = norm_by_scenario[scenario]
        sensitivity[scenario] = {}
        for mode, weights in WEIGHTS.items():
            base_score, _ = weighted_scores(norm, weights)
            base_top = set(np.argsort(np.nan_to_num(base_score, nan=-1))[-top_n:])
            corrs, overlaps = [], []
            alpha = np.array([weights[k] for k in INDICATORS]) * 30 + .5
            for _ in range(60):
                w_rand = rng.dirichlet(alpha)
                w_dict = dict(zip(INDICATORS, w_rand))
                sc, _ = weighted_scores(norm, w_dict)
                ok = np.isfinite(base_score) & np.isfinite(sc)
                if ok.sum() > 2:
                    corrs.append(float(spearmanr(base_score[ok], sc[ok]).statistic))
                top = set(np.argsort(np.nan_to_num(sc, nan=-1))[-top_n:])
                overlaps.append(len(base_top & top) / top_n)
            sensitivity[scenario][mode] = {
                'simulations': len(corrs),
                'spearman_median': round(float(np.median(corrs)), 3),
                'spearman_p05': round(float(np.percentile(corrs, 5)), 3),
                'top10_overlap_median': round(float(np.median(overlaps)), 3),
                'top10_overlap_p05': round(float(np.percentile(overlaps, 5)), 3),
            }

    C.write_geojson(grid, C.AN_DIR / 'development_potential.geojson',
                    source='архив + web/data; OSM-контуры поселений', scenario='existing+project',
                    method='сетка 100м; NetworkX + GeoPandas; min-max 2–98%; взвешенная сумма с перенормировкой имеющихся критериев',
                    limitations='Индекс НЕ является разрешением на строительство; часть показателей евклидова; неполные данные маркируются weight_coverage.')
    out = {
        'cell_size_m': CELL, 'cells': len(grid), 'indicators': INDICATORS, 'weights': WEIGHTS,
        'normalization': 'min-max по 2–98 перцентилям; расстояния инвертированы; density прямой',
        'missing_data': 'по ячейке веса доступных критериев перенормируются, NaN не заменяется нулём',
        'sensitivity': sensitivity,
        'method': '60 Dirichlet-симуляций на режим/сценарий, alpha=30*w+0.5, seed=42; Spearman и top-10% overlap',
        'limitations': 'Потенциал не равен юридической/технической возможности строительства.',
    }
    C.write_json(out, C.IND_DIR / 'development_potential.json')
    print('готово за', round(time.time() - t0), 'с')
    print(sensitivity)


if __name__ == '__main__':
    main()
