/* Advanced RAG Architecture Explorer — abstraction layer (UI v1.1, plan STEP 02).
 *
 * Turns the one verified execution flow into the Level 1 / Level 2 / Level 3 display models.
 * Level 3 is the original data, untouched. Levels 1 and 2 are derived from group definitions whose
 * member sets partition the pipeline exactly, so:
 *   - every displayed node is a real occurrence or a declared group of real occurrences;
 *   - a displayed edge exists only when at least one real edge crosses that group boundary, and it
 *     keeps the ids of the real edges it stands for (source_edge_ids);
 *   - a hidden occurrence is always inside a group that is itself drawn, so an A -> B -> C chain can
 *     never collapse into a direct "A calls C" claim.
 *
 * Chapter-agnostic: no function, pipeline or block name of any chapter appears here. A chapter opts
 * in by publishing public_abstraction.json; without it the engine stays at the detail level only.
 */
(function () {
  'use strict';
  var DETAIL = 3;
  var GPFX = 'g:';   // synthetic display-edge id prefix; real ids never start with it (validated)

  function byId(list, key) { var m = {}; (list || []).forEach(function (x) { m[x[key]] = x; }); return m; }

  /** Levels this chapter offers, always ending at the detail level. */
  function levels(abs) {
    if (!abs) return [DETAIL];
    var out = [];
    (abs.pipelines || []).forEach(function (p) {
      (p.levels || []).forEach(function (l) { if (out.indexOf(l.level) < 0) out.push(l.level); });
    });
    out.sort(function (a, b) { return a - b; });
    if (out.indexOf(DETAIL) < 0) out.push(DETAIL);
    return out;
  }
  function levelMeta(abs, level) {
    var m = ((abs && abs.level_labels) || []).filter(function (x) { return x.level === level; })[0];
    return m || { level: level, label: 'Level ' + level, short: 'L' + level, description: '', default_visibility: level === DETAIL ? 'all' : 'active' };
  }
  function pipeAbs(abs, pipeline) {
    if (!abs) return null;
    return (abs.pipelines || []).filter(function (p) { return p.pipeline_id === pipeline; })[0] || null;
  }
  function groupsAt(abs, pipeline, level) {
    var p = pipeAbs(abs, pipeline);
    if (!p) return null;
    var l = (p.levels || []).filter(function (x) { return x.level === level; })[0];
    return l ? l.groups : null;
  }
  /** occurrence -> level-1 stage id (stages are shared by every level). */
  function stageMap(abs, pipeline) {
    var p = pipeAbs(abs, pipeline);
    var lowest = p && p.levels.length ? Math.min.apply(null, p.levels.map(function (l) { return l.level; })) : 1;
    var out = {}, gs = groupsAt(abs, pipeline, lowest);
    (gs || []).forEach(function (g) { g.member_occurrence_ids.forEach(function (m) { out[m] = g.stage_id; }); });
    return out;
  }

  function mkNodeFromOcc(o, stage) {
    return { id: o.occurrence_id, group_id: null, occurrence_id: o.occurrence_id, rep: o.occurrence_id,
      members: [o.occurrence_id], lane: o.lane, depth: o.depth, order: o.order, label: o.label, sublabel: null,
      concept: false, stage_id: stage || null, def: null, internal: [] };
  }
  function mkNodeFromGroup(g, occById) {
    var ms = g.member_occurrence_ids, depth = null, order = null;
    ms.forEach(function (m) {
      var o = occById[m];
      if (depth === null || o.depth < depth) depth = o.depth;
      if (order === null || o.order < order) order = o.order;
    });
    return { id: g.group_id, group_id: g.group_id, occurrence_id: ms.length === 1 ? ms[0] : null,
      rep: g.representative_occurrence_id || null, members: ms.slice(), lane: g.lane, depth: depth || 0, order: order,
      label: g.label, sublabel: g.sublabel, concept: !g.representative_occurrence_id, stage_id: g.stage_id,
      def: g, internal: [] };
  }

  function sameLabel(list) {
    for (var i = 1; i < list.length; i++) if (list[i] !== list[0]) return false;
    return true;
  }
  function aggregateLabel(srcEdges) {
    var labels = srcEdges.map(function (e) { return e.label || ''; });
    if (srcEdges.length === 1) return labels[0];
    if (sameLabel(labels)) return labels[0] + ' ×' + srcEdges.length;
    return labels[0] + ' 외 ' + (srcEdges.length - 1) + '건';
  }

  /**
   * Build the display model for one pipeline at one level.
   * args: {pipeline, level, abs, occById, edgeById, pipeOcc (order-sorted), pipeEdges}
   */
  function build(args) {
    var level = args.level, abs = args.abs, occById = args.occById, edgeById = args.edgeById;
    var pipeOcc = args.pipeOcc || [], pipeEdges = args.pipeEdges || [];
    var stages = stageMap(abs, args.pipeline);
    var pa = pipeAbs(abs, args.pipeline);
    var view = { level: level, pipeline: args.pipeline, nodes: [], edges: [], node: {}, edge: {},
      nodeOf: {}, edgeOf: {}, stages: (pa && pa.stages) || [], stageOf: stages, grouped: false };

    var groups = level === DETAIL ? null : groupsAt(abs, args.pipeline, level);
    if (!groups) {
      pipeOcc.forEach(function (o) {
        var n = mkNodeFromOcc(o, stages[o.occurrence_id]);
        view.nodes.push(n); view.node[n.id] = n; view.nodeOf[o.occurrence_id] = n.id;
      });
      pipeEdges.forEach(function (e) {
        var d = { id: e.edge_id, from: e.from, to: e.to, kind: e.kind, direction: e.direction, label: e.label,
          data: e.data, condition: e.condition, sources: [e.edge_id], from_occ: e.from, to_occ: e.to,
          abbreviated: false, derived: false };
        view.edges.push(d); view.edge[d.id] = d; view.edgeOf[e.edge_id] = d.id;
      });
      return view;
    }

    view.grouped = true;
    groups.forEach(function (g) {
      var n = mkNodeFromGroup(g, occById);
      view.nodes.push(n); view.node[n.id] = n;
      g.member_occurrence_ids.forEach(function (m) { view.nodeOf[m] = n.id; });
    });
    view.nodes.sort(function (a, b) { return a.order - b.order; });

    var acc = {};
    pipeEdges.forEach(function (e) {
      var a = view.nodeOf[e.from], b = view.nodeOf[e.to];
      if (a === undefined || b === undefined) return;          // partition is validated; be safe anyway
      if (a === b) { view.node[a].internal.push(e.edge_id); return; }
      var key = a + '|' + b + '|' + e.kind + '|' + e.direction;
      var d = acc[key];
      if (!d) {
        d = acc[key] = { id: GPFX + view.edges.length + ':' + a + '>' + b + ':' + e.kind, from: a, to: b,
          kind: e.kind, direction: e.direction, sources: [], srcEdges: [], derived: true };
        view.edges.push(d); view.edge[d.id] = d;
      }
      d.sources.push(e.edge_id); d.srcEdges.push(e);
      view.edgeOf[e.edge_id] = d.id;
    });
    view.edges.forEach(function (d) {
      var src = d.srcEdges;
      if (src.length === 1) {                       // one real edge -> keep its real id (deep links stay portable)
        delete view.edge[d.id];
        d.id = src[0].edge_id;
        view.edge[d.id] = d;
        view.edgeOf[src[0].edge_id] = d.id;
      }
      d.label = aggregateLabel(src);
      var payloads = [];
      src.forEach(function (e) { if (e.data && payloads.indexOf(e.data) < 0) payloads.push(e.data); });
      d.data = payloads.join(' / ') || null;
      d.condition = src.map(function (e) { return e.condition; }).filter(Boolean).join(' / ') || null;
      d.from_occ = src[0].from; d.to_occ = src[0].to;
      var fn = view.node[d.from], tn = view.node[d.to];
      var endsAreReps = src.length === 1 && src[0].from === fn.rep && src[0].to === tn.rep;
      d.abbreviated = !endsAreReps;
      d.hidden_from = fn.members.length > 1 ? fn.members.length - 1 : 0;
      d.hidden_to = tn.members.length > 1 ? tn.members.length - 1 : 0;
      delete d.srcEdges;
    });
    return view;
  }

  /**
   * Display steps for the step-by-step demo at this level: the scenario's original edge order,
   * collapsed into consecutive runs that map to the same displayed edge. Each step keeps the
   * original index range it stands for, so switching level keeps the original execution position.
   */
  function steps(view, scenarioEdgeIds) {
    var out = [], prev = null, ids = scenarioEdgeIds || [];
    ids.forEach(function (eid, i) {
      var did = view.edgeOf[eid];
      if (did === undefined) return;             // this call is internal to a group at this level
      if (prev && prev.edge_id === did) { prev.last = i; prev.sources.push(eid); return; }
      prev = { edge_id: did, first: i, last: i, sources: [eid] };
      out.push(prev);
    });
    // Stretch the ranges so together they cover the original order with no gaps: the calls that a group
    // swallowed still happen, and belong to the step during which that group is reached. Without this a
    // position inside a group would map to no step at all when the level changes.
    if (out.length) {
      out[0].first = 0;
      for (var i = 0; i < out.length - 1; i++) out[i].last = out[i + 1].first - 1;
      out[out.length - 1].last = Math.max(out[out.length - 1].last, ids.length - 1);
    }
    return out;
  }
  /** index of the display step covering an original scenario edge index (-1 when none). */
  function stepOfSource(stepList, srcIndex) {
    for (var i = 0; i < stepList.length; i++) if (srcIndex >= stepList[i].first && srcIndex <= stepList[i].last) return i;
    return -1;
  }

  window.AXAbstract = { DETAIL: DETAIL, PREFIX: GPFX, levels: levels, levelMeta: levelMeta, build: build,
    steps: steps, stepOfSource: stepOfSource, groupsAt: groupsAt, pipeAbs: pipeAbs, byId: byId };
})();
