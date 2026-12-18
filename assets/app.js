/* Property Tax History – Town of Middletown, RI
   Static site: all search runs in the browser from data/parcels.json. */
(function () {
  "use strict";

  var PAGE_SIZE = 25;
  // First year of each revaluation cycle (tax roll year). Marked with * on parcel pages.
  var REVAL_YEARS = [2015, 2018, 2021, 2024];
  var DATA = null;      // { years: [...], parcels: [...] }
  var INDEX = [];       // [{p, hay, street, num, unit}]
  var BY_ACCT = {};
  var BY_PL = {};

  // Street suffixes: full word or abbreviation -> one canonical form, applied to data and query alike
  var SUFFIX = {
    AVENUE: "AVE", AV: "AVE", ROAD: "RD", DRIVE: "DR", LANE: "LN", STREET: "ST",
    TERRACE: "TER", TERR: "TER", COURT: "CT", PARK: "PK", CIRCLE: "CIR", PLACE: "PL",
    BOULEVARD: "BLVD", HIGHWAY: "HWY", TRAIL: "TR", TRL: "TR", CENTER: "CTR", CENTRE: "CTR",
    NORTH: "N", SOUTH: "S", EAST: "E", WEST: "W", MOUNT: "MT", SAINT: "ST"
  };

  var $ = function (id) { return document.getElementById(id); };
  var fmtMoney0 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
  var fmtMoney2 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2 });
  var fmtInt = new Intl.NumberFormat("en-US");

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function canon(s) {
    return String(s || "").toUpperCase()
      .replace(/['’.]/g, "")
      .replace(/[^A-Z0-9#/&-]+/g, " ")
      .trim().split(/\s+/)
      .map(function (w) { return SUFFIX[w] || w; })
      .join(" ");
  }

  function titleCase(s) {
    // Keep addresses/owners readable but don't mangle things like "LLC", "II", "#2B"
    return String(s || "").toLowerCase().replace(/\b([a-z])([a-z']*)/g, function (m, a, b) {
      var w = (a + b).toUpperCase();
      if (/^(LLC|LP|LLP|INC|II|III|IV|ETAL|ET|AL|USA|RI|PO|TR|NW|NE|SW|SE|LTD|DBA|TRS)$/.test(w)) return w;
      return a.toUpperCase() + b;
    });
  }

  function parseStreet(addr) {
    // "63 MORRISON AVE", "377+381 THIRD BEACH RD", "6-A MARSHALL LN" -> number + street name
    var m = /^(\d+)\S*\s+(.*)$/.exec(addr || "");
    if (!m) return { num: Infinity, street: addr || "~", unit: "" };
    return { num: parseInt(m[1], 10), street: m[2], unit: "" };
  }

  function buildIndex() {
    DATA.parcels.forEach(function (row) {
      var p = { acct: row[0], name: row[1], street: row[2], plat: row[3], lot: row[4], assess: row[5], tax: row[6],
                use: row[7] || [] };
      p.id = p.acct || (p.plat + "-" + p.lot);   // parcels added after 2023 have no account # in the tax roll
      var s = parseStreet(p.street);
      var hay = " " + canon(p.name) + " " + canon(p.street) + " " + p.acct + " " + p.acct.replace(/-/g, "") +
                " " + p.plat + "/" + p.lot + " ";
      var item = { p: p, hay: hay, street: s.street || "~", num: s.num, unit: s.unit };
      INDEX.push(item);
      BY_ACCT[p.id.toUpperCase()] = p;
      BY_PL[(p.plat + "/" + p.lot).toUpperCase()] = p;
    });
    INDEX.sort(function (a, b) {
      if (a.street !== b.street) return a.street < b.street ? -1 : 1;
      if (a.num !== b.num) return a.num - b.num;
      return a.p.street < b.p.street ? -1 : a.p.street > b.p.street ? 1 : 0;
    });
  }

  function search(q) {
    var raw = String(q || "").trim();
    if (!raw) return [];
    // plat/lot like 114/200 or "plat 114 lot 200"
    var pl = /^\s*(?:plat\s*)?([0-9A-Za-z]+)\s*(?:\/|\s+lot\s+)\s*([0-9A-Za-z-]+)\s*$/i.exec(raw);
    if (pl) {
      var hit = BY_PL[(pl[1] + "/" + pl[2]).toUpperCase()];
      if (hit) return INDEX.filter(function (i) { return i.p === hit; });
    }
    var tokens = canon(raw).split(" ").filter(Boolean);
    return INDEX.filter(function (i) {
      for (var t = 0; t < tokens.length; t++) {
        var tok = tokens[t];
        if (i.hay.indexOf(" " + tok) === -1 && i.hay.indexOf(" " + tok.replace(/-/g, "")) === -1) return false;
      }
      return true;
    });
  }

  function latest(p) {
    for (var i = DATA.years.length - 1; i >= 0; i--) {
      if (p.assess[i] != null) return { year: DATA.years[i], assess: p.assess[i], tax: p.tax[i], use: p.use[i] };
    }
    return null;
  }

  // "27 RES 1-family / 04 Combination" -> readable text; code kept up front as the Assessor uses it
  function useText(u) {
    return String(u || "").split(" / ").map(function (part) {
      var m = /^(\S+)\s+(.*)$/.exec(part);
      return m ? m[1] + " \u2013 " + m[2] : part;
    }).join("; ");
  }

  function addrOf(p) { return p.street ? titleCase(p.street) : "Address unavailable"; }

  // ---------- routing ----------
  function params() { return new URLSearchParams(location.search); }

  function go(qs, replace) {
    var url = location.pathname + (qs ? "?" + qs : "");
    history[replace ? "replaceState" : "pushState"](null, "", url);
    route(true);
  }

  function route(moveFocus) {
    var pr = params();
    if (pr.get("plat") && pr.get("lot") && !pr.get("acct")) {
      var hit = BY_PL[(pr.get("plat") + "/" + pr.get("lot")).toUpperCase()];
      if (hit) { history.replaceState(null, "", location.pathname + "?acct=" + encodeURIComponent(hit.id)); return route(moveFocus); }
    }
    var acct = pr.get("acct");
    if (acct) return showParcel(acct.toUpperCase(), moveFocus);
    showSearch(pr.get("q") || "", parseInt(pr.get("page") || "1", 10) || 1, moveFocus);
  }

  // ---------- views ----------
  function showSearch(q, page, moveFocus) {
    $("parcel-view").hidden = true;
    $("search-view").hidden = false;
    document.title = "Property Tax History | Town of Middletown, RI";
    $("q").value = q;
    var res = search(q);
    var status = $("status"), out = $("results");
    if (!q) {
      status.textContent = fmtInt.format(DATA.parcels.length) + " parcels on file, " +
        DATA.years[0] + "–" + DATA.years[DATA.years.length - 1] + ".";
      out.innerHTML = "";
      return;
    }
    if (!res.length) {
      status.textContent = "No properties match “" + q + "”.";
      out.innerHTML = '<p class="muted">Try fewer words, just the street name, or the owner’s last name. ' +
        "Abbreviations such as Ave and Rd work either way.</p>";
      return;
    }
    var pages = Math.ceil(res.length / PAGE_SIZE);
    page = Math.min(Math.max(page, 1), pages);
    var start = (page - 1) * PAGE_SIZE, slice = res.slice(start, start + PAGE_SIZE);
    status.textContent = fmtInt.format(res.length) + (res.length === 1 ? " property" : " properties") +
      " found" + (pages > 1 ? " — showing " + (start + 1) + "–" + (start + slice.length) : "") + ".";
    var ly = DATA.years[DATA.years.length - 1];
    var rows = slice.map(function (i) {
      var p = i.p, l = latest(p), href = "?acct=" + encodeURIComponent(p.id);
      return "<tr>" +
        '<td data-label="Address"><a href="' + href + '" data-acct="' + esc(p.id) + '">' + esc(addrOf(p)) + "</a></td>" +
        '<td data-label="Owner">' + esc(titleCase(p.name)) + "</td>" +
        '<td data-label="Plat / Lot">' + esc(p.plat) + " / " + esc(p.lot) + "</td>" +
        '<td data-label="Account #">' + (p.acct ? esc(p.acct) : '<span class="muted">\u2014</span>') + "</td>" +
        '<td data-label="Assessment" class="num">' + (l ? fmtMoney0.format(l.assess) + (l.year !== ly ? ' <span class="muted">(' + l.year + ")</span>" : "") : "—") + "</td>" +
        "</tr>";
    }).join("");
    out.innerHTML =
      '<div class="table-wrap"><table class="results">' +
      '<caption class="visually-hidden">Search results</caption>' +
      '<thead><tr><th scope="col">Address</th><th scope="col">Owner</th><th scope="col">Plat / Lot</th>' +
      '<th scope="col">Account #</th><th scope="col" class="num">' + ly + " Assessment</th></tr></thead>" +
      "<tbody>" + rows + "</tbody></table></div>" +
      (pages > 1 ?
        '<nav class="pager" aria-label="Results pages">' +
        '<button type="button" class="secondary" data-page="' + (page - 1) + '"' + (page <= 1 ? " disabled" : "") + ">← Previous</button>" +
        "<span>Page " + page + " of " + pages + "</span>" +
        '<button type="button" class="secondary" data-page="' + (page + 1) + '"' + (page >= pages ? " disabled" : "") + ">Next →</button>" +
        "</nav>" : "");
    if (moveFocus && page > 1) status.focus();
  }

  function showParcel(acct, moveFocus) {
    var p = BY_ACCT[acct], view = $("parcel-view");
    $("search-view").hidden = true;
    view.hidden = false;
    var lastQ = sessionStorageGet("lastSearch");
    var back = '<a class="back" href="./' + (lastQ ? "?" + esc(lastQ) : "") + '" data-back>← Back to search</a>';
    if (!p) {
      document.title = "Not found | Property Tax History";
      view.innerHTML = back + '<h1 id="parcel-heading" tabindex="-1">Property not found</h1>' +
        "<p>No property on file has account number " + esc(acct) + ".</p>";
      if (moveFocus) $("parcel-heading").focus();
      return;
    }
    document.title = addrOf(p) + " | Property Tax History";
    var l = latest(p);
    var first = p.assess.findIndex(function (v, i) { return v != null || p.tax[i] != null; });
    var rows = [];
    for (var i = DATA.years.length - 1; i >= Math.max(first, 0); i--) {
      var a = p.assess[i], t = p.tax[i], prevT = i > 0 ? p.tax[i - 1] : null, chg = "";
      if (t != null && prevT != null && i > first) {
        var d = t - prevT, pct = prevT ? (d / prevT) * 100 : 0;
        if (Math.abs(d) < 0.005) chg = '<span class="muted">No change</span>';
        else chg = '<span class="' + (d > 0 ? "change-up" : "change-down") + '">' +
          (d > 0 ? "+" : "−") + fmtMoney2.format(Math.abs(d)) + " (" + (d > 0 ? "+" : "−") + Math.abs(pct).toFixed(1) + "%)</span>";
      }
      var yr = DATA.years[i], reval = REVAL_YEARS.indexOf(yr) !== -1;
      rows.push("<tr><th scope=\"row\">" + yr +
        (reval ? '<span aria-hidden="true">*</span><span class="visually-hidden"> (first year of revaluation cycle)</span>' : "") + "</th>" +
        "<td>" + (p.use[i] ? esc(useText(p.use[i])) : '<span class="muted">\u2014</span>') + "</td>" +
        '<td class="num">' + (a != null ? fmtMoney0.format(a) : '<span class="muted">—</span>') + "</td>" +
        '<td class="num">' + (t != null ? fmtMoney2.format(t) : '<span class="muted">—</span>') + "</td>" +
        '<td class="num">' + chg + "</td></tr>");
    }
    view.innerHTML = back +
      '<h1 id="parcel-heading" tabindex="-1">' + esc(addrOf(p)) + "</h1>" +
      '<dl class="facts">' +
      "<div><dt>Owner</dt><dd>" + esc(titleCase(p.name)) + "</dd></div>" +
      (p.acct ? "<div><dt>Account #</dt><dd>" + esc(p.acct) + "</dd></div>" : "") +
      "<div><dt>Plat / Lot</dt><dd>" + esc(p.plat) + " / " + esc(p.lot) + "</dd></div>" +
      (l ? "<div><dt>" + l.year + " Assessment</dt><dd>" + fmtMoney0.format(l.assess) + "</dd></div>" +
           "<div><dt>" + l.year + " Gross Tax</dt><dd>" + (l.tax != null ? fmtMoney2.format(l.tax) : "—") + "</dd></div>" +
           (l.use ? "<div><dt>" + l.year + " Use Code</dt><dd>" + esc(useText(l.use)) + "</dd></div>" : "") : "") +
      "</dl>" +
      (!p.street ? '<p class="note">The street address for this parcel is missing from the records. Contact the Tax Assessor’s Office if you need it.</p>' : "") +
      '<p class="muted">Owner shown is from the most recent tax roll on file. Earlier years may reflect a previous owner.</p>' +
      '<div class="table-wrap"><table>' +
      "<caption>Assessment and gross tax by year</caption>" +
      '<thead><tr><th scope="col">Year</th><th scope="col">Use Code</th><th scope="col" class="num">Assessment</th>' +
      '<th scope="col" class="num">Gross Tax</th><th scope="col" class="num">Change in Tax</th></tr></thead>' +
      "<tbody>" + rows.join("") + "</tbody></table></div>" +
      '<p class="hint footnote">* Denotes first year of revaluation cycle</p>';
    if (moveFocus) $("parcel-heading").focus();
  }

  function sessionStorageGet(k) { try { return sessionStorage.getItem(k); } catch (e) { return null; } }
  function sessionStorageSet(k, v) { try { sessionStorage.setItem(k, v); } catch (e) { /* ignore */ } }

  // ---------- events ----------
  function wire() {
    $("search-form").addEventListener("submit", function (e) {
      e.preventDefault();
      var q = $("q").value.trim();
      var qs = q ? "q=" + encodeURIComponent(q) : "";
      sessionStorageSet("lastSearch", qs);
      go(qs);
    });
    $("results").addEventListener("click", function (e) {
      var b = e.target.closest("button[data-page]");
      if (b) {
        var q = $("q").value.trim();
        var qs = "q=" + encodeURIComponent(q) + "&page=" + b.getAttribute("data-page");
        sessionStorageSet("lastSearch", qs);
        go(qs);
        return;
      }
      var a = e.target.closest("a[data-acct]");
      if (a && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.button === 0) {
        e.preventDefault();
        go("acct=" + encodeURIComponent(a.getAttribute("data-acct")));
      }
    });
    $("parcel-view").addEventListener("click", function (e) {
      var a = e.target.closest("a[data-back]");
      if (a && !e.ctrlKey && !e.metaKey && e.button === 0) {
        e.preventDefault();
        go(sessionStorageGet("lastSearch") || "");
        $("q").focus();
      }
    });
    window.addEventListener("popstate", function () { route(false); });
  }

  function init() {
    $("status").textContent = "Loading property records…";
    fetch("data/parcels.json", { cache: "no-cache" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) {
        DATA = d;
        buildIndex();
        $("built").textContent = "Records cover " + d.years[0] + "–" + d.years[d.years.length - 1] + ". Last updated " +
          new Date(d.built + "T12:00:00").toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" }) + ".";
        wire();
        var qs = location.search.replace(/^\?/, "");
        if (params().get("q")) sessionStorageSet("lastSearch", qs);
        route(false);
      })
      .catch(function () {
        $("status").textContent = "Property records could not be loaded. Please refresh the page or try again later.";
      });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
