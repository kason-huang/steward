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
messages.setAttribute('aria-label', '本单执行记录');

const orderDelivery = progress.querySelector('.order-delivery');
const lineProgress = progress.querySelector('.order-lines');
const orderResult = progress.querySelector('.order-result');
const pickTable = progress.querySelector('.order-picks');
const labels = { user: '任务', assistant: 'Ego Harness', tool: '工具', system: '系统', error: '错误' };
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
    line.material_code, (line.confirmed_quantity ?? line.picked_quantity ?? '—') + ' / ' + line.quantity,
    line.picked_quantity !== null ? '已完成' : (
      order.status === '处理中' && order.current_line_id === line.line_id ? '拣选中' : '未完成'
    ),
  ]);
  table(lineProgress, ['物料', '已拣 / 需求', '进度'], materialRows, '暂无物料');
  table(pickTable, ['物料', '库位', '数量'], (order.picks || []).map(pick => [
    pick.material_code, pick.location_code, pick.quantity,
  ]), order.picks === null ? '取料记录暂时不可用' : '暂无取料记录');
  const result = order.result;
  const shortages = (result?.shortages || []).map(row => row.material_code + ' 缺 ' + row.missing_quantity + ' 件');
  orderResult.textContent = result?.reason || shortages.join('、') || (
    result?.released ? '篮子已放置并释放' : ''
  );
  orderResult.hidden = !orderResult.textContent;
  chatStatus.textContent = order.status === '处理中' ? '实时' : (order.status === '待处理' ? '待启动' : '已结束');
  chatStatus.title = order.session_id || '';
  setStart();
}

function renderEvents(events) {
  const signature = JSON.stringify([order?.status, events]);
  if (signature === eventSignature) return;
  const selection = getSelection();
  if (selection && !selection.isCollapsed && selection.containsNode(messages, true)) return;
  eventSignature = signature;
  const atEnd = messages.scrollHeight - messages.scrollTop - messages.clientHeight < 32;
  const entries = events.map(event => {
    const item = element('article');
    item.className = 'msg ' + (event.role in labels ? event.role : 'system');
    item.append(element('strong', [event.tool || labels[event.role] || event.role, event.status].filter(Boolean).join(' · ')));
    if (event.input) {
      const details = element('details');
      details.append(element('summary', '输入'), element('pre', JSON.stringify(event.input, null, 2)));
      item.append(details);
    }
    if (event.text) item.append(element('div', event.text));
    return item;
  });
  messages.replaceChildren(...(entries.length ? entries : [
    element('p', order?.status === '待处理' ? '任务尚未开始' : '等待本单执行记录'),
  ]));
  if (atEnd) messages.scrollTop = messages.scrollHeight;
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

poll(refreshOrder, 1100);
poll(refreshScene, 2500);
