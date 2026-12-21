/* Small self-contained SVG charts: columns for totals, a spline for five-year averages. */
const COLORS = {
  electricityLow: '#df893e', electricityHigh: '#994816',
  pvLight: '#52be71', pv: '#15994b',
  gas: '#ffdc00', water: '#1274d6',
  average: '#263238',
};
const SOLAR_YEARS = ['#a4e7ac', '#7bd48c', COLORS.pvLight, COLORS.pv, '#086536'];
const YEAR_PALETTES = {
  import_total_kwh: ['#ffc386', COLORS.electricityLow, '#bd6223', COLORS.electricityHigh, '#703010'],
  export_total_kwh: SOLAR_YEARS,
  gas_m3: ['#fff49a', '#ffec55', COLORS.gas, '#ffc400', '#f5a900'],
  water_m3: ['#92d4ff', '#58b5fa', '#2994ed', COLORS.water, '#084d9e'],
  pv_generated_kwh: SOLAR_YEARS,
};
const SVG_NS = 'http://www.w3.org/2000/svg';
const svgNode = (tag, attrs = {}) => {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
};
const euro = value => value == null ? '—' :
  new Intl.NumberFormat('nl-NL', {style: 'currency', currency: 'EUR'}).format(value);
const valueText = (value, digits = 1) => value == null ? '—' :
  new Intl.NumberFormat('nl-NL', {maximumFractionDigits: digits}).format(value);
const barValue = (value, digits) => {
  if (value > 0 && value < (digits === 0 ? 0.5 : 0.05))
    return digits === 0 ? '<1' : '<0,1';
  return new Intl.NumberFormat('nl-NL', {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  }).format(value);
};
const localStamp = value => value ?
  new Date(value).toLocaleString('nl-NL', {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
    timeZone: 'Europe/Amsterdam',
  }) : 'geen meting';
const localTime = value => new Date(value).toLocaleTimeString('nl-NL', {
  hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Amsterdam',
});
const dateLabel = value => new Date(value + 'T12:00:00').toLocaleDateString('nl-NL', {
  day: 'numeric', month: 'short',
});
const monthLabel = value => new Date(value + 'T12:00:00').toLocaleDateString('nl-NL', {
  month: 'short',
});

function linePath(points, smooth) {
  if (!points.length) return '';
  let path = `M ${points[0][0]} ${points[0][1]}`;
  for (let i = 1; i < points.length; i++) {
    const [x, y] = points[i];
    if (!smooth) {
      path += ` L ${x} ${y}`;
      continue;
    }
    const previous = points[i - 1];
    const before = points[i - 2] || previous;
    const after = points[i + 1] || points[i];
    const c1x = previous[0] + (x - before[0]) / 6;
    const c1y = previous[1] + (y - before[1]) / 6;
    const c2x = x - (after[0] - previous[0]) / 6;
    const c2y = y - (after[1] - previous[1]) / 6;
    path += ` C ${c1x} ${c1y}, ${c2x} ${c2y}, ${x} ${y}`;
  }
  return path;
}

