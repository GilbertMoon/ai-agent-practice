/* Advanced RAG Architecture Explorer — shared engine (Vanilla JS, no dependencies, no network except own JSON).
 * Static visualisation only: it never calls a model, embedding API, database or LangSmith.
 * Data strings are rendered with textContent / setAttribute only.
 *
 * UI v1.1: three abstraction levels (summary / basic / detail) built by shared/abstraction.js from the one
 * verified execution flow. Level 3 is the original data unchanged; levels 1-2 are derived views. */
(function () {
  'use strict';
  var SVGNS = 'http://www.w3.org/2000/svg';
  var LANES = ['BROWSER', 'BACKEND', 'EXTERNAL'];
  var LANE_MIN = { BROWSER: 250, BACKEND: 300, EXTERNAL: 250 };
  var LANE_MAX = { BROWSER: 430, BACKEND: 560, EXTERNAL: 360 };
  var LANE_GAP = 68, INDENT = 24, TOP = 52, PAD = 12;
  var ZMIN = 0.2, ZMAX = 4;          /* one legibility floor for every way of changing the zoom */
  /* A strip down the right of a lane for return lines, sized to the channels that lane actually
     needs: a lane with no returns of its own keeps its width for the labels instead. */
  var RET_MIN = 8, RET_STEP = 5, RET_CHANNELS = 5;
  var BOX_H1 = 40, BOX_H2 = 54, MEMBER_H = 17, STAGE_H = 27;
  /* vertical breathing room between boxes: the summary levels can afford it and need it for the
     arrowheads to read; the detail level stays denser because it has three times as many rows */
  var ROW_GAP_BY_LEVEL = { 1: 10, 2: 16, 3: 11 };
  var NAME_SIZE = 13, KIND_SIZE = 10;
  /* Edge appearance lives in one place (plan STEP 10) and is chapter-agnostic: every edge kind the
     data contract allows is covered here, and the dash pattern comes from the stylesheet so colour is
     never the only cue (WCAG 1.4.1). */
  var KIND_COLOR = { DIRECT_CALL: '#334155', HTTP_REQUEST: '#2563eb', HTTP_RESPONSE: '#2563eb', EXTERNAL_REQUEST: '#7c3aed',
    EXTERNAL_RESPONSE: '#7c3aed', DB_CONNECT: '#0f766e', DB_QUERY: '#0f766e', DB_RESPONSE: '#0f766e', DATA_TRANSFER: '#64748b',
    CALLBACK: '#0e7490', CONDITIONAL: '#b45309', ERROR: '#dc2626', STATE_UPDATE: '#be185d', RENDER: '#be185d' };
  /* Dash per edge kind, in one place: the diagram sets it as an attribute and the legend reads the
     same table, so a swatch can never promise a pattern the lines do not draw. A kind with no entry
     falls back to the return pattern when the edge runs in the return direction. */
  var KIND_DASH = { DIRECT_CALL: '', HTTP_REQUEST: '', HTTP_RESPONSE: '7 5', EXTERNAL_REQUEST: '',
    EXTERNAL_RESPONSE: '7 5', DB_CONNECT: '2 4', DB_QUERY: '', DB_RESPONSE: '7 5', DATA_TRANSFER: '7 5',
    CALLBACK: '3 3', CONDITIONAL: '12 4 3 4', ERROR: '11 5', STATE_UPDATE: '', RENDER: '' };
  var RETURN_DASH = '7 5';
  function edgeDash(kind, direction) {
    var d = KIND_DASH[kind];
    if (d === undefined) return direction === 'RETURN' ? RETURN_DASH : null;
    return d || (direction === 'RETURN' ? RETURN_DASH : null);
  }
  /* arrowhead sizes in screen pixels; applyScale converts them to user units for the current zoom.
     At very small scales the head is damped too, so it cannot end up taller than the boxes. */
  var ARROW_PX = 11, ARROW_LG_PX = 14, ARROW_MIN_PX = 6;
  var KIND_KO = { FUNCTION: '함수', METHOD: '메서드', CLASS: '클래스', OBJECT: '객체', CALLBACK: '콜백', REACT_COMPONENT: 'React 컴포넌트',
    REACT_HOOK: 'React 상태 변경', UI_ELEMENT: 'DOM 요소', LIBRARY_CALL: '라이브러리 호출', EXTERNAL_SERVICE: '외부 서비스',
    DATA_OBJECT: '데이터', DECISION: '분기 조건' };
  var EDGE_KO = { DIRECT_CALL: '함수 호출', HTTP_REQUEST: 'HTTP 요청', HTTP_RESPONSE: 'HTTP 응답', EXTERNAL_REQUEST: '외부 API 요청',
    EXTERNAL_RESPONSE: '외부 API 응답', DB_CONNECT: 'DB 연결', DB_QUERY: 'SQL 요청', DB_RESPONSE: 'SQL 결과', DATA_TRANSFER: '데이터 전달·반환',
    CALLBACK: '콜백', CONDITIONAL: '조건부 분기', ERROR: '오류 반환', STATE_UPDATE: '상태 변경', RENDER: '렌더링' };
  var LOC_KO = { BROWSER: 'A. 사용자 브라우저', BACKEND: 'B. FastAPI 백엔드', EXTERNAL: 'C. 외부 서비스', OFFLINE_SCRIPT: '별도 Python 스크립트 (서버 경로 아님)' };
  /** A lane is described by the chapter's own lane title (what the flow panel shows), falling back to LOC_KO. */
  function laneLabel(l) {
    var lane = D.flow && D.flow.lanes.filter(function (a) { return a.lane_id === l; })[0];
    return lane ? lane.label : LOC_KO[l];
  }
  var SRC_KO = { PUBLIC_VERIFIED: '공개 소스 검증됨', PUBLIC_PENDING: '공개 예정 위치 (Commit 고정 전)', NOT_PUBLIC: '소스 미공개 (NOT_PUBLIC)', LIBRARY: '외부 라이브러리', EXTERNAL: '외부 서비스' };
  /* optional per-scenario step results (scenario.step_details): verdict and evidence wording */
  var VERDICT_KO = { PASS: 'PASS', HOLD: '보류', INFO: '정보', SKIP: '생략' };
  var VERDICT_CLS = { PASS: 'ok', HOLD: 'warn', INFO: '', SKIP: '' };
  var EVID_KO = { LAB_OUTPUT: '합성 실습 코드의 실제 출력 (사전 계산)', SYNTHETIC_DISPLAY: '합성 표시 (설명용 · 실행 결과 아님)' };
  var LEARN_KO = { PREVIOUS: '이전 학습 / 준비', CURRENT: '오늘 학습', FUTURE: '후속 학습' };
  var IMPL_KO = { IMPLEMENTED: '구현됨', PARTIAL: '부분 구현', NOT_IMPLEMENTED: '미구현' };
  var EXEC_KO = { ACTIVE: '실행', CONDITIONAL: '조건부', INACTIVE: '미실행' };
  var EXT_KO = { db_connect: 'DB 연결', db_query: 'SQL 요청', embedding_api: 'Embedding API', chat_api: 'Chat API', trace_api: 'LangSmith' };
  var SPEEDS = [['0.5배', 2600], ['1배', 1300], ['2배', 650]];
  var EXT_KINDS = ['EXTERNAL_REQUEST', 'DB_QUERY', 'DB_CONNECT'];
  /* things a student would call a function; a DECISION, OBJECT or DATA_OBJECT is not one */
  var CALLABLE_KINDS = ['FUNCTION', 'METHOD', 'REACT_COMPONENT', 'REACT_HOOK', 'LIBRARY_CALL', 'CALLBACK'];

  var D = null, IX = null, S = null, ui = {};
  var AB = window.AXAbstract;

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
  /** split a label into at most two display lines that fit `max`. */
  function wrap2(s, size, max) {
    if (textWidth(s, size) <= max) return [s];
    var best = -1, i;
    for (i = 0; i < s.length; i++) {
      if (!/[\s(（·,，/—–-]/.test(s.charAt(i))) continue;
      if (textWidth(s.slice(0, i + 1), size) <= max) best = i + 1; else break;
    }
    if (best <= 0) { for (i = 1; i <= s.length; i++) { if (textWidth(s.slice(0, i), size) > max) { best = i - 1; break; } } }
    if (best <= 0) best = 1;
    return [s.slice(0, best).replace(/\s+$/, ''), fit(s.slice(best).replace(/^\s+/, ''), size, max)];
  }
  function safeUrl(u) { return typeof u === 'string' && /^https:\/\//.test(u) ? u : null; }
  function toast(msg) { ui.toast.textContent = msg; ui.toast.hidden = false; clearTimeout(ui.toastT); ui.toastT = setTimeout(function () { ui.toast.hidden = true; }, 4200); }
  function announce(msg) { ui.live.textContent = msg; }
  function cssEsc(s) { return String(s).replace(/["\\]/g, '\\$&'); }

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
  function levelsAvail() { return AB.levels(D.abs); }
  function V() { return S.view; }

  /* ---------- abstraction view ---------- */
  function buildView(pipe, level) {
    return AB.build({ pipeline: pipe, level: level, abs: D.abs, occById: IX.occ, edgeById: IX.edge,
      pipeOcc: IX.pipeOcc[pipe] || [], pipeEdges: IX.pipeEdges[pipe] || [] });
  }
  function rebuildView() {
    S.view = buildView(S.pipeline, S.level);
    var sc = currentScenario();
    S.stepList = AB.steps(S.view, sc ? sc.edge_ids : []);
  }
  /** display node id that currently stands for the selection (may be a group containing it). */
  function selNode() {
    var v = V(), s = S.sel;
    if (!s) return null;
    if (s.type === 'occ') return v.nodeOf[s.id] !== undefined ? v.nodeOf[s.id] : null;
    if (s.type === 'group') {
      if (v.node[s.id]) return s.id;
      var g = groupDef(s.id);                                   // group from another level: follow its members
      if (g) { var m = g.member_occurrence_ids[0]; return v.nodeOf[m] !== undefined ? v.nodeOf[m] : null; }
    }
    return null;
  }
  function selEdge() {
    var v = V(), s = S.sel;
    if (!s || s.type !== 'edge') return null;
    if (v.edge[s.id]) return s.id;
    return v.edgeOf[s.id] !== undefined ? v.edgeOf[s.id] : null;
  }
  function groupDef(gid) {
    var p = AB.pipeAbs(D.abs, S.pipeline);
    if (!p) return null;
    for (var i = 0; i < p.levels.length; i++) {
      var g = p.levels[i].groups.filter(function (x) { return x.group_id === gid; })[0];
      if (g) return g;
    }
    return null;
  }
  /** lowest level at which this element is drawn in its own right (for level-less deep links). */
  function levelShowing(type, id) {
    var ls = levelsAvail();
    for (var i = 0; i < ls.length; i++) {
      var v = buildView(S.pipeline, ls[i]);
      if (type === 'occ') { var n = v.node[v.nodeOf[id]]; if (n && n.occurrence_id === id) return ls[i]; }
      if (type === 'edge' && v.edge[id]) return ls[i];
      if (type === 'group' && v.node[id]) return ls[i];
    }
    return AB.DETAIL;
  }
  function stageList() {
    var v = V(), seen = {}, out = [], act = activeSets();
    visibleNodes(act).forEach(function (n) { if (n.stage_id) seen[n.stage_id] = 1; });
    (v.stages || []).forEach(function (s) { if (seen[s.stage_id]) out.push(s); });
    return out;
  }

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
  function defaultVisibility(level) { return AB.levelMeta(D.abs, level).default_visibility === 'all' ? 'all' : 'active'; }
  function defaultLevel() {
    var dl = D.abs && D.abs.default_level, avail = levelsAvail();
    return avail.indexOf(dl) >= 0 ? dl : avail[0];
  }
  function buildHash() {
    var sc = currentScenario(), parts = ['pipeline=' + S.pipeline, 'mode=' + S.mode.toLowerCase(), 'scenario=' + encodeURIComponent(sc ? sc.scenario_key : '')];
    parts.push('level=' + S.level);
    if (S.visibility !== defaultVisibility(S.level)) parts.push('visibility=' + S.visibility);
    if (S.sel) parts.push((S.sel.type === 'occ' ? 'node' : S.sel.type) + '=' + encodeURIComponent(S.sel.id));
    if (S.step >= 0 && S.srcStep >= 0) parts.push('step=' + (S.srcStep + 1));   // original execution step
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
    if (initial && D.absNote) notes.push(D.absNote);
    var p = h.pipeline && pipeline(h.pipeline) ? h.pipeline : null;
    if (h.pipeline && !p) notes.push('알 수 없는 파이프라인: ' + h.pipeline);
    var prevLevel = S.level, prevPipe = S.pipeline;
    S.pipeline = p || 'query';
    var modes = modesOf(S.pipeline), m = (h.mode || '').toUpperCase();
    if (h.mode && modes.indexOf(m) < 0) { notes.push('이 경로에서 지원하지 않는 모드: ' + h.mode + ' → ' + (modes.indexOf(D.flow.default_mode) >= 0 ? D.flow.default_mode : modes[0])); m = null; }
    S.mode = m || (modes.indexOf(S.mode) >= 0 ? S.mode : (modes.indexOf(D.flow.default_mode) >= 0 ? D.flow.default_mode : modes[0]));
    pickScenario(h.scenario, notes);
    S.step = -1; S.srcStep = -1; S.expanded = {}; S.scope = 'direct';

    var alias = (D.change && D.change.id_aliases) || {};
    var t = h.node !== undefined ? 'occ' : h.edge !== undefined ? 'edge' : h.block !== undefined ? 'block' : h.group !== undefined ? 'group' : null;
    var sel = null;
    if (t) {
      var raw = t === 'occ' ? h.node : h[t], id = alias[raw] || raw;
      var ok = t === 'occ' ? !!(IX.occ[id] && IX.occ[id].pipeline_id === S.pipeline)
        : t === 'edge' ? !!(IX.edge[id] && IX.occ[IX.edge[id].from].pipeline_id === S.pipeline)
          : t === 'block' ? !!IX.block[id] : !!groupDef(id);
      if (ok) sel = { type: t, id: id }; else notes.push('요소를 찾을 수 없습니다: ' + raw);
    }
    /* level: an explicit value wins; otherwise a link pointing at a detail element opens at the level that shows it */
    var avail = levelsAvail(), lv = parseInt(h.level, 10);
    var auto = sel && sel.type !== 'block' ? levelShowing(sel.type, sel.id) : defaultLevel();
    if (h.level !== undefined && avail.indexOf(lv) < 0) { notes.push('알 수 없는 상세도: ' + h.level + ' → Level ' + auto); lv = NaN; }
    S.level = avail.indexOf(lv) >= 0 ? lv : auto;
    if (h.visibility !== undefined && h.visibility !== 'all' && h.visibility !== 'active') notes.push('알 수 없는 표시 옵션: ' + h.visibility);
    S.visibility = h.visibility === 'all' || h.visibility === 'active' ? h.visibility : defaultVisibility(S.level);
    S.sel = sel;

    if (h.release && D.release && h.release !== D.release.release_id) notes.push('링크의 릴리스(' + h.release + ')가 현재 릴리스(' + D.release.release_id + ')와 다릅니다. 현재 릴리스로 표시합니다.');
    renderAll(!initial);
    if (!initial && (S.level !== prevLevel || S.pipeline !== prevPipe)) autoFit();
    if (h.step && S.sel === null) {
      var n = parseInt(h.step, 10), sc0 = currentScenario(), total = sc0 ? sc0.edge_ids.length : 0;
      if (n >= 1 && n <= total) setStepBySource(n - 1, true);
      else notes.push('이 시나리오에 없는 단계: ' + h.step + ' (전체 ' + total + '단계)');
    }
    else if (S.sel) select(S.sel.type, S.sel.id, { noHash: true, open: true });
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
  function group(label, cls) {
    var g = el('div', { 'class': 'ax-group' + (cls ? ' ' + cls : ''), role: 'group', 'aria-label': label });
    if (label) g.appendChild(el('span', { 'class': 'ax-group-label' }, label));
    return g;
  }
  function buildShell(root) {
    root.textContent = '';
    var app = el('div', { 'class': 'ax-app' });

    /* --- row 1: chapter / pipeline / level, the choices used most (STEP 06.1-06.3) --- */
    var top = el('header', { 'class': 'ax-top', role: 'banner' });
    var r1 = el('div', { 'class': 'ax-row' });
    r1.appendChild(el('span', { 'class': 'ax-brand' }, 'Architecture Explorer'));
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
    nav.appendChild(ul); r1.appendChild(nav);

    var tabs = group('실행 흐름');
    D.flow.pipelines.forEach(function (p) {
      var b = el('button', { type: 'button', 'data-pipeline': p.pipeline_id, title: p.description, id: 'ax-tab-' + p.pipeline_id }, p.label);
      b.addEventListener('click', function () { setPipeline(p.pipeline_id); });
      tabs.appendChild(b);
    });
    r1.appendChild(tabs);

    var lg = group('학습 상세도', 'ax-levels');
    levelsAvail().forEach(function (lv) {
      var meta = AB.levelMeta(D.abs, lv);
      var b = el('button', { type: 'button', 'data-level': String(lv), id: 'ax-level-' + lv, title: meta.description, 'aria-pressed': 'false' }, meta.label);
      b.addEventListener('click', function () { setLevel(lv); });
      lg.appendChild(b);
    });
    r1.appendChild(lg);
    r1.appendChild(el('span', { 'class': 'ax-spacer' }));
    [['ax-compare', '변경 비교', showCompare], ['ax-verify', '검증 상태', showRelease], ['ax-standalone', 'Standalone 안내', showStandalone],
      ['ax-help', '도움말', showHelp], ['ax-full', '전체 화면', toggleFull]].forEach(function (b) {
      var x = el('button', { type: 'button', id: b[0], 'class': 'ax-aux' }, b[1]); x.addEventListener('click', b[2]); r1.appendChild(x);
    });
    top.appendChild(r1);

    /* --- row 2: run conditions / demo / view controls (STEP 06.4-06.6) --- */
    var r2 = el('div', { 'class': 'ax-row' });
    var mg = group('모드');
    D.flow.modes.forEach(function (m) {
      var b = el('button', { type: 'button', 'data-mode': m, 'aria-pressed': 'false' }, m);
      b.addEventListener('click', function () { setMode(m); }); mg.appendChild(b);
    });
    r2.appendChild(mg);
    var sl = el('label', { 'class': 'ax-group' }); sl.appendChild(el('span', { 'class': 'ax-group-label' }, '시나리오'));
    ui.scenario = el('select', { id: 'ax-scenario', 'aria-label': '시나리오' });
    ui.scenario.addEventListener('change', function () { setScenario(ui.scenario.value); });
    sl.appendChild(ui.scenario); r2.appendChild(sl);

    var vg = group('표시');
    [['active', '실행 경로만', '이 시나리오에서 실행되는 함수와 연결선만 표시'], ['all', '전체 경로', '실행되지 않는 함수도 회색·점선으로 표시']].forEach(function (x) {
      var b = el('button', { type: 'button', 'data-visibility': x[0], id: 'ax-vis-' + x[0], title: x[2], 'aria-pressed': 'false' }, x[1]);
      b.addEventListener('click', function () { S.visibilityUser = true; setVisibility(x[0]); }); vg.appendChild(b);
    });
    r2.appendChild(vg);

    var st = group('실행 시연');
    [['ax-reset', '⏮', '처음으로 (초기화)', function () { stopPlay(); setStep(-1); }],
      ['ax-prev', '◀', '이전 단계', function () { stopPlay(); setStep(Math.max(0, S.step - 1)); }],
      ['ax-play', '▶ 재생', '자동 재생 / 정지', togglePlay],
      ['ax-next', '▶|', '다음 단계', function () { stopPlay(); nextStep(); }]].forEach(function (b) {
      var x = el('button', { type: 'button', id: b[0], title: b[2], 'aria-label': b[2] }, b[1]); x.addEventListener('click', b[3]); st.appendChild(x);
    });
    ui.speed = el('select', { id: 'ax-speed', 'aria-label': '재생 속도' });
    SPEEDS.forEach(function (sp) { var o = el('option', { value: String(sp[1]) }, sp[0]); if (sp[1] === 1300) o.selected = true; ui.speed.appendChild(o); });
    ui.speed.addEventListener('change', function () { var was = S.playing; S.playMs = parseInt(ui.speed.value, 10); if (was) { stopPlay(); togglePlay(); } });
    st.appendChild(ui.speed);
    ui.stepLabel = el('span', { 'class': 'ax-step-label', id: 'ax-step-label', 'aria-live': 'off' }, '전체 경로');
    st.appendChild(ui.stepLabel); r2.appendChild(st);

    var sg = group('화면');
    var mb = el('button', { type: 'button', id: 'ax-minimap-toggle', 'aria-pressed': 'false', title: '좌측 흐름의 Mini Map 표시/숨기기' }, 'Mini Map');
    mb.addEventListener('click', function () { setMinimap(!S.minimap); }); sg.appendChild(mb);
    var rb = el('button', { type: 'button', id: 'ax-reset-view', title: '확대·분할·집중 상태를 처음으로' }, '초기화');
    rb.addEventListener('click', resetView); sg.appendChild(rb);
    r2.appendChild(sg);
    r2.appendChild(el('span', { 'class': 'ax-spacer' }));
    ui.levelNote = el('span', { 'class': 'ax-level-note', id: 'ax-level-note' });
    r2.appendChild(ui.levelNote);
    top.appendChild(r2);
    app.appendChild(top);

    ui.strip = el('div', { 'class': 'ax-strip', id: 'ax-strip', role: 'status', 'aria-live': 'polite' });
    app.appendChild(ui.strip);

    var main = el('main', { 'class': 'ax-main', id: 'ax-main' });
    main.appendChild(buildPane('left', '실제 실행 흐름', true));
    ui.splitter = el('div', { 'class': 'ax-splitter', role: 'separator', tabindex: '0', 'aria-orientation': 'vertical', 'aria-label': '좌우 분할 조절 (←/→)',
      'aria-valuemin': '25', 'aria-valuemax': '75', 'aria-valuenow': '55', id: 'ax-splitter' });
    main.appendChild(ui.splitter);
    main.appendChild(buildRight());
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
    setupVSplitter();
  }
  function paneBar(side, title, isFlow) {
    var bar = el('div', { 'class': 'ax-pane-bar' }); bar.appendChild(el('h2', null, title));
    var z = { scale: 1 }; ui[side] = z;
    [['−', '축소', function () { zoom(side, 1 / 1.2); }], ['+', '확대', function () { zoom(side, 1.2); }]].forEach(function (b, i) {
      var x = el('button', { type: 'button', 'aria-label': (side === 'left' ? '왼쪽 ' : '오른쪽 ') + b[1], id: 'ax-' + side + (i ? '-zin' : '-zout') }, b[0]);
      x.addEventListener('click', b[2]); bar.appendChild(x);
      if (!i) { z.label = el('span', { 'class': 'ax-zoom-val', id: 'ax-' + side + '-zoom' }, '100%'); }
    });
    bar.insertBefore(z.label, bar.lastChild);
    var fitb = el('button', { type: 'button', id: 'ax-' + side + '-fit' }, '화면 맞춤'); fitb.addEventListener('click', function () { fitPane(side); }); bar.appendChild(fitb);
    if (isFlow) {
      var lb = el('label'); var lcb = el('input', { type: 'checkbox', id: 'ax-edge-labels', checked: '' });
      lcb.addEventListener('change', function () {
        S.edgeLabels = lcb.checked;
        if (ui.left.svg) ui.left.svg.classList.toggle('ax-no-labels', !lcb.checked);
      });
      lb.appendChild(lcb); lb.appendChild(document.createTextNode(' 연결 라벨')); bar.appendChild(lb);
    }
    var foc = el('button', { type: 'button', id: 'ax-' + side + '-focus', 'aria-pressed': 'false' }, '집중'); foc.addEventListener('click', function () { toggleFocus(side); }); bar.appendChild(foc);
    if (!isFlow) {
      var lab = el('label'); var cb = el('input', { type: 'checkbox', id: 'ax-badges', checked: '' });
      cb.addEventListener('change', function () { ui.badgeLayer && ui.badgeLayer.classList.toggle('ax-off', !cb.checked); });
      lab.appendChild(cb); lab.appendChild(document.createTextNode(' 구현·실행 상태 배지')); bar.appendChild(lab);
    }
    return bar;
  }
  function buildPane(side, title, isFlow) {
    var pane = el('section', { 'class': 'ax-pane', id: 'ax-' + side, 'aria-label': title });
    pane.appendChild(paneBar(side, title, isFlow));
    var vp = el('div', { 'class': 'ax-viewport', id: 'ax-' + side + '-vp', tabindex: '0', 'aria-label': title + ' 영역 (드래그로 이동, Ctrl+휠로 확대)' });
    ui[side].vp = vp; pane.appendChild(vp); setupPan(side);
    if (isFlow) {
      ui.minimap = el('div', { 'class': 'ax-minimap', id: 'ax-minimap', hidden: '', 'aria-hidden': 'true' });
      pane.appendChild(ui.minimap);
      var lg2 = el('div', { 'class': 'ax-legend', id: 'ax-flow-legend' });
      /* keys into KIND_COLOR, so the swatch is literally the colour the diagram draws */
      /* a kind with no KIND_DASH entry is dashed only in the RETURN direction, so the swatch has
         to be drawn in a direction the chapter's data really uses for that kind */
      var legendDir = {};
      D.flow.edges.forEach(function (e) { if (!legendDir[e.kind]) legendDir[e.kind] = e.direction; });
      [['DIRECT_CALL', '함수 호출'], ['HTTP_REQUEST', 'HTTP 요청'], ['EXTERNAL_REQUEST', '외부 API 요청'],
        ['DB_QUERY', 'SQL 요청'], ['DB_CONNECT', 'DB 연결'], ['CONDITIONAL', '조건부 분기'], ['ERROR', '오류 경로'],
        ['DATA_TRANSFER', '반환·데이터 전달'], ['RENDER', '상태·렌더링'], ['CALLBACK', '콜백']].forEach(function (x) {
        var sp = el('span', { 'data-legend': x[0] });
        var sw = sv('svg', { 'class': 'ax-sw-line', width: 26, height: 10, 'aria-hidden': 'true', focusable: 'false' });
        sw.appendChild(sv('path', { d: 'M1,5 H25', stroke: KIND_COLOR[x[0]], 'stroke-width': 2.4,
          'stroke-dasharray': edgeDash(x[0], legendDir[x[0]] || 'CALL'), 'marker-end': 'url(#ax-lg-head)' }));
        sp.appendChild(sw); sp.appendChild(document.createTextNode(x[1])); lg2.appendChild(sp);
      });
      var lgdefs = sv('svg', { width: 0, height: 0, 'aria-hidden': 'true', focusable: 'false', 'class': 'ax-sw-defs' });
      var lgm = sv('marker', { id: 'ax-lg-head', viewBox: '0 0 10 10', refX: '10', refY: '5', markerUnits: 'userSpaceOnUse',
        markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' });
      lgm.appendChild(sv('path', { d: 'M0.5,0.6 L10,5 L0.5,9.4 z', fill: 'context-stroke' }));
      lgdefs.appendChild(sv('defs')).appendChild(lgm); lg2.appendChild(lgdefs);
      lg2.appendChild(el('span', { id: 'ax-sel-legend' }, '· 주황 외곽선 = 선택·현재 단계 (유형 색 유지)'));
      lg2.appendChild(el('span', { id: 'ax-abbr-legend' }, '· 빈 화살촉 = 축약 연결선 (클릭 시 원본)'));
      lg2.appendChild(el('span', null, '· 회색 = 이 시나리오 미실행'));
      lg2.appendChild(el('span', { id: 'ax-dash-legend' },
        '· 실선 = 호출·요청, 균등 점선 = 반환·데이터 전달, 긴-짧은 점선 = 조건부, 긴 점선 = 오류, 촘촘한 점선 = 콜백·DB 연결'));
      pane.appendChild(lg2);
    }
    return pane;
  }
  /** right column: building blocks on top, detail panel below, draggable horizontal splitter (STEP 04). */
  function buildRight() {
    var col = el('div', { 'class': 'ax-right-col', id: 'ax-right-col' });
    var pane = el('section', { 'class': 'ax-pane', id: 'ax-right', 'aria-label': '강의안 Building Block' });
    pane.appendChild(paneBar('right', '강의안 Building Block', false));
    var vp = el('div', { 'class': 'ax-viewport', id: 'ax-right-vp', tabindex: '0', 'aria-label': '강의안 Building Block 영역 (드래그로 이동, Ctrl+휠로 확대)' });
    ui.right.vp = vp; pane.appendChild(vp); setupPan('right');
    var lg = el('div', { 'class': 'ax-legend', id: 'ax-legend' });
    [['#2976b5', '이전 학습'], ['#c76a10', '오늘 학습'], ['#a6b0bc', '후속 학습']].forEach(function (x) {
      var s = el('span'); var w = el('span', { 'class': 'ax-sw' }); w.style.background = x[0]; s.appendChild(w); s.appendChild(document.createTextNode(x[1])); lg.appendChild(s);
    });
    lg.appendChild(el('span', null, '· 색상은 학습 범위만 뜻한다(구현 완료·실행 순서 아님). 구현·실행 상태는 블록 아래 배지로 표시.'));
    pane.appendChild(lg);
    col.appendChild(pane);

    ui.vsplitter = el('div', { 'class': 'ax-vsplitter', id: 'ax-vsplitter', role: 'separator', tabindex: '0', 'aria-orientation': 'horizontal',
      'aria-label': '오른쪽 상하 분할 조절 (↑/↓)', 'aria-valuemin': '20', 'aria-valuemax': '80', 'aria-valuenow': '58' });
    col.appendChild(ui.vsplitter);

    var det = el('section', { 'class': 'ax-pane ax-detail', id: 'ax-detail', 'aria-label': '선택 요소 상세 정보' });
    var bar = el('div', { 'class': 'ax-pane-bar' });
    bar.appendChild(el('h2', { id: 'ax-detail-title' }, '상세 정보'));
    bar.appendChild(el('span', { 'class': 'ax-spacer' }));
    var pb = el('button', { type: 'button', id: 'ax-detail-pop', title: '같은 내용을 움직일 수 있는 창으로 열기' }, '팝업으로 보기');
    pb.addEventListener('click', function () { if (S.sel) openPopup(S.sel.type, S.sel.id, null); else showHelp(); });
    bar.appendChild(pb);
    var cb = el('button', { type: 'button', id: 'ax-detail-collapse', 'aria-pressed': 'false', title: '상세 정보 접기 / 펼치기' }, '접기');
    cb.addEventListener('click', function () { setDetailCollapsed(!S.detailCollapsed); });
    bar.appendChild(cb);
    var xb = el('button', { type: 'button', id: 'ax-detail-close', title: '선택을 해제하고 기본 안내로 돌아가기' }, '선택 해제');
    xb.addEventListener('click', function () { clearSelection(); });
    bar.appendChild(xb);
    det.appendChild(bar);
    ui.detailBody = el('div', { 'class': 'ax-detail-body', id: 'ax-detail-body', tabindex: '0' });
    det.appendChild(ui.detailBody);
    col.appendChild(det);
    return col;
  }

  /* ---------- left: execution flow ---------- */
  function visibleNodes(act) {
    var v = V();
    if (S.visibility === 'all') return v.nodes;
    return v.nodes.filter(function (n) { return nodeActive(n, act); });
  }
  function nodeActive(n, act) {
    for (var i = 0; i < n.members.length; i++) if (act.occ[n.members[i]]) return true;
    return false;
  }
  function edgeActiveStep(d, act) {
    var best = 0;
    d.sources.forEach(function (s) { var n = act.edge[s]; if (n && (!best || n < best)) best = n; });
    return best;
  }
  function nodeHeight(n, w) {
    if (S.expanded[n.id] && n.members.length > 1) return BOX_H2 + n.members.length * MEMBER_H + 6;
    return wrap2(n.label, NAME_SIZE, w - 20).length > 1 ? BOX_H2 : BOX_H1;
  }
  function laneLayout(nodes, retMargin) {
    var need = {}, X = {}, W = {};
    LANES.forEach(function (l) { need[l] = LANE_MIN[l]; });
    nodes.forEach(function (n) {
      var w = n.depth * INDENT + retMargin[n.lane] + Math.min(textWidth(n.label, NAME_SIZE) + 36, LANE_MAX[n.lane]);
      if (w > need[n.lane]) need[n.lane] = w;
    });
    var x = 0;
    LANES.forEach(function (l) { W[l] = Math.min(LANE_MAX[l], Math.max(LANE_MIN[l], Math.round(need[l]))); X[l] = x; x += W[l] + LANE_GAP; });
    return { X: X, W: W, total: x - LANE_GAP };
  }
  function renderFlow() {
    var act = activeSets(), nodes = visibleNodes(act), v = V(), pfx = 'ax-l-';
    /* How wide the return corridor has to be, lane by lane. Order and depth stand in for the y/x
       the boxes do not have yet; the branch they predict is the one renderFlow takes below. */
    var retMargin = {};
    LANES.forEach(function (l) { retMargin[l] = RET_MIN; });
    var retCount = {};
    v.edges.forEach(function (e) {
      var a = v.node[e.from], b = v.node[e.to];
      if (!a || !b || a.lane !== b.lane) return;
      if (S.visibility !== 'all' && !edgeActiveStep(e, act)) return;
      if (e.direction === 'CALL' && b.order > a.order && b.depth > a.depth) return;   // takes the spine
      retCount[a.lane] = (retCount[a.lane] || 0) + 1;
    });
    var retCh = {};
    LANES.forEach(function (l) {
      /* n return lines need at most n channels; reserving exactly that many keeps the outermost one
         RET_MIN inside the lane instead of letting channel() hand out an x the strip never paid for */
      var ch = Math.min(RET_CHANNELS, retCount[l] || 0);
      retCh[l] = Math.max(1, ch);
      retMargin[l] = RET_MIN + ch * RET_STEP;
    });
    var lay = laneLayout(nodes, retMargin), FLOW_W = lay.total;
    var stages = stageList(), box = {}, bands = [];
    var rowGap = ROW_GAP_BY_LEVEL[S.level] || 14;
    var y = TOP, curStage = null, band = null;
    nodes.forEach(function (n) {
      if (n.stage_id && n.stage_id !== curStage) {
        if (band) band.y1 = y - rowGap / 2;
        curStage = n.stage_id;
        var sdef = stages.filter(function (s) { return s.stage_id === curStage; })[0];
        band = { stage: sdef, y0: y, titleY: y + 18 };
        bands.push(band);
        y += STAGE_H;
      }
      var lx = lay.X[n.lane], indent = n.depth * INDENT;
      var bx = lx + PAD + indent, bw = Math.max(150, lay.W[n.lane] - PAD - retMargin[n.lane] - indent);
      var bh = nodeHeight(n, bw);
      box[n.id] = { x: bx, y: y, w: bw, h: bh, cy: y + Math.min(bh, BOX_H1) / 2, lane: n.lane, n: n };
      y += bh + rowGap;
    });
    if (band) band.y1 = y - rowGap / 2;
    var h = y + 16;

    var svg = sv('svg', { 'class': 'ax-flow-svg', viewBox: '0 0 ' + FLOW_W + ' ' + h, width: FLOW_W, height: h, role: 'group',
      'aria-label': pipeline(S.pipeline).label + ' 실행 흐름 — ' + AB.levelMeta(D.abs, S.level).label });
    svg.dataset.baseW = FLOW_W; svg.dataset.baseH = h;
    /* Four markers for the whole diagram instead of one pair per kind: `context-stroke` makes an
       arrowhead take the colour of the line it sits on, so it still matches when a state rule changes
       that colour. refX = 10 puts the tip exactly on the path end, at the node border. */
    var defs = sv('defs');
    [['arrow', 'M0.5,0.6 L10,5 L0.5,9.4 z', null], ['arrow-lg', 'M0.5,0.6 L10,5 L0.5,9.4 z', null],
      ['open', 'M1,0.8 L9.6,5 L1,9.2', 'context-stroke'], ['open-lg', 'M1,0.8 L9.6,5 L1,9.2', 'context-stroke']].forEach(function (m) {
      var mk = sv('marker', { id: pfx + m[0], 'class': 'ax-marker', viewBox: '0 0 10 10', refX: '10', refY: '5',
        markerUnits: 'userSpaceOnUse', markerWidth: ARROW_PX, markerHeight: ARROW_PX, orient: 'auto-start-reverse' });
      mk.appendChild(sv('path', { d: m[1], fill: m[2] ? 'none' : 'context-stroke', stroke: m[2] || 'none',
        'stroke-width': m[2] ? '1.9' : null, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
      defs.appendChild(mk);
    });
    svg.appendChild(defs);
    LANES.forEach(function (l) {
      svg.appendChild(sv('rect', { 'class': 'ax-lane-bg ax-lane-' + l, x: lay.X[l], y: 0, width: lay.W[l], height: h, rx: 8 }));
      var lane = D.flow.lanes.filter(function (a) { return a.lane_id === l; })[0];
      svg.appendChild(sv('text', { 'class': 'ax-lane-title', x: lay.X[l] + 12, y: 26 }, fit(lane ? lane.label : l, 13.5, lay.W[l] - 20)));
    });
    var bg = sv('g', { 'class': 'ax-stages', 'aria-hidden': 'true' });
    bands.forEach(function (b, i) {
      if (!b.stage) return;
      bg.appendChild(sv('rect', { 'class': 'ax-stage-band' + (i % 2 ? ' ax-alt' : ''), x: 0, y: b.y0 - 3, width: FLOW_W, height: Math.max(STAGE_H, b.y1 - b.y0 + 3), rx: 6 }));
      bg.appendChild(sv('line', { 'class': 'ax-stage-rule', x1: 0, y1: b.y0 - 3, x2: FLOW_W, y2: b.y0 - 3 }));
      bg.appendChild(sv('text', { 'class': 'ax-stage-title', x: 10, y: b.titleY }, fit(b.stage.label, 12.5, FLOW_W - 24)));
    });
    svg.appendChild(bg);

    var eg = sv('g', { 'class': 'ax-edges' }), ng = sv('g', { 'class': 'ax-nodes' });
    var sgl = sv('g', { 'class': 'ax-steps', 'aria-hidden': 'true' });
    /* Vertical runs that share a channel and overlap in y turn into one smeared line. Hand each run
       the first channel whose other runs do not overlap it, like colouring an interval graph; when
       every channel is taken, fall back to the least crowded one. */
    var channels = {};
    function channel(key, lanes, y0, y1) {
      if (y0 > y1) { var t = y0; y0 = y1; y1 = t; }
      var used = channels[key] || (channels[key] = []);
      var best = 0, bestHits = Infinity;
      for (var i = 0; i < lanes; i++) {
        var list = used[i] || (used[i] = []);
        var hits = 0;
        for (var j = 0; j < list.length; j++) if (y0 < list[j][1] - 2 && y1 > list[j][0] + 2) hits++;
        if (!hits) { list.push([y0, y1]); return i; }
        if (hits < bestHits) { bestHits = hits; best = i; }
      }
      used[best].push([y0, y1]);
      return best;
    }
    var labelSlots = {};
    /* Two edges can legitimately join the same pair of boxes (a call and the data it hands over).
       Spread them across the target border so neither is hidden behind the other. */
    var pairSeen = {}, pairTotal = {};
    v.edges.forEach(function (e) {
      if (!box[e.from] || !box[e.to]) return;
      if (S.visibility !== 'all' && !edgeActiveStep(e, act)) return;
      var k = e.from + '>' + e.to;
      pairTotal[k] = (pairTotal[k] || 0) + 1;
    });
    function fan(e, target) {
      var k = e.from + '>' + e.to, total = pairTotal[k] || 1;
      if (total < 2) return 0;
      var i = pairSeen[k] = (pairSeen[k] || 0);
      pairSeen[k] = i + 1;
      var span = Math.min(14, Math.max(0, target.h - 14));
      return (i - (total - 1) / 2) * (span / Math.max(1, total - 1));
    }
    /* Collect the downward calls per caller first, so all of a caller's calls share one spine. */
    var spine = {};
    v.edges.forEach(function (e) {
      var a = box[e.from], b = box[e.to];
      if (!a || !b || a.lane !== b.lane) return;
      if (S.visibility !== 'all' && !edgeActiveStep(e, act)) return;
      if (!(e.direction === 'CALL' && b.y > a.y && b.x > a.x + 4)) return;
      var sp = spine[e.from] || (spine[e.from] = { lane: a.lane, left: Infinity, y0: a.y + a.h, y1: a.y + a.h, ax: a.x });
      sp.left = Math.min(sp.left, b.x);
      sp.y1 = Math.max(sp.y1, b.cy);
    });
    Object.keys(spine).forEach(function (src) {
      var sp = spine[src];
      var base = Math.max(sp.ax + 6, sp.left - 12);
      var ch = channel('call|' + sp.lane, 4, sp.y0, sp.y1);
      /* when moving left would run into the caller's own box, step right instead: two spines must
         never share an x, whatever the indentation of the chapter's data */
      sp.x = base - ch * 7 >= sp.ax + 6 ? base - ch * 7 : sp.ax + 6 + ch * 4;
    });
    /* keep cross-lane labels from stacking on top of each other (STEP 03.3) */
    function placeLabel(key, x0, x1, y) {
      var used = labelSlots[key] = labelSlots[key] || [];
      for (var guard = 0; guard < 14; guard++) {
        var clash = used.some(function (u) { return x0 < u.x1 && x1 > u.x0 && Math.abs(y - u.y) < 12; });
        if (!clash) break;
        y -= 12;
      }
      used.push({ x0: x0, x1: x1, y: y });
      return y;
    }
    v.edges.forEach(function (e) {
      var a = box[e.from], b = box[e.to]; if (!a || !b) return;
      if (S.visibility !== 'all' && !edgeActiveStep(e, act)) return;
      var d, lx, ly, pos, anchor = 'start', col = KIND_COLOR[e.kind] || '#334155';
      var la = LANES.indexOf(a.lane), lb = LANES.indexOf(b.lane);
      if (la !== lb) {
        var key = la < lb ? a.lane + '|' + b.lane : b.lane + '|' + a.lane;
        var lo = la < lb ? a.lane : b.lane;
        var off = e.direction === 'RETURN' ? 7 : -7;
        var ch = channel('gap|' + key, 5, a.cy + off, b.cy + off);
        var gx = lay.X[lo] + lay.W[lo] + LANE_GAP / 2 + (ch - 2) * 7;
        var sx = la < lb ? a.x + a.w : a.x, ex = la < lb ? b.x : b.x + b.w;
        var ey = b.cy + off + fan(e, b);
        d = 'M' + sx + ',' + (a.cy + off) + ' H' + gx + ' V' + ey + ' H' + ex; pos = [gx, (a.cy + ey) / 2];
        lx = la < lb ? sx + 6 : sx - 6; ly = a.cy + off - 5; anchor = la < lb ? 'start' : 'end';
      } else if (e.direction === 'CALL' && b.y > a.y && b.x > a.x + 4) {
        /* a call into an indented child: run down the gutter just left of the child's own edge, so
           the line sits in open space rather than along the parent's border */
        var vx = (spine[e.from] && spine[e.from].x) || Math.max(a.x + 6, b.x - 12);
        var ty = b.cy + fan(e, b);
        d = 'M' + vx + ',' + (a.y + a.h) + ' V' + ty + ' H' + b.x; pos = [vx, (a.y + a.h + ty) / 2];
      } else {
        /* returns and back-references use the reserved strip on the right of the lane, spaced far
           enough apart to stay separate lines rather than a smear */
        var lane2 = a.lane, r = channel('ret|' + lane2, retCh[lane2], a.cy + 5, b.cy - 5);
        var rx = lay.X[lane2] + lay.W[lane2] - retMargin[lane2] + RET_STEP + r * RET_STEP;
        var ax = a.x + a.w, bx = b.x + b.w, ry = b.cy - 5 + fan(e, b);
        d = 'M' + ax + ',' + (a.cy + 5) + ' H' + rx + ' V' + ry + ' H' + bx; pos = [rx, (a.cy + ry) / 2];
      }
      var shownLabel = edgeLabelFor(e, act);
      var cls = 'ax-edge ax-ek-' + (e.kind === 'ERROR' ? 'ERROR' : e.direction) + (e.abbreviated ? ' ax-abbr' : '');
      var g = sv('g', { 'class': cls, 'data-edge-id': e.id, 'data-kind': e.kind, 'data-derived': e.derived ? '1' : null,
        'data-sources': String(e.sources.length), tabindex: '0', role: 'button', 'aria-label': shownLabel });
      g._detail = '연결: ' + nodeLabel(e.from) + ' → ' + nodeLabel(e.to) + ' · ' + EDGE_KO[e.kind] + (e.abbreviated ? ' · 축약 연결선 (원본 ' + e.sources.length + '개)' : '');
      g.appendChild(sv('path', { 'class': 'ax-edge-halo', d: d }));
      var head = e.abbreviated ? 'open' : 'arrow';
      g.appendChild(sv('path', { 'class': 'ax-edge-line', d: d, stroke: col, 'data-head': head,
        'stroke-dasharray': edgeDash(e.kind, e.direction), 'marker-end': 'url(#' + pfx + head + ')' }));
      g.appendChild(sv('path', { 'class': 'ax-edge-flow', d: d }));
      g.appendChild(sv('path', { 'class': 'ax-edge-hit', d: d }));
      if (lx !== undefined) {
        /* the abbreviation marker is a shape, not a glyph: adding text here would make the rendered label
           and the accessible name disagree (axe label-content-name-mismatch / WCAG 2.5.3) */
        var txt = fit(shownLabel, 10.5, 320), tw = textWidth(txt, 10.5) + (e.abbreviated ? 11 : 0);
        var x0 = anchor === 'start' ? lx : lx - tw;
        ly = placeLabel(a.lane + '|' + b.lane, x0, x0 + tw, ly);
        if (e.abbreviated) g.appendChild(sv('circle', { 'class': 'ax-abbr-dot', cx: anchor === 'start' ? lx - 5 : lx + 5, cy: ly - 3.5, r: 3.2 }));
        g.appendChild(sv('text', { 'class': 'ax-edge-label', x: anchor === 'start' ? lx + 5 : lx - 5, y: ly, 'text-anchor': anchor }, txt));
      }
      var stg = sv('g', { 'class': 'ax-edge-step' }); stg.appendChild(sv('circle', { r: 7.5 })); stg.appendChild(sv('text', { y: 3 }));
      sgl.appendChild(stg); g._pos = pos; g._st = stg;
      eg.appendChild(g); bindHover(g, 'edge', e.id);
    });
    nodes.forEach(function (n) {
      var b = box[n.id], s = n.occurrence_id ? IX.sym[IX.occ[n.occurrence_id].symbol_id] : null;
      var isGrp = !!(n.group_id && n.members.length > 1);
      var kindAttr = s ? s.kind : (n.concept ? 'CONCEPT' : 'GROUP');
      var g = sv('g', { 'class': 'ax-node' + (isGrp ? ' ax-grp' : '') + (n.concept ? ' ax-concept' : ''),
        'data-node-id': n.id, 'data-occ-id': n.occurrence_id || null, 'data-group-id': n.group_id || null,
        'data-kind': kindAttr, 'data-lane': n.lane, 'data-role': s ? s.chapter_role : null,
        'data-members': String(n.members.length), tabindex: '0', role: 'button', 'aria-label': n.label });
      g._detail = n.label + ' (' + laneLabel(n.lane) + ')' + (isGrp ? ' · 내부 함수 ' + n.members.length + '개' : '');
      g.appendChild(sv('rect', { 'class': 'ax-node-box', x: b.x, y: b.y, width: b.w, height: b.h, rx: kindAttr === 'DECISION' ? 14 : 7 }));
      var lines = wrap2(n.label, NAME_SIZE, b.w - 20);
      lines.forEach(function (t, i) { g.appendChild(sv('text', { 'class': 'ax-node-text', x: b.x + 9, y: b.y + 17 + i * 15 }, t)); });
      var sub = isGrp
        ? (n.concept ? '개념 묶음' : repRole(n.rep)) + ' · 내부 ' + n.members.length + '개' + (n.sublabel ? ' · ' + n.sublabel : '')
        : (s ? KIND_KO[s.kind] + (s.source.status === 'PUBLIC_VERIFIED' ? ' · 소스 ✓' : '')
          + (s.chapter_role === 'PREVIOUS_HANDOFF' ? ' · 이전 Chapter 인계' : s.chapter_role === 'OPTIONAL' ? ' · 선택 관측' : '') : '');
      var subY = b.y + (lines.length > 1 ? 47 : 32);
      g.appendChild(sv('text', { 'class': 'ax-node-kind', x: b.x + 9, y: subY }, fit(sub, KIND_SIZE, b.w - (isGrp ? 88 : 54))));
      g.appendChild(sv('text', { 'class': 'ax-node-tag', x: b.x + b.w - 9, y: subY, 'text-anchor': 'end' }));
      ng.appendChild(g); bindHover(g, isGrp ? 'group' : 'occ', isGrp ? n.group_id : n.occurrence_id);
      /* the toggle and the member rows are siblings, never children, of the node button:
         one interactive element must not contain another (axe nested-interactive / WCAG 4.1.2) */
      if (isGrp) {
        var open = !!S.expanded[n.id], glyph = open ? '−' : '+';
        var tg = sv('g', { 'class': 'ax-node-exp', 'data-expand': n.id, tabindex: '0', role: 'button',
          'aria-expanded': open ? 'true' : 'false', 'aria-label': glyph + ' ' + n.label + ' 내부 함수 ' + (open ? '접기' : '펼치기') });
        tg.appendChild(sv('rect', { x: b.x + b.w - 27, y: b.y + 5, width: 21, height: 17, rx: 4 }));
        tg.appendChild(sv('text', { x: b.x + b.w - 16.5, y: b.y + 18, 'text-anchor': 'middle' }, glyph));
        ng.appendChild(tg);
        if (open) {
          n.members.forEach(function (m, i) {
            var o = IX.occ[m], my = b.y + BOX_H2 + i * MEMBER_H;
            var shown = fit('· ' + o.label, 11, b.w - 32);
            var mg = sv('g', { 'class': 'ax-member', 'data-member': m, tabindex: '0', role: 'button',
              'aria-label': shown + ' — 상세 보기' });
            mg.appendChild(sv('rect', { x: b.x + 6, y: my - 11, width: b.w - 12, height: MEMBER_H - 1, rx: 3 }));
            mg.appendChild(sv('text', { x: b.x + 14, y: my + 1 }, shown));
            ng.appendChild(mg);
          });
        }
      }
    });
    svg.appendChild(eg);
    svg.appendChild(sv('g', { 'class': 'ax-edges-top', 'aria-hidden': 'true' }));
    svg.appendChild(sgl); svg.appendChild(ng);
    if (S.edgeLabels === false) svg.classList.add('ax-no-labels');
    ui.left.vp.textContent = ''; ui.left.vp.appendChild(svg); ui.left.svg = svg; ui.box = box; ui.lay = lay;
    svg.addEventListener('click', onSvgClick); svg.addEventListener('keydown', onSvgKey);
    applyScale('left');
    renderMinimap();
  }
  function nodeLabel(id) { var n = V().node[id]; return n ? n.label : id; }
  /** label for a merged edge, limited to the calls the chosen scenario actually makes. */
  function edgeLabelFor(e, act) {
    if (e.sources.length < 2) return e.label;
    var used = e.sources.filter(function (x) { return act.edge[x]; });
    if (!used.length || used.length === e.sources.length) return e.label;
    var labels = [];
    used.forEach(function (x) { var l = IX.edge[x].label || ''; if (labels.indexOf(l) < 0) labels.push(l); });
    if (used.length === 1) return labels[0];
    return labels.length === 1 ? labels[0] + ' ×' + used.length : labels[0] + ' 외 ' + (used.length - 1) + '건';
  }
  /** what to call a group's representative: only real functions/methods are called 함수. */
  function repRole(occId) {
    var k = occId && IX.occ[occId] ? IX.sym[IX.occ[occId].symbol_id].kind : null;
    return CALLABLE_KINDS.indexOf(k) >= 0 ? '대표 함수' : '대표 요소';
  }

  /* ---------- mini map (STEP 08) ---------- */
  function renderMinimap() {
    if (!ui.minimap) return;
    ui.minimap.hidden = !S.minimap;
    if (!S.minimap || !ui.left.svg) { ui.mmView = null; return; }
    var bw = +ui.left.svg.dataset.baseW, bh = +ui.left.svg.dataset.baseH;
    var W = 148, H = Math.max(66, Math.min(230, Math.round(W * bh / bw)));
    var kx = W / bw, ky = H / bh;
    ui.minimap.textContent = '';
    var svg = sv('svg', { viewBox: '0 0 ' + W + ' ' + H, width: W, height: H, 'aria-hidden': 'true', focusable: 'false' });
    svg.appendChild(sv('rect', { x: 0, y: 0, width: W, height: H, fill: '#fbfcfe' }));
    Object.keys(ui.box).forEach(function (id) {
      var b = ui.box[id];
      svg.appendChild(sv('rect', { 'class': 'ax-mm-node' + (ui.left.svg.querySelector('[data-node-id="' + cssEsc(id) + '"].ax-hl') ? ' ax-mm-sel' : ''),
        x: b.x * kx, y: b.y * ky, width: Math.max(1.5, b.w * kx), height: Math.max(1.2, b.h * ky), rx: 1 }));
    });
    ui.mmView = sv('rect', { 'class': 'ax-mm-view', x: 0, y: 0, width: W, height: H });
    svg.appendChild(ui.mmView);
    ui.minimap.appendChild(svg);
    ui.minimap.appendChild(el('span', { 'class': 'ax-mm-cap' }, 'Mini Map'));
    ui.mmK = { kx: kx, ky: ky, W: W, H: H, bw: bw, bh: bh };
    svg.addEventListener('pointerdown', onMinimapPoint);
    svg.addEventListener('pointermove', function (ev) { if (ev.buttons === 1) onMinimapPoint(ev); });
    updateMinimapView();
  }
  function onMinimapPoint(ev) {
    if (!ui.mmK) return;
    ev.preventDefault(); ev.stopPropagation();
    var r = ev.currentTarget.getBoundingClientRect(), vp = ui.left.vp, z = ui.left.scale;
    var fx = (ev.clientX - r.left) / r.width, fy = (ev.clientY - r.top) / r.height;
    vp.scrollLeft = fx * ui.mmK.bw * z - vp.clientWidth / 2;
    vp.scrollTop = fy * ui.mmK.bh * z - vp.clientHeight / 2;
    updateMinimapView();
  }
  function updateMinimapView() {
    if (!ui.mmView || !ui.mmK || !ui.minimap || ui.minimap.hidden) return;
    var vp = ui.left.vp, z = ui.left.scale, m = ui.mmK;
    var x = (vp.scrollLeft / z) * m.kx, y = (vp.scrollTop / z) * m.ky;
    var w = (vp.clientWidth / z) * m.kx, hh = (vp.clientHeight / z) * m.ky;
    ui.mmView.setAttribute('x', Math.max(0, Math.min(m.W, x))); ui.mmView.setAttribute('y', Math.max(0, Math.min(m.H, y)));
    ui.mmView.setAttribute('width', Math.max(4, Math.min(m.W, w))); ui.mmView.setAttribute('height', Math.max(4, Math.min(m.H, hh)));
  }
  function defaultMinimap(level) { return level !== levelsAvail()[0]; }
  function syncMinimapDefault() {
    if (S.minimapUser) return;
    S.minimap = defaultMinimap(S.level);
    $('ax-minimap-toggle').setAttribute('aria-pressed', String(S.minimap));
  }
  function setMinimap(on) {
    S.minimapUser = true;
    S.minimap = !!on;
    $('ax-minimap-toggle').setAttribute('aria-pressed', String(S.minimap));
    renderMinimap();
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
      // default: inside the block's bottom corners; a figure with short blocks may give an explicit
      // badge row (svg_anchor.badge_x / badge_y) so the badges never cover the block's own text
      var badgeRow = typeof a.badge_x === 'number', by = typeof a.badge_y === 'number' ? a.badge_y : a.y + a.height - 21;
      var i1 = badge(badgeRow ? a.badge_x : a.x + 7, by, IMPL_KO[b.implementation_state],
        b.implementation_state === 'IMPLEMENTED' ? '#dcfce7' : b.implementation_state === 'PARTIAL' ? '#fef3c7' : '#f1f5f9', '#0f172a',
        '구현 상태: ' + IMPL_KO[b.implementation_state] + ' — ' + b.implementation_note);
      var e1 = badge(badgeRow ? a.badge_x + 72 : a.x + a.width - 74, by, '', '#ffffff', '#0f172a', '');
      e1.setAttribute('data-exec-for', b.block_id);
      layer.appendChild(i1); layer.appendChild(e1);
    });
    svg.appendChild(layer); ui.badgeLayer = layer;
    if ($('ax-badges') && !$('ax-badges').checked) layer.classList.add('ax-off');
    ui.right.vp.textContent = ''; ui.right.vp.appendChild(svg); ui.right.svg = svg;
    svg.addEventListener('click', onSvgClick); svg.addEventListener('keydown', onSvgKey);
  }
  function badge(x, y, text, fill, ink, tip) {
    var g = sv('g', { 'class': 'ax-badge' });
    g.appendChild(sv('rect', { x: x, y: y, width: 68, height: 18, rx: 9, fill: fill, stroke: '#475569' }));
    g.appendChild(sv('text', { x: x + 34, y: y + 13.5, 'text-anchor': 'middle', fill: ink }, text));
    g.appendChild(sv('title', null, tip || text));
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
    var act = activeSets(), v = V();
    ui.left.svg.querySelectorAll('.ax-node').forEach(function (g) {
      var n = v.node[g.getAttribute('data-node-id')], on = !!(n && nodeActive(n, act));
      g.classList.toggle('ax-inactive', !on);
      g.querySelector('.ax-node-tag').textContent = on ? '' : '미실행';
    });
    ui.left.svg.querySelectorAll('.ax-edge').forEach(function (g) {
      var d = v.edge[g.getAttribute('data-edge-id')], n = d ? edgeActiveStep(d, act) : 0;
      g.classList.toggle('ax-inactive', !n);
      var st = g._st;
      st.classList.toggle('ax-dim', !n);
      if (n) {
        var nums = stepNumbersOf(d.id);
        st.setAttribute('transform', 'translate(' + g._pos[0] + ',' + g._pos[1] + ')');
        st.querySelector('text').textContent = nums.length ? nums[0] + (nums.length > 1 ? '+' : '') : String(n);
        st.style.display = '';
      } else { st.style.display = 'none'; st.querySelector('text').textContent = ''; }
    });
    ui.right.svg.querySelectorAll('[data-exec-for]').forEach(function (g) {
      var s = blockExecState(g.getAttribute('data-exec-for'), act), t = EXEC_KO[s];
      g.querySelector('text').textContent = t;
      g.querySelector('title').textContent = '실행 상태: ' + t + ' (현재 경로·모드·시나리오 기준)';
      g.querySelector('rect').setAttribute('fill', s === 'ACTIVE' ? '#ffe8cc' : s === 'CONDITIONAL' ? '#e7f5ff' : '#ffffff');
      g.querySelector('rect').setAttribute('stroke-dasharray', s === 'INACTIVE' ? '3 2' : '');
    });
    document.querySelectorAll('[data-pipeline]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-pipeline') === S.pipeline)); });
    document.querySelectorAll('[data-level]').forEach(function (b) { b.setAttribute('aria-pressed', String(+b.getAttribute('data-level') === S.level)); });
    document.querySelectorAll('[data-visibility]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-visibility') === S.visibility)); });
    var modes = modesOf(S.pipeline);
    document.querySelectorAll('[data-mode]').forEach(function (b) {
      var m = b.getAttribute('data-mode'); b.setAttribute('aria-pressed', String(m === S.mode)); b.disabled = modes.indexOf(m) < 0;
      b.title = modes.indexOf(m) < 0 ? '이 경로는 ' + modes.join('/') + '만 지원' : '';
    });
    ui.scenario.textContent = '';
    scenariosFor(S.pipeline, S.mode).forEach(function (s) { var o = el('option', { value: s.scenario_id }, s.label); if (s.scenario_id === S.scenario) o.selected = true; ui.scenario.appendChild(o); });
    var meta = AB.levelMeta(D.abs, S.level);
    ui.levelNote.textContent = meta.label + ' · 표시 ' + visibleNodes(act).length + '개 / 이 경로 원본 ' + (IX.pipeOcc[S.pipeline] || []).length + '개';
    ui.levelNote.title = meta.description;
    renderStrip(act.sc);
    ui.left.svg.querySelectorAll('.ax-node, .ax-edge').forEach(relabel);
    applyHighlight();
    renderDetail();
  }
  // accessible name comes from the visible text (WCAG 2.5.3 label-in-name); the detail is the description.
  // Sibling <text> runs of one group are read back to back, so the name starts with them joined exactly as
  // rendered. Status markers that sit in a nested group (step badges) are kept in their own aria-hidden
  // layer instead, because a nested run is read space-separated and would no longer match the name.
  function visibleText(g) {
    return [].filter.call(g.querySelectorAll('text'), function (t) {
      return t.textContent && !t.closest('[style*="display: none"]') && !t.closest('.ax-node-exp') && !t.closest('.ax-member');
    }).map(function (t) { return t.textContent; }).join('');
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
    if (sc.step_details && sc.step_details.length) s.appendChild(el('span', { 'class': 'ax-disclaimer', id: 'ax-precomputed' }, '단계 결과는 합성 데이터로 미리 계산한 값입니다 (사전 계산 · 합성).'));
    s.appendChild(el('span', { 'class': 'ax-disclaimer' }, '정적 시각화 — 이 페이지는 모델·Embedding·DB·LangSmith에 어떤 요청도 보내지 않습니다.'));
    if (S.level !== AB.DETAIL) s.appendChild(el('span', { 'class': 'ax-levelbadge', id: 'ax-level-badge' }, AB.levelMeta(D.abs, S.level).label + ' — 원본 실행 흐름을 묶어서 보여 줍니다 (Level 3 상세에서 전체 확인)'));
    if (S.step >= 0) s.appendChild(el('span', { 'class': 'ax-demo' }, '시연 중: 사전 검증된 실행 경로 재생 (실제 런타임·API 호출 아님)'));
  }

  /* ---------- selection & highlight ---------- */
  function symbolsOfNode(n) {
    var out = [];
    n.members.forEach(function (m) { var s = IX.occ[m].symbol_id; if (out.indexOf(s) < 0) out.push(s); });
    return out;
  }
  /** The run this element takes part in: what led here, and what it leads to. Follows the
   *  direction of execution and only ever edges this scenario actually runs - the visibility
   *  option changes what is drawn, never what is claimed to have executed. */
  function reachFrom(startId, act) {
    var v = V(), seen = {}, edges = {};
    function walk(start, forward) {
      var queue = [start], local = {};
      local[start] = 1;
      while (queue.length) {
        var cur = queue.shift();
        v.edges.forEach(function (e) {
          if (!edgeActiveStep(e, act)) return;          // never light a route this run does not take
          var from = forward ? e.from : e.to, to = forward ? e.to : e.from;
          if (from !== cur) return;
          edges[e.id] = 1;
          if (!local[to]) { local[to] = 1; seen[to] = 1; queue.push(to); }
        });
      }
    }
    seen[startId] = 1;
    walk(startId, true); walk(startId, false);
    return { node: seen, edge: edges };
  }
  function relatedFor() {
    var r = { node: {}, node2: {}, edge: {}, edge2: {}, block: {} }, v = V(), s = S.sel;
    if (!s) return r;
    if (s.type === 'block') {
      r.block[s.id] = 1;
      var syms = IX.blockSyms[s.id] || [];
      v.nodes.forEach(function (n) { if (symbolsOfNode(n).some(function (x) { return syms.indexOf(x) >= 0; })) r.node[n.id] = 1; });
      v.edges.forEach(function (e) { var a = r.node[e.from], b = r.node[e.to]; if (a && b) r.edge[e.id] = 1; else if (a || b) r.edge2[e.id] = 1; });
      return r;
    }
    if (s.type === 'edge') {
      var eid = selEdge(), d = eid && v.edge[eid];
      if (d) {
        r.edge[eid] = 1; r.node2[d.from] = 1; r.node2[d.to] = 1;
        [d.from, d.to].forEach(function (x) { symbolsOfNode(v.node[x]).forEach(function (sy) { IX.sym[sy].block_ids.forEach(function (b) { r.block[b] = 1; }); }); });
      }
      return r;
    }
    var nid = selNode();
    if (!nid) return r;
    r.node[nid] = 1;
    v.edges.forEach(function (e) { if (e.from === nid || e.to === nid) r.edge2[e.id] = 1; });
    if (S.scope === 'path') {                       // the whole run this function takes part in
      var far = reachFrom(nid, activeSets());
      Object.keys(far.node).forEach(function (x) { if (x !== nid) r.node2[x] = 1; });
      Object.keys(far.edge).forEach(function (x) { r.edge2[x] = 1; });
    }
    if (s.type === 'occ') {
      (IX.symOcc[IX.occ[s.id].symbol_id] || []).forEach(function (x) {
        if (IX.occ[x].pipeline_id !== S.pipeline) return;
        var other = v.nodeOf[x]; if (other !== undefined && other !== nid) r.node2[other] = 1;
      });
      IX.sym[IX.occ[s.id].symbol_id].block_ids.forEach(function (b) { r.block[b] = 1; });
    } else {
      symbolsOfNode(v.node[nid]).forEach(function (sy) { IX.sym[sy].block_ids.forEach(function (b) { r.block[b] = 1; }); });
    }
    return r;
  }
  function applyHighlight() {
    var r = relatedFor(), stepE = null, visited = {}, v = V();
    if (S.step >= 0 && S.stepList[S.step]) {
      stepE = S.stepList[S.step].edge_id;
      for (var i = 0; i < S.step; i++) visited[S.stepList[i].edge_id] = 1;
      var d = v.edge[stepE];
      r = { node: {}, node2: {}, edge: {}, edge2: {}, block: {} };
      if (d) [d.from, d.to].forEach(function (x) { if (v.node[x]) symbolsOfNode(v.node[x]).forEach(function (sy) { IX.sym[sy].block_ids.forEach(function (b) { r.block[b] = 1; }); }); });
    }
    var sd = stepE ? v.edge[stepE] : null;
    ui.left.svg.querySelectorAll('.ax-node').forEach(function (g) {
      var id = g.getAttribute('data-node-id');
      var isStep = sd && (sd.from === id || sd.to === id);
      g.classList.toggle('ax-step', !!isStep); g.classList.toggle('ax-hl', !!r.node[id]); g.classList.toggle('ax-hl2', !!r.node2[id]);
    });
    ui.left.svg.querySelectorAll('.ax-edge').forEach(function (g) {
      var id = g.getAttribute('data-edge-id');
      g.classList.toggle('ax-step', id === stepE); g.classList.toggle('ax-visited', !!visited[id] && id !== stepE);
      g.classList.toggle('ax-hl', !!r.edge[id]); g.classList.toggle('ax-hl2', !!r.edge2[id]);
    });
    ui.right.svg.querySelectorAll('.ax-block').forEach(function (g) {
      var id = g.getAttribute('data-block-id'); g.classList.toggle('ax-hl', !!r.block[id] && !stepE); g.classList.toggle('ax-step', !!r.block[id] && !!stepE);
      g.setAttribute('aria-pressed', String(!!r.block[id]));
    });
    ui.left.svg.classList.toggle('ax-dim-others', !!(S.sel || stepE));
    raiseEmphasised();
    return r;
  }
  /** Put the emphasised edges visually on top of the other lines without touching the DOM order
   *  of anything interactive: moving the real groups dropped keyboard focus and reshuffled the tab
   *  sequence. A copy of the geometry is painted into a decorative layer instead; the real edge
   *  keeps its place, its focus and its hit area. Still below the nodes, so names stay readable. */
  function raiseEmphasised() {
    var svg = ui.left.svg, top = svg && svg.querySelector('.ax-edges-top');
    if (!top) return;
    top.textContent = '';
    svg.querySelectorAll('.ax-edges > .ax-edge.ax-hl2, .ax-edges > .ax-edge.ax-visited, '
      + '.ax-edges > .ax-edge.ax-hl, .ax-edges > .ax-edge.ax-step').forEach(function (g) {
      var copy = g.cloneNode(true), state = [];
      ['ax-hl', 'ax-hl2', 'ax-step', 'ax-visited', 'ax-abbr'].forEach(function (c) {
        if (g.classList.contains(c)) state.push(c);
      });
      copy.setAttribute('class', 'ax-ghost ' + state.join(' '));
      ['tabindex', 'role', 'id', 'aria-label', 'data-edge-id', 'data-kind', 'data-derived', 'data-sources']
        .forEach(function (a) { copy.removeAttribute(a); });
      copy.setAttribute('aria-hidden', 'true');
      copy.querySelectorAll('.ax-edge-hit').forEach(function (h) { h.remove(); });
      top.appendChild(copy);
    });
  }
  function select(type, id, opt) {
    opt = opt || {};
    // merged edges have a synthetic, level-local id; remember a real one so the selection and the
    // deep link stay valid at every level and across releases
    if (type === 'edge' && String(id).indexOf(AB.PREFIX) === 0) {
      var dsp = V().edge[id];
      if (!dsp || !dsp.sources.length) return;            // never store an unresolvable synthetic id
      var actNow = activeSets();
      id = dsp.sources.filter(function (x) { return actNow.edge[x]; })[0] || dsp.sources[0];
    }
    stopPlay(); S.step = -1; S.srcStep = -1;
    S.sel = { type: type, id: id };
    var r = applyHighlight(); renderStrip(currentScenario()); updateStepLabel(); renderDetail();
    scrollToHighlights(r, type);
    if (opt.open === true) openPopup(type, id, opt.anchor);
    if (!opt.noHash) writeHash(false);
  }
  function clearSelection() { S.sel = null; closePopup(false); applyHighlight(); renderDetail(); writeHash(false); }
  function scrollToHighlights(r, type) {
    var lsel = null;
    if (type === 'edge') { var eid = selEdge(); if (eid) lsel = '[data-edge-id="' + cssEsc(eid) + '"]'; }
    else {
      var nid = selNode();
      if (nid) lsel = '[data-node-id="' + cssEsc(nid) + '"]';
      else { var k = Object.keys(r.node)[0]; if (k) lsel = '[data-node-id="' + cssEsc(k) + '"]'; }
    }
    if (lsel) scrollIntoPane('left', ui.left.svg.querySelector(lsel));
    var bk = Object.keys(r.block)[0];
    if (bk && type !== 'block') scrollIntoPane('right', ui.right.svg.querySelector('[data-block-id="' + cssEsc(bk) + '"]'));
  }
  function scrollIntoPane(side, node) {
    if (!node) return;
    var vp = ui[side].vp, a = node.getBoundingClientRect(), v = vp.getBoundingClientRect();
    var pad = 40;
    if (a.top < v.top + pad || a.bottom > v.bottom - pad) vp.scrollTop += (a.top + a.height / 2) - (v.top + v.height / 2);
    if (a.left < v.left + pad || a.right > v.right - pad) vp.scrollLeft += (a.left + a.width / 2) - (v.left + v.width / 2);
    if (side === 'left') updateMinimapView();
  }
  function targetOf(t) {
    var g = t.closest && t.closest('[data-expand],[data-member],[data-node-id],[data-edge-id],[data-block-id]');
    if (!g || g.closest('.ax-badges')) return null;
    if (g.hasAttribute('data-expand')) return { type: 'expand', id: g.getAttribute('data-expand'), g: g };
    if (g.hasAttribute('data-member')) return { type: 'occ', id: g.getAttribute('data-member'), g: g };
    if (g.hasAttribute('data-node-id')) {
      var n = V().node[g.getAttribute('data-node-id')];
      if (!n) return null;
      return n.group_id && n.members.length > 1 ? { type: 'group', id: n.group_id, g: g } : { type: 'occ', id: n.occurrence_id, g: g };
    }
    if (g.hasAttribute('data-edge-id')) return { type: 'edge', id: g.getAttribute('data-edge-id'), g: g };
    return { type: 'block', id: g.getAttribute('data-block-id'), g: g };
  }
  function onSvgClick(ev) {
    if (ui.dragged) { ui.dragged = false; return; }
    var t = targetOf(ev.target); if (!t) return;
    if (t.type === 'expand') { toggleExpand(t.id); return; }
    ui.lastFocus = t.g;
    if (ev.detail >= 2 && t.g.hasAttribute('data-node-id')) {
      var n = V().node[t.g.getAttribute('data-node-id')];
      if (n && n.members.length > 1) { toggleExpand(n.id); return; }
    }
    select(t.type, t.id, { anchor: { x: ev.clientX, y: ev.clientY } });
  }
  function onSvgKey(ev) {
    var t = targetOf(ev.target); if (!t) return;
    if (t.type === 'expand') { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); toggleExpand(t.id); } return; }
    if (ev.key === 'Enter' || ev.key === ' ') {
      ev.preventDefault(); ui.lastFocus = t.g; var r = t.g.getBoundingClientRect();
      select(t.type, t.id, { anchor: { x: r.right, y: r.top } });
    } else if ((ev.key === '+' || ev.key === '-') && t.g.hasAttribute('data-node-id')) {
      var n = V().node[t.g.getAttribute('data-node-id')];
      if (n && n.members.length > 1) { ev.preventDefault(); toggleExpand(n.id); }
    }
  }
  function toggleExpand(nid) {
    if (S.expanded[nid]) delete S.expanded[nid]; else S.expanded[nid] = 1;
    var n = V().node[nid];
    renderFlow(); applyState();
    announce((n ? n.label : '') + ' 내부 함수 ' + (S.expanded[nid] ? '펼침' : '접음'));
    var g = ui.left.svg.querySelector('[data-expand="' + cssEsc(nid) + '"]');
    if (g) g.focus({ preventScroll: true });
  }

  /* ---------- hover tooltip ---------- */
  function tipText(type, id) {
    var act = activeSets(), v = V();
    if (type === 'group') {
      var n = v.node[id]; if (!n) return id;
      var hit = n.members.filter(function (m) { return act.occ[m]; }).length;
      return n.label + ' — 그룹 · 내부 함수 ' + n.members.length + '개 중 ' + hit + '개 실행 · 클릭: 상세 / +: 펼치기';
    }
    if (type === 'occ') { var o = IX.occ[id], s = IX.sym[o.symbol_id]; return o.label + ' — ' + KIND_KO[s.kind] + ' · ' + LOC_KO[s.location] + ' · ' + (act.occ[id] ? '이 시나리오에서 실행' : '이 시나리오에서 실행 안 됨'); }
    if (type === 'edge') {
      var d = v.edge[id]; if (!d) return id;
      var n2 = edgeActiveStep(d, act);
      var nums = stepNumbersOf(d.id);
      return EDGE_KO[d.kind] + ': ' + edgeLabelFor(d, act) + (d.abbreviated ? ' · 축약 연결선 (원본 ' + d.sources.length + '개)' : '') + (n2 ? ' (단계 ' + nums.join(', ') + ')' : ' (이 시나리오에서 사용 안 됨)');
    }
    var b = IX.block[id]; return b.label + ' — ' + LEARN_KO[b.learning_state] + ' · ' + IMPL_KO[b.implementation_state] + ' · 연결 함수 ' + (IX.blockSyms[id] || []).length + '개';
  }
  function bindHover(g, type, id) {
    if (!id) return;
    function show(x, y) { ui.tip.textContent = tipText(type, id); ui.tip.hidden = false; var w = ui.tip.offsetWidth, h = ui.tip.offsetHeight;
      ui.tip.style.left = Math.min(window.innerWidth - w - 6, x + 14) + 'px'; ui.tip.style.top = Math.min(window.innerHeight - h - 6, y + 14) + 'px'; }
    g.addEventListener('mouseenter', function (ev) { show(ev.clientX, ev.clientY); });
    g.addEventListener('mousemove', function (ev) { show(ev.clientX, ev.clientY); });
    g.addEventListener('mouseleave', function () { ui.tip.hidden = true; });
    g.addEventListener('focus', function () { var r = g.getBoundingClientRect(); show(r.left, r.bottom); });
    g.addEventListener('blur', function () { ui.tip.hidden = true; });
  }

  /* ---------- detail content (shared by the right-hand panel and the floating popup) ---------- */
  function row(dl, k, v) { dl.appendChild(el('dt', null, k)); var dd = el('dd'); if (v instanceof Node) dd.appendChild(v); else dd.textContent = v === null || v === undefined || v === '' ? '—' : String(v); dl.appendChild(dd); }
  function chip(label, type, id, cls) { var b = el('button', { type: 'button', 'class': 'ax-chip' + (cls ? ' ' + cls : ''), 'data-goto-type': type, 'data-goto-id': id }, label); b.addEventListener('click', function () { select(type, id, { anchor: ui.popAnchor }); }); return b; }
  function frag(nodes) { var f = el('span'); nodes.forEach(function (n) { f.appendChild(n); }); if (!nodes.length) f.textContent = '—'; return f; }
  function statusSpan(text, cls) { return el('span', { 'class': 'ax-status ' + (cls || '') }, text); }
  /** step result of an occurrence in the current scenario (optional scenario.step_details), or null. */
  function stepDetail(occId, sc) {
    sc = sc || currentScenario();
    var list = sc && sc.step_details ? sc.step_details : [];
    for (var i = 0; i < list.length; i++) if (list[i].occurrence_id === occId) return list[i];
    return null;
  }
  function verdictSpan(sd) { return statusSpan(VERDICT_KO[sd.verdict] || sd.verdict, VERDICT_CLS[sd.verdict]); }
  /** small data tables (rankings, RRF sums, before/after rerank ...) rendered with textContent only. */
  function stepTables(sd) {
    var box = el('div', { 'class': 'ax-steptables' });
    (sd.tables || []).forEach(function (t) {
      var tb = el('table', { 'class': 'ax-steptable' });
      tb.appendChild(el('caption', null, t.title));
      var hr = el('tr'); t.columns.forEach(function (c) { hr.appendChild(el('th', { scope: 'col' }, c)); });
      var th = el('thead'); th.appendChild(hr); tb.appendChild(th);
      var bd = el('tbody');
      t.rows.forEach(function (r, i) {
        var tr = el('tr', { 'class': (t.highlight || []).indexOf(i) >= 0 ? 'ax-row-hl' : null });
        r.forEach(function (c) { tr.appendChild(el('td', null, c)); });
        bd.appendChild(tr);
      });
      tb.appendChild(bd); box.appendChild(tb);
      if (t.note) box.appendChild(el('div', { 'class': 'ax-note' }, t.note));
    });
    return box;
  }
  /** the per-scenario block shown for one occurrence: input, output, verdict, next step, lecture STEP. */
  function stepBlock(sd, primary) {
    var box = el('div', { 'class': 'ax-step', id: primary ? 'ax-step-detail' : null, 'data-verdict': sd.verdict });
    var dl = el('dl');
    row(dl, '시나리오 입력', sd.input);
    row(dl, '시나리오 출력', sd.output);
    var vd = el('span'); vd.appendChild(verdictSpan(sd)); vd.appendChild(document.createTextNode(' ' + sd.reason)); row(dl, '판정', vd);
    row(dl, '다음 단계', sd.next);
    row(dl, '강의 STEP', (sd.lesson_ref || []).join(' · '));
    row(dl, '값의 근거', EVID_KO[sd.evidence] || sd.evidence);
    box.appendChild(dl);
    if (sd.tables && sd.tables.length) box.appendChild(stepTables(sd));
    return box;
  }
  function sourceNode(s, idAttr) {
    var src = s.source, f = el('span');
    if (src.status === 'PUBLIC_VERIFIED' && safeUrl(src.url)) {
      var a = el('a', { href: src.url, target: '_blank', rel: 'noopener noreferrer', id: idAttr || null }, 'GitHub 소스 보기 (' + src.path.split('/').pop() + ' L' + src.start_line + '–' + src.end_line + ')');
      f.appendChild(a); f.appendChild(el('div', { 'class': 'ax-note' }, '고정 Commit 링크 · 인터넷 연결 필요'));
    } else if (src.status === 'PUBLIC_PENDING') {
      f.appendChild(statusSpan(SRC_KO[src.status], 'warn'));
      f.appendChild(el('div', { 'class': 'ax-srcpath', id: idAttr ? idAttr + '-pending' : null },
        src.path + (src.start_line ? ' L' + src.start_line + '–' + src.end_line : ' (행 번호 확정 전)')));
      f.appendChild(el('div', { 'class': 'ax-note' }, '공개 저장소의 고정 Commit이 정해지면 GitHub 링크로 바뀝니다. 지금은 위치만 표시합니다.'));
      if (safeUrl(src.doc_url)) { var dp = el('a', { href: src.doc_url, target: '_blank', rel: 'noopener noreferrer' }, '공식 문서 (인터넷 필요)'); f.appendChild(el('div')).appendChild(dp); }
    } else {
      f.appendChild(statusSpan(SRC_KO[src.status], src.status === 'NOT_PUBLIC' ? 'warn' : ''));
      if (src.status === 'NOT_PUBLIC') f.appendChild(el('div', null, '공개 승인된 완료 코드가 아직 없어 소스 링크를 제공하지 않습니다.'));
      if (safeUrl(src.doc_url)) { var d = el('a', { href: src.doc_url, target: '_blank', rel: 'noopener noreferrer' }, '공식 문서 (인터넷 필요)'); f.appendChild(el('div')).appendChild(d); }
    }
    return f;
  }
  function nodeChip(nid) {
    var n = V().node[nid];
    return n.group_id && n.members.length > 1 ? chip(n.label, 'group', n.group_id) : chip(n.label, 'occ', n.occurrence_id);
  }
  /** Direct callers and callees, or the whole execution path this element takes part in. */
  function scopeControl(primary) {
    var wrap = el('span', { 'class': 'ax-scope', role: 'group', 'aria-label': '강조 범위' });
    [['direct', '직접 연결만'], ['path', '전체 실행 경로']].forEach(function (o) {
      var b = el('button', { type: 'button', 'class': 'ax-chip', 'data-scope': o[0],
        id: primary ? 'ax-scope-' + o[0] : null, 'aria-pressed': String(S.scope === o[0]) }, o[1]);
      b.addEventListener('click', function () {
        S.scope = o[0];
        var rr = applyHighlight(); renderDetail();
        if (!ui.pop.hidden && S.sel) openPopup(S.sel.type, S.sel.id, ui.popAnchor);
        scrollToHighlights(rr, S.sel ? S.sel.type : 'occ');
      });
      wrap.appendChild(b);
    });
    return wrap;
  }
  function gotoDetailButton(occId, primary) {
    var btn = el('button', { type: 'button', 'class': 'ax-chip ax-act', id: primary ? 'ax-goto-detail' : null }, 'Level 3 상세에서 이 함수 보기');
    btn.addEventListener('click', function () { setLevel(AB.DETAIL, { sel: { type: 'occ', id: occId } }); });
    return btn;
  }
  /** builds the detail body for a selection. `primary` marks the instance that owns the unique DOM ids. */
  function detailFor(type, id, primary) {
    var act = activeSets(), v = V(), b = el('div'), dl = el('dl'), title = '';
    if (type === 'occ' && IX.occ[id]) {
      var o = IX.occ[id], s = IX.sym[o.symbol_id];
      title = o.label;
      var nid = v.nodeOf[id], host = nid !== undefined ? v.node[nid] : null;
      if (host && host.members.length > 1) {
        var hint = el('div', { 'class': 'ax-hostnote', id: primary ? 'ax-host-note' : null });
        hint.appendChild(document.createTextNode('현재 ' + AB.levelMeta(D.abs, S.level).label + '에서는 '));
        hint.appendChild(chip(host.label, 'group', host.group_id));
        hint.appendChild(document.createTextNode(' 그룹 안에 묶여 있습니다. '));
        hint.appendChild(gotoDetailButton(id, primary));
        b.appendChild(hint);
      }
      row(dl, '종류', KIND_KO[s.kind] + ' (' + s.kind + ')' + (s.chapter_role === 'PREVIOUS_HANDOFF' ? ' · 이전 Chapter 인계' : s.chapter_role === 'OPTIONAL' ? ' · 선택 관측' : ''));
      row(dl, '이름', s.display_name);
      row(dl, '주요 기능', s.description);
      row(dl, '실행 위치', LOC_KO[s.location]);
      row(dl, '입력', s.input); row(dl, '출력', s.output);
      row(dl, '실행 조건', (s.condition || '—') + ' · 모드 ' + s.modes + ' · ' + (act.occ[id] ? '현재 시나리오에서 실행됨' : '현재 시나리오에서 실행 안 됨'));
      var pe = IX.pipeEdges[S.pipeline] || [];
      row(dl, '호출자', frag(pe.filter(function (e) { return e.to === id; }).map(function (e) { return chip(IX.occ[e.from].label + ' · ' + EDGE_KO[e.kind], 'occ', e.from); })));
      row(dl, '피호출자', frag(pe.filter(function (e) { return e.from === id; }).map(function (e) { return chip(IX.occ[e.to].label + ' · ' + EDGE_KO[e.kind], 'occ', e.to); })));
      var others = (IX.symOcc[o.symbol_id] || []).filter(function (x) { return x !== id && IX.occ[x].pipeline_id === S.pipeline; });
      if (others.length) row(dl, '같은 함수의 다른 실행 시점', frag(others.map(function (x) { return chip(IX.occ[x].label, 'occ', x); })));
      row(dl, 'Chapter', D.release.chapter_id.replace('ch', 'Chapter '));
      row(dl, 'Building Block', frag(s.block_ids.map(function (bid) { return chip(IX.block[bid].label, 'block', bid); })));
      row(dl, '강의안 절', s.lesson_ref.join(' · '));
      row(dl, '강조 범위', scopeControl(primary));
      row(dl, '소스', sourceNode(s, primary ? 'ax-src-link' : null));
      var vf = el('span'); vf.appendChild(statusSpan(s.verification.status, s.verification.status === 'LOCAL_VERIFIED' ? 'ok' : 'warn')); vf.appendChild(el('div', null, s.verification.note)); row(dl, '검증 상태', vf);
      if (o.note) row(dl, '메모', o.note);
      var sdo = stepDetail(id);
      if (sdo) { b.appendChild(dl); b.appendChild(el('h3', null, '이 시나리오에서의 단계 결과')); b.appendChild(stepBlock(sdo, primary)); return { title: title, body: b }; }
    } else if (type === 'group' && groupDef(id)) {
      var g = groupDef(id), n = v.node[id], mem = g.member_occurrence_ids;
      var ran = [], never = [], blocks = {}, inSet = {};
      mem.forEach(function (m) { inSet[m] = 1; IX.sym[IX.occ[m].symbol_id].block_ids.forEach(function (x) { blocks[x] = 1; }); });
      var pe = IX.pipeEdges[S.pipeline] || [];
      title = g.label + (g.sublabel ? ' — ' + g.sublabel : '');
      if (!n) {
        var hostId = v.nodeOf[mem[0]], hostNode = hostId !== undefined ? v.node[hostId] : null;
        var gh = el('div', { 'class': 'ax-hostnote', id: primary ? 'ax-group-elsewhere' : null });
        gh.appendChild(document.createTextNode('이 그룹은 다른 상세도의 묶음입니다. 현재 '
          + AB.levelMeta(D.abs, S.level).label + '에서는 '));
        if (hostNode) gh.appendChild(hostNode.group_id && hostNode.members.length > 1
          ? chip(hostNode.label, 'group', hostNode.group_id) : chip(hostNode.label, 'occ', hostNode.occurrence_id));
        gh.appendChild(document.createTextNode(' 으로 표시됩니다. 아래 내용은 원본 실행 흐름 기준입니다.'));
        b.appendChild(gh);
      }
      row(dl, '종류', (g.kind === 'CONCEPT_GROUP' ? '개념 묶음 (대표 함수 없음)' : '함수 그룹') + ' · ' + AB.levelMeta(D.abs, S.level).label);
      row(dl, '주요 역할', g.description);
      row(dl, repRole(g.representative_occurrence_id), g.representative_occurrence_id
        ? chip(IX.occ[g.representative_occurrence_id].label, 'occ', g.representative_occurrence_id)
        : '없음 — 실제 함수가 아닌 개념 묶음입니다.');
      row(dl, '실행 위치', laneLabel(g.lane));
      var ranMembers = mem.filter(function (m) { return act.occ[m]; }).length;
      row(dl, '실행 상태', ranMembers
        ? '현재 시나리오에서 내부 함수 ' + mem.length + '개 중 ' + ranMembers + '개 실행'
        : '현재 시나리오에서 실행 안 됨 (내부 함수 ' + mem.length + '개 모두)');
      row(dl, '입력', g.input); row(dl, '출력', g.output);
      row(dl, '실행 조건', g.condition);
      row(dl, '내부에 포함된 함수 수', mem.length + '개 (원본 실행 노드 기준)');
      row(dl, '내부 함수 목록', frag(mem.map(function (m) { return chip(IX.occ[m].label, 'occ', m, 'ax-member-chip'); })));
      var inner = pe.filter(function (e) { return inSet[e.from] && inSet[e.to]; });
      row(dl, '그룹 내부 호출', inner.length
        ? frag(inner.map(function (e) {
            return chip((IX.edge[e.edge_id].label || e.edge_id) + (act.edge[e.edge_id] ? ' · 실행' : ' · 미실행'),
              'edge', e.edge_id, act.edge[e.edge_id] ? 'ax-ran' : 'ax-notran');
          }))
        : '없음 (내부 호출 없음)');
      // counted from the real edges of the group's own members, so this is the same answer whichever
      // level is on screen, and it can never disagree with the strip's "외부 호출"
      var extTally = {}, extOrder = [];
      pe.forEach(function (e) {
        if (!inSet[e.from] || inSet[e.to] || EXT_KINDS.indexOf(e.kind) < 0) return;
        var key = IX.occ[e.to].label + '|' + EDGE_KO[e.kind];
        if (!(key in extTally)) { extTally[key] = 0; extOrder.push(key); }
        if (act.edge[e.edge_id]) extTally[key] += 1;
      });
      extOrder.forEach(function (key) { (extTally[key] ? ran : never).push(key); });
      var extNode = el('span');
      extNode.appendChild(el('div', { 'class': 'ax-ext-head' }, '이 시나리오에서'));
      if (ran.length) ran.forEach(function (key) {
        var parts = key.split('|');
        extNode.appendChild(el('div', { 'class': 'ax-extline', 'data-ext': key + '|' + extTally[key] },
          parts[0] + ' — ' + parts[1] + ' ' + extTally[key] + '회'));
      });
      else extNode.appendChild(el('div', { 'class': 'ax-extline', 'data-ext': '' }, '호출 없음 (0회)'));
      if (never.length) {
        extNode.appendChild(el('div', { 'class': 'ax-ext-head ax-note' }, '다른 모드·시나리오에서만'));
        never.forEach(function (key) {
          var parts = key.split('|');
          extNode.appendChild(el('div', { 'class': 'ax-extline ax-note', 'data-ext-never': key },
            parts[0] + ' — ' + parts[1]));
        });
      }
      row(dl, '관련 외부 서비스', extNode);
      row(dl, '관련 Building Block', frag(Object.keys(blocks).map(function (x) { return chip(IX.block[x].label, 'block', x); })));
      var acts = el('span');
      var eb = el('button', { type: 'button', 'class': 'ax-chip ax-act', id: primary ? 'ax-group-expand' : null,
        'aria-pressed': String(!!S.expanded[id]) }, S.expanded[id] ? '세부 함수 접기' : '세부 함수 펼치기');
      eb.addEventListener('click', function () { toggleExpand(id); });
      acts.appendChild(eb);
      var db = el('button', { type: 'button', 'class': 'ax-chip ax-act', id: primary ? 'ax-group-detail' : null }, 'Level 3 상세 보기');
      db.addEventListener('click', function () { setLevel(AB.DETAIL, { sel: { type: 'occ', id: g.representative_occurrence_id || mem[0] } }); });
      acts.appendChild(db);
      row(dl, '강조 범위', scopeControl(primary));
      row(dl, '세부 보기', acts);
      var srcs = el('span');
      mem.forEach(function (m) {
        var sy = IX.sym[IX.occ[m].symbol_id];
        if (sy.source.status === 'PUBLIC_VERIFIED' && safeUrl(sy.source.url)) {
          srcs.appendChild(el('a', { href: sy.source.url, target: '_blank', rel: 'noopener noreferrer', 'class': 'ax-srcchip' }, sy.name));
        }
      });
      if (!srcs.childNodes.length) srcs.textContent = '공개 소스 링크가 있는 내부 함수가 없습니다.';
      row(dl, '내부 함수 공개 소스', srcs);
      row(dl, 'Chapter', D.release.chapter_id.replace('ch', 'Chapter '));
      var gsd = mem.map(function (m) { return stepDetail(m); }).filter(function (x) { return x; });
      if (gsd.length) {
        b.appendChild(dl);
        b.appendChild(el('h3', null, '이 시나리오에서의 단계 결과 (내부 함수 ' + gsd.length + '개)'));
        gsd.forEach(function (sd, i) {
          var hd = el('div', { 'class': 'ax-step-head' });
          hd.appendChild(chip(IX.occ[sd.occurrence_id].label, 'occ', sd.occurrence_id)); hd.appendChild(document.createTextNode(' ')); hd.appendChild(verdictSpan(sd));
          b.appendChild(hd); b.appendChild(stepBlock(sd, primary && i === 0));
        });
        return { title: title, body: b };
      }
    } else if (type === 'edge') {
      var did = v.edge[id] ? id : v.edgeOf[id], d = did ? v.edge[did] : null;
      if (!d) {
        b.appendChild(el('p', { 'class': 'ax-warn-note' }, '이 연결선은 현재 상세도·표시 조건에서 그려지지 않습니다. Level 3 상세에서 확인하세요.'));
        if (IX.edge[id]) { var gd = el('p'); gd.appendChild(gotoDetailButton(IX.edge[id].from, primary)); b.appendChild(gd); }
        return { title: '연결선', body: b };
      }
      title = EDGE_KO[d.kind] + ': ' + edgeLabelFor(d, act);
      row(dl, '종류', EDGE_KO[d.kind] + ' (' + d.kind + ') · ' + (d.direction === 'CALL' ? '호출 방향' : '반환·응답 방향'));
      row(dl, '출발', nodeChip(d.from));
      row(dl, '도착', nodeChip(d.to));
      row(dl, '전달 데이터', d.data || d.label);
      row(dl, '실행 조건', d.condition);
      var n3 = edgeActiveStep(d, act), stNums = stepNumbersOf(d.id);
      row(dl, '현재 시나리오', n3
        ? '단계 ' + stNums.join(', ') + ' / ' + S.stepList.length + (S.level !== AB.DETAIL ? ' · 원본 ' + d.sources.filter(function (x) { return act.edge[x]; }).length + '개 연결선 (전체 ' + act.sc.edge_ids.length + '단계)' : '')
        : '이 시나리오에서 사용 안 됨');
      if (d.abbreviated || d.sources.length > 1) {
        var ab = el('div', { id: primary ? 'ax-edge-origin' : null });
        ab.appendChild(el('div', { 'class': 'ax-warn-note' }, d.sources.length > 1
          ? '축약 연결선입니다. 원본 연결선 ' + d.sources.length + '개를 묶어 표시하며 새로운 호출 관계를 만들지 않습니다.'
          : '축약 연결선입니다. 실제 출발·도착은 그룹 내부의 함수이며, 중간 함수를 건너뛴 직접 호출이 아닙니다.'));
        var ul = el('ul', { 'class': 'ax-panel-list' });
        d.sources.forEach(function (sid) {
          var se = IX.edge[sid], li = el('li');
          li.appendChild(document.createTextNode(IX.occ[se.from].label + ' → ' + IX.occ[se.to].label + ' · ' + EDGE_KO[se.kind] + (se.label ? ' · ' + se.label : '') + ' '));
          li.appendChild(el('span', { 'class': 'ax-status ' + (act.edge[sid] ? 'ok' : '') },
            act.edge[sid] ? '이 시나리오에서 실행' : '미실행'));
          li.appendChild(document.createTextNode(' '));
          li.appendChild(chip('원본 보기', 'edge', sid, 'ax-origin-link'));
          ul.appendChild(li);
        });
        ab.appendChild(ul);
        row(dl, '원본 경로', ab);
        row(dl, '원본 연결선 ID', d.sources.join(', '));
      }
      var scs = IX.scen.filter(function (x) { return d.sources.some(function (sid) { return x.edge_ids.indexOf(sid) >= 0; }); }).map(function (x) { return x.modes.join('/') + ' · ' + x.label; });
      row(dl, '사용 시나리오', scs.join(' / '));
      var bl = {};
      d.sources.forEach(function (sid) { [IX.edge[sid].from, IX.edge[sid].to].forEach(function (x) { IX.sym[IX.occ[x].symbol_id].block_ids.forEach(function (q) { bl[q] = 1; }); }); });
      row(dl, 'Building Block', frag(Object.keys(bl).map(function (q) { return chip(IX.block[q].label, 'block', q); })));
      row(dl, '근거 소스 (출발 함수)', sourceNode(IX.sym[IX.occ[IX.edge[d.sources[0]].from].symbol_id], primary ? 'ax-src-link' : null));
    } else if (type === 'block' && IX.block[id]) {
      var k = IX.block[id], syms = IX.blockSyms[id] || [];
      title = k.label + ' — ' + k.sublabel;
      row(dl, '계층', k.tier);
      row(dl, '학습 상태', LEARN_KO[k.learning_state] + ' (강의안 색상)');
      row(dl, '구현 상태', IMPL_KO[k.implementation_state] + ' — ' + k.implementation_note);
      row(dl, '실행 상태', EXEC_KO[blockExecState(id, act)] + ' (현재 경로·모드·시나리오 기준)');
      var here = (IX.pipeOcc[S.pipeline] || []).filter(function (o2) { return syms.indexOf(o2.symbol_id) >= 0; });
      row(dl, '연결 함수 (현재 경로)', frag(here.map(function (o2) { return chip(o2.label, 'occ', o2.occurrence_id); })));
      var gs = {};
      here.forEach(function (o2) { var nn = v.nodeOf[o2.occurrence_id]; if (nn !== undefined && v.node[nn].members.length > 1) gs[nn] = 1; });
      if (Object.keys(gs).length) row(dl, '현재 상세도의 그룹', frag(Object.keys(gs).map(function (x) { return chip(nodeLabel(x), 'group', x); })));
      if (!here.length) row(dl, '안내', syms.length ? '현재 경로에는 연결된 함수가 없습니다. 다른 경로(탭)에서 확인하세요.' : 'Chapter ' + D.release.chapter_id.replace('ch', '') + ' 완료 코드에 이 블록에 해당하는 함수가 없습니다.');
      row(dl, 'Chapter', D.release.chapter_id.replace('ch', 'Chapter '));
    } else {
      b.appendChild(el('p', null, '선택한 요소를 찾을 수 없습니다.'));
      return { title: '상세 정보', body: b };
    }
    b.appendChild(dl);
    return { title: title, body: b };
  }
  /** no selection: the learning summary for the current pipeline and mode (STEP 04.2). */
  function detailIntro() {
    var b = el('div', { id: 'ax-detail-intro' }), p = pipeline(S.pipeline), sc = currentScenario();
    var meta = AB.levelMeta(D.abs, S.level);
    b.appendChild(el('h3', null, p.label + ' · ' + S.mode + ' — ' + meta.label));
    b.appendChild(el('p', null, meta.description));
    b.appendChild(el('p', null, p.description));
    if (sc) b.appendChild(el('p', null, '현재 시나리오: ' + sc.label + ' — ' + sc.description));
    if (sc && sc.lesson_ref && sc.lesson_ref.length) b.appendChild(el('p', null, '관련 강의: ' + sc.lesson_ref.join(' · ')));
    if (sc && sc.reproduce) { var rp = el('p', null, '재현 명령: '); rp.appendChild(el('code', { 'class': 'ax-code' }, sc.reproduce)); b.appendChild(rp); }
    if (sc && sc.step_details && sc.step_details.length) {
      b.appendChild(el('h3', null, '이 시나리오의 단계 결과 (' + sc.step_details.length + '단계 · 사전 계산된 합성 값)'));
      var ol = el('ol', { 'class': 'ax-panel-list ax-steplist', id: 'ax-step-summary' });
      sc.step_details.forEach(function (sd) {
        var li = el('li', { 'data-occ': sd.occurrence_id });
        li.appendChild(chip(IX.occ[sd.occurrence_id].label, 'occ', sd.occurrence_id)); li.appendChild(document.createTextNode(' '));
        li.appendChild(verdictSpan(sd)); li.appendChild(el('div', { 'class': 'ax-note' }, sd.output));
        ol.appendChild(li);
      });
      b.appendChild(ol);
    }
    var ul = el('ul', { 'class': 'ax-panel-list' });
    stageList().forEach(function (s) { ul.appendChild(el('li', null, s.label + ' — ' + s.description)); });
    if (ul.childNodes.length) { b.appendChild(el('h3', null, '이 경로의 학습 단계')); b.appendChild(ul); }
    b.appendChild(el('p', { 'class': 'ax-note' }, '왼쪽의 함수·그룹·연결선이나 오른쪽 Building Block을 선택하면 여기에 상세 정보가 표시됩니다.'));
    return b;
  }
  /** is the current selection actually drawn, or filtered out by the visibility option? */
  function selIsDrawn() {
    if (!S.sel || !ui.left.svg) return true;
    if (S.sel.type === 'block') return true;
    var sel = S.sel.type === 'edge' ? selEdge() : selNode();
    if (!sel) return false;
    var attr = S.sel.type === 'edge' ? 'data-edge-id' : 'data-node-id';
    return !!ui.left.svg.querySelector('[' + attr + '="' + cssEsc(sel) + '"]');
  }
  /** does the current level model this element at all, or is it only the visibility filter hiding it? */
  function selExistsAtLevel() {
    var v = V(), sel = S.sel;
    if (!sel) return true;
    if (sel.type === 'block') return true;
    if (sel.type === 'edge') return !!selEdge();
    return !!selNode();
  }
  function notDrawnNote() {
    var box = el('div', { 'class': 'ax-warn-note', id: 'ax-not-drawn' }), b;
    if (!selExistsAtLevel()) {
      box.setAttribute('data-reason', 'level');
      box.appendChild(document.createTextNode(S.sel.type === 'edge'
        ? '이 연결선은 그룹 내부 호출이어서 ' + AB.levelMeta(D.abs, S.level).label + '에서는 그려지지 않습니다. '
        : '이 요소는 ' + AB.levelMeta(D.abs, S.level).label + '에서 그려지지 않습니다. '));
      b = el('button', { type: 'button', 'class': 'ax-chip ax-act', id: 'ax-show-detail' }, 'Level 3 상세에서 보기');
      b.addEventListener('click', function () { setLevel(AB.DETAIL, { sel: S.sel }); });
    } else {
      box.setAttribute('data-reason', 'visibility');
      box.appendChild(document.createTextNode('이 요소는 현재 시나리오에서 실행되지 않아 [실행 경로만] 표시에서 숨겨져 있습니다. '));
      b = el('button', { type: 'button', 'class': 'ax-chip ax-act', id: 'ax-show-all' }, '전체 경로로 보기');
      b.addEventListener('click', function () { S.visibilityUser = true; setVisibility('all'); });
    }
    box.appendChild(b);
    return box;
  }
  function renderDetail() {
    if (!ui.detailBody) return;
    ui.detailBody.textContent = '';
    if (!S.sel) { $('ax-detail-title').textContent = '상세 정보 — 현재 경로 안내'; $('ax-detail-title').title = ''; ui.detailBody.appendChild(detailIntro()); return; }
    var r = detailFor(S.sel.type, S.sel.id, true);
    if (!selIsDrawn()) r.body.insertBefore(notDrawnNote(), r.body.firstChild);
    $('ax-detail-title').textContent = fit('상세 정보 — ' + r.title, 13.5, 420);
    $('ax-detail-title').title = r.title;
    ui.detailBody.appendChild(r.body);
  }
  function setDetailCollapsed(on) {
    S.detailCollapsed = !!on;
    document.body.classList.toggle('ax-detail-collapsed', S.detailCollapsed);
    var b = $('ax-detail-collapse');
    b.setAttribute('aria-pressed', String(S.detailCollapsed)); b.textContent = S.detailCollapsed ? '펼치기' : '접기';
  }

  /* ---------- popup ---------- */
  function openPopup(type, id, anchor) {
    var r = detailFor(type, id, false);
    ui.popBody.textContent = ''; ui.popTitle.textContent = r.title; ui.popBody.appendChild(r.body);
    ui.pop.hidden = false; ui.popAnchor = anchor;
    placePopup(anchor);
    $('ax-pop-close').focus({ preventScroll: true });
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
      if (D.abs) {
        row(dl, '현재 경로 상세도', levelsAvail().map(function (lv) {
          var v2 = buildView(S.pipeline, lv);
          return AB.levelMeta(D.abs, lv).short + ' 노드 ' + v2.nodes.length + '·연결선 ' + v2.edges.length;
        }).join(' / '));
        row(dl, '추상화 데이터', 'public_abstraction.json v' + D.abs.schema_version + ' — 원본 실행 흐름을 바꾸지 않고 그룹 정의만 추가');
      }
      b.appendChild(dl);
    });
  }
  function showStandalone() {
    ui.lastFocus = $('ax-standalone');
    panel('Standalone (독립 HTML) 안내', function (b) {
      var ul = el('ul', { 'class': 'ax-panel-list' });
      ['standalone.html은 HTML·CSS·JS·데이터·SVG를 한 파일에 담은 독립 버전입니다. 인터넷 없이 더블클릭(file://)으로 열립니다.',
        '웹 버전과 같은 데이터·같은 화면 코드를 사용하므로 Level 1·2·3, 그룹 펼치기, 상세 정보 패널, Deep Link가 동일하게 동작합니다.',
        '독립 HTML에는 현재 Chapter만 들어 있습니다. 다른 Chapter는 웹 버전에서 여세요.',
        '두 버전 모두 모델·Embedding·DB·LangSmith에 어떤 요청도 보내지 않습니다. 소스 링크를 누를 때만 GitHub가 새 탭에서 열립니다.'].forEach(function (t) { ul.appendChild(el('li', null, t)); });
      b.appendChild(ul);
      b.appendChild(el('p', { 'class': 'ax-note' }, D.boot.standalone ? '지금 보고 있는 화면이 독립 HTML 버전입니다.' : '지금 보고 있는 화면은 웹 버전입니다.'));
    });
  }
  function showHelp() {
    ui.lastFocus = $('ax-help');
    panel('사용 방법', function (b) {
      var ul = el('ul', { 'class': 'ax-panel-list' });
      ['학습 상세도: Level 1 요약(핵심 묶음) → Level 2 기본(주요 함수) → Level 3 상세(원본 전체). 전체 구조를 먼저 보고 점점 자세히 봅니다.',
        '그룹 상자의 + 버튼(키보드 +, 더블클릭)으로 내부 함수 목록을 펼치고, 각 함수를 눌러 상세 정보와 공개 소스를 볼 수 있습니다.',
        '왼쪽: 실제 완료 코드의 실행 흐름 (' + D.flow.lanes.map(function (a) { return a.label; }).join(' · ') + '). 상자·연결선을 클릭하면 오른쪽 아래에 상세 정보가 열립니다.',
        '⇢ 표시가 붙은 연결선은 그룹 내부를 거치는 축약 연결선입니다. 클릭하면 원본 연결선 목록을 볼 수 있습니다.',
        '오른쪽 위: 강의안 Building Block (클릭하면 관련 함수가 왼쪽에서 강조). 오른쪽 아래: 상세 정보 (팝업으로 보기 · 접기 · 선택 해제).',
        '표시: [실행 경로만]은 현재 시나리오에서 실행되는 것만, [전체 경로]는 미실행 함수도 회색·점선으로 보여 줍니다.',
        '단계별 시연: ▶|(다음), ◀(이전), ▶ 재생 / 정지, ⏮(처음), 속도 0.5·1·2배. 사전 검증된 경로의 재생이며 실제 호출이 아닙니다.',
        '확대: 각 패널의 − / + 또는 Ctrl+마우스 휠, 이동: 빈 곳 드래그 또는 Mini Map, 화면 맞춤, 집중, 분할선 드래그 또는 ←/→·↑/↓ 키.',
        '키보드: Tab 이동, Enter/Space 선택, +/− 그룹 펼치기·접기, Esc 팝업 닫기. 주소의 #… 부분을 복사하면 같은 화면(상세도 포함)을 다시 열 수 있습니다.'].forEach(function (t) { ul.appendChild(el('li', null, t)); });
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

  /* ---------- step demo ---------- */
  function stepIndexOfDisplayEdge(did) {
    for (var i = 0; i < S.stepList.length; i++) if (S.stepList[i].edge_id === did) return i;
    return -1;
  }
  /** 1-based numbers of every step this display edge stands for (a group can be reached twice). */
  function stepNumbersOf(did) {
    var out = [];
    for (var i = 0; i < S.stepList.length; i++) if (S.stepList[i].edge_id === did) out.push(i + 1);
    return out;
  }
  function updateStepLabel() {
    var n = S.stepList.length, sc = currentScenario(), src = sc ? sc.edge_ids.length : 0;
    if (S.step >= 0 && S.stepList[S.step]) {
      var st = S.stepList[S.step];
      ui.stepLabel.textContent = '단계 ' + (S.step + 1) + ' / ' + n + (S.level !== AB.DETAIL ? ' (원본 ' + (st.first + 1) + (st.last > st.first ? '–' + (st.last + 1) : '') + '/' + src + ')' : '');
    } else ui.stepLabel.textContent = '전체 경로 (' + n + '단계)';
    ui.stepLabel.title = S.level !== AB.DETAIL ? '현재 상세도의 표시 단계 · 괄호 안은 대응하는 원본 실행 단계' : '원본 실행 단계';
    $('ax-play').textContent = S.playing ? '⏸ 정지' : '▶ 재생';
    $('ax-play').setAttribute('aria-pressed', String(!!S.playing));
  }
  function setStep(i, noHash) {
    if (!S.stepList.length) { S.step = -1; S.srcStep = -1; updateStepLabel(); if (!noHash) writeHash(false); return; }
    S.step = Math.min(i, S.stepList.length - 1);
    S.srcStep = S.step >= 0 ? S.stepList[S.step].first : -1;
    S.sel = null; closePopup(false);
    var r = applyHighlight(); renderStrip(currentScenario()); updateStepLabel(); renderDetail();
    if (S.step >= 0) {
      var st = S.stepList[S.step], d = V().edge[st.edge_id];
      var g = ui.left.svg.querySelector('[data-edge-id="' + cssEsc(st.edge_id) + '"]');
      if (g) scrollIntoPane('left', g);
      var bk = Object.keys(r.block)[0]; if (bk) scrollIntoPane('right', ui.right.svg.querySelector('[data-block-id="' + cssEsc(bk) + '"]'));
      if (d) announce('단계 ' + (S.step + 1) + ' / ' + S.stepList.length + ': ' + nodeLabel(d.from) + ' → ' + nodeLabel(d.to) + ' · ' + d.label);
    }
    if (!noHash) writeHash(false);
  }
  /** jump to the display step that covers an original execution index (deep links use that index). */
  function setStepBySource(srcIndex, noHash) {
    var i = AB.stepOfSource(S.stepList, srcIndex);
    if (i < 0) { setStep(-1, noHash); return; }
    setStep(i, true);
    S.srcStep = srcIndex;                       // keep the exact original position the link asked for
    updateStepLabel();
    if (!noHash) writeHash(false);
  }
  function nextStep() { if (S.step >= S.stepList.length - 1) return false; setStep(S.step + 1); return true; }
  function togglePlay() { if (S.playing) stopPlay(); else { S.playing = true; if (!nextStep()) { setStep(0); } updateStepLabel(); S.timer = setInterval(function () { if (!nextStep()) stopPlay(); }, S.playMs || 1300); } }
  function stopPlay() { if (S.timer) clearInterval(S.timer); S.timer = null; S.playing = false; updateStepLabel(); }

  /* ---------- controls ---------- */
  function setPipeline(p) {
    if (p === S.pipeline) return;
    stopPlay(); S.pipeline = p; var modes = modesOf(p); if (modes.indexOf(S.mode) < 0) S.mode = modes.indexOf(D.flow.default_mode) >= 0 ? D.flow.default_mode : modes[0];
    var key = currentScenario() ? currentScenario().scenario_key : null; pickScenario(key);
    S.sel = null; S.step = -1; S.srcStep = -1; S.expanded = {}; closePopup(false);
    rebuildView(); renderFlow(); applyState(); updateStepLabel(); ui.left.vp.scrollTop = 0; autoFit(); writeHash(true);
  }
  function setLevel(lv, opt) {
    opt = opt || {};
    if (levelsAvail().indexOf(lv) < 0) return;
    if (lv === S.level && !opt.sel) return;
    var wasPlaying = S.playing, srcStep = S.srcStep;
    stopPlay();
    S.level = lv;
    S.visibility = opt.visibility || (S.visibilityUser ? S.visibility : defaultVisibility(lv));
    S.expanded = {};
    if (opt.sel) S.sel = opt.sel;
    rebuildView();
    /* keep the original execution position across levels (STEP 07) */
    if (srcStep >= 0) { S.step = AB.stepOfSource(S.stepList, srcStep); S.srcStep = S.step >= 0 ? srcStep : -1; }
    else { S.step = -1; S.srcStep = -1; }
    closePopup(false);
    syncMinimapDefault();
    renderFlow(); applyState(); updateStepLabel(); autoFit();
    if (S.sel) { var r = applyHighlight(); renderDetail(); scrollToHighlights(r, S.sel.type); }
    if (wasPlaying && S.step >= 0) togglePlay();
    announce(AB.levelMeta(D.abs, lv).label + ' — 표시 노드 ' + visibleNodes(activeSets()).length + '개');
    writeHash(true);
  }
  function setVisibility(vis) {
    if (vis === S.visibility) return;
    S.visibility = vis; stopPlay();
    renderFlow(); applyState(); updateStepLabel(); writeHash(true);
    if (S.sel) { var r = applyHighlight(); scrollToHighlights(r, S.sel.type); }
  }
  function setMode(m) {
    if (m === S.mode || modesOf(S.pipeline).indexOf(m) < 0) return;
    stopPlay(); var key = currentScenario() ? currentScenario().scenario_key : null; S.mode = m; pickScenario(key); S.step = -1; S.srcStep = -1;
    rebuildView(); renderFlow(); applyState(); updateStepLabel(); writeHash(true);
  }
  function setScenario(id) {
    stopPlay(); S.scenario = id; S.step = -1; S.srcStep = -1;
    rebuildView(); renderFlow(); applyState(); updateStepLabel(); writeHash(true);
  }
  function renderAll(keepScroll) {
    rebuildView(); syncMinimapDefault(); renderFlow(); if (!ui.right.svg) renderBlocks(); applyState(); updateStepLabel();
    if (!keepScroll) autoFit();
  }
  /** Level 1 is meant to fit on one screen; deeper levels fit the width and scroll vertically. */
  function autoFit() {
    if (S.level === levelsAvail()[0]) fitPane('left'); else fitWidth('left');
    fitPane('right');
    updateMinimapView();
  }
  function resetView() {
    document.body.classList.remove('ax-focus-left', 'ax-focus-right');
    ['left', 'right'].forEach(function (s) { var b = $('ax-' + s + '-focus'); b.setAttribute('aria-pressed', 'false'); b.textContent = '집중'; });
    setDetailCollapsed(false); setSplit(55); setVSplit(58);
    S.minimapUser = false; S.visibilityUser = false; syncMinimapDefault(); renderMinimap(); autoFit();
    announce('화면 배치를 처음 상태로 되돌렸습니다.');
  }

  /* zoom / pan / fit */
  /** Keep the edges readable at any zoom: the strokes are non-scaling, so they only need a gentle
   *  damping factor, while the arrowheads are sized in user units and must be divided by the scale.
   *  Clamped at both ends so a line neither disappears when zoomed out nor swamps the nodes. */
  function edgeWeight(scale) { return Math.max(0.86, Math.min(1.12, 0.68 + 0.4 * scale)); }
  function applyEdgeScale(svg, scale) {
    var w = edgeWeight(scale);
    svg.style.setProperty('--ax-ew', String(Math.round(w * 1000) / 1000));
    /* below half scale the boxes are only a few pixels tall, so shrink the heads with them */
    var shrink = Math.min(1, Math.max(0.55, scale / 0.5));
    var small = Math.max(ARROW_MIN_PX, ARROW_PX * w * shrink) / scale;
    var large = Math.max(ARROW_MIN_PX + 2, ARROW_LG_PX * w * shrink) / scale;
    svg.querySelectorAll('marker.ax-marker').forEach(function (m) {
      var px = /-lg$/.test(m.id) ? large : small;
      m.setAttribute('markerWidth', px); m.setAttribute('markerHeight', px);
    });
  }
  function applyScale(side) {
    var z = ui[side], svg = z.svg; if (!svg) return;
    svg.setAttribute('width', Math.floor(svg.dataset.baseW * z.scale)); svg.setAttribute('height', Math.floor(svg.dataset.baseH * z.scale));
    z.label.textContent = Math.round(z.scale * 100) + '%';
    if (side === 'left') { applyEdgeScale(svg, z.scale); updateMinimapView(); }
  }
  function zoom(side, f, cx, cy) {
    var z = ui[side], vp = z.vp, old = z.scale, ns = Math.max(ZMIN, Math.min(ZMAX, old * f));
    cx = cx === undefined ? vp.clientWidth / 2 : cx; cy = cy === undefined ? vp.clientHeight / 2 : cy;
    var px = (vp.scrollLeft + cx) / old, py = (vp.scrollTop + cy) / old;
    z.scale = ns; applyScale(side); vp.scrollLeft = px * ns - cx; vp.scrollTop = py * ns - cy;
  }
  function fitPane(side) { var z = ui[side]; if (!z.svg) return; var vp = z.vp; z.scale = 0.1; applyScale(side); /* measure without scrollbars */ z.scale = Math.max(ZMIN, Math.min(ZMAX, (vp.clientWidth - 4) / z.svg.dataset.baseW, (vp.clientHeight - 4) / z.svg.dataset.baseH)); applyScale(side); vp.scrollLeft = 0; vp.scrollTop = 0; }
  function fitWidth(side) { var z = ui[side]; if (!z.svg) return; z.scale = Math.max(0.45, Math.min(1.25, (z.vp.clientWidth - 4) / z.svg.dataset.baseW)); applyScale(side); z.vp.scrollLeft = 0; }
  function setupPan(side) {
    var vp = ui[side].vp, on = false, sx, sy, sl, st, moved;
    vp.addEventListener('pointerdown', function (ev) { if (ev.button !== 0) return; on = true; moved = false; sx = ev.clientX; sy = ev.clientY; sl = vp.scrollLeft; st = vp.scrollTop; });
    vp.addEventListener('pointermove', function (ev) { if (!on) return; var dx = ev.clientX - sx, dy = ev.clientY - sy; if (!moved && Math.abs(dx) + Math.abs(dy) < 5) return;
      if (!moved) { moved = true; vp.classList.add('ax-panning'); try { vp.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ } } vp.scrollLeft = sl - dx; vp.scrollTop = st - dy; });
    function end() { if (moved) ui.dragged = true; setTimeout(function () { ui.dragged = false; }, 0); on = false; vp.classList.remove('ax-panning'); }
    vp.addEventListener('pointerup', end); vp.addEventListener('pointercancel', end);
    vp.addEventListener('scroll', function () { if (side === 'left') updateMinimapView(); });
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
  function setVSplit(pct) { pct = Math.max(20, Math.min(80, pct)); document.documentElement.style.setProperty('--ax-vsplit', pct + '%'); ui.vsplitter.setAttribute('aria-valuenow', String(Math.round(pct))); S.vsplit = pct; }
  function setupVSplitter() {
    var sp = ui.vsplitter, on = false;
    sp.addEventListener('pointerdown', function (ev) { on = true; sp.setPointerCapture(ev.pointerId); ev.preventDefault(); });
    sp.addEventListener('pointermove', function (ev) { if (!on) return; var m = $('ax-right-col').getBoundingClientRect(); setVSplit((ev.clientY - m.top) / m.height * 100); });
    sp.addEventListener('pointerup', function () { on = false; });
    sp.addEventListener('keydown', function (ev) {
      var k = ev.key, v = S.vsplit || 58;
      if (k === 'ArrowUp') setVSplit(v - 3); else if (k === 'ArrowDown') setVSplit(v + 3); else if (k === 'Home') setVSplit(20); else if (k === 'End') setVSplit(80); else return;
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
    if (D.abs && !(D.abs.schema_version && D.abs.schema_version.split('.')[0] === '1')) D.abs = null;   // unknown major: detail level only
    S = { pipeline: 'query', mode: D.flow.default_mode, scenario: null, sel: null, step: -1, srcStep: -1, playing: false,
      split: 55, vsplit: 58, level: AB.DETAIL, visibility: 'all', expanded: {}, minimap: false, detailCollapsed: false,
      view: null, stepList: [], playMs: 1300, minimapUser: false, visibilityUser: false, edgeLabels: true, scope: 'direct' };
    S.level = defaultLevel(); S.visibility = defaultVisibility(S.level);
    ui = {};
    var root = $('ax-root'); buildShell(root);
    renderBlocks();
    setSplit(55); setVSplit(58);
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
    window.addEventListener('resize', function () { if (!ui.pop.hidden) placePopup(ui.popAnchor); updateMinimapView(); });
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
    var names = ['public_release.json', 'public_function_map.json', 'public_execution_flow.json', 'public_building_blocks.json',
      'public_change_summary.json'];
    // public_abstraction.json is optional: a chapter without it simply has the detail level only.
    // A 404 is an opt-out; anything else is a problem the reader should be told about.
    var absNote = null;
    var optional = loadText(base + 'public_abstraction.json').catch(function (err) {
      absNote = / 404$/.test(err.message) ? null : '학습 상세도 데이터를 불러오지 못했습니다. Level 3 상세만 표시합니다.';
      return null;
    });
    return Promise.all([loadText(root + 'chapters.json')].concat(names.map(function (n) { return loadText(base + n); }))
      .concat([optional, loadText(base + 'figures/building_blocks.svg')]))
      .then(function (t) {
        var abs = null;
        if (t[6]) {
          try { abs = JSON.parse(t[6]); }
          catch (e) { absNote = '학습 상세도 데이터 형식이 올바르지 않습니다. Level 3 상세만 표시합니다.'; }
        }
        return { chapters: JSON.parse(t[0]), release: JSON.parse(t[1]), fm: JSON.parse(t[2]), flow: JSON.parse(t[3]), blocks: JSON.parse(t[4]),
          change: JSON.parse(t[5]), abs: abs, absNote: absNote, svgText: t[7], boot: { standalone: false, chapterBase: root } };
      });
  }
  function fail(err) {
    var r = $('ax-root'); r.textContent = '';
    r.appendChild(el('p', { role: 'alert', style: null }, 'Explorer 데이터를 불러오지 못했습니다. 이 파일을 직접 열었다면 standalone.html을 사용하세요. (' + (err && err.message) + ')'));
  }
  window.AX = { boot: boot, computeDiff: computeDiff, state: function () { return S; }, data: function () { return D; },
    view: function () { return S.view; }, buildView: buildView, levels: levelsAvail, setLevel: setLevel,
    steps: function () { return S.stepList; }, setPlaySpeed: function (ms) { S.playMs = ms; }, ready: false };
  document.addEventListener('DOMContentLoaded', function () {
    var emb = document.getElementById('ax-data');
    try {
      if (emb) { var b = JSON.parse(emb.textContent); b.boot = { standalone: true, chapterBase: '' }; boot(b); }
      else loadWeb().then(boot).catch(fail);
    } catch (e) { fail(e); }
  });
})();
