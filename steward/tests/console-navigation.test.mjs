/** Console regressions exercise the shipped tool panels, camera handlers and label overlays. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const html = readFileSync(new URL('../src/steward/world/console.html', import.meta.url), 'utf8');
const viewSessionQuery = 'session=' + 'a'.repeat(32);
const cameraScript = html.slice(html.indexOf('function cameraFrame('), html.indexOf('function project('));
const script = html.slice(html.indexOf('let viewPosting ='), html.indexOf('// ------------------------------------------------------------------ refresh'));
assert.ok(script.includes('function postView()') && script.includes("vp.addEventListener('keydown'"));

test('G1 robot camera buttons stay visible in Studio and carry over the selected wrist', async () => {
  const sensors = ['head_camera', 'L_wrist_camera', 'R_wrist_camera'];
  const requests = [];
  const group = { children: [], replaceChildren(...children) { this.children = children; } };
  const mode = { value: 'image' };
  const nodes = { robotCameraChoices: group, robotCameraMode: mode, robotStudioError: {},
    vpRobotStudio: { style: {} }, robotCamList: {}, robotCamLabel: {},
    robotStudioFrame: { credentialless: true, getAttribute: () => null } };
  const context = vm.createContext({
    $: id => nodes[id], robotId: 'robot', window: { crossOriginIsolated: true }, rateMeter: () => {},
    state: { robots: { robot: { cameras: sensors } } },
    document: { createElement: () => ({
      setAttribute(name, value) { this[name] = value; }, classList: { toggle() {} },
    }) },
    api: async (_method, _path, request) => {
      requests.push(request.sensor);
      return { url: 'studio', aspect: 1 };
    },
    setText: (node, text) => { node.textContent = text; },
  });
  const section = html.slice(html.indexOf('const ROBOT_CAMERA_ORDER'), html.indexOf('function syncRobotCameraPanes'));
  vm.runInContext(section + '\nfunction refreshRobotCamera() { return syncRobotStudio(activeRobotCameras()); }', context);
  const refresh = () => vm.runInContext('refreshRobotCamera()', context);
  await refresh();
  assert.deepEqual(Array.from(group.children, button => button.value), ['all', ...sensors]);
  group.children.find(button => button.value === 'R_wrist_camera').onclick();

  mode.value = 'studio';
  await refresh();
  assert.equal(group.hidden, false);
  assert.deepEqual(Array.from(group.children, button => button.value), sensors);
  assert.equal(group.children.find(button => button.value === 'R_wrist_camera')['aria-pressed'], 'true');
  group.children.find(button => button.value === 'L_wrist_camera').onclick();
  await refresh();
  assert.equal(group.children.find(button => button.value === 'L_wrist_camera')['aria-pressed'], 'true');
  assert.deepEqual(requests, ['R_wrist_camera', 'L_wrist_camera']);
});

test('Ego object truth uses the Observer match and the geometry of a matched part', () => {
  const controls = { egoInspectorTruthNote: {}, egoInspectorTruth: {} };
  const robot = { matches: { 'e:plate': 'w:plate', 'e:drawer': 'w:cabinet/drawer' } };
  const context = vm.createContext({
    $: id => controls[id],
    robotId: 'robot',
    state: { robots: { robot },
      groundTruth: [{ id: 'w:plate', category: 'plate', center: [0, 0, 0.7], size: [0.3, 0.3, 0.03] }],
      groundTruthParts: { 'w:cabinet/drawer': { category: 'drawer', center: [1, 1, 0.6], size: [0.4, 0.4, 0.2] } } },
    NAMES: { plate: '盘子', drawer: '抽屉' },
    vec: v => v.join(', '),
    setText: (node, value) => { node.text = value; },
    setHtml: (node, markup) => { node.markup = markup; },
  });
  const esc = html.split('\n').find(line => line.startsWith('const esc = '));
  const renderer = html.slice(html.indexOf('function renderEgoInspectorTruth'), html.indexOf('function drawEgoInspectorMap'));
  vm.runInContext(`${esc}\n${renderer}\nrenderEgoInspectorTruth({ id: 'e:plate', center: [0.03, 0.04, 0.7] }, vec)`, context);
  assert.match(controls.egoInspectorTruth.markup, /盘子 · w:plate.*位置误差（3D）<\/dt><dd>5.0 cm/);
  vm.runInContext("renderEgoInspectorTruth({ id: 'e:drawer', center: [1, 1, 0.6] }, vec)", context);
  assert.match(controls.egoInspectorTruth.markup, /抽屉 · w:cabinet\/drawer/);
  vm.runInContext("renderEgoInspectorTruth({ id: 'e:unknown' }, vec)", context);
  assert.equal(controls.egoInspectorTruth.markup, '');
  assert.match(controls.egoInspectorTruthNote.text, /暂无/);
});

function episodeLoadPanel() {
  const nodes = { body: { value: 'agibot-g1' }, scenario: { value: 'phase0-shuttle' },
    load: {}, episodeLoadStatus: {}, episodeLoadError: {} };
  const requests = [];
  let resolve, reject;
  const controls = { confirmed: true, refreshBody: null };
  const context = vm.createContext({
    $: id => nodes[id],
    state: { loaded: true, appearance: 'flat',
      embodiments: { robot: { id: 'steward-bot', label: 'Steward' } } },
    bodies: [{ id: 'agibot-g1', label: 'AgiBot G1' }, { id: 'steward-bot', label: 'Steward' }],
    catalog: [],
    appearanceDraft: null, hostBody: 'steward-bot', viewKey: '',
    confirm: () => controls.confirmed,
    setText: (node, value) => { node.textContent = value; },
    loadScenarios: () => {},
    refresh: async () => {
      if (controls.refreshBody) context.state.embodiments.robot = controls.refreshBody;
      vm.runInContext('updateLoadButton()', context);
    },
    api: (...args) => {
      requests.push(args);
      return new Promise((success, fail) => { resolve = success; reject = fail; });
    },
  });
  const helpers = html.slice(html.indexOf('function bodyLabel('), html.indexOf('function fillScenarios('));
  const state = html.slice(html.indexOf('let episodeLoadingMessage'), html.indexOf('// The robot the loaded scenario'));
  const handler = html.slice(html.indexOf("$('load').onclick = async"), html.indexOf("$('reset').onclick"));
  vm.runInContext(helpers + state + handler + '\nupdateLoadButton();', context);
  return { nodes, requests, controls, render: () => vm.runInContext('updateLoadButton()', context),
    complete: () => resolve(), fail: message => reject(new Error(message)) };
}

test('imported kitchens select their PandaOmron and restore the previous body on exit', () => {
  const nodes = { body: { value: 'agibot-g1', disabled: false, dataset: {} },
    scenario: { value: 'phase0-kitchen' } };
  const available = [{ id: 'steward-bot', label: 'Steward' }, { id: 'agibot-g1', label: 'AgiBot G1' }];
  const context = vm.createContext({
    $: id => nodes[id],
    catalog: [{ name: 'robocasa365-open-cabinet', fixedBody: 'robocasa-panda-omron',
      robots: { robot: { id: 'robocasa-panda-omron', label: 'PandaOmron' } } },
      { name: 'phase0-kitchen', robots: { robot: { id: 'steward-bot' } } }],
    bodies: available,
    state: { loaded: true, embodiments: { robot: available[1] } },
    hostBody: null,
    esc: value => value,
    updateLoadButton() {},
  });
  const helpers = html.slice(html.indexOf('function bodyLabel('), html.indexOf('// Say it on the button'));
  vm.runInContext(helpers + '\nrenderBodies();', context);
  nodes.scenario.value = 'robocasa365-open-cabinet';
  vm.runInContext('renderBodies(); renderBodies();', context);
  assert.equal(nodes.body.value, 'robocasa-panda-omron');
  assert.equal(nodes.body.disabled, true);
  assert.equal(nodes.body.innerHTML, '<option value="robocasa-panda-omron">PandaOmron</option>');
  nodes.scenario.value = 'phase0-kitchen';
  vm.runInContext('renderBodies();', context);
  assert.equal(nodes.body.value, 'agibot-g1');
  assert.equal(nodes.body.disabled, false);
  assert.match(nodes.body.innerHTML, /AgiBot G1/);
  assert.doesNotMatch(nodes.body.innerHTML, /PandaOmron/);
});

test('body switching shows pending state and the loaded body from the refreshed episode', async () => {
  const { nodes, requests, controls, render, complete } = episodeLoadPanel();
  assert.equal(nodes.episodeLoadStatus.textContent, '当前运行：Steward');
  const loading = nodes.load.onclick();
  assert.equal(nodes.load.disabled, true);
  assert.match(nodes.episodeLoadStatus.textContent, /正在切换本体：AgiBot G1/);
  render();
  await nodes.load.onclick();
  assert.equal(requests.length, 1);
  assert.deepEqual([...requests[0].slice(0, 2)], ['POST', '/wca/episode']);
  assert.equal(requests[0][2].body, 'agibot-g1');
  controls.refreshBody = { id: 'agibot-g1', label: 'AgiBot G1 Omnipicker' };
  complete();
  await loading;
  assert.equal(nodes.load.disabled, false);
  assert.equal(nodes.episodeLoadStatus.textContent, '当前运行：AgiBot G1 Omnipicker');
});

test('episode load failures survive refresh and cancellation and clear on confirmed retry', async () => {
  const { nodes, requests, controls, render, fail, complete } = episodeLoadPanel();
  const loading = nodes.load.onclick();
  fail('G1 的机器人运行时启动失败');
  await loading;
  assert.equal(nodes.load.disabled, false);
  assert.equal(nodes.episodeLoadStatus.textContent, '当前运行：Steward');
  render();
  controls.confirmed = false;
  await nodes.load.onclick();
  assert.equal(requests.length, 1);
  assert.equal(nodes.episodeLoadError.textContent, '加载失败：G1 的机器人运行时启动失败');
  controls.confirmed = true;
  nodes.body.value = 'steward-bot';
  const retry = nodes.load.onclick();
  assert.match(nodes.episodeLoadStatus.textContent, /正在加载场景：phase0-shuttle/);
  assert.equal(nodes.episodeLoadError.textContent, '');
  complete();
  await retry;
  assert.equal(nodes.load.disabled, false);
});

function robotToolPanel() {
  const controls = Object.fromEntries(Array.from(html.matchAll(/ id="([^"]+)"/g), ([, id]) => [id, {}]));
  for (const node of Object.values(controls)) {
    node.querySelectorAll = () => [];
    node.querySelector = () => null;
  }
  const robot = {
    available: true, profile: 'ego',
    plan: { body: 'xlerobot', availableSkills: ['pick', 'place', 'look_around'],
      availableS0Tools: { body_set_pose: 'control', ego_gripper_pose: 'read' } },
    sessionTools: null, sessionSkills: null, sessionS0Tools: null, savedCapabilities: [],
  };
  const state = { loaded: true, robots: { robot: { embodiment: { id: 'xlerobot', label: 'XLeRobot' } } },
    holding: { robot: { graspMode: 'contact' } } };
  const context = vm.createContext({
    $: id => controls[id], state, robotToolChat: robot,
    setText: (node, text) => { node.text = text; },
    setHtml: (node, markup) => { node.markup = markup; },
  });
  const esc = html.split('\n').find(line => line.startsWith('const esc = '));
  const renderer = html.slice(html.indexOf('const S1_SKILLS'), html.indexOf('let promptSession'));
  vm.runInContext(esc + '\n' + renderer, context);
  function render() { vm.runInContext('renderSessionSkills()', context); }
  return { robot, controls, state, render };
}

test('the robot tools panel orders S2, S1 and S0 and initially expands S1 only', () => {
  const groups = Array.from(html.matchAll(/<details class="tool-group" id="([^"]+)"([^>]*)>/g));
  assert.deepEqual(groups.map(([, id, flags]) => [id, /\bopen\b/.test(flags)]),
    [['capabilityGroup', false], ['skillGroup', true], ['directGroup', false]]);
  for (const id of ['capabilityInterfaces', 'perceptionGroup', 'unavailableGroup', 'supportGroup']) {
    const attributes = html.match(new RegExp('<details\\b[^>]*\\bid="' + id + '"([^>]*)>'))?.[1];
    assert.notEqual(attributes, undefined, id);
    assert.doesNotMatch(attributes, /\bopen\b/, id);
  }
  assert.ok(html.indexOf('id="skillOptions"') < html.indexOf('id="perceptionGroup"'));
  assert.ok(html.indexOf('id="savedCapabilities"') < html.indexOf('id="capabilityInterfaces"'));
  assert.ok(html.indexOf('id="policyGroup"') > html.indexOf('id="skillGroup"'));
  assert.ok(html.indexOf('id="policyGroup"') < html.indexOf('id="directGroup"'));
});

test('the body preview shows skill cards with ordered interface reference and distinct S0 groups', () => {
  const { controls, robot, state, render } = robotToolPanel();
  robot.savedCapabilities = [{ name: 'move_cup', layer: 'recipe', status: 'verified' }];
  render();
  assert.match(controls.sessionSkillNote.text, /预览/);
  assert.match(controls.toolInvocation.text, /待确认/);
  assert.match(controls.savedCapabilities.markup, /move_cup/);
  assert.match(controls.capabilityNote.text, /权限待确认/);
  assert.doesNotMatch(controls.capabilityTools.markup, /capability_get/);
  assert.match(controls.perceptionTools.markup, /<code>ego_state<\/code>/);
  assert.doesNotMatch(controls.perceptionTools.markup, /ego_explore|ego_predict|skill_run/);
  const skills = controls.skillOptions.markup;
  assert.match(skills, /data-disclosure="pick".*抓取/s);
  assert.match(skills, /<code>ego_predict<\/code>[\s\S]*<code>target<\/code>[\s\S]*<code>skill_run<\/code>[\s\S]*<code>receipt<\/code>/);
  assert.match(skills, /data-disclosure="place".*放置/s);
  assert.match(skills, /data-disclosure="look_around".*<code>ego_explore<\/code>/s);
  assert.doesNotMatch(skills, /技能选项|仅可预测|可执行/);
  assert.match(controls.directTools.markup, /<code>body_set_pose<\/code>/);
  assert.match(controls.feedbackTools.markup, /<code>ego_gripper_pose<\/code>/);

  state.robots.robot.embodiment = { id: 'agibot-g1', label: 'AgiBot G1' };
  robot.plan = { body: 'agibot-g1', availableSkills: [],
    availableS0Tools: { body_set_lift: 'control', body_execute_rab_actions: 'control' } };
  render();
  assert.match(controls.directTools.markup, /<code>body_set_lift<\/code>/);
  assert.match(controls.directTools.markup, /<code>body_execute_rab_actions<\/code>/);
  assert.doesNotMatch(controls.directTools.markup, /body_set_pose/);
});

test('reported skills replace the preview, while common and support tools are listed once', () => {
  const { controls, robot, render } = robotToolPanel();
  robot.plan.availableS0Tools = { ego_capture_cameras: 'read', ego_gripper_pose: 'read', body_future_sensor: 'read' };
  robot.sessionTools = ['ego_capture_cameras', 'ego_gripper_pose', 'body_future_sensor', 'ego_predict',
    'skill_run', 'skill_status', 'run_code', 'capability_get', 'reflect', 'tool_<unsafe>', 'ego_capture_cameras'];
  robot.sessionS0Tools = Object.keys(robot.plan.availableS0Tools).map(name => ({ name, enabled: true }));
  robot.sessionSkills = ['place'];
  robot.savedCapabilities = [{ name: 'move_apple', layer: 'recipe', status: 'verified',
    description: '移动苹果 <test>', requires: '苹果可见', ensures: '苹果在柜面上',
    tools: ['ego_predict', 'skill_run'], skills: ['pick', 'place'] }];
  render();
  assert.match(controls.sessionSkillNote.text, /当前会话/);
  assert.match(controls.toolInvocation.text, /run_code.*tools\.<工具名>/);
  assert.match(controls.perceptionTools.markup, /<code>ego_capture_cameras<\/code>/);
  assert.equal(controls.perceptionCount.text, '1 项');
  assert.doesNotMatch(controls.perceptionTools.markup, /<code>(ego_state|ego_verify_placement|ego_predict|skill_run|skill_status)<\/code>/);
  assert.match(controls.feedbackTools.markup, /<code>ego_gripper_pose<\/code>/);
  assert.match(controls.feedbackTools.markup, /<code>body_future_sensor<\/code>/);
  assert.doesNotMatch(controls.feedbackTools.markup, /ego_capture_cameras/);
  assert.match(controls.skillOptions.markup, /data-disclosure="place"/);
  assert.doesNotMatch(controls.skillOptions.markup, /data-disclosure="pick"|仅可预测/);
  assert.match(controls.capabilityTools.markup, /<code>capability_get<\/code>/);
  assert.doesNotMatch(controls.capabilityTools.markup, /<code>(?:capability_(?:list|save|delete)|run_code|tool_&lt;unsafe&gt;)<\/code>/);
  assert.match(controls.supportTools.markup, /<code>reflect<\/code>/);
  assert.match(controls.supportTools.markup, /<code>tool_&lt;unsafe&gt;<\/code>/);
  assert.doesNotMatch(controls.supportTools.markup, /<unsafe>|capability_get|run_code/);
  assert.match(controls.savedCapabilities.markup, /move_apple/);
  assert.match(controls.savedCapabilities.markup, /移动苹果 &lt;test&gt;/);
});

test('the reported provider classifies a new perception tool and describes the native call mode', () => {
  const { controls, robot, render } = robotToolPanel();
  robot.sessionTools = ['future_camera_probe'];
  robot.sessionToolGroups = { future_camera_probe: 'perception' };
  robot.sessionToolInvocation = 'native';
  render();
  assert.match(controls.perceptionTools.markup, /future_camera_probe/);
  assert.doesNotMatch(controls.supportTools.markup, /future_camera_probe/);
  assert.match(controls.toolInvocation.text, /直接按工具名调用/);
});

test('S2 program summaries show the stored version, layer and status and expand to show parameters and dependencies', () => {
  const { controls, robot, render } = robotToolPanel();
  robot.savedCapabilities = [{ name: 'move_<cup>', layer: 'skill', version: 2, status: 'candidate',
    parameters: { '<target>': '杯子 <ID>' }, description: '整理茶几', requires: '能看到杯子',
    ensures: '杯子已释放', tools: ['ego_predict', 'skill_run'], skills: ['pick', 'place'] },
  { name: 'serve_guest', layer: 'recipe', status: 'verified', description: '整理招待区', tools: [] }];
  robot.sessionTools = ['run_code', 'ego_predict', 'skill_run', 'capability_list', 'capability_get',
    'capability_save', 'capability_delete', 'capability_get'];
  robot.sessionPredictionSkills = ['pick', 'place'];
  render();
  assert.equal(controls.capabilityCount.text, '2 项');
  const entries = Array.from(controls.savedCapabilities.markup.matchAll(/<details\b[^>]*>\s*<summary\b[^>]*>([\s\S]*?)<\/summary>([\s\S]*?)<\/details>/g));
  assert.equal(entries.length, 2);
  const move = entries.find(([, summary]) => summary.includes('move_&lt;cup&gt;'));
  assert.ok(move);
  for (const label of ['可复用操作', 'v2', '候选']) assert.ok(move[1].includes(label), label);
  for (const detail of ['&lt;target&gt;', '杯子 &lt;ID&gt;', '整理茶几', '能看到杯子', '杯子已释放',
    'ego_predict', 'skill_run', 'pick', 'place']) assert.ok(move[2].includes(detail), detail);
  assert.doesNotMatch(controls.savedCapabilities.markup, /<target>|<ID>|<cup>|undefined/);
  const recipe = entries.find(([, summary]) => summary.includes('serve_guest'));
  assert.ok(recipe);
  assert.match(recipe[1], /组合流程/);
  assert.match(recipe[1], /已验证/);
  assert.doesNotMatch(recipe[1], /\bv\d+/);
  for (const name of ['capability_get', 'capability_list', 'capability_save', 'capability_delete']) {
    assert.equal(controls.capabilityTools.markup.split('<code>' + name + '</code>').length - 1, 1, name);
    assert.ok(!controls.supportTools.markup.includes(name), name);
  }
  assert.doesNotMatch(controls.skillOptions.markup, /move_|serve_guest/);
});

test('S2 distinguishes protected movements, readable programs, missing read permission and an empty library', () => {
  const { controls, robot, render } = robotToolPanel();
  robot.savedCapabilities = [{ name: 'place_cup', layer: 'recipe', status: 'candidate', tools: ['skill_run'] },
    { name: 'find_cup', layer: 'skill', status: 'verified', tools: ['ego_state'] }];
  robot.sessionTools = ['run_code', 'capability_get', 'ego_state', 'skill_run'];
  robot.readOnly = true;
  render();
  const cards = () => controls.savedCapabilities.markup.match(/<details\b[\s\S]*?<\/details>/g) ?? [];
  assert.match(cards().find(card => card.includes('place_cup')), /可读取 · 运动受限/);
  assert.doesNotMatch(cards().find(card => card.includes('find_cup')), /运动受限/);
  robot.readOnly = false;
  robot.sessionTools = ['run_code', 'capability_get', 'ego_state'];
  render();
  assert.match(cards().find(card => card.includes('place_cup')), /可读取 · 运动受限/);
  robot.sessionTools = [];
  render();
  assert.match(controls.savedCapabilities.markup, /place_cup/);
  assert.match(controls.capabilityNote.text, /未开放|仅供查看/);
  assert.doesNotMatch(controls.savedCapabilities.markup, /可读取|可执行/);
  assert.doesNotMatch(controls.capabilityTools.markup, /<code>capability_get<\/code>/);
  robot.available = false;
  render();
  assert.match(controls.savedCapabilities.markup, /place_cup/);
  assert.match(controls.capabilityNote.text, /权限待确认/);
  robot.available = true;
  robot.savedCapabilities = [];
  robot.sessionTools = ['run_code', 'capability_get'];
  render();
  assert.equal(controls.capabilityCount.text, '0 项');
  assert.match(controls.capabilityNote.text, /尚未保存|暂无|还没有/);
  assert.deepEqual(cards(), []);
  delete robot.savedCapabilities;
  render();
  assert.notEqual(controls.capabilityCount.text, '0 项');
  assert.doesNotMatch(controls.capabilityNote.text, /尚未保存/);
  assert.match(controls.capabilityNote.text, /未知|未上报|未提供|等待|待上报|未报告|未返回/);
});

test('motion protection keeps reference cards and read-only feedback while restricted controls explain why', () => {
  const { controls, robot, render } = robotToolPanel();
  robot.readOnly = true;
  robot.plan.availableS0Tools = { ego_gripper_pose: 'read', body_future_sensor: 'read',
    body_execute_rab_actions: 'control', body_stop: 'control' };
  robot.sessionTools = ['ego_state', 'ego_predict', 'skill_status',
    'ego_gripper_pose', 'body_future_sensor', 'body_execute_rab_actions', 'body_stop'];
  robot.sessionSkills = [];
  robot.sessionPredictionSkills = ['pick'];
  robot.sessionS0Tools = [
    { name: 'ego_gripper_pose', enabled: true }, { name: 'body_execute_rab_actions', enabled: false },
    { name: 'body_stop', enabled: false },
  ];
  render();
  assert.match(controls.perceptionTools.markup, /<code>ego_state<\/code>/);
  assert.match(controls.skillOptions.markup, /data-disclosure="pick".*<code>skill_run<\/code>/s);
  assert.doesNotMatch(controls.skillOptions.markup, /仅可预测|运动保护复查/);
  assert.match(controls.feedbackTools.markup, /<code>ego_gripper_pose<\/code>/);
  assert.match(controls.feedbackTools.markup, /<code>body_future_sensor<\/code>/);
  assert.doesNotMatch(controls.directTools.markup, /body_stop|body_execute_rab_actions/);
  assert.match(controls.unavailableTools.markup, /body_stop.*运动保护复查/);
  assert.match(controls.unavailableTools.markup, /body_execute_rab_actions/);
  assert.doesNotMatch(controls.unavailableTools.markup, /ego_explore|skill_run/);
  assert.equal(controls.unavailableGroup.hidden, false);
});

test('empty reports, missing legacy details and an old body report remain distinct', () => {
  const { controls, robot, render } = robotToolPanel();
  robot.sessionTools = ['ego_predict', 'ego_state'];
  delete robot.plan.availableSkills;
  render();
  assert.match(controls.sessionSkillNote.text, /未上报/);
  assert.match(controls.perceptionTools.markup, /<code>ego_state<\/code>/);
  assert.doesNotMatch(controls.skillOptions.markup, /data-disclosure="pick"/);

  robot.sessionTools = [];
  robot.sessionSkills = [];
  robot.sessionS0Tools = [];
  render();
  assert.match(controls.sessionSkillNote.text, /空目录/);
  assert.match(controls.skillOptions.markup, /没有上报可展示的技能/);
  assert.equal(controls.supportGroup.hidden, true);
  assert.match(controls.unavailableTools.markup, /body_set_pose.*当前会话未开放/);
  assert.doesNotMatch(controls.directTools.markup, /body_set_pose/);

  robot.sessionTools = ['ego_state', 'capability_get'];
  robot.savedCapabilities = [{ name: 'from_old_body', layer: 'skill', status: 'candidate' }];
  robot.plan.body = 'other';
  render();
  assert.match(controls.sessionSkillNote.text, /等待读取当前本体/);
  assert.doesNotMatch(controls.savedCapabilities.markup, /from_old_body/);
  for (const id of ['perceptionTools', 'skillOptions', 'directTools', 'feedbackTools',
    'capabilityTools', 'supportTools', 'unavailableTools']) {
    assert.doesNotMatch(controls[id].markup, /<code>/);
  }
});

test('skill choices use the current prediction list and keep the old catalogue fallback', () => {
  const { controls, robot, render } = robotToolPanel();
  robot.sessionTools = ['ego_predict'];
  robot.sessionSkills = ['pick'];
  robot.sessionPredictionSkills = ['place', 'place'];
  render();
  assert.equal((controls.skillOptions.markup.match(/data-disclosure="place"/g) ?? []).length, 1);
  assert.doesNotMatch(controls.skillOptions.markup, /data-disclosure="pick"|仅可预测/);

  robot.sessionPredictionSkills = [];
  render();
  assert.doesNotMatch(controls.skillOptions.markup, /data-disclosure="(?:pick|place)"/);
  assert.doesNotMatch(controls.sessionSkillNote.text, /未上报/);
  robot.sessionPredictionSkills = null;
  render();
  assert.match(controls.sessionSkillNote.text, /未上报/);
  delete robot.sessionPredictionSkills;
  render();
  assert.match(controls.skillOptions.markup, /data-disclosure="pick"/);
});

test('the G1 action stream and PiPER joint control explain their registration conditions', () => {
  const { controls, robot, state, render } = robotToolPanel();
  state.robots.robot.embodiment = { id: 'agibot-g1', label: 'AgiBot G1' };
  robot.plan = { body: 'agibot-g1', availableSkills: [], availableS0Tools: { body_set_lift: 'control' } };
  robot.sessionTools = ['body_set_lift'];
  robot.sessionS0Tools = [{ name: 'body_set_lift', enabled: true }];
  for (const [issue, reason] of [['freeze_idle', /--freeze-idle/], ['timestep', /步长|50\s*ms/i]]) {
    state.robots.robot.rabTimingIssue = issue;
    render();
    assert.match(controls.unavailableTools.markup, /<code>body_execute_rab_actions<\/code>/);
    assert.match(controls.unavailableTools.markup, reason);
    assert.doesNotMatch(controls.directTools.markup, /body_execute_rab_actions/);
  }
  delete state.robots.robot.rabTimingIssue;
  render();
  assert.doesNotMatch(controls.unavailableTools.markup, /<code>body_execute_rab_actions<\/code>.*(?:--freeze-idle|50\s*ms)/i);

  state.robots.robot.embodiment = { id: 'phyagent-piper', label: 'PiPER' };
  robot.plan = { body: 'phyagent-piper', availableSkills: [], availableS0Tools: { body_set_joints: 'control' } };
  robot.sessionTools = [];
  robot.sessionS0Tools = [];
  render();
  assert.match(controls.unavailableTools.markup, /<code>body_set_joints<\/code>/);
  assert.match(controls.unavailableTools.markup, /allowDirectS0/);
  assert.doesNotMatch(controls.directTools.markup, /body_set_joints/);

  robot.sessionTools = ['body_set_joints'];
  robot.sessionS0Tools = [{ name: 'body_set_joints', enabled: true }];
  render();
  assert.match(controls.directTools.markup, /<code>body_set_joints<\/code>/);
  assert.doesNotMatch(controls.unavailableTools.markup, /body_set_joints/);
});

test('the thinking panel shows fetched capabilities and S0 encoder confirmation', () => {
  const controls = { thinkMeta: {}, thinkBody: {} };
  const context = vm.createContext({
    $: id => controls[id],
    setText: (node, text) => { node.text = text; },
    setHtml: (node, markup) => { node.markup = markup; },
    robotId: 'robot',
    state: { thinking: { robot: { entries: [{
      id: 'entry', step: 2, text: '', conclusion: ['run_code'],
      capabilities: ['puzzle_cat_task', 'spread_pieces_on_table'],
      toolCalls: [{ name: 'ego_observe', status: 'completed' }],
      capabilityCalls: [
        { name: 'capability_get', capability: 'puzzle_cat_task', status: 'completed' },
        { name: 'capability_save', capability: '<draft>', status: 'started' },
        { name: 'capability_delete', capability: 'old_recipe', status: 'failed' },
      ],
      s0Calls: [
        { name: 'body_set_lift', status: 'reached', arguments: { liftM: 0.35 },
          measuredJoints: { idx01_body_joint1: 0.34893066060287253 } },
        { name: 'body_set_joints', status: 'reached', arguments: { joint3: -0.12 },
          measuredJoints: { joint3: -0.12532341145091186 } },
        { name: 'body_set_gripper', status: 'failed', arguments: { action: '<invalid>' } },
      ],
    }] } } },
  });
  const esc = html.split('\n').find(line => line.startsWith('const esc = '));
  const thinking = html.slice(html.indexOf('const thinkingExpanded'), html.indexOf("$('thinkBody').addEventListener"));
  vm.runInContext(`${esc}\n${thinking}\nrenderThinking()`, context);
  assert.match(controls.thinkBody.markup, /后续调用：run_code/);
  assert.match(controls.thinkBody.markup, /工具调用 <code>ego_observe<\/code> · 已返回/);
  assert.match(controls.thinkBody.markup, /能力库调用 <code>capability_get<\/code> · <code>puzzle_cat_task<\/code> · 已返回/);
  assert.match(controls.thinkBody.markup, /capability_save<\/code> · <code>&lt;draft&gt;<\/code> · 已发起/);
  assert.match(controls.thinkBody.markup, /capability_delete<\/code> · <code>old_recipe<\/code> · 失败/);
  assert.match(controls.thinkBody.markup, /body_set_lift<\/code> · 已到达 · 目标 \{&quot;liftM&quot;:0\.35\}/);
  assert.match(controls.thinkBody.markup, /S0 调用 <code>body_set_joints<\/code> · 已到达/);
  assert.match(controls.thinkBody.markup, /目标 \{&quot;joint3&quot;:-0\.12\} · 编码器 \{&quot;joint3&quot;:-0\.12532341145091186\}/);
  assert.match(controls.thinkBody.markup, /body_set_gripper<\/code> · 失败 · 目标 \{&quot;action&quot;:&quot;&lt;invalid&gt;&quot;\}/);
});

test('the robot activity box shows the level, action and result of actual skill calls', () => {
  const controls = { rsSkillCalls: {} };
  assert.match(html, /id="rsHistory">\s*<div id="rsActivity"><\/div>\s*<div id="rsSkillCalls"><\/div>/);
  const context = vm.createContext({
    $: id => controls[id],
    setHtml: (node, markup) => { node.markup = markup; },
    robot: { sessionId: 'active', skillCalls: [
      { level: 'S0', tool: 'body_set_lift', action: 'control', status: 'reached', targetLiftM: 0.35,
        arguments: '{"liftM":0.35}' },
      { level: 'S1', tool: 'ego_predict', action: 'predict', status: 'infeasible', name: 'pick',
        arguments: '{"skill":"pick","target":"e:2"}' },
      { level: 'S2', tool: 'capability_get', action: 'get', status: 'completed', name: '<recipe>',
        arguments: '<safe-preview>', argumentsId: 'long-args' },
    ] },
  });
  const esc = html.split('\n').find(line => line.startsWith('const esc = '));
  const status = html.split('\n').find(line => line.startsWith('const THINKING_CALL_STATUS'));
  const skills = html.slice(html.indexOf('const ACTIVITY_SKILL_LEVELS'), html.indexOf('function renderRobotStatus'));
  vm.runInContext(`${esc}\n${status}\n${skills}\nrenderRobotSkillCalls(robot)`, context);
  assert.match(controls.rsSkillCalls.markup, /S0 直控<\/span>.*body_set_lift<\/code>.*已到达.*\{&quot;liftM&quot;:0\.35\}/);
  assert.match(controls.rsSkillCalls.markup, /S1 技能<\/span>.*预测<\/span>.*<code>pick<\/code> <code>ego_predict<\/code>.*不可行/);
  assert.match(controls.rsSkillCalls.markup, /S2 能力库<\/span>.*读取<\/span>.*<code>&lt;recipe&gt;<\/code>.*已返回/);
  assert.match(controls.rsSkillCalls.markup, /&quot;target&quot;:&quot;e:2&quot;/);
  assert.match(controls.rsSkillCalls.markup, /&lt;safe-preview&gt;…<button.*展开参数/);
  vm.runInContext('renderRobotSkillCalls({})', context);
  assert.equal(controls.rsSkillCalls.markup, '');
});

test('the operator can resume only the displayed settled protection hold', async () => {
  const controls = { motionResume: {}, motionResumeStatus: {} };
  const robot = { canRequestMotionResume: true, motion: { state: 'stopping', reason: 'protection', epoch: 'hold' } };
  const chat = { control: null };
  const requests = [];
  const context = vm.createContext({
    state: { paused: false, robots: { robot } }, robotId: 'robot', chatState: { agents: { robot: chat } },
    $: id => controls[id], setText: (node, text) => { node.text = text; },
    api: (...args) => {
      requests.push(structuredClone(args));
      robot.motion = { state: 'ready', reason: null, epoch: 'next' };
      return robot.motion;
    },
    refresh: async () => {},
  });
  vm.runInContext(html.slice(html.indexOf('let motionResumePending'), html.indexOf("$('speed').onchange"))
    + '\nrenderMotionResume()', context);
  assert.equal(controls.motionResume.hidden, false);
  assert.equal(controls.motionResume.disabled, true);
  assert.match(controls.motionResumeStatus.text, /等待本体确认停稳/);
  await controls.motionResume.onclick();
  assert.deepEqual(requests, []);
  robot.motion.state = 'held';
  chat.control = 'robot-turn';
  vm.runInContext('renderMotionResume()', context);
  assert.equal(controls.motionResume.disabled, true);
  chat.control = null;
  vm.runInContext('renderMotionResume()', context);
  assert.equal(controls.motionResume.disabled, false);
  await controls.motionResume.onclick();
  assert.deepEqual(requests, [['POST', '/console/motion/resume', { robot: 'robot', epoch: 'hold' }]]);
  assert.equal(controls.motionResume.hidden, true);
  assert.match(controls.motionResumeStatus.text, /可以重新规划/);
});

test('World and Ego labels name house objects even when their task role is unknown', () => {
  const world = { labels: [], clearRect() {} }, ego = { labels: [], clearRect() {} };
  const objects = ['table', 'sofa', 'bread'].map((category, i) => ({
    id: `e:${i + 1}`, category, role: i === 0 ? 'unknown' : category,
    center: [i * 2, 0, 0.5], size: [1, 1, 1], existence: 1,
  }));
  const groundTruth = objects.map(o => ({ ...o, id: `w:${o.category}`, role: 'object' }));
  groundTruth.push({ id: 'w:floor/floor', category: 'floor', role: 'environment' });
  const controls = {
    ovWorld: { getContext: () => world }, ovEgo: { getContext: () => ego },
    showGtLabels: { checked: true }, showEgoLabels: { checked: true },
    showSigma: { checked: false }, showError: { checked: false }, egoInspectorObject: { value: '' },
  };
  const context = vm.createContext({
    $: id => controls[id], state: { loaded: true, groundTruth, robots: { robot: { ego: { objects } } } },
    robotId: 'robot', panes: { world: { rendered: {} }, ego: { rendered: {} } },
    cameraFrame: camera => camera,
    painter: ctx => ({ text: (_point, text) => ctx.labels.push(text), flush() {} }),
  });
  vm.runInContext(html.slice(html.indexOf('const NAMES ='), html.indexOf('const RENDER_W ='))
    + html.slice(html.indexOf('const label ='), html.indexOf('// ------------------------------------------------------------------ renders')),
  context);
  vm.runInContext('drawOverlays()', context);
  const expected = JSON.parse(readFileSync(new URL('expected/console-labels.json', import.meta.url), 'utf8'));
  assert.deepEqual({ world: world.labels, ego: ego.labels }, expected);
  const scene = JSON.parse(readFileSync(new URL('../src/steward/assets/merom_house/scene.json', import.meta.url), 'utf8'));
  for (const entity of scene.entities) {
    context.category = entity.category.value;
    assert.ok(vm.runInContext('NAMES[category]', context), `missing label for ${entity.category.value}`);
  }
});

function harness(t, { azimuth = 90, fps = 10, api } = {}) {
  let now = 0, nextFrame = 0;
  const frames = new Map(), posts = [], errors = [];
  const document = new EventTarget(), window = new EventTarget();
  document.hidden = false;
  const presets = ['south', 'southeast', 'southwest', 'top'].map(name => ({
    dataset: { view: name }, classList: { remove() {}, toggle() {} },
  }));
  document.querySelectorAll = () => presets;
  const panels = Object.fromEntries(['vpWorld', 'vpEgo'].map(id => {
    const panel = new EventTarget();
    panel.focus = () => {
      if (document.activeElement !== panel) document.activeElement?.blur();
      document.activeElement = panel;
    };
    panel.blur = () => { document.activeElement = null; panel.dispatchEvent(new Event('blur')); };
    panel.closest = () => null;
    panel.setPointerCapture = () => {};
    panel.classList = { add() {}, remove() {} };
    return [id, panel];
  }));
  const context = vm.createContext({
    document, window, performance: { now: () => now },
    requestAnimationFrame: fn => { const id = ++nextFrame; frames.set(id, fn); return id; },
    cancelAnimationFrame: id => frames.delete(id),
    $: id => panels[id], rad: deg => deg * Math.PI / 180,
    view: { lookat: [0, 0, 0.5], distance: 8, azimuth, elevation: -50 },
    state: { loaded: true }, fps, RENDER_W: 1024, RENDER_H: 768, viewSessionQuery,
    panes: { world: {}, ego: {} }, drawOverlays() {},
    showError: message => errors.push(message),
    api: (...args) => { posts.push(structuredClone(args)); return api?.(...args); },
  });
  vm.runInContext(cameraScript + script, context);
  t.after(() => vm.runInContext('stopNavigation(false)', context));
  const event = (target, type, fields = {}) => {
    const e = new Event(type, { cancelable: true });
    Object.assign(e, { shiftKey: false, button: 0, pointerId: 1, ...fields });
    target.dispatchEvent(e);
    return e;
  };
  const key = (code, fields = {}, panel = panels.vpWorld) => event(panel, 'keydown', { code, ...fields });
  const step = async ms => {
    now += ms;
    const pending = [...frames.values()];
    frames.clear();
    for (const frame of pending) frame(now);
    // Flush the real postView promise and its single coalesced successor.
    await Promise.resolve(); await Promise.resolve();
  };
  const advance = async (ms, frameMs = 20) => {
    for (let elapsed = 0; elapsed < ms; elapsed += frameMs) await step(Math.min(frameMs, ms - elapsed));
  };
  return { context, panels, document, window, posts, errors, frames, key, event, step, advance,
    release: code => event(window, 'keyup', { code }),
    camera: () => JSON.parse(vm.runInContext('JSON.stringify(view)', context)),
  };
}

function close(actual, expected) { assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} != ${expected}`); }

function eye(h) { return JSON.parse(vm.runInContext('JSON.stringify(cameraFrame(view).pos)', h.context)); }

test('dragging after WASD turns in place instead of orbiting the translated target', async t => {
  for (const panelId of ['vpWorld', 'vpEgo']) {
    const h = harness(t), panel = h.panels[panelId];
    h.key('KeyD', {}, panel); await h.advance(500); h.release('KeyD');
    const position = eye(h);
    h.event(panel, 'pointerdown', { clientX: 100, clientY: 100 });
    h.event(panel, 'pointermove', { clientX: 200, clientY: 60 });
    eye(h).forEach((v, i) => close(v, position[i]));
    close(h.camera().azimuth, 55); close(h.camera().elevation, -38);
    assert.equal(h.camera().distance, 8);
    h.event(panel, 'pointerup');
  }
});

test('turning while walking retains the new position and subsequent movement follows the heading', async t => {
  const h = harness(t), panel = h.panels.vpWorld;
  h.event(panel, 'pointerdown', { clientX: 0, clientY: 0 });
  h.key('KeyW'); await h.advance(500);
  const position = eye(h);
  h.event(panel, 'pointermove', { clientX: 100, clientY: 0 });
  eye(h).forEach((v, i) => close(v, position[i]));
  await h.advance(500);
  const walked = eye(h), heading = 55 * Math.PI / 180;
  close(walked[0] - position[0], Math.cos(heading));
  close(walked[1] - position[1], Math.sin(heading));
  close(walked[2], position[2]);
  h.event(panel, 'pointermove', { clientX: 120, clientY: -20 });
  eye(h).forEach((v, i) => close(v, walked[i]));
});

test('looking above the horizon keeps the camera position and the displayed frame overlays', t => {
  const h = harness(t), panel = h.panels.vpWorld;
  const rendered = h.camera();
  h.context.panes.world.rendered = h.context.panes.ego.rendered = rendered;
  const position = eye(h);
  h.event(panel, 'pointerdown', { clientX: 0, clientY: 0 });
  h.event(panel, 'pointermove', { clientX: 0, clientY: -300 });
  close(h.camera().elevation, 40);
  eye(h).forEach((v, i) => close(v, position[i]));
  assert.equal(h.context.panes.world.rendered, rendered);
  assert.equal(h.context.panes.ego.rendered, rendered);
});

test('an interrupted drag cannot turn the camera on a later pointer move', t => {
  for (const stop of [
    h => h.event(h.panels.vpWorld, 'lostpointercapture'),
    h => h.panels.vpWorld.blur(),
    h => h.event(h.window, 'blur'),
    h => { h.document.hidden = true; h.event(h.document, 'visibilitychange'); },
  ]) {
    const h = harness(t), panel = h.panels.vpWorld;
    h.event(panel, 'pointerdown', { clientX: 0, clientY: 0 });
    h.event(panel, 'pointermove', { clientX: 100, clientY: -40 });
    stop(h);
    const before = h.camera();
    h.event(panel, 'pointermove', { clientX: 200, clientY: -80 });
    assert.deepEqual(h.camera(), before);
  }
});

test('WASD follows the view heading, keeps height and zoom, and has equal diagonal speed', async t => {
  for (const [code, x, y] of [['KeyW', 0, 2], ['KeyS', 0, -2], ['KeyA', -2, 0], ['KeyD', 2, 0]]) {
    const h = harness(t);
    assert.ok(h.key(code).defaultPrevented);
    await h.advance(1000);
    close(h.camera().lookat[0], x); close(h.camera().lookat[1], y);
    assert.equal(h.camera().lookat[2], 0.5);
    assert.equal(h.camera().distance, 8);
    assert.equal(h.camera().elevation, -50);
  }
  const rotated = harness(t, { azimuth: 0 });
  rotated.key('KeyW'); rotated.key('KeyD');
  await rotated.advance(1000);
  close(rotated.camera().lookat[0], Math.SQRT2);
  close(rotated.camera().lookat[1], -Math.SQRT2);
});

test('movement uses elapsed time, Shift accelerates, and opposing keys cancel', async t => {
  for (const frameMs of [10, 50]) {
    const h = harness(t);
    h.key('KeyW', { shiftKey: true });
    await h.advance(1000, frameMs);
    close(h.camera().lookat[1], 6);
    h.release('ShiftLeft');
    await h.advance(1000, frameMs);
    close(h.camera().lookat[1], 8);
    h.key('KeyS');
    await h.advance(1000, frameMs);
    close(h.camera().lookat[1], 8);
  }
  const delayed = harness(t);
  delayed.key('KeyW'); await delayed.step(5000);
  close(delayed.camera().lookat[1], 0.2);
});

test('release, focus loss, hidden page, Escape and page exit cancel held movement', async t => {
  for (const stop of [
    h => h.release('KeyW'), h => h.panels.vpWorld.blur(),
    h => h.event(h.window, 'blur'), h => h.key('Escape'),
    h => { h.document.hidden = true; h.event(h.document, 'visibilitychange'); },
    h => h.event(h.window, 'pagehide'),
    h => { h.context.state.loaded = false; },
  ]) {
    const h = harness(t);
    h.key('KeyW'); await h.advance(200); stop(h);
    const before = h.camera(); await h.advance(1000);
    assert.deepEqual(h.camera(), before); assert.equal(h.frames.size, 0);
    h.document.hidden = false; h.context.state.loaded = true;
    h.key('KeyW', { repeat: true }); await h.advance(200);
    assert.deepEqual(h.camera(), before);
  }
});

test('input descendants, composition, shortcuts and unloaded scenes do not consume WASD', async t => {
  const h = harness(t);
  for (const fields of [{ ctrlKey: true }, { metaKey: true }, { altKey: true }, { isComposing: true }]) {
    assert.equal(h.key('KeyW', fields).defaultPrevented, false);
    await h.advance(100);
  }
  const childEvent = new Event('keydown', { cancelable: true });
  Object.defineProperties(childEvent, { target: { value: {} }, code: { value: 'KeyW' } });
  h.panels.vpWorld.dispatchEvent(childEvent);
  assert.equal(childEvent.defaultPrevented, false);
  h.context.state.loaded = false;
  assert.equal(h.key('KeyW').defaultPrevented, false);
  await h.advance(100);
  assert.deepEqual(h.camera().lookat, [0, 0, 0.5]);
  assert.equal(h.posts.length, 0);
});

test('both panels acquire focus on click and drive the page camera endpoint', async t => {
  const h = harness(t), recorded = [];
  for (const [panel, code] of [[h.panels.vpWorld, 'KeyW'], [h.panels.vpEgo, 'KeyD']]) {
    h.event(panel, 'pointerdown', { clientX: 0, clientY: 0, pointerId: 1 });
    assert.equal(h.document.activeElement, panel);
    h.event(panel, 'pointerup');
    h.key(code, {}, panel); await h.advance(500); h.release(code);
    await h.step(0);
    const last = h.posts.at(-1);
    assert.deepEqual(last.slice(0, 2), ['POST', '/console/view?' + viewSessionQuery]);
    recorded.push(JSON.parse(JSON.stringify(last[2], (_, value) => typeof value === 'number' ? +value.toFixed(6) : value)));
  }
  h.event(h.panels.vpEgo, 'pointerdown', { clientX: 0, clientY: 0 });
  h.event(h.panels.vpEgo, 'pointermove', { clientX: 100, clientY: -40 });
  h.event(h.panels.vpEgo, 'pointerup'); await h.step(0);
  recorded.push(JSON.parse(JSON.stringify(h.posts.at(-1)[2], (_, value) => typeof value === 'number' ? +value.toFixed(6) : value)));
  const expected = JSON.parse(readFileSync(new URL('expected/console-navigation.json', import.meta.url), 'utf8'));
  assert.deepEqual(recorded, expected);
  assert.match(html, /id="vpWorld" tabindex="0"/);
  assert.match(html, /id="vpEgo" tabindex="0"/);
});

test('camera posts follow render FPS and flush the final position when released', async t => {
  const h = harness(t, { fps: 5 });
  h.key('KeyW'); await h.advance(1000);
  assert.equal(h.posts.length, 5);
  await h.advance(40); h.release('KeyW'); await h.step(0);
  assert.equal(h.posts.length, 6);
  close(h.posts.at(-1)[2].camera.lookat[1], 2.08);
});

test('slow updates coalesce to the latest position and failure stops movement visibly', async t => {
  let resolvePost, rejectPost;
  const h = harness(t, { api: () => new Promise((resolve, reject) => { resolvePost = resolve; rejectPost = reject; }) });
  h.key('KeyW'); await h.advance(500);
  assert.equal(h.posts.length, 1);
  resolvePost(); await h.step(0);
  assert.equal(h.posts.length, 2);
  close(h.posts[1][2].camera.lookat[1], 1);
  await h.advance(200);
  rejectPost(new Error('offline')); await h.step(0);
  assert.equal(h.frames.size, 0);
  const before = h.camera(); await h.advance(1000);
  assert.deepEqual(h.camera(), before);
  assert.equal(h.posts.length, 2);
  assert.match(h.errors[0], /视角更新失败.*offline.*重新操作/);
});

test('the policy panel advertises the selected model, protocol and reported tools', () => {
  const { robot, controls, render } = robotToolPanel();
  robot.sessionPolicyImplementations = ['g1_model'];
  robot.skillConfig = {id:'test', items:[{available:true, type:'Policy', deploymentId:'selected',
    category:'manipulation', skillId:'g1_manipulation', name:'双臂操作', description:'抓取目标物体', implementationId:'g1_model', version:'v1'}]};
  robot.policyConfigurations = [{ id: 'selected', family: 'vla', model: 'InternVLA-A1.5-RAB',
    interface: 'HTTP POST /infer', protocol: 'robotagentbench.internvla.infer.v1' }];
  render();
  assert.match(controls.policyTitle.text, /VLA接口 · InternVLA-A1.5-RAB/);
  assert.match(controls.policyNote.text, /HTTP POST \/infer.*等待本轮工具上报/);
  robot.sessionTools = ['policy_run', 'policy_status', 'skill_run'];
  robot.sessionToolGroups = { policy_run: 'skill', policy_status: 'skill' };
  render();
  assert.match(controls.policyTools.markup, /policy_run.*policy_status/);
  assert.doesNotMatch(controls.perceptionTools.markup + controls.skillOptions.markup, /policy_run/);
  assert.equal(controls.skillCount.text, '1 项');
  assert.equal(controls.policyCalls.hidden, false);
  assert.match(html, /<details id="policyCalls" hidden>\s*<summary>调用入口<\/summary>/);
  assert.doesNotMatch(controls.policyTitle.text + controls.policyNote.text, /policy_run|policy_status/);
  robot.sessionTools = ['policy_status'];
  robot.policyConfigurations[0].family = 'wam';
  robot.policyConfigurations[0].model = 'Future model';
  render();
  assert.match(controls.policyTitle.text, /WAM接口 · Future model/);
  assert.match(controls.policyNote.text, /仅查询/);
  assert.doesNotMatch(controls.policyTools.markup, /policy_run/);
});

test('S1 groups implementations by skill and keeps unavailable versions in configuration details', () => {
  const { robot, controls, render } = robotToolPanel();
  const base = { skillId: 'manipulate', name: '厨房操作', description: '根据相机操作物体', category: 'manipulation', type: 'Policy', available: true };
  robot.skillConfig = { id: 'test', items: [
    { ...base, implementationId: 'model_a', version: 'v1' },
    { ...base, implementationId: 'model_b', version: 'v2' },
    { ...base, implementationId: 'model_c', version: 'v3', available: false, reason: '版本不符' },
  ] };
  robot.sessionTools = ['policy_run', 'policy_status'];
  robot.sessionPolicyImplementations = ['model_a', 'model_b'];
  render();
  assert.equal((controls.skillOptions.markup.match(/data-disclosure="manipulate"/g) || []).length, 1);
  assert.match(controls.skillOptions.markup, /操作 · 厨房操作/);
  assert.match(controls.skillOptions.markup, /model_a.*v1.*model_b.*v2/s);
  assert.doesNotMatch(controls.skillOptions.markup, /model_c/);
  assert.match(controls.skillConfigItems.markup, /model_c.*v3.*版本不符/);
  robot.readOnly = true;
  robot.sessionTools = ['policy_status'];
  render();
  assert.match(controls.skillOptions.markup, /本轮只读/);
});

test('changing the preset previews its skills and model interface until a new session applies it', () => {
  const { robot, controls, render } = robotToolPanel();
  const native = {available: true, type: 'CaP', native: 'navigate', skillId: 'navigate', category: 'navigation',
    implementationId: 'native_navigate', name: '坐标导航', description: '导航到坐标', version: 'v1'};
  const model = {available: true, type: 'Policy', skillId: 'kitchen_manipulation', category: 'manipulation',
    implementationId: 'xiaomi', deploymentId: 'xiaomi', name: '厨房操作', description: '执行操作', version: 'v2'};
  const nav = {id: 'native', name: '仅导航', items: [native]};
  const kitchen = {id: 'kitchen', name: '厨房', items: [native, model]};
  robot.skillConfigs = [nav, kitchen];
  robot.skillConfig = kitchen;
  robot.policyConfigurations = [{id: 'xiaomi', family: 'vla', model: 'Xiaomi'}];
  robot.sessionTools = ['ego_predict', 'skill_run', 'policy_run', 'policy_status'];
  robot.sessionPredictionSkills = ['navigate'];
  robot.sessionPolicyImplementations = ['xiaomi'];
  controls.skillConfig.value = 'native';
  render();
  assert.match(controls.sessionSkillNote.text, /预览「仅导航」.*当前会话使用「厨房」/);
  assert.match(controls.skillOptions.markup, /native_navigate/);
  assert.doesNotMatch(controls.skillOptions.markup + controls.skillConfigItems.markup, /xiaomi/);
  assert.equal(controls.policyGroup.hidden, true);
  assert.equal(controls.skillCount.text, '1 项');
  controls.skillConfig.value = 'kitchen';
  render();
  assert.match(controls.sessionSkillNote.text, /当前会话「厨房」.*已上报/);
  assert.match(controls.skillOptions.markup, /xiaomi.*本轮可用/);
  assert.equal(controls.skillCount.text, '2 项');
  robot.skillConfig = nav;
  robot.sessionTools = ['ego_predict', 'skill_run'];
  robot.sessionPolicyImplementations = [];
  render();
  assert.match(controls.sessionSkillNote.text, /预览「厨房」/);
  assert.equal(controls.policyGroup.hidden, false);
  assert.match(controls.policyNote.text, /配置预览/);
  assert.match(controls.skillOptions.markup, /xiaomi.*预览/);
});

test('an empty preset shows zero S1 skills even when the active session has navigation', () => {
  const { robot, controls, render } = robotToolPanel();
  robot.skillConfig = {id: 'native', name: '原生技能', items: [
    {available: true, type: 'CaP', native: 'navigate', skillId: 'navigate', implementationId: 'native_navigate', version: 'v1'},
  ]};
  const empty = {id: 'empty', name: '空配置', items: []};
  robot.skillConfigs = [robot.skillConfig, empty];
  robot.sessionTools = ['ego_predict', 'skill_run'];
  robot.sessionPredictionSkills = ['navigate'];
  controls.skillConfig.value = empty.id;
  render();
  assert.equal(controls.skillCount.text, '0 项');
  assert.match(controls.skillOptions.markup, /未列入任何 S1 技能/);
  assert.doesNotMatch(controls.skillOptions.markup, /data-disclosure/);
  assert.match(controls.skillConfigItems.markup, /0 条/);
  assert.equal(controls.policyGroup.hidden, true);
});

test('Studio object search matches localized names and IDs while keeping the active overlay', async () => {
  const picker = { replaceChildren(...options) { this.options = options; } };
  const query = { value: '洗碗机' };
  const requests = [];
  const nodes = { studioCollisionBoxes: picker, studioCollisionQuery: query, studioError: {} };
  const names = { dishwasher: '洗碗机' };
  const context = vm.createContext({
    $: id => nodes[id], NAMES: names, studioActive: true, studioCollisionItemsKey: '',
    studioCollisionBoxEntity: 'w:dish0_main',
    state: { groundTruth: [
      { id: 'w:dishwasher_1_main', category: 'dishwasher_1' },
      { id: 'w:dish0_main', category: 'dish0' },
    ] },
    label: (category, id) => `${names[category] || category} ${id}`,
    Option: function (label, value) { Object.assign(this, { label, value }); },
    api: async (_method, _path, payload) => {
      requests.push(payload.entity);
      return { collisionBoxEntity: payload.entity, count: 3 };
    },
  });
  vm.runInContext(html.slice(html.indexOf('function studioCollisionMatches('),
    html.indexOf('// -------------------------------------------------------------- frame rate')), context);
  vm.runInContext('renderStudioCollisionBoxes()', context);
  assert.equal(picker.value, 'w:dish0_main');
  assert.deepEqual(requests, []);
  assert.equal(picker.options.at(-1).value, 'w:dishwasher_1_main');

  query.value = 'W:DISHWASHER_1';
  assert.equal(vm.runInContext('studioCollisionMatches()[0].id', context), 'w:dishwasher_1_main');
  picker.value = 'w:dishwasher_1_main';
  await vm.runInContext('selectStudioCollisionBoxEntity()', context);
  assert.deepEqual(requests, ['w:dishwasher_1_main']);
  assert.equal(nodes.studioError.textContent, '已显示 3 个碰撞盒');

  query.value = 'no match';
  vm.runInContext('renderStudioCollisionBoxes()', context);
  assert.ok(picker.options.some(option => option.disabled && option.label === '没有匹配的物体'));
  assert.equal(picker.value, 'w:dishwasher_1_main');
});

test('Ego view highlights the inspected box and draws only its matched truth box', () => {
  const labels = [], lines = [];
  const pen = { clearRect() {}, setLineDash(dash) { this.dash = dash; } };
  const controls = {
    ovEgo: { getContext: () => pen }, egoInspectorObject: { value: 'e:cup' },
    showSigma: { checked: false }, showEgoLabels: { checked: true }, showError: { checked: true },
  };
  const box = { center: [0, 0, 1], size: [1, 1, 1], quat: [1, 0, 0, 0], existence: 1 };
  const objects = [
    { ...box, id: 'e:cup', category: 'cup', displayStyle: 'object', sigma: 0.03 },
    { ...box, id: 'e:bowl', category: 'bowl', displayStyle: 'object', sigma: 0.08 },
    { ...box, id: 'e:wall', category: 'wall_1', displayStyle: 'structure', sigma: 0.1 },
    { ...box, id: 'e:floor', category: 'floor_1', displayStyle: 'hidden' },
  ];
  const context = vm.createContext({
    $: id => controls[id], state: {
      loaded: true, groundTruth: [], groundTruthParts: { 'w:cup/part': box },
      robots: { robot: { ego: { objects }, matches: { 'e:cup': 'w:cup/part' } } },
    },
    robotId: 'robot', panes: { ego: { rendered: {} } },
    cameraFrame: camera => camera, NAMES: {}, COLOR_NAMES: {}, TABLEWARE: new Set(),
    painter: () => ({
      line: () => lines.push([pen.strokeStyle, pen.dash.length]),
      text: (_point, text) => labels.push(text), flush() {},
    }),
  });
  vm.runInContext(html.slice(html.indexOf('const label ='), html.indexOf('// ------------------------------------------------------------------ renders'))
    + '\ndrawEgoOverlay()', context);
  assert.deepEqual(labels, ['cup e:cup', 'bowl e:bowl']);
  assert.equal(lines.length, 24);
  assert.ok(lines.slice(0, 12).every(([color, dash]) => color === '#73e0ff' && dash === 0));
  assert.ok(lines.slice(12).every(([color, dash]) => color === '#f4f6f8' && dash === 2));

  controls.showSigma.checked = true;
  lines.length = 0;
  vm.runInContext('drawEgoOverlay()', context);
  assert.equal(lines.filter(([color]) => color === '#ffb36bdd').length, 36);
});

test('Ego auto-focus follows active skill IDs and clears on episode or robot change', () => {
  const strokes = [], labels = [];
  const pen = { clearRect() {}, setLineDash() {} };
  const controls = {
    ovEgo: { getContext: () => pen }, egoInspectorObject: { value: 'e:bowl' },
    showSigma: { checked: false }, showEgoLabels: { checked: false }, showError: { checked: false },
  };
  const box = { center: [0, 0, 1], size: [1, 1, 1], quat: [1, 0, 0, 0], existence: 1 };
  const objects = [
    { ...box, id: 'e:machine', category: 'coffee_machine', displayStyle: 'structure' },
    { ...box, id: 'e:bowl', category: 'bowl', displayStyle: 'object' },
  ];
  const robotId = 'w:robot-1';
  const state = { loaded: true, episode: 4, robots: { [robotId]: { ego: { objects } } } };
  const robot = { robotId, plan: { skill: { state: 'running', targetIds: ['e:machine', 'e:missing'] } } };
  const context = vm.createContext({
    $: id => controls[id], state, robot, robotId, panes: { ego: { rendered: {} } },
    cameraFrame: x => x, NAMES: {}, COLOR_NAMES: {}, TABLEWARE: new Set(),
    painter: () => ({ line: () => strokes.push(pen.strokeStyle),
      text: (point, text) => labels.push(text), flush() {} }),
  });
  vm.runInContext(html.slice(html.indexOf('const label ='), html.indexOf('// ------------------------------------------------------------------ renders'))
    + '\negoActiveAction = egoActionFromRobot(4, robot); drawEgoOverlay()', context);
  assert.deepEqual(labels, ['coffee_machine e:machine', 'bowl e:bowl']);
  assert.equal(strokes.filter(color => color === '#f8d477').length, 12);
  assert.equal(strokes.filter(color => color === '#73e0ff').length, 12);
  const evalIn = code => vm.runInContext(code, context);
  assert.equal(evalIn("egoActionFor(state, 'w:other')"), null);
  state.episode = 5;
  assert.equal(evalIn('egoActionFor(state, robotId)'), null);
  robot.plan.skill.state = 'stopped';
  assert.equal(evalIn('egoActionFromRobot(5, robot).targetIds.length'), 0);
  robot.plan.skill.state = 'running';
  robot.policyJob = { state: 'running', instruction: 'use the coffee machine' };
  assert.equal(evalIn('egoActionFromRobot(5, robot).targetIds.length'), 0);
  assert.equal(evalIn('egoActionFromRobot(5, robot).policy'), true);
});
