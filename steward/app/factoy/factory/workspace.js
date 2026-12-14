import { promptViewer } from '/prompts.js';
import { api, element, table } from '/ui.js';

const orderId = document.documentElement.dataset.order;
const orderUrl = '/api/orders/' + encodeURIComponent(orderId);
const header = document.querySelector('header');
const sidebar = document.querySelector('.top .chat');
const messages = document.getElementById('chatMsgs');
const chatStatus = document.getElementById('chatStatus');

const nav = element('nav');
nav.setAttribute('aria-label', '工厂导航');
for (const [label, href] of [['订单', '/#orders'], ['库存', '/#stock'], ['数据初始化', '/#data-init']]) {
  const link = element('a', label);
  link.href = href;
  nav.append(link);
}
const title = header.querySelector('h1');
title.textContent = orderId;
title.before(nav);
const phase = element('span');
phase.className = 'pill order-phase';
const start = element('button', '启动任务');
start.id = 'start-order';
start.disabled = true;
const sceneStatus = element('span');
sceneStatus.className = 'pill';
sceneStatus.setAttribute('role', 'status');
sceneStatus.textContent = '连接仿真中';
const error = element('span');
error.className = 'err';
error.setAttribute('role', 'status');
title.after(phase, start, sceneStatus, error);

const progress = element('section');
progress.className = 'order-progress';
progress.innerHTML = '<h2>订单进度</h2><p class="order-delivery"></p><div class="order-lines"></div>'
  + '<p class="order-result"></p><details><summary>取料记录</summary><div class="order-picks"></div></details>';
sidebar.prepend(progress);
sidebar.querySelectorAll('h2')[1].firstChild.textContent = '本单执行记录 ';
promptViewer(chatStatus.parentElement, orderUrl);
messages.setAttribute('aria-label', '本单执行记录');

const orderDelivery = progress.querySelector('.order-delivery');
const lineProgress = progress.querySelector('.order-lines');
const orderResult = progress.querySelector('.order-result');
const pickTable = progress.querySelector('.order-picks');
const labels = { user: '任务', assistant: 'Ego Harness', tool: '工具', system: '系统', error: '错误' };
const materialNames = new Map();

function materialLabel(code) {
  const name = materialNames.get(code);
  return name ? code + ' · ' + name : code;
}

let order;
let sceneReady = false;
let launching = false;
let orderSignature;
let eventSignature;

function setStart() {
  start.hidden = Boolean(order && order.status !== '待处理');
  start.disabled = launching || !sceneReady || order?.status !== '待处理';
}

function renderOrder() {
  const signature = JSON.stringify(order);
  if (signature === orderSignature) return;
  orderSignature = signature;
  phase.textContent = [order.status, order.stage].filter(Boolean).join(' · ');
  orderDelivery.textContent = '交付点 ' + order.delivery_point;
  const materialRows = order.lines.map(line => [
    materialLabel(line.material_code), (line.confirmed_quantity ?? line.picked_quantity ?? '—') + ' / ' + line.quantity,
    line.picked_quantity !== null ? '已完成' : (
      order.status === '处理中' && order.current_line_id === line.line_id ? '拣选中' : '未完成'
    ),
  ]);
  table(lineProgress, ['物料', '已拣 / 需求', '进度'], materialRows, '暂无物料');
  table(pickTable, ['物料', '库位', '数量'], (order.picks || []).map(pick => [
    materialLabel(pick.material_code), pick.location_code, pick.quantity,
  ]), order.picks === null ? '取料记录暂时不可用' : '暂无取料记录');
  const result = order.result;
  const shortages = (result?.shortages || []).map(row => materialLabel(row.material_code) + ' 缺 ' + row.missing_quantity + ' 件');
  orderResult.textContent = result?.reason || shortages.join('、') || (
    result?.released ? '篮子已放置并释放' : ''
  );
  orderResult.hidden = !orderResult.textContent;
  chatStatus.textContent = order.status === '处理中' ? '实时' : (order.status === '待处理' ? '待启动' : '已结束');
  chatStatus.title = order.session_id || '';
  setStart();
}

function excerpt(text) {
  const line = text?.trim().split('\n', 1)[0] || '';
  return line.length > 110 ? line.slice(0, 110) + '…' : line;
}

