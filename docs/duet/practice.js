/* Interactive Markdown Worksheet Engine for Personalized Language Tutor PWA.
 * Parses special Markdown markup:
 *   - YAML-lite frontmatter (id, title, lesson, type, round, status, focus_kcs)
 *   - [[input:q1 | placeholder="..."]]
 *   - [[textarea:q2 | placeholder="..."]]
 *   - [[radio:q3]] followed by `- ( ) Option` / `- (x) Option`
 *   - [[check:q4]] followed by `- [ ] Option` / `- [x] Option`
 *   - Hidden `:::answer-key ... :::` (stripped in UI)
 *   - Round history & agent feedback blockquotes (`> **Ronde N:**`, `> **Feedback...:**`, `> **Status:**`)
 */
(function(root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TutorPractice = factory();
  }
})(typeof self !== "undefined" ? self : this, function() {
  "use strict";

  function escapeHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderInlineMd(text) {
    var s = escapeHtml(text);
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return s;
  }

  function parseFrontmatter(mdText) {
    var raw = String(mdText || "").replace(/\r\n/g, "\n");
    var meta = { id: "", title: "", lesson: "", type: "worksheet", round: 1, status: "open", focus_kcs: [] };
    var body = raw;
    var m = raw.match(/^---\n([\s\S]*?)\n---\n?/);
    if (m) {
      body = raw.slice(m[0].length);
      m[1].split("\n").forEach(function(line) {
        var idx = line.indexOf(":");
        if (idx === -1) return;
        var key = line.slice(0, idx).trim().toLowerCase();
        var val = line.slice(idx + 1).trim();
        if (val.startsWith("[") && val.endsWith("]")) {
          meta[key] = val.slice(1, -1).split(",").map(function(x) { return x.trim().replace(/^["']|["']$/g, ""); }).filter(Boolean);
        } else if (key === "round") {
          var n = parseInt(val, 10);
          meta.round = isNaN(n) ? 1 : n;
        } else {
          meta[key] = val.replace(/^["']|["']$/g, "");
        }
      });
    }
    return { meta: meta, body: body };
  }

  function stripAnswerKey(body) {
    return String(body || "").replace(/:::answer-key[\s\S]*?:::/gi, "").trim();
  }

  function parseFieldAttrs(attrStr) {
    var attrs = {};
    if (!attrStr) return attrs;
    var re = /([a-zA-Z0-9_-]+)\s*=\s*"([^"]*)"/g;
    var m;
    while ((m = re.exec(attrStr)) !== null) {
      attrs[m[1]] = m[2];
    }
    return attrs;
  }

  function parseWorksheetMarkdown(mdText) {
    var parsed = parseFrontmatter(mdText);
    var cleanBody = stripAnswerKey(parsed.body);
    var lines = cleanBody.split("\n");
    var blocks = [];
    var fields = [];
    var i = 0;

    while (i < lines.length) {
      var line = lines[i];
      var trimmed = line.trim();

      if (!trimmed) {
        i += 1;
        continue;
      }

      if (/^---+$/.test(trimmed)) {
        blocks.push({ type: "hr" });
        i += 1;
        continue;
      }

      var hMatch = trimmed.match(/^(#{1,3})\s+(.*)$/);
      if (hMatch) {
        blocks.push({ type: "heading", level: hMatch[1].length, text: hMatch[2] });
        i += 1;
        continue;
      }

      // Interactive marker: [[input:q1 | placeholder="..."]] / [[textarea:q2]] / [[radio:q3]] / [[check:q4]]
      var fMatch = trimmed.match(/^\[\[(input|textarea|radio|check):([a-zA-Z0-9_-]+)(?:\s*\|\s*(.*))?\]\]$/);
      if (fMatch) {
        var fType = fMatch[1];
        var fId = fMatch[2];
        var attrs = parseFieldAttrs(fMatch[3] || "");
        var field = {
          type: fType,
          id: fId,
          placeholder: attrs.placeholder || (fType === "textarea" ? "Schrijf je antwoord..." : "Typ je antwoord..."),
          options: []
        };
        i += 1;
        if (fType === "radio" || fType === "check") {
          while (i < lines.length) {
            var optLine = lines[i].trim();
            var optM = fType === "radio"
              ? optLine.match(/^-\s*\(([ xX])\)\s*(.+)$/)
              : optLine.match(/^-\s*\[([ xX])\]\s*(.+)$/);
            if (!optM) break;
            field.options.push({ checked: optM[1].toLowerCase() === "x", label: optM[2].trim() });
            i += 1;
          }
        }
        fields.push(field);
        blocks.push({ type: "field", field: field });
        continue;
      }

      // Blockquote (previous round answers, agent feedback, or status)
      if (trimmed.startsWith(">")) {
        var qLines = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          qLines.push(lines[i].trim().replace(/^>\s?/, ""));
          i += 1;
        }
        qLines.forEach(function(ql) {
          var kind = "note";
          if (/^\*\*Feedback/i.test(ql)) kind = "feedback";
          else if (/^\*\*Status/i.test(ql)) kind = "status";
          else if (/^\*\*Ronde\s+\d+/i.test(ql) || /^\*\*Round\s+\d+/i.test(ql)) kind = "attempt";
          blocks.push({ type: "callout", kind: kind, text: ql });
        });
        continue;
      }

      // Regular paragraph
      var pLines = [trimmed];
      i += 1;
      while (i < lines.length) {
        var nxt = lines[i].trim();
        if (!nxt || /^---+$/.test(nxt) || /^#{1,3}\s+/.test(nxt) || /^\[\[(input|textarea|radio|check):/.test(nxt) || nxt.startsWith(">")) {
          break;
        }
        pLines.push(nxt);
        i += 1;
      }
      blocks.push({ type: "paragraph", text: pLines.join(" ") });
    }

    return { meta: parsed.meta, blocks: blocks, fields: fields, cleanBody: cleanBody };
  }

  function buildSubmissionMarkdown(parsedDoc, answersMap, unsureMap, nowIso) {
    var meta = parsedDoc.meta || {};
    var roundNum = parseInt(meta.round || 1, 10) || 1;
    var stamp = nowIso || new Date().toISOString().slice(0, 16).replace("T", " ");
    var answeredCount = 0;
    var unsureIds = [];

    parsedDoc.fields.forEach(function(f) {
      var val = answersMap[f.id];
      var hasVal = Array.isArray(val) ? val.length > 0 : !!(val && String(val).trim());
      if (hasVal) answeredCount += 1;
      if (unsureMap[f.id]) unsureIds.push(f.id);
    });

    var out = [];
    out.push("---");
    out.push("id: " + (meta.id || "worksheet"));
    out.push("title: " + (meta.title || meta.id || "Worksheet"));
    if (meta.lesson) out.push("lesson: " + meta.lesson);
    out.push("type: " + (meta.type || "worksheet"));
    out.push("round: " + roundNum);
    out.push("status: submitted");
    out.push("submitted_at: " + stamp);
    out.push("answered: " + answeredCount + "/" + parsedDoc.fields.length);
    out.push("unsure: [" + unsureIds.join(", ") + "]");
    if (meta.focus_kcs && meta.focus_kcs.length) {
      out.push("focus_kcs: [" + meta.focus_kcs.join(", ") + "]");
    }
    out.push("---");
    out.push("");

    parsedDoc.blocks.forEach(function(b) {
      if (b.type === "hr") {
        out.push("---");
        out.push("");
      } else if (b.type === "heading") {
        out.push(new Array(b.level + 1).join("#") + " " + b.text);
        out.push("");
      } else if (b.type === "paragraph") {
        out.push(b.text);
        out.push("");
      } else if (b.type === "callout") {
        out.push("> " + b.text);
        out.push("");
      } else if (b.type === "field") {
        var f = b.field;
        var val = answersMap[f.id];
        var isUnsure = !!unsureMap[f.id];
        var flagSuffix = isUnsure ? " `?`" : "";
        if (f.type === "radio") {
          var chosen = val ? String(val) : "";
          f.options.forEach(function(opt) {
            out.push("- (" + (opt.label === chosen ? "x" : " ") + ") " + opt.label);
          });
          out.push("> **Ronde " + roundNum + " (" + f.id + "):** " + (chosen || "_(leeg)_") + flagSuffix);
          out.push("");
        } else if (f.type === "check") {
          var chosenList = Array.isArray(val) ? val : [];
          f.options.forEach(function(opt) {
            var hit = chosenList.indexOf(opt.label) !== -1;
            out.push("- [" + (hit ? "x" : " ") + "] " + opt.label);
          });
          out.push("> **Ronde " + roundNum + " (" + f.id + "):** " + (chosenList.length ? chosenList.join(", ") : "_(geen)_") + flagSuffix);
          out.push("");
        } else {
          var txt = val ? String(val).trim() : "";
          out.push("> **Ronde " + roundNum + " (" + f.id + "):** " + (txt || "_(leeg)_") + flagSuffix);
          out.push("");
        }
      }
    });

    return out.join("\n").replace(/\n{3,}/g, "\n\n").trim() + "\n";
  }

  function initPracticeUI(app) {
    var listView = document.getElementById("practice-list-view");
    var formView = document.getElementById("practice-form-view");
    var statusEl = document.getElementById("practice-status");
    var listEl = document.getElementById("practice-list");
    var refreshBtn = document.getElementById("practice-refresh-btn");
    var sampleBtn = document.getElementById("practice-sample-btn");
    var localFileInput = document.getElementById("practice-file-input");
    var backBtn = document.getElementById("practice-back-btn");
    var formTitle = document.getElementById("practice-form-title");
    var formBadge = document.getElementById("practice-form-badge");
    var formProgress = document.getElementById("practice-form-progress");
    var formBody = document.getElementById("practice-form-body");
    var submitBtn = document.getElementById("practice-submit-btn");
    var downloadMdBtn = document.getElementById("practice-download-btn");
    var submitOk = document.getElementById("practice-submit-ok");
    var submitErr = document.getElementById("practice-submit-err");
    var navBadge = document.getElementById("practice-nav-badge");

    if (!listView || !formView) return;

    var wsFolderId = "";
    var subFolderId = "";
    var activeDoc = null;
    var activeSource = null;
    var answers = {};
    var unsure = {};

    function draftKey(doc) {
      return "plt_ws_draft_" + app.getLang() + "_" + (doc.meta.id || "ws") + "_r" + (doc.meta.round || 1);
    }

    function saveDraft() {
      if (!activeDoc) return;
      try {
        localStorage.setItem(draftKey(activeDoc), JSON.stringify({ answers: answers, unsure: unsure, ts: Date.now() }));
      } catch (_) {}
      updateProgress();
    }

    function loadDraft(doc) {
      answers = {};
      unsure = {};
      // Seed defaults from checked options in markdown
      doc.fields.forEach(function(f) {
        if (f.type === "radio") {
          var hit = f.options.find(function(o) { return o.checked; });
          if (hit) answers[f.id] = hit.label;
        } else if (f.type === "check") {
          answers[f.id] = f.options.filter(function(o) { return o.checked; }).map(function(o) { return o.label; });
        }
      });
      try {
        var raw = localStorage.getItem(draftKey(doc));
        if (raw) {
          var d = JSON.parse(raw);
          if (d.answers) answers = Object.assign(answers, d.answers);
          if (d.unsure) unsure = Object.assign(unsure, d.unsure);
        }
      } catch (_) {}
    }

    function updateProgress() {
      if (!activeDoc) return;
      var total = activeDoc.fields.length;
      var done = 0;
      var flags = 0;
      activeDoc.fields.forEach(function(f) {
        var v = answers[f.id];
        if (Array.isArray(v) ? v.length > 0 : !!(v && String(v).trim())) done += 1;
        if (unsure[f.id]) flags += 1;
      });
      if (total === 0) {
        formProgress.textContent = "Read-only / completed worksheet";
      } else {
        formProgress.textContent = "Answered: " + done + " / " + total + (flags ? (" \u00b7 Flagged ?: " + flags) : "");
      }
    }

    function openWorksheet(mdText, sourceInfo) {
      activeDoc = parseWorksheetMarkdown(mdText);
      activeSource = sourceInfo || { isDemo: true };
      loadDraft(activeDoc);

      formTitle.textContent = activeDoc.meta.title || activeDoc.meta.id || "Practice Worksheet";
      var round = activeDoc.meta.round || 1;
      var st = (activeDoc.meta.status || "open").toLowerCase();
      if (st === "feedback") {
        formBadge.textContent = "Round " + round + " \u00b7 Feedback";
        formBadge.className = "badge-sm badge-due";
      } else if (st === "done") {
        formBadge.textContent = "Done \u2713";
        formBadge.className = "badge-sm badge-new";
      } else if (st === "submitted") {
        formBadge.textContent = "Submitted R" + round;
        formBadge.className = "badge-sm badge-done";
      } else {
        formBadge.textContent = "Round " + round;
        formBadge.className = "badge-sm badge-new";
      }

      formBody.innerHTML = "";
      activeDoc.blocks.forEach(function(b) {
        if (b.type === "hr") {
          var hr = document.createElement("hr");
          hr.className = "ws-hr";
          formBody.appendChild(hr);
        } else if (b.type === "heading") {
          var el = document.createElement("h" + Math.min(4, b.level + 1));
          el.className = "ws-h" + b.level;
          el.innerHTML = renderInlineMd(b.text);
          formBody.appendChild(el);
        } else if (b.type === "paragraph") {
          var p = document.createElement("p");
          p.className = "ws-p";
          p.innerHTML = renderInlineMd(b.text);
          formBody.appendChild(p);
        } else if (b.type === "callout") {
          var c = document.createElement("div");
          c.className = "ws-callout ws-callout-" + b.kind;
          c.innerHTML = renderInlineMd(b.text);
          formBody.appendChild(c);
        } else if (b.type === "field") {
          formBody.appendChild(renderFieldWidget(b.field));
        }
      });

      submitOk.classList.add("hidden");
      submitErr.classList.add("hidden");
      var hasFields = activeDoc.fields.length > 0;
      submitBtn.classList.toggle("hidden", !hasFields);
      submitBtn.disabled = false;
      submitBtn.textContent = activeSource.isDemo || !app.isConnected()
        ? ("Download Round " + round + " Submission (.md)")
        : ("Submit Round " + round + " to Drive");
      downloadMdBtn.classList.toggle("hidden", !hasFields || activeSource.isDemo || !app.isConnected());

      updateProgress();
      listView.classList.add("hidden");
      formView.classList.remove("hidden");
      window.scrollTo(0, 0);
    }

    function renderFieldWidget(f) {
      var wrap = document.createElement("div");
      wrap.className = "ws-field";

      var topRow = document.createElement("div");
      topRow.className = "ws-field-top";

      var flagBtn = document.createElement("button");
      flagBtn.type = "button";
      flagBtn.className = "ws-qflag" + (unsure[f.id] ? " active" : "");
      flagBtn.textContent = unsure[f.id] ? "? Unsure \u2713" : "? Unsure";
      flagBtn.addEventListener("click", function() {
        unsure[f.id] = !unsure[f.id];
        flagBtn.classList.toggle("active", !!unsure[f.id]);
        flagBtn.textContent = unsure[f.id] ? "? Unsure \u2713" : "? Unsure";
        saveDraft();
      });

      if (f.type === "input") {
        var inp = document.createElement("input");
        inp.type = "text";
        inp.className = "input ws-input";
        inp.placeholder = f.placeholder;
        inp.value = answers[f.id] || "";
        inp.addEventListener("input", function() {
          answers[f.id] = inp.value;
          saveDraft();
        });
        topRow.appendChild(inp);
        topRow.appendChild(flagBtn);
        wrap.appendChild(topRow);
      } else if (f.type === "textarea") {
        var ta = document.createElement("textarea");
        ta.className = "input ws-textarea";
        ta.rows = 3;
        ta.placeholder = f.placeholder;
        ta.value = answers[f.id] || "";
        ta.addEventListener("input", function() {
          answers[f.id] = ta.value;
          saveDraft();
        });
        wrap.appendChild(ta);
        var foot = document.createElement("div");
        foot.style.cssText = "display:flex;justify-content:flex-end;margin-top:6px;";
        foot.appendChild(flagBtn);
        wrap.appendChild(foot);
      } else if (f.type === "radio") {
        var group = document.createElement("div");
        group.className = "ws-options";
        f.options.forEach(function(opt) {
          var lbl = document.createElement("label");
          lbl.className = "ws-opt" + (answers[f.id] === opt.label ? " chosen" : "");
          var rb = document.createElement("input");
          rb.type = "radio";
          rb.name = "ws_radio_" + f.id;
          rb.checked = answers[f.id] === opt.label;
          rb.addEventListener("change", function() {
            answers[f.id] = opt.label;
            Array.prototype.forEach.call(group.querySelectorAll(".ws-opt"), function(el) { el.classList.remove("chosen"); });
            lbl.classList.add("chosen");
            saveDraft();
          });
          var span = document.createElement("span");
          span.innerHTML = renderInlineMd(opt.label);
          lbl.appendChild(rb);
          lbl.appendChild(span);
          group.appendChild(lbl);
        });
        wrap.appendChild(group);
        var rfoot = document.createElement("div");
        rfoot.style.cssText = "display:flex;justify-content:flex-end;margin-top:6px;";
        rfoot.appendChild(flagBtn);
        wrap.appendChild(rfoot);
      } else if (f.type === "check") {
        var cgroup = document.createElement("div");
        cgroup.className = "ws-options";
        if (!Array.isArray(answers[f.id])) answers[f.id] = [];
        f.options.forEach(function(opt) {
          var lbl = document.createElement("label");
          var isOn = answers[f.id].indexOf(opt.label) !== -1;
          lbl.className = "ws-opt" + (isOn ? " chosen" : "");
          var cb = document.createElement("input");
          cb.type = "checkbox";
          cb.checked = isOn;
          cb.addEventListener("change", function() {
            var cur = Array.isArray(answers[f.id]) ? answers[f.id].slice() : [];
            if (cb.checked) {
              if (cur.indexOf(opt.label) === -1) cur.push(opt.label);
            } else {
              cur = cur.filter(function(x) { return x !== opt.label; });
            }
            answers[f.id] = cur;
            lbl.classList.toggle("chosen", cb.checked);
            saveDraft();
          });
          var span = document.createElement("span");
          span.innerHTML = renderInlineMd(opt.label);
          lbl.appendChild(cb);
          lbl.appendChild(span);
          cgroup.appendChild(lbl);
        });
        wrap.appendChild(cgroup);
        var cfoot = document.createElement("div");
        cfoot.style.cssText = "display:flex;justify-content:flex-end;margin-top:6px;";
        cfoot.appendChild(flagBtn);
        wrap.appendChild(cfoot);
      }

      return wrap;
    }

    async function ensureWorksheetFolders() {
      var langId = await app.getLangFolderId();
      if (!wsFolderId) {
        wsFolderId = await app.findFolder("worksheets", langId);
        if (!wsFolderId) wsFolderId = await app.createFolder("worksheets", langId);
      }
      if (!subFolderId) {
        subFolderId = await app.findFolder("submissions", wsFolderId);
        if (!subFolderId) subFolderId = await app.createFolder("submissions", wsFolderId);
      }
    }

    async function uploadMarkdownFile(filename, mdContent, parentId) {
      var boundary = "-------pltMd" + Math.random().toString(36).slice(2);
      var meta = JSON.stringify({ name: filename, parents: [parentId] });
      var body = "--" + boundary + "\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n" + meta +
        "\r\n--" + boundary + "\r\nContent-Type: text/markdown; charset=UTF-8\r\n\r\n" + mdContent +
        "\r\n--" + boundary + "--";
      var resp = await app.driveFetch("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name", {
        method: "POST",
        headers: { "Content-Type": "multipart/related; boundary=" + boundary },
        body: body
      });
      return resp.json();
    }

    function downloadMd(filename, content) {
      var blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = filename;
      a.click();
    }

    async function handleSubmit(forceDownload) {
      if (!activeDoc) return;
      submitOk.classList.add("hidden");
      submitErr.classList.add("hidden");
      var round = activeDoc.meta.round || 1;
      var stamp = new Date().toISOString().slice(0, 16).replace("T", "_").replace(":", "");
      var baseId = (activeDoc.meta.id || "worksheet").replace(/[^a-zA-Z0-9_-]/g, "_");
      var filename = baseId + "_r" + round + "_" + stamp + ".md";
      var mdOut = buildSubmissionMarkdown(activeDoc, answers, unsure);

      if (forceDownload || activeSource.isDemo || !app.isConnected()) {
        downloadMd(filename, mdOut);
        submitOk.textContent = "Downloaded " + filename + " \u2713";
        submitOk.classList.remove("hidden");
        return;
      }

      submitBtn.disabled = true;
      submitBtn.textContent = "Uploading submission...";
      try {
        await ensureWorksheetFolders();
        await uploadMarkdownFile(filename, mdOut, subFolderId);
        try { localStorage.removeItem(draftKey(activeDoc)); } catch (_) {}
        submitOk.textContent = "Saved to road_to_B1/" + app.getLang() + "/worksheets/submissions/" + filename + " \u2713 \u2014 Ask your AI agent to review it!";
        submitOk.classList.remove("hidden");
        submitBtn.textContent = "Submitted \u2713";
        refreshWorksheets();
      } catch (err) {
        submitErr.textContent = "Upload failed (" + err.message + "). You can download the .md below.";
        submitErr.classList.remove("hidden");
        submitBtn.disabled = false;
        submitBtn.textContent = "Retry Submit Round " + round;
      }
    }

    async function refreshWorksheets() {
      if (!app.isConnected()) {
        statusEl.textContent = "Sign in to Google Drive (on the Duet tab) to load road_to_B1/" + app.getLang() + "/worksheets/, or try the sample below.";
        return;
      }
      statusEl.textContent = "Loading worksheets from road_to_B1/" + app.getLang() + "/worksheets/...";
      try {
        await ensureWorksheetFolders();
        var qWs = "'" + wsFolderId + "' in parents and name contains '.md' and trashed = false";
        var qSub = "'" + subFolderId + "' in parents and name contains '.md' and trashed = false";
        var res = await Promise.all([
          app.driveFetch("https://www.googleapis.com/drive/v3/files?q=" + encodeURIComponent(qWs) + "&fields=files(id,name,modifiedTime)&orderBy=modifiedTime desc&pageSize=100").then(function(r) { return r.json(); }),
          app.driveFetch("https://www.googleapis.com/drive/v3/files?q=" + encodeURIComponent(qSub) + "&fields=files(id,name,modifiedTime)&orderBy=modifiedTime desc&pageSize=200").then(function(r) { return r.json(); })
        ]);
        var wsFiles = (res[0] && res[0].files) || [];
        var subFiles = (res[1] && res[1].files) || [];

        // Map latest submission/feedback file per worksheet stem
        var latestSubByStem = {};
        subFiles.forEach(function(sf) {
          var m = sf.name.match(/^(.+?)_r(\d+)_(feedback|done|\d{4}-\d{2}-\d{2}_\d{4})\.md$/i);
          var stem = (m ? m[1] : sf.name.replace(/\.md$/i, "")).toLowerCase();
          var round = m ? parseInt(m[2], 10) : 1;
          var kind = m ? m[3].toLowerCase() : "submitted";
          var state = kind === "feedback" ? "feedback" : (kind === "done" ? "done" : "submitted");
          if (!latestSubByStem[stem]) {
            latestSubByStem[stem] = { file: sf, round: round, state: state };
          }
        });

        listEl.innerHTML = "";
        var feedbackCount = 0;
        if (!wsFiles.length) {
          statusEl.textContent = "Connected! No .md worksheets in road_to_B1/" + app.getLang() + "/worksheets/ yet.";
          return;
        }

        wsFiles.forEach(function(f) {
          var stem = f.name.replace(/\.md$/i, "").toLowerCase();
          var sub = latestSubByStem[stem];
          var targetFile = (sub && (sub.state === "feedback" || sub.state === "done")) ? sub.file : f;
          var badgeText = "NEW";
          var badgeClass = "badge-new";
          var subLabel = f.modifiedTime ? f.modifiedTime.slice(0, 10) : "";
          if (sub) {
            if (sub.state === "feedback") {
              feedbackCount += 1;
              badgeText = "FEEDBACK \u00b7 R" + sub.round;
              badgeClass = "badge-due";
              subLabel = "Agent added feedback \u2014 tap for Round " + sub.round;
            } else if (sub.state === "done") {
              badgeText = "DONE \u2713";
              badgeClass = "badge-done";
              subLabel = "Completed";
            } else {
              badgeText = "SUBMITTED R" + sub.round;
              badgeClass = "badge-done";
              subLabel = "Waiting for agent review \u00b7 " + (sub.file.modifiedTime || "").slice(0, 10);
            }
          }

          var btn = document.createElement("button");
          btn.type = "button";
          btn.className = "drill-item";
          btn.innerHTML = '<div class="drill-item-top"><span class="drill-item-name"></span><span class="badge-sm"></span></div><div class="drill-item-meta"></div>';
          btn.querySelector(".drill-item-name").textContent = f.name.replace(/\.md$/i, "").replace(/_/g, " ");
          var bEl = btn.querySelector(".badge-sm");
          bEl.textContent = badgeText;
          bEl.className = "badge-sm " + badgeClass;
          btn.querySelector(".drill-item-meta").textContent = subLabel;
          btn.addEventListener("click", async function() {
            statusEl.textContent = "Opening " + targetFile.name + "...";
            try {
              var resp = await app.driveFetch("https://www.googleapis.com/drive/v3/files/" + encodeURIComponent(targetFile.id) + "?alt=media");
              var txt = await resp.text();
              openWorksheet(txt, { isDemo: false, fileId: targetFile.id, name: targetFile.name });
              statusEl.textContent = wsFiles.length + " worksheet(s) in Drive:";
            } catch (err) {
              statusEl.textContent = "Failed to open worksheet: " + err.message;
            }
          });
          listEl.appendChild(btn);
        });

        if (navBadge) {
          if (feedbackCount > 0) {
            navBadge.textContent = String(feedbackCount);
            navBadge.classList.remove("hidden");
          } else {
            navBadge.classList.add("hidden");
          }
        }
        statusEl.textContent = wsFiles.length + " worksheet(s) in road_to_B1/" + app.getLang() + "/worksheets/:";
      } catch (err) {
        statusEl.textContent = "Error loading worksheets: " + err.message;
      }
    }

    refreshBtn.addEventListener("click", refreshWorksheets);
    sampleBtn.addEventListener("click", async function() {
      try {
        var r = await fetch("./sample_worksheet.md");
        if (!r.ok) throw new Error("HTTP " + r.status);
        openWorksheet(await r.text(), { isDemo: true, name: "sample_worksheet.md" });
      } catch (err) {
        statusEl.textContent = "Could not load sample worksheet: " + err.message;
      }
    });
    if (localFileInput) {
      localFileInput.addEventListener("change", function(e) {
        var file = e.target.files && e.target.files[0];
        if (!file) return;
        var reader = new FileReader();
        reader.onload = function() {
          openWorksheet(String(reader.result), { isDemo: true, name: file.name });
        };
        reader.readAsText(file);
      });
    }
    backBtn.addEventListener("click", function() {
      formView.classList.add("hidden");
      listView.classList.remove("hidden");
    });
    submitBtn.addEventListener("click", function() { handleSubmit(false); });
    downloadMdBtn.addEventListener("click", function() { handleSubmit(true); });

    app.onDriveReady(refreshWorksheets);
    return { refresh: refreshWorksheets, openWorksheet: openWorksheet };
  }

  return {
    parseFrontmatter: parseFrontmatter,
    stripAnswerKey: stripAnswerKey,
    parseWorksheetMarkdown: parseWorksheetMarkdown,
    buildSubmissionMarkdown: buildSubmissionMarkdown,
    initPracticeUI: initPracticeUI
  };
});
