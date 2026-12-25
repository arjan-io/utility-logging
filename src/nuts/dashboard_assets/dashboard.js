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
  const width = 760, height = 230;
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
  const labelAt = index => options.time ? localTime(rows[index].time_utc)
    : options.year ? rows[index].date.slice(0, 4) + (rows[index].annualNote ? '*' : '')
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
  const every = Math.max(1, Math.ceil(rows.length / (options.compare ? 12 : 7)));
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
      const quality = item.quality && !options.hideEstimatesLabel ? row[item.quality] : null;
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
      tooltip.textContent = `${labelAt(index)} · ${item.label}: ${valueText(value, 3)} ${options.unit || ''}${quality === 'estimated' ? ' · benaderde waarde' : ''}`;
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
  const legend = document.createElement('div');
  legend.className = 'legend';
  series.forEach(item => {
    const entry = document.createElement('span');
    entry.style.setProperty('--color', item.color);
    entry.textContent = item.label;
    legend.append(entry);
  });
  host.append(legend);
  for (const row of rows) {
    if (!row.annualNote) continue;
    const note = document.createElement('p');
    note.className = 'unit';
    note.textContent = row.annualNote;
    host.append(note);
  }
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
    const required = year.year === Number(currentMonth.slice(0, 4))
      ? year.months.slice(0, Number(currentMonth.slice(5, 7)) - 1) : year.months;
    for (const key of keys) {
      const usable = month => Number.isFinite(month[key]) &&
        !['unknown', 'not_collected'].includes(month[quality]);
      const available = required.filter(usable);
      const partial = available.length < required.length;
      row[key] = available.length && (!partial || key === 'water_m3')
        ? available.reduce((sum, month) => sum + month[key], 0) : null;
      if (partial && row[key] != null) {
        const missing = required.filter(month => !usable(month)).map(month => monthLabel(month.date));
        row.annualNote = `${year.year}* · Subtotaal over ${available.length} van ${required.length} maanden. ` +
          `Ontbrekend: ${missing.join(', ')}.`;
      }
    }
    row[quality] = !row.annualNote && year.year !== Number(currentMonth.slice(0, 4)) &&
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
      [{key: 'water_m3', quality: 'water_quality', label: 'Water', color: COLORS.water}],
      {mode: 'column', month: true, unit: 'm³', hideEstimatesLabel: true}],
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
        hideEstimatesLabel: compareKey === 'water_m3',
        barDigits: container === 'gas-charts' ? 0 : undefined});
    const comparison = monthlyComparison(years, compareKey, quality);
    const comparisonId = 'compare-' + container + '-' + compareKey;
    panel(container, title + ' per kalendermaand', 'VIJF JAAR · STAVEN EN GEMIDDELDE LIJN',
      comparisonId, true);
    chart(comparisonId, title + ' per kalendermaand', comparison.rows,
      comparison.series, {mode: 'compare', compare: true, hideEstimatesLabel: compareKey === 'water_m3',
        unit, showBarValues: false});
  });
}

const HOUR = 3600000;
const dayPanels = [
  ['stroom', 'Stroom', 'import_total_kwh', 'kWh', [
    ['import_w', 'Afname', COLORS.electricityHigh], ['export_w', 'Teruglevering', COLORS.pv],
  ]],
  ['zon', 'Zonnepanelen', 'pv_generated_kwh', 'kWh', [['pv_w', 'Opwek', COLORS.pv]]],
  ['gas', 'Gas', 'gas_m3', 'm³', [['gas', 'Gas', COLORS.gas]]],
  ['water', 'Water', 'water_liters', 'liter', [['water', 'Water', COLORS.water]]],
];

