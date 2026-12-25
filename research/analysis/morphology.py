# -*- coding: utf-8 -*-
"""Морфологический анализ застройки Новой Ладоги, Старой Ладоги и Иссада.

Библиотеки: momepy, GeoPandas, Shapely, scikit-learn.
Признаки зданий: площадь пятна, компактность (isoperimetric quotient),
вытянутость (elongation), прямоугольность, ориентация главной оси,
расстояние до ближайшего соседа (с ограничением по поселению), этажность.
Единицы анализа доли застроенной территории — кварталы исходного слоя blocks.geojson
и морфологическая тесселяция momepy (если валидна).
Типологизация — KMeans по стандартизированным признакам, число кластеров — по силуэту.
"""
from __future__ import annotations

import sys
import pathlib
import time

import geopandas as gpd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import momepy
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from shapely.geometry import Point
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import common as C

plt.rcParams['font.family'] = ['DejaVu Sans']


def building_features(b: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Расчёт морфологических признаков зданий."""
    b = b.copy()
    b['footprint_m2'] = b.geometry.area
    b['perimeter_m'] = b.geometry.length
    b['compactness_ipq'] = b.geometry.apply(_ipq)
    b['elongation'] = momepy.elongation(b)
    b['rectangularity'] = b.geometry.apply(_rectangularity)
    b['orientation_deg'] = b.geometry.apply(_orientation)
    b['floors'] = b['number_of_floors'].fillna(1)
    b['floor_area_m2'] = b['build_floor_area']
    # расстояние до ближайшего соседа в пределах того же поселения
    b['nn_distance_m'] = np.nan
    for s, idx in b.groupby('settlement').groups.items():
        if s is None or len(idx) < 2:
            continue
        sub = b.loc[idx]
        rep = np.array([[p.x, p.y] for p in sub.geometry.representative_point()])
        tree = cKDTree(rep)
        dist, i = tree.query(rep, k=2)
        b.loc[idx, 'nn_distance_m'] = dist[:, 1]
    # локальная плотность: число соседей в радиусе 100 м / площадь круга
    b['local_density_100m'] = np.nan
    for s, idx in b.groupby('settlement').groups.items():
        if s is None or len(idx) < 2:
            continue
        sub = b.loc[idx]
        rep = np.array([[p.x, p.y] for p in sub.geometry.representative_point()])
        tree = cKDTree(rep)
        counts = tree.query_ball_point(rep, r=100)
        b.loc[idx, 'local_density_100m'] = [len(c) / (np.pi * 100 ** 2 / 1e6) for c in counts]
    return b


def _ipq(geom) -> float:
    p = geom.length
    if p <= 0:
        return np.nan
    return float(4 * np.pi * geom.area / (p * p))


def _rectangularity(geom) -> float:
    r = geom.minimum_rotated_rectangle
    if r.is_empty or r.area <= 0:
        return np.nan
    return float(geom.area / r.area)


def _orientation(geom) -> float:
    r = geom.minimum_rotated_rectangle
    if r.is_empty:
        return np.nan
    coords = list(r.exterior.coords)
    e = [np.hypot(coords[i + 1][0] - coords[i][0], coords[i + 1][1] - coords[i][1])
         for i in range(4)]
    i = int(np.argmax(e))
    dx, dy = coords[i + 1][0] - coords[i][0], coords[i + 1][1] - coords[i][1]
    ang = np.degrees(np.arctan2(dy, dx))
    if ang < 0:
        ang += 180
    return float(ang)


def tessellation_and_cell_features(b: gpd.GeoDataFrame):
    """Морфологическая тесселяция momepy; возвращает ячейки с признаками или None."""
    bl = b[~b.geometry.is_empty & b.geometry.is_valid].copy()
    bl = bl[bl.footprint_m2 > 5]
    try:
        limit = bl.geometry.unary_union.envelope.buffer(500)
        tess = momepy.morphological_tessellation(bl, clip=limit)
        tess = tess.reset_index().rename(columns={'index': 'uID'})
        tess = tess.set_index('uID')
        # площадь ячейки и доля покрытия зданием
        tess['cell_area_m2'] = tess.geometry.area
        joined = gpd.sjoin(bl[['geometry']], tess[['geometry']], how='left', predicate='intersects')
        right_key = 'index_right' if 'index_right' in joined.columns else (tess.index.name or 'index_right')
        # каждому зданию — максимальная пересекающаяся ячейка
        areas = []
        for uid, sub in joined.groupby(right_key):
            g = bl.loc[uid].geometry
            best, ba = None, -1
            for tid in sub.index:
                inter = tess.loc[tid].geometry.intersection(g).area
                if inter > ba:
                    ba, best = inter, tid
            areas.append((uid, best, ba))
        cov = pd.DataFrame(areas, columns=['uid', 'tess_id', 'bldg_area'])
        cov = cov.set_index('uid')
        bl['tess_id'] = cov['tess_id']
        bl['tess_coverage'] = cov['bldg_area'] / bl['footprint_m2']
        return bl, tess
    except Exception as e:
        print('тесселяция не построена:', e)
        return bl, None


def blocks_analysis(b: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Доля застроенной территории и плотность в кварталах исходного слоя."""
    blocks = C.source_gdf('blocks.geojson').to_crs(C.METRIC_CRS)
    blocks = blocks[blocks.geometry.is_valid & ~blocks.geometry.is_empty].copy()
    blocks['block_area_m2'] = blocks.geometry.area
    inter = gpd.sjoin(b[['footprint_m2', 'geometry']], blocks[['block_area_m2', 'geometry']],
                      how='inner', predicate='intersects')
    stats = inter.groupby('index_right').apply(
        lambda d: pd.Series({
            'built_area_m2': d.geometry.intersection(blocks.loc[d.name].geometry).area.sum(),
            'n_buildings': len(d)}), include_groups=False)
    blocks = blocks.join(stats)
    blocks['built_ratio'] = blocks['built_area_m2'] / blocks['block_area_m2']
    blocks['building_density_per_ha'] = blocks['n_buildings'] / (blocks['block_area_m2'] / 1e4)
    blocks['settlement'] = C.assign_settlement(blocks)
    return blocks


def clustering(b: gpd.GeoDataFrame):
    """KMeans-типологизация; выбор k по силуэту (k=2..6), seed фиксирован."""
    feats = ['footprint_m2', 'compactness_ipq', 'elongation', 'rectangularity',
             'nn_distance_m', 'local_density_100m', 'floors']
    d = b.dropna(subset=feats).copy()
    X = StandardScaler().fit_transform(d[feats])
    scores = {}
    best_k, best_s = None, -1
    labels_all = {}
    for k in range(2, 7):
        km = KMeans(n_clusters=k, n_init=10, random_state=C.SEED)
        lab = km.fit_predict(X)
        s = silhouette_score(X, lab)
        scores[k] = round(float(s), 3)
        labels_all[k] = lab
        if s > best_s:
            best_s, best_k = s, k
    lab = labels_all[best_k]
    d['cluster'] = lab
    b = b.join(d[['cluster']])
    # профили кластеров (медианы по стандартизированным и исходным признакам)
    prof = d.groupby('cluster')[feats].median().round(2)
    prof.index = [f'cluster_{i}' for i in prof.index]
    # пространственная однородность: доля моды кластера среди 5 ближайших соседей
    hom = []
    for s, idx in b.dropna(subset=['cluster']).groupby('settlement').groups.items():
        sub = b.loc[idx]
        rep = np.array([[p.x, p.y] for p in sub.geometry.representative_point()])
        tree = cKDTree(rep)
        _, nn = tree.query(rep, k=min(6, len(sub)))
        labs = sub['cluster'].to_numpy()
        frac = np.mean([np.mean(labs[nn[i][1:]] == labs[i]) for i in range(len(sub))])
        hom.append({'settlement': s, 'spatial_homogeneity_5nn': round(float(frac), 3)})
    return b, best_k, scores, prof, hom


def charts(b, blocks, best_k, scores):
    out = C.WEB / 'img' / 'analytics'
    out.mkdir(parents=True, exist_ok=True)
    order = ['novaya', 'staraya', 'issad']
    names = {'novaya': 'Новая Ладога', 'staraya': 'Старая Ладога', 'issad': 'Иссад'}

    def _box(ax, data, ticks, title):
        bp = ax.boxplot(data, showfliers=False,
                        tick_labels=ticks) if 'tick_labels' in plt.matplotlib.axes.Axes.boxplot.__code__.co_varnames else ax.boxplot(data, showfliers=False)
        ax.set_title(title)

    fig, axes = plt.subplots(2, 3, figsize=(15, 8))
    metrics = [('footprint_m2', 'Площадь пятна, м²'), ('nn_distance_m', 'Расстояние до соседа, м'),
               ('elongation', 'Вытянутость')]
    for j, (m, label) in enumerate(metrics):
        data = [b[b.settlement == s][m].dropna() for s in order]
        _box(axes[0, j], data, [names[s] for s in order], label)
    dsum = b.dropna(subset=['cluster'])
    piv = dsum.groupby(['settlement', 'cluster']).size().unstack(fill_value=0).reindex(order)
    piv.plot(kind='bar', ax=axes[1, 0], stacked=True)
    axes[1, 0].set_title(f'Типы застройки (k={best_k})')
    axes[1, 0].set_xlabel('')
    ks, ss = zip(*sorted(scores.items()))
    axes[1, 1].plot(ks, ss, marker='o')
    axes[1, 1].set_title('Силуэт KMeans')
    axes[1, 1].set_xlabel('k')
    bl = blocks.dropna(subset=['built_ratio'])
    data = [bl[bl.settlement == s]['built_ratio'] for s in order]
    _box(axes[1, 2], data, [names[s] for s in order], 'Доля застройки в квартале')
    plt.tight_layout()
    plt.savefig(out / 'morphology_comparison.png', dpi=130)
    plt.close()
    # роза ориентаций
    fig, axes = plt.subplots(1, 3, figsize=(15, 4), subplot_kw={'projection': 'polar'})
    for ax, s in zip(axes, order):
        ang = np.radians(b[b.settlement == s]['orientation_deg'].dropna())
        hist, edges = np.histogram(ang, bins=36, range=(0, np.pi))
        centers = (edges[:-1] + edges[1:]) / 2
        ax.bar(centers, hist, width=np.pi / 36)
        ax.set_title(names[s])
    plt.tight_layout()
    plt.savefig(out / 'morphology_orientation.png', dpi=130)
    plt.close()


def main():
    t0 = time.time()
    b = C.buildings()
    print('признаки зданий...')
    b = building_features(b)
    print('тесселяция...')
    b, tess = tessellation_and_cell_features(b)
    print('кварталы...')
    blocks = blocks_analysis(b)
    print('кластеризация...')
    b, best_k, scores, prof, hom = clustering(b)

    # выгрузка слоёв
    keep = ['stable_id', 'settlement', 'population', 'is_living', 'footprint_m2',
            'compactness_ipq', 'elongation', 'rectangularity', 'orientation_deg',
            'nn_distance_m', 'local_density_100m', 'floors', 'cluster', 'geometry']
    C.write_geojson(b[[c for c in keep if c in b.columns]],
                    C.AN_DIR / 'buildings_morphology.geojson',
                    source='архив/building_with_children.geojson + blocks.geojson', scenario='existing',
                    method='momepy elongation; isoperimetric quotient; minimum_rotated_rectangle; cKDTree neighbors',
                    limitations='Кластеры — статистические типы, не градостроительные классы. Модельное население.')
    C.write_geojson(blocks, C.AN_DIR / 'blocks_morphology.geojson',
                    source='архив/blocks.geojson', scenario='existing',
                    method='пересечение зданий и кварталов, GeoPandas sjoin',
                    limitations='43 квартала покрывают не всю территорию.')
    if tess is not None:
        tess2 = tess.copy()
        tess2['tess_id'] = tess2.index
        C.write_geojson(tess2[['tess_id', 'cell_area_m2', 'geometry']].reset_index(drop=True),
                        C.AN_DIR / 'tessellation.geojson',
                        source='архив/building_with_children.geojson', scenario='existing',
                        method='momepy.morphological_tessellation',
                        limitations='Теоретические ячейки Тиссена; не юридические единицы.')

    charts(b, blocks, best_k, scores)

    # сводные показатели по поселениям
    order = ['novaya', 'staraya', 'issad']
    names = {'novaya': 'Новая Ладога', 'staraya': 'Старая Ладога', 'issad': 'Иссад'}
    rows = []
    for s in order:
        d = b[b.settlement == s]
        rows.append({
            'settlement': names[s], 'buildings': int(len(d)),
            'footprint_median_m2': round(float(d.footprint_m2.median()), 1),
            'compactness_median': round(float(d.compactness_ipq.median()), 3),
            'elongation_median': round(float(d.elongation.median()), 3),
            'rectangularity_median': round(float(d.rectangularity.median()), 3),
            'orientation_circular_mean_deg': round(float(_circ_mean(d.orientation_deg.dropna())), 1),
            'nn_distance_median_m': round(float(d.nn_distance_m.median()), 1),
            'local_density_median_per_km2': round(float(d.local_density_100m.median()), 1),
            'floors_median': round(float(d.floors.median()), 1),
        })
    summary = {
        'by_settlement': rows,
        'clusters': {'best_k': best_k, 'silhouette_by_k': scores,
                     'profiles_median': jsonable_profiles(prof)},
        'spatial_homogeneity': hom,
        'blocks': blocks.dropna(subset=['built_ratio']).groupby('settlement').agg(
            n_blocks=('built_ratio', 'size'), median_built_ratio=('built_ratio', 'median'),
            median_density_per_ha=('building_density_per_ha', 'median')).round(3).reset_index().to_dict('records'),
        'method': ('momepy 1.0 elongation; IPQ; min-rotated-rect orientation; KMeans (StandardScaler, '
                   f'n_init=10, seed={C.SEED}); силуэт для выбора k; кварталы исходного слоя.'),
        'limitations': ('Модельное население исходного слоя; здания вне кварталов не получают '
                        'квартальный показатель; тесселяция чувствительна к соседству геометрий.'),
    }
    C.write_json(summary, C.IND_DIR / 'morphology.json')
    print(f'готово за {time.time()-t0:.0f} с, k={best_k}, силуэты {scores}')


def _circ_mean(angles: pd.Series) -> float:
    a = np.radians(angles.to_numpy() * 2)  # удвоенный угол для осевых данных
    return np.degrees(np.arctan2(np.sin(a).mean(), np.cos(a).mean())) / 2 % 180


def jsonable_profiles(prof: pd.DataFrame) -> dict:
    return {str(k): {str(c): (None if pd.isna(v) else float(v)) for c, v in row.items()}
            for k, row in prof.iterrows()}


if __name__ == '__main__':
    main()