function chart(target, title, rows, series, options = {}) {
  const host = document.getElementById(target);
  host.replaceChildren();
  const width = options.overview && rows.length !== 31 ? 540 : 760;
  const height = options.overview && rows.length !== 31 ? 184 : 230;
  const left = 48, right = 17, top = 14, bottom = 35;
  const plotWidth = width - left - right, plotHeight = height - top - bottom;
  const barSeries = series.filter(item => item.type !== 'spline' && options.mode !== 'line');
  const lineSeries = options.mode === 'line' ? series : series.filter(item => item.type === 'spline');
  const visible = (row, item) => row[item.key] != null && Number.isFinite(row[item.key]) &&
    (!item.quality || !['unknown', 'not_collected'].includes(row[item.quality]));
  const values = rows.map(row => options.mode === 'stacked'
    ? barSeries.every(item => visible(row, item))
      ? barSeries.reduce((sum, item) => sum + row[item.key], 0) : 0
    : Math.max(0, ...series.map(item => visible(row, item) ? row[item.key] : 0)));
  const hasValue = rows.some(row => options.mode === 'stacked'
    ? barSeries.every(item => visible(row, item))
    : series.some(item => visible(row, item)));
  if (!hasValue) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    empty.textContent = 'Voor deze periode zijn geen metingen beschikbaar.';
    host.append(empty);
    return;
  }
  const maximum = Math.max(0.01, ...values) * 1.12;
  const y = value => top + plotHeight - value / maximum * plotHeight;
  const x = index => left + (index + 0.5) * plotWidth / rows.length;
  const labelAt = index => options.week
    ? new Date(rows[index].date + 'T12:00:00').toLocaleDateString('nl-NL', {weekday: 'short'})
    : options.time ? localTime(rows[index].time_utc)
    : options.overview && options.month ? monthLabel(rows[index].date)
    : options.year ? rows[index].date.slice(0, 4)
    : options.month ? rows[index].date.slice(0, 7)
    : options.compare ? monthLabel(rows[index].date)
    : dateLabel(rows[index].date);
  const svg = svgNode('svg', {
    viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': title,
  });
  host.append(svg);
  for (let index = 0; index <= 4; index++) {
    const tickY = top + plotHeight * index / 4;
    svg.append(svgNode('line', {
      x1: left, x2: width - right, y1: tickY, y2: tickY, class: 'gridline',
    }));
    const label = svgNode('text', {
      x: left - 7, y: tickY + 4, 'text-anchor': 'end', class: 'axis',
    });
    label.textContent = valueText(maximum * (4 - index) / 4, options.digits ?? 1);
    svg.append(label);
  }
  const every = options.overview && options.month ? 1 : Math.max(1, Math.ceil(rows.length / (options.compare ? 12 : 7)));
  rows.forEach((row, index) => {
    if (index % every !== 0 && index !== rows.length - 1) return;
    const label = svgNode('text', {
      x: x(index), y: height - 9, 'text-anchor': 'middle', class: 'axis',
    });
    label.textContent = labelAt(index);
    svg.append(label);
  });

  const slotWidth = plotWidth / rows.length;
  const digits = options.barDigits ?? (['kWh', 'liter'].includes(options.unit) ? 0 : 1);
  const groupedWidth = Math.min(slotWidth * 0.8, 52);
  rows.forEach((row, index) => {
    if (options.mode === 'stacked' && !barSeries.every(item => visible(row, item))) return;
    let stack = 0;
    barSeries.forEach((item, seriesIndex) => {
      const value = row[item.key];
      if (!visible(row, item)) return;
      const quality = item.quality ? row[item.quality] : null;
      const barWidth = options.mode === 'stacked'
        ? groupedWidth
        : groupedWidth / Math.max(barSeries.length, 1);
      const barX = options.mode === 'stacked'
        ? x(index) - groupedWidth / 2
        : x(index) - groupedWidth / 2 + seriesIndex * barWidth;
      const barTop = y(options.mode === 'stacked' ? stack + value : value);
      const barHeight = Math.max(0, y(options.mode === 'stacked' ? stack : 0) - barTop);
      const rect = svgNode('rect', {
        x: barX, y: barTop, width: Math.max(1, barWidth - 1),
        height: barHeight, fill: item.color,
        class: `chart-bar ${quality === 'estimated' ? 'estimated' : ''}`,
      });
      const tooltip = svgNode('title');
      const periodLabel = options.overview ? (options.month ? row.date.slice(0, 7) : dateLabel(row.date)) : labelAt(index);
      tooltip.textContent = `${periodLabel} · ${item.label}: ${valueText(value, 3)} ${options.unit || ''}${quality === 'estimated' ? ' · benaderde waarde' : ''}`;
      rect.append(tooltip);
      svg.append(rect);
      if (options.showBarValues !== false && value > 0 &&
          barHeight >= (barWidth < 38 ? 34 : 18)) {
        const labelX = barX + barWidth / 2;
        const labelY = barTop + barHeight / 2;
        const label = svgNode('text', {
          x: labelX, y: labelY,
          'text-anchor': 'middle', 'dominant-baseline': 'middle',
          class: 'bar-value',
        });
        label.textContent = barValue(value, digits);
        if (barWidth < 38) label.setAttribute('transform',
          `rotate(-90 ${labelX} ${labelY})`);
        svg.append(label);
      }
      if (options.mode === 'stacked') stack += value;
    });
    if (options.mode === 'stacked' && options.showBarValues !== false) {
      const total = svgNode('text', {
        x: x(index), y: y(stack) - 5, 'text-anchor': 'middle', class: 'bar-total',
      });
      total.textContent = barValue(stack, digits);
      if (total.textContent.length * 7 > slotWidth - 2) {
        total.setAttribute('textLength', slotWidth - 2);
        total.setAttribute('lengthAdjust', 'spacingAndGlyphs');
      }
      svg.append(total);
    }
  });

  lineSeries.forEach(item => {
    let segment = [];
    const finish = () => {
      if (!segment.length) return;
      svg.append(svgNode('path', {
        d: linePath(segment, item.type === 'spline'),
        stroke: item.color, class: 'chart-line',
      }));
      segment = [];
    };
    rows.forEach((row, index) => {
      const value = row[item.key];
      if (!visible(row, item)) {
        finish();
        return;
      }
      const cx = x(index), cy = y(value);
      segment.push([cx, cy]);
      const circle = svgNode('circle', {
        cx, cy, r: item.type === 'spline' ? 4 : rows.length > 40 ? 2.3 : 3.2,
        fill: item.type === 'spline' ? '#fff' : item.color,
        stroke: item.color,
        class: `chart-dot ${row[item.quality] === 'estimated' ? 'estimated' : ''}`,
      });
      const tooltip = svgNode('title');
      tooltip.textContent = `${labelAt(index)} · ${item.label}: ${valueText(value, 3)} ${options.unit || ''}`;
      circle.append(tooltip);
      svg.append(circle);
    });
    finish();
  });
  if (options.overview) return;
  const legend = document.createElement('div');
  legend.className = 'legend';
  series.forEach(item => {
    const entry = document.createElement('span');
    entry.style.setProperty('--color', item.color);
    entry.textContent = item.label;
    legend.append(entry);
  });
  host.append(legend);
}

