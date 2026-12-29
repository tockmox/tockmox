// SPDX-License-Identifier: Apache-2.0
// The installer page. The server does the work and keeps the state; this shows it and passes on what
// the person confirms. The action token lives only in this tab's memory.
(function () {
  "use strict";
  // The kit's own status shapes (ui-kit/templates/kit/macros.html), and one for "working".
  var ICONS = {
  ok: '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><circle cx="10" cy="10" r="8.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M6 10.3l2.6 2.6L14.2 7.3" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  warning: '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M10 2.2L18.6 17H1.4z" fill="currentColor"/><path d="M10 7.5v4.5M10 14.2v.3" stroke="var(--on-state)" stroke-width="2" stroke-linecap="round"/></svg>',
  unknown: '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><circle cx="10" cy="10" r="8.5" fill="none" stroke="currentColor" stroke-width="2" stroke-dasharray="3 2.2"/><path d="M7.6 7.6a2.5 2.5 0 1 1 3.4 2.3c-.7.3-1 .8-1 1.5v.4M10 14.2v.3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
  run: '<svg class="ico" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><circle cx="10" cy="10" r="8.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M10 5.5V10l3 2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  };
  ICONS.you = ICONS.stop = ICONS.warning;
  var STEPS = ["Check", "Answers", "Review", "Install", "Save"];
  var AT = { code: -1, check: 0, nocluster: 0, answers: 1, review: 2, install: 3, failed: 3, resume: 3, save: 4, done: 5 };

  var token = null, view = "", state = null, seen = null, confirmed = null, guide = "";
  var models = [], modelFor = null, probing = null, log = [], stream = null, stopAsked = 0, finished = false;

  function $(id) { return document.getElementById(id); }
  function each(selector, fn) { Array.prototype.forEach.call(document.querySelectorAll(selector), fn); }
  function node(tag, text, cls) {
    var n = document.createElement(tag);
    if (text !== undefined) { n.textContent = text; }
    if (cls) { n.className = cls; }
    return n;
  }
  function badge(kind, word) {
    var b = node("span", undefined, "badge st-" + kind);
    b.innerHTML = ICONS[kind] || ICONS.unknown;
    b.appendChild(node("span", word));
    return b;
  }
  // A page of the guide opens beside this one: leaving this page would cost the person a new code.
  function guideLink(link) {
    var a = node("a", link.text + " (new tab)");
    a.href = guide + link.path;
    a.target = "_blank";
    a.rel = "noopener";
    return a;
  }
  function rows(list, items) {
    var ul = $(list);
    ul.textContent = "";
    items.forEach(function (r) {
      var li = node("li"), div = node("div");
      li.appendChild(badge(r.kind, r.word));
      div.appendChild(node("strong", r.title));
      if (r.text) { div.appendChild(document.createTextNode(" " + r.text)); }
      if (r.link) { div.appendChild(document.createTextNode(" ")); div.appendChild(guideLink(r.link)); }
      li.appendChild(div);
      ul.appendChild(li);
    });
  }
  function fault(text) { $("fault").textContent = text || ""; $("fault").hidden = !text; }

  function show(name) {
    if (view !== name) { fault(""); window.scrollTo(0, 0); }
    view = name;
    each("[data-view]", function (s) { s.hidden = s.getAttribute("data-view") !== name; });
    var ol = $("stepper");
    ol.textContent = "";
    STEPS.forEach(function (t, i) {
      var li = node("li", undefined, i < AT[name] ? "past" : "");
      if (i === AT[name]) { li.setAttribute("aria-current", "step"); }
      li.appendChild(node("span", String(i + 1)));
      li.appendChild(node("b", t));
      ol.appendChild(li);
    });
  }

  function api(method, path, body) {
    var headers = {};
    if (token) { headers["X-Tockmox-Token"] = token; }
    if (method === "POST") { headers["Content-Type"] = "application/json"; }
    return fetch(path, { method: method, headers: headers, credentials: "same-origin",
                         body: method === "POST" ? JSON.stringify(body || {}) : undefined })
      .then(function (r) {
        return r.json().then(function (data) {
          if (!r.ok) {
            var e = new Error(data.error || "the installer refused");
            e.status = r.status;
            throw e;
          }
          return data;
        });
      }, function () { throw new Error("the installer does not answer; is it still running?"); });
  }
  function failedCall(e) {
    if (e.status === 401) { token = null; show("code"); fault("This tab can only watch. Type a new code to change anything."); return; }
    fault(e.message);
  }

  // ---- code
  $("code").addEventListener("input", function () {
    var v = this.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
    this.value = v.length > 4 ? v.slice(0, 4) + "-" + v.slice(4) : v;
    $("codeb").disabled = v.length < 8;
  });
  $("codef").addEventListener("submit", function (e) {
    e.preventDefault();
    var code = $("code").value;
    $("code").value = "";
    $("codeb").disabled = true;
    api("POST", "/api/session", { code: code }).then(function (data) {
      token = data.token;
      view = "";
      return refresh(true);
    }).catch(function (err) { fault(err.message); });
  });
  $("newcode").addEventListener("click", function () {
    api("POST", "/api/code").then(function () { $("codem").textContent = "Printed in the terminal."; })
      .catch(function (err) { $("codem").textContent = err.message; });
  });

  // ---- where are we
  function refresh(first) {
    return api("GET", "/api/state").then(function (s) {
      state = s;
      if (first) { listen(); }
      var install = s.install, status = install.status;
      if (finished) { return; }
      if (status === "running" || status === "you-dns" || status === "you-admin") { showInstall(); }
      else if (status === "failed" || status === "stopped") { if (view !== "review" && view !== "answers" && view !== "check") { showFailed(); } }
      else if (status === "done") { showSave(); }
      else if (first) {
        if (s.complete) { showSave(); }
        else if (Object.keys(s.results).length) { showResume(); }
        else { look(); }
      }
    }).catch(function (e) {
      if (e.status === 401) { token = null; show("code"); if (!first) { fault("Type a new code to go on."); } }
      else { fault(e.message); }
    });
  }
  function watch() {
    if (view === "install") { refresh(false); }
  }
  window.setInterval(watch, 1500);

  function listen() {
    if (stream) { stream.close(); }
    log = [];
    stream = new EventSource("/api/events");
    stream.onmessage = function (m) {
      var e = JSON.parse(m.data);
      log.push(e.ts.slice(11, 19) + "  " + e.message);
      if (log.length > 400) { log.shift(); }
      $("i-log").textContent = log.join("\n");
    };
  }

  // ---- check
  function look(then) {
    show("check");
    $("check-h").textContent = "Looking at your cluster";
    $("check-l").textContent = "The installer only looks. It changes nothing.";
    $("to-answers").disabled = true;
    rows("checks", []);
    return api("GET", "/api/look").then(function (data) {
      seen = data;
      if (data.problem) {
        $("nc-why").textContent = data.detail;
        show("nocluster");
        return;
      }
      $("check-h").textContent = data.blocked ? "This cluster needs a change first" :
        data.small ? "Your cluster is smaller than recommended" : "Your cluster is ready for Tockmox";
      $("check-l").textContent = (data.blocked ? "Read the line marked Stop. " : data.small ? "Read the line marked Small before you go on. " :
        "") + "The installer only looked. Nothing has changed.";
      rows("checks", data.checks.map(function (c) { return { kind: c.state, word: c.word, title: c.title, text: c.text, link: c.link }; }));
      $("to-answers").disabled = data.blocked;
      if (then) { then(); }
    }).catch(failedCall);
  }
  each("[data-look]", function (b) { b.addEventListener("click", function () { look(); }); });
  $("to-answers").addEventListener("click", showAnswers);

  // ---- answers
  function showAnswers() {
    show("answers");
    var a = state.answers;
    if (!$("dom").value) { $("dom").value = a.domain || ""; }
    if (!$("rng").value) { $("rng").value = a.address_range || seen.facts.suggested_range; }
    if (!$("mod").value) { $("mod").value = a.model_api_base || ""; if (a.model_api_base) { probe(); } }
    form();
  }
  function ipNumber(s) {
    var m = s.trim().match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
    if (!m || m.slice(1).some(function (p) { return +p > 255; })) { return null; }
    return ((+m[1] << 24) | (+m[2] << 16) | (+m[3] << 8) | +m[4]) >>> 0;
  }
  function rangeFault() {
    var lan = seen.facts.lan.split("/"), size = Math.pow(2, 32 - +lan[1]), base = ipNumber(lan[0]);
    var parts = $("rng").value.split("-"), a = ipNumber(parts[0] || ""), z = ipNumber(parts[1] || "");
    if (parts.length !== 2 || a === null || z === null || z < a || a < base || z >= base + size) {
      return "Use two addresses inside " + seen.facts.lan + ", with a hyphen between them.";
    }
    var own = seen.facts.nodes.filter(function (n) { var x = n.ip && ipNumber(n.ip); return x >= a && x <= z; })[0];
    return own ? "This range includes your cluster's own address, " + own.ip + "." : "";
  }
  function form() {
    var d = $("dom").value.trim(), dk = /^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$/.test(d);
    $("domm").textContent = d && !dk ? "Use a name such as int.example.com, in lowercase." : "";
    $("domh").textContent = dk ? "Your addresses will look like auth." + d + "." : "Use a part of a domain you control that nothing else uses. It does not have to be public.";
    var rm = rangeFault();
    $("rngm").textContent = rm;
    var pp = $("pp").value, pp2 = $("pp2").value;
    var held = state.have_secrets.indexOf("passphrase") >= 0 && !pp && !pp2;
    $("ppm").textContent = pp && pp.length < 16 ? "Use 16 characters or more. Four or five random words are good." : pp2 && pp !== pp2 ? "The two are not the same." : "";
    var pk = held || (pp.length >= 16 && pp === pp2);
    var url = $("mod").value.trim(), mk = !url || (modelFor === url && models.length > 0);
    $("ansb").disabled = !(dk && !rm && pk && mk);
    $("answ").textContent = !dk ? "Waiting for the domain name." : rm ? "Waiting for the addresses." : !pk ? "Waiting for the passphrase." : !mk ? "Waiting for the model server." : "";
    if (!url) {
      $("modm").textContent = "Tockmox has no models of its own. Without one, everything works except chat, and you can add one later.";
      $("modsel").hidden = $("modsel-l").hidden = true;
    }
  }
  function probe() {
    var url = $("mod").value.trim().replace(/\/$/, "");
    $("mod").value = url;
    if (!url || url === probing) { form(); return; }
    probing = url;
    modelFor = null;
    models = [];
    $("modm").textContent = "Asking it for its models.";
    $("modsel").hidden = $("modsel-l").hidden = true;
    api("POST", "/api/model", { url: url }).then(function (data) {
      if ($("mod").value.trim() !== url) { return; }
      models = data.models;
      modelFor = url;
      $("modm").textContent = data.problem || (models.length === 1 ? "It answers, and offers one model: " + models[0] + "." : "It answers, and offers " + models.length + " models.");
      var sel = $("modsel");
      sel.textContent = "";
      models.forEach(function (m) { var o = node("option", m); o.value = m; sel.appendChild(o); });
      if (state.answers.model_id && models.indexOf(state.answers.model_id) >= 0) { sel.value = state.answers.model_id; }
      sel.hidden = $("modsel-l").hidden = models.length < 2;
      probing = null;
      form();
    }).catch(function (e) { probing = null; $("modm").textContent = e.message; form(); });
  }
  ["dom", "rng", "pp", "pp2"].forEach(function (id) { $(id).addEventListener("input", form); });
  $("mod").addEventListener("input", function () { modelFor = null; form(); });
  $("mod").addEventListener("change", probe);
  $("ansf").addEventListener("submit", function (e) {
    e.preventDefault();
    var url = $("mod").value.trim(), model = url ? $("modsel").value : null;
    var zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    var body = { answers: {
      context: seen.facts.context, domain: $("dom").value.trim(), address_range: $("rng").value.replace(/\s/g, ""),
      timezone: /^[A-Za-z][A-Za-z0-9_+\-]*(\/[A-Za-z0-9_+\-]+)*$/.test(zone) ? zone : "UTC",
      model_api_base: url || null, model_id: model, model_name: model } };
    if ($("pp").value) { body.secrets = { passphrase: $("pp").value }; }
    api("POST", "/api/answers", body).then(function () {
      $("pp").value = $("pp2").value = "";
      return showReview();
    }).catch(failedCall);
  });

  // ---- review
  function clusterWords() {
    var f = seen.facts, names = f.nodes.map(function (n) { return n.name; }).join(", ");
    return f.server + (seen.corrected ? " (this computer)" : "") + ", with " + (f.nodes.length === 1 ? "one machine named " : f.nodes.length + " machines: ") + names + ".";
  }
  function adoptRow(prefix) {
    var found = seen.facts.sealed[0], mode = state.answers.sealing_mode;
    var ask = !!found && !(state.results.secrets && mode === "new");
    $(prefix + "adopt-l").hidden = !ask;
    $(prefix + "adopt").checked = false;
    $(prefix + "adopt-t").textContent = ask ? "Yes, seal my passwords with the credential store that is there: " + found : "";
    return ask;
  }
  function showReview() {
    return api("GET", "/api/look").then(function (data) {
      seen = data;
      if (data.problem) { $("nc-why").textContent = data.detail; show("nocluster"); return; }
      return api("GET", "/api/state").then(function (s) {
        state = s;
        var r = data.review;
        if (!r || r.fault) { showAnswers(); fault(r ? r.fault : "Answer the questions first."); return; }
        show("review");
        $("r-dom").textContent = r.domain;
        $("r-rng").textContent = r.range;
        $("r-mod").textContent = s.answers.model_api_base ? s.answers.model_api_base + ", model " + s.answers.model_id : "None for now. Chat has no models until you add one.";
        $("r-lan").textContent = r.lan;
        $("r-tz").textContent = r.timezone + ", from this browser";
        $("r-cl").textContent = r.pods + " and " + r.services + ", worked out from the cluster";
        $("r-st").textContent = r.storage + " for data to protect, " + r.local + " for the rest";
        $("r-edited").hidden = !r.edited;
        $("r-cluster").textContent = clusterWords();
        $("sure").checked = false;
        adoptRow("");
        $("go").disabled = true;
      });
    }).catch(failedCall);
  }
  each("[data-review]", function (b) { b.addEventListener("click", showReview); });
  $("change").addEventListener("click", showAnswers);
  $("back").addEventListener("click", showAnswers);
  function ready() { $("go").disabled = !($("sure").checked && ($("adopt-l").hidden || $("adopt").checked)); }
  $("sure").addEventListener("change", ready);
  $("adopt").addEventListener("change", ready);

  // Exactly what is on the screen the person ticked.
  function confirmation(ticked) {
    var c = { context: seen.facts.context, server: seen.facts.server };
    if (ticked) { c.adopt = seen.facts.sealed[0]; }
    return c;
  }
  function install(c) {
    confirmed = c;
    return api("POST", "/api/install", c).then(function () {
      stopAsked = 0;
      show("install");
      return refresh(false);
    }).catch(failedCall);
  }
  $("go").addEventListener("click", function () { $("go").disabled = true; install(confirmation(!$("adopt-l").hidden)); });

  // ---- install
  var WORDS = { done: ["ok", "Done"], working: ["run", "Working"], you: ["you", "You do this"], stopped: ["warning", "Stopped"], next: ["unknown", "Next"] };
  function itemRows(list) {
    rows(list, state.install.items.map(function (i) { return { kind: WORDS[i.state][0], word: WORDS[i.state][1], title: i.title }; }));
  }
  function showInstall() {
    show("install");
    var s = state.install, items = s.items, done = items.filter(function (i) { return i.state === "done"; }).length;
    var domain = state.answers.domain;
    $("i-h").textContent = s.status === "you-dns" ? "Your turn: add one DNS record" : s.status === "you-admin" ? "Your turn: create the administrator" : "Installing Tockmox";
    $("i-l").textContent = s.status === "you-dns" ? "The front door is ready. Now your names have to lead to it." :
      s.status === "you-admin" ? "Do this now. Until you do, anyone on your network could open the page first and become the administrator." :
      "You can close this page. The installer goes on, and this address shows where it is. " + (s.message || "");
    $("i-b").setAttribute("aria-valuemax", String(items.length));
    $("i-b").setAttribute("aria-valuenow", String(done));
    $("i-b").firstElementChild.style.width = (100 * done / items.length) + "%";
    $("you-dns").hidden = s.status !== "you-dns";
    if (s.status === "you-dns") {
      var found = /pointing to ([0-9.]+[0-9])/.exec(s.next || "");
      $("d-name").textContent = "*." + domain;
      $("d-addr").textContent = found ? found[1] : "see the log";
      $("d-say").textContent = s.message;
    }
    $("you-admin").hidden = s.status !== "you-admin";
    $("auth").textContent = $("auth").href = "https://auth." + domain + "/";
    $("stopb").textContent = stopAsked && Date.now() - stopAsked >= 30000 ? "Force stop" : stopAsked ? "Stopping" : "Stop";
    itemRows("i-steps");
  }
  $("admin-done").addEventListener("click", function () {
    api("POST", "/api/continue").then(function () { return refresh(false); }).catch(failedCall);
  });
  $("stopb").addEventListener("click", function () {
    if (!stopAsked) { stopAsked = Date.now(); }
    api("POST", "/api/stop").then(function () { return refresh(false); }).catch(failedCall);
  });

  // ---- failed
  function showFailed() {
    show("failed");
    var s = state.install, at = s.items.filter(function (i) { return i.id === s.current; })[0];
    $("f-h").textContent = s.status === "stopped" ? "You stopped the install" : (at ? at.title + " did not finish" : "The install did not finish");
    $("f-why").textContent = s.status === "stopped" ? "Nothing is removed. Steps that were done are kept." : s.message;
    $("f-next").textContent = s.next || "";
    $("f-left").hidden = s.current !== "secrets" && s.current !== "publish";
    $("f-log").textContent = log.slice(-30).join("\n");
    itemRows("f-steps");
  }
  $("retry").addEventListener("click", function () {
    if (confirmed) { install(confirmed); } else { showResume(); }
  });
  $("rep").addEventListener("click", function () {
    api("POST", "/api/report").then(function () {
      $("repm").textContent = "Saved as install-report.txt in your install folder. It has no passwords, but it does name your addresses. Read it before you share it.";
    }).catch(failedCall);
  });

  // ---- come back
  function showResume() {
    return api("GET", "/api/look").then(function (data) {
      seen = data;
      if (data.problem) { $("nc-why").textContent = data.detail; show("nocluster"); return; }
      if (!state.answers.domain || !state.answers.address_range) { look(); return; }
      show("resume");
      var done = Object.keys(state.results).filter(function (k) { return state.results[k].state === "ok" || state.results[k].state === "skipped"; });
      var next = false;
      rows("re-steps", state.install.items.filter(function (i) { return i.id !== "admin" && i.id !== "share"; }).map(function (i) {
        var step = { settings: "nodes", platform: "apply", share: "share-models" }[i.id] || i.id;
        if (done.indexOf(step) >= 0) { return { kind: "ok", word: "Was done", title: i.title }; }
        var r = next ? { kind: "unknown", word: "Then", title: i.title } : { kind: "run", word: "Next", title: i.title };
        next = true;
        return r;
      }));
      $("re-cluster").textContent = clusterWords();
      $("re-sure").checked = false;
      adoptRow("re-");
      resumeReady();
    }).catch(failedCall);
  }
  function resumeReady() {
    $("resb").disabled = !($("rp").value.length >= 16 && $("re-sure").checked && ($("re-adopt-l").hidden || $("re-adopt").checked));
  }
  ["rp", "re-sure", "re-adopt"].forEach(function (id) { $(id).addEventListener("input", resumeReady); $(id).addEventListener("change", resumeReady); });
  $("resf").addEventListener("submit", function (e) {
    e.preventDefault();
    var pass = $("rp").value, ticked = !$("re-adopt-l").hidden;
    $("rp").value = "";
    resumeReady();
    api("POST", "/api/answers", { secrets: { passphrase: pass } })
      .then(function () { return install(confirmation(ticked)); }).catch(failedCall);
  });

  // ---- save and done
  // The browser was closed on the way, as the page asks: the server still knows which cluster was confirmed.
  function alertCluster() { return confirmed || state.cluster; }
  function showSave() {
    if (view === "save" || view === "done") { return; }
    show("save");
    $("kit").textContent = state.outputs.kit || "backup/ (no recovery file found: look at the log)";
    var others = state.outputs.others || 0;
    $("kit-others").hidden = !others;
    $("kit-others").textContent = others ? "The folder has " + (others === 1 ? "one other recovery file" : others + " other recovery files") + ", left by an earlier run. Keep the one named above." : "";
    var made = state.alert === "new";
    $("show").disabled = !made;
    $("ap").textContent = made ? "" : state.alert === "shown" ? "It was shown already." : "It was made in an earlier run and is not held any more. The guide's page on passwords says how to set a new one.";
    $("test").hidden = !alertCluster();
    saveReady();
  }
  function saveReady() {
    var left = 0;
    each(".sv", function (c) { if (!c.checked) { left += 1; } });
    $("saved").disabled = !!left;
    $("savew").textContent = left ? left + " left to save." : "";
  }
  each(".sv", function (c) { c.addEventListener("change", saveReady); });
  $("show").addEventListener("click", function () {
    $("show").disabled = true;
    api("POST", "/api/alert-password").then(function (d) { $("ap").textContent = d.password; }).catch(failedCall);
  });
  $("test").addEventListener("click", function () {
    var cluster = alertCluster();
    $("testm").textContent = "Sending.";
    api("POST", "/api/run/test-alert", { context: cluster.context, server: cluster.server }).then(function () {
      var poll = window.setInterval(function () {
        api("GET", "/api/state").then(function (s) {
          var r = s.results["test-alert"];
          if (!s.running && r) { window.clearInterval(poll); $("testm").textContent = r.message + (r.next ? ". " + r.next : ""); }
        });
      }, 1000);
    }).catch(function (e) { $("testm").textContent = e.message; });
  });
  $("saved").addEventListener("click", function () {
    api("POST", "/api/finish").then(function () {
      finished = true;
      $("ap").textContent = "";
      var url = "https://tockmox." + state.answers.domain + "/";
      $("url").textContent = url;
      $("open").href = url;
      show("done");
    }).catch(failedCall);
  });
  $("quit").addEventListener("click", function () {
    api("POST", "/api/finish", { now: true }).then(function () {
      $("quit").disabled = true;
      $("quitm").textContent = "Stopped. You can close this page.";
      if (stream) { stream.close(); }
    }).catch(failedCall);
  });

  api("GET", "/api/hello").then(function (d) {
    $("version").textContent = d.version ? "v" + d.version : "";
    guide = d.guide;
    each("[data-guide]", function (a) { a.href = guide + a.getAttribute("data-guide"); });
  });
  show("code");
  refresh(true);
}());
