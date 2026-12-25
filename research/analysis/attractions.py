# -*- coding: utf-8 -*-
"""Пространственный анализ туристических точек притяжения: KDE, DBSCAN, зоны влияния,
пространственная роль проектных аттракторов.

Библиотеки: scipy (gaussian_kde), scikit-learn (DBSCAN), GeoPandas, Shapely.
Для сопоставимости сценариев KDE считается на единой сетке с единой цветовой шкалой;
ширина ядра — правило Скотта, анализ чувствительности на 0.5x/2x.
"""
from __future__ import annotations

import sys
import pathlib
import time

import geopandas as gpd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats
from scipy.spatial import Voronoi
from shapely.geometry import MultiPoint, Point, Polygon
from shapely.ops import unary_union
from sklearn.cluster import DBSCAN

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import common as C

plt.rcParams['font.family'] = ['DejaVu Sans']

GRID_CELL = 250.0          # м, единая сетка KDE
BANDWIDTHS = [0.5, 1.0, 2.0]  # доли от правила Скотта (чувствительность)
EPS_LIST = [400, 600, 800, 1000, 1200]  # м, чувствительность DBSCAN
MIN_SAMPLES = 2


def kde_grid(points: np.ndarray, grid: np.ndarray, bandwidth_scale: float = 1.0):
    """KDE scipy.stats.gaussian_kde на заданной сетке; возвращает плотность (объектов/км²).
    Масштаб сетки: grid в метрах."""
    if len(points) < 4:
        return np.zeros(len(grid))
    kde = stats.gaussian_kde(points.T, bw_method=bandwidth_scale)
    dens = kde(grid.T) * len(points) * 1e6  # оценка числа объектов в км²
    return dens


def common_grid(boundary_pad: gpd.GeoDataFrame, cell: float = GRID_CELL):
    """Единая прямоугольная сетка (центры ячеек) в пределах буфера территории."""
    minx, miny, maxx, maxy = boundary_pad.total_bounds
    xs = np.arange(minx + cell / 2, maxx, cell)
    ys = np.arange(miny + cell / 2, maxy, cell)
    X, Y = np.meshgrid(xs, ys)
    return np.column_stack([X.ravel(), Y.ravel()])


def run_kde():
    att_e = C.attractions('existing')
    att_p = C.attractions('project')
    bnd = gpd.GeoDataFrame(geometry=[C.municipalities().unary_union.buffer(1500)],
                           crs=C.METRIC_CRS)
    grid = common_grid(bnd)
    # маска ячеек в пределах территории (+1.5 км буфер для отображения)
    poly = bnd.geometry.iloc[0]
    inside = np.array([poly.contains(Point(p)) for p in grid])
    pts_e = np.array([[p.x, p.y] for p in att_e.geometry])
    pts_p = np.array([[p.x, p.y] for p in att_p.geometry])

    scott_e = stats.gaussian_kde(pts_e.T).scotts_factor()
    results = {'scott_factor_m': round(float(scott_e) * np.std(np.concatenate([pts_e - pts_e.mean(0), pts_p - pts_p.mean(0)])), 1),
               'grid_cell_m': GRID_CELL,
               'sensitivity': {}}
    # основная шкала — правило Скотта на объединённых точках для единой шкалы цвета
    allpts = np.vstack([pts_e, pts_p])
    kde_all = stats.gaussian_kde(allpts.T)
    bw_base = float(kde_all.scotts_factor()) * float(np.mean(np.std(allpts, axis=0)))
    layers = {}
    vmax = 0.0
    for tag, pts in [('existing', pts_e), ('project', pts_p)]:
        d = kde_grid(pts, grid, bandwidth_scale=1.0)
        vmax = max(vmax, float(d.max()))
        layers[tag] = d
    for scale in BANDWIDTHS:
        results['sensitivity'][f'x{scale}'] = {
            'existing_max_per_km2': round(float(kde_grid(pts_e, grid, scale).max()), 2),
            'project_max_per_km2': round(float(kde_grid(pts_p, grid, scale).max()), 2),
        }
    g = gpd.GeoDataFrame({
        'kde_existing': np.round(layers['existing'], 4),
        'kde_project': np.round(layers['project'], 4),
        'inside': inside,
    }, geometry=[Point(p) for p in grid], crs=C.METRIC_CRS)
    g = g[g['inside'] & ((g.kde_existing > 0.001) | (g.kde_project > 0.001))].copy()
    C.write_geojson(g, C.AN_DIR / 'kde_attractions.geojson',
                    source='web/data/attractions_*.geojson', scenario='existing+project',
                    method=('scipy.stats.gaussian_kde, правило Скотта; ширина ядра '
                            f'~{bw_base:.0f} м; единая сетка {GRID_CELL:.0f} м; плотность в объектах/км²'),
                    limitations='Ядерная оценка сглаживает и продлевает значения за границы данных; не прогноз посещаемости.')
    results['bandwidth_base_m'] = round(bw_base, 1)
    results['vmax_per_km2'] = round(vmax, 2)
    return results