function panel(parent, title, eyebrowText, id, wide = false) {
  const article = document.createElement('article');
  article.className = 'panel' + (wide ? ' wide' : '');
  const heading = document.createElement('div');
  heading.className = 'panel-heading';
  const intro = document.createElement('div');
  const eyebrow = document.createElement('p');
  eyebrow.className = 'eyebrow';
  eyebrow.textContent = eyebrowText;
  const titleElement = document.createElement('h2');
  titleElement.textContent = title;
  intro.append(eyebrow, titleElement);
  heading.append(intro);
  const plot = document.createElement('div');
  plot.id = id;
  plot.className = 'chart';
  article.append(heading, plot);
  document.getElementById(parent).append(article);
}

function monthlyComparison(years, key, quality) {
  const rows = Array.from({length: 12}, (_, index) => ({
    date: `2026-${String(index + 1).padStart(2, '0')}-01`,
  }));
  const series = [];
  years.forEach((year, index) => {
    const field = 'year_' + year.year;
    series.push({key: field, quality: field + '_quality',
      label: String(year.year), color: YEAR_PALETTES[key][index]});
    year.months.forEach((month, monthIndex) => {
      rows[monthIndex][field] = ['unknown', 'not_collected'].includes(month[quality])
        ? null : month[key];
      rows[monthIndex][field + '_quality'] = month[quality];
    });
  });
  rows.forEach(row => {
    const observed = series.map(item => row[item.key]).filter(value => value != null);
    row.average = observed.length ?
      observed.reduce((sum, value) => sum + value, 0) / observed.length : null;
  });
  series.push({key: 'average', label: 'Gemiddelde', color: COLORS.average, type: 'spline'});
  return {rows, series};
}

function yearlyRows(years, keys, quality, currentMonth) {
  return years.map(year => {
    const row = {date: year.year + '-01-01'};
    for (const key of keys) {
      const required = year.year === Number(currentMonth.slice(0, 4))
        ? year.months.slice(0, Number(currentMonth.slice(5, 7)) - 1) : year.months;
      row[key] = required.length && required.every(month => month[key] != null &&
        !['unknown', 'not_collected'].includes(month[quality]))
        ? required.reduce((sum, month) => sum + month[key], 0) : null;
    }
    row[quality] = year.year !== Number(currentMonth.slice(0, 4)) &&
      year.months.every(month => month[quality] === 'complete')
      ? 'complete' : 'estimated';
    return row;
  });
}

