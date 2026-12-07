'use strict';

var page = document.querySelector('.trends-page');
var rangeSelect = document.querySelector('#trend-range');
var status = document.querySelector('#trend-status');
var charts = [
  ['online', 'online_count', '--chart-1'],
  ['candles', 'candles_total', '--chart-2'],
  ['wax', 'wax_total', '--chart-3'],
  ['season', 'season_candle_total', '--chart-4'],
  ['prestige', 'prestige_total', '--chart-5']
];
var loading = false;

function formatNumber(value) {
  return Number(value).toLocaleString('zh-CN');
}

function drawChart(id, points, key, color) {
  if (color.indexOf('--') === 0) {
    color = getComputedStyle(document.documentElement).getPropertyValue(color).trim() || '#007aff';
  }
  var svg = document.getElementById('trend-' + id);
  while (svg.firstChild) svg.removeChild(svg.firstChild);
  if (!points.length) {
    var label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    label.setAttribute('x', '400');
    label.setAttribute('y', '112');
    label.setAttribute('text-anchor', 'middle');
    label.textContent = '等待首个 5 分钟采样';
    svg.appendChild(label);
    return;
  }
  var values = points.map(function (item) { return item[key]; });
  var low = Math.min.apply(Math, values);
  var high = Math.max.apply(Math, values);
  var span = high - low || 1;
  var coords = values.map(function (value, index) {
    return [12 + (points.length < 2 ? 388 : index * 776 / (points.length - 1)), 200 - ((value - low) / span) * 176];
  });
  var path = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
  path.setAttribute('points', coords.map(function (point) { return point.join(','); }).join(' '));
  path.setAttribute('fill', 'none');
  path.setAttribute('stroke', color);
  path.setAttribute('stroke-width', '3');
  path.setAttribute('stroke-linecap', 'round');
  path.setAttribute('stroke-linejoin', 'round');
  svg.appendChild(path);
  var first = document.createElementNS('http://www.w3.org/2000/svg', 'text');
  first.setAttribute('x', '12');
  first.setAttribute('y', '216');
  first.textContent = new Date(points[0].sample_at * 1000).toLocaleString('zh-CN', {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'});
  svg.appendChild(first);
  var lastPoint = points[points.length - 1];
  var last = document.createElementNS('http://www.w3.org/2000/svg', 'text');
  last.setAttribute('x', '788');
  last.setAttribute('y', '216');
  last.setAttribute('text-anchor', 'end');
  last.textContent = new Date(lastPoint.sample_at * 1000).toLocaleString('zh-CN', {month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit'});
  svg.appendChild(last);
}

function renderRows(points) {
  var body = document.querySelector('#trend-rows');
  while (body.firstChild) body.removeChild(body.firstChild);
  if (!points.length) {
    var emptyRow = document.createElement('tr');
    var emptyCell = document.createElement('td');
    emptyCell.colSpan = 6;
    emptyCell.className = 'monitor-empty';
    emptyCell.textContent = '暂无采样数据';
    emptyRow.appendChild(emptyCell);
    body.appendChild(emptyRow);
    return;
  }
  points.slice(-12).reverse().forEach(function (item) {
    var row = document.createElement('tr');
    var values = [new Date(item.sample_at * 1000).toLocaleString('zh-CN'), item.online_count, item.candles_total, item.wax_total, item.season_candle_total, item.prestige_total];
    values.forEach(function (value) {
      var cell = document.createElement('td');
      cell.textContent = typeof value === 'number' ? formatNumber(value) : value;
      row.appendChild(cell);
    });
    body.appendChild(row);
  });
}

function refresh() {
  if (loading || !page) return;
  loading = true;
  var request = new XMLHttpRequest();
  request.open('GET', page.getAttribute('data-trends-endpoint') + '?range=' + encodeURIComponent(rangeSelect.value), true);
  request.setRequestHeader('Accept', 'application/json');
  request.timeout = 5000;
  request.onreadystatechange = function () {
    if (request.readyState !== 4) return;
    try {
      if (request.status < 200 || request.status >= 300) throw new Error('HTTP ' + request.status);
      var data = JSON.parse(request.responseText);
      var points = Array.isArray(data.points) ? data.points : [];
      charts.forEach(function (chart) {
        drawChart(chart[0], points, chart[1], chart[2]);
        var latest = points.length ? points[points.length - 1] : null;
        var latestId = chart[0] === 'season' ? 'season' : chart[0];
        var target = document.getElementById('trend-latest-' + latestId);
        target.textContent = latest ? formatNumber(latest[chart[1]]) : '暂无数据';
      });
      renderRows(points);
      status.textContent = points.length ? '每 5 分钟采样 · ' + points.length + ' 个数据点' : '采样任务运行后开始累积数据';
    } catch (error) {
      status.textContent = '趋势数据暂时不可用';
    }
    loading = false;
  };
  request.onerror = function () {
    status.textContent = '趋势数据暂时不可用';
    loading = false;
  };
  request.ontimeout = function () {
    status.textContent = '趋势数据暂时不可用';
    loading = false;
  };
  request.send(null);
}

if (rangeSelect) rangeSelect.addEventListener('change', refresh);
refresh();
window.setInterval(refresh, 60000);