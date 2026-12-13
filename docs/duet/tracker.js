/* Learnable Topic Tracker (Q-Matrix) Display for Personalized Language Tutor PWA.
 * Loads road_to_B1/<lang>/tracker.json (auto-exported by scripts/sheet_tools.py)
 * from Google Drive and renders Active Topics, Audit History, and B1 Roadmap.
 */
(function(root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TutorTracker = factory();
  }
})(typeof self !== "undefined" ? self : this, function() {
  "use strict";

  function parseSpokenPct(str) {
    var m = String(str || "").match(/\((\d+)%\)/);
    return m ? parseInt(m[1], 10) : null;
  }

  function pctClass(pct) {
    if (pct === null || pct === undefined || isNaN(pct)) return "pct-none";
    if (pct >= 80) return "pct-good";
    if (pct >= 55) return "pct-mid";
    return "pct-low";
  }

  function formatPctVal(v) {
    if (typeof v === "number" && !isNaN(v)) return Math.round(v * 100);
    return null;
  }

  function initTrackerUI(app) {
    var statusEl = document.getElementById("tracker-status");
    var refreshBtn = document.getElementById("tracker-refresh-btn");
    var summaryEl = document.getElementById("tracker-summary");
    var subtabsEl = document.getElementById("tracker-subtabs");
    var contentEl = document.getElementById("tracker-content");
    if (!statusEl || !contentEl) return;

    var trackerData = null;
    var activeSubtab = "active";
    var sortMode = "written";

    function renderSummary(activeSheet) {
      summaryEl.innerHTML = "";
      if (!activeSheet || !activeSheet.rows) {
        summaryEl.classList.add("hidden");
        return;
      }
      var coreRow = activeSheet.rows.find(function(r) { return String(r[0] || "").indexOf("Tier 1 High") !== -1; });
      if (!coreRow) {
        summaryEl.classList.add("hidden");
        return;
      }
      var wPct = formatPctVal(coreRow[5]);
      var tkPct = formatPctVal(coreRow[9]);
      var spStr = String(coreRow[12] || "\u2014");
      var spPct = parseSpokenPct(spStr);
      var flags = coreRow[11] || 0;

      var cards = [
        { label: "Written Core", val: (wPct !== null ? wPct + "%" : "\u2014"), sub: coreRow[3] + "/" + coreRow[4] + " opps", cls: pctClass(wPct) },
        { label: "Spoken Duet", val: (spPct !== null ? spPct + "%" : "\u2014"), sub: spStr.replace(/\s*\(\d+%\)/, ""), cls: pctClass(spPct) },
        { label: "2nd-Try Fix", val: (tkPct !== null ? tkPct + "%" : "\u2014"), sub: coreRow[7] + "/" + coreRow[8] + " fixed", cls: pctClass(tkPct) },
        { label: "? Flags", val: String(flags), sub: "unsure items", cls: "pct-mid" }
      ];
      cards.forEach(function(c) {
        var div = document.createElement("div");
        div.className = "tk-kpi";
        div.innerHTML = '<div class="tk-kpi-val ' + c.cls + '"></div><div class="tk-kpi-lbl"></div><div class="tk-kpi-sub"></div>';
        div.querySelector(".tk-kpi-val").textContent = c.val;
        div.querySelector(".tk-kpi-lbl").textContent = c.label;
        div.querySelector(".tk-kpi-sub").textContent = c.sub;
        summaryEl.appendChild(div);
      });
      summaryEl.classList.remove("hidden");
    }

    function renderActiveTopics(sheet) {
      contentEl.innerHTML = "";
      if (!sheet || !sheet.rows) {
        contentEl.innerHTML = '<div class="sub">No active topics data available.</div>';
        return;
      }

      var sortBar = document.createElement("div");
      sortBar.className = "row between";
      sortBar.style.marginBottom = "10px";
      sortBar.innerHTML = '<span class="sub">Sort weakest first:</span>';
      var sortBtns = document.createElement("div");
      sortBtns.className = "row";
      sortBtns.style.gap = "6px";
      [["written", "Written %"], ["spoken", "Spoken %"]].forEach(function(pair) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "filter-chip" + (sortMode === pair[0] ? " active" : "");
        b.textContent = pair[1];
        b.addEventListener("click", function() {
          sortMode = pair[0];
          renderCurrentSubtab();
        });
        sortBtns.appendChild(b);
      });
      sortBar.appendChild(sortBtns);
      contentEl.appendChild(sortBar);

      var rows = sheet.rows.filter(function(r) { return String(r[0] || "").indexOf("TOTAL") !== 0; });
      rows.sort(function(a, b) {
        var pa = String(a[2] || "").toLowerCase().indexOf("low") !== -1 ? 1 : 0;
        var pb = String(b[2] || "").toLowerCase().indexOf("low") !== -1 ? 1 : 0;
        if (pa !== pb) return pa - pb;
        if (sortMode === "spoken") {
          var sa = parseSpokenPct(a[12]);
          var sb = parseSpokenPct(b[12]);
          return (sa === null ? 999 : sa) - (sb === null ? 999 : sb);
        }
        var wa = formatPctVal(a[5]);
        var wb = formatPctVal(b[5]);
        return (wa === null ? 999 : wa) - (wb === null ? 999 : wb);
      });

      var cardsGrid = document.createElement("div");
      cardsGrid.className = "tk-cards-grid";
      rows.forEach(function(r) {
        var code = String(r[0] || "").replace(/^KC_/, "");
        var name = String(r[1] || "");
        var prio = String(r[2] || "High");
        var wPct = formatPctVal(r[5]);
        var spStr = String(r[12] || "\u2014");
        var spPct = parseSpokenPct(spStr);
        var tkStr = (typeof r[8] === "number" && r[8] > 0) ? (r[7] + "/" + r[8]) : "\u2014";
        var flags = r[11] || 0;
        var anki = String(r[13] || "");

        var card = document.createElement("div");
        card.className = "tk-card";
        card.innerHTML =
          '<div class="drill-item-top">' +
            '<span class="tk-code"></span>' +
            '<span class="badge-sm"></span>' +
          '</div>' +
          '<div class="tk-name"></div>' +
          '<div class="tk-bars">' +
            '<div class="tk-bar-row"><span class="tk-bar-lbl">Written</span><div class="tk-track"><div class="tk-fill"></div></div><span class="tk-bar-val"></span></div>' +
            '<div class="tk-bar-row"><span class="tk-bar-lbl">Spoken</span><div class="tk-track"><div class="tk-fill"></div></div><span class="tk-bar-val"></span></div>' +
          '</div>' +
          '<div class="tk-meta"></div>';

        card.querySelector(".tk-code").textContent = code;
        var bEl = card.querySelector(".badge-sm");
        var isLow = prio.toLowerCase().indexOf("low") !== -1;
        bEl.textContent = isLow ? "Polish" : "Core";
        bEl.className = "badge-sm " + (isLow ? "badge-done" : "badge-new");
        card.querySelector(".tk-name").textContent = name;

        var fills = card.querySelectorAll(".tk-fill");
        var vals = card.querySelectorAll(".tk-bar-val");
        fills[0].style.width = (wPct !== null ? wPct : 0) + "%";
        fills[0].className = "tk-fill " + pctClass(wPct);
        vals[0].textContent = wPct !== null ? (wPct + "% (" + r[3] + "/" + r[4] + ")") : "\u2014";

        fills[1].style.width = (spPct !== null ? spPct : 0) + "%";
        fills[1].className = "tk-fill " + pctClass(spPct);
        vals[1].textContent = spStr;

        var metaParts = ["2nd try: " + tkStr];
        if (flags > 0) metaParts.push("?: " + flags);
        if (anki && anki !== "\u2014") metaParts.push("Anki: " + anki);
        card.querySelector(".tk-meta").textContent = metaParts.join(" \u00b7 ");
        cardsGrid.appendChild(card);
      });
      contentEl.appendChild(cardsGrid);
    }

    function renderAudit(sheet) {
      contentEl.innerHTML = "";
      if (!sheet || !sheet.rows) {
        contentEl.innerHTML = '<div class="sub">No audit history found.</div>';
        return;
      }
      var aGrid = document.createElement("div");
      aGrid.className = "tk-cards-grid";
      sheet.rows.slice().reverse().forEach(function(r) {
        var mod = String(r[2] || "Written");
        var corePct = formatPctVal(r[4]);
        var card = document.createElement("div");
        card.className = "tk-card";
        card.innerHTML =
          '<div class="drill-item-top"><span class="tk-code"></span><span class="badge-sm"></span></div>' +
          '<div class="tk-name"></div>' +
          '<div class="tk-meta" style="margin-top:6px;"></div>' +
          '<div class="sub" style="margin-top:6px;line-height:1.45;"></div>';
        card.querySelector(".tk-code").textContent = String(r[0] || "");
        var bEl = card.querySelector(".badge-sm");
        bEl.textContent = mod + (corePct !== null ? (" \u00b7 " + corePct + "%") : "");
        bEl.className = "badge-sm " + (mod.toLowerCase() === "spoken" ? "badge-new" : "badge-due");
        card.querySelector(".tk-name").textContent = String(r[1] || "");
        card.querySelector(".tk-meta").textContent = "Opps: " + r[3] + " \u00b7 Bottleneck: " + String(r[8] || "\u2014").replace(/KC_/g, "");
        card.querySelector(".sub").textContent = String(r[9] || "").replace(/KC_/g, "");
        aGrid.appendChild(card);
      });
      contentEl.appendChild(aGrid);
    }

    function renderRoadmap(sheet) {
      contentEl.innerHTML = "";
      if (!sheet || !sheet.rows) {
        contentEl.innerHTML = '<div class="sub">No roadmap rows found.</div>';
        return;
      }
      var rGrid = document.createElement("div");
      rGrid.className = "tk-cards-grid";
      sheet.rows.forEach(function(r) {
        var card = document.createElement("div");
        card.className = "tk-card";
        card.innerHTML =
          '<div class="drill-item-top"><span class="tk-code"></span><span class="badge-sm badge-done"></span></div>' +
          '<div class="tk-name"></div>' +
          '<div class="sub" style="margin-top:5px;font-style:italic;"></div>';
        card.querySelector(".tk-code").textContent = String(r[0] || "").replace(/^KC_/, "");
        card.querySelector(".badge-sm").textContent = String(r[2] || "planned");
        card.querySelector(".tk-name").textContent = String(r[1] || "");
        card.querySelector(".sub").textContent = String(r[4] || "");
        rGrid.appendChild(card);
      });
      contentEl.appendChild(rGrid);
    }

    function renderCurrentSubtab() {
      if (!trackerData || !trackerData.sheets) return;
      Array.prototype.forEach.call(subtabsEl.querySelectorAll("[data-tk-tab]"), function(btn) {
        btn.classList.toggle("active", btn.getAttribute("data-tk-tab") === activeSubtab);
      });
      if (activeSubtab === "active") renderActiveTopics(trackerData.sheets.active);
      else if (activeSubtab === "audit") renderAudit(trackerData.sheets.audit);
      else if (activeSubtab === "roadmap") renderRoadmap(trackerData.sheets.roadmap);
    }

    subtabsEl.addEventListener("click", function(ev) {
      var btn = ev.target.closest("[data-tk-tab]");
      if (!btn) return;
      activeSubtab = btn.getAttribute("data-tk-tab");
      renderCurrentSubtab();
    });

    async function refreshTracker() {
      if (!app.isConnected()) {
        statusEl.textContent = "Click 'Sign in to Drive' in the top bar to view road_to_B1/" + app.getLang() + "/tracker.json.";
        return;
      }
      statusEl.textContent = "Loading Learnable Topic Tracker from road_to_B1/" + app.getLang() + "/tracker.json...";
      try {
        var langId = await app.getLangFolderId();
        var q = "'" + langId + "' in parents and name = 'tracker.json' and trashed = false";
        var resp = await app.driveFetch("https://www.googleapis.com/drive/v3/files?q=" + encodeURIComponent(q) + "&fields=files(id,name,modifiedTime)&pageSize=5");
        var data = await resp.json();
        if (!data.files || !data.files.length) {
          statusEl.textContent = "No tracker.json found in road_to_B1/" + app.getLang() + "/ yet. Run: python3 scripts/sheet_tools.py export-json road_to_B1/" + app.getLang() + "/qmatrix.xlsx";
          return;
        }
        var f = data.files[0];
        var dl = await app.driveFetch("https://www.googleapis.com/drive/v3/files/" + encodeURIComponent(f.id) + "?alt=media");
        trackerData = await dl.json();
        statusEl.textContent = "Updated " + (trackerData.exported_at || (f.modifiedTime || "").slice(0, 16).replace("T", " "));
        renderSummary(trackerData.sheets && trackerData.sheets.active);
        subtabsEl.classList.remove("hidden");
        renderCurrentSubtab();
      } catch (err) {
        statusEl.textContent = "Error loading tracker: " + err.message;
      }
    }

    refreshBtn.addEventListener("click", refreshTracker);
    app.onDriveReady(refreshTracker);
    return { refresh: refreshTracker };
  }

  return {
    parseSpokenPct: parseSpokenPct,
    formatPctVal: formatPctVal,
    initTrackerUI: initTrackerUI
  };
});
