/* Learnable Topic Tracker (Q-Matrix) Display for Personalized Language Tutor PWA.
 * Loads road_to_B1/<lang>/tracker.json (auto-exported by scripts/sheet_tools.py)
 * from Google Drive and renders:
 *   - Overview: Last 7 Days Achievements Report + Interactive Skill Improvement Line Graph
 *   - Active Topics (Written & Spoken bars)
 *   - Audit Log
 *   - B1 Roadmap
 */
(function(root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TutorTracker = factory();
  }
})(typeof self !== "undefined" ? self : this, function() {
  "use strict";

  var CHART_COLORS = [
    "#2563eb", // blue
    "#16a34a", // green
    "#d97706", // amber
    "#9333ea", // purple
    "#dc2626", // red
    "#0891b2", // cyan
    "#db2777", // pink
    "#4f46e5", // indigo
    "#65a30d", // lime
    "#ea580c"  // orange
  ];

  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function escapeHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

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

  function parseDatePrefix(str) {
    var m = String(str || "").match(/(\d{4})-(\d{2})-(\d{2})/);
    if (!m) return null;
    var y = parseInt(m[1], 10);
    var mo = parseInt(m[2], 10) - 1;
    var d = parseInt(m[3], 10);
    var dt = new Date(Date.UTC(y, mo, d));
    return {
      iso: m[1] + "-" + m[2] + "-" + m[3],
      ms: dt.getTime(),
      shortLabel: MONTHS[mo] + " " + d
    };
  }

  function shortAxisLabel(header, dateInfo) {
    var h = String(header || "");
    var tagM = h.match(/\(([^)]+)\)/);
    if (!dateInfo) return h.slice(0, 12);
    if (tagM) {
      var tag = tagM[1].trim();
      if (/^\d{2}:\d{2}$/.test(tag)) return dateInfo.shortLabel;
      if (tag.length <= 9) return dateInfo.shortLabel + " " + tag;
    }
    return dateInfo.shortLabel;
  }

  /* Build chart-ready time series for either "written" or "spoken" from KC Trend (Matrix) + Audit History. */
  function buildTrendSeries(trendSheet, auditSheet, modality) {
    var isSpoken = String(modality || "written").toLowerCase() === "spoken";
    var headers = (trendSheet && trendSheet.headers) || [];
    var rows = (trendSheet && trendSheet.rows) || [];

    var cols = [];
    for (var c = 3; c < headers.length; c++) {
      var h = String(headers[c] || "");
      if (!/^\d{4}-\d{2}-\d{2}/.test(h)) continue;
      var colIsSpoken = /spoken|duet/i.test(h);
      if (colIsSpoken !== isSpoken) continue;
      var dInfo = parseDatePrefix(h);
      cols.push({
        idx: c,
        header: h,
        iso: dInfo ? dInfo.iso : h,
        ms: dInfo ? dInfo.ms : 0,
        label: shortAxisLabel(h, dInfo)
      });
    }

    var series = [];
    rows.forEach(function(r, rIdx) {
      var code = String(r[0] || "").trim();
      if (!code || code.indexOf("TOTAL") === 0) return;
      var prio = String(r[2] || "High");
      var points = cols.map(function(col) {
        return formatPctVal(r[col.idx]);
      });
      var valid = points.filter(function(p) { return p !== null; });
      if (!valid.length) return;
      var firstVal = valid[0];
      var lastVal = valid[valid.length - 1];
      var minVal = Math.min.apply(null, valid);
      var maxVal = Math.max.apply(null, valid);
      var delta = valid.length >= 2 ? (lastVal - firstVal) : 0;
      series.push({
        code: code,
        shortCode: code.replace(/^KC_/, ""),
        name: String(r[1] || code),
        priority: prio,
        isLow: prio.toLowerCase().indexOf("low") !== -1,
        color: CHART_COLORS[series.length % CHART_COLORS.length],
        points: points,
        first: firstVal,
        latest: lastVal,
        delta: delta,
        range: maxVal - minVal,
        absDelta: Math.abs(delta),
        rowIdx: rIdx
      });
    });

    // Overall Core (Tier 1 High) trajectory from Audit History matched to column dates
    var auditRows = (auditSheet && auditSheet.rows) || [];
    var auditByMod = auditRows.filter(function(ar) {
      return (String(ar[2] || "Written").toLowerCase() === "spoken") === isSpoken;
    });
    var corePoints = cols.map(function(col) {
      // Match last audit entry on that date (or exact timestamp prefix)
      var exact = null;
      var sameDay = null;
      auditByMod.forEach(function(ar) {
        var ts = String(ar[0] || "");
        if (ts.slice(0, 10) === col.iso) {
          sameDay = formatPctVal(ar[4]);
          var hm = col.header.match(/\((\d{2}:\d{2})\)/);
          if (hm && ts.indexOf(hm[1]) !== -1) exact = formatPctVal(ar[4]);
        }
      });
      return exact !== null ? exact : sameDay;
    });

    // Pick default Focus 5: prioritize Tier 1 High skills with strongest trajectory range or active focus (<85%)
    var highSeries = series.filter(function(s) { return !s.isLow; });
    var ranked = highSeries.slice().sort(function(a, b) {
      var scoreA = a.range + (a.latest < 85 ? 25 : 0) + (a.points.filter(function(p) { return p !== null; }).length >= 2 ? 10 : 0);
      var scoreB = b.range + (b.latest < 85 ? 25 : 0) + (b.points.filter(function(p) { return p !== null; }).length >= 2 ? 10 : 0);
      return scoreB - scoreA;
    });
    var defaultSelected = ranked.slice(0, 5).map(function(s) { return s.code; });

    return {
      modality: isSpoken ? "spoken" : "written",
      cols: cols,
      series: series,
      corePoints: corePoints,
      defaultSelected: defaultSelected
    };
  }

  /* Compute the Last 7 Days Achievements Report from tracker.json sheets. */
  function computeWeeklyReport(trackerData, nowMs) {
    var sheets = (trackerData && trackerData.sheets) || {};
    var auditRows = (sheets.audit && sheets.audit.rows) || [];
    var trendSheet = sheets.trend || { headers: [], rows: [] };
    var DAY_MS = 86400000;

    // Determine reference end date (use nowMs, or fall back to latest audit date if >7d stale)
    var latestAuditMs = 0;
    auditRows.forEach(function(r) {
      var d = parseDatePrefix(r[0]);
      if (d && d.ms > latestAuditMs) latestAuditMs = d.ms;
    });
    var refEndMs = typeof nowMs === "number" && !isNaN(nowMs) ? nowMs : Date.now();
    // Normalize refEndMs to UTC day start
    var endDateObj = new Date(refEndMs);
    var endDayMs = Date.UTC(endDateObj.getUTCFullYear(), endDateObj.getUTCMonth(), endDateObj.getUTCDate());
    if (latestAuditMs > 0 && endDayMs - latestAuditMs > 7 * DAY_MS) {
      endDayMs = latestAuditMs;
    }
    var startDayMs = endDayMs - 6 * DAY_MS;

    var startInfo = parseDatePrefix(new Date(startDayMs).toISOString());
    var endInfo = parseDatePrefix(new Date(endDayMs).toISOString());
    var windowLabel = (startInfo ? startInfo.shortLabel : "") + " \u2013 " + (endInfo ? endInfo.shortLabel : "");

    var weekAudits = [];
    var prevWrittenOpps = null;
    var latestWrittenOpps = null;
    var spokenOppsWeek = 0;
    var spokenPcts = [];
    var writtenSessions = 0;
    var spokenSessions = 0;

    auditRows.forEach(function(r) {
      var d = parseDatePrefix(r[0]);
      if (!d) return;
      var mod = String(r[2] || "Written").toLowerCase();
      var opps = typeof r[3] === "number" ? r[3] : parseInt(r[3], 10) || 0;
      if (d.ms < startDayMs) {
        if (mod !== "spoken" && opps > 0) prevWrittenOpps = opps;
        return;
      }
      if (d.ms <= endDayMs + DAY_MS) {
        weekAudits.push({
          date: d.shortLabel,
          iso: d.iso,
          ts: String(r[0] || ""),
          batch: String(r[1] || ""),
          modality: mod === "spoken" ? "Spoken" : "Written",
          opps: opps,
          corePct: formatPctVal(r[4]),
          highlights: String(r[9] || "").replace(/KC_/g, "")
        });
        if (mod === "spoken") {
          spokenSessions += 1;
          spokenOppsWeek += opps;
          var sp = formatPctVal(r[4]);
          if (sp !== null) spokenPcts.push(sp);
        } else {
          writtenSessions += 1;
          if (opps > 0) latestWrittenOpps = opps;
        }
      }
    });

    var writtenOppsGained = (latestWrittenOpps !== null && prevWrittenOpps !== null)
      ? Math.max(0, latestWrittenOpps - prevWrittenOpps)
      : (latestWrittenOpps || 0);

    // Compute per-topic gains over the 7-day window from KC Trend (Matrix)
    var headers = trendSheet.headers || [];
    var rows = trendSheet.rows || [];
    var movers = [];

    ["written", "spoken"].forEach(function(modName) {
      var wantSpoken = modName === "spoken";
      var inWinCols = [];
      var preWinCol = null;
      for (var c = 3; c < headers.length; c++) {
        var h = String(headers[c] || "");
        var d = parseDatePrefix(h);
        if (!d) continue;
        if (/spoken|duet/i.test(h) !== wantSpoken) continue;
        if (d.ms < startDayMs) preWinCol = c;
        else if (d.ms <= endDayMs + DAY_MS) inWinCols.push(c);
      }
      if (!inWinCols.length) return;
      var endCol = inWinCols[inWinCols.length - 1];
      // Baseline: prefer first column inside the week if >=2 columns exist (shows intra-week jump!), else pre-week baseline
      var startCol = inWinCols.length >= 2 ? inWinCols[0] : preWinCol;
      if (startCol === null) return;

      rows.forEach(function(r) {
        var code = String(r[0] || "").trim();
        if (!code || code.indexOf("TOTAL") === 0) return;
        if (String(r[2] || "").toLowerCase().indexOf("low") !== -1) return;
        var vEnd = formatPctVal(r[endCol]);
        var vStart = formatPctVal(r[startCol]);
        if (vEnd === null || vStart === null) return;
        var delta = vEnd - vStart;
        if (delta !== 0) {
          movers.push({
            code: code,
            shortCode: code.replace(/^KC_/, ""),
            name: String(r[1] || code),
            modality: wantSpoken ? "Spoken" : "Written",
            from: vStart,
            to: vEnd,
            delta: delta
          });
        }
      });
    });

    movers.sort(function(a, b) { return b.delta - a.delta; });
    var topGain = movers.length && movers[0].delta > 0 ? movers[0] : null;
    var spokenJump = spokenPcts.length >= 2
      ? { from: spokenPcts[0], to: spokenPcts[spokenPcts.length - 1], delta: spokenPcts[spokenPcts.length - 1] - spokenPcts[0] }
      : null;

    return {
      windowLabel: windowLabel,
      sessionCount: weekAudits.length,
      writtenSessions: writtenSessions,
      spokenSessions: spokenSessions,
      writtenOppsGained: writtenOppsGained,
      spokenOppsWeek: spokenOppsWeek,
      spokenJump: spokenJump,
      topGain: topGain,
      movers: movers,
      milestones: weekAudits.slice().reverse()
    };
  }

  /* Render crisp responsive SVG line chart with target line, gridlines, and hover points. */
  function renderLineChartSvg(trendModel, selectedCodes) {
    var W = 640;
    var H = 236;
    var padL = 38;
    var padR = 18;
    var padT = 16;
    var padB = 34;
    var plotW = W - padL - padR;
    var plotH = H - padT - padB;
    var cols = trendModel.cols || [];

    if (!cols.length) {
      return '<div class="sub" style="padding:20px;text-align:center;">Not enough dated sessions yet for a trend graph.</div>';
    }

    function xFor(idx) {
      if (cols.length === 1) return padL + plotW / 2;
      return padL + (idx / (cols.length - 1)) * plotW;
    }
    function yFor(pct) {
      var clamped = Math.max(0, Math.min(100, pct));
      return padT + ((100 - clamped) / 100) * plotH;
    }

    var svg = [];
    svg.push('<svg class="tk-chart-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Skill improvement over time line graph">');

    // Horizontal gridlines (0, 25, 50, 75, 100)
    [0, 25, 50, 75, 100].forEach(function(pct) {
      var y = yFor(pct).toFixed(1);
      svg.push('<line x1="' + padL + '" y1="' + y + '" x2="' + (W - padR) + '" y2="' + y + '" stroke="var(--border)" stroke-width="1" />');
      svg.push('<text x="' + (padL - 7) + '" y="' + (parseFloat(y) + 3.5).toFixed(1) + '" text-anchor="end" font-size="10.5" fill="var(--muted)">' + pct + '%</text>');
    });

    // Subtle 80% Mastery Target line
    var y80 = yFor(80).toFixed(1);
    svg.push('<line x1="' + padL + '" y1="' + y80 + '" x2="' + (W - padR) + '" y2="' + y80 + '" stroke="var(--green)" stroke-opacity="0.45" stroke-width="1.25" stroke-dasharray="4 4" />');
    svg.push('<text x="' + (W - padR - 4) + '" y="' + (parseFloat(y80) - 6).toFixed(1) + '" text-anchor="end" font-size="9.5" font-weight="600" fill="var(--green-text)" paint-order="stroke" stroke="var(--card)" stroke-width="3">80% target</text>');

    // X-axis date labels
    var maxLabels = cols.length <= 7 ? cols.length : 6;
    var step = Math.max(1, Math.ceil(cols.length / maxLabels));
    cols.forEach(function(col, idx) {
      var show = (idx === 0) || (idx === cols.length - 1) || (idx % step === 0);
      if (!show) return;
      var x = xFor(idx).toFixed(1);
      svg.push('<text x="' + x + '" y="' + (H - 10) + '" text-anchor="middle" font-size="10.5" fill="var(--muted)">' + escapeHtml(col.label) + '</text>');
    });

    // Overall Core dashed reference line (if >=2 valid points)
    var corePts = [];
    (trendModel.corePoints || []).forEach(function(pct, idx) {
      if (pct !== null && pct !== undefined) corePts.push({ x: xFor(idx), y: yFor(pct), pct: pct, idx: idx });
    });
    if (corePts.length >= 2) {
      var corePath = corePts.map(function(p) { return p.x.toFixed(1) + "," + p.y.toFixed(1); }).join(" ");
      svg.push('<polyline fill="none" stroke="var(--text)" stroke-opacity="0.35" stroke-width="2" stroke-dasharray="5 4" points="' + corePath + '" />');
    }

    // Selected skill polylines + interactive dots
    var selSet = {};
    (selectedCodes || []).forEach(function(c) { selSet[c] = true; });
    trendModel.series.forEach(function(s) {
      if (!selSet[s.code]) return;
      var pts = [];
      s.points.forEach(function(pct, idx) {
        if (pct !== null && pct !== undefined) {
          pts.push({ x: xFor(idx), y: yFor(pct), pct: pct, idx: idx, col: cols[idx] });
        }
      });
      if (!pts.length) return;
      if (pts.length >= 2) {
        var pathStr = pts.map(function(p) { return p.x.toFixed(1) + "," + p.y.toFixed(1); }).join(" ");
        svg.push('<polyline fill="none" stroke="' + s.color + '" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="' + pathStr + '" />');
      }
      pts.forEach(function(p) {
        var info = s.shortCode + " (" + p.col.label + "): " + p.pct + "%";
        svg.push(
          '<circle class="tk-pt" cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="4.2" fill="var(--card)" stroke="' + s.color + '" stroke-width="2.2" data-tip="' + escapeHtml(info) + '" style="cursor:pointer;">' +
            '<title>' + escapeHtml(info) + '</title>' +
          '</circle>'
        );
      });
    });

    svg.push("</svg>");
    return svg.join("");
  }

  function initTrackerUI(app) {
    var statusEl = document.getElementById("tracker-status");
    var refreshBtn = document.getElementById("tracker-refresh-btn");
    var summaryEl = document.getElementById("tracker-summary");
    var subtabsEl = document.getElementById("tracker-subtabs");
    var contentEl = document.getElementById("tracker-content");
    if (!statusEl || !contentEl) return;

    var trackerData = null;
    var activeSubtab = "overview";
    var sortMode = "written";
    var chartModality = "written";
    var selectedChartCodes = { written: null, spoken: null };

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

    function renderOverview() {
      contentEl.innerHTML = "";
      var stack = document.createElement("div");
      stack.className = "tk-stack";

      // 1. Skill Improvement Line Graph
      var trendSheet = trackerData.sheets && trackerData.sheets.trend;
      var auditSheet = trackerData.sheets && trackerData.sheets.audit;
      var model = buildTrendSeries(trendSheet, auditSheet, chartModality);
      if (!selectedChartCodes[chartModality]) {
        selectedChartCodes[chartModality] = model.defaultSelected.slice();
      }
      var activeCodes = selectedChartCodes[chartModality];

      var chartSec = document.createElement("div");
      chartSec.className = "tk-section";
      var chartHead = document.createElement("div");
      chartHead.className = "row between";
      chartHead.innerHTML = '<div><div class="tk-section-title">Skill Improvement Over Time</div><div class="sub" style="font-size:12px;">Cumulative 1st-pass % across sessions (dashed = Core avg)</div></div>';

      var modBtns = document.createElement("div");
      modBtns.className = "row";
      modBtns.style.gap = "5px";
      [["written", "Written"], ["spoken", "Spoken"]].forEach(function(pair) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "filter-chip" + (chartModality === pair[0] ? " active" : "");
        b.textContent = pair[1];
        b.addEventListener("click", function() {
          chartModality = pair[0];
          renderOverview();
        });
        modBtns.appendChild(b);
      });
      chartHead.appendChild(modBtns);
      chartSec.appendChild(chartHead);

      var chartWrap = document.createElement("div");
      chartWrap.className = "tk-chart-wrap";
      chartWrap.innerHTML = renderLineChartSvg(model, activeCodes);
      chartSec.appendChild(chartWrap);

      var readout = document.createElement("div");
      readout.className = "tk-chart-readout";
      readout.textContent = "Hover or tap any dot for exact date & score. Tap skill pills below to toggle lines:";
      chartSec.appendChild(readout);

      chartWrap.addEventListener("mouseover", function(ev) {
        var pt = ev.target.closest ? ev.target.closest(".tk-pt") : null;
        if (pt && pt.getAttribute("data-tip")) readout.textContent = pt.getAttribute("data-tip");
      });
      chartWrap.addEventListener("click", function(ev) {
        var pt = ev.target.closest ? ev.target.closest(".tk-pt") : null;
        if (pt && pt.getAttribute("data-tip")) readout.textContent = pt.getAttribute("data-tip");
      });

      var legend = document.createElement("div");
      legend.className = "tk-legend";
      model.series.filter(function(s) { return !s.isLow; }).forEach(function(s) {
        var isOn = activeCodes.indexOf(s.code) !== -1;
        var chip = document.createElement("button");
        chip.type = "button";
        chip.className = "tk-legend-chip" + (isOn ? " active" : "");
        var dTxt = s.delta > 0 ? (" (+" + s.delta + "%)") : (s.delta < 0 ? (" (" + s.delta + "%)") : "");
        chip.innerHTML = '<span class="tk-dot" style="background:' + s.color + ';"></span><span></span>';
        chip.querySelectorAll("span")[1].textContent = s.shortCode + " " + s.latest + "%" + dTxt;
        chip.title = s.name;
        chip.addEventListener("click", function() {
          var cur = selectedChartCodes[chartModality].slice();
          var pos = cur.indexOf(s.code);
          if (pos !== -1) cur.splice(pos, 1);
          else cur.push(s.code);
          selectedChartCodes[chartModality] = cur;
          renderOverview();
        });
        legend.appendChild(chip);
      });

      var focusReset = document.createElement("button");
      focusReset.type = "button";
      focusReset.className = "tk-legend-chip active";
      focusReset.textContent = activeCodes.length === model.defaultSelected.length ? "Show All" : "Focus 5";
      focusReset.addEventListener("click", function() {
        if (activeCodes.length === model.defaultSelected.length) {
          selectedChartCodes[chartModality] = model.series.filter(function(s) { return !s.isLow; }).map(function(s) { return s.code; });
        } else {
          selectedChartCodes[chartModality] = model.defaultSelected.slice();
        }
        renderOverview();
      });
      legend.appendChild(focusReset);
      chartSec.appendChild(legend);
      stack.appendChild(chartSec);

      // 2. Last 7 Days Achievements Report
      var report = computeWeeklyReport(trackerData, Date.now());
      var repSec = document.createElement("div");
      repSec.className = "tk-section";
      repSec.innerHTML =
        '<div class="row between">' +
          '<div class="tk-section-title">Last 7 Days Achievements</div>' +
          '<span class="badge-sm badge-new">' + escapeHtml(report.windowLabel) + '</span>' +
        '</div>';

      var wGrid = document.createElement("div");
      wGrid.className = "tk-weekly-grid";
      var topVal = report.topGain
        ? ("+" + report.topGain.delta + "%")
        : (report.spokenJump && report.spokenJump.delta > 0 ? ("+" + report.spokenJump.delta + "%") : "\u2014");
      var topLbl = report.topGain
        ? (report.topGain.shortCode + " (" + report.topGain.modality + ")")
        : (report.spokenJump ? "Spoken Duet jump" : "Top skill gain");

      var stats = [
        { val: String(report.sessionCount), lbl: report.writtenSessions + " Written \u00b7 " + report.spokenSessions + " Spoken", cls: "" },
        { val: "+" + report.writtenOppsGained, lbl: "Written opps logged", cls: "pct-good" },
        { val: String(report.spokenOppsWeek), lbl: report.spokenJump ? ("Spoken (" + report.spokenJump.from + "% \u2192 " + report.spokenJump.to + "%)") : "Spoken Duet opps", cls: report.spokenJump && report.spokenJump.delta > 0 ? "pct-good" : "" },
        { val: topVal, lbl: topLbl, cls: topVal !== "\u2014" ? "pct-good" : "" }
      ];
      stats.forEach(function(st) {
        var box = document.createElement("div");
        box.className = "tk-mini-stat";
        box.innerHTML = '<div class="tk-mini-val ' + st.cls + '"></div><div class="tk-mini-lbl"></div>';
        box.querySelector(".tk-mini-val").textContent = st.val;
        box.querySelector(".tk-mini-lbl").textContent = st.lbl;
        wGrid.appendChild(box);
      });
      repSec.appendChild(wGrid);

      // Skill movers pills
      var positiveMovers = report.movers.filter(function(m) { return m.delta > 0; }).slice(0, 6);
      if (positiveMovers.length || (report.spokenJump && report.spokenJump.delta > 0)) {
        var mTitle = document.createElement("div");
        mTitle.className = "sub";
        mTitle.style.cssText = "margin-top:12px;font-weight:600;";
        mTitle.textContent = "Biggest skill jumps this week:";
        repSec.appendChild(mTitle);

        var mList = document.createElement("div");
        mList.className = "tk-mover-list";
        if (report.spokenJump && report.spokenJump.delta > 0) {
          var spPill = document.createElement("span");
          spPill.className = "tk-mover tk-mover-up";
          spPill.textContent = "Spoken Overall " + report.spokenJump.from + "% \u2192 " + report.spokenJump.to + "% (+" + report.spokenJump.delta + "%)";
          mList.appendChild(spPill);
        }
        positiveMovers.forEach(function(m) {
          var pill = document.createElement("span");
          pill.className = "tk-mover tk-mover-up";
          pill.textContent = m.shortCode + " (" + m.modality[0] + ") " + m.from + "% \u2192 " + m.to + "% (+" + m.delta + "%)";
          mList.appendChild(pill);
        });
        repSec.appendChild(mList);
      }

      // Completed milestones this week
      if (report.milestones.length) {
        var msTitle = document.createElement("div");
        msTitle.className = "sub";
        msTitle.style.cssText = "margin-top:12px;font-weight:600;";
        msTitle.textContent = "Completed this week:";
        repSec.appendChild(msTitle);

        var ul = document.createElement("ul");
        ul.className = "tk-milestone-list";
        report.milestones.slice(0, 8).forEach(function(ms) {
          var li = document.createElement("li");
          li.className = "tk-milestone";
          var pctTag = ms.corePct !== null ? (" \u00b7 " + ms.corePct + "%") : "";
          li.innerHTML = "<strong>" + escapeHtml(ms.date) + " \u00b7 " + escapeHtml(ms.modality) + pctTag + ":</strong> " +
            escapeHtml(ms.batch) + (ms.highlights ? (' <span class="sub">\u2014 ' + escapeHtml(ms.highlights) + "</span>") : "");
          ul.appendChild(li);
        });
        repSec.appendChild(ul);
      } else {
        var emptyM = document.createElement("div");
        emptyM.className = "sub";
        emptyM.style.marginTop = "10px";
        emptyM.textContent = "No sessions logged in this 7-day window yet.";
        repSec.appendChild(emptyM);
      }

      stack.appendChild(repSec);
      contentEl.appendChild(stack);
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
      if (activeSubtab === "overview") renderOverview();
      else if (activeSubtab === "active") renderActiveTopics(trackerData.sheets.active);
      else if (activeSubtab === "audit") renderAudit(trackerData.sheets.audit);
      else if (activeSubtab === "roadmap") renderRoadmap(trackerData.sheets.roadmap);
    }

    function renderData(dataObj, updatedLabel) {
      trackerData = dataObj;
      selectedChartCodes = { written: null, spoken: null };
      statusEl.textContent = "Updated " + (updatedLabel || (trackerData && trackerData.exported_at) || "");
      renderSummary(trackerData && trackerData.sheets && trackerData.sheets.active);
      subtabsEl.classList.remove("hidden");
      renderCurrentSubtab();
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
        var loaded = await dl.json();
        renderData(loaded, loaded.exported_at || (f.modifiedTime || "").slice(0, 16).replace("T", " "));
      } catch (err) {
        statusEl.textContent = "Error loading tracker: " + err.message;
      }
    }

    refreshBtn.addEventListener("click", refreshTracker);
    app.onDriveReady(refreshTracker);
    return { refresh: refreshTracker, renderData: renderData };
  }

  return {
    parseSpokenPct: parseSpokenPct,
    formatPctVal: formatPctVal,
    parseDatePrefix: parseDatePrefix,
    buildTrendSeries: buildTrendSeries,
    computeWeeklyReport: computeWeeklyReport,
    renderLineChartSvg: renderLineChartSvg,
    initTrackerUI: initTrackerUI
  };
});
