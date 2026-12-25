# -*- coding: utf-8 -*-
"""Сравнение центральности пешей сети до и после проектных дорог.
Дополнение к road_network.py; тот же алгоритм и seed для сопоставимости."""
import pathlib
import sys

import geopandas as gpd
import networkx as nx
import numpy as np
from shapely.geometry import Point

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import common as C
import road_network as RN


def key_geom(g):
    coords = list(g.coords)
    a, b = coords[0], coords[-1]
    return tuple(sorted([(round(a[0], 2), round(a[1], 2)), (round(b[0], 2), round(b[1], 2))]))


def node_centrality(include_project: bool, scenario: str):
    """Точные closeness и degree для узлов главной пешеходной компоненты."""
    G = C.build_graph(include_project_roads=include_project, include_cycling=include_project)
    ni = C.NetworkIndex(G, 'walk')
    sub = ni.G.subgraph(max(nx.connected_components(ni.G), key=len)).copy()
    closeness = nx.closeness_centrality(sub, distance='length_m', wf_improved=True)
    degree_c = nx.degree_centrality(sub)
    degrees = dict(sub.degree())
    rows = [{'scenario': scenario, 'x_m': n[0], 'y_m': n[1],
             'closeness': closeness[n], 'degree': degrees[n],
             'degree_centrality': degree_c[n], 'geometry': Point(n[0], n[1])} for n in sub]
    gdf = gpd.GeoDataFrame(rows, geometry='geometry', crs=C.METRIC_CRS)
    top = gdf.nlargest(10, 'closeness')
    summary = {
        'nodes_largest_component': len(gdf),
        'closeness_max': float(gdf.closeness.max()),
        'degree_max': int(gdf.degree.max()),
        'top_closeness': [{'x_m': float(r.x_m), 'y_m': float(r.y_m),
                           'closeness': float(r.closeness), 'degree': int(r.degree)}
                          for r in top.itertuples()],
    }
    return gdf, summary


def main():
    node_frames, node_summaries = [], {}
    for scenario, include in [('existing', False), ('project', True)]:
        print(f'центральность узлов: {scenario}', flush=True)
        frame, summary = node_centrality(include, scenario)
        node_frames.append(frame)
        node_summaries[scenario] = summary
    nodes = gpd.GeoDataFrame(__import__('pandas').concat(node_frames, ignore_index=True),
                             geometry='geometry', crs=C.METRIC_CRS)
    C.write_geojson(nodes, C.AN_DIR / 'network_node_centrality.geojson',
                    source='архив/roads_highway.geojson + scenario_roads.geojson + cycling_project.geojson',
                    scenario='existing+project',
                    method='NetworkX closeness_centrality(distance=length_m) и degree_centrality; главная пешеходная компонента',
                    limitations='Топологическая/сетевая значимость узлов, не фактический поток; сравнение внутри главной компоненты.')
    G = C.build_graph(include_project_roads=True, include_cycling=True)
    ni = C.NetworkIndex(G, 'walk')
    sub = ni.G.subgraph(max(nx.connected_components(ni.G), key=len)).copy()
    cb = RN.centrality(sub)
    p90 = cb.betweenness.quantile(.90)
    cb['b_norm'] = (cb.betweenness / p90).clip(upper=1)
    gdf = RN.edge_frame_to_gdf(cb, ni.G)
    old = gpd.read_file(C.AN_DIR / 'network_betweenness.geojson').to_crs(C.METRIC_CRS)
    old_values = {key_geom(g): v for g, v in zip(old.geometry, old.betweenness)}
    gdf['betweenness_existing'] = [old_values.get(key_geom(g)) for g in gdf.geometry]
    gdf['betweenness_delta'] = gdf['betweenness'] - gdf['betweenness_existing']
    C.write_geojson(gdf, C.AN_DIR / 'network_betweenness_project.geojson',
                    source='архив/roads_highway.geojson + scenario_roads.geojson + cycling_project.geojson', scenario='project',
                    method='NetworkX edge_betweenness k=800 seed=42 weight=length_m',
                    limitations='Аппроксимация; сравнение с existing по совпадающей геометрии; не транспортный поток.')
    matched = gdf.dropna(subset=['betweenness_existing'])
    top = matched.reindex(matched.betweenness_delta.abs().sort_values(ascending=False).index).head(20)
    rows = [{'betweenness_existing': float(r.betweenness_existing),
             'betweenness_project': float(r.betweenness),
             'delta': float(r.betweenness_delta), 'highway': r.highway,
             'length_m': float(r.length_m),
             'geometry_center': [float(r.geometry.centroid.x), float(r.geometry.centroid.y)]}
            for r in top.itertuples()]
    C.write_json({'matched_edges': len(matched),
                  'node_centrality': node_summaries,
                  'mean_delta': float(matched.betweenness_delta.mean()),
                  'median_delta': float(matched.betweenness_delta.median()),
                  'top_absolute_changes': rows,
                  'method': 'одинаковые k=800 и seed=42; сопоставление ребер по координатам концов',
                  'limitations': 'Выборочная центральность, изменения приближенные; не фактический поток.'},
                 C.IND_DIR / 'network_centrality_comparison.json')


if __name__ == '__main__':
    main()
