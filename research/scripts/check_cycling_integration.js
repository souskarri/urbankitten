const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');
const web = path.resolve(__dirname, '../web');
const read = name => JSON.parse(fs.readFileSync(path.join(web, 'data', name), 'utf8'));
const raw = {
  summary: read('summary.json'), lodging: read('lodging_scenarios.json'),
  lodgingDetails: read('lodging_scenarios_details.json'), road: read('road_length_summary.json'),
  cycling: read('cycling_project_summary.json'),
  analytics: {roads: read('analytics/road_network.json')}
};
const scenarios = read('analytics/scenario_comparison.json');
const scenario = id => scenarios.scenarios.find(x => x.scenario === id);
assert.equal(scenario('existing').components, 53);
assert.equal(scenario('roads_only').components, 45);
assert.equal(scenario('project').components, 45);
assert.equal(scenario('existing').car_8h_length_m, scenario('roads_only').car_8h_length_m);
const source = fs.readFileSync(path.join(web, 'app.js'), 'utf8');
const base = source.slice(source.indexOf('function baseScenes()'), source.indexOf('function scenes()'));
const context = {raw, Intl, zoneGroups: {}, socialAnalysisControls: () => '',
  fmt: n => n == null ? 'нет данных' : new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 1}).format(n),
  metric: (x, id) => x.find(y => y.id === id), val: n => n == null ? '—' : String(n)};
vm.createContext(context);
const scenes = vm.runInContext(base + '\nbaseScenes()', context);
const road = scenes.find(x => x.id === 'connections').html;
assert(road.includes('31,3 км'));
assert(road.includes('33,5 км'));
assert(road.includes('631'));
const ac = {window: {}, Intl, console};
vm.createContext(ac);
const code = fs.readFileSync(path.join(web, 'analytics.js'), 'utf8').replace('window.LadogaAnalytics = {defs,', 'window.LadogaAnalytics = {state,defs,');
vm.runInContext(code, ac);
const analytics = ac.window.LadogaAnalytics;
analytics.state.networkScenario = 'project';
let scene = analytics.sceneState({id: 'network-analytics', legend: []});
assert(scene.layers.includes('cycling_project') && scene.legend.includes('cycling_project'));
for (const focus of ['roads_only', 'project']) {
  analytics.state.scenarioFocus = focus;
  scene = analytics.sceneState({id: 'scenarios', legend: []});
  assert(scene.layers.includes('cycling_project') && scene.legend.includes('cycling_project'));
}
analytics.state.scenarioFocus = 'existing';
scene = analytics.sceneState({id: 'scenarios', legend: []});
assert(!scene.layers.includes('cycling_project'));
console.log('Cycling graph metrics, road summary and scenario layer switching: OK');
