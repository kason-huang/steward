const el = id => document.getElementById(id);
const seek = el('seek');
const play = el('play');
let timeline;
let time = 0;
let playing = false;
let lastTick, animationFrame;
let shownFrame = -1, shownStage = -1, shownCall = -1, shownVerdict = false;
const format = value => {
  const seconds = Math.max(0, Math.floor(value));
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
};
const findAt = (entries, time) => entries.findLastIndex(entry => entry.time <= time);
const finishTime = () => timeline.frames.at(-1).time;

function button(text, handler) {
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = text;
  button.onclick = handler;
  return button;
}

function render() {
  const frameIndex = Math.max(0, findAt(timeline.frames, time));
  if (frameIndex !== shownFrame) {
    shownFrame = frameIndex;
    const frame = timeline.frames[frameIndex];
    el('world').src = 'case/' + frame.world;
    el('ego').src = 'case/' + frame.ego;
  }
  const stageIndex = Math.max(0, findAt(timeline.stages, time));
  if (stageIndex !== shownStage) {
    shownStage = stageIndex;
    const stage = timeline.stages[stageIndex];
    el('stage').textContent = [stage.status, stage.stage, '交付点 ' + timeline.verdict.delivery.delivery_point].filter(Boolean).join(' · ');
    el('stock').replaceChildren();
    for (const [code, name] of Object.entries(timeline.material_names)) {
      const row = el('stock').insertRow();
      for (const value of [name, (stage.picked[code] ?? 0) + ' / 1', stage.stock[code]]) row.insertCell().textContent = value;
    }
  }
  const callIndex = findAt(timeline.business_calls, time);
  if (callIndex !== shownCall) {
    shownCall = callIndex;
    const list = el('calls');
    list.replaceChildren();
    for (const call of timeline.business_calls.slice(0, callIndex + 1)) {
      const row = document.createElement('li');
      const service = document.createElement('strong');
      service.textContent = call.service === 'orders' ? '下单系统' : '库存系统';
      row.append(format(call.time) + ' ', service, ' ' + call.method + ' ' + call.path + ' · HTTP ' + call.status);
      if (call.purpose) {
        const purpose = document.createElement('div');
        purpose.textContent = call.purpose;
        row.append(purpose);
      }
      list.append(row);
    }
    list.scrollTop = list.scrollHeight;
  }
  const complete = time >= finishTime();
  if (complete !== shownVerdict) {
    shownVerdict = complete;
    el('verdict').textContent = complete ? timeline.verdict.status : '';
    el('checks').hidden = !complete;
  }
  seek.value = time;
  el('clock').value = format(time) + ' / ' + format(finishTime());
}

function jump(target) {
  time = Math.min(finishTime(), Math.max(0, target));
  lastTick = undefined;
  render();
}

function playback(now) {
  if (!playing) return;
  if (lastTick !== undefined) {
    time = Math.min(finishTime(), time + (now - lastTick) / 1000 * Number(el('speed').value));
    render();
  }
  lastTick = now;
  if (time === finishTime()) {
    playing = false;
    play.textContent = '重播';
  } else animationFrame = requestAnimationFrame(playback);
}

function showObservation(observation) {
  const figure = el('observation');
  figure.querySelector('img').src = 'case/' + observation.image;
  figure.querySelector('figcaption').textContent = observation.label;
  figure.hidden = false;
}

async function init() {
  const response = await fetch('case/timeline.json');
  if (!response.ok) throw new Error('无法加载回放记录');
  timeline = await response.json();
  if (timeline.verdict?.status !== 'PASS' || !timeline.frames.length) throw new Error('该案例没有成功记录');
  let nextTime = finishTime();
  for (const call of [...timeline.business_calls].reverse()) {
    nextTime = call.time ?? nextTime;
    call.time = nextTime;
  }
  timeline.business_calls.sort((a, b) => a.time - b.time);
  el('order').textContent = timeline.order_id;
  for (const check of timeline.verdict.checks) {
    const li = document.createElement('li');
    li.textContent = check;
    el('checks').querySelector('ul').append(li);
  }
  for (const { label, time } of [
    { label: '建单', time: 0 },
    ...timeline.stages.filter((entry, index, items) => entry.stage && entry.stage !== items[index - 1]?.stage)
       .map(entry => ({ label: entry.stage, time: entry.time })),
    { label: '交付验收', time: finishTime() },
  ]) el('chapters').append(button(label, () => jump(time)));
  for (const item of timeline.observations) {
    el('photos').append(button(item.label, () => { jump(item.time); showObservation(item); }));
  }
  if (timeline.observations.length) showObservation(timeline.observations[0]);
  seek.max = finishTime();
  seek.disabled = el('restart').disabled = play.disabled = false;
  seek.oninput = () => jump(Number(seek.value));
  el('restart').onclick = () => {
    playing = false;
    cancelAnimationFrame(animationFrame);
    play.textContent = '播放';
    jump(0);
  };
  play.onclick = () => {
    playing = !playing;
    if (playing && time >= finishTime()) jump(0);
    lastTick = undefined;
    play.textContent = playing ? '暂停' : '播放';
    if (playing) animationFrame = requestAnimationFrame(playback);
    else cancelAnimationFrame(animationFrame);
  };
  render();
}

init().catch(error => {
  el('error').textContent = error.message;
  el('error').hidden = false;
});
