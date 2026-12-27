/* SPDX-License-Identifier: Apache-2.0
   tockmox-ui-kit shell script. Loaded synchronously in <head>, before the stylesheets, from the app's
   own origin (CSP script-src 'self'; nothing inline).

   1. Theme, before first paint: the viewer's stored choice (localStorage "tockmox-theme": "light" or
      "dark") wins; with none stored the page follows the system (prefers-color-scheme). The result is
      written to <html data-theme>, which is the one switch the tokens read. Without JavaScript the
      page renders the dark default, which is what every Tockmox page did before 0.9.0.
   2. After load: the Appearance control (System / Light / Dark) and the header menus (<details>):
      Escape or a click elsewhere closes an open menu and returns focus to its button.
   3. Arrow keys within a [data-roving] list of links.
   4. Copy buttons (kit 0.4.2): <button data-copy="id" hidden> copies the text of the element with that id
      and says so. It stays hidden without JavaScript or without clipboard access.
   5. Times (kit 0.4.3): <time datetime="..." data-local> reads in the reader's own time zone. Without JavaScript it
      keeps the text the server wrote, zone and all; [data-local-zone] is the line that names the zone.
   6. A part that keeps itself current (kit 0.4.3): [data-refresh="/path"] asks that path on this origin for its new
      inside every 10 seconds while it holds a [data-more]. When it no longer does, the element whose id is in
      data-refresh-also is read again from this page's own address, once. Only a changed answer is written, so a
      live region speaks once per change. Without JavaScript the next page says the same.
   Every storage access is wrapped: a blocked store means "follow the system", never an error. */