def run_dbscan():
    out = {'min_samples': MIN_SAMPLES, 'sensitivity': [], 'scenarios': {}}
    hulls_all = []
    for tag in ('existing', 'project'):
        att = C.attractions(tag)
        pts = np.array([[p.x, p.y] for p in att.geometry])
        labels_best = None
        best = None
        sens = []
        for eps in EPS_LIST:
            lab = DBSCAN(eps=eps, min_samples=MIN_SAMPLES).fit_predict(pts)
            ncl = len(set(lab)) - (1 if -1 in lab else 0)
            noise = int(np.sum(lab == -1))
            sens.append({'eps_m': eps, 'clusters': ncl, 'noise_objects': noise})
            if best is None or ncl > best[0]:
                best = (ncl, eps, lab)
        labels_best = best[2]
        att = att.copy()
        att['cluster'] = labels_best
        eps_used = best[1]
        rows = []
        for cl in sorted(set(labels_best) - {-1}):
            sub = att[att.cluster == cl]
            pts_c = np.array([[p.x, p.y] for p in sub.geometry])
            hull = MultiPoint([Point(p) for p in pts_c]).convex_hull
            # кластер приписывается поселению по большинству объектов
            maj = sub['settlement'].mode().iloc[0] if sub['settlement'].notna().any() else None
            rows.append({'cluster': int(cl), 'n_objects': len(sub),
                         'settlement': maj, 'geometry': hull,
                         'objects': '; '.join(sub['name'].tolist())})
        gh = gpd.GeoDataFrame(rows, geometry='geometry', crs=C.METRIC_CRS) if rows else \
            gpd.GeoDataFrame(columns=['cluster', 'n_objects', 'settlement', 'objects', 'geometry'],
                             geometry='geometry', crs=C.METRIC_CRS)
        gh['scenario'] = tag
        gh['eps_m'] = eps_used
        hulls_all.append(gh)
        noise = att[att.cluster == -1]
        out['scenarios'][tag] = {
            'eps_m': eps_used,
            'clusters': int(len(gh)),
            'objects_total': int(len(att)),
            'noise_objects': int(len(noise)),
            'noise_names': noise['name'].tolist(),
            'cluster_sizes': gh['n_objects'].tolist() if len(gh) else [],
        }
        out['sensitivity'].append({'scenario': tag, 'by_eps': sens})
    hulls = pd.concat(hulls_all, ignore_index=True)
    C.write_geojson(hulls, C.AN_DIR / 'attraction_clusters.geojson',
                    source='web/data/attractions_*.geojson', scenario='existing+project',
                    method=(f'sklearn DBSCAN, min_samples={MIN_SAMPLES}, eps выбран по максимуму '
                            'числа кластеров на сетке 400–1200 м; полигон — выпуклая оболочка'),
                    limitations='Выпуклая оболочка завышает площадь кластера; выбор eps по числу кластеров — эвристика.')
    return out, hulls


def voronoi_zones():
    """Диаграмма Вороного (евклидова) + сетевое расстояние до ближайшего аттрактора
    по зданиям; территории с низкой доступностью."""
    att = C.attractions('project')
    bnd = C.municipalities().unary_union.buffer(500)
    pts = np.array([[p.x, p.y] for p in att.geometry])
    vor = Voronoi(pts)
    polys = []
    for i, reg in enumerate(vor.point_region):
        vertices = vor.regions[reg]
        if -1 in vertices or not vertices:
            continue
        poly = Polygon(vor.vertices[vertices])
        poly = poly.intersection(bnd)
        if poly.is_empty:
            continue
        row = att.iloc[i]
        polys.append({'name': row['name'], 'settlement': row['settlement'],
                      'scenario_status': row['scenario_status'], 'geometry': poly})
    gv = gpd.GeoDataFrame(polys, geometry='geometry', crs=C.METRIC_CRS)

    # сетевые расстояния зданий до ближайшего существующего аттрактора (пеший граф)
    G = C.build_graph()
    ni = C.NetworkIndex(G, 'walk')
    att_e = C.attractions('existing')
    ap = np.array([[p.x, p.y] for p in att_e.geometry])
    ad, ai, aok = ni.snap(ap, 300)
    target_nodes = [ni.nodes[i] for i, o in zip(ai, aok) if o]
    min_d = {}
    for t in target_nodes:
        for n_, d_ in nx_single(ni.G, t).items():
            if d_ < min_d.get(n_, math.inf):
                min_d[n_] = d_
    b = C.buildings()
    bp = np.array([[p.x, p.y] for p in b.geometry.representative_point()])
    bd, bi, bok = ni.snap(bp, 300)
    b = b.copy()
    b['net_dist_to_attraction_m'] = np.nan
    for j, (d_, i_, ok_) in enumerate(zip(bd, bi, bok)):
        if ok_:
            v = min_d.get(ni.nodes[i_], math.inf)
            b.iloc[j, b.columns.get_loc('net_dist_to_attraction_m')] = v + d_ if math.isfinite(v) else np.nan
    C.write_geojson(b[['stable_id', 'settlement', 'population', 'net_dist_to_attraction_m', 'geometry']],
                    C.AN_DIR / 'buildings_attraction_distance.geojson',
                    source='архив/roads_highway.geojson + web/data/attractions_existing.geojson',
                    scenario='existing',
                    method='NetworkX Dijkstra от каждого аттрактора; min по зданиям + прямой подход <=300 м',
                    limitations='Недостижимые по сети здания — пустое значение, не ноль.')
    b['low_access'] = b['net_dist_to_attraction_m'] > 1500
    low = b.groupby('settlement')['low_access'].agg(['sum', 'size'])
    return gv, {
        'by_settlement': {k: {'low_access_buildings': int(r['sum']), 'buildings': int(r['size']),
                              'share': round(float(r['sum'] / r['size']), 3)} for k, r in low.iterrows()},
        'median_net_dist_m': round(float(b['net_dist_to_attraction_m'].median()), 1),
        'threshold_low_access_m': 1500,
    }


