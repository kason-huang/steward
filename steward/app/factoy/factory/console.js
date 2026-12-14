const main = document.querySelector('#main');
const notice = document.querySelector('#notice');
let lifetime;
let noticeTimer;

async function api(path, { method = 'GET', value, signal } = {}) {
  const response = await fetch(path, {
    method, signal,
    headers: value === undefined ? {} : { 'Content-Type': 'application/json' },
    body: value === undefined ? undefined : JSON.stringify(value),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || '请求失败');
  return data;
}

function showError(error) {
  if (error.name === 'AbortError') return;
  notice.textContent = error.message;
  notice.hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { notice.hidden = true; }, 6000);
}

function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function table(target, columns, rows, empty) {
  if (!rows.length) {
    target.replaceChildren(element('p', empty));
    return;
  }
  const grid = element('table');
  const header = grid.createTHead().insertRow();
  for (const label of columns) {
    const cell = element('th', label);
    cell.scope = 'col';
    header.append(cell);
  }
  const body = grid.createTBody();
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) {
      const cell = row.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value ?? '—';
    }
  }
  target.replaceChildren(grid);
}

function orderLink(order) {
  const node = element('a', order.order_id);
  node.href = '#orders/' + encodeURIComponent(order.order_id);
  return node;
}

function page(template, tab) {
  main.replaceChildren(document.querySelector('#' + template).content.cloneNode(true));
  for (const name of ['orders', 'stock']) {
    const link = document.querySelector('#nav-' + name);
    if (name === tab) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
}

function repeat(action, interval, signal) {
  async function tick() {
    if (signal.aborted) return;
    try {
      await action();
    } catch (error) {
      if (!signal.aborted) showError(error);
    }
    if (!signal.aborted) setTimeout(tick, interval);
  }
  void tick();
}

async function ordersPage(signal) {
  page('order-list', 'orders');
  const get = id => document.getElementById(id);
  const dialog = get('order-form-dialog');
  const lines = get('form-lines');
  const error = get('form-error');
  const newOrder = get('new-order');
  const board = get('orders-table');
  let materials = [];

  function addLine() {
    const row = element('div');
    row.className = 'form-line';
    const select = element('select');
    select.setAttribute('aria-label', '物料');
    for (const item of materials) select.add(new Option(item.name + ' · ' + item.material_code, item.material_code));
    const count = element('input');
    Object.assign(count, { type: 'number', min: '1', step: '1', value: '1', required: true });
    count.setAttribute('aria-label', '数量');
    const remove = element('button', '移除');
    remove.type = 'button';
    remove.onclick = () => { if (lines.children.length > 1) row.remove(); };
    row.append(select, count, remove);
    lines.append(row);
  }

  newOrder.onclick = async () => {
    newOrder.disabled = true;
    try {
      const stock = await api('/api/stock', { signal });
      materials = [...new Map(stock.map(row => [row.material_code, row])).values()];
      if (!materials.length) throw new Error('物料目录为空');
      lines.replaceChildren();
      error.textContent = '';
      addLine();
      dialog.showModal();
    } catch (failure) {
      showError(failure);
    } finally {
      newOrder.disabled = false;
    }
  };
  get('cancel-form').onclick = () => dialog.close();
  get('add-line').onclick = addLine;
  get('order-form').onsubmit = async event => {
    event.preventDefault();
    const submit = event.submitter;
    submit.disabled = true;
    error.textContent = '';
    try {
      const value = { lines: [...lines.children].map(row => ({
        material_code: row.querySelector('select').value,
        quantity: row.querySelector('input').valueAsNumber,
      })) };
      const order = await api('/api/orders', { method: 'POST', value, signal });
      dialog.close();
      location.hash = orderLink(order).hash;
    } catch (failure) {
      error.textContent = failure.message;
    } finally {
      submit.disabled = false;
    }
  };
  const orders = await api('/api/orders', { signal });
  table(board, ['订单号', '状态', '阶段', '交付点', '创建时间'], orders.map(order => [
    orderLink(order), order.status, order.stage, order.delivery_point, new Date(order.created_at).toLocaleString(),
  ]), '暂无订单');
}

function detailPage(orderId, signal) {
  page('order-detail', 'orders');
  const get = id => document.getElementById(id);
  const orderUrl = '/api/orders/' + encodeURIComponent(orderId);
  const start = get('start');
  const sceneStatus = get('scene-status');
  get('order-title').textContent = orderId;
  let order;
  let scene;
  let launching = false;
  let detailSignature;
  let eventSignature;
  const views = new Map(['world', 'ego'].map(name => [name, {
    image: get(name + '-frame'), placeholder: get(name + '-placeholder'), url: null, index: null,
  }]));

  function syncStart() {
    start.hidden = Boolean(order && order.status !== '待处理');
    start.disabled = launching || !scene?.ready || !order || order.status !== '待处理';
  }

  function renderOrder() {
    const signature = JSON.stringify(order);
    if (signature === detailSignature) return;
    detailSignature = signature;
    get('order-summary').textContent = [order.status, order.stage, '交付点 ' + order.delivery_point].filter(Boolean).join(' · ');
    table(get('line-progress'), ['物料', '已拣 / 需求', '进度'], order.lines.map(line => [
      line.material_code, (line.confirmed_quantity ?? line.picked_quantity ?? '—') + ' / ' + line.quantity,
      line.picked_quantity !== null ? '已完成' : (
        order.status === '处理中' && order.current_line_id === line.line_id ? '拣选中' : '未完成'
      ),
    ]), '暂无物料');
    table(get('picks'), ['物料', '库位', '数量'], (order.picks || []).map(pick => [
      pick.material_code, pick.location_code, pick.quantity,
    ]), order.picks === null ? '取料记录暂时不可用' : '暂无取料记录');
    const result = order.result;
    const shortages = (result?.shortages || []).map(row => row.material_code + ' 缺 ' + row.missing_quantity + ' 件');
    get('result').textContent = result?.reason || shortages.join('、') || (
      result?.released ? '篮子已放置并释放' : ''
    );
    get('session').textContent = order.session_id || (order.status === '待处理' ? '任务尚未开始' : '等待会话记录');
    syncStart();
  }

  async function refresh() {
    order = await api(orderUrl, { signal });
    renderOrder();
    if (order.status === '待处理') return;
    const { events } = await api(orderUrl + '/events', { signal });
    const signature = JSON.stringify(events);
    if (signature === eventSignature) return;
    eventSignature = signature;
    const items = events.map(event => {
      const item = element('li');
      item.append(element('strong', [event.tool || event.role, event.status].filter(Boolean).join(' · ')));
      if (event.input) item.append(element('pre', JSON.stringify(event.input, null, 2)));
      if (event.text) item.append(element('p', event.text));
      return item;
    });
    get('events').replaceChildren(...items);
  }

  start.onclick = async () => {
    launching = true;
    syncStart();
    try {
      const result = await api(orderUrl + '/start', { method: 'POST', signal });
      order = result.order;
      renderOrder();
    } catch (error) {
      showError(error);
    } finally {
      launching = false;
      syncStart();
    }
  };

  repeat(refresh, 1100, signal);
  repeat(async () => {
    if (scene?.ready) return;
    try {
      scene = await api('/api/scene', { signal });
      sceneStatus.textContent = scene.ready ? '当前场景 · 实时' : '仿真已暂停';
    } catch (error) {
      if (signal.aborted) return;
      sceneStatus.textContent = error.message;
    }
    syncStart();
  }, 1500, signal);

  for (const [name, view] of views) {
    repeat(async () => {
      if (!scene) return;
      const suffix = view.index === null ? '' : '?after=' + encodeURIComponent(view.index);
      try {
        const response = await fetch('/api/frame/' + name + suffix, { signal });
        if (response.status === 204) return;
        if (!response.ok) throw new Error((await response.json()).error || '画面不可用');
        const blob = await response.blob();
        if (signal.aborted) return;
        if (view.url) URL.revokeObjectURL(view.url);
        view.url = URL.createObjectURL(blob);
        view.image.src = view.url;
        view.image.hidden = false;
        view.placeholder.hidden = true;
        view.index = response.headers.get('X-Frame-Index');
      } catch (error) {
        if (signal.aborted) return;
        view.image.hidden = true;
        view.placeholder.hidden = false;
        view.placeholder.textContent = error.message;
        view.index = null;
        scene = null;
        syncStart();
      }
    }, 220, signal);
  }
  signal.addEventListener('abort', () => {
    for (const view of views.values()) if (view.url) URL.revokeObjectURL(view.url);
  }, { once: true });
}

function stockPage(signal) {
  page('inventory', 'stock');
  const input = document.querySelector('#search');
  const board = document.querySelector('#stock-table');
  let latest = 0;
  async function update() {
    const request = ++latest;
    const stock = await api('/api/stock?q=' + encodeURIComponent(input.value.trim()), { signal });
    if (signal.aborted || request !== latest) return;
    table(board, ['编码', '物料名称', '库位', '当前库存'], stock.map(row => [
      row.material_code, row.name, row.location_code, row.available_quantity,
    ]), '没有匹配的物料');
  }
  input.oninput = () => { void update().catch(showError); };
  repeat(update, 2200, signal);
}

function route() {
  lifetime?.abort();
  lifetime = new AbortController();
  const { signal } = lifetime;
  const hash = location.hash.slice(1);
  if (hash === 'stock') stockPage(signal);
  else if (/^orders\/O-[a-f0-9]{16}$/.test(hash)) detailPage(hash.slice('orders/'.length), signal);
  else void ordersPage(signal).catch(showError);
}

window.addEventListener('hashchange', route);
route();
