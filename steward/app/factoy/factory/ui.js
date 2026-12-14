export async function api(path, { method = 'GET', value, signal } = {}) {
  const response = await fetch(path, {
    method, signal,
    headers: value === undefined ? {} : { 'Content-Type': 'application/json' },
    body: value === undefined ? undefined : JSON.stringify(value),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || '请求失败');
  return data;
}

export function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

export function table(target, columns, rows, empty) {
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