import math
import networkx as nx


def nx_single(G, t):
    return nx.single_source_dijkstra_path_length(G, t, weight='length_m')


def project_attractor_roles(clusters_existing: gpd.GeoDataFrame):
    """Пространственная роль каждого проектного аттрактора (по вычисленным признакам)."""
    prop = C.attractions('project')
    prop = prop[prop.scenario_status == 'proposed'].copy()
    ce = clusters_existing
    centroids = ce.geometry.centroid if len(ce) else gpd.GeoSeries([], crs=C.METRIC_CRS)
    rows = []
    for _, r in prop.iterrows():
        p = r.geometry
        d_clusters = [p.distance(c) for c in centroids] if len(centroids) else []
        d_existing = [p.distance(q) for q in C.attractions('existing').geometry]
        n_within_500 = int(sum(1 for q in C.attractions('existing').geometry if p.distance(q) <= 500))
        if len(ce) and min(d_clusters) <= 400:
            role = 'усиление существующего центра'
        elif n_within_500 >= 2:
            role = 'усиление существующего центра'
        elif len(ce) and min(d_clusters) <= 1200:
            role = 'заполнение пространственного разрыва'
        elif len(d_existing) and min(d_existing) > 1500:
            role = 'формирование нового центра'
        else:
            role = 'повышение доступности территории'
        # связь кластеров: объект ближе 800 м к двум разным существующим кластерам
        near_clusters = set()
        for i, c in enumerate(centroids):
            if p.distance(c) <= 800:
                near_clusters.add(i)
        if len(near_clusters) >= 2:
            role = 'связь между существующими кластерами'
        rows.append({'name': r['name'], 'city': r['city'], 'role': role,
                     'distance_to_nearest_existing_m': round(min(d_existing), 1) if d_existing else None,
                     'n_existing_within_500m': n_within_500,
                     'distance_to_nearest_cluster_m': round(min(d_clusters), 1) if d_clusters else None})
    return rows


def chart_kde():
    d = C.web_gdf('analytics/kde_attractions.geojson').to_crs(C.METRIC_CRS)
    fig, axes = plt.subplots(1, 2, figsize=(13, 6), sharey=True)
    vmax = max(d.kde_existing.max(), d.kde_project.max())
    for ax, col, title in [(axes[0], 'kde_existing', 'Сейчас'), (axes[1], 'kde_project', 'Проект')]:
        sc = ax.scatter(d.geometry.x, d.geometry.y, c=d[col], cmap='YlOrRd',
                        vmin=0, vmax=vmax, s=14)
        ax.set_title(title)
        ax.set_aspect('equal')
        ax.axis('off')
    fig.colorbar(sc, ax=axes, shrink=0.7, label='объектов/км²')
    plt.tight_layout()
    out = C.WEB / 'img' / 'analytics'
    out.mkdir(parents=True, exist_ok=True)
    plt.savefig(out / 'kde_attractions.png', dpi=130)
    plt.close()


def main():
    t0 = time.time()
    print('KDE...')
    kde_res = run_kde()
    print('DBSCAN...')
    db_res, hulls = run_dbscan()
    print('Вороной + сетевые расстояния...')
    gv, acc = voronoi_zones()
    C.write_geojson(gv, C.AN_DIR / 'attraction_voronoi.geojson',
                    source='web/data/attractions_project (40 точек)', scenario='project',
                    method='scipy.spatial.Voronoi, обрезка контуром территории +500 м',
                    limitations='Евклидова зона влияния; не учитывает сеть и водные преграды.')
    ce = hulls[hulls.scenario == 'existing']
    roles = project_attractor_roles(ce)
    chart_kde()
    out = {'kde': kde_res, 'dbscan': db_res, 'attraction_accessibility': acc,
           'project_attractor_roles': roles,
           'sources': ['web/data/attractions_existing.geojson', 'web/data/attractions_proposed.geojson'],
           'limitations': ('Кластеры и KDE — структура размещения объектов, не посещаемость. '
                           'DBSCAN чувствителен к eps; роли аттракторов — эвристика на расстояниях.')}
    C.write_json(out, C.IND_DIR / 'attractions.json')
    print(f'готово за {time.time()-t0:.0f} с')
    print(json.dumps(roles, ensure_ascii=False, indent=1))


import json

if __name__ == '__main__':
    main()