function skillOutcomes(text) {
  const jobs = new Map();
  // The wait result can be truncated after the job header in Harness output.
  const header = /\{\s*"job"\s*:\s*"(job-[^"]+)"\s*,\s*"skill"\s*:\s*"([^"]+)"\s*,\s*"state"\s*:\s*"([^"]+)"/g;
  const skills = { pick: '抓取', place: '放置', navigate: '导航', open: '打开', close: '关闭' };
  const states = { succeeded: '成功', failed: '失败', stopped: '已停止', running: '执行中' };
  for (const [, id, skill, state] of (text || '').matchAll(header)) {
    if (Object.hasOwn(states, state)) jobs.set(id, (skills[skill] || skill) + ' · ' + states[state]);
  }
  return [...jobs.values()];
}

function renderEvent(event, key, opened) {
  const item = element('article');
  const role = Object.hasOwn(labels, event.role) ? event.role : 'system';
  item.className = 'msg ' + role;
  item.dataset.record = key;
  const title = element('div');
  title.className = 'record-title';
  const description = typeof event.input?.description === 'string' ? excerpt(event.input.description) : '';
  const name = role === 'tool' ? (description || (event.tool === 'run_code' ? '执行工具脚本' : event.tool) || '工具')
    : (role === 'user' ? '任务已下发' : labels[role]);
  title.append(element('strong', name));
  if (event.status) {
    const states = { running: '执行中', completed: '工具已返回', error: '工具出错', failed: '工具失败',
      cancelled: '已取消', stopped: '已停止' };
    const badge = element('span', states[event.status] || event.status);
    badge.className = 'record-status';
    title.append(badge);
  }
  item.append(title);
  if (role === 'tool') {
    const outcomes = skillOutcomes(event.text);
    if (outcomes.length) {
      const summary = element('p', outcomes.join('；'));
      summary.className = 'record-excerpt';
      item.append(summary);
    }
  } else if (role !== 'user' && event.text) {
    const summary = element('p', excerpt(event.text));
    summary.className = 'record-excerpt';
    item.append(summary);
  }
  if (event.input || event.text) {
    const details = element('details');
    details.open = opened;
    details.className = 'record-raw';
    details.append(element('summary', '原始记录'));
    if (event.tool) details.append(element('div', '工具 ' + event.tool));
    if (event.input) details.append(element('strong', '输入'), element('pre', JSON.stringify(event.input, null, 2)));
    if (event.text) details.append(element('strong', '输出'), element('pre', event.text));
    item.append(details);
  }
  return item;
}

function renderEvents(events) {
  const signature = JSON.stringify([order?.status, events]);
  if (signature === eventSignature) return;
  const selection = getSelection();
  if (selection && !selection.isCollapsed && selection.containsNode(messages, true)) return;
  eventSignature = signature;
  const top = messages.scrollTop;
  const atEnd = messages.scrollHeight - top - messages.clientHeight < 32;
  const opened = new Set([...messages.querySelectorAll('.record-raw[open]')].map(details => details.parentElement.dataset.record));
  const entries = events.map((event, index) => {
    const key = String(event.id ?? index);
    return renderEvent(event, key, opened.has(key));
  });
  messages.replaceChildren(...(entries.length ? entries : [
    element('p', order?.status === '待处理' ? '任务尚未开始' : '等待本单执行记录'),
  ]));
  messages.scrollTop = atEnd ? messages.scrollHeight : top;
}

async function refreshOrder() {
  order = await api(orderUrl);
  renderOrder();
  const events = order.status === '待处理' ? [] : (await api(orderUrl + '/events')).events;
  renderEvents(events);
}

async function refreshScene() {
  try {
    sceneReady = (await api('/api/scene')).ready;
    sceneStatus.textContent = sceneReady ? '仿真在线' : '仿真已暂停';
  } catch (failure) {
    sceneReady = false;
    sceneStatus.textContent = failure.message;
  } finally {
    setStart();
  }
}

function poll(action, delay) {
  async function tick() {
    try {
      await action();
    } catch (failure) {
      error.textContent = failure.message;
    } finally {
      setTimeout(tick, delay);
    }
  }
  void tick();
}

start.onclick = async () => {
  launching = true;
  error.textContent = '';
  setStart();
  try {
    const result = await api(orderUrl + '/start', { method: 'POST' });
    order = result.order;
    renderOrder();
  } catch (failure) {
    error.textContent = failure.message;
  } finally {
    launching = false;
    setStart();
  }
};

// Names are stable for the lifetime of an order. Keep progress available if stock is offline.
api('/api/stock').then(stock => {
  for (const row of stock) materialNames.set(row.material_code, row.name);
  orderSignature = undefined;
  if (order) renderOrder();
}, () => { /* Fall back to material codes. */ });

poll(refreshOrder, 1100);
poll(refreshScene, 2500);