function dayPlot(data, title, series, unit) {
  const day = data.day_chart;
  const start = Date.parse(day.start), end = Date.parse(day.end);
  const now = Date.parse(data.generated_at_utc);
  const left = 72, right = 554, bottom = 158, top = 26;
  const x = t => left + (t - start) / (end - start) * (right - left);
  const values = series.flatMap(([key]) => day[key].map(row => row.value)).filter(Number.isFinite);
  const peak = Math.max(...values, unit === 'm³' ? 0.04 : 4);
  const magnitude = 10 ** Math.floor(Math.log10(peak / 4));
  const step = Math.ceil(peak / 4 / magnitude) * magnitude;
  const y = v => bottom - v / (4 * step) * (bottom - top);
  const svg = svgNode('svg', {viewBox: '0 0 574 190', role: 'img', 'aria-label': title + ' vandaag in ' + unit});
  function label(px, py, text, anchor = 'middle', cls = 'axis') {
    const node = svgNode('text', {x: px, y: py, 'text-anchor': anchor, class: cls});
    node.textContent = text;
    svg.append(node);
  }
  for (let i = 0; i <= 4; i++) {
    const py = y(step * i);
    svg.append(svgNode('line', {x1: left, x2: right, y1: py, y2: py, class: 'gridline'}));
    label(left - 7, py + 4, valueText(step * i, 2) + ' ' + unit, 'end');
  }
  // Walk elapsed hours so both Dutch clock changes keep the correct positions.
  for (let time = start; time < end; time += HOUR) {
    const hour = localTime(time).slice(0, 2);
    if (Number(hour) % 3 === 0) label(x(time), 179, hour);
  }
  label(right, 179, '24');
  for (const [key, name, color] of series) {
    let points = [];
    function finish() {
      if (!points.length) return;
      const d = linePath(points, false);
      svg.append(svgNode('path', {d: d + ' L ' + points.at(-1)[0] + ' ' + bottom +
        ' L ' + points[0][0] + ' ' + bottom + ' Z', fill: color, opacity: .11}));
      svg.append(svgNode('path', {d, stroke: color, class: 'chart-line'}));
      points = [];
    }
    for (const row of day[key]) {
      const t = Date.parse(row.time_utc), v = row.value;
      if (t > now || !Number.isFinite(v)) { finish(); continue; }
      const px = x(t), py = y(v);
      let mark;
      if (unit === 'W') {
        points.push([px, py]);
        mark = svgNode('circle', {cx: px, cy: py, r: 2, fill: color});
      } else {
        const width = x(Math.min(now, t + HOUR)) - px;
        if (width <= 0) continue;
        mark = svgNode('rect', {x: px + width * .1, y: py, width: width * .8,
          height: bottom - py, fill: color, rx: 1});
        if (v === peak && width > 14 && v > 0) {
          label(px + width / 2, py - 4, valueText(v, 2), 'middle', 'peak');
        }
      }
      const tip = svgNode('title');
      tip.textContent = localTime(t) + ' · ' + name + ' ' + valueText(v, 3) + ' ' + unit;
      mark.append(tip);
      svg.append(mark);
    }
    finish();
  }
  if (!values.length) label((left + right) / 2, 94, 'Nog geen metingen');
  svg.append(svgNode('line', {x1: x(now), x2: x(now), y1: top - 4, y2: bottom,
    stroke: '#006c73', 'stroke-width': 1.7, 'stroke-dasharray': '3 3'}));
  label(Math.min(right - 4, x(now)), 15, localTime(now), 'middle', 'clock');
  return svg;
}

function renderToday(data) {
  const today = data.today_usage;
  const host = document.getElementById('overview-charts');
  for (const [tab, title, key, unit, series] of dayPanels) {
    let plot = document.getElementById('overview-' + tab);
    if (!plot) {
      const card = document.createElement('article');
      card.className = 'panel';
      const heading = document.createElement('div');
      heading.className = 'overview-title';
      const button = document.createElement('button');
      button.textContent = title;
      button.onclick = () => document.querySelector('[data-tab="' + tab + '"]').click();
      const summary = document.createElement('span');
      summary.id = 'today-' + tab;
      heading.append(button, summary);
      plot = document.createElement('div');
      plot.id = 'overview-' + tab;
      plot.className = 'chart';
      plot.onclick = () => button.click();
      card.append(heading, plot);
      if (series.length > 1) {
        const legend = document.createElement('div');
        legend.className = 'legend';
        for (const [, name, color] of series) {
          const entry = document.createElement('span');
          entry.style.setProperty('--color', color);
          entry.textContent = name;
          legend.append(entry);
        }
        card.append(legend);
      }
      host.append(card);
    }
    const summary = document.getElementById('today-' + tab);
    const value = document.createElement('strong');
    value.textContent = today[key] == null ? '—' :
      (today.estimated.includes(key) ? '≈ ' : '') + valueText(today[key], unit === 'liter' ? 0 : 1) + ' ' + unit;
    summary.replaceChildren(value, ' vandaag');
    if (tab === 'zon' && today.pv_at_utc) summary.append(' · ' + localTime(today.pv_at_utc));
    plot.replaceChildren(dayPlot(data, title, series, unit === 'kWh' ? 'W' : unit === 'liter' ? 'l' : unit));
  }
}

function renderCosts(data) {
  const body = document.getElementById('cost-rows');
  body.replaceChildren();
  for (const [date, name] of [[data.today, 'Vandaag'], [data.days.at(-1).date, 'Gisteren']]) {
    const costs = data.costs[date] || {};
    const values = ['electricity', 'gas', 'water'].map(key => costs[key]?.total_eur);
    values.push(values.every(Number.isFinite) ? values.reduce((a, b) => a + b, 0) : null);
    const row = document.createElement('tr');
    const header = document.createElement('th');
    header.scope = 'row';
    header.textContent = name;
    row.append(header);
    for (const amount of values) {
      const cell = document.createElement('td');
      cell.textContent = euro(amount);
      row.append(cell);
    }
    body.append(row);
  }
}

const meterFormat = new Intl.NumberFormat('nl-NL', {
  minimumFractionDigits: 3, maximumFractionDigits: 3,
});

