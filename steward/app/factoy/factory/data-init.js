import { api, element, table } from '/ui.js';

const materials = [
  ['material_code', '物料编码'], ['name', '物料名称'],
  ['location_code', '库位编码'], ['quantity', '期初数量', 0],
];
const lines = [['material_code', '物料编码'], ['quantity', '需求数量', 1]];

function action(label, handler) {
  const button = element('button', label);
  button.type = 'button';
  button.onclick = handler;
  return button;
}

function addRow(target, fields, values = {}) {
  const row = target.insertRow();
  for (const [key, label, min] of fields) {
    const field = element('input');
    field.name = key;
    field.setAttribute('aria-label', label);
    field.required = true;
    if (min !== undefined) {
      Object.assign(field, { type: 'number', min, max: Number.MAX_SAFE_INTEGER, step: 1 });
    } else if (key === 'material_code' && fields === lines) {
      field.setAttribute('list', 'init-material-codes');
    }
    field.value = values[key] ?? '';
    row.insertCell().append(field);
  }
  row.insertCell().append(action('移除', () => row.remove()));
}

function readRows(target) {
  return [...target.rows].map(row => Object.fromEntries([...row.querySelectorAll('input')].map(field => [
    field.name, field.type === 'number' ? field.valueAsNumber : field.value.trim(),
  ])));
}

function newId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('');
}

function sameBatch(data) {
  const signature = JSON.stringify(data);
  const cached = JSON.parse(sessionStorage.getItem('factory.data-init') || 'null');
  if (cached?.signature === signature) return cached.id;
  const id = newId();
  sessionStorage.setItem('factory.data-init', JSON.stringify({ signature, id }));
  return id;
}

export function dataInitPage(signal) {
  const get = id => document.getElementById(id);
  const form = get('init-form');
  const materialBody = get('init-materials');
  const orderList = get('init-orders');
  const loadTemplate = get('init-template');
  const feedback = get('init-feedback');
  const result = get('init-result');
  const codes = get('init-material-codes');
  const submit = get('init-submit');
  const reset = get('case-reset');
  const resetDialog = get('case-reset-dialog');
  const resetFeedback = get('case-reset-feedback');
  const resetKey = 'factory.case-reset';

  reset.onclick = () => resetDialog.showModal();
  get('confirm-case-reset').onclick = async () => {
    resetDialog.close();
    reset.disabled = loadTemplate.disabled = true;
    form.inert = true;
    resetFeedback.textContent = '正在重置案例并启动仿真…';
    const id = sessionStorage.getItem(resetKey) || newId();
    sessionStorage.setItem(resetKey, id);
    try {
      const initialized = await api('/api/case-reset', { method: 'POST', value: { reset_id: id }, signal });
      sessionStorage.removeItem(resetKey);
      sessionStorage.removeItem('factory.data-init');
      for (const field of [materialBody, orderList, result, codes]) field.replaceChildren();
      feedback.textContent = '';
      for (const item of initialized.materials) codes.append(new Option(item.material_code, item.material_code));
      resetFeedback.textContent = '案例已重置。仿真已加载，订单为空，库存恢复为场景初始数量。';
    } catch (error) {
      if (!signal.aborted) resetFeedback.textContent = error.message;
    } finally {
      form.inert = false;
      reset.disabled = loadTemplate.disabled = false;
    }
  };

  function addOrder(values = { lines: [{}] }) {
    const section = get('init-order-card').content.firstElementChild.cloneNode(true);
    const body = section.querySelector('tbody');
    for (const line of values.lines) addRow(body, lines, line);
    section.querySelector('[data-add-line]').onclick = () => addRow(body, lines);
    section.querySelector('[data-remove-order]').onclick = () => section.remove();
    orderList.append(section);
  }

  get('init-add-material').onclick = () => addRow(materialBody, materials);
  get('init-add-order').onclick = () => addOrder();
  loadTemplate.onclick = async () => {
    loadTemplate.disabled = reset.disabled = true;
    try {
      const example = await api('/api/data-init/template', { signal });
      materialBody.replaceChildren();
      orderList.replaceChildren();
      result.replaceChildren();
      feedback.textContent = '';
      for (const row of example.materials) addRow(materialBody, materials, row);
      for (const order of example.orders) addOrder(order);
    } catch (error) {
      if (!signal.aborted) feedback.textContent = error.message;
    } finally {
      loadTemplate.disabled = reset.disabled = false;
    }
  };

  form.onsubmit = async event => {
    event.preventDefault();
    submit.disabled = reset.disabled = true;
    feedback.textContent = '';
    result.replaceChildren();
    try {
      const data = {
        materials: readRows(materialBody),
        orders: [...orderList.children].map(section => ({ lines: readRows(section.querySelector('tbody')) })),
      };
      const imported = await api('/api/data-init', {
        method: 'POST', value: { ...data, batch_id: sameBatch(data) }, signal,
      });
      feedback.textContent = `新增库位 ${imported.materials.added.length} 个，沿用已有库位 ${imported.materials.kept.length} 个，待处理订单 ${imported.orders.length} 张。`;
      if (imported.orders.length) table(result, ['订单号', '状态', '交付点'], imported.orders.map(order => [
        order.order_id, order.status, order.delivery_point,
      ]), '');
    } catch (error) {
      if (!signal.aborted) feedback.textContent = error.message;
    } finally {
      submit.disabled = reset.disabled = false;
    }
  };

  void api('/api/stock', { signal }).then(stock => {
    for (const code of new Set(stock.map(row => row.material_code))) codes.append(new Option(code, code));
  }).catch(error => {
    if (!signal.aborted) feedback.textContent = error.message;
  });
}