function makeCharts(data) {
  const days = data.days, months = data.months.slice(-13), years = data.years;
  const lowHigh = [
    {key: 'import_low_kwh', quality: 'electricity_quality', label: 'Dal', color: COLORS.electricityLow},
    {key: 'import_high_kwh', quality: 'electricity_quality', label: 'Normaal', color: COLORS.electricityHigh},
  ];
  const exportLowHigh = [
    {key: 'export_low_kwh', quality: 'electricity_quality', label: 'Dal', color: COLORS.pvLight},
    {key: 'export_high_kwh', quality: 'electricity_quality', label: 'Normaal', color: COLORS.pv},
  ];
  const definitions = [
    ['stroom-charts', 'Netafname', 'LAATSTE 24 UUR', 'power-import', data.recent.import_w,
      [{key: 'value', label: 'Afname', color: COLORS.electricityHigh}], {mode: 'line', time: true, unit: 'W', digits: 0}],
    ['stroom-charts', 'Teruglevering', 'LAATSTE 24 UUR', 'power-export', data.recent.export_w,
      [{key: 'value', label: 'Teruglevering', color: COLORS.pv}], {mode: 'line', time: true, unit: 'W', digits: 0}],
    ['stroom-charts', 'Stroomafname', 'LAATSTE 31 DAGEN', 'elec-days', days, lowHigh,
      {mode: 'stacked', unit: 'kWh'}],
    ['stroom-charts', 'Teruglevering', 'LAATSTE 31 DAGEN', 'export-days', days, exportLowHigh,
      {mode: 'stacked', unit: 'kWh'}],
    ['stroom-charts', 'Stroomafname', 'LAATSTE 13 VOLTOOIDE MAANDEN', 'elec-months', months, lowHigh,
      {mode: 'stacked', month: true, unit: 'kWh'}],
    ['stroom-charts', 'Teruglevering', 'LAATSTE 13 VOLTOOIDE MAANDEN', 'export-months', months, exportLowHigh,
      {mode: 'stacked', month: true, unit: 'kWh'}],
    ['gas-charts', 'Gasverbruik', 'LAATSTE 31 DAGEN', 'gas-days', days,
      [{key: 'gas_m3', quality: 'gas_quality', label: 'Gas', color: COLORS.gas}], {mode: 'column', unit: 'm³'}],
    ['gas-charts', 'Gasverbruik', 'LAATSTE 13 VOLTOOIDE MAANDEN', 'gas-months', months,
      [{key: 'gas_m3', quality: 'gas_quality', label: 'Gas', color: COLORS.gas}], {mode: 'column', month: true, unit: 'm³', barDigits: 0}],
    ['water-charts', 'Water per uur', 'LAATSTE 24 UUR', 'water-hours', data.recent.water_liters_per_hour,
      [{key: 'value', label: 'Water', color: COLORS.water}], {mode: 'column', time: true, unit: 'liter', digits: 0}],
    ['water-charts', 'Waterverbruik', 'LAATSTE 31 DAGEN', 'water-days', days,
      [{key: 'water_m3', quality: 'water_quality', label: 'Water', color: COLORS.water}], {mode: 'column', unit: 'm³'}],
    ['water-charts', 'Waterverbruik', 'LAATSTE 13 VOLTOOIDE MAANDEN', 'water-months', months,
      [{key: 'water_m3', quality: 'water_quality', label: 'Water', color: COLORS.water}], {mode: 'column', month: true, unit: 'm³'}],
    ['zon-charts', 'PV-vermogen', 'LAATSTE 24 UUR', 'pv-power', data.recent.pv_w,
      [{key: 'value', label: 'PV', color: COLORS.pv}], {mode: 'line', time: true, unit: 'W', digits: 0}],
    ['zon-charts', 'Opwek', 'LAATSTE 31 DAGEN', 'pv-days', days,
      [{key: 'pv_generated_kwh', quality: 'pv_quality', label: 'PV', color: COLORS.pv}], {mode: 'column', unit: 'kWh'}],
    ['zon-charts', 'Opwek', 'LAATSTE 13 VOLTOOIDE MAANDEN', 'pv-months', months,
      [{key: 'pv_generated_kwh', quality: 'pv_quality', label: 'PV', color: COLORS.pv}], {mode: 'column', month: true, unit: 'kWh'}],
  ];
  for (const container of ['stroom-charts', 'gas-charts', 'water-charts', 'zon-charts'])
    document.getElementById(container).replaceChildren();
  definitions.forEach(([container, title, eyebrow, id, rows, series, options]) => {
    panel(container, title, eyebrow, id);
    chart(id, title, rows, series, options);
  });
  const annual = [
    ['stroom-charts', 'Stroomafname', ['import_low_kwh', 'import_high_kwh'],
      'electricity_quality', lowHigh, 'kWh', 'import_total_kwh'],
    ['stroom-charts', 'Teruglevering', ['export_low_kwh', 'export_high_kwh'],
      'electricity_quality', exportLowHigh, 'kWh', 'export_total_kwh'],
    ['gas-charts', 'Gas', ['gas_m3'], 'gas_quality',
      [{key: 'gas_m3', quality: 'gas_quality', label: 'Gas', color: COLORS.gas}], 'm³', 'gas_m3'],
    ['water-charts', 'Water', ['water_m3'], 'water_quality',
      [{key: 'water_m3', quality: 'water_quality', label: 'Water', color: COLORS.water}], 'm³', 'water_m3'],
    ['zon-charts', 'Opwek', ['pv_generated_kwh'], 'pv_quality',
      [{key: 'pv_generated_kwh', quality: 'pv_quality', label: 'PV', color: COLORS.pv}], 'kWh', 'pv_generated_kwh'],
  ];
  annual.forEach(([container, title, keys, quality, annualSeries, unit, compareKey]) => {
    const id = 'annual-' + container + '-' + compareKey;
    panel(container, title + ' per jaar', 'VIJF KALENDERJAREN · LOPEND JAAR T/M VORIGE MAAND', id);
    chart(id, title + ' per jaar', yearlyRows(years, keys, quality, data.today.slice(0, 7)),
      annualSeries, {mode: keys.length > 1 ? 'stacked' : 'column', year: true, unit,
        barDigits: container === 'gas-charts' ? 0 : undefined});
    const comparison = monthlyComparison(years, compareKey, quality);
    const comparisonId = 'compare-' + container + '-' + compareKey;
    panel(container, title + ' per kalendermaand', 'VIJF JAAR · STAVEN EN GEMIDDELDE LIJN',
      comparisonId, true);
    chart(comparisonId, title + ' per kalendermaand', comparison.rows,
      comparison.series, {mode: 'compare', compare: true, unit, showBarValues: false});
  });
}