function renderMeters(current) {
  const reading = (value, unit) => Number.isFinite(value) ? meterFormat.format(value) + ' ' + unit : '—';
  for (const flow of ['import', 'export']) {
    for (const register of ['high', 'low']) {
      document.getElementById(flow + '-' + register).textContent =
        reading(current[flow + '_' + register + '_kwh'], 'kWh');
    }
    document.getElementById(flow + '-stamp').textContent = localStamp(current.p1_at_utc);
  }
  document.getElementById('gas-meter').textContent = reading(current.gas_meter_m3, 'm³');
  document.getElementById('gas-stamp').textContent = localStamp(current.gas_at_utc);
  const water = current.water_meter;
  document.getElementById('water-meter').textContent = Number.isFinite(water?.liters)
    ? reading(water.liters / 1000, 'm³') : '—';
  document.getElementById('water-stamp').textContent = water?.status || 'Geen meting';
}

function renderWaterHistory(rows = []) {
  const body = document.getElementById('water-history');
  body.replaceChildren();
  body.closest('article').hidden = !rows.length;
  const volume = liters => liters == null ? '—' : meterFormat.format(liters / 1000);
  for (const row of rows) {
    const line = body.insertRow();
    const average = row.days > 0 ? valueText(row.usage_liters / row.days, 0) : '—';
    for (const value of [row.date, volume(row.actual), volume(row.usage_liters),
      row.days ?? '—', average]) {
      line.insertCell().textContent = value;
    }
  }
}

function renderTariff(code) {
  const badge = document.getElementById('tariff-indicator');
  badge.className = code === 1 ? 'low' : code === 2 ? 'high' : '';
  badge.textContent = code === 1 ? 'Daltarief' : code === 2 ? 'Normaaltarief' : 'Tarief onbekend';
}

function renderCurrent(current) {
  renderTariff(current.meter_tariff_code);
  renderMeters(current);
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
}

function notaHref(page, port) {
  const url = new URL('/nota', page.href);
  // The direct Pi dashboard has an HTTP port; HTTPS is terminated by the proxy.
  if (page.protocol === 'http:' && page.port) url.port = String(port);
  return url.href;
}

const liveInterval = 30000, dayInterval = 60000, historyInterval = 900000;
let timer, pending, lastDay = 0, lastHistory = 0, shownDate;
const onToday = () => document.getElementById('actueel').classList.contains('active');

async function refresh(force = false) {
  clearTimeout(timer);
  if (document.hidden) return;
  if (pending) {
    if (!force) return;
    pending.abort();
  }
  const request = new AbortController();
  pending = request;
  const timeout = setTimeout(() => request.abort(), 25000);
  const message = document.getElementById('message');
  const updated = document.getElementById('updated');
  async function load(path) {
    const response = await fetch(path, {cache: 'no-store', signal: request.signal});
    if (!response.ok) throw Error('Server tijdelijk niet beschikbaar');
    return response.json();
  }
  try {
    const historyDue = force || Date.now() - lastHistory >= historyInterval;
    const full = historyDue || !shownDate || Date.now() - lastDay >= dayInterval;
    let data = await load(full ? '/api/dashboard' : '/api/live');
    if (!full && shownDate !== data.today) data = await load('/api/dashboard');
    if (pending !== request) return;
    renderCurrent(data.current);
    if (data.day_chart) {
      document.querySelector('.nota-link').href = notaHref(location, data.nota_port);
      renderToday(data);
      renderWaterHistory(data.water_history);
      renderCosts(data);
      lastDay = Date.now();
      if (historyDue || data.today !== shownDate) {
        makeCharts(data);
        lastHistory = lastDay;
      }
      shownDate = data.today;
    }
    message.textContent = '';
    updated.textContent = 'Bijgewerkt ' + localTime(data.generated_at_utc);
    updated.classList.add('online');
  } catch (error) {
    if (pending !== request) return;
    renderTariff(null);
    updated.classList.remove('online');
    message.textContent = 'Bijwerken mislukt. We proberen het over 30 seconden opnieuw.';
    console.error(error);
  } finally {
    clearTimeout(timeout);
    if (pending === request) {
      pending = null;
      if (!document.hidden) {
        const delay = onToday() || message.textContent ? liveInterval : historyInterval;
        timer = setTimeout(() => refresh(), delay);
      }
    }
  }
}

document.querySelectorAll('.tabs button').forEach(button => button.addEventListener('click', () => {
  document.querySelectorAll('.tabs button').forEach(item =>
    item.classList.toggle('active', item === button));
  document.querySelectorAll('.tab-panel').forEach(panel =>
    panel.classList.toggle('active', panel.id === button.dataset.tab));
  document.querySelector('.intro h1').textContent = onToday() ? 'Actueel' : 'Inzicht in je verbruik';
  document.querySelector('.intro p:last-child').textContent = onToday()
    ? 'Je verbruik en opwek sinds middernacht.' : 'Actuele metingen en de bewaarde historie op één plek.';
  if (onToday()) refresh();
}));
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) return refresh(true);
  clearTimeout(timer);
  pending?.abort();
  pending = null;
});
document.getElementById('refresh').addEventListener('click', () => refresh(true));
refresh();
