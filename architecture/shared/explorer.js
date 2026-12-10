/* Advanced RAG Architecture Explorer — shared engine (Vanilla JS, no dependencies, no network except own JSON).
 * Static visualisation only: it never calls a model, embedding API, database or LangSmith.
 * Data strings are rendered with textContent / setAttribute only. */
(function () {
  'use strict';
  var SVGNS = 'http://www.w3.org/2000/svg';
  var LANES = ['BROWSER', 'BACKEND', 'EXTERNAL'];
  var LANE_X = { BROWSER: [0, 330], BACKEND: [350, 1010], EXTERNAL: [1030, 1330] };
  var GAP_X = { 'BROWSER|BACKEND': 340, 'BACKEND|EXTERNAL': 1020 };
  var ROW = 44, TOP = 56, BOX_H = 34, FLOW_W = 1340;
  var KIND_COLOR = { DIRECT_CALL: '#334155', HTTP_REQUEST: '#1d4ed8', HTTP_RESPONSE: '#1d4ed8', EXTERNAL_REQUEST: '#6d28d9',
    EXTERNAL_RESPONSE: '#6d28d9', DB_CONNECT: '#0f766e', DB_QUERY: '#0f766e', DB_RESPONSE: '#0f766e', DATA_TRANSFER: '#64748b',
    CALLBACK: '#0e7490', CONDITIONAL: '#a15c07', ERROR: '#b91c1c', STATE_UPDATE: '#be185d', RENDER: '#be185d' };
  var KIND_KO = { FUNCTION: '함수', METHOD: '메서드', CLASS: '클래스', OBJECT: '객체', CALLBACK: '콜백', REACT_COMPONENT: 'React 컴포넌트',
    REACT_HOOK: 'React 상태 변경', UI_ELEMENT: 'DOM 요소', LIBRARY_CALL: '라이브러리 호출', EXTERNAL_SERVICE: '외부 서비스',
    DATA_OBJECT: '데이터', DECISION: '분기 조건' };
  var EDGE_KO = { DIRECT_CALL: '함수 호출', HTTP_REQUEST: 'HTTP 요청', HTTP_RESPONSE: 'HTTP 응답', EXTERNAL_REQUEST: '외부 API 요청',
    EXTERNAL_RESPONSE: '외부 API 응답', DB_CONNECT: 'DB 연결', DB_QUERY: 'SQL 요청', DB_RESPONSE: 'SQL 결과', DATA_TRANSFER: '데이터 전달·반환',
    CALLBACK: '콜백', CONDITIONAL: '조건부 분기', ERROR: '오류 반환', STATE_UPDATE: '상태 변경', RENDER: '렌더링' };
  var LOC_KO = { BROWSER: 'A. 사용자 브라우저', BACKEND: 'B. FastAPI 백엔드', EXTERNAL: 'C. 외부 서비스', OFFLINE_SCRIPT: '별도 Python 스크립트 (서버 경로 아님)' };
  var SRC_KO = { PUBLIC_VERIFIED: '공개 소스 검증됨', NOT_PUBLIC: '소스 미공개 (NOT_PUBLIC)', LIBRARY: '외부 라이브러리', EXTERNAL: '외부 서비스' };
  var LEARN_KO = { PREVIOUS: '이전 학습 / 준비', CURRENT: '오늘 학습', FUTURE: '후속 학습' };
  var IMPL_KO = { IMPLEMENTED: '구현됨', PARTIAL: '부분 구현', NOT_IMPLEMENTED: '미구현' };
  var EXEC_KO = { ACTIVE: '실행', CONDITIONAL: '조건부', INACTIVE: '미실행' };
  var EXT_KO = { db_connect: 'DB 연결', db_query: 'SQL 요청', embedding_api: 'Embedding API', chat_api: 'Chat API', trace_api: 'LangSmith' };

  var D = null, IX = null, S = null, ui = {};

  /* ---------- helpers ---------- */
  function el(tag, attrs, text) {
    var e = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) { if (attrs[k] !== null && attrs[k] !== undefined) e.setAttribute(k, attrs[k]); });
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }
  function sv(tag, attrs, text) {
    var e = document.createElementNS(SVGNS, tag);
    if (attrs) Object.keys(attrs).forEach(function (k) { if (attrs[k] !== null && attrs[k] !== undefined) e.setAttribute(k, attrs[k]); });
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }
  function $(id) { return document.getElementById(id); }
  function textWidth(s, size) { var w = 0; for (var i = 0; i < s.length; i++) w += s.charCodeAt(i) > 0x2e80 ? size : size * 0.58; return w; }
  function fit(s, size, max) { if (textWidth(s, size) <= max) return s; while (s.length > 1 && textWidth(s + '…', size) > max) s = s.slice(0, -1); return s + '…'; }
  function safeUrl(u) { return typeof u === 'string' && /^https:\/\//.test(u) ? u : null; }
  function toast(msg) { ui.toast.textContent = msg; ui.toast.hidden = false; clearTimeout(ui.toastT); ui.toastT = setTimeout(function () { ui.toast.hidden = true; }, 4200); }
  function announce(msg) { ui.live.textContent = msg; }

  /* ---------- data index ---------- */
  function index(d) {
    var ix = { sym: {}, occ: {}, edge: {}, block: {}, scen: d.flow.scenarios, symOcc: {}, pipeOcc: {}, pipeEdges: {}, blockSyms: {}, pipeModes: {} };
    d.fm.symbols.forEach(function (s) { ix.sym[s.symbol_id] = s; s.block_ids.forEach(function (b) { (ix.blockSyms[b] = ix.blockSyms[b] || []).push(s.symbol_id); }); });
    d.blocks.blocks.forEach(function (b) { ix.block[b.block_id] = b; });
    d.flow.occurrences.forEach(function (o) {
      ix.occ[o.occurrence_id] = o; (ix.symOcc[o.symbol_id] = ix.symOcc[o.symbol_id] || []).push(o.occurrence_id);
      (ix.pipeOcc[o.pipeline_id] = ix.pipeOcc[o.pipeline_id] || []).push(o);
    });
    d.flow.edges.forEach(function (e) { ix.edge[e.edge_id] = e; var p = ix.occ[e.from].pipeline_id; (ix.pipeEdges[p] = ix.pipeEdges[p] || []).push(e); });
    d.flow.scenarios.forEach(function (s) { var m = ix.pipeModes[s.pipeline_id] = ix.pipeModes[s.pipeline_id] || {}; s.modes.forEach(function (x) { m[x] = true; }); });
    Object.keys(ix.pipeOcc).forEach(function (p) { ix.pipeOcc[p].sort(function (a, b) { return a.order - b.order; }); });
    return ix;
  }
  function scenariosFor(p, m) { return IX.scen.filter(function (s) { return s.pipeline_id === p && s.modes.indexOf(m) >= 0; }); }
  function pipeline(id) { return D.flow.pipelines.filter(function (p) { return p.pipeline_id === id; })[0]; }
  function currentScenario() { return IX.scen.filter(function (s) { return s.scenario_id === S.scenario; })[0]; }
  function modesOf(p) { return D.flow.modes.filter(function (m) { return IX.pipeModes[p] && IX.pipeModes[p][m]; }); }

  /* ---------- router (hash rule shared by web and standalone) ---------- */
  function parseHash() {
    var out = {}, bad = []; (location.hash || '').replace(/^#/, '').split('&').forEach(function (kv) {
      if (!kv) return; var i = kv.indexOf('='), k, v;
      try { k = decodeURIComponent(i < 0 ? kv : kv.slice(0, i)); v = i < 0 ? '' : decodeURIComponent(kv.slice(i + 1)); }
      catch (e) { bad.push(kv.slice(0, 40)); return; }  // malformed %-escape: skip the pair, keep the page usable
      out[k] = v;
    });
    Object.defineProperty(out, 'bad', { value: bad, enumerable: false });
    return out;
  }
  function buildHash() {
    var sc = currentScenario(), parts = ['pipeline=' + S.pipeline, 'mode=' + S.mode.toLowerCase(), 'scenario=' + encodeURIComponent(sc ? sc.scenario_key : '')];
    if (S.sel) parts.push((S.sel.type === 'occ' ? 'node' : S.sel.type) + '=' + encodeURIComponent(S.sel.id));
    if (S.step >= 0) parts.push('step=' + (S.step + 1));
    return '#' + parts.join('&');
  }
  function writeHash(push) {
    var h = buildHash(); if (h === location.hash) return;
    S.ignoreHash = h;
    try { if (push) history.pushState(null, '', h); else history.replaceState(null, '', h); }
    catch (e) { if (push) location.hash = h; }
  }
  function applyHash(initial) {
    var h = parseHash(), notes = h.bad.length ? ['잘못된 주소 형식 무시: ' + h.bad.join(', ')] : [];
    var p = h.pipeline && pipeline(h.pipeline) ? h.pipeline : null;
    if (h.pipeline && !p) notes.push('알 수 없는 파이프라인: ' + h.pipeline);
    S.pipeline = p || 'query';
    var modes = modesOf(S.pipeline), m = (h.mode || '').toUpperCase();
    if (h.mode && modes.indexOf(m) < 0) { notes.push('이 경로에서 지원하지 않는 모드: ' + h.mode + ' → ' + (modes.indexOf(D.flow.default_mode) >= 0 ? D.flow.default_mode : modes[0])); m = null; }
    S.mode = m || (modes.indexOf(S.mode) >= 0 ? S.mode : (modes.indexOf(D.flow.default_mode) >= 0 ? D.flow.default_mode : modes[0]));
    pickScenario(h.scenario, notes);
    S.sel = null; S.step = -1;
    var alias = (D.change && D.change.id_aliases) || {};
    var t = h.node !== undefined ? 'occ' : h.edge !== undefined ? 'edge' : h.block !== undefined ? 'block' : null;
    if (t) {
      var raw = t === 'occ' ? h.node : h[t], id = alias[raw] || raw;
      var ok = t === 'occ' ? IX.occ[id] && IX.occ[id].pipeline_id === S.pipeline : t === 'edge' ? IX.edge[id] && IX.occ[IX.edge[id].from].pipeline_id === S.pipeline : !!IX.block[id];
      if (ok) S.sel = { type: t, id: id }; else notes.push('요소를 찾을 수 없습니다: ' + raw);
    }
    if (h.release && D.release && h.release !== D.release.release_id) notes.push('링크의 릴리스(' + h.release + ')가 현재 릴리스(' + D.release.release_id + ')와 다릅니다. 현재 릴리스로 표시합니다.');
    renderAll(!initial);
    if (h.step && S.sel === null) { var n = parseInt(h.step, 10); var sc = currentScenario(); if (n >= 1 && sc && n <= sc.edge_ids.length) setStep(n - 1, true); }
    else if (S.sel) select(S.sel.type, S.sel.id, { noHash: true, keepPopup: false, open: true });
    if (notes.length) toast(notes.join(' · '));
    writeHash(false);
  }
  function pickScenario(key, notes) {
    var list = scenariosFor(S.pipeline, S.mode), pd = pipeline(S.pipeline).default_scenario;
    var found = list.filter(function (s) { return s.scenario_key === key; })[0];
    if (key && !found && notes) notes.push('이 모드에 없는 시나리오: ' + key);
    found = found || list.filter(function (s) { return s.scenario_key === pd; })[0] || list[0];
    S.scenario = found ? found.scenario_id : null;
  }

  /* ---------- layout skeleton ---------- */
  function buildShell(root) {
    root.textContent = '';
    var app = el('div', { 'class': 'ax-app' });
    var top = el('header', { 'class': 'ax-top', role: 'banner' });
    top.appendChild(el('span', { 'class': 'ax-brand' }, 'Architecture Explorer'));
    var nav = el('nav', { 'aria-label': 'Chapter 선택' }), ul = el('ul', { 'class': 'ax-chapters' });
    D.chapters.chapters.forEach(function (c) {
      var li = el('li'), label = 'CH' + String(c.number).padStart(2, '0');
      if (c.status === 'PUBLISHED' && c.route) {
        var a = el('a', { href: c.chapter_id === D.release.chapter_id ? '#' : (D.boot.chapterBase + c.route), title: c.title }, label);
        if (c.chapter_id === D.release.chapter_id) { a.setAttribute('aria-current', 'page'); a.addEventListener('click', function (ev) { ev.preventDefault(); }); }
        else if (D.boot.standalone) { a.setAttribute('href', '#'); a.addEventListener('click', function (ev) { ev.preventDefault(); toast('독립 HTML에는 현재 Chapter만 들어 있습니다. 웹 버전에서 다른 Chapter를 여세요.'); }); }
        li.appendChild(a);
      } else {
        var sp = el('span', { 'class': 'ax-ch-off', tabindex: '0', role: 'link', 'aria-disabled': 'true', title: label + ' 준비 중' }, label);
        sp.appendChild(el('span', { 'class': 'ax-sr' }, ' 준비 중'));
        sp.addEventListener('click', function () { toast(label + '은(는) 준비 중입니다. 검증된 완료 코드가 확보되면 공개됩니다.'); });
        sp.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); sp.click(); } });
        li.appendChild(sp);
      }
      ul.appendChild(li);
    });
    nav.appendChild(ul); top.appendChild(nav);

    var tabs = el('div', { 'class': 'ax-group', role: 'group', 'aria-label': '실행 경로' });
    D.flow.pipelines.forEach(function (p) {
      var b = el('button', { type: 'button', 'data-pipeline': p.pipeline_id, title: p.description, id: 'ax-tab-' + p.pipeline_id }, p.label);
      b.addEventListener('click', function () { setPipeline(p.pipeline_id); });
      tabs.appendChild(b);
    });
    top.appendChild(tabs);
    var mg = el('div', { 'class': 'ax-group', role: 'group', 'aria-label': '실행 모드' });
    mg.appendChild(el('span', { 'class': 'ax-group-label' }, '모드'));
    D.flow.modes.forEach(function (m) {
      var b = el('button', { type: 'button', 'data-mode': m, 'aria-pressed': 'false' }, m);
      b.addEventListener('click', function () { setMode(m); }); mg.appendChild(b);
    });
    top.appendChild(mg);
    var sl = el('label', { 'class': 'ax-group' }); sl.appendChild(el('span', { 'class': 'ax-group-label' }, '시나리오'));
    ui.scenario = el('select', { id: 'ax-scenario', 'aria-label': '시나리오' });
    ui.scenario.addEventListener('change', function () { setScenario(ui.scenario.value); });
    sl.appendChild(ui.scenario); top.appendChild(sl);

    var st = el('div', { 'class': 'ax-group', role: 'group', 'aria-label': '단계별 시연' });
    [['ax-reset', '⏮', '처음으로 (초기화)', function () { stopPlay(); setStep(-1); }],
      ['ax-prev', '◀', '이전 단계', function () { stopPlay(); setStep(Math.max(0, S.step - 1)); }],
      ['ax-play', '▶ 재생', '자동 재생 / 정지', togglePlay],
      ['ax-next', '▶|', '다음 단계', function () { stopPlay(); nextStep(); }]].forEach(function (b) {
      var x = el('button', { type: 'button', id: b[0], title: b[2], 'aria-label': b[2] }, b[1]); x.addEventListener('click', b[3]); st.appendChild(x);
    });
    ui.stepLabel = el('span', { 'class': 'ax-step-label', id: 'ax-step-label', 'aria-live': 'off' }, '전체 경로');
    st.appendChild(ui.stepLabel); top.appendChild(st);
    top.appendChild(el('span', { 'class': 'ax-spacer' }));
    [['ax-compare', '변경 비교', showCompare], ['ax-verify', '검증 상태', showRelease], ['ax-help', '도움말', showHelp], ['ax-full', '전체 화면', toggleFull]].forEach(function (b) {
      var x = el('button', { type: 'button', id: b[0] }, b[1]); x.addEventListener('click', b[2]); top.appendChild(x);
    });
    app.appendChild(top);

    ui.strip = el('div', { 'class': 'ax-strip', id: 'ax-strip', role: 'status', 'aria-live': 'polite' });
    app.appendChild(ui.strip);

    var main = el('main', { 'class': 'ax-main', id: 'ax-main' });
    main.appendChild(buildPane('left', '실제 실행 흐름', true));
    ui.splitter = el('div', { 'class': 'ax-splitter', role: 'separator', tabindex: '0', 'aria-orientation': 'vertical', 'aria-label': '좌우 분할 조절 (←/→)',
      'aria-valuemin': '25', 'aria-valuemax': '75', 'aria-valuenow': '55', id: 'ax-splitter' });
    main.appendChild(ui.splitter);
    main.appendChild(buildPane('right', '강의안 Building Block', false));
    app.appendChild(main);

    ui.pop = el('section', { 'class': 'ax-pop', id: 'ax-pop', role: 'dialog', 'aria-modal': 'false', 'aria-labelledby': 'ax-pop-title', hidden: '' });
    var ph = el('div', { 'class': 'ax-pop-head' }); ui.popTitle = el('h2', { id: 'ax-pop-title' });
    var pc = el('button', { type: 'button', id: 'ax-pop-close', 'aria-label': '닫기 (Esc)' }, '닫기');
    pc.addEventListener('click', function () { closePopup(true); });
    ph.appendChild(ui.popTitle); ph.appendChild(pc); ui.pop.appendChild(ph);
    ui.popBody = el('div', { 'class': 'ax-pop-body', id: 'ax-pop-body' }); ui.pop.appendChild(ui.popBody);
    app.appendChild(ui.pop);
    ui.tip = el('div', { 'class': 'ax-tip', id: 'ax-tip', hidden: '', role: 'tooltip' }); app.appendChild(ui.tip);
    ui.toast = el('div', { 'class': 'ax-toast', id: 'ax-toast', hidden: '', role: 'alert' }); app.appendChild(ui.toast);
    ui.live = el('div', { 'class': 'ax-sr', 'aria-live': 'polite', id: 'ax-live' }); app.appendChild(ui.live);
    root.appendChild(app);
    makeDraggable(ui.pop, ph);
    setupSplitter();
  }
  function buildPane(side, title, isFlow) {
    var pane = el('section', { 'class': 'ax-pane', id: 'ax-' + side, 'aria-label': title });
    var bar = el('div', { 'class': 'ax-pane-bar' }); bar.appendChild(el('h2', null, title));
    var z = { scale: 1 }; ui[side] = z;
    [['−', '축소', function () { zoom(side, 1 / 1.2); }], ['+', '확대', function () { zoom(side, 1.2); }]].forEach(function (b, i) {
      var x = el('button', { type: 'button', 'aria-label': (side === 'left' ? '왼쪽 ' : '오른쪽 ') + b[1], id: 'ax-' + side + (i ? '-zin' : '-zout') }, b[0]);
      x.addEventListener('click', b[2]); bar.appendChild(x);
      if (!i) { z.label = el('span', { 'class': 'ax-zoom-val', id: 'ax-' + side + '-zoom' }, '100%'); }
    });
    bar.insertBefore(z.label, bar.lastChild);
    var fitb = el('button', { type: 'button', id: 'ax-' + side + '-fit' }, '화면 맞춤'); fitb.addEventListener('click', function () { fitPane(side); }); bar.appendChild(fitb);
    var foc = el('button', { type: 'button', id: 'ax-' + side + '-focus', 'aria-pressed': 'false' }, '집중'); foc.addEventListener('click', function () { toggleFocus(side); }); bar.appendChild(foc);
    if (!isFlow) {
      var lab = el('label'); var cb = el('input', { type: 'checkbox', id: 'ax-badges', checked: '' });
      cb.addEventListener('change', function () { ui.badgeLayer && ui.badgeLayer.classList.toggle('ax-off', !cb.checked); });
      lab.appendChild(cb); lab.appendChild(document.createTextNode(' 구현·실행 상태 배지')); bar.appendChild(lab);
    }
    pane.appendChild(bar);
    var vp = el('div', { 'class': 'ax-viewport', id: 'ax-' + side + '-vp', tabindex: '0', 'aria-label': title + ' 영역 (드래그로 이동, Ctrl+휠로 확대)' });
    z.vp = vp; pane.appendChild(vp); setupPan(side);
    if (!isFlow) {
      var lg = el('div', { 'class': 'ax-legend', id: 'ax-legend' });
      [['#2976b5', '이전 학습'], ['#c76a10', '오늘 학습'], ['#a6b0bc', '후속 학습']].forEach(function (x) {
        var s = el('span'); var w = el('span', { 'class': 'ax-sw' }); w.style.background = x[0]; s.appendChild(w); s.appendChild(document.createTextNode(x[1])); lg.appendChild(s);
      });
      lg.appendChild(el('span', null, '· 색상은 학습 범위만 뜻한다(구현 완료·실행 순서 아님). 구현·실행 상태는 블록 아래 배지로 표시.'));
      pane.appendChild(lg);
    } else {
      var lg2 = el('div', { 'class': 'ax-legend' });
      [['#334155', '함수 호출'], ['#1d4ed8', 'HTTP'], ['#6d28d9', '외부 API'], ['#0f766e', 'DB(PostgreSQL)'], ['#a15c07', '조건부'], ['#b91c1c', '오류'], ['#be185d', '상태·렌더링']].forEach(function (x) {
        var s = el('span'); var w = el('span', { 'class': 'ax-sw' }); w.style.background = x[0]; s.appendChild(w); s.appendChild(document.createTextNode(x[1])); lg2.appendChild(s);
      });
      lg2.appendChild(el('span', null, '· 점선 = 반환 · 회색 점선 상자 = 이 시나리오에서 실행 안 됨'));
      pane.appendChild(lg2);
    }
    return pane;
  }

  /* ---------- left: execution flow ---------- */
  function renderFlow() {
    var occs = IX.pipeOcc[S.pipeline] || [], edges = IX.pipeEdges[S.pipeline] || [];
    var h = TOP + occs.length * ROW + 20, pfx = 'ax-l-';
    var svg = sv('svg', { 'class': 'ax-flow-svg', viewBox: '0 0 ' + FLOW_W + ' ' + h, width: FLOW_W, height: h, role: 'group', 'aria-label': pipeline(S.pipeline).label + ' 실행 흐름' });
    svg.dataset.baseW = FLOW_W; svg.dataset.baseH = h;
    var defs = sv('defs');
    Object.keys(KIND_COLOR).forEach(function (k) {
      var m = sv('marker', { id: pfx + 'arrow-' + k, viewBox: '0 0 10 10', refX: '9', refY: '5', markerWidth: '7', markerHeight: '7', orient: 'auto-start-reverse' });
      m.appendChild(sv('path', { d: 'M0,0 L10,5 L0,10 z', fill: KIND_COLOR[k] })); defs.appendChild(m);
    });
    svg.appendChild(defs);
    LANES.forEach(function (l) {
      var x = LANE_X[l];
      svg.appendChild(sv('rect', { 'class': 'ax-lane-bg ax-lane-' + l, x: x[0], y: 0, width: x[1] - x[0], height: h, rx: 8 }));
      var lane = D.flow.lanes.filter(function (a) { return a.lane_id === l; })[0];
      svg.appendChild(sv('text', { 'class': 'ax-lane-title', x: x[0] + 12, y: 28 }, lane ? lane.label : l));
    });
    var box = {};
    occs.forEach(function (o, i) {
      var lx = LANE_X[o.lane], x = lx[0] + 12 + o.depth * 24, w = Math.max(200, lx[1] - lx[0] - 24 - o.depth * 24), y = TOP + i * ROW;
      box[o.occurrence_id] = { x: x, y: y, w: w, h: BOX_H, cy: y + BOX_H / 2, lane: o.lane, depth: o.depth, i: i };
    });
    var eg = sv('g', { 'class': 'ax-edges' }), ng = sv('g', { 'class': 'ax-nodes' });
    var gapUse = {}, rightUse = {}, leftUse = {};
    edges.forEach(function (e, idx) {
      var a = box[e.from], b = box[e.to]; if (!a || !b) return;
      var d, lx, ly, pos, col = KIND_COLOR[e.kind] || '#334155';
      if (a.lane !== b.lane) {
        var la = LANES.indexOf(a.lane), lb = LANES.indexOf(b.lane), key = la < lb ? a.lane + '|' + b.lane : b.lane + '|' + a.lane;
        var n = gapUse[key] = (gapUse[key] || 0) + 1, gx = GAP_X[key] + ((n % 5) - 2) * 3;
        var off = e.direction === 'RETURN' ? 6 : -6;
        var sx = la < lb ? a.x + a.w : a.x, ex = la < lb ? b.x : b.x + b.w;
        d = 'M' + sx + ',' + (a.cy + off) + ' H' + gx + ' V' + (b.cy + off) + ' H' + ex; pos = [gx, (a.cy + b.cy) / 2 + off];
        lx = la < lb ? sx + 6 : sx - 6; ly = a.cy + off - 4;
        e._labelAnchor = la < lb ? 'start' : 'end';
      } else if (e.direction === 'CALL' && b.i > a.i && b.x > a.x + 4) {
        var k = leftUse[e.from] = (leftUse[e.from] || 0) + 1, vx = a.x + 6 + (k - 1) * 3;
        d = 'M' + vx + ',' + (a.y + a.h) + ' V' + b.cy + ' H' + b.x; pos = [vx, (a.y + a.h + b.cy) / 2];
      } else {
        var lane = LANE_X[a.lane], r = rightUse[a.lane] = ((rightUse[a.lane] || 0) + 1) % 6, rx = lane[1] - 4 - r * 2.5;
        var ax = a.x + a.w, bx = b.x + b.w;
        d = 'M' + ax + ',' + (a.cy + 4) + ' H' + rx + ' V' + (b.cy - 4) + ' H' + bx; pos = [rx, (a.cy + b.cy) / 2];
      }
      var g = sv('g', { 'class': 'ax-edge ax-ek-' + (e.kind === 'ERROR' ? 'ERROR' : e.direction), 'data-edge-id': e.edge_id, 'data-kind': e.kind, tabindex: '0', role: 'button',
        'aria-label': e.label });
      g._detail = '연결: ' + IX.occ[e.from].label + ' → ' + IX.occ[e.to].label + ' · ' + EDGE_KO[e.kind];
      g.appendChild(sv('path', { 'class': 'ax-edge-line', d: d, stroke: col, 'marker-end': 'url(#' + pfx + 'arrow-' + e.kind + ')' }));
      g.appendChild(sv('path', { 'class': 'ax-edge-hit', d: d }));
      if (lx !== undefined) g.appendChild(sv('text', { 'class': 'ax-edge-label', x: lx, y: ly, 'text-anchor': e._labelAnchor }, fit(e.label, 10.5, 300)));
      var st = sv('g', { 'class': 'ax-edge-step' }); st.appendChild(sv('circle', { r: 7 })); st.appendChild(sv('text', { y: 3 }));
      g.appendChild(st); g._pos = pos; g._st = st;
      eg.appendChild(g); bindHover(g, 'edge', e.edge_id);
    });
    occs.forEach(function (o) {
      var b = box[o.occurrence_id], s = IX.sym[o.symbol_id];
      var g = sv('g', { 'class': 'ax-node', 'data-occ-id': o.occurrence_id, 'data-kind': s.kind, 'data-lane': o.lane, 'data-role': s.chapter_role, tabindex: '0', role: 'button',
        'aria-label': o.label });
      g._detail = o.label + ' (' + LOC_KO[s.location] + ')';
      g.appendChild(sv('rect', { 'class': 'ax-node-box', x: b.x, y: b.y, width: b.w, height: b.h, rx: s.kind === 'DECISION' ? 14 : 6 }));
      g.appendChild(sv('text', { 'class': 'ax-node-text', x: b.x + 8, y: b.y + 15 }, fit(o.label, 12.5, b.w - 16)));
      g.appendChild(sv('text', { 'class': 'ax-node-kind', x: b.x + 8, y: b.y + 28 }, KIND_KO[s.kind] + (s.source.status === 'PUBLIC_VERIFIED' ? ' · 소스 ✓' : '') + (s.chapter_role === 'PREVIOUS_HANDOFF' ? ' · 이전 Chapter 인계' : s.chapter_role === 'OPTIONAL' ? ' · 선택 관측' : '')));
      g.appendChild(sv('text', { 'class': 'ax-node-tag', x: b.x + b.w - 8, y: b.y + 28, 'text-anchor': 'end' }));
      ng.appendChild(g); bindHover(g, 'occ', o.occurrence_id);
    });
    svg.appendChild(eg); svg.appendChild(ng);
    ui.left.vp.textContent = ''; ui.left.vp.appendChild(svg); ui.left.svg = svg; ui.box = box;
    svg.addEventListener('click', onSvgClick); svg.addEventListener('keydown', onSvgKey);
    applyScale('left');
  }

  /* ---------- right: building blocks ---------- */
  function renderBlocks() {
    var doc = new DOMParser().parseFromString(D.svgText, 'image/svg+xml');
    var svg = document.importNode(doc.documentElement, true);
    svg.dataset.baseW = svg.getAttribute('width'); svg.dataset.baseH = svg.getAttribute('height');
    svg.setAttribute('aria-label', '강의안 전체 아키텍처 Building Block (블록을 선택할 수 있음)');
    svg.setAttribute('role', 'group');
    var layer = sv('g', { 'class': 'ax-badges', 'aria-hidden': 'true' });
    D.blocks.blocks.forEach(function (b) {
      var a = b.svg_anchor, g = svg.querySelector('[data-block-id="' + b.block_id + '"]');
      if (!g) return;
      g._detail = '학습 상태 ' + LEARN_KO[b.learning_state] + ' · ' + IMPL_KO[b.implementation_state]; relabel(g);
      bindHover(g, 'block', b.block_id);
      var i1 = badge(a.x + 6, a.y + a.height - 17, IMPL_KO[b.implementation_state], b.implementation_state === 'IMPLEMENTED' ? '#dcfce7' : b.implementation_state === 'PARTIAL' ? '#fef3c7' : '#f1f5f9', '#1e293b');
      var e1 = badge(a.x + a.width - 64, a.y + a.height - 17, '', '#fff', '#1e293b'); e1.setAttribute('data-exec-for', b.block_id);
      layer.appendChild(i1); layer.appendChild(e1);
    });
    svg.appendChild(layer); ui.badgeLayer = layer;
    if ($('ax-badges') && !$('ax-badges').checked) layer.classList.add('ax-off');
    ui.right.vp.textContent = ''; ui.right.vp.appendChild(svg); ui.right.svg = svg;
    svg.addEventListener('click', onSvgClick); svg.addEventListener('keydown', onSvgKey);
  }
  function badge(x, y, text, fill, ink) {
    var g = sv('g', { 'class': 'ax-badge' });
    g.appendChild(sv('rect', { x: x, y: y, width: 58, height: 14, rx: 7, fill: fill, stroke: '#64748b' }));
    g.appendChild(sv('text', { x: x + 29, y: y + 11, 'text-anchor': 'middle', fill: ink }, text));
    return g;
  }

  /* ---------- state application ---------- */
  function activeSets() {
    var sc = currentScenario(), occ = {}, edge = {};
    if (sc) { sc.occurrence_ids.forEach(function (o) { occ[o] = 1; }); sc.edge_ids.forEach(function (e, i) { edge[e] = i + 1; }); }
    return { sc: sc, occ: occ, edge: edge };
  }
  function blockExecState(bid, act) {
    var syms = IX.blockSyms[bid] || [], pocc = IX.pipeOcc[S.pipeline] || [];
    var mine = pocc.filter(function (o) { return syms.indexOf(o.symbol_id) >= 0; });
    if (mine.some(function (o) { return act.occ[o.occurrence_id]; })) return 'ACTIVE';
    if (mine.length && IX.scen.some(function (s) { return s.pipeline_id === S.pipeline && s.kind === 'EXECUTION' && mine.some(function (o) { return s.occurrence_ids.indexOf(o.occurrence_id) >= 0; }); })) return 'CONDITIONAL';
    return 'INACTIVE';
  }
  function applyState() {
    var act = activeSets();
    ui.left.svg.querySelectorAll('.ax-node').forEach(function (g) {
      var id = g.getAttribute('data-occ-id'), on = !!act.occ[id];
      g.classList.toggle('ax-inactive', !on);
      g.querySelector('.ax-node-tag').textContent = on ? '' : '미실행';
    });
    ui.left.svg.querySelectorAll('.ax-edge').forEach(function (g) {
      var id = g.getAttribute('data-edge-id'), n = act.edge[id];
      g.classList.toggle('ax-inactive', !n);
      var st = g._st;
      if (n) {
        st.setAttribute('transform', 'translate(' + g._pos[0] + ',' + g._pos[1] + ')'); st.querySelector('text').textContent = n; st.style.display = '';
      } else st.style.display = 'none';
    });
    ui.right.svg.querySelectorAll('[data-exec-for]').forEach(function (g) {
      var s = blockExecState(g.getAttribute('data-exec-for'), act);
      g.querySelector('text').textContent = EXEC_KO[s];
      g.querySelector('rect').setAttribute('fill', s === 'ACTIVE' ? '#ffe8cc' : s === 'CONDITIONAL' ? '#e7f5ff' : '#ffffff');
      g.querySelector('rect').setAttribute('stroke-dasharray', s === 'INACTIVE' ? '3 2' : '');
    });
    document.querySelectorAll('[data-pipeline]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-pipeline') === S.pipeline)); });
    var modes = modesOf(S.pipeline);
    document.querySelectorAll('[data-mode]').forEach(function (b) {
      var m = b.getAttribute('data-mode'); b.setAttribute('aria-pressed', String(m === S.mode)); b.disabled = modes.indexOf(m) < 0;
      b.title = modes.indexOf(m) < 0 ? '이 경로는 ' + modes.join('/') + '만 지원' : '';
    });
    ui.scenario.textContent = '';
    scenariosFor(S.pipeline, S.mode).forEach(function (s) { var o = el('option', { value: s.scenario_id }, s.label); if (s.scenario_id === S.scenario) o.selected = true; ui.scenario.appendChild(o); });
    renderStrip(act.sc);
    ui.left.svg.querySelectorAll('.ax-node, .ax-edge').forEach(relabel);
    applyHighlight();
  }
  // accessible name comes from the visible text (WCAG 2.5.3 label-in-name); the detail is the description
  // axe/AT read the SVG <text> runs back to back, so the name starts with them joined exactly as rendered.
  function visibleText(g) {
    return [].filter.call(g.querySelectorAll('text'), function (t) { return t.textContent && !t.closest('[style*="display: none"]'); })
      .map(function (t) { return t.textContent; }).join('');
  }
  function relabel(g) { g.setAttribute('aria-label', visibleText(g) + (g._detail ? ' — ' + g._detail : '')); }
  function renderStrip(sc) {
    var s = ui.strip; s.textContent = '';
    if (!sc) { s.appendChild(el('span', null, '이 조합에는 시나리오가 없습니다.')); return; }
    s.appendChild(el('strong', null, pipeline(S.pipeline).label + ' · ' + S.mode + ' · ' + sc.label));
    s.appendChild(el('span', null, sc.description));
    var o = sc.outcome; s.appendChild(el('span', null, '결과: ' + (o.http_status === null ? '' : 'HTTP ' + o.http_status + ' · ') + o.result + ' · chain ' + o.chain));
    var ex = el('span', { 'class': 'ax-ext' }); ex.appendChild(document.createTextNode('외부 호출(시나리오 기준): '));
    var any = false;
    Object.keys(sc.external_calls).forEach(function (k) { if (sc.external_calls[k]) { any = true; ex.appendChild(el('span', null, EXT_KO[k] + ' ' + sc.external_calls[k] + '회')); } });
    if (!any) ex.appendChild(el('span', null, sc.kind === 'HANDOFF_EXPLANATION' ? '이 Chapter 실행 없음 (설명용)' : '0회'));
    s.appendChild(ex);
    var note = S.pipeline === 'observability' ? '선택 실습 경로: 교수자가 승인해 실행하는 별도 스크립트가 합성 입력으로 실제 LangSmith에 Trace를 전송·조회한다. 질의응답 서버와 무관하며 운영 검증은 NOT_VERIFIED입니다.'
      : sc.kind === 'HANDOFF_EXPLANATION' ? '이 Chapter에서 실행하지 않는 설명용 경로입니다 (이전 Chapter 인계).'
      : S.mode === 'LIVE' ? 'LIVE 경로는 코드·단위 테스트에 근거한 설명이며 실제 운영 검증(원격 CI·클라우드)은 NOT_VERIFIED입니다.' : null;
    if (note) s.appendChild(el('span', { 'class': 'ax-disclaimer' }, note));
    s.appendChild(el('span', { 'class': 'ax-disclaimer' }, '정적 시각화 — 이 페이지는 모델·Embedding·DB·LangSmith에 어떤 요청도 보내지 않습니다.'));
    if (S.step >= 0) s.appendChild(el('span', { 'class': 'ax-demo' }, '시연 중: 사전 검증된 실행 경로 재생 (실제 런타임·API 호출 아님)'));
  }

  /* ---------- selection & highlight ---------- */
  function relatedFor(sel) {
    var r = { occ: {}, occ2: {}, edge: {}, edge2: {}, block: {} };
    if (!sel) return r;
    var pe = IX.pipeEdges[S.pipeline] || [];
    if (sel.type === 'occ') {
      var o = IX.occ[sel.id], s = IX.sym[o.symbol_id];
      r.occ[sel.id] = 1;
      (IX.symOcc[o.symbol_id] || []).forEach(function (x) { if (x !== sel.id && IX.occ[x].pipeline_id === S.pipeline) r.occ2[x] = 1; });
      pe.forEach(function (e) { if (e.from === sel.id || e.to === sel.id) r.edge2[e.edge_id] = 1; });
      s.block_ids.forEach(function (b) { r.block[b] = 1; });
    } else if (sel.type === 'edge') {
      var e = IX.edge[sel.id]; r.edge[sel.id] = 1; r.occ2[e.from] = 1; r.occ2[e.to] = 1;
      [e.from, e.to].forEach(function (x) { IX.sym[IX.occ[x].symbol_id].block_ids.forEach(function (b) { r.block[b] = 1; }); });
    } else if (sel.type === 'block') {
      r.block[sel.id] = 1;
      var syms = IX.blockSyms[sel.id] || [];
      (IX.pipeOcc[S.pipeline] || []).forEach(function (x) { if (syms.indexOf(x.symbol_id) >= 0) r.occ[x.occurrence_id] = 1; });
      pe.forEach(function (e) { var a = r.occ[e.from], b = r.occ[e.to]; if (a && b) r.edge[e.edge_id] = 1; else if (a || b) r.edge2[e.edge_id] = 1; });
    }
    return r;
  }
  function applyHighlight() {
    var r = relatedFor(S.sel), stepE = null, visited = {};
    if (S.step >= 0) {
      var sc = currentScenario(); stepE = sc.edge_ids[S.step]; for (var i = 0; i < S.step; i++) visited[sc.edge_ids[i]] = 1;
      var e = IX.edge[stepE]; r = { occ: {}, occ2: {}, edge: {}, edge2: {}, block: {} };
      [e.from, e.to].forEach(function (x) { IX.sym[IX.occ[x].symbol_id].block_ids.forEach(function (b) { r.block[b] = 1; }); });
    }
    ui.left.svg.querySelectorAll('.ax-node').forEach(function (g) {
      var id = g.getAttribute('data-occ-id');
      var isStep = stepE && (IX.edge[stepE].from === id || IX.edge[stepE].to === id);
      g.classList.toggle('ax-step', !!isStep); g.classList.toggle('ax-hl', !!r.occ[id]); g.classList.toggle('ax-hl2', !!r.occ2[id]);
    });
    ui.left.svg.querySelectorAll('.ax-edge').forEach(function (g) {
      var id = g.getAttribute('data-edge-id');
      g.classList.toggle('ax-step', id === stepE); g.classList.toggle('ax-visited', !!visited[id]);
      g.classList.toggle('ax-hl', !!r.edge[id]); g.classList.toggle('ax-hl2', !!r.edge2[id]);
    });
    ui.right.svg.querySelectorAll('.ax-block').forEach(function (g) {
      var id = g.getAttribute('data-block-id'); g.classList.toggle('ax-hl', !!r.block[id] && !stepE); g.classList.toggle('ax-step', !!r.block[id] && !!stepE);
      g.setAttribute('aria-pressed', String(!!r.block[id]));
    });
    return r;
  }
  function select(type, id, opt) {
    opt = opt || {};
    stopPlay(); S.step = -1;
    S.sel = { type: type, id: id };
    var r = applyHighlight(); renderStrip(currentScenario()); updateStepLabel();
    scrollToHighlights(r, type);
    if (opt.open !== false) openPopup(type, id, opt.anchor);
    if (!opt.noHash) writeHash(false);
  }
  function clearSelection() { S.sel = null; applyHighlight(); writeHash(false); }
  function scrollToHighlights(r, type) {
    var lsel = null;
    if (type === 'occ') lsel = '[data-occ-id="' + S.sel.id + '"]';
    else if (type === 'edge') lsel = '[data-edge-id="' + S.sel.id + '"]';
    else { var k = Object.keys(r.occ)[0]; if (k) lsel = '[data-occ-id="' + k + '"]'; }
    if (lsel) scrollIntoPane('left', ui.left.svg.querySelector(lsel));
    var bk = Object.keys(r.block)[0];
    if (bk && type !== 'block') scrollIntoPane('right', ui.right.svg.querySelector('[data-block-id="' + bk + '"]'));
  }
  function scrollIntoPane(side, node) {
    if (!node) return;
    var vp = ui[side].vp, a = node.getBoundingClientRect(), v = vp.getBoundingClientRect();
    var pad = 40;
    if (a.top < v.top + pad || a.bottom > v.bottom - pad) vp.scrollTop += (a.top + a.height / 2) - (v.top + v.height / 2);
    if (a.left < v.left + pad || a.right > v.right - pad) vp.scrollLeft += (a.left + a.width / 2) - (v.left + v.width / 2);
  }
  function targetOf(t) {
    var g = t.closest && t.closest('[data-occ-id],[data-edge-id],[data-block-id]');
    if (!g || g.closest('.ax-badges')) return null;
    if (g.hasAttribute('data-occ-id')) return { type: 'occ', id: g.getAttribute('data-occ-id'), g: g };
    if (g.hasAttribute('data-edge-id')) return { type: 'edge', id: g.getAttribute('data-edge-id'), g: g };
    return { type: 'block', id: g.getAttribute('data-block-id'), g: g };
  }
  function onSvgClick(ev) {
    if (ui.dragged) { ui.dragged = false; return; }
    var t = targetOf(ev.target); if (!t) return;
    ui.lastFocus = t.g; select(t.type, t.id, { anchor: { x: ev.clientX, y: ev.clientY } });
  }
  function onSvgKey(ev) {
    if (ev.key !== 'Enter' && ev.key !== ' ') return;
    var t = targetOf(ev.target); if (!t) return;
    ev.preventDefault(); ui.lastFocus = t.g; var r = t.g.getBoundingClientRect();
    select(t.type, t.id, { anchor: { x: r.right, y: r.top } });
  }

  /* ---------- hover tooltip ---------- */
  function tipText(type, id) {
    var act = activeSets();
    if (type === 'occ') { var o = IX.occ[id], s = IX.sym[o.symbol_id]; return o.label + ' — ' + KIND_KO[s.kind] + ' · ' + LOC_KO[s.location] + ' · ' + (act.occ[id] ? '이 시나리오에서 실행' : '이 시나리오에서 실행 안 됨'); }
    if (type === 'edge') { var e = IX.edge[id]; return EDGE_KO[e.kind] + ': ' + e.label + (act.edge[id] ? ' (단계 ' + act.edge[id] + ')' : ' (이 시나리오에서 사용 안 됨)'); }
    var b = IX.block[id]; return b.label + ' — ' + LEARN_KO[b.learning_state] + ' · ' + IMPL_KO[b.implementation_state] + ' · 연결 함수 ' + (IX.blockSyms[id] || []).length + '개';
  }
  function bindHover(g, type, id) {
    function show(x, y) { ui.tip.textContent = tipText(type, id); ui.tip.hidden = false; var w = ui.tip.offsetWidth, h = ui.tip.offsetHeight;
      ui.tip.style.left = Math.min(window.innerWidth - w - 6, x + 14) + 'px'; ui.tip.style.top = Math.min(window.innerHeight - h - 6, y + 14) + 'px'; }
    g.addEventListener('mouseenter', function (ev) { show(ev.clientX, ev.clientY); });
    g.addEventListener('mousemove', function (ev) { show(ev.clientX, ev.clientY); });
    g.addEventListener('mouseleave', function () { ui.tip.hidden = true; });
    g.addEventListener('focus', function () { var r = g.getBoundingClientRect(); show(r.left, r.bottom); });
    g.addEventListener('blur', function () { ui.tip.hidden = true; });
  }

  /* ---------- popup ---------- */
  function row(dl, k, v) { dl.appendChild(el('dt', null, k)); var dd = el('dd'); if (v instanceof Node) dd.appendChild(v); else dd.textContent = v === null || v === undefined || v === '' ? '—' : String(v); dl.appendChild(dd); }
  function chip(label, type, id) { var b = el('button', { type: 'button', 'class': 'ax-chip', 'data-goto-type': type, 'data-goto-id': id }, label); b.addEventListener('click', function () { select(type, id, { anchor: ui.popAnchor }); }); return b; }
  function frag(nodes) { var f = el('span'); nodes.forEach(function (n) { f.appendChild(n); }); if (!nodes.length) f.textContent = '—'; return f; }
  function statusSpan(text, cls) { return el('span', { 'class': 'ax-status ' + (cls || '') }, text); }
  function sourceNode(s) {
    var src = s.source, f = el('span');
    if (src.status === 'PUBLIC_VERIFIED' && safeUrl(src.url)) {
      var a = el('a', { href: src.url, target: '_blank', rel: 'noopener noreferrer', id: 'ax-src-link' }, 'GitHub 소스 보기 (' + src.path.split('/').pop() + ' L' + src.start_line + '–' + src.end_line + ')');
      f.appendChild(a); f.appendChild(el('div', { 'class': 'ax-note' }, '고정 Commit 링크 · 인터넷 연결 필요'));
    } else {
      f.appendChild(statusSpan(SRC_KO[src.status], src.status === 'NOT_PUBLIC' ? 'warn' : ''));
      if (src.status === 'NOT_PUBLIC') f.appendChild(el('div', null, '공개 승인된 완료 코드가 아직 없어 소스 링크를 제공하지 않습니다.'));
      if (safeUrl(src.doc_url)) { var d = el('a', { href: src.doc_url, target: '_blank', rel: 'noopener noreferrer' }, '공식 문서 (인터넷 필요)'); f.appendChild(el('div')).appendChild(d); }
    }
    return f;
  }
  function openPopup(type, id, anchor) {
    var b = ui.popBody; b.textContent = ''; var dl = el('dl'); var act = activeSets();
    if (type === 'occ') {
      var o = IX.occ[id], s = IX.sym[o.symbol_id], pe = IX.pipeEdges[S.pipeline] || [];
      ui.popTitle.textContent = o.label;
      row(dl, '종류', KIND_KO[s.kind] + ' (' + s.kind + ')' + (s.chapter_role === 'PREVIOUS_HANDOFF' ? ' · 이전 Chapter 인계' : s.chapter_role === 'OPTIONAL' ? ' · 선택 관측' : ''));
      row(dl, '이름', s.display_name);
      row(dl, '주요 기능', s.description);
      row(dl, '실행 위치', LOC_KO[s.location]);
      row(dl, '입력', s.input); row(dl, '출력', s.output);
      row(dl, '실행 조건', (s.condition || '—') + ' · 모드 ' + s.modes + ' · ' + (act.occ[id] ? '현재 시나리오에서 실행됨' : '현재 시나리오에서 실행 안 됨'));
      row(dl, '호출자', frag(pe.filter(function (e) { return e.to === id; }).map(function (e) { return chip(IX.occ[e.from].label + ' · ' + EDGE_KO[e.kind], 'occ', e.from); })));
      row(dl, '피호출자', frag(pe.filter(function (e) { return e.from === id; }).map(function (e) { return chip(IX.occ[e.to].label + ' · ' + EDGE_KO[e.kind], 'occ', e.to); })));
      var others = (IX.symOcc[o.symbol_id] || []).filter(function (x) { return x !== id && IX.occ[x].pipeline_id === S.pipeline; });
      if (others.length) row(dl, '같은 함수의 다른 실행 시점', frag(others.map(function (x) { return chip(IX.occ[x].label, 'occ', x); })));
      row(dl, 'Chapter', D.release.chapter_id.replace('ch', 'Chapter '));
      row(dl, 'Building Block', frag(s.block_ids.map(function (bid) { return chip(IX.block[bid].label, 'block', bid); })));
      row(dl, '강의안 절', s.lesson_ref.join(' · '));
      row(dl, '소스', sourceNode(s));
      var vf = el('span'); vf.appendChild(statusSpan(s.verification.status, s.verification.status === 'LOCAL_VERIFIED' ? 'ok' : 'warn')); vf.appendChild(el('div', null, s.verification.note)); row(dl, '검증 상태', vf);
      if (o.note) row(dl, '메모', o.note);
    } else if (type === 'edge') {
      var e = IX.edge[id];
      ui.popTitle.textContent = EDGE_KO[e.kind] + ': ' + e.label;
      row(dl, '종류', EDGE_KO[e.kind] + ' (' + e.kind + ') · ' + (e.direction === 'CALL' ? '호출 방향' : '반환·응답 방향'));
      row(dl, '출발', chip(IX.occ[e.from].label, 'occ', e.from)); row(dl, '도착', chip(IX.occ[e.to].label, 'occ', e.to));
      row(dl, '전달 데이터', e.data || e.label); row(dl, '실행 조건', e.condition);
      row(dl, '현재 시나리오', act.edge[id] ? '단계 ' + act.edge[id] + ' / ' + act.sc.edge_ids.length : '이 시나리오에서 사용 안 됨');
      var sc = IX.scen.filter(function (x) { return x.edge_ids.indexOf(id) >= 0; }).map(function (x) { return x.modes.join('/') + ' · ' + x.label; });
      row(dl, '사용 시나리오', sc.join(' / '));
      var bl = {}; [e.from, e.to].forEach(function (x) { IX.sym[IX.occ[x].symbol_id].block_ids.forEach(function (q) { bl[q] = 1; }); });
      row(dl, 'Building Block', frag(Object.keys(bl).map(function (q) { return chip(IX.block[q].label, 'block', q); })));
      row(dl, '근거 소스 (출발 함수)', sourceNode(IX.sym[IX.occ[e.from].symbol_id]));
    } else {
      var k = IX.block[id], syms = IX.blockSyms[id] || [];
      ui.popTitle.textContent = k.label + ' — ' + k.sublabel;
      row(dl, '계층', k.tier);
      row(dl, '학습 상태', LEARN_KO[k.learning_state] + ' (강의안 색상)');
      row(dl, '구현 상태', IMPL_KO[k.implementation_state] + ' — ' + k.implementation_note);
      row(dl, '실행 상태', EXEC_KO[blockExecState(id, act)] + ' (현재 경로·모드·시나리오 기준)');
      var here = (IX.pipeOcc[S.pipeline] || []).filter(function (o) { return syms.indexOf(o.symbol_id) >= 0; });
      row(dl, '연결 함수 (현재 경로)', frag(here.map(function (o) { return chip(o.label, 'occ', o.occurrence_id); })));
      if (!here.length) row(dl, '안내', syms.length ? '현재 경로에는 연결된 함수가 없습니다. 다른 경로(탭)에서 확인하세요.' : 'Chapter 02 완료 코드에 이 블록에 해당하는 함수가 없습니다.');
      row(dl, 'Chapter', D.release.chapter_id.replace('ch', 'Chapter '));
    }
    b.appendChild(dl);
    ui.pop.hidden = false; ui.popAnchor = anchor;
    placePopup(anchor);
    document.getElementById('ax-pop-close').focus({ preventScroll: true });
  }
  function placePopup(anchor) {
    var w = ui.pop.offsetWidth, h = ui.pop.offsetHeight, x, y;
    if (ui.pop.dataset.moved && ui.pop.style.left) return;
    anchor = anchor || { x: window.innerWidth / 2, y: 120 };
    // open on the side away from the selected element so both panes stay visible
    x = anchor.x > window.innerWidth / 2 ? anchor.x - w - 24 : anchor.x + 24; y = anchor.y - 20;
    if (x < 6) x = anchor.x + 24;
    if (x + w > window.innerWidth - 6) x = anchor.x - w - 24;
    x = Math.max(6, Math.min(x, window.innerWidth - w - 6)); y = Math.max(6, Math.min(y, window.innerHeight - h - 6));
    ui.pop.style.left = x + 'px'; ui.pop.style.top = y + 'px';
  }
  function closePopup(restore) {
    if (ui.pop.hidden) return false;
    ui.pop.hidden = true; delete ui.pop.dataset.moved;
    if (restore && ui.lastFocus && document.contains(ui.lastFocus)) ui.lastFocus.focus({ preventScroll: true });
    return true;
  }
  function makeDraggable(box, handle) {
    var sx, sy, ox, oy, on = false;
    handle.addEventListener('pointerdown', function (ev) { if (ev.target.closest('button')) return; on = true; sx = ev.clientX; sy = ev.clientY; ox = box.offsetLeft; oy = box.offsetTop; handle.setPointerCapture(ev.pointerId); });
    handle.addEventListener('pointermove', function (ev) { if (!on) return; box.dataset.moved = '1';
      box.style.left = Math.max(0, Math.min(window.innerWidth - 60, ox + ev.clientX - sx)) + 'px'; box.style.top = Math.max(0, Math.min(window.innerHeight - 40, oy + ev.clientY - sy)) + 'px'; });
    handle.addEventListener('pointerup', function () { on = false; });
  }
  function panel(title, build) {
    ui.popBody.textContent = ''; ui.popTitle.textContent = title; build(ui.popBody); ui.pop.hidden = false; delete ui.pop.dataset.moved;
    placePopup({ x: window.innerWidth - 470, y: 70 }); $('ax-pop-close').focus({ preventScroll: true });
  }
  function showRelease() {
    ui.lastFocus = $('ax-verify');
    panel('검증 상태 — ' + D.release.title, function (b) {
      b.appendChild(el('p', null, D.release.notes));
      var dl = el('dl');
      D.release.verification.forEach(function (v) {
        var s = el('span'); s.appendChild(statusSpan(v.status, v.status === 'PASS' ? 'ok' : v.status === 'FAIL' ? 'bad' : 'warn'));
        s.appendChild(el('div', null, (v.axis === 'EXPLORER_BASELINE' ? '[Explorer 기준] ' : v.axis === 'RAG_OPERATION' ? '[RAG 운영] ' : v.axis === 'PUBLICATION' ? '[공개] ' : '[의미 검증] ') + v.note));
        row(dl, v.item, s);
      });
      row(dl, '릴리스', D.release.release_id + ' · ' + D.release.release_status);
      var ps = D.release.public_source;
      row(dl, '공개 완료 코드', ps ? ps.base_path + ' @ ' + ps.commit.slice(0, 12) : '미게시 — 모든 함수 소스 링크 NOT_PUBLIC');
      b.appendChild(dl);
    });
  }
  function showHelp() {
    ui.lastFocus = $('ax-help');
    panel('사용 방법', function (b) {
      var ul = el('ul', { 'class': 'ax-panel-list' });
      ['왼쪽: 실제 완료 코드의 실행 흐름 (A 브라우저 · B FastAPI · C 외부 서비스). 상자·연결선을 클릭하면 상세 정보가 열립니다.',
        '오른쪽: 강의안 Building Block. 블록을 클릭하면 관련 함수와 연결선이 왼쪽에서 강조됩니다.',
        '상단: Indexing / Query / 실행 방식 비교 / LangSmith 관측 경로, MOCK·FIXTURE·LIVE 모드, 정상·보류·오류 시나리오를 고릅니다.',
        '단계별 시연: ▶|(다음), ◀(이전), ▶ 재생 / 정지, ⏮(처음). 사전 검증된 경로의 재생이며 실제 호출이 아닙니다.',
        '확대: 각 패널의 − / + 또는 Ctrl+마우스 휠, 이동: 빈 곳 드래그, 화면 맞춤, 집중(한쪽 패널 최대화), 가운데 분할선 드래그 또는 ←/→ 키.',
        '키보드: Tab으로 요소 이동, Enter/Space로 선택, Esc로 팝업 닫기. 주소의 #… 부분을 복사하면 같은 화면을 다시 열 수 있습니다.'].forEach(function (t) { ul.appendChild(el('li', null, t)); });
      b.appendChild(ul);
    });
  }

  /* ---------- comparison engine (MVP 2) ---------- */
  function computeDiff(prev, cur) {
    function mapBy(arr, k) { var m = {}; (arr || []).forEach(function (x) { m[x[k]] = x; }); return m; }
    var out = { added: [], changed: [], removed: [] };
    [['SYMBOL', 'symbols', 'symbol_id', 'fm', ['description', 'kind', 'block_ids', 'source']], ['EDGE', 'edges', 'edge_id', 'flow', ['kind', 'from', 'to', 'label', 'condition']],
      ['OCCURRENCE', 'occurrences', 'occurrence_id', 'flow', ['symbol_id', 'label']], ['BLOCK', 'blocks', 'block_id', 'blocks', ['learning_state', 'implementation_state']]].forEach(function (t) {
      var a = mapBy(prev[t[3]][t[1]], t[2]), b = mapBy(cur[t[3]][t[1]], t[2]);
      Object.keys(b).forEach(function (id) {
        if (!a[id]) out.added.push({ id: id, type: t[0], label: b[id].label || b[id].display_name || id });
        else { var ch = t[4].filter(function (f) { return JSON.stringify(a[id][f]) !== JSON.stringify(b[id][f]); }); if (ch.length) out.changed.push({ id: id, type: t[0], label: b[id].label || b[id].display_name || id, change: ch.join(', ') }); }
      });
      Object.keys(a).forEach(function (id) { if (!b[id]) out.removed.push({ id: id, type: t[0], label: a[id].label || a[id].display_name || id }); });
    });
    return out;
  }
  function showCompare() {
    ui.lastFocus = $('ax-compare');
    var c = D.change;
    panel('변경 비교', function (b) {
      if (!c || c.first_release || !c.previous_release) {
        b.appendChild(el('p', { id: 'ax-compare-first' }, '최초 릴리스 — 비교 대상 없음. ' + ((c && c.note) || '')));
        return;
      }
      b.appendChild(el('p', null, '이전 릴리스 ' + c.previous_release + ' 대비 (' + c.evidence_status + ')'));
      [['추가', c.added], ['변경', c.changed], ['제거', c.removed]].forEach(function (g) {
        b.appendChild(el('h3', null, g[0] + ' ' + g[1].length + '건'));
        var ul = el('ul', { 'class': 'ax-panel-list', 'data-compare': g[0] });
        g[1].forEach(function (x) {
          var li = el('li', null, x.type + ' · ' + x.label + (x.change ? ' — ' + x.change : ''));
          if (g[0] !== '제거') {
            var t = x.type === 'BLOCK' ? 'block' : x.type === 'EDGE' ? 'edge' : x.type === 'OCCURRENCE' ? 'occ' : null;
            if (t && ((t === 'occ' && IX.occ[x.id]) || (t === 'edge' && IX.edge[x.id]) || (t === 'block' && IX.block[x.id]))) {
              li.appendChild(document.createTextNode(' ')); li.appendChild(chip('보기', t, x.id));
            }
          }
          ul.appendChild(li);
        });
        b.appendChild(ul);
      });
      b.appendChild(el('p', null, '변경되지 않은 항목 ' + c.unchanged_count + '건'));
    });
  }

  /* ---------- step demo (MVP 2) ---------- */
  function updateStepLabel() {
    var sc = currentScenario(), n = sc ? sc.edge_ids.length : 0;
    ui.stepLabel.textContent = S.step >= 0 ? '단계 ' + (S.step + 1) + ' / ' + n : '전체 경로 (' + n + '단계)';
    $('ax-play').textContent = S.playing ? '⏸ 정지' : '▶ 재생';
    $('ax-play').setAttribute('aria-pressed', String(!!S.playing));
  }
  function setStep(i, noHash) {
    var sc = currentScenario(); if (!sc) return;
    S.step = Math.min(i, sc.edge_ids.length - 1); S.sel = null; closePopup(false);
    var r = applyHighlight(); renderStrip(sc); updateStepLabel();
    if (S.step >= 0) {
      var e = IX.edge[sc.edge_ids[S.step]];
      scrollIntoPane('left', ui.left.svg.querySelector('[data-edge-id="' + e.edge_id + '"]'));
      var bk = Object.keys(r.block)[0]; if (bk) scrollIntoPane('right', ui.right.svg.querySelector('[data-block-id="' + bk + '"]'));
      announce('단계 ' + (S.step + 1) + ' / ' + sc.edge_ids.length + ': ' + IX.occ[e.from].label + ' → ' + IX.occ[e.to].label + ' · ' + e.label);
    }
    if (!noHash) writeHash(false);
  }
  function nextStep() { var sc = currentScenario(); if (!sc) return false; if (S.step >= sc.edge_ids.length - 1) return false; setStep(S.step + 1); return true; }
  function togglePlay() { if (S.playing) stopPlay(); else { S.playing = true; if (!nextStep()) { setStep(0); } updateStepLabel(); S.timer = setInterval(function () { if (!nextStep()) stopPlay(); }, S.playMs || 1300); } }
  function stopPlay() { if (S.timer) clearInterval(S.timer); S.timer = null; S.playing = false; updateStepLabel(); }

  /* ---------- controls ---------- */
  function setPipeline(p) { if (p === S.pipeline) return; stopPlay(); S.pipeline = p; var modes = modesOf(p); if (modes.indexOf(S.mode) < 0) S.mode = modes.indexOf(D.flow.default_mode) >= 0 ? D.flow.default_mode : modes[0];
    var key = currentScenario() ? currentScenario().scenario_key : null; pickScenario(key); S.sel = null; S.step = -1; closePopup(false); renderFlow(); applyState(); updateStepLabel(); ui.left.vp.scrollTop = 0; writeHash(true); }
  function setMode(m) { if (m === S.mode || modesOf(S.pipeline).indexOf(m) < 0) return; stopPlay(); var key = currentScenario() ? currentScenario().scenario_key : null; S.mode = m; pickScenario(key); S.step = -1;
    if (S.sel && S.sel.type !== 'block') { /* keep selection; occurrence still exists in pipeline */ } applyState(); updateStepLabel(); writeHash(true); }
  function setScenario(id) { stopPlay(); S.scenario = id; S.step = -1; applyState(); updateStepLabel(); writeHash(true); }
  function renderAll(keepScroll) { renderFlow(); if (!ui.right.svg) renderBlocks(); applyState(); updateStepLabel(); if (!keepScroll) { fitWidth('left'); fitPane('right'); } }

  /* zoom / pan / fit */
  function applyScale(side) {
    var z = ui[side], svg = z.svg; if (!svg) return;
    svg.setAttribute('width', Math.round(svg.dataset.baseW * z.scale)); svg.setAttribute('height', Math.round(svg.dataset.baseH * z.scale));
    z.label.textContent = Math.round(z.scale * 100) + '%';
  }
  function zoom(side, f, cx, cy) {
    var z = ui[side], vp = z.vp, old = z.scale, ns = Math.max(0.2, Math.min(4, old * f));
    cx = cx === undefined ? vp.clientWidth / 2 : cx; cy = cy === undefined ? vp.clientHeight / 2 : cy;
    var px = (vp.scrollLeft + cx) / old, py = (vp.scrollTop + cy) / old;
    z.scale = ns; applyScale(side); vp.scrollLeft = px * ns - cx; vp.scrollTop = py * ns - cy;
  }
  function fitPane(side) { var z = ui[side]; if (!z.svg) return; var vp = z.vp; z.scale = 0.1; applyScale(side); /* measure without scrollbars */ z.scale = Math.max(0.1, Math.min((vp.clientWidth - 4) / z.svg.dataset.baseW, (vp.clientHeight - 4) / z.svg.dataset.baseH)); applyScale(side); vp.scrollLeft = 0; vp.scrollTop = 0; }
  function fitWidth(side) { var z = ui[side]; if (!z.svg) return; z.scale = Math.max(0.3, Math.min(1.5, (z.vp.clientWidth - 4) / z.svg.dataset.baseW)); applyScale(side); }
  function setupPan(side) {
    var vp = ui[side].vp, on = false, sx, sy, sl, st, moved;
    vp.addEventListener('pointerdown', function (ev) { if (ev.button !== 0) return; on = true; moved = false; sx = ev.clientX; sy = ev.clientY; sl = vp.scrollLeft; st = vp.scrollTop; });
    vp.addEventListener('pointermove', function (ev) { if (!on) return; var dx = ev.clientX - sx, dy = ev.clientY - sy; if (!moved && Math.abs(dx) + Math.abs(dy) < 5) return;
      if (!moved) { moved = true; vp.classList.add('ax-panning'); try { vp.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ } } vp.scrollLeft = sl - dx; vp.scrollTop = st - dy; });
    function end() { if (moved) ui.dragged = true; setTimeout(function () { ui.dragged = false; }, 0); on = false; vp.classList.remove('ax-panning'); }
    vp.addEventListener('pointerup', end); vp.addEventListener('pointercancel', end);
    vp.addEventListener('wheel', function (ev) { if (!ev.ctrlKey) return; ev.preventDefault(); var r = vp.getBoundingClientRect(); zoom(side, ev.deltaY < 0 ? 1.12 : 1 / 1.12, ev.clientX - r.left, ev.clientY - r.top); }, { passive: false });
  }
  function setSplit(pct) { pct = Math.max(25, Math.min(75, pct)); document.documentElement.style.setProperty('--ax-split', pct + '%'); ui.splitter.setAttribute('aria-valuenow', String(Math.round(pct))); S.split = pct; }
  function setupSplitter() {
    var sp = ui.splitter, on = false;
    sp.addEventListener('pointerdown', function (ev) { on = true; sp.setPointerCapture(ev.pointerId); ev.preventDefault(); });
    sp.addEventListener('pointermove', function (ev) { if (!on) return; var m = $('ax-main').getBoundingClientRect(); setSplit((ev.clientX - m.left) / m.width * 100); });
    sp.addEventListener('pointerup', function () { on = false; });
    sp.addEventListener('keydown', function (ev) {
      var k = ev.key, v = S.split || 55;
      if (k === 'ArrowLeft') setSplit(v - 2); else if (k === 'ArrowRight') setSplit(v + 2); else if (k === 'Home') setSplit(25); else if (k === 'End') setSplit(75); else return;
      ev.preventDefault();
    });
  }
  function toggleFocus(side) {
    var cls = 'ax-focus-' + side, on = !document.body.classList.contains(cls);
    document.body.classList.remove('ax-focus-left', 'ax-focus-right'); if (on) document.body.classList.add(cls);
    ['left', 'right'].forEach(function (s) { $('ax-' + s + '-focus').setAttribute('aria-pressed', String(on && s === side)); $('ax-' + s + '-focus').textContent = on && s === side ? '집중 해제' : '집중'; });
  }
  function toggleFull() {
    var d = document;
    if (d.fullscreenElement) { d.exitFullscreen(); return; }
    if (d.documentElement.requestFullscreen) d.documentElement.requestFullscreen().catch(function () { d.body.classList.toggle('ax-pseudo-full'); });
    else d.body.classList.toggle('ax-pseudo-full');
  }

  /* ---------- boot ---------- */
  function boot(bundle) {
    D = bundle; IX = index(D);
    S = { pipeline: 'query', mode: D.flow.default_mode, scenario: null, sel: null, step: -1, playing: false, split: 55 };
    ui = {};
    var root = $('ax-root'); buildShell(root);
    renderBlocks();
    applyHash(true);
    window.addEventListener('popstate', function () { onNav(); });
    window.addEventListener('hashchange', function () { onNav(); });
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape') {
        if (closePopup(true)) return;
        if (document.body.classList.contains('ax-pseudo-full')) { document.body.classList.remove('ax-pseudo-full'); return; }
        if (document.body.classList.contains('ax-focus-left') || document.body.classList.contains('ax-focus-right')) { toggleFocus(document.body.classList.contains('ax-focus-left') ? 'left' : 'right'); return; }
        if (S.sel) clearSelection();
      }
    });
    window.addEventListener('resize', function () { if (!ui.pop.hidden) placePopup(ui.popAnchor); });
    window.AX.ready = true;
    document.documentElement.setAttribute('data-ax-ready', '1');
  }
  function onNav() {
    if (S.lastNav === location.hash && Date.now() - (S.lastNavT || 0) < 300) return;  // popstate + hashchange for one step
    S.lastNav = location.hash; S.lastNavT = Date.now();
    if (S.ignoreHash && S.ignoreHash === location.hash) { S.ignoreHash = null; return; }
    S.ignoreHash = null; closePopup(false); stopPlay(); applyHash(false);
  }
  function loadText(u) { return fetch(u, { cache: 'no-cache' }).then(function (r) { if (!r.ok) throw new Error(u + ' ' + r.status); return r.text(); }); }
  function loadWeb() {
    var base = document.body.getAttribute('data-data-base') || './', root = document.body.getAttribute('data-root') || '../';
    var names = ['public_release.json', 'public_function_map.json', 'public_execution_flow.json', 'public_building_blocks.json', 'public_change_summary.json'];
    return Promise.all([loadText(root + 'chapters.json')].concat(names.map(function (n) { return loadText(base + n); })).concat([loadText(base + 'figures/building_blocks.svg')]))
      .then(function (t) {
        return { chapters: JSON.parse(t[0]), release: JSON.parse(t[1]), fm: JSON.parse(t[2]), flow: JSON.parse(t[3]), blocks: JSON.parse(t[4]), change: JSON.parse(t[5]), svgText: t[6],
          boot: { standalone: false, chapterBase: root } };
      });
  }
  function fail(err) {
    var r = $('ax-root'); r.textContent = '';
    r.appendChild(el('p', { role: 'alert', style: null }, 'Explorer 데이터를 불러오지 못했습니다. 이 파일을 직접 열었다면 standalone.html을 사용하세요. (' + (err && err.message) + ')'));
  }
  window.AX = { boot: boot, computeDiff: computeDiff, state: function () { return S; }, data: function () { return D; },
    setPlaySpeed: function (ms) { S.playMs = ms; }, ready: false };
  document.addEventListener('DOMContentLoaded', function () {
    var emb = document.getElementById('ax-data');
    try {
      if (emb) { var b = JSON.parse(emb.textContent); b.boot = { standalone: true, chapterBase: '' }; boot(b); }
      else loadWeb().then(boot).catch(fail);
    } catch (e) { fail(e); }
  });
})();