let overviewData;
let period = 7;

function renderHistory() {
  const data = overviewData;
  if (!data) return;
  const month = period === 12;
  const rows = (month ? data.months : data.days).slice(-period);
  const today = data.today_usage;
  const host = document.getElementById('overview-charts');
  host.replaceChildren();
  const metrics = [
    ['stroom', 'Stroomafname', 'import_total_kwh', 'kWh', [
      {key: 'import_low_kwh', label: 'Dal', quality: 'electricity_quality', color: COLORS.electricityLow},
      {key: 'import_high_kwh', label: 'Normaal', quality: 'electricity_quality', color: COLORS.electricityHigh},
    ]],
    ['zon', 'Zonnepanelen', 'pv_generated_kwh', 'kWh', [
      {key: 'pv_generated_kwh', label: 'Opwek', quality: 'pv_quality', color: COLORS.pv},
    ]],
    ['gas', 'Gas', 'gas_m3', 'm³', [
      {key: 'gas_m3', label: 'Gas', quality: 'gas_quality', color: COLORS.gas},
    ]],
    ['water', 'Water', 'water_liters', 'liter', [
      {key: 'water_liters', label: 'Water', quality: 'water_quality', color: COLORS.water},
    ]],
  ];
  for (const [tab, title, key, unit, series] of metrics) {
    const card = document.createElement('article');
    card.className = 'panel';
    const heading = document.createElement('div');
    heading.className = 'overview-title';
    const button = document.createElement('button');
    button.textContent = title;
    button.onclick = () => document.querySelector('[data-tab="' + tab + '"]').click();
    const summary = document.createElement('span');
    const value = document.createElement('strong');
    value.textContent = today[key] == null ? '—' :
      (today.estimated.includes(key) ? '≈ ' : '') + valueText(today[key], unit === 'liter' ? 0 : 1) + ' ' + unit;
    summary.append(value, ' vandaag');
    if (tab === 'zon' && today.pv_at_utc) summary.append(' · ' + localTime(today.pv_at_utc));
    heading.append(button, summary);
    const plot = document.createElement('div');
    plot.id = 'overview-' + tab;
    plot.className = period === 7 ? 'chart' : 'chart dense';
    plot.onclick = () => button.click();
    card.append(heading, plot);
    host.append(card);
    const observations = tab === 'water' ? rows.map(row => ({...row,
      water_liters: row.water_m3 == null ? null : row.water_m3 * 1000})) : rows;
    chart(plot.id, title + ' (' + unit + ')', observations, series, {
      mode: series.length > 1 ? 'stacked' : 'column', overview: true,
      unit, week: period === 7, month, digits: unit === 'liter' ? 0 : 1,
      barDigits: month ? 0 : undefined,
    });
  }
}

