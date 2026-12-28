/* System Admin report (dashboard). Works like a BI Desktop report: dropdown slicers, KPI cards, visuals that filter each other, focus mode
   and "show as table". All data is already grouped by the server; the browser only adds it up. Text is set with textContent, never as HTML. */
(function () {
  "use strict";
  var root = document.getElementById("bi");
  if (!root) return;
  var D = JSON.parse(root.dataset.json), L = JSON.parse(root.dataset.labels), URLS = JSON.parse(root.dataset.urls), NS = "http://www.w3.org/2000/svg";
  var ROLES = ["clinic_admin", "claims_officer", "finance", "system_admin"], STAGES = ["Pending", "Send", "Received", "Reject", "BringToAcc", "Settle", "BringFromFinance", "Paid"];
  var USER = {}, CLINIC = {};
  D.users.forEach(function (u) { USER[u.id] = u; });
  D.clinics.forEach(function (c) { CLINIC[c.id] = c.name; });
  var S, asTable = {}, focused = null, openMenu = null, loaded = new Date();

  // ---------- small helpers
  function el(tag, attrs, kids, ns) {
    var e = ns ? document.createElementNS(NS, tag) : document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k.slice(0, 2) === "on") e.addEventListener(k.slice(2), v); else e.setAttribute(k, v === true ? "" : v);
    });
    [].concat(kids === undefined || kids === null ? [] : kids).forEach(function (c) { if (c !== null && c !== false) e.appendChild(typeof c === "object" ? c : document.createTextNode(c)); });
    return e;
  }
  function svg(tag, attrs, kids) { return el(tag, attrs, kids, true); }
  function icon(d) { return svg("svg", { viewBox: "0 0 16 16", "aria-hidden": "true" }, svg("path", { d: d })); }
  var utc = function (s) { return Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)); };
  var addDays = function (s, n) { return new Date(utc(s) + n * 864e5).toISOString().slice(0, 10); };
  var dayText = function (s) { return s.slice(8, 10) + "-" + s.slice(5, 7); };
  var fullDay = function (s) { return s.slice(8, 10) + "-" + s.slice(5, 7) + "-" + s.slice(0, 4); };
  var fmt = function (n) { return n.toLocaleString("en-US"); };
  var sum = function (rows, i) { return rows.reduce(function (a, r) { return a + r[i]; }, 0); };
  function groupSum(rows, key, i) { var m = {}; rows.forEach(function (r) { var k = key(r); m[k] = (m[k] || 0) + r[i]; }); return m; }
  function fresh() { return { from: addDays(D.today, -29), to: D.today, role: [], clinic: [], stage: [], period: null }; }
  S = fresh();

  // ---------- filters. `skip` leaves out one filter so that a visual still shows its own unselected items (they are dimmed)
  var has = function (list, v) { return !list.length || list.indexOf(String(v)) >= 0; };
  function userOk(u, skip) { return u ? (skip === "role" || has(S.role, u.role)) && (skip === "clinic" || has(S.clinic, u.clinic)) : !S.role.length && !S.clinic.length; }
  function dateOk(d, skip) { return d >= S.from && d <= S.to && (skip === "period" || !S.period || (d >= S.period.from && d <= S.period.to)); }
  function users(skip) { return D.users.filter(function (u) { return userOk(u, skip); }); }
  function events(kind, skip) { return D.events.filter(function (r) { return r[2] === kind && dateOk(r[0], skip) && userOk(USER[r[1]], skip); }); }
  function claims(skip) { return D.claims.filter(function (r) { return dateOk(r[0], skip) && (skip === "clinic" || has(S.clinic, r[1])) && (skip === "stage" || has(S.stage, r[2])); }); }
  function pick(key, value, more) {
    value = String(value);
    var cur = S[key], on = cur.indexOf(value) >= 0;
    S[key] = more ? (on ? cur.filter(function (v) { return v !== value; }) : cur.concat(value)) : (on && cur.length === 1 ? [] : [value]);
    draw();
  }
  var multi = function (e) { return e.ctrlKey || e.metaKey; };
  function keyPress(fn) { return function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(e); } }; }
  function dirty() { var f = fresh(); return S.role.length || S.clinic.length || S.stage.length || S.period || S.from !== f.from || S.to !== f.to; }

  // ---------- tooltip
  var tip = el("div", { class: "bi-tip", role: "presentation" });
  function tipOn(text) {
    return { onmousemove: function (e) { (focused ? dialog : document.body).appendChild(tip); tip.textContent = text; tip.style.display = "block"; tip.style.left = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8) + "px"; tip.style.top = Math.max(8, e.clientY - 38) + "px"; }, onmouseleave: function () { tip.style.display = "none"; } };
  }
  function mix(a, b) { Object.keys(b).forEach(function (k) { a[k] = b[k]; }); return a; }

  // ---------- visual types. Each returns { chart, head, rows, foot }
  function empty() { return el("p", { class: "bi-none" }, L.bi_empty); }
  function buckets() {                                                     // days up to a month, then weeks, then months
    var out = [], n = (utc(S.to) - utc(S.from)) / 864e5 + 1, d = S.from, end;
    while (d <= S.to) {
      if (n <= 31) end = d;
      else if (n <= 184) end = addDays(d, 6);
      else end = addDays(addDays(d.slice(0, 7) + "-01", 32).slice(0, 7) + "-01", -1);
      if (end > S.to) end = S.to;
      out.push({ from: d, to: end, n: 0, text: n <= 31 ? dayText(d) : n <= 184 ? dayText(d) : d.slice(5, 7) + "-" + d.slice(0, 4), full: d === end ? fullDay(d) : fullDay(d) + " – " + fullDay(end) });
      d = addDays(end, 1);
    }
    return out;
  }
  function columns(id, name, rows, wide) {
    var B = buckets();
    rows.forEach(function (r) { for (var i = 0; i < B.length; i++) if (r[0] <= B[i].to) { B[i].n += r[3]; break; } });
    var W = wide ? 640 : 460, H = 250, left = 34, bottom = 24, top = 8, max = Math.max.apply(null, B.map(function (b) { return b.n; }).concat(1));
    var step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000].filter(function (s) { return max / s <= 4; })[0] || Math.ceil(max / 4), ceil = Math.ceil(max / step) * step;
    var y = function (v) { return top + (H - top - bottom) * (1 - v / ceil); }, bw = (W - left) / B.length, w = Math.min(38, bw - 2), every = Math.ceil(B.length / (W / 62)), g = [];
    for (var v = 0; v <= ceil; v += step) g.push(svg("line", { x1: left, x2: W, y1: y(v), y2: y(v) }), svg("text", { x: left - 7, y: y(v) + 4, "text-anchor": "end" }, String(v)));
    B.forEach(function (b, i) {
      var x = left + i * bw, on = S.period && S.period.from === b.from && S.period.to === b.to;
      var act = function () { S.period = on ? null : { from: b.from, to: b.to }; draw(); }, h = y(0) - y(b.n), r = Math.min(3, h, w / 2), x0 = x + (bw - w) / 2;
      if (i % every === 0) g.push(svg("text", { x: x + bw / 2, y: H - 6, "text-anchor": "middle" }, b.text));
      if (!b.n) return;
      g.push(svg("g", mix({ class: "mark" + (S.period && !on ? " dim" : ""), tabindex: 0, role: "button", "aria-pressed": String(!!on), "aria-label": b.full + ": " + b.n, "data-k": id + b.from, onclick: act, onkeydown: keyPress(act) }, tipOn(b.full + ": " + fmt(b.n) + " " + name)),
        [svg("rect", { class: "hit", x: x, y: top, width: bw, height: H - top - bottom }), svg("path", { fill: "var(--b1)", d: "M" + x0 + " " + y(0) + "V" + (y(b.n) + r) + "q0 " + -r + " " + r + " " + -r + "h" + (w - 2 * r) + "q" + r + " 0 " + r + " " + r + "V" + y(0) + "z" })]));
    });
    return { chart: sum(rows, 3) ? svg("svg", { class: "plot", viewBox: "0 0 " + W + " " + H, role: "group", "aria-label": name }, g) : empty(), head: [L.bi_date, name], rows: B.map(function (b) { return [b.full, b.n]; }), foot: [L.total, sum(rows, 3)] };
  }
  function bars(id, name, first, items, key) {                             // items: [value, label, n]
    var max = Math.max.apply(null, items.map(function (i) { return i[2]; }).concat(1)), total = sum(items, 2);
    return { chart: total ? el("div", {}, items.map(function (i) {
      var on = key && S[key].indexOf(String(i[0])) >= 0, inner = [el("span", { class: "lab" }, i[1]), el("span", {}, el("span", { class: "fill", style: "width:" + (i[2] / max * 100) + "%" })), el("span", { class: "n" }, fmt(i[2]))];
      var a = mix({ class: "bi-row" + (key && S[key].length && !on ? " dim" : "") }, tipOn(i[1] + ": " + fmt(i[2]) + " " + name));
      return key ? el("button", mix(a, { type: "button", "aria-pressed": String(on), "data-k": id + i[0], onclick: function (e) { pick(key, i[0], multi(e)); } }), inner) : el("div", a, inner);
    })) : empty(), head: [first, name], rows: items.map(function (i) { return [i[1], i[2]]; }), foot: [L.total, total] };
  }
  function donut(id) {
    var m = {}, list = users("role"), a = -Math.PI / 2, parts = [], legend = [];
    list.forEach(function (u) { m[u.role] = (m[u.role] || 0) + 1; });
    var shown = list.filter(function (u) { return has(S.role, u.role); }).length;
    ROLES.forEach(function (r, i) {
      var n = m[r] || 0, on = S.role.indexOf(r) >= 0, dim = S.role.length && !on ? " dim" : "", color = "var(--r" + (i + 1) + ")", act = function (e) { pick("role", r, multi(e)); };
      legend.push(el("button", { type: "button", class: dim, "aria-pressed": String(on), "data-k": id + r, onclick: act }, [el("i", { style: "background:" + color }), el("span", {}, L["role_" + r]), el("b", {}, String(n))]));
      if (!n) return;
      var b = a + n / list.length * Math.PI * 2, full = n === list.length, P = function (rad, t) { return (100 + rad * Math.cos(t)).toFixed(2) + " " + (100 + rad * Math.sin(t)).toFixed(2); }, big = b - a > Math.PI ? 1 : 0;
      var d = full ? "M100 8A92 92 0 1 1 99.99 8ZM100 42A58 58 0 1 0 100.01 42Z" : "M" + P(92, a) + "A92 92 0 " + big + " 1 " + P(92, b) + "L" + P(58, b) + "A58 58 0 " + big + " 0 " + P(58, a) + "Z";
      parts.push(svg("path", mix({ d: d, "fill-rule": "evenodd", fill: color, stroke: "var(--surface)", "stroke-width": 2, class: "mark" + dim, onclick: act }, tipOn(L["role_" + r] + ": " + n))));
      a = b;
    });
    return { chart: list.length ? el("div", { class: "bi-donut" }, [svg("svg", { class: "plot", viewBox: "0 0 200 200", "aria-hidden": "true" }, parts.concat(svg("text", { class: "big", x: 100, y: 108, "text-anchor": "middle" }, String(shown)))), el("div", { class: "bi-leg" }, legend)]) : empty(),
      head: [L.role, L.bi_accounts], rows: ROLES.map(function (r) { return [L["role_" + r], m[r] || 0]; }), foot: [L.total, list.length] };
  }
  function table(v, heat) {
    var max = 0;
    if (heat) v.rows.forEach(function (r) { r.slice(1, -1).forEach(function (n) { max = Math.max(max, n); }); });
    var cell = function (tag) { return function (c, i) { return el(tag, { class: typeof c === "number" ? "num" : null, style: heat && tag === "td" && c && i && i < v.head.length - 1 ? "background:rgba(var(--heat)," + (0.08 + c / max * 0.42).toFixed(2) + ")" : null }, typeof c === "number" ? fmt(c) : c); }; };
    return el("div", { class: "bi-t", tabindex: 0, role: "region", "aria-label": v.head[0] }, el("table", {}, [el("thead", {}, el("tr", {}, v.head.map(function (h, i) { return el("th", { scope: "col", class: v.rows[0] && typeof v.rows[0][i] === "number" ? "num" : null }, h); }))),
      el("tbody", {}, v.rows.map(function (r) { return el("tr", {}, r.map(cell("td"))); })), v.foot ? el("tfoot", {}, el("tr", {}, v.foot.map(function (c) { return el("td", { class: typeof c === "number" ? "num" : null }, typeof c === "number" ? fmt(c) : c); }))) : null]));
  }

  // ---------- the visuals of the report
  function byUser(kind, all) {
    var m = groupSum(events(kind), function (r) { return USER[r[1]] ? r[1] : 0; }, 3);
    return Object.keys(m).map(function (k) { return [k, USER[k] ? USER[k].name : L.bi_unknown, m[k]]; }).sort(function (a, b) { return b[2] - a[2]; }).slice(0, all ? undefined : 10);
  }
  var V = {
    signins: { t: "bi_signins_time", span: 8, wide: true, f: function () { return columns("signins", L.bi_signins, events("in", "period"), true); } },
    roles: { t: "bi_by_role", span: 4, f: function () { return donut("roles"); } },
    stages: { t: "bi_by_stage", span: 4, f: function () { var m = groupSum(claims("stage"), function (r) { return r[2]; }, 3); return bars("stages", L.bi_newclaims, L.bi_stage, STAGES.map(function (s) { return [s, L[s], m[s] || 0]; }), "stage"); } },
    clinics: { t: "bi_by_clinic", span: 4, f: function () { var m = groupSum(claims("clinic"), function (r) { return r[1]; }, 3); return bars("clinics", L.bi_newclaims, L.clinic, D.clinics.map(function (c) { return [c.id, c.name, m[c.id] || 0]; }).sort(function (a, b) { return b[2] - a[2]; }).slice(0, 10), "clinic"); } },
    failed: { t: "bi_failed_user", span: 6, f: function () { return bars("failed", L.bi_failed, L.user, byUser("fail")); } },
    signinsUser: { t: "bi_signins_user", span: 6, f: function () { return bars("su", L.bi_signins, L.user, byUser("in")); } },
    userTable: { t: "bi_user_table", span: 12, wide: true, only: true, f: function () {
      var a = {}; ["in", "fail", "act"].forEach(function (k) { a[k] = groupSum(events(k), function (r) { return r[1]; }, 3); });
      var rows = users().map(function (u) { return [u.name, L["role_" + u.role], CLINIC[u.clinic] || "—", L[u.status], a["in"][u.id] || 0, a.fail[u.id] || 0, a.act[u.id] || 0]; }).sort(function (x, y) { return y[4] - x[4]; });
      return { head: [L.user, L.role, L.clinic, L.status, L.bi_signins, L.bi_failed, L.bi_actions], rows: rows, foot: [L.total, "", "", "", sum(rows, 4), sum(rows, 5), sum(rows, 6)] };
    } },
    claimsTime: { t: "bi_claims_time", span: 8, wide: true, f: function () { return columns("claimsTime", L.bi_newclaims, claims("period"), true); } },
    matrix: { t: "bi_matrix", span: 8, wide: true, only: true, heat: true, f: function () {
      var m = groupSum(claims(), function (r) { return r[1] + "|" + r[2]; }, 3), cols = STAGES.filter(function (s) { return has(S.stage, s); });
      var rows = D.clinics.filter(function (c) { return has(S.clinic, c.id); }).map(function (c) { var n = cols.map(function (s) { return m[c.id + "|" + s] || 0; }); return [c.name].concat(n, n.reduce(function (a, b) { return a + b; }, 0)); });
      return { head: [L.clinic].concat(cols.map(function (s) { return L[s]; }), L.total), rows: rows, foot: [L.total].concat(cols.concat(1).map(function (_, i) { return sum(rows, i + 1); })) };
    } }
  };
  // ---------- pop-ups of the number cards: the accounts, clinics or requests behind the number
  function people(status) {
    return function () { return { head: [L.user, L.role, L.clinic, L.status], rows: users().filter(function (u) { return u.status === status; }).map(function (u) { return [u.name, L["role_" + u.role], CLINIC[u.clinic] || "—", L[u.status]]; }) }; };
  }
  function counted(kind, name) {
    return function () { var rows = byUser(kind, true).map(function (r) { return [r[1], r[2]]; }); return { head: [L.user, name], rows: rows, foot: [L.total, sum(rows, 1)] }; };
  }
  V.kActive = { t: "bi_active", only: true, link: "nav_users", f: people("active") };
  V.kSignins = { t: "bi_signins", only: true, link: "nav_users", f: counted("in", L.bi_signins) };
  V.kFailed = { t: "bi_failed", only: true, link: "nav_security", f: counted("fail", L.bi_failed) };
  V.kLocked = { t: "bi_locked", only: true, link: "nav_security", f: people("locked") };
  V.kWaiting = { t: "bi_waiting", only: true, link: "nav_requests", f: function () { return { head: [L.user, L.clinic, L.asked], rows: D.waiting.map(function (w) { return [w.name, w.clinic || "—", w.asked]; }) }; } };
  V.kClaims = { t: "bi_newclaims", only: true, f: V.matrix.f, heat: true };
  function popup(id) { focused = id; openMenu = null; draw(); dialog.showModal(); }

  var LAYOUT = ["signins", "roles", "signinsUser", "failed", "userTable", "claimsTime", "clinics", "matrix", "stages"];

  function visual(id, inDialog) {
    var v = V[id], data = v.f(), tbl = v.only || asTable[id];
    var tools = [v.only ? null : el("button", { type: "button", class: "bi-ic", title: tbl ? L.bi_chart : L.bi_table, "aria-label": (tbl ? L.bi_chart : L.bi_table) + ": " + L[v.t], "data-k": "t" + id, onclick: function () { asTable[id] = !tbl; draw(); } }, icon(tbl ? "M2 14V8h3v6M6.5 14V3h3v11M11 14V6h3v8" : "M2 3h12v10H2zM2 6.5h12M2 10h12M6.5 3v10")),
      inDialog ? el("button", { type: "button", class: "btn sm", onclick: function () { dialog.close(); } }, L.close) : el("button", { type: "button", class: "bi-ic", title: L.bi_focus, "aria-label": L.bi_focus + ": " + L[v.t], "data-k": "f" + id, onclick: function () { popup(id); } }, icon("M9.5 2.5h4v4M13 3L9 7M6.5 13.5h-4v-4M3 13l4-4"))];
    return el("article", { class: "bi-v" + (v.wide ? " wide" : ""), style: "grid-column:span " + v.span }, [el("header", {}, [el("h3", {}, inDialog ? L[v.t] : el("button", { type: "button", class: "bi-title", "data-k": "h" + id, onclick: function () { popup(id); } }, L[v.t]))].concat(tools)), tbl ? (data.rows.length ? table(data, v.heat) : empty()) : data.chart,
      inDialog && v.link ? el("p", { class: "bi-link" }, el("a", { class: "btn", href: URLS[v.link] }, L[v.link])) : null]);
  }
  function card(id, n, bad) { var label = L[V[id].t]; return el("button", { type: "button", class: "bi-v bi-card" + (bad && n ? " alert-on" : ""), style: "grid-column:span 2", "aria-haspopup": "dialog", "data-k": id, onclick: function () { popup(id); } }, [el("b", {}, fmt(n)), el("span", {}, label)]); }
  function cards() {
    var u = users(), by = function (s) { return u.filter(function (x) { return x.status === s; }).length; };
    return [card("kActive", by("active")), card("kSignins", sum(events("in"), 3)), card("kFailed", sum(events("fail"), 3), true), card("kLocked", by("locked"), true), card("kWaiting", D.waiting.length, true), card("kClaims", sum(claims(), 3))];
  }

  // ---------- filter bar: one dropdown per filter. The open one stays open while boxes are ticked
  function dropdown(id, title, summary, active, body) {
    var open = openMenu === id;
    return el("div", { class: "bi-dd" }, [el("span", { class: "bi-ddl", id: "bi-l-" + id }, title),
      el("button", { type: "button", class: "bi-ddb" + (active ? " on" : ""), id: "bi-b-" + id, "aria-expanded": String(open), "aria-labelledby": "bi-l-" + id + " bi-b-" + id, "data-k": "m" + id, onclick: function () { openMenu = open ? null : id; draw(); } }, el("span", {}, summary)),
      open ? el("div", { class: "bi-ddm", role: "group", "aria-label": title }, body()) : null]);
  }
  function checks(key, title, items) {
    var on = items.filter(function (i) { return S[key].indexOf(String(i[0])) >= 0; });
    return dropdown(key, title, !on.length ? L.all : on.length === 1 ? on[0][1] : L.bi_chosen.replace("#", on.length), on.length, function () {
      var box = function (text, checked, k, fn) { return el("label", {}, [el("input", { type: "checkbox", checked: checked, "data-k": k, onchange: fn }), text]); };
      return [box(L.all, !on.length, "c" + key, function () { S[key] = []; draw(); })].concat(items.map(function (i) { return box(i[1], on.indexOf(i) >= 0, "c" + key + i[0], function () { pick(key, i[0], true); }); }));
    });
  }
  function dateBox(label, which) {
    return el("label", { class: "d" }, [label, el("input", { type: "date", value: S[which], min: D.start, max: D.today, "data-k": "d" + which, onchange: function (e) {
      var v = e.target.value;
      if (v && v >= D.start && v <= D.today) { S[which] = v; if (S.from > S.to) S[which === "from" ? "to" : "from"] = v; S.period = null; }
      draw();
    } })]);
  }
  function filterBar() {
    var quick = [[7, L.bi_days.replace("#", 7)], [30, L.bi_days.replace("#", 30)], [90, L.bi_days.replace("#", 90)], [365, L.bi_year]];
    var isOn = function (r) { return S.from === addDays(D.today, 1 - r[0]) && S.to === D.today; }, cur = quick.filter(isOn)[0];
    return el("div", { class: "bi-filters", role: "group", "aria-label": L.bi_filters }, [
      dropdown("date", L.bi_date, cur ? cur[1] : fullDay(S.from) + " – " + fullDay(S.to), !cur || cur[0] !== 30, function () {
        return [el("div", { class: "bi-quick" }, quick.map(function (r) { return el("button", { type: "button", "aria-pressed": String(isOn(r)), "data-k": "q" + r[0], onclick: function () { S.from = addDays(D.today, 1 - r[0]); S.to = D.today; S.period = null; openMenu = null; draw(); } }, r[1]); })), dateBox(L.from, "from"), dateBox(L.to, "to")];
      }),
      checks("role", L.role, ROLES.map(function (r) { return [r, L["role_" + r]]; })), checks("clinic", L.clinic, D.clinics.map(function (c) { return [c.id, c.name]; })), checks("stage", L.bi_stage, STAGES.map(function (s) { return [s, L[s]]; }))]);
  }
  function closeMenu(focus) { var id = openMenu; if (!id) return; openMenu = null; draw(); if (focus) root.querySelector("#bi-b-" + id).focus(); }
  document.addEventListener("mousedown", function (e) { if (openMenu && !e.target.closest(".bi-dd")) { var m = root.querySelector(".bi-ddm"); if (m) m.remove(); root.querySelector("#bi-b-" + openMenu).setAttribute("aria-expanded", "false"); openMenu = null; } });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !focused) closeMenu(true); });

  // ---------- draw everything again after each change and give the keyboard focus back
  var dialog = el("dialog", { class: "bi bi-focus", onclose: function () { focused = null; dialog.textContent = ""; }, onclick: function (e) { if (e.target === dialog) dialog.close(); } });
  document.body.appendChild(dialog);
  function draw() {
    var act = document.activeElement, k = act && act.getAttribute && act.getAttribute("data-k"), inDlg = dialog.contains(act), top = window.scrollY;
    tip.style.display = "none";
    root.textContent = "";
    var time = ("0" + loaded.getHours()).slice(-2) + ":" + ("0" + loaded.getMinutes()).slice(-2);
    root.appendChild(el("div", { class: "bi-bar" }, [el("strong", {}, root.getAttribute("aria-label")), el("span", { class: "muted" }, L.bi_updated.replace("#", time)),
      el("button", { type: "button", disabled: !dirty(), "data-k": "clear", onclick: function () { S = fresh(); draw(); } }, L.bi_clear), el("button", { type: "button", onclick: function () { window.location.reload(); } }, L.bi_refresh)]));
    root.appendChild(filterBar());
    root.appendChild(el("div", { class: "bi-canvas" }, cards().concat(LAYOUT.map(function (id) { return visual(id); }))));
    dialog.classList.toggle("small", !!(focused && V[focused].only && !V[focused].wide && !V[focused].heat));
    if (focused) { dialog.textContent = ""; dialog.appendChild(visual(focused, true)); }
    window.scrollTo(0, top);
    if (k) { var again = (inDlg ? dialog : root).querySelector('[data-k="' + k + '"]'); if (again) again.focus({ preventScroll: true }); }
  }
  root.after(el("p", { class: "hint" }, L.bi_hint));
  draw();
})();