(function () {
  "use strict";
  var KEY = "tockmox-theme";
  var root = document.documentElement;

  function stored() {
    try { var v = window.localStorage.getItem(KEY); return v === "light" || v === "dark" ? v : null; }
    catch (e) { return null; }
  }
  function systemTheme() {
    try { return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark"; }
    catch (e) { return "dark"; }
  }
  function apply() {
    var pref = stored();
    root.setAttribute("data-theme", pref || systemTheme());
    root.setAttribute("data-theme-pref", pref || "system");
  }
  apply();

  try { window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", function () { apply(); paint(); }); }
  catch (e) { /* old engines: the page keeps the theme it loaded with */ }
  window.addEventListener("storage", function (ev) { if (ev.key === KEY) { apply(); paint(); } });

  function paint() {
    var pref = root.getAttribute("data-theme-pref") || "system";
    var buttons = document.querySelectorAll("[data-theme-set]");
    for (var i = 0; i < buttons.length; i++) {
      var b = buttons[i], v = b.getAttribute("data-theme-set");
      b.setAttribute("aria-pressed", String(v === pref));
      if (v === "system") {
        var now = b.querySelector("[data-theme-now]");
        if (now) { now.textContent = "now " + systemTheme(); }
      }
    }
  }

  function choose(v) {
    try {
      if (v === "system") { window.localStorage.removeItem(KEY); }
      else { window.localStorage.setItem(KEY, v); }
    } catch (e) { /* storage blocked: the choice lasts for this page only */
      root.setAttribute("data-theme", v === "system" ? systemTheme() : v);
      root.setAttribute("data-theme-pref", v);
      paint();
      return;
    }
    apply();
    paint();
  }

  function closeMenus(except) {
    var open = document.querySelectorAll("details.menu-d[open]");
    for (var i = 0; i < open.length; i++) { if (open[i] !== except) { open[i].removeAttribute("open"); } }
  }

  function localTimes(within) {
    var times = within.querySelectorAll("time[data-local][datetime]"), day = 86400000;
    try {
      for (var i = 0; i < times.length; i++) {
        var d = new Date(times[i].getAttribute("datetime"));
        if (isNaN(d.getTime())) { continue; }
        var o = { weekday: "short", hour: "2-digit", minute: "2-digit" };
        if (Math.abs(Date.now() - d.getTime()) > 5 * day) { o.day = "numeric"; o.month = "short"; }
        times[i].textContent = d.toLocaleString(undefined, o);
        times[i].title = d.toLocaleString(undefined, { dateStyle: "full", timeStyle: "long" });
      }
      var zones = within.querySelectorAll("[data-local-zone]");
      for (var j = 0; j < zones.length; j++) { zones[j].textContent = "Times are in your own time zone."; }
    } catch (e) { /* an engine without these options: the server's text stays */ }
  }

  function get(url, then) {
    window.fetch(url, { credentials: "same-origin", redirect: "error", cache: "no-store" }).then(function (r) {
      return r.ok ? r.text() : null;
    }).then(function (t) { then(t); }, function () { then(null); });
  }

  function keepCurrent(el) {
    if (!window.fetch || !el.querySelector("[data-more]")) { return; }
    window.setTimeout(function () {
      if (document.hidden) { keepCurrent(el); return; }
      get(el.getAttribute("data-refresh"), function (html) {
        if (html === null) { keepCurrent(el); return; }        /* signed out, or the app is restarting: ask again */
        var next = document.createElement("div");
        next.innerHTML = html;
        if (next.textContent.trim() !== el.textContent.trim()) { el.innerHTML = html; }
        if (el.querySelector("[data-more]")) { keepCurrent(el); return; }
        var id = el.getAttribute("data-refresh-also"), old = id && document.getElementById(id);
        if (!old || old.contains(document.activeElement)) { return; }
        get(window.location.href, function (page) {
          var fresh = page && new DOMParser().parseFromString(page, "text/html").getElementById(id);
          if (fresh) { localTimes(fresh); old.innerHTML = fresh.innerHTML; }
        });
      });
    }, 10000);
  }

  document.addEventListener("DOMContentLoaded", function () {
    localTimes(document);
    var parts = document.querySelectorAll("[data-refresh]");
    for (var p = 0; p < parts.length; p++) { keepCurrent(parts[p]); }
    var controls = document.querySelectorAll("[data-appearance]");
    for (var i = 0; i < controls.length; i++) { controls[i].hidden = false; }
    var buttons = document.querySelectorAll("[data-theme-set]");
    for (var j = 0; j < buttons.length; j++) {
      buttons[j].addEventListener("click", function (ev) { choose(ev.currentTarget.getAttribute("data-theme-set")); });
    }
    paint();

    var menus = document.querySelectorAll("details.menu-d");
    for (var k = 0; k < menus.length; k++) {
      menus[k].addEventListener("toggle", function (ev) { if (ev.target.open) { closeMenus(ev.target); } });
    }
    document.addEventListener("click", function (ev) {
      var inside = ev.target.closest ? ev.target.closest("details.menu-d") : null;
      closeMenus(inside);
    });
    // Roving arrows (kit 0.4.1): inside a [data-roving] list, the arrow keys move between its links; Tab
    // still moves in reading order. Status uses it for each band of the stack.
    document.addEventListener("keydown", function (ev) {
      var keys = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
      if (!(ev.key in keys) || ev.altKey || ev.ctrlKey || ev.metaKey) { return; }
      var list = ev.target.closest ? ev.target.closest("[data-roving]") : null;
      if (!list || ev.target.tagName !== "A") { return; }
      var links = list.querySelectorAll("a[href]");
      for (var i = 0; i < links.length; i++) {
        if (links[i] === ev.target) {
          var next = links[i + keys[ev.key]];
          if (next) { next.focus(); ev.preventDefault(); }
          return;
        }
      }
    });
    var copies = window.navigator.clipboard ? document.querySelectorAll("[data-copy]") : [];
    for (var m = 0; m < copies.length; m++) {
      copies[m].hidden = false;
      copies[m].addEventListener("click", function (ev) {
        var b = ev.currentTarget, src = document.getElementById(b.getAttribute("data-copy"));
        if (!src || b.hasAttribute("data-copied")) { return; }
        window.navigator.clipboard.writeText(src.textContent.trim()).then(function () {
          var was = b.innerHTML;
          b.setAttribute("data-copied", "");
          b.setAttribute("aria-live", "polite");
          b.textContent = "Copied";
          window.setTimeout(function () { b.innerHTML = was; b.removeAttribute("data-copied"); }, 2000);
        }, function () { /* refused: the text can still be selected */ });
      });
    }
    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "Escape") { return; }
      var open = document.querySelector("details.menu-d[open]");
      if (!open) { return; }
      open.removeAttribute("open");
      var s = open.querySelector("summary");
      if (s) { s.focus(); }
    });
  });
})();
