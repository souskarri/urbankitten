(() => {
'use strict';

const file = name => `analytics/${name}`;
const state = {
  morphologyView: 'buildings',
  networkScenario: 'existing', networkMode: 'walk', networkMinutes: 15,
  clusterScenario: 'existing', clusterView: 'dbscan',
  routeScenario: 'existing', routeMode: 'walk', routeStart: 'novaya', routeHours: 1,
  socialScenario: 'existing', socialView: 'deficit', socialSettlement: 'all',
  potentialScenario: 'existing', potentialPreset: 'complex', potentialSettlement: 'all',
  potentialWeights: {},
  scenarioFocus: 'project'
};
const categoryNames = {
  school: 'Школы', kindergarten: 'Детские сады', polyclinic: 'Поликлиники и больницы',
  library: 'Библиотеки', museum: 'Музеи', sport: 'Спортивные объекты'
};
const indicatorNames = {
  transport: 'Транспортная близость', attraction: 'Близость аттракторов',
  social: 'Социальная доступность', density: 'Плотность застройки',
  center: 'Близость центра', lodging: 'Близость размещения', recreation: 'Рекреационные ресурсы'
};
const scenarioNames = {
  existing: 'Существующее положение', roads_only: 'Дороги и велодорожка',
  attractions_only: 'Только точки притяжения', lodging_only: 'Только размещение', project: 'Полный проект'
};
const settlementNames = {novaya: 'Новая Ладога', staraya: 'Старая Ладога', issad: 'Иссад'};
const startNames = {novaya: 'Новая Ладога — церковь Климента', staraya: 'Старая Ладога — крепость', issad: 'Иссад — Троицкая церковь'};
const palette = ['#417e73', '#bd6d56', '#6289a0', '#a38a50', '#826f92', '#7c9a64'];
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = (value, digits = 1) => value === null || value === undefined || !Number.isFinite(Number(value))
  ? 'нет данных' : new Intl.NumberFormat('ru-RU', {maximumFractionDigits: digits}).format(Number(value));
const pct = value => value === null || value === undefined ? '—' : `${fmt(100 * Number(value), 1)}%`;
const signed = (value, digits = 1) => `${Number(value) > 0 ? '+' : ''}${fmt(value, digits)}`;
let D = {};
let api = null;
let renderer = null;

function routeId() {
  return `${state.routeScenario}_${state.routeMode}_${state.routeStart}_${state.routeHours}h`;
}
function currentRoute() {
  return (D.routes?.routes || []).find(route => route.id === routeId());
}
function details(title, rows) {
  return `<div class="popup-name">${esc(title)}</div>` + rows.filter(([, value]) =>
    value !== null && value !== undefined && value !== '' && !(typeof value === 'number' && !Number.isFinite(value))
  ).map(([key, value]) => `<div><span class="popup-label">${esc(key)}</span><br>${esc(value)}</div>`).join('');
}
function popup(kind, feature) {
  const p = feature.properties || {};
  if (kind === 'morphology') return details(p.block_id || 'Квартал', [
    ['Поселение', settlementNames[p.settlement] || p.settlement], ['Морфотип', p.cluster === null ? null : `Кластер ${Number(p.cluster) + 1}`],
    ['Площадь контура, м²', fmt(p.footprint_m2)], ['Компактность IPQ', fmt(p.compactness_ipq, 3)],
    ['Вытянутость', fmt(p.elongation, 3)], ['Ориентация, °', fmt(p.orientation_deg)],
    ['До соседа, м', fmt(p.nn_distance_m)], ['Локальная плотность, зданий/км²', fmt(p.local_density_100m)]
  ]);
  if (kind === 'morphologyBlocks') return details('Квартал', [
    ['Поселение', settlementNames[p.settlement] || p.settlement], ['Зданий', p.n_buildings],
    ['Площадь, га', fmt(p.block_area_m2 / 10000, 2)], ['Застроенность', pct(p.built_ratio)],
    ['Плотность, зданий/га', fmt(p.building_density_per_ha, 2)]
  ]);
  if (kind === 'betweenness') return details('Участок дорожной сети', [
    ['Тип', p.highway], ['Длина, м', fmt(p.length_m)], ['Betweenness', fmt(p.betweenness, 5)],
    ['Нормированная центральность', fmt(p.b_norm, 3)], ['Изменение в проекте', p.betweenness_delta === undefined ? null : signed(p.betweenness_delta, 5)],
    ['Ограничение', 'Аппроксимация k=800; не фактический транспортный поток']
  ]);
  if (kind === 'isochrone') return details(p.name || 'Изохрона', [
    ['Режим', p.mode === 'car' ? 'автомобиль' : p.mode === 'bike' ? 'на велосипеде' : 'пешком'], ['Бюджет, минут', p.minutes],
    ['Исходных зон объединено', p.source_objects], ['Ограничение', 'Модельные скорости; не расписание движения']
  ]);
  if (kind === 'clusters') return details(`Кластер ${Number(p.cluster) + 1}`, [
    ['Сценарий', p.scenario === 'project' ? 'проект' : 'существующее положение'], ['Объектов', p.n_objects],
    ['DBSCAN eps, м', p.eps_m], ['Объекты', p.objects]
  ]);
  if (kind === 'voronoi') return details(p.name || 'Зона ближайшего аттрактора', [
    ['Поселение', settlementNames[p.settlement] || p.settlement], ['Статус', p.scenario_status],
    ['Метод', 'Диаграмма Вороного: евклидовы зоны, не сетевые изохроны']
  ]);
  if (kind === 'route') {
    const objects = Array.isArray(p.objects) ? p.objects.join(' → ') : '';
    return details('Оптимизированный маршрут', [
      ['Сценарий', p.scenario], ['Объектов', p.object_count], ['Длина, км', fmt(p.length_m / 1000, 2)],
      ['В пути, мин', fmt(p.travel_time_min)], ['Посещения, мин', fmt(p.visit_time_min)],
      ['Всего, мин', fmt(p.total_time_min)], ['Порядок', objects],
      ['Модель', 'OR-Tools; равная значимость объектов; открытый маршрут']
    ]);
  }
  if (kind === 'lodgingCandidate') return details(p.selected_by ? 'Теоретический оптимум' : 'Теоретический кандидат', [
    ['ID', p.candidate_id], ['Выбран моделями', p.selected_by || 'нет'], ['Доступных аттракторов', p.reachable_attractions],
    ['Среднее расстояние, м', fmt(p.mean_distance_m)], ['Максимум, м', fmt(p.max_distance_m)],
    ['В пределах 1 км', p.within_1000m], ['Статус', 'Не юридически и не технически согласованный участок']
  ]);
  if (kind === 'socialAccess') {
    const scenario = state.socialScenario;
    return details(p.stable_id || 'Здание', [
      ['Зданий в квартале', p.building_count], ['Расчётное число жителей', p.population],
      [`Дефицитных категорий — ${scenario === 'project' ? 'проект' : 'сейчас'}`, p[`deficit_count_${scenario}`]],
      ['Школа, м', fmt(p[`school_${scenario}_m`])], ['Детский сад, м', fmt(p[`kindergarten_${scenario}_m`])],
      ['Поликлиника, м', fmt(p[`polyclinic_${scenario}_m`])], ['Библиотека, м', fmt(p[`library_${scenario}_m`])],
      ['Музей, м', fmt(p[`museum_${scenario}_m`])], ['Спорт, м', fmt(p[`sport_${scenario}_m`])],
      ['Изменение среднего дефицита, проект − сейчас', p.deficit_count_project == null || p.deficit_count_existing == null ? 'нет данных' : signed(Number(p.deficit_count_project) - Number(p.deficit_count_existing), 2)],
      ['Ограничение', 'Доступность по сети; не вместимость и не фактическое пользование']
    ]);
  }
  if (kind === 'potential') return details(p.cell_id || 'Ячейка 100 м', [
    ['Поселение', p.settlement_name || settlementNames[p.settlement]],
    ['Индекс — социальный, сейчас', fmt(p.score_social_existing, 3)],
    ['Индекс — туристический, сейчас', fmt(p.score_tourism_existing, 3)],
    ['Индекс — комплексный, сейчас', fmt(p.score_complex_existing, 3)],
    ['Индекс — комплексный, проект', fmt(p.score_complex_project, 3)],
    ['Текущий пользовательский индекс', fmt(scoreForDisplay(p), 3)],
    ['Покрытие весов данными', pct(p[`weight_coverage_${state.potentialPreset}_${state.potentialScenario === 'project' ? 'project' : 'existing'}`])],
    ['Ограничение', 'Индекс не является разрешением на строительство']
  ]);
  return details('Аналитический объект', Object.entries(p).slice(0, 12));
}

const defs = {
  morphology_buildings: {file: file('buildings_morphology.geojson'), kind: 'morphology', popup: f => popup('morphology', f)},
  morphology_blocks: {file: file('blocks_morphology.geojson'), kind: 'morphologyBlocks', popup: f => popup('morphologyBlocks', f)},
  morphology_tessellation: {file: file('tessellation.geojson'), kind: 'tessellation', interactive: false, noPopup: true},
  network_existing: {file: file('network_betweenness.geojson'), kind: 'betweenness', popup: f => popup('betweenness', f)},
  network_project: {file: file('network_betweenness_project.geojson'), kind: 'betweenness', popup: f => popup('betweenness', f)},
  isochrone_walk_existing: {file: file('isochrones_settlements_walk_existing.geojson'), kind: 'isochrone', filter: f => f.properties.minutes === state.networkMinutes, popup: f => popup('isochrone', f)},
  isochrone_walk_project: {file: file('isochrones_settlements_walk_project.geojson'), kind: 'isochrone', filter: f => f.properties.minutes === state.networkMinutes, popup: f => popup('isochrone', f)},
  isochrone_car_existing: {file: file('isochrones_settlements_car_existing.geojson'), kind: 'isochrone', filter: f => f.properties.minutes === state.networkMinutes, popup: f => popup('isochrone', f)},
  isochrone_car_project: {file: file('isochrones_settlements_car_existing.geojson'), kind: 'isochrone', filter: f => f.properties.minutes === state.networkMinutes, popup: f => popup('isochrone', f)},
  isochrone_bike_existing: {file: file('isochrones_settlements_bike_existing.geojson'), kind: 'isochrone', filter: f => f.properties.minutes === state.networkMinutes, popup: f => popup('isochrone', f)},
  isochrone_bike_project: {file: file('isochrones_settlements_bike_project.geojson'), kind: 'isochrone', filter: f => f.properties.minutes === state.networkMinutes, popup: f => popup('isochrone', f)},
  kde_attractions: {file: file('kde_attractions.geojson'), kind: 'kde', interactive: false, noPopup: true},
  attraction_walk_coverage_existing: {file: file('attraction_walk_coverage_existing.geojson'), kind: 'attractionCoverage', interactive: false, noPopup: true},
  attraction_walk_coverage_project: {file: file('attraction_walk_coverage_project.geojson'), kind: 'attractionCoverage', interactive: false, noPopup: true},
  attraction_clusters_existing: {file: file('attraction_clusters.geojson'), kind: 'clusters', filter: f => f.properties.scenario === 'existing', popup: f => popup('clusters', f)},
  attraction_clusters_project: {file: file('attraction_clusters.geojson'), kind: 'clusters', filter: f => f.properties.scenario === 'project', popup: f => popup('clusters', f)},
  attraction_voronoi: {file: file('attraction_voronoi.geojson'), kind: 'voronoi', filter: f => state.clusterScenario === 'project' || f.properties.scenario_status === 'existing', popup: f => popup('voronoi', f)},
  tourist_routes: {file: file('tourist_routes.geojson'), kind: 'route', filter: f => f.properties.id === routeId(), popup: f => popup('route', f)},
  lodging_candidates: {file: file('lodging_candidate_areas.geojson'), kind: 'lodgingCandidate', popup: f => popup('lodgingCandidate', f)},
  social_access: {file: file('blocks_social_accessibility.geojson'), kind: 'socialAccess', filter: f => state.socialSettlement === 'all' || f.properties.settlement === state.socialSettlement, popup: f => popup('socialAccess', f)},
  potential_cells: {file: file('development_potential.geojson'), kind: 'potential', filter: f => state.potentialSettlement === 'all' || f.properties.settlement === state.potentialSettlement, popup: f => popup('potential', f)}
};

const labels = {
  morph0: ['Морфотип 1 — мелкие компактные здания', palette[0], 'square'],
  morph1: ['Морфотип 2 — крупные вытянутые здания', palette[1], 'square'],
  morphologyBlocks: ['Застроенность кварталов', '#729e8b', 'square'],
  tessellation: ['Ячейки морфологической тесселяции', '#9fb4ac', 'line'],
  centrality: ['Связность: низкая → высокая', 'linear-gradient(90deg,#b9c8c3,#d8b46b,#b65343)', 'gradient'],
  isochrone: ['Зоны доступности трёх поселений', '#739b9c', 'outline'],
  kdeScale: ['KDE: низкая → высокая плотность', 'linear-gradient(90deg,#d9e4dc,#8caf99,#b65f4e)', 'gradient'],
  attractionWalkCoverage: ['15 минут пешком до ближайшей точки', '#86acb0', 'square'],
  clusters: ['Группы близких объектов · контур или линия', '#bd6d56', 'outline'],
  voronoi: ['Зоны ближайшего аттрактора', '#6289a0', 'outline'],
  routeWalk: ['Пеший маршрут OR-Tools', '#b65f4e', 'line'],
  routeCar: ['Автомобильный маршрут OR-Tools', '#315f73', 'line'],
  candidates: ['Теоретические зоны кандидатов', '#a8b4af', 'square'],
  optimal: ['Оптимальная зона по моделям', '#bd6d56', 'square'],
  deficitLow: ['Средний дефицит до 2 включительно', '#6f9b7d', 'square'],
  deficitMid: ['Средний дефицит больше 2 до 4', '#d2a456', 'square'],
  deficitHigh: ['Средний дефицит больше 4', '#b65f52', 'square'],
  deltaDown: ['Средний дефицит уменьшился', '#4d8a79', 'square'],
  deltaSame: ['Средний дефицит не изменился', '#e3ece5', 'square'],
  deltaUp: ['Средний дефицит увеличился', '#b65f52', 'square'],
  distanceNear: ['Среднее расстояние ≤ 1 000 м', '#6f9b7d', 'square'],
  distanceMid: ['Среднее расстояние 1 000–1 500 м', '#d2a456', 'square'],
  distanceFar: ['Среднее расстояние более 1 500 м', '#b65f52', 'square'],
  potentialScale: ['Индекс: ниже → выше', 'linear-gradient(90deg,#e2e7dc,#91ad91,#28665e)', 'gradient'],
  potentialDelta: ['Проект − сейчас: снижение → рост', 'linear-gradient(90deg,#b65f52,#e8e7df,#36776b)', 'gradient']
};

async function load(fetchData) {
  const names = {
    networkDisplay: 'network_display_summary.json', morphology: 'morphology.json', roads: 'road_network.json', centrality: 'network_centrality_comparison.json',
    attractions: 'attractions.json', routes: 'tourist_routes.json', facility: 'facility_location.json',
    social: 'social_accessibility.json', potential: 'development_potential.json', scenarios: 'scenario_comparison.json'
  };
  const entries = await Promise.all(Object.entries(names).map(async ([key, name]) => [key, await fetchData(file(name))]));
  D = Object.fromEntries(entries);
  state.potentialWeights = {...D.potential.weights.complex};
  return D;
}

function choiceButtons(attribute, choices, current) {
  return `<div class="comparison analytics-buttons" role="group">${choices.map(([value, title]) =>
    `<button type="button" data-${attribute}="${esc(value)}" aria-pressed="${value === String(current)}">${esc(title)}</button>`).join('')}</div>`;
}
function table(headers, rows) {
  return `<div class="analytics-table-scroll"><table class="analytics-table"><thead><tr>${headers.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(row =>
    `<tr>${row.map(cell => `<td>${typeof cell === 'string' && cell.startsWith('<') ? cell : esc(cell)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function method(text) {
  return `<div class="library-tag">${esc(text)}</div>`;
}
function settlementSelect(id, current) {
  return `<label class="inline-label" for="${id}">Поселение</label><select class="story-select" id="${id}"><option value="all">Все поселения</option>${Object.entries(settlementNames).map(([key, name]) =>
    `<option value="${key}" ${key === current ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select>`;
}

function scenes() {
  const m = D.morphology;
  const settlementRows = m.by_settlement.map(row => [row.settlement, row.buildings, fmt(row.footprint_median_m2), fmt(row.orientation_circular_mean_deg), fmt(row.local_density_median_per_km2)]);
  const facilityModelNames = {p_median: 'Оптимум: средний путь (P-Median)', mclp: 'Оптимум: охват 1 км (MCLP)', p_center: 'Оптимум: до самой дальней (P-Center)'};
  const facilityRows = [
    ...D.facility.project_sites.map(site => [site.name === 'Хостел' ? 'Проектный хостел' : site.name === 'Гостиница' ? 'Проектная гостиница' : site.name, 'Участок по проекту', `${fmt(site.mean_distance_m, 0)} м`, site.within_1000m, `${fmt(site.max_distance_m, 0)} м`]),
    ...Object.entries(D.facility.optimal_sites).map(([model, site]) => [facilityModelNames[model] || model, `Зона № ${Number(site.candidate_id.replace(/^cand_/, ''))}`, `${fmt(site.mean_distance_m, 0)} м`, site.within_1000m, `${fmt(site.max_distance_m, 0)} м`])
  ];
  const scenarioRows = D.scenarios.scenarios.map(row => [scenarioNames[row.scenario], row.attractions, row.lodging_records, pct(row.share_buildings_attraction_15min)]);

  return [
    {id: 'morphology', number: 'АНАЛИТИКА · 01', mapTitle: 'Морфотипы застройки', status: 'MOMEPY', layers: ['boundary', 'morphology_buildings'], legend: ['morph0', 'morph1'], html: `
      <div class="step-index">ГЕОАНАЛИТИКА · МОРФОЛОГИЯ</div><h2>Морфотипы застройки</h2>
      <p>momepy измеряет геометрию каждого здания, ориентацию, ближайших соседей и локальную плотность. KMeans выбирает два устойчивых морфотипа: силуэт для k=2 — <strong>${fmt(m.clusters.silhouette_by_k['2'], 3)}</strong>.</p>
      <label class="inline-label">Отображение на карте</label>${choiceButtons('morph-view', [['buildings', 'Здания'], ['blocks', 'Кварталы'], ['tessellation', 'Тесселяция']], state.morphologyView)}
      ${table(['Поселение', 'Зданий', 'Медиана площади, м²', 'Ориентация, °', 'Плотность, зданий/км²'], settlementRows)}
      <p class="note">Морфотип — статистическая группа, а не типология исторической ценности. Тесселяция чувствительна к соседству геометрий; здания вне исходных кварталов не получают квартальных показателей.</p>
      ${method('momepy · scikit-learn KMeans · GeoPandas')}`},
    {id: 'network-analytics', number: 'ДОРОГИ', mapTitle: 'Связность дорожной сети', status: 'NETWORKX', layers: ['boundary', 'network_existing', 'isochrone_walk_existing'], legend: ['centrality', 'isochrone'], html: `
      
      <h2>Связность дорожной сети</h2>
      <p>Карта оценивает значимость каждой улицы для связности территории. Чем ярче и насыщеннее цвет дороги, тем больше кратчайших маршрутов через неё проходит — это главные транспортные и пешеходные артерии поселений.</p><p class="network-hint">Выберите способ передвижения и время ниже, чтобы увидеть рассчитанные зоны доступности (изохроны) для выбранных точек.</p>
      <label class="inline-label">Сценарий сети</label>${choiceButtons('network-scenario', [['existing', 'Сейчас'], ['project', 'Проект']], state.networkScenario)}
      <div class="analytics-form-grid"><label>Способ передвижения<select id="network-mode" class="story-select"><option value="walk">Пешком</option><option value="bike">На велосипеде</option><option value="car">Автомобиль</option></select></label><label>Время в пути<select id="network-minutes" class="story-select">${[5, 10, 15, 30].map(n => `<option value="${n}" ${n === state.networkMinutes ? 'selected' : ''}>${n} минут</option>`).join('')}</select></label></div>
      <div id="network-metrics"></div><p class="note">Пешеходная скорость — 5 км/ч; средняя скорость велосипедиста — 15 км/ч; автомобильные скорости — модельные по классам дорог. Направления движения и запреты поворотов не моделируются.</p>
      ${method('Анализ графа и построение изохрон — NetworkX и Shapely')}`},
    {id: 'routes', number: 'АНАЛИТИКА · 04', mapTitle: 'Оптимизированные туристические маршруты', status: 'OR-TOOLS', layers: ['boundary', 'tourist_routes', 'attraction_existing'], legend: ['routeWalk', 'attractions'], html: `
      <div class="step-index">ГЕОАНАЛИТИКА · МАРШРУТЫ</div><h2>Маршрут при заданном бюджете времени</h2>
      <p>OR-Tools максимизирует число посещаемых объектов, затем сокращает время перемещений. Все объекты имеют равную значимость; посещение занимает модельные 30 минут; возвращаться в начало не требуется.</p>
      <div class="analytics-form-grid"><label>Сценарий<select id="route-scenario" class="story-select"><option value="existing">Сейчас</option><option value="project">Проект</option></select></label><label>Режим<select id="route-mode" class="story-select"><option value="walk">Пешком</option><option value="car">Автомобиль</option></select></label><label>Начало<select id="route-start" class="story-select"></select></label><label>Бюджет<select id="route-hours" class="story-select"></select></label></div>
      <div id="route-metrics" aria-live="polite"></div><p class="note">Для автомобиля используется главная связная компонента и прямая привязка объектов до 300 м. Маршрут — результат оптимизации на модельной сети, не навигационная инструкция.</p>
      ${method('NetworkX Dijkstra · Google OR-Tools RoutingModel')}`},
    {id: 'social-complex', number: 'АНАЛИТИКА · 06', mapTitle: 'Комплексная социальная доступность', status: '6 КАТЕГОРИЙ', layers: ['boundary', 'social_access'], legend: ['deficitLow', 'deficitMid', 'deficitHigh', 'blockNoData'], html: `
      <div class="step-index">ГЕОАНАЛИТИКА · СОЦИАЛЬНАЯ ДОСТУПНОСТЬ</div><h2>Не один объект, а совокупный дефицит</h2>
      <p>Для каждого здания рассчитаны сетевые расстояния до школ, детских садов, поликлиник, библиотек, музеев и спортивных объектов. На карте показан средний по населению квартала результат. Множественный дефицит здания означает, что четыре или более категорий находятся дальше 1 000 м. Серые кварталы — нет данных.</p>
      <label class="inline-label">Сценарий</label>${choiceButtons('social-complex-scenario', [['existing', 'Сейчас'], ['project', 'Проект']], state.socialScenario)}
      <label class="inline-label" for="social-complex-view">Показатель</label><select id="social-complex-view" class="story-select"><option value="deficit">Число дефицитных категорий</option><option value="delta">Изменение: проект − сейчас</option>${Object.entries(categoryNames).map(([key, name]) => `<option value="${key}">До: ${esc(name)}</option>`).join('')}</select>
      ${settlementSelect('social-settlement', state.socialSettlement)}<div id="social-complex-metrics"></div>
      <p class="note">Близость не равна обеспеченности местами или фактическому пользованию. Исходные результаты ObjectNat для школ и детских садов сохранены без изменений и доступны в первом разделе.</p>
      ${method('NetworkX Dijkstra · порог 1 000 м')}`},

    {id: 'scenarios', number: 'СЦЕНАРИИ', mapTitle: 'Сравнение пяти сценариев', status: 'СЦЕНАРИИ', layers: ['boundary', 'attraction_existing', 'attraction_project', 'lodging_existing', 'lodging_hotel', 'lodging_hostel', 'roads', 'road_project'], legend: ['roads', 'road_project', 'attractions', 'new_attractions', 'new_lodging'], html: `
      <div class="step-index">СРАВНЕНИЕ СЦЕНАРИЕВ</div><h2>Что даёт каждое мероприятие отдельно</h2>
      <p>Сравните существующее положение, отдельные предложения и полный проект. Выберите сценарий: на карте появятся соответствующие объекты и дороги. В таблице показано число объектов и доля зданий, от которых можно дойти до точки притяжения за 15 минут по модели.</p>
      <div class="scenario-choices">${Object.entries(scenarioNames).map(([key, name]) => `<button type="button" data-scenario-focus="${key}" aria-pressed="${key === state.scenarioFocus}">${esc(name)}</button>`).join('')}</div>
      ${table(['Сценарий', 'Точки притяжения', 'Размещение', 'Здания до 15 мин пешком'], scenarioRows)}
      <div id="scenario-observation" aria-live="polite"></div>
      ${method('Сценарный расчёт пешей доступности по графу — NetworkX')}`}
  ];
}

function sceneState(scene) {
  if (scene.id === 'morphology') {
    const key = {buildings: 'morphology_buildings', blocks: 'morphology_blocks', tessellation: 'morphology_tessellation'}[state.morphologyView];
    scene.layers = ['boundary', key];
    scene.legend = state.morphologyView === 'buildings' ? ['morph0', 'morph1'] : state.morphologyView === 'blocks' ? ['morphologyBlocks'] : ['tessellation'];
  }
  if (scene.id === 'network-analytics') {
    const pedestrianProject = state.networkScenario === 'project' && state.networkMode !== 'car';
    scene.layers = ['boundary', `network_${pedestrianProject ? 'project' : 'existing'}`, `isochrone_${state.networkMode}_${state.networkScenario}`, ...(pedestrianProject ? ['cycling_project'] : [])];
    scene.legend = ['centrality', 'isochrone', ...(pedestrianProject ? ['cycling_project'] : [])];
    scene.status = state.networkScenario === 'project' ? 'ПРОЕКТ · NETWORKX' : 'СЕЙЧАС · NETWORKX';
  }
  if (scene.id === 'tourism-clusters') {
    const points = ['attraction_existing', ...(state.clusterScenario === 'project' ? ['attraction_project'] : [])];
    const analysis = state.clusterView === 'kde' ? ['kde_attractions'] : state.clusterView === 'dbscan' ? [`attraction_clusters_${state.clusterScenario}`] : ['attraction_voronoi'];
    scene.layers = [`attraction_walk_coverage_${state.clusterScenario}`, 'boundary', ...analysis, ...points];
    scene.legend = ['attractionWalkCoverage', state.clusterView === 'kde' ? 'kdeScale' : state.clusterView === 'dbscan' ? 'clusters' : 'voronoi', 'attractions', ...(state.clusterScenario === 'project' ? ['new_attractions'] : [])];
    scene.status = state.clusterScenario === 'project' ? 'ПРОЕКТ' : 'СЕЙЧАС';
  }
  if (scene.id === 'routes') {
    scene.layers = ['boundary', 'tourist_routes', 'attraction_existing', ...(state.routeScenario === 'project' ? ['attraction_project'] : [])];
    scene.legend = [state.routeMode === 'car' ? 'routeCar' : 'routeWalk', 'attractions', ...(state.routeScenario === 'project' ? ['new_attractions'] : [])];
    scene.status = `${state.routeMode === 'car' ? 'АВТО' : 'ПЕШКОМ'} · ${state.routeHours} Ч`;
  }
  if (scene.id === 'social-complex') {
    scene.status = state.socialView === 'delta' ? 'ПРОЕКТ − СЕЙЧАС' : state.socialScenario === 'project' ? 'ПРОЕКТ' : 'СЕЙЧАС';
    scene.legend = state.socialView === 'deficit' ? ['deficitLow', 'deficitMid', 'deficitHigh', 'blockNoData'] : state.socialView === 'delta' ? ['deltaDown', 'deltaSame', 'deltaUp', 'blockNoData'] : ['distanceNear', 'distanceMid', 'distanceFar', 'blockNoData'];
  }
  if (scene.id === 'potential') {
    scene.legend = [state.potentialScenario === 'delta' ? 'potentialDelta' : 'potentialScale'];
    scene.status = state.potentialScenario === 'delta' ? 'ПРОЕКТ − СЕЙЧАС' : state.potentialScenario === 'project' ? 'ПРОЕКТ' : 'СЕЙЧАС';
  }
  if (scene.id === 'scenarios') {
    const focus = state.scenarioFocus;
    const withRoads = focus === 'roads_only' || focus === 'project';
    const withAttractions = focus === 'attractions_only' || focus === 'project';
    const withLodging = focus === 'lodging_only' || focus === 'project';
    scene.layers = ['boundary', ...(withRoads ? ['roads', 'road_project', 'cycling_project'] : []), 'attraction_existing', ...(withAttractions ? ['attraction_project'] : []), 'lodging_existing', ...(withLodging ? ['lodging_hotel', 'lodging_hostel'] : [])];
    scene.legend = [...(withRoads ? ['roads', 'road_project', 'cycling_project'] : []), 'attractions', ...(withAttractions ? ['new_attractions'] : []), 'lodging', ...(withLodging ? ['new_lodging'] : [])];
    scene.status = scenarioNames[focus].toUpperCase();
  }
  return scene;
}

function sequential(value, stops = [0, .25, .5, .75, 1], colors = ['#e2e7dc', '#b9c9ad', '#91ad91', '#5e8c78', '#28665e']) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '#b9c0bb';
  const v = Number(value);
  for (let i = 0; i < stops.length; i++) if (v <= stops[i]) return colors[i];
  return colors[colors.length - 1];
}
function socialColor(p) {
  if (state.socialView === 'delta') {
    if(p.deficit_count_project==null||p.deficit_count_existing==null)return '#afb6b4';
    const delta = Number(p.deficit_count_project) - Number(p.deficit_count_existing);
    return delta < 0 ? '#4d8a79' : delta > 0 ? '#b65f52' : '#e3ece5';
  }
  if (state.socialView !== 'deficit') {
    const raw = p[`${state.socialView}_${state.socialScenario}_m`];
    const value = Number(raw);
    if (raw === null || raw === undefined || !Number.isFinite(value)) return '#afb6b4';
    return value <= 1000 ? '#6f9b7d' : value <= 1500 ? '#d2a456' : '#b65f52';
  }
  if(p[`deficit_count_${state.socialScenario}`]==null)return '#afb6b4';
  const count = Number(p[`deficit_count_${state.socialScenario}`]);
  return count <= 2 ? '#6f9b7d' : count <= 4 ? '#d2a456' : '#b65f52';
}
function weightedScore(p, scenario) {
  let numerator = 0, denominator = 0;
  for (const key of Object.keys(indicatorNames)) {
    const raw = p[`${key}_norm_${scenario}`];
    const value = Number(raw);
    const weight = Number(state.potentialWeights[key]) || 0;
    if (raw === null || raw === undefined || raw === '' || !Number.isFinite(value) || weight <= 0) continue;
    numerator += value * weight;
    denominator += weight;
  }
  return denominator > 0 ? numerator / denominator : null;
}
function scoreForDisplay(p) {
  if (state.potentialScenario === 'delta') {
    const before = weightedScore(p, 'existing'), after = weightedScore(p, 'project');
    return before === null || after === null ? null : after - before;
  }
  return weightedScore(p, state.potentialScenario);
}
function potentialColor(value) {
  if (value === null || !Number.isFinite(value)) return '#b9c0bb';
  if (state.potentialScenario === 'delta') return value <= -.05 ? '#b65f52' : value < -.005 ? '#dfaa96' : value < .005 ? '#e8e7df' : value < .05 ? '#8db5a2' : '#36776b';
  return sequential(value);
}
function style(kind, feature) {
  const p = feature.properties || {};
  if (kind === 'morphology') {
    const c = palette[Number(p.cluster)] || '#aeb8b2';
    return {color: c, weight: .35, opacity: .8, fillColor: c, fillOpacity: .78};
  }
  if (kind === 'morphologyBlocks') {
    const c = sequential(p.built_ratio, [0, .05, .15, .3, 1], ['#e4e8dd', '#b6c9ae', '#85aa8d', '#bd8b65', '#a95645']);
    return {color: c, weight: .6, fillColor: c, fillOpacity: .72};
  }
  if (kind === 'tessellation') return {color: '#9fb4ac', weight: .35, opacity: .5, fillColor: '#dfe6dd', fillOpacity: .12};
  if (kind === 'betweenness') {
    const value = Math.max(0, Math.min(1, Number(p.b_norm) || 0));
    return {color: sequential(value, [0, .1, .4, .75, 1], ['#b9c8c3', '#9fb9ae', '#d8b46b', '#cf7b58', '#a94739']), weight: .7 + value * 2.3, opacity: .55 + value * .4};
  }
  if (kind === 'isochrone') return {color: p.mode === 'car' ? '#547f91' : '#739b82', weight: .65, opacity: .5, fillColor: p.mode === 'car' ? '#7d9faf' : '#91b39a', fillOpacity: .12};
  if (kind === 'attractionCoverage') return {color:'#6e9a9e',weight:.6,opacity:.45,fillColor:'#86acb0',fillOpacity:.27};
  if (kind === 'clusters') {
    const c = palette[Number(p.cluster) % palette.length] || '#bd6d56';
    return {color: c, weight: 2, opacity: .85, fillColor: c, fillOpacity: .12};
  }
  if (kind === 'voronoi') return {color: '#6289a0', weight: .75, opacity: .6, fillColor: '#8ba8b4', fillOpacity: .055};
  if (kind === 'route') return {color: p.mode === 'car' ? '#315f73' : '#b65f4e', weight: 5, opacity: .9, lineCap: 'round', lineJoin: 'round'};
  if (kind === 'socialAccess') return {color: '#718a80', weight: .6, opacity: .75, fillColor: socialColor(p), fillOpacity: .68};
  if (kind === 'potential') return {color: potentialColor(scoreForDisplay(p)), weight: .12, opacity: .3, fillColor: potentialColor(scoreForDisplay(p)), fillOpacity: .86};
  if (kind === 'lodgingCandidate') {
    const selected = Boolean(p.selected_by);
    return {color: selected ? '#a9503e' : '#f7f5ef', weight: selected ? 2 : .5, opacity: 1, fillColor: selected ? '#fff7ef' : '#a8b4af', fillOpacity: selected ? 1 : .48};
  }
  if (kind === 'kde') {
    const value = Number(p[`kde_${state.clusterScenario}`]) || 0;
    const vmax = Number(D.attractions?.kde?.vmax_per_km2) || 1;
    const c = sequential(value / vmax, [0, .08, .3, .6, 1], ['#d9e4dc', '#b7cbb9', '#8caf99', '#c58e66', '#a94f43']);
    return {color: c, weight: 0, opacity: 0, fillColor: c, fillOpacity: .6};
  }
  return undefined;
}
function marker(kind, feature, latlng, L) {
  if (!['kde', 'socialAccess', 'lodgingCandidate'].includes(kind)) return undefined;
  if (!renderer) renderer = L.canvas({padding: .3});
  const p = feature.properties || {};
  const radius = kind === 'kde' ? 3.2 : kind === 'lodgingCandidate' ? (p.selected_by ? 8 : 3.2) : Math.min(9, 4 + Math.sqrt(Math.max(0, Number(p.population) || 0)) / 2.5);
  return L.circleMarker(latlng, {renderer, radius, ...style(kind, feature)});
}

function updatePressed(attribute, value) {
  document.querySelectorAll(`[data-${attribute}]`).forEach(button => button.setAttribute('aria-pressed', String(button.dataset[attribute.replace(/-([a-z])/g, (_, c) => c.toUpperCase())] === String(value))));
}
function updateNetworkUI() {
  const box = document.getElementById('network-metrics');
  if (!box) return;
  const before = D.roads.connectivity.walk.existing, after = D.roads.connectivity.walk.project;
  const current = state.networkMode === 'car' ? D.networkDisplay.car : state.networkMode === 'bike' ? D.networkDisplay.bike[state.networkScenario] : state.networkScenario === 'project' ? after : before;
  const effect = D.roads.project_road_efficiency_walk.all_project_roads;
  box.innerHTML = `<div class="effect-compare"><span>Узлов уличной сети<strong>${fmt(current.nodes, 0)}</strong></span><span>Изолированных фрагментов<strong>${fmt(current.components, 0)}</strong></span><span>Единый связанный каркас<strong>${pct(current.largest_component_share)}</strong></span></div>
    <div class="analytics-stat-line">Протяжённость графа: ${fmt(current.total_length_km, 1)} км · тупиковых проездов: ${fmt(current.dead_ends, 0)}</div>
    <p class="analytics-finding">${state.networkMode === 'car' ? 'Автомобильная сеть и зоны доступности одинаковы в сценариях «Сейчас» и «Проект». Синяя велодорожка не используется для движения автомобилей.' : state.networkMode === 'bike' ? 'Проектная велодорожка включена в велосипедную сеть и расчёт зон доступности.' : `Эффект проекта: <span class="change-value">6</span> новых дорожных участков и велодорожка сокращают средний путь от жилых домов до ближайших точек притяжения на <span class="change-value">${fmt(Math.abs(effect.buildings_to_attraction.mean_delta_m), 1)}</span> м и обеспечивают связь с точками притяжения по сети ещё для <span class="change-value">${fmt(effect.buildings_to_attraction.newly_covered, 0)}</span> зданий.`}</p>`;
  const mode = document.getElementById('network-mode');
  if (mode) mode.value = state.networkMode;
}
function updateClusterUI() {
  const box = document.getElementById('cluster-metrics');
  if (!box) return;
  const stats = D.attractions.dbscan.scenarios[state.clusterScenario];
  const sensitivity = D.attractions.kde.sensitivity['x1.0'][`${state.clusterScenario}_max_per_km2`];
  box.innerHTML = `<div class="effect-compare"><span>Объекты<strong>${stats.objects_total}</strong></span><span>Группы<strong>${stats.clusters}</strong></span><span>Вне групп<strong>${stats.noise_objects}</strong></span></div>
    <p class="analytics-finding">${state.clusterScenario === 'existing' ? 'Вывод для проектирования: Курган Вещего Олега, Танечкина пещера и Церковь Троицы Живоначальной не вошли в основные группы. Их можно связать с туристическими центрами пешеходными и веломаршрутами.' : 'Результат проекта: Курган Вещего Олега и Танечкина пещера вошли в туристические кластеры при проектном радиусе группировки. За пределами групп остаются три объекта; их связи с основными центрами можно развивать, в том числе с помощью веломаршрутов.'}</p>`;
}
function updateRouteControls() {
  const scenario = document.getElementById('route-scenario'), mode = document.getElementById('route-mode');
  const start = document.getElementById('route-start'), hours = document.getElementById('route-hours');
  if (!scenario || !mode || !start || !hours) return;
  scenario.value = state.routeScenario; mode.value = state.routeMode;
  if (state.routeMode === 'car') {
    state.routeStart = 'day'; state.routeHours = 8;
    start.innerHTML = '<option value="day">Старая Ладога — крепость</option>';
    hours.innerHTML = '<option value="8">8 часов</option>';
  } else {
    if (state.routeStart === 'day') state.routeStart = 'novaya';
    if (![1, 2, 4].includes(Number(state.routeHours))) state.routeHours = 1;
    start.innerHTML = Object.entries(startNames).map(([key, name]) => `<option value="${key}">${esc(name)}</option>`).join('');
    hours.innerHTML = [1, 2, 4].map(n => `<option value="${n}">${n} ${n === 1 ? 'час' : 'часа'}</option>`).join('');
  }
  start.value = state.routeStart; hours.value = String(state.routeHours);
  const route = currentRoute(), box = document.getElementById('route-metrics');
  if (!box) return;
  if (!route) {
    box.innerHTML = '<p class="note">Для такой комбинации предрасчитанного маршрута нет.</p>';
    return;
  }
  box.innerHTML = `<div class="effect-compare"><span>Объекты<strong>${route.object_count}</strong></span><span>Длина<strong>${fmt(route.length_m / 1000, 2)} км</strong></span><span>Всего<strong>${fmt(route.total_time_min, 0)} мин</strong></span></div>
    <div class="analytics-stat-line">В пути: ${fmt(route.travel_time_min)} мин · посещения: ${fmt(route.visit_time_min, 0)} мин · поселений: ${route.settlement_count}</div>
    <ol class="route-objects">${route.objects.map(name => `<li>${esc(name)}</li>`).join('')}</ol>
    ${route.object_count < 2 ? '<p class="analytics-warning">При выбранном бюджете и 30 минутах на объект оптимизатор не может добавить второй объект. Это результат модели, а не отсутствие данных, заменённое нулём.</p>' : ''}`;
}
async function refreshRoute() {
  updateRouteControls();
  if (!api || api.currentSceneId() !== 'routes') return;
  await api.refresh({invalidate: ['tourist_routes']});
  const layer = await api.getLayer('tourist_routes');
  const bounds = layer.getBounds();
  if (bounds.isValid() && window.innerWidth > 760) api.map.fitBounds(bounds.pad(.25), {maxZoom: 14});
}
function updateSocialUI() {
  const box = document.getElementById('social-complex-metrics');
  if (!box) return;
  const stats = D.social.multi_deficit;
  const before = stats.existing, after = stats.project;
  let category = '';
  if (categoryNames[state.socialView]) {
    const value = D.social.categories[state.socialView][state.socialScenario];
    category = `<div class="analytics-finding">${esc(categoryNames[state.socialView])}: ${fmt(value.within_1000m_population, 0)} жителей в пределах 1 км по расчёту; медиана расстояния — ${fmt(value.median_distance_m)} м.</div>`;
  }
  box.innerHTML = `<div class="analytics-stat-line">Здания с дефицитом ≥4 из 6 категорий: ${fmt(before.buildings, 0)} → ${fmt(after.buildings, 0)}</div>${category}`;
  const select = document.getElementById('social-complex-view');
  if (select) select.value = state.socialView;
}
function updatePotentialUI() {
  for (const key of Object.keys(indicatorNames)) {
    const input = document.getElementById(`weight-${key}`), output = document.getElementById(`weight-value-${key}`);
    if (input && document.activeElement !== input) input.value = state.potentialWeights[key];
    if (output) output.value = fmt(state.potentialWeights[key], 2);
  }
  const box = document.getElementById('potential-summary');
  if (!box) return;
  const features = (D.potentialGeo?.features || []).filter(f => state.potentialSettlement === 'all' || f.properties.settlement === state.potentialSettlement);
  const values = features.map(f => ({id: f.properties.cell_id, score: scoreForDisplay(f.properties)})).filter(x => x.score !== null && Number.isFinite(x.score));
  const top = values.length ? values.reduce((best, x) => x.score > best.score ? x : best, values[0]) : null;
  const sensitivity = D.potential.sensitivity[state.potentialScenario === 'project' ? 'project' : 'existing'][state.potentialPreset];
  box.innerHTML = `<div class="effect-compare"><span>Участки сетки с оценкой<strong>${fmt(values.length, 0)}</strong></span><span>${state.potentialScenario === 'delta' ? 'Максимальный прирост' : 'Наивысшая оценка от 0 до 1'}<strong>${top ? fmt(top.score, 3) : '—'}</strong></span><span>Код участка<strong>${top ? esc(top.id) : '—'}</strong></span></div>
    `;
}
function updateScenarioUI() {
  updatePressed('scenario-focus', state.scenarioFocus);
  document.querySelectorAll('.analytics-table tbody tr').forEach(row => {
    if (row.closest('#scenarios') && row.firstElementChild) row.classList.toggle('is-selected', row.firstElementChild.textContent === scenarioNames[state.scenarioFocus]);
  });
  const box = document.getElementById('scenario-observation');
  if (!box) return;
  const delta = D.scenarios.deltas_vs_existing.find(row => row.scenario === state.scenarioFocus);
  const row = D.scenarios.scenarios.find(item => item.scenario === state.scenarioFocus);
  if (!row) return;
  if (state.scenarioFocus === 'lodging_only') {
    box.innerHTML = `<div class="analytics-finding"><strong>Только размещение:</strong> новые гостиницы добавляют 1 100 мест, но в расчёте не меняют пешую доступность точек притяжения для жителей: изменение охвата — <span class="change-value">${signed(100 * delta.share_buildings_attraction_15min, 1)}</span> п.п., среднее расстояние — ${fmt(row.mean_building_to_attraction_m)} м.</div>`;
  } else if (state.scenarioFocus === 'project') {
    box.innerHTML = `<div class="analytics-finding"><strong>Полный проект:</strong> доля зданий в 15-минутной пешей доступности от точек притяжения вырастает до ${pct(row.share_buildings_attraction_15min)} (<span class="change-value">${signed(100 * delta.share_buildings_attraction_15min, 1)}</span> п.п.), средний путь сокращается до ${fmt(row.mean_building_to_attraction_m)} м, а количество мест размещения увеличивается более чем вдвое.</div>`;
  } else {
    box.innerHTML = `<div class="analytics-finding"><strong>${esc(scenarioNames[state.scenarioFocus])}</strong><br>От ${pct(row.share_buildings_attraction_15min)} зданий можно дойти до ближайшей точки притяжения за 15 минут по модели. Среднее расстояние — ${fmt(row.mean_building_to_attraction_m)} м.${delta ? `<br>Изменение относительно существующего положения: <span class="change-value">${signed(100 * delta.share_buildings_attraction_15min, 1)}</span> п.п.` : '<br>Это отправная точка сравнения.'}</div>`;
  }
}

function install(appApi) {
  api = appApi;
  updateNetworkUI(); updateClusterUI(); updateRouteControls(); updateSocialUI(); updatePotentialUI(); updateScenarioUI();
  const story = document.getElementById('story-content');
  story.addEventListener('click', async event => {
    const button = event.target.closest('button');
    if (!button) return;
    const data = button.dataset;
    if (data.morphView) {state.morphologyView = data.morphView; updatePressed('morph-view', state.morphologyView); if (api.currentSceneId() === 'morphology') await api.refresh();}
    if (data.networkScenario) {state.networkScenario = data.networkScenario; updatePressed('network-scenario', state.networkScenario); updateNetworkUI(); if (api.currentSceneId() === 'network-analytics') await api.refresh();}
    if (data.clusterScenario) {state.clusterScenario = data.clusterScenario; updatePressed('cluster-scenario', state.clusterScenario); updateClusterUI(); if (api.currentSceneId() === 'tourism-clusters') await api.refresh({invalidate: ['attraction_voronoi'], restyle: ['kde_attractions']});}
    if (data.clusterView) {state.clusterView = data.clusterView; updatePressed('cluster-view', state.clusterView); if (api.currentSceneId() === 'tourism-clusters') await api.refresh();}
    if (data.socialComplexScenario) {state.socialScenario = data.socialComplexScenario; updatePressed('social-complex-scenario', state.socialScenario); updateSocialUI(); if (api.currentSceneId() === 'social-complex') await api.refresh({restyle: ['social_access']});}
    if (data.potentialScenario) {state.potentialScenario = data.potentialScenario; updatePressed('potential-scenario', state.potentialScenario); updatePotentialUI(); if (api.currentSceneId() === 'potential') await api.refresh({restyle: ['potential_cells']});}
    if (data.potentialPreset) {
      state.potentialPreset = data.potentialPreset; state.potentialWeights = {...D.potential.weights[state.potentialPreset]};
      updatePressed('potential-preset', state.potentialPreset); updatePotentialUI();
      if (api.currentSceneId() === 'potential') await api.refresh({restyle: ['potential_cells']});
    }
    if (data.scenarioFocus) {state.scenarioFocus = data.scenarioFocus; updateScenarioUI(); if (api.currentSceneId() === 'scenarios') await api.refresh();}
  });
  story.addEventListener('change', async event => {
    const target = event.target;
    if (target.id === 'network-mode') state.networkMode = target.value;
    else if (target.id === 'network-minutes') state.networkMinutes = Number(target.value);
    else if (target.id === 'route-scenario') {state.routeScenario = target.value; await refreshRoute(); return;}
    else if (target.id === 'route-mode') {state.routeMode = target.value; await refreshRoute(); return;}
    else if (target.id === 'route-start') {state.routeStart = target.value; await refreshRoute(); return;}
    else if (target.id === 'route-hours') {state.routeHours = Number(target.value); await refreshRoute(); return;}
    else if (target.id === 'social-complex-view') {state.socialView = target.value; updateSocialUI(); if (api.currentSceneId() === 'social-complex') await api.refresh({restyle: ['social_access']}); return;}
    else if (target.id === 'social-settlement') {state.socialSettlement = target.value; if (api.currentSceneId() === 'social-complex') await api.refresh({invalidate: ['social_access']}); return;}
    else if (target.id === 'potential-settlement') {state.potentialSettlement = target.value; updatePotentialUI(); if (api.currentSceneId() === 'potential') await api.refresh({invalidate: ['potential_cells']}); return;}
    else return;
    if (api.currentSceneId() === 'network-analytics') {
      updateNetworkUI();
      const isoKeys = ['isochrone_walk_existing', 'isochrone_walk_project', 'isochrone_car_existing', 'isochrone_car_project', 'isochrone_bike_existing', 'isochrone_bike_project'];
      await api.refresh({invalidate: target.id === 'network-minutes' ? isoKeys : []});
    }
  });
  story.addEventListener('input', event => {
    const key = event.target.dataset.weight;
    if (!key) return;
    state.potentialWeights[key] = Number(event.target.value);
    document.getElementById(`weight-value-${key}`).value = fmt(state.potentialWeights[key], 2);
    updatePotentialUI(); api.restyle(['potential_cells']);
  });
}

function sectionFor(id, fallback) {
  return ['morphology', 'network-analytics', 'tourism-clusters', 'routes', 'lodging-optimization', 'social-complex', 'potential', 'scenarios'].includes(id) ? 'tourism-clusters' : fallback;
}

window.LadogaAnalytics = {defs, labels, load, scenes, sceneState, style, marker, install, sectionFor};
})();
