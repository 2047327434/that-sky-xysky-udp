'use strict';

const page = document.querySelector('.trends-page');
const rangeSelect = document.querySelector('#trend-range');
const status = document.querySelector('#trend-status');
const number = value => Number(value).toLocaleString('zh-CN');
const charts = [
  ['online', 'online_count', '#258a67'],
  ['candles', 'candles_total', '#4778c7'],
  ['wax', 'wax_total', '#a46a27'],
  ['season', 'season_candle_total', '#7960ad'],
  ['prestige', 'prestige_total', '#bd7944'],
];
let loading = false;

function drawChart(id, points, key, color) {
  const svg = document.getElementById('trend-' + id);
  svg.replaceChildren();
  if (!points.length) {
    const label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    label.setAttribute('x', '400'); label.setAttribute('y', '112'); label.setAttribute('text-anchor', 'middle');
    label.textContent = '等待首个 5 分钟采样'; svg.append(label); return;
  }
  const values = points.map(item => item[key]);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const span = high - low || 1;
  const coords = values.map((value, index) => [
    12 + (points.length < 2 ? 388 : index * 776 / (points.length - 1)),
    200 - ((value - low) / span) * 176,
  ]);
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
  path.setAttribute('points', coords.map(point => point.join(',')).join(' '));
  path.setAttribute('fill', 'none'); path.setAttribute('stroke', color); path.setAttribute('stroke-width', '3');
  path.setAttribute('stroke-linecap', 'round'); path.setAttribute('stroke-linejoin', 'round'); svg.append(path);
  const first = document.createElementNS('http://www.w3.org/2000/svg', 'text');
  first.setAttribute('x', '12'); first.setAttribute('y', '216'); first.textContent = new Date(points[0].sample_at * 1000).toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }); svg.append(first);
  const last = document.createElementNS('http://www.w3.org/2000/svg', 'text');
  last.setAttribute('x', '788'); last.setAttribute('y', '216'); last.setAttribute('text-anchor', 'end'); last.textContent = new Date(points.at(-1).sample_at * 1000).toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }); svg.append(last);
}

function renderRows(points) {
  const body = document.querySelector('#trend-rows');
  body.replaceChildren();
  if (!points.length) {
    const row = document.createElement('tr'); const cell = document.createElement('td');
    cell.colSpan = 6; cell.className = 'monitor-empty'; cell.textContent = '暂无采样数据'; row.append(cell); body.append(row); return;
  }
  for (const item of points.slice(-12).reverse()) {
    const row = document.createElement('tr');
    const values = [new Date(item.sample_at * 1000).toLocaleString('zh-CN'), item.online_count, item.candles_total, item.wax_total, item.season_candle_total, item.prestige_total];
    for (const value of values) { const cell = document.createElement('td'); cell.textContent = typeof value === 'number' ? number(value) : value; row.append(cell); }
    body.append(row);
  }
}

async function refresh() {
  if (loading || !page) return;
  loading = true;
  try {
    const response = await fetch(`${page.dataset.trendsEndpoint}?range=${encodeURIComponent(rangeSelect.value)}`, { credentials: 'same-origin', cache: 'no-store' });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    const data = await response.json(); const points = Array.isArray(data.points) ? data.points : [];
    for (const [id, key, color] of charts) {
      drawChart(id, points, key, color);
      const latest = points.at(-1);
      const target = document.getElementById('trend-latest-' + (id === 'season' ? 'season' : id));
      target.textContent = latest ? number(latest[key]) : '暂无数据';
    }
    renderRows(points);
    status.textContent = points.length ? `每 5 分钟采样 · ${points.length} 个数据点` : '采样任务运行后开始累积数据';
  } catch {
    status.textContent = '趋势数据暂时不可用';
  } finally { loading = false; }
}
rangeSelect.addEventListener('change', refresh);
refresh();
setInterval(refresh, 60000);