document.querySelectorAll('.periods button').forEach(button => {
  button.onclick = () => {
    period = Number(button.dataset.period);
    document.querySelectorAll('.periods button').forEach(item =>
      item.setAttribute('aria-pressed', String(item === button)));
    renderHistory();
  };
});

function makeOverview(data) {
  overviewData = data;
  const current = data.current;
  const watts = value => value == null ? '—' : valueText(value, 0) + ' W';
  const rate = (value, unit) => value == null ? '—' :
    new Intl.NumberFormat('nl-NL', {minimumFractionDigits: 2, maximumFractionDigits: 2}).format(value) + ' ' + unit;
  document.getElementById('gas-rate').textContent = rate(current.gas_m3_per_hour, 'm³/u');
  document.getElementById('water-rate').textContent = rate(current.water_liters_per_min, 'l/min');
  const net = current.import_w == null || current.export_w == null
    ? null : current.import_w - current.export_w;
  document.getElementById('solar-w').textContent = watts(current.pv_w);
  document.getElementById('house-w').textContent = watts(current.home_w);
  document.getElementById('grid-w').textContent = watts(net == null ? null : Math.abs(net));
  document.getElementById('grid-label').textContent = net < 0 ? 'Teruglevering' : net > 0 ? 'Netafname' : 'Net';
  document.getElementById('solar-arrow').className = current.pv_w > 0 ? 'sending' : '';
  document.getElementById('grid-arrow').className = net < 0 ? 'sending' : net > 0 ? 'receiving' : '';
  renderHistory();

  const costs = data.costs[data.days.at(-1).date] || {};
  const items = [['Stroom', costs.electricity?.total_eur], ['Gas', costs.gas?.total_eur],
    ['Water', costs.water?.total_eur]];
  const complete = items.every(([, amount]) => Number.isFinite(amount));
  items.push(['Totaal', complete ? items.reduce((sum, [, amount]) => sum + amount, 0) : null]);
  const list = document.getElementById('cost-cards');
  list.replaceChildren();
  for (const [name, amount] of items) {
    const item = document.createElement('div');
    const price = document.createElement('strong');
    price.textContent = euro(amount);
    item.append(name, price);
    list.append(item);
  }
}

function notaHref(page, port) {
  const url = new URL('/nota', page.href);
  // The direct Pi dashboard has an HTTP port; HTTPS is terminated by the proxy.
  if (page.protocol === 'http:' && page.port) url.port = String(port);
  return url.href;
}

async function refresh() {
  const message = document.getElementById('message');
  message.textContent = '';
  try {
    const response = await fetch('/api/dashboard', {cache: 'no-store'});
    if (!response.ok) throw Error('Server tijdelijk niet beschikbaar');
    const data = await response.json();
    document.querySelector('.nota-link').href = notaHref(location, data.nota_port);
    makeOverview(data);
    makeCharts(data);
    document.getElementById('updated').textContent = 'Bijgewerkt ' + localStamp(data.generated_at_utc);
  } catch (error) {
    message.textContent = 'De gegevens konden niet worden geladen. Probeer Vernieuwen opnieuw.';
    console.error(error);
  }
}
document.querySelectorAll('.tabs button').forEach(button => button.addEventListener('click', () => {
  document.querySelectorAll('.tabs button').forEach(item =>
    item.classList.toggle('active', item === button));
  document.querySelectorAll('.tab-panel').forEach(panel =>
    panel.classList.toggle('active', panel.id === button.dataset.tab));
}));
document.getElementById('refresh').addEventListener('click', refresh);
refresh();
