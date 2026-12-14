import { api, element } from '/ui.js';

export function promptViewer(heading, orderUrl) {
  const open = element('button', 'DeepSeek 请求');
  open.className = 'prompt-open';
  heading.append(open);
  const dialog = element('dialog');
  dialog.className = 'prompt-dialog';
  dialog.setAttribute('aria-label', 'DeepSeek 请求');
  dialog.innerHTML = `
    <div class="prompt-bar"><strong>DeepSeek 请求</strong><span class="prompt-model"></span>
      <button data-close>关闭</button></div>
    <div class="prompt-bar"><button data-prev aria-label="上一次">←</button>
      <select aria-label="请求序号"></select><button data-next aria-label="下一次">→</button>
      <button data-latest>最新</button><span class="prompt-space"></span>
      <button data-format>查看 JSON</button><button data-copy>复制 JSON</button></div>
    <div class="prompt-note" role="status"></div>
    <div class="prompt-body" tabindex="0"></div>`;
  document.body.append(dialog);
  const get = selector => dialog.querySelector(selector);
  const select = get('select'), content = get('.prompt-body'), note = get('.prompt-note');
  const copy = get('[data-copy]'), format = get('[data-format]');
  const endpoint = orderUrl + '/prompts';
  let raw = false, data, source, timer, pending, revision = 0;
  function render() {
    format.textContent = raw ? '按消息查看' : '查看 JSON';
    content.replaceChildren();
    if (raw) content.append(element('pre', JSON.stringify(data, null, 2)));
    else {
      function section(title, value) {
        const group = element('section');
        group.append(element('h3', title));
        for (const block of Array.isArray(value) ? value : [value]) {
          const text = typeof block === 'string' ? block :
            block?.type === 'text' ? block.text : JSON.stringify(block, null, 2);
          group.append(element('pre', text));
        }
        content.append(group);
      }
      if (data.system) section('System · 系统指令', data.system);
      (data.messages || []).forEach((m, i) => section((i + 1) + ' · ' + m.role, m.content ?? m));
      if (data.tools) section('Tools · 工具定义', data.tools);
    }
    content.scrollTop = 0;
  }
  async function show(index) {
    if (index < 0 || index >= select.length) return;
    select.selectedIndex = index;
    get('[data-prev]').disabled = index === 0;
    get('[data-next]').disabled = index === select.length - 1;
    pending?.abort();
    const request = pending = new AbortController();
    copy.disabled = format.disabled = true;
    get('.prompt-model').textContent = '';
    content.textContent = '正在读取…';
    try {
      data = await api(endpoint + '/' + (index + 1), { signal: request.signal });
      if (request.signal.aborted) return;
      get('.prompt-model').textContent = [data.model, (data.messages?.length || 0) + ' 条消息'].filter(Boolean).join(' · ');
      copy.disabled = format.disabled = false;
      render();
    } catch (err) {
      if (!request.signal.aborted) content.textContent = err.message;
    }
  }
  async function refresh(version) {
    try {
      const list = await api(endpoint);
      if (version !== revision) return;
      const changed = source !== list.source || list.times.length < select.length;
      source = list.source;
      if (changed) select.replaceChildren();
      const initial = !select.length;
      for (let i = select.length; i < list.times.length; ++i) {
        select.add(new Option('#' + (i + 1) + '　' + new Date(list.times[i]).toLocaleTimeString('zh-CN', {hour12:false})));
      }
      note.textContent = !select.length ? '本单暂无模型请求。任务启动后会自动刷新。' :
        source === 'request' ? '共 ' + select.length + ' 次 · 发送时的请求体，不含 HTTP 请求头' :
        '共 ' + select.length + ' 步 · 根据历史会话还原，可能不含重试、压缩和发送时的格式转换。';
      if (initial && select.length) void show(select.length - 1);
      get('[data-next]').disabled = select.selectedIndex >= select.length - 1;
      get('[data-latest]').disabled = !select.length;
    } catch (err) {
      if (version === revision) note.textContent = err.message;
    } finally {
      if (version === revision) timer = setTimeout(() => refresh(version), 3500);
    }
  }
  open.onclick = () => {
    content.replaceChildren();
    select.replaceChildren();
    note.textContent = '正在读取…';
    get('.prompt-model').textContent = '';
    copy.disabled = format.disabled = get('[data-prev]').disabled = get('[data-next]').disabled = true;
    dialog.showModal();
    void refresh(++revision);
  };
  dialog.onclose = () => { ++revision; clearTimeout(timer); pending?.abort(); data = null; content.replaceChildren(); };
  get('[data-close]').onclick = () => dialog.close();
  get('[data-prev]').onclick = () => show(select.selectedIndex - 1);
  get('[data-next]').onclick = () => show(select.selectedIndex + 1);
  get('[data-latest]').onclick = () => show(select.length - 1);
  select.onchange = () => show(select.selectedIndex);
  format.onclick = () => { raw = !raw; render(); };
  copy.onclick = async () => {
    try { await navigator.clipboard.writeText(JSON.stringify(data, null, 2)); copy.textContent = '已复制'; }
    catch { copy.textContent = '复制失败'; }
    setTimeout(() => { copy.textContent = '复制 JSON'; }, 1600);
  };
}
