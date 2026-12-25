# -*- coding: utf-8 -*-
"""Контроль связности после исправления сопряжения уровней дорог."""
import pathlib
import sys

import networkx as nx
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import common as C

G = C.build_graph()
points = C.attractions('existing').reset_index(drop=True)
for mode in ('walk', 'car'):
    ni = C.NetworkIndex(G, mode)
    H = ni.G
    components = sorted(nx.connected_components(H), key=len, reverse=True)
    print(mode, 'узлов', H.number_of_nodes(), 'рёбер', H.number_of_edges(),
          'компонент', len(components), 'крупнейшие', [len(c) for c in components[:10]])
    _, idx, ok = ni.snap(np.array([[p.x, p.y] for p in points.geometry]), 300)
    node_component = {node: i for i, comp in enumerate(components) for node in comp}
    for name in C.STARTS.values() if hasattr(C, 'STARTS') else ['Староладожская крепость']:
        match = points.index[points['name'].eq(name)].tolist()
        if match and ok[match[0]]:
            node = ni.nodes[idx[match[0]]]
            print(name, 'компонента', node_component.get(node), 'размер',
                  len(components[node_component[node]]))
    counts = {}
    for i, node_idx in enumerate(idx):
        if ok[i]:
            comp = node_component[ni.nodes[node_idx]]
            counts[comp] = counts.get(comp, 0) + 1
    print('аттракторы по компонентам', sorted(counts.items(), key=lambda x: -x[1]))
    largest_nodes = np.array([i for i, node in enumerate(ni.nodes) if node in components[0]])
    largest_xy = ni.xy[largest_nodes]
    from scipy.spatial import cKDTree
    largest_dist, largest_local = cKDTree(largest_xy).query(ni.xy[idx])
    for i, row in points.iterrows():
        nearest_comp = node_component.get(ni.nodes[idx[i]]) if ok[i] else None
        if nearest_comp != 0:
            print('вне главной компоненты:', row['name'],
                  'ближайший узел, м', round(float(ni.snap(np.array([[row.geometry.x, row.geometry.y]]), 300)[0][0]), 2),
                  'до главной компоненты, м', round(float(largest_dist[i]), 2))
