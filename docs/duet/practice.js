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
          var txt = val ? String(val).trim().replace(/\r\n/g, "\n").replace(/\n/g, "\n> ") : "";
          out.push("> **Ronde " + roundNum + " (" + f.id + "):** " + (txt || "_(leeg)_") + flagSuffix);
          out.push("");
        }
      }
    });

    return out.join("\n").replace(/\n{3,}/g, "\n\n").trim() + "\n";
  }

  function extractAnswersFromSubmissionMarkdown(subMd, parsedDoc) {
    var raw = String(subMd || "").replace(/\r\n/g, "\n");
    var subMeta = parseFrontmatter(raw).meta;
    var targetRound = parseInt((parsedDoc && parsedDoc.meta && parsedDoc.meta.round) || subMeta.round || 1, 10) || 1;
    var fieldTypeById = {};
    if (parsedDoc && Array.isArray(parsedDoc.fields)) {
      parsedDoc.fields.forEach(function(f) { fieldTypeById[f.id] = f.type; });
    }
    var answers = {};
    var unsure = {};
    var lines = raw.split("\n");
    var pendingChecks = [];

    for (var i = 0; i < lines.length; i++) {
      var trimmed = lines[i].trim();
      var chkM = trimmed.match(/^-\s*\[([ xX])\]\s*(.+)$/);
      if (chkM) {
        if (chkM[1].toLowerCase() === "x") pendingChecks.push(chkM[2].trim());
        continue;
      }
      var ansM = trimmed.match(/^>\s*\*\*(?:Ronde|Round)\s+(\d+)\s*\(([a-zA-Z0-9_-]+)\):\*\*\s*(.*)$/i);
      if (ansM) {
        var rowRound = parseInt(ansM[1], 10);
        var fId = ansM[2];
        var valLines = [ansM[3]];
        // Capture any multi-line textarea continuation lines
        while (i + 1 < lines.length) {
          var nxt = lines[i + 1].trim();
          if (!nxt.startsWith(">")) break;
          if (/^>\s*\*\*(?:Ronde|Round|Feedback|Status)/i.test(nxt)) break;
          valLines.push(nxt.replace(/^>\s?/, ""));
          i += 1;
        }
        if (rowRound !== targetRound) {
          pendingChecks = [];
          continue;
        }
        var rawVal = valLines.join("\n").trim();
        var isUnsure = false;
        if (/\s*`\?`\s*$/.test(rawVal)) {
          isUnsure = true;
          rawVal = rawVal.replace(/\s*`\?`\s*$/, "").trim();
        }
        if (isUnsure) unsure[fId] = true;

        var fType = fieldTypeById[fId] || "";
        if (fType === "check") {
          if (pendingChecks.length > 0) {
            answers[fId] = pendingChecks.slice();
          } else if (rawVal && rawVal !== "_(geen)_" && rawVal !== "_(leeg)_") {
            answers[fId] = rawVal.split(/,\s*/).filter(Boolean);
          }
        } else if (rawVal && rawVal !== "_(leeg)_" && rawVal !== "_(geen)_") {
          answers[fId] = rawVal;
        }
        pendingChecks = [];
        continue;
      }
      if (!/^-\s*\([ xX]\)\s*/.test(trimmed)) {
        pendingChecks = [];
      }
    }

    var answeredCount = Object.keys(answers).filter(function(k) {
      var v = answers[k];
      return Array.isArray(v) ? v.length > 0 : !!(v && String(v).trim());
    }).length;
    return { answers: answers, unsure: unsure, answeredCount: answeredCount };
  }

  function hasFieldAnswer(v) {
    return Array.isArray(v) ? v.length > 0 : !!(v && String(v).trim());
  }

  function mergeDraftStates(localDraft, remoteDraft) {
    var lTs = (localDraft && localDraft.ts) || 0;
    var rTs = (remoteDraft && remoteDraft.ts) || 0;
    var primary = rTs >= lTs ? remoteDraft : localDraft;
    var secondary = rTs >= lTs ? localDraft : remoteDraft;
    var mergedAnswers = {};
    var mergedUnsure = {};
    if (secondary && secondary.answers) {
      Object.keys(secondary.answers).forEach(function(k) {
        if (hasFieldAnswer(secondary.answers[k])) mergedAnswers[k] = secondary.answers[k];
      });
    }
    if (secondary && secondary.unsure) {
      Object.keys(secondary.unsure).forEach(function(k) {
        if (secondary.unsure[k]) mergedUnsure[k] = true;
      });
    }
    if (primary && primary.answers) {
      Object.keys(primary.answers).forEach(function(k) {
        if (hasFieldAnswer(primary.answers[k])) mergedAnswers[k] = primary.answers[k];
      });
    }
    if (primary && primary.unsure) {
      Object.keys(primary.unsure).forEach(function(k) {
        if (primary.unsure[k]) mergedUnsure[k] = true;
      });
    }
    return {
      answers: mergedAnswers,
      unsure: mergedUnsure,
      ts: Math.max(lTs, rTs),
      source: rTs >= lTs && remoteDraft ? (remoteDraft.source || "drive") : (localDraft ? "local" : "")
    };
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
    var draftStatusEl = document.getElementById("practice-draft-status");
    var formBody = document.getElementById("practice-form-body");
    var saveTopBtn = document.getElementById("practice-save-top-btn");
    var saveBtn = document.getElementById("practice-save-btn");
    var actionRow = document.getElementById("practice-action-row");
    var submitBtn = document.getElementById("practice-submit-btn");
    var downloadMdBtn = document.getElementById("practice-download-btn");
    var submitOk = document.getElementById("practice-submit-ok");
    var submitErr = document.getElementById("practice-submit-err");
    var navBadge = document.getElementById("practice-nav-badge");

    if (!listView || !formView) return;

    var wsFolderId = "";
    var subFolderId = "";
    var draftsFolderId = "";
    var activeDoc = null;
    var activeSource = null;
    var activeDraftFileId = "";
    var draftSaveTimer = null;
    var draftDirty = false;
    var draftSaving = false;
    var answers = {};
    var unsure = {};

    function baseWorksheetId(docOrId) {
      var id = typeof docOrId === "string" ? docOrId : ((docOrId && docOrId.meta && docOrId.meta.id) || "worksheet");
      return String(id).replace(/[^a-zA-Z0-9_-]/g, "_").toLowerCase();
    }

    function draftKey(doc) {
      return "plt_ws_draft_" + app.getLang() + "_" + baseWorksheetId(doc) + "_r" + ((doc && doc.meta && doc.meta.round) || 1);
    }

    function draftKeyFor(stem, round) {
      return "plt_ws_draft_" + app.getLang() + "_" + baseWorksheetId(stem) + "_r" + (round || 1);
    }

    function draftFileName(doc) {
      return baseWorksheetId(doc) + "_r" + ((doc && doc.meta && doc.meta.round) || 1) + "_draft.json";
    }

    function countAnswered(doc, ansMap) {
      var total = (doc && doc.fields) ? doc.fields.length : 0;
      var done = 0;
      if (doc && doc.fields) {
        doc.fields.forEach(function(f) {
          if (hasFieldAnswer(ansMap[f.id])) done += 1;
        });
      }
      return { done: done, total: total };
    }

    function setDraftStatus(msg) {
      if (draftStatusEl) draftStatusEl.textContent = msg || "";
    }

    function canSyncCloudDraft() {
      return !!(activeDoc && activeDoc.fields.length > 0 && activeSource && !activeSource.isDemo && app.isConnected());
    }

    function formatClockNow() {
      var d = new Date();
      return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
    }

    function saveLocalDraft() {
      if (!activeDoc) return;
      var c = countAnswered(activeDoc, answers);
      try {
        localStorage.setItem(draftKey(activeDoc), JSON.stringify({
          id: activeDoc.meta.id || "",
          round: activeDoc.meta.round || 1,
          answered: c.done,
          total: c.total,
          answers: answers,
          unsure: unsure,
          ts: Date.now()
        }));
      } catch (_) {}
    }

    async function saveDraftToDrive(manual) {
      if (!activeDoc || !activeDoc.fields.length) return false;
      saveLocalDraft();
      var c = countAnswered(activeDoc, answers);
      if (!canSyncCloudDraft()) {
        draftDirty = false;
        if (manual) {
          setDraftStatus("Saved in this browser (" + c.done + "/" + c.total + ") \u2713 \u2014 sign in to Drive to sync across devices.");
        }
        return true;
      }
      if (draftSaveTimer) {
        clearTimeout(draftSaveTimer);
        draftSaveTimer = null;
      }
      if (draftSaving) return false;
      draftSaving = true;
      if (saveBtn) saveBtn.disabled = true;
      if (saveTopBtn) saveTopBtn.disabled = true;
      setDraftStatus("Saving progress to Drive (" + c.done + "/" + c.total + ")...");
      try {
        await ensureWorksheetFolders();
        var fname = draftFileName(activeDoc);
        var payload = JSON.stringify({
          id: activeDoc.meta.id || "",
          title: activeDoc.meta.title || "",
          round: activeDoc.meta.round || 1,
          answered: c.done,
          total: c.total,
          ts: Date.now(),
          answers: answers,
          unsure: unsure
        }, null, 2);
        var saved = await upsertDriveFile(
          fname,
          payload,
          "application/json",
          draftsFolderId,
          activeDraftFileId,
          "draft:" + c.done + "/" + c.total
        );
        if (saved && saved.id) activeDraftFileId = saved.id;
        draftDirty = false;
        setDraftStatus("Saved to Drive \u00b7 " + c.done + "/" + c.total + " \u2713 (" + formatClockNow() + ")");
        return true;
      } catch (err) {
        setDraftStatus("Saved locally \u2014 Drive draft sync failed: " + err.message);
        return false;
      } finally {
        draftSaving = false;
        if (saveBtn) saveBtn.disabled = false;
        if (saveTopBtn) saveTopBtn.disabled = false;
      }
    }

    function scheduleCloudDraftSave() {
      if (!canSyncCloudDraft()) return;
      if (draftSaveTimer) clearTimeout(draftSaveTimer);
      setDraftStatus("Unsaved changes (auto-saving to Drive...)");
      draftSaveTimer = setTimeout(function() {
        draftSaveTimer = null;
        if (draftDirty && canSyncCloudDraft()) saveDraftToDrive(false);
      }, 2500);
    }

    function saveDraft() {
      if (!activeDoc) return;
      saveLocalDraft();
      draftDirty = true;
      updateProgress();
      scheduleCloudDraftSave();
    }

    function readLocalDraft(key) {
      try {
        var raw = localStorage.getItem(key);
        if (!raw) return null;
        return JSON.parse(raw);
      } catch (_) {
        return null;
      }
    }

    function loadDraft(doc, remoteDraft) {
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
      var localD = readLocalDraft(draftKey(doc));
      var merged = mergeDraftStates(localD, remoteDraft || null);
      if (merged.answers) answers = Object.assign(answers, merged.answers);
      if (merged.unsure) unsure = Object.assign(unsure, merged.unsure);
      var c = countAnswered(doc, answers);
      if (c.done > 0) {
        if (merged.source === "submission") {
          setDraftStatus("Resumed " + c.done + "/" + c.total + " answers from your previous submission \u2713");
        } else if (merged.source === "drive") {
          setDraftStatus("Resumed " + c.done + "/" + c.total + " answers from your Drive draft \u2713");
        } else if (merged.source === "local") {
          setDraftStatus("Resumed " + c.done + "/" + c.total + " answers saved in this browser \u2713");
        } else {
          setDraftStatus("");
        }
      } else {
        setDraftStatus(canSyncCloudDraft() ? "Auto-saves progress to Google Drive as you type." : "");
      }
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
      if (draftSaveTimer) {
        clearTimeout(draftSaveTimer);
        draftSaveTimer = null;
      }
      activeDoc = parseWorksheetMarkdown(mdText);
      activeSource = sourceInfo || { isDemo: true };
      activeDraftFileId = (sourceInfo && sourceInfo.draftFileId) || "";
      draftDirty = false;
      loadDraft(activeDoc, sourceInfo && sourceInfo.remoteDraft);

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
      if (actionRow) actionRow.classList.toggle("hidden", !hasFields);
      if (saveTopBtn) saveTopBtn.classList.toggle("hidden", !hasFields);
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.textContent = canSyncCloudDraft() ? "Save Progress to Drive" : "Save Progress";
      }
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
      if (!draftsFolderId) {
        draftsFolderId = await app.findFolder("drafts", wsFolderId);
        if (!draftsFolderId) draftsFolderId = await app.createFolder("drafts", wsFolderId);
      }
    }

    async function findFileByName(filename, parentId) {
      var q = "name = '" + filename.replace(/'/g, "\\'") + "' and '" + parentId + "' in parents and trashed = false";
      var resp = await app.driveFetch("https://www.googleapis.com/drive/v3/files?q=" + encodeURIComponent(q) + "&fields=files(id,name,modifiedTime,description)&orderBy=modifiedTime desc&pageSize=3");
      var data = await resp.json();
      return (data.files && data.files.length) ? data.files[0] : null;
    }

    async function upsertDriveFile(filename, content, mimeType, parentId, existingFileId, description) {
      var targetId = existingFileId || "";
      if (!targetId) {
        var found = await findFileByName(filename, parentId);
        if (found && found.id) targetId = found.id;
      }
      var boundary = "-------pltUp" + Math.random().toString(36).slice(2);
      var metaObj = targetId ? { name: filename } : { name: filename, parents: [parentId] };
      if (description) metaObj.description = description;
      var body = "--" + boundary + "\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n" + JSON.stringify(metaObj) +
        "\r\n--" + boundary + "\r\nContent-Type: " + mimeType + "; charset=UTF-8\r\n\r\n" + content +
        "\r\n--" + boundary + "--";
      var url = targetId
        ? ("https://www.googleapis.com/upload/drive/v3/files/" + encodeURIComponent(targetId) + "?uploadType=multipart&fields=id,name,modifiedTime,description")
        : "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,modifiedTime,description";
      var resp = await app.driveFetch(url, {
        method: targetId ? "PATCH" : "POST",
        headers: { "Content-Type": "multipart/related; boundary=" + boundary },
        body: body
      });
      return resp.json();
    }

    async function trashDriveFile(fileId) {
      if (!fileId) return;
      try {
        await app.driveFetch("https://www.googleapis.com/drive/v3/files/" + encodeURIComponent(fileId), {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ trashed: true })
        });
      } catch (_) {}
    }

    async function uploadMarkdownFile(filename, mdContent, parentId, description) {
      var boundary = "-------pltMd" + Math.random().toString(36).slice(2);
      var metaObj = { name: filename, parents: [parentId] };
      if (description) metaObj.description = description;
      var meta = JSON.stringify(metaObj);
      var body = "--" + boundary + "\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n" + meta +
        "\r\n--" + boundary + "\r\nContent-Type: text/markdown; charset=UTF-8\r\n\r\n" + mdContent +
        "\r\n--" + boundary + "--";
      var resp = await app.driveFetch("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,description", {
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
      var counts = countAnswered(activeDoc, answers);

      if (!forceDownload && counts.total > 0 && counts.done < counts.total) {
        var ok = window.confirm(
          "You answered " + counts.done + " of " + counts.total + " questions.\n\n" +
          "Submit now for review? (Press Cancel and click 'Save Progress' to finish the rest later.)"
        );
        if (!ok) return;
      }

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

      if (draftSaveTimer) {
        clearTimeout(draftSaveTimer);
        draftSaveTimer = null;
      }
      submitBtn.disabled = true;
      submitBtn.textContent = "Uploading submission...";
      try {
        await ensureWorksheetFolders();
        await uploadMarkdownFile(filename, mdOut, subFolderId, "submitted:" + counts.done + "/" + counts.total);
        if (activeDraftFileId) {
          await trashDriveFile(activeDraftFileId);
          activeDraftFileId = "";
        }
        draftDirty = false;
        try { localStorage.removeItem(draftKey(activeDoc)); } catch (_) {}
        setDraftStatus("Submitted \u00b7 " + counts.done + "/" + counts.total + " \u2713");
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

    function parseProgressTag(desc, prefix) {
      if (!desc) return null;
      var m = String(desc).match(new RegExp(prefix + ":(\\d+)\\/(\\d+)"));
      if (!m) return null;
      return { done: parseInt(m[1], 10), total: parseInt(m[2], 10) };
    }

    async function refreshWorksheets() {
      if (!app.isConnected()) {
        statusEl.textContent = "Click 'Sign in to Drive' in the top bar to load road_to_B1/" + app.getLang() + "/worksheets/, or try the sample below.";
        return;
      }
      statusEl.textContent = "Loading worksheets from road_to_B1/" + app.getLang() + "/worksheets/...";
      try {
        await ensureWorksheetFolders();
        var qWs = "'" + wsFolderId + "' in parents and name contains '.md' and trashed = false";
        var qSub = "'" + subFolderId + "' in parents and name contains '.md' and trashed = false";
        var qDraft = "'" + draftsFolderId + "' in parents and name contains '_draft.json' and trashed = false";
        var res = await Promise.all([
          app.driveFetch("https://www.googleapis.com/drive/v3/files?q=" + encodeURIComponent(qWs) + "&fields=files(id,name,modifiedTime)&orderBy=modifiedTime desc&pageSize=100").then(function(r) { return r.json(); }),
          app.driveFetch("https://www.googleapis.com/drive/v3/files?q=" + encodeURIComponent(qSub) + "&fields=files(id,name,modifiedTime,description)&orderBy=modifiedTime desc&pageSize=200").then(function(r) { return r.json(); }),
          app.driveFetch("https://www.googleapis.com/drive/v3/files?q=" + encodeURIComponent(qDraft) + "&fields=files(id,name,modifiedTime,description)&orderBy=modifiedTime desc&pageSize=100").then(function(r) { return r.json(); })
        ]);
        var wsFiles = (res[0] && res[0].files) || [];
        var subFiles = (res[1] && res[1].files) || [];
        var draftFiles = (res[2] && res[2].files) || [];

        // Map latest submission/feedback file per worksheet stem
        var latestSubByStem = {};
        subFiles.forEach(function(sf) {
          var m = sf.name.match(/^(.+?)_r(\d+)_(feedback|done|\d{4}-\d{2}-\d{2}_\d{4})\.md$/i);
          var stem = baseWorksheetId(m ? m[1] : sf.name.replace(/\.md$/i, ""));
          var round = m ? parseInt(m[2], 10) : 1;
          var kind = m ? m[3].toLowerCase() : "submitted";
          var state = kind === "feedback" ? "feedback" : (kind === "done" ? "done" : "submitted");
          if (!latestSubByStem[stem]) {
            latestSubByStem[stem] = { file: sf, round: round, state: state, progress: parseProgressTag(sf.description, "submitted") };
          }
        });

        // Map latest Drive draft per (stem, round)
        var draftByStemRound = {};
        draftFiles.forEach(function(df) {
          var dm = df.name.match(/^(.+?)_r(\d+)_draft\.json$/i);
          if (!dm) return;
          var key = baseWorksheetId(dm[1]) + "_r" + parseInt(dm[2], 10);
          if (!draftByStemRound[key]) {
            draftByStemRound[key] = { file: df, round: parseInt(dm[2], 10), progress: parseProgressTag(df.description, "draft") };
          }
        });

        listEl.innerHTML = "";
        var feedbackCount = 0;
        if (!wsFiles.length) {
          statusEl.textContent = "Connected! No .md worksheets in road_to_B1/" + app.getLang() + "/worksheets/ yet.";
          return;
        }

        wsFiles.forEach(function(f) {
          var stem = baseWorksheetId(f.name.replace(/\.md$/i, ""));
          var sub = latestSubByStem[stem];
          var activeRound = (sub && sub.state === "feedback") ? sub.round : 1;
          var driveDraft = draftByStemRound[stem + "_r" + activeRound] || null;
          var localDraft = readLocalDraft(draftKeyFor(stem, activeRound));
          var hasLocalProgress = !!(localDraft && localDraft.answered > 0);
          var draftProgress = (driveDraft && driveDraft.progress)
            || (hasLocalProgress ? { done: localDraft.answered, total: localDraft.total || 0 } : null);
          var hasDraft = !!(driveDraft || hasLocalProgress);

          var targetFile = (sub && (sub.state === "feedback" || sub.state === "done")) ? sub.file : f;
          var badgeText = "NEW";
          var badgeClass = "badge-new";
          var subLabel = f.modifiedTime ? f.modifiedTime.slice(0, 10) : "";

          if (sub && sub.state === "done") {
            badgeText = "DONE \u2713";
            badgeClass = "badge-done";
            subLabel = "Completed";
          } else if (sub && sub.state === "feedback") {
            feedbackCount += 1;
            badgeText = "FEEDBACK \u00b7 R" + sub.round;
            badgeClass = "badge-due";
            subLabel = draftProgress && draftProgress.done > 0
              ? ("Draft saved (" + draftProgress.done + "/" + draftProgress.total + ") \u2014 continue Round " + sub.round)
              : ("Agent added feedback \u2014 tap for Round " + sub.round);
          } else if (hasDraft) {
            badgeText = draftProgress && draftProgress.total
              ? ("IN PROGRESS \u00b7 " + draftProgress.done + "/" + draftProgress.total)
              : "IN PROGRESS";
            badgeClass = "badge-due";
            var draftDate = (driveDraft && driveDraft.file.modifiedTime) ? driveDraft.file.modifiedTime.slice(0, 10) : "saved locally";
            subLabel = "Saved draft (" + draftDate + ") \u2014 tap to continue";
          } else if (sub && sub.state === "submitted") {
            if (sub.progress && sub.progress.total > 0 && sub.progress.done < sub.progress.total) {
              badgeText = "PARTIAL R" + sub.round + " \u00b7 " + sub.progress.done + "/" + sub.progress.total;
              badgeClass = "badge-due";
              subLabel = "Tap to resume & finish remaining questions";
            } else {
              badgeText = "SUBMITTED R" + sub.round;
              badgeClass = "badge-done";
              subLabel = "Submitted " + (sub.file.modifiedTime || "").slice(0, 10) + " \u2014 tap to view or continue";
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
              var fetchTasks = [
                app.driveFetch("https://www.googleapis.com/drive/v3/files/" + encodeURIComponent(targetFile.id) + "?alt=media").then(function(r) { return r.text(); })
              ];
              if (driveDraft) {
                fetchTasks.push(
                  app.driveFetch("https://www.googleapis.com/drive/v3/files/" + encodeURIComponent(driveDraft.file.id) + "?alt=media")
                    .then(function(r) { return r.json(); })
                    .catch(function() { return null; })
                );
              } else if (sub && sub.state === "submitted") {
                fetchTasks.push(
                  app.driveFetch("https://www.googleapis.com/drive/v3/files/" + encodeURIComponent(sub.file.id) + "?alt=media")
                    .then(function(r) { return r.text(); })
                    .catch(function() { return null; })
                );
              }

              var loaded = await Promise.all(fetchTasks);
              var txt = loaded[0];
              var remoteDraft = null;
              if (driveDraft && loaded[1] && typeof loaded[1] === "object") {
                remoteDraft = Object.assign({ source: "drive" }, loaded[1]);
              } else if (!driveDraft && sub && sub.state === "submitted" && typeof loaded[1] === "string") {
                var parsedTmp = parseWorksheetMarkdown(txt);
                var extracted = extractAnswersFromSubmissionMarkdown(loaded[1], parsedTmp);
                if (extracted.answeredCount > 0) {
                  var subTs = sub.file.modifiedTime ? Date.parse(sub.file.modifiedTime) : Date.now();
                  remoteDraft = {
                    answers: extracted.answers,
                    unsure: extracted.unsure,
                    ts: isNaN(subTs) ? Date.now() : subTs,
                    source: "submission"
                  };
                }
              }

              openWorksheet(txt, {
                isDemo: false,
                fileId: targetFile.id,
                name: targetFile.name,
                draftFileId: driveDraft ? driveDraft.file.id : "",
                remoteDraft: remoteDraft
              });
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
    backBtn.addEventListener("click", async function() {
      if (draftDirty && canSyncCloudDraft()) {
        await saveDraftToDrive(false);
      }
      formView.classList.add("hidden");
      listView.classList.remove("hidden");
      if (app.isConnected()) refreshWorksheets();
    });
    if (saveBtn) saveBtn.addEventListener("click", function() { saveDraftToDrive(true); });
    if (saveTopBtn) saveTopBtn.addEventListener("click", function() { saveDraftToDrive(true); });
    document.addEventListener("visibilitychange", function() {
      if (document.visibilityState === "hidden" && draftDirty && canSyncCloudDraft()) {
        saveDraftToDrive(false);
      }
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
    extractAnswersFromSubmissionMarkdown: extractAnswersFromSubmissionMarkdown,
    mergeDraftStates: mergeDraftStates,
    initPracticeUI: initPracticeUI
  };
});
