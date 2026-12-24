/* RentRiskAtlas — county explorer (home page).
   Loads sharded static JSON (no backend; analytics only with consent, see ga-init.js)
   and renders a searchable, filterable, sortable, paginated table with a
   side-by-side comparison tray. */
(function () {
  'use strict';

  var RATINGS = ['Very Low', 'Relatively Low', 'Relatively Moderate', 'Relatively High', 'Very High'];
  var FIELDS = ['fips', 'name', 'st', 'stName', 'r0', 'r1', 'r2', 'r3', 'r4', 'yoy', 'risk', 'ratingIdx', 'eal', 'pop', 'pctl', 'href'];
  var PER_PAGE = 50;
  var MAX_COMPARE = 4;

  var state = {
    all: [],
    byFips: {},
    q: '',
    st: '',
    rr: '',
    min: null,
    max: null,
    sort: 'pop',
    dir: -1,
    page: 1,
    compare: []
  };

  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function money(n) { return '$' + Number(n).toLocaleString('en-US'); }
  function compactMoney(n) {
    n = Number(n);
    if (n >= 1e9) return '$' + (n / 1e9).toFixed(2) + 'B';
    if (n >= 1e6) return '$' + (n / 1e6).toFixed(1) + 'M';
    if (n >= 1e3) return '$' + Math.round(n / 1e3).toLocaleString('en-US') + 'K';
    return '$' + Math.round(n).toLocaleString('en-US');
  }
  function pctDelta(v) {
    if (v == null) return '<span class="delta-flat">n/a</span>';
    var cls = v > 0 ? 'delta-up' : (v < 0 ? 'delta-down' : 'delta-flat');
    var sign = v > 0 ? '+' : (v < 0 ? '−' : '');
    return '<span class="' + cls + '">' + sign + Math.abs(v).toFixed(1) + '%</span>';
  }
  function ratingClass(rating) {
    return 'badge ' + String(rating || '').toLowerCase().replace(/[^a-z]+/g, '-');
  }
  function ratingBadge(rating) {
    return '<span class="' + ratingClass(rating) + '">' + esc(rating || '—') + '</span>';
  }

  function readUrl() {
    try {
      var p = new URLSearchParams(window.location.search);
      if (p.get('q')) state.q = p.get('q');
      if (p.get('st')) state.st = p.get('st');
      if (p.get('rr')) state.rr = p.get('rr');
      if (p.get('min')) state.min = Number(p.get('min'));
      if (p.get('max')) state.max = Number(p.get('max'));
      var s = p.get('sort');
      if (s && s.indexOf(':') > -1) {
        var parts = s.split(':');
        state.sort = parts[0];
        state.dir = parts[1] === 'asc' ? 1 : -1;
      }
      if (p.get('page')) state.page = Math.max(1, parseInt(p.get('page'), 10) || 1);
    } catch (e) { /* ignore malformed query */ }
  }

  function syncUrl() {
    try {
      var p = new URLSearchParams();
      if (state.q) p.set('q', state.q);
      if (state.st) p.set('st', state.st);
      if (state.rr) p.set('rr', state.rr);
      if (state.min != null) p.set('min', state.min);
      if (state.max != null) p.set('max', state.max);
      if (state.sort !== 'pop' || state.dir !== -1) p.set('sort', state.sort + ':' + (state.dir === 1 ? 'asc' : 'desc'));
      if (state.page > 1) p.set('page', state.page);
      var qs = p.toString();
      history.replaceState(null, '', qs ? '?' + qs : window.location.pathname);
    } catch (e) { /* history API unavailable (file://) */ }
  }

  function filtered() {
    var q = state.q.trim().toLowerCase();
    var tokens = q ? q.split(/\s+/) : [];
    var out = state.all.filter(function (c) {
      if (state.st && c.st !== state.st) return false;
      if (state.rr && RATINGS[c.ratingIdx] !== state.rr) return false;
      if (state.min != null && c.r2 < state.min) return false;
      if (state.max != null && c.r2 > state.max) return false;
      if (tokens.length) {
        var hay = (c.name + ' ' + c.st + ' ' + c.stName + ' ' + c.fips).toLowerCase();
        for (var i = 0; i < tokens.length; i++) {
          if (hay.indexOf(tokens[i]) === -1) return false;
        }
      }
      return true;
    });
    var key = state.sort;
    var dir = state.dir;
    out.sort(function (a, b) {
      var va = a[key], vb = b[key];
      if (key === 'name' || key === 'st' || key === 'stName' || key === 'fips') {
        return String(va).localeCompare(String(vb)) * dir;
      }
      if (va == null && vb == null) return 0;
      if (va == null) return 1;
      if (vb == null) return -1;
      return (va - vb) * dir;
    });
    return out;
  }

  function updateSelects() {
    $('ex-q').value = state.q;
    $('ex-state').value = state.st;
    $('ex-rating').value = state.rr;
    $('ex-min').value = state.min == null ? '' : state.min;
    $('ex-max').value = state.max == null ? '' : state.max;
    $('ex-sort').value = state.sort + ':' + (state.dir === 1 ? 'asc' : 'desc');
    if ($('ex-sort').selectedIndex === -1) {
      // custom sort/dir from a header click: pick closest option or leave select blank
      $('ex-sort').value = '';
    }
  }

  function renderActiveFilters() {
    var box = $('ex-active');
    var pills = [];
    if (state.q) pills.push(['q', 'Search: “' + state.q + '”']);
    if (state.st) {
      var row = state.byFips && state.all.filter(function (c) { return c.st === state.st; })[0];
      pills.push(['st', 'State: ' + (row ? row.stName : state.st)]);
    }
    if (state.rr) pills.push(['rr', 'Risk: ' + state.rr]);
    if (state.min != null) pills.push(['min', '2BR ≥ ' + money(state.min)]);
    if (state.max != null) pills.push(['max', '2BR ≤ ' + money(state.max)]);
    box.innerHTML = pills.map(function (p) {
      return '<span class="filter-pill">' + esc(p[1]) +
        '<button type="button" data-clear="' + p[0] + '" aria-label="Remove filter ' + esc(p[1]) + '">×</button></span>';
    }).join('');
  }

  function pageSlice(rows) {
    var pages = Math.max(1, Math.ceil(rows.length / PER_PAGE));
    if (state.page > pages) state.page = pages;
    if (state.page < 1) state.page = 1;
    var start = (state.page - 1) * PER_PAGE;
    return { rows: rows.slice(start, start + PER_PAGE), pages: pages, start: start };
  }

  function renderTable(rows) {
    var tbody = $('ex-tbody');
    var thead = $('ex-thead');
    var cols = [
      { key: 'name', label: 'County', sortable: true },
      { key: 'st', label: 'State', sortable: true },
      { key: 'r0', label: '0BR', sortable: true, num: true },
      { key: 'r1', label: '1BR', sortable: true, num: true },
      { key: 'r2', label: '2BR', sortable: true, num: true },
      { key: 'r3', label: '3BR', sortable: true, num: true },
      { key: 'r4', label: '4BR', sortable: true, num: true },
      { key: 'yoy', label: '2BR vs FY26', sortable: true, num: true },
      { key: 'risk', label: 'Risk score', sortable: true, num: true },
      { key: 'ratingIdx', label: 'Risk rating', sortable: true },
      { key: 'eal', label: 'EAL / yr', sortable: true, num: true },
      { key: 'pop', label: 'Population', sortable: true, num: true }
    ];
    var head = '<tr><th scope="col" class="center" title="Select up to 4 counties to compare">Compare</th>';
    cols.forEach(function (c) {
      var aria = '';
      var arrow = '';
      if (state.sort === c.key) {
        aria = ' aria-sort="' + (state.dir === 1 ? 'ascending' : 'descending') + '"';
      }
      var cls = (c.num ? 'num ' : '') + (c.sortable ? 'sort-btn' : '');
      head += '<th scope="col" class="' + cls + '"' + aria + '>' +
        (c.sortable
          ? '<button type="button" data-sort="' + c.key + '">' + esc(c.label) + '</button>'
          : esc(c.label)) + '</th>';
    });
    head += '</tr>';
    thead.innerHTML = head;

    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="13" class="center muted" style="padding:26px">No counties match these filters. Try clearing the search or widening the rent range.</td></tr>';
      return;
    }
    var html = rows.map(function (c) {
      var checked = state.compare.indexOf(c.fips) > -1;
      var rating = RATINGS[c.ratingIdx];
      return '<tr data-fips="' + c.fips + '"' + (checked ? ' class="selected"' : '') + '>' +
        '<td class="center"><input type="checkbox" data-cmp="' + c.fips + '"' + (checked ? ' checked' : '') +
        ' aria-label="Compare ' + esc(c.name) + ', ' + esc(c.st) + '"></td>' +
        '<td><a class="rowlink" href="' + esc(c.href) + '">' + esc(c.name) + '</a></td>' +
        '<td>' + esc(c.st) + '</td>' +
        '<td class="num">' + money(c.r0) + '</td>' +
        '<td class="num">' + money(c.r1) + '</td>' +
        '<td class="num"><strong>' + money(c.r2) + '</strong></td>' +
        '<td class="num">' + money(c.r3) + '</td>' +
        '<td class="num">' + money(c.r4) + '</td>' +
        '<td class="num">' + pctDelta(c.yoy) + '</td>' +
        '<td class="num">' + Number(c.risk).toFixed(1) + '</td>' +
        '<td>' + ratingBadge(rating) + '</td>' +
        '<td class="num">' + compactMoney(c.eal) + '</td>' +
        '<td class="num">' + Number(c.pop).toLocaleString('en-US') + '</td>' +
        '</tr>';
    }).join('');
    tbody.innerHTML = html;
  }

  function renderPager(total, pages, start) {
    var el = $('ex-pager');
    if (pages <= 1) {
      el.innerHTML = '<span class="pinfo">Showing all ' + total.toLocaleString('en-US') + ' matching counties</span>';
      return;
    }
    var cur = state.page;
    var nums = [];
    for (var i = 1; i <= pages; i++) {
      if (i === 1 || i === pages || Math.abs(i - cur) <= 2) nums.push(i);
    }
    // insert ellipses
    var parts = [];
    var prev = 0;
    nums.forEach(function (n) {
      if (n - prev > 1) parts.push('<span class="pinfo">…</span>');
      parts.push('<button type="button" class="btn' + (n === cur ? ' primary' : '') + '" data-page="' + n + '"' +
        (n === cur ? ' aria-current="page"' : '') + '>' + n + '</button>');
      prev = n;
    });
    el.innerHTML =
      '<button type="button" class="btn" data-page="' + (cur - 1) + '"' + (cur === 1 ? ' disabled' : '') + '>← Prev</button>' +
      parts.join('') +
      '<button type="button" class="btn" data-page="' + (cur + 1) + '"' + (cur === pages ? ' disabled' : '') + '>Next →</button>' +
      '<span class="pinfo">Rows ' + (start + 1).toLocaleString('en-US') + '–' +
      Math.min(start + PER_PAGE, total).toLocaleString('en-US') + ' of ' + total.toLocaleString('en-US') + '</span>';
  }

  function renderCompare() {
    var el = $('ex-compare');
    if (!state.compare.length) {
      el.innerHTML = '<h3>Compare counties</h3><p class="compare-empty">Tick up to four counties in the table to compare their rents, risk scores and expected annual loss side by side.</p>';
      return;
    }
    var picks = state.compare.map(function (f) { return state.byFips[f]; }).filter(Boolean);
    var head = '<tr><th scope="col">Measure</th>' + picks.map(function (c) {
      return '<th scope="col"><a href="' + esc(c.href) + '">' + esc(c.name) + ', ' + esc(c.st) + '</a> ' +
        '<button type="button" class="btn" style="padding:1px 7px;font-size:.78rem" data-uncmp="' + c.fips +
        '" aria-label="Remove ' + esc(c.name) + ' from comparison">×</button></th>';
    }).join('') + '</tr>';
    function row(label, fn, num) {
      return '<tr><th scope="row">' + label + '</th>' + picks.map(function (c) {
        return '<td' + (num ? ' class="num"' : '') + '>' + fn(c) + '</td>';
      }).join('') + '</tr>';
    }
    var body =
      row('0-bedroom FMR', function (c) { return money(c.r0); }, true) +
      row('1-bedroom FMR', function (c) { return money(c.r1); }, true) +
      row('2-bedroom FMR', function (c) { return '<strong>' + money(c.r2) + '</strong>'; }, true) +
      row('3-bedroom FMR', function (c) { return money(c.r3); }, true) +
      row('4-bedroom FMR', function (c) { return money(c.r4); }, true) +
      row('2BR vs FY2026', function (c) { return pctDelta(c.yoy); }, true) +
      row('Risk score (0–100)', function (c) { return Number(c.risk).toFixed(1); }, true) +
      row('Risk rating', function (c) { return ratingBadge(RATINGS[c.ratingIdx]); }) +
      row('Expected annual loss', function (c) { return compactMoney(c.eal); }, true) +
      row('2BR rent percentile (all counties)', function (c) { return Math.round(c.pctl) + 'th'; }, true) +
      row('Population (2024)', function (c) { return Number(c.pop).toLocaleString('en-US'); }, true);
    el.innerHTML = '<h3>Compare counties <span class="muted" style="font-weight:500;font-size:.85rem">(' + picks.length + ' of ' + MAX_COMPARE + ')</span></h3>' +
      '<div class="table-wrap"><table class="data"><thead>' + head + '</thead><tbody>' + body + '</tbody></table></div>' +
      '<p class="compare-note"><button type="button" class="btn" id="ex-cmp-clear">Clear comparison</button></p>';
    var btn = document.getElementById('ex-cmp-clear');
    if (btn) btn.addEventListener('click', function () { state.compare = []; refresh(); });
  }

  function refresh() {
    var rows = filtered();
    var slice = pageSlice(rows);
    renderActiveFilters();
    renderTable(slice.rows);
    renderPager(rows.length, slice.pages, slice.start);
    renderCompare();
    $('ex-status').innerHTML = '<strong>' + rows.length.toLocaleString('en-US') + '</strong> of ' +
      state.all.length.toLocaleString('en-US') + ' counties';
    updateSelects();
    syncUrl();
  }

  function parseRent(v) {
    if (v === '' || v == null) return null;
    var n = Number(String(v).replace(/[^0-9.]/g, ''));
    return isNaN(n) ? null : n;
  }

  function bindEvents() {
    var qEl = $('ex-q');
    var debounce;
    qEl.addEventListener('input', function () {
      clearTimeout(debounce);
      debounce = setTimeout(function () { state.q = qEl.value; state.page = 1; refresh(); }, 120);
    });
    $('ex-state').addEventListener('change', function (e) { state.st = e.target.value; state.page = 1; refresh(); });
    $('ex-rating').addEventListener('change', function (e) { state.rr = e.target.value; state.page = 1; refresh(); });
    $('ex-min').addEventListener('change', function (e) { state.min = parseRent(e.target.value); state.page = 1; refresh(); });
    $('ex-max').addEventListener('change', function (e) { state.max = parseRent(e.target.value); state.page = 1; refresh(); });
    $('ex-sort').addEventListener('change', function (e) {
      var v = e.target.value;
      if (!v) return;
      var p = v.split(':');
      state.sort = p[0];
      state.dir = p[1] === 'asc' ? 1 : -1;
      state.page = 1;
      refresh();
    });
    $('ex-reset').addEventListener('click', function () {
      state.q = ''; state.st = ''; state.rr = ''; state.min = null; state.max = null;
      state.sort = 'pop'; state.dir = -1; state.page = 1;
      refresh();
    });
    $('ex-thead').addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-sort]');
      if (!btn) return;
      var key = btn.getAttribute('data-sort');
      if (state.sort === key) {
        state.dir = -state.dir;
      } else {
        state.sort = key;
        state.dir = (key === 'name' || key === 'st') ? 1 : -1;
      }
      state.page = 1;
      refresh();
    });
    $('ex-tbody').addEventListener('change', function (e) {
      var cb = e.target.closest('input[data-cmp]');
      if (!cb) return;
      var fips = cb.getAttribute('data-cmp');
      var idx = state.compare.indexOf(fips);
      if (cb.checked) {
        if (idx === -1) {
          if (state.compare.length >= MAX_COMPARE) {
            cb.checked = false;
            $('ex-compare').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
            alert('You can compare up to ' + MAX_COMPARE + ' counties at a time. Remove one first.');
            return;
          }
          state.compare.push(fips);
        }
      } else if (idx > -1) {
        state.compare.splice(idx, 1);
      }
      refresh();
    });
    $('ex-compare').addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-uncmp]');
      if (!btn) return;
      var fips = btn.getAttribute('data-uncmp');
      state.compare = state.compare.filter(function (f) { return f !== fips; });
      refresh();
    });
    $('ex-pager').addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-page]');
      if (!btn || btn.disabled) return;
      state.page = Number(btn.getAttribute('data-page'));
      refresh();
      var top = document.getElementById('explorer');
      if (top) top.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    $('ex-active').addEventListener('click', function (e) {
      var btn = e.target.closest('button[data-clear]');
      if (!btn) return;
      var k = btn.getAttribute('data-clear');
      if (k === 'q') state.q = '';
      if (k === 'st') state.st = '';
      if (k === 'rr') state.rr = '';
      if (k === 'min') state.min = null;
      if (k === 'max') state.max = null;
      state.page = 1;
      refresh();
    });
  }

  function showError(msg) {
    var el = $('ex-status');
    if (el) el.innerHTML = '<span class="error-box">' + esc(msg) + '</span>';
    var tb = $('ex-tbody');
    if (tb) tb.innerHTML = '';
  }

  function boot(rows) {
    state.all = rows;
    rows.forEach(function (c) { state.byFips[c.fips] = c; });
    // state dropdown
    var seen = {};
    var opts = [];
    rows.forEach(function (c) {
      if (!seen[c.st]) { seen[c.st] = c.stName; }
    });
    Object.keys(seen).sort(function (a, b) { return seen[a].localeCompare(seen[b]); }).forEach(function (ab) {
      opts.push('<option value="' + esc(ab) + '">' + esc(seen[ab]) + ' (' + esc(ab) + ')</option>');
    });
    $('ex-state').insertAdjacentHTML('beforeend', opts.join(''));
    $('ex-rating').insertAdjacentHTML('beforeend', RATINGS.slice().reverse().map(function (r) {
      return '<option value="' + esc(r) + '">' + esc(r) + '</option>';
    }).join(''));
    readUrl();
    bindEvents();
    refresh();
  }

  function init() {
    if (!$('explorer')) return;
    $('ex-status').innerHTML = '<span class="loading">Loading 3,144 counties…</span>';
    fetch('data/manifest.json')
      .then(function (r) { if (!r.ok) throw new Error('manifest HTTP ' + r.status); return r.json(); })
      .then(function (manifest) {
        return Promise.all(manifest.shards.map(function (u) {
          return fetch(u).then(function (r) { if (!r.ok) throw new Error(u + ' HTTP ' + r.status); return r.json(); });
        })).then(function (parts) {
          var rows = [];
          parts.forEach(function (part) {
            part.forEach(function (a) {
              var o = {};
              for (var i = 0; i < FIELDS.length; i++) o[FIELDS[i]] = a[i];
              rows.push(o);
            });
          });
          boot(rows);
        });
      })
      .catch(function (err) {
        showError('Could not load the county database (' + err.message + '). Please refresh, or browse the state pages below.');
      });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
