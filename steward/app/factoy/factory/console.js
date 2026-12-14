import { api, element, table } from '/ui.js';
import { dataInitPage } from '/data-init.js';

const main = document.querySelector('#main');
const notice = document.querySelector('#notice');
let lifetime;
let noticeTimer;

function showError(error) {
  if (error.name === 'AbortError') return;
  notice.textContent = error.message;
  notice.hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { notice.hidden = true; }, 6000);
}

function orderLink(order) {
  const node = element('a', order.order_id);
  node.href = '/workspace?order=' + encodeURIComponent(order.order_id);
  return node;
}

function page(template, tab) {
  main.replaceChildren(document.querySelector('#' + template).content.cloneNode(true));
  for (const name of ['orders', 'stock', 'data-init']) {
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
      location.assign(orderLink(order).href);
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
  else if (hash === 'data-init') {
    page('data-setup', 'data-init');
    dataInitPage(signal);
  }
  else if (/^orders\/O-[a-f0-9]{16}$/.test(hash)) location.replace('/workspace?order=' + encodeURIComponent(hash.slice('orders/'.length)));
  else void ordersPage(signal).catch(showError);
}

window.addEventListener('hashchange', route);
route();
