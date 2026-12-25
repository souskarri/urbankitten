# -*- coding: utf-8 -*-
"""Единый воспроизводимый запуск аналитики и сборки сайта Ладожских поселений."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = ROOT / 'analysis'
STEPS = [
    'morphology.py',
    'road_network.py',
    'network_centrality_project.py',
    'attractions.py',
    'tourist_routes.py',
    'facility_location.py',
    'social_accessibility.py',
    'development_potential.py',
    'scenario_comparison.py',
]
INDICATORS = [
    'morphology.json', 'road_network.json', 'network_centrality_comparison.json',
    'attractions.json', 'tourist_routes.json', 'facility_location.json',
    'social_accessibility.json', 'development_potential.json', 'scenario_comparison.json',
]


def run(script: Path, env: dict[str, str]) -> None:
    print(f'\n=== {script.relative_to(ROOT)} ===', flush=True)
    subprocess.run([sys.executable, str(script)], cwd=ROOT, env=env, check=True)


def sync_indicators() -> None:
    source = ROOT / 'outputs' / 'indicators' / 'analytics'
    target = ROOT / 'web' / 'data' / 'analytics'
    target.mkdir(parents=True, exist_ok=True)
    missing = [name for name in INDICATORS if not (source / name).is_file()]
    if missing:
        raise FileNotFoundError(f'Отсутствуют показатели: {missing}')
    for name in INDICATORS:
        shutil.copy2(source / name, target / name)
    print(f'Скопировано показателей в web/data/analytics: {len(INDICATORS)}', flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-only', action='store_true',
                        help='не пересчитывать аналитику; синхронизировать готовые JSON и собрать сайт')
    args = parser.parse_args()
    env = os.environ.copy()
    env.setdefault('OPENBLAS_NUM_THREADS', '1')
    env.setdefault('OMP_NUM_THREADS', '1')
    if not args.build_only:
        for name in STEPS:
            run(ANALYSIS / name, env)
    sync_indicators()
    run(ROOT / 'scripts' / 'build_web.py', env)
    run(ROOT / 'scripts' / 'build_single_html.py', env)
    print('\nАналитика, веб-данные, dist и автономный HTML готовы.', flush=True)


if __name__ == '__main__':
    main()
