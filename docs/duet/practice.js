/* Interactive Single-File Markdown Worksheet Engine for Personalized Language Tutor PWA.
 *
 * Every worksheet lives in ONE single Markdown file (`road_to_B1/<lang>/worksheets/<id>.md`)
 * across its entire lifecycle: open -> in_progress -> submitted -> feedback -> ... -> done.
 *
 * Supported markup:
 *   - YAML-lite frontmatter (id, title, lesson, type, round, status, answered, unsure, updated_at, submitted_at, focus_kcs)
 *   - [[input:q1 | placeholder="..." | unsure="true"]]
 *   - [[textarea:q2 | placeholder="..." | unsure="true"]]
 *   - [[radio:q3 | unsure="true"]] followed by `- ( ) Option` / `- (x) Option`
 *   - [[check:q4 | unsure="true"]] followed by `- [ ] Option` / `- [x] Option`
 *   - In-progress text drafts: `[[draft:q1]]\n...\n[[/draft]]`
 *   - Submitted round responses & agent feedback blockquotes:
 *       `> **Ronde N (q1):** ...`
 *       `> **Feedback (Ronde N):** ...`
 *       `> **Status:** ✅`
 *   - Hidden `:::answer-key ... :::` (never rendered in UI, preserved verbatim on Drive saves)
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
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function renderInlineMd(text) {
    var s = escapeHtml(text);
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return s;
  }

  function hasFieldAnswer(v) {
    return Array.isArray(v) ? v.length > 0 : !!(v && String(v).trim());
  }

  function parseFrontmatter(mdText) {
    var raw = String(mdText || "").replace(/\r\n/g, "\n");
    var meta = {
      id: "",
      title: "",
      lesson: "",
      theme: "",
      type: "worksheet",
      round: 1,
      status: "open",
      answered: "",
      unsure: [],
      updated_at: "",
      submitted_at: "",
      focus_kcs: [],
      feedback_delay: null,
      feedback_release_at: ""
    };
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
        } else if (key === "feedback_delay") {
          var d = parseInt(val, 10);
          meta.feedback_delay = isNaN(d) ? null : Math.max(0, d);
        } else {
          meta[key] = val.replace(/^["']|["']$/g, "");
        }
      });
    }
    return { meta: meta, body: body };
  }

  function extractAnswerKeyBlock(body) {
    var m = String(body || "").match(/:::answer-key[\s\S]*?:::/i);
    return m ? m[0].trim() : "";
  }

  function stripAnswerKey(body) {
    return String(body || "").replace(/:::answer-key[\s\S]*?:::/gi, "").trim();
  }

  function isFeedbackLocked(meta, nowMs) {
    if (!meta) return false;
    var st = String(meta.status || "").toLowerCase();
    if (st !== "graded_pending") return false;
    if (!meta.feedback_release_at) return false;
    var releaseMs = Date.parse(meta.feedback_release_at);
    if (isNaN(releaseMs)) return false;
    var now = typeof nowMs === "number" ? nowMs : Date.now();
    return now < releaseMs;
  }

  function effectiveWorksheetStatus(meta, nowMs) {
    var st = String((meta && meta.status) || "open").toLowerCase();
    if (st === "graded_pending") {
      return isFeedbackLocked(meta, nowMs) ? "graded_pending" : "feedback";
    }
    return st;
  }

  function formatReleaseClock(isoStr, nowMs) {
    var releaseMs = Date.parse(isoStr || "");
    if (isNaN(releaseMs)) return "";
    var d = new Date(releaseMs);
    var hhmm = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
    var now = typeof nowMs === "number" ? nowMs : Date.now();
    var mins = Math.max(1, Math.ceil((releaseMs - now) / 60000));
    return hhmm + " (in " + mins + " min)";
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
    var answerKeyBlock = extractAnswerKeyBlock(parsed.body);
    var cleanBody = stripAnswerKey(parsed.body);
    var lines = cleanBody.split("\n");
    var blocks = [];
    var fields = [];
    var fieldsById = {};
    var currentRound = parseInt(parsed.meta.round || 1, 10) || 1;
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
          hasCustomPlaceholder: !!attrs.placeholder,
          unsure: attrs.unsure === "true",
          draftValue: "",
          submittedValue: null,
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
        // Optional in-file draft tag right after field: [[draft:id]]...[[/draft]]
        while (i < lines.length && !lines[i].trim()) i += 1;
        if (i < lines.length) {
          var dm = lines[i].trim().match(/^\[\[draft:([a-zA-Z0-9_-]+)(?:\s*\|\s*(.*))?\]\]$/);
          if (dm && dm[1] === fId) {
            var dAttrs = parseFieldAttrs(dm[2] || "");
            if (dAttrs.unsure === "true") field.unsure = true;
            i += 1;
            var dLines = [];
            while (i < lines.length && lines[i].trim() !== "[[/draft]]") {
              dLines.push(lines[i]);
              i += 1;
            }
            if (i < lines.length && lines[i].trim() === "[[/draft]]") i += 1;
            field.draftValue = dLines.join("\n").trim();
          }
        }
        fields.push(field);
        fieldsById[fId] = field;
        blocks.push({ type: "field", field: field });
        continue;
      }

      // Orphan [[draft:...]] block (skip cleanly)
      var orphanDraft = trimmed.match(/^\[\[draft:([a-zA-Z0-9_-]+)(?:\s*\|\s*(.*))?\]\]$/);
      if (orphanDraft) {
        i += 1;
        while (i < lines.length && lines[i].trim() !== "[[/draft]]") i += 1;
        if (i < lines.length && lines[i].trim() === "[[/draft]]") i += 1;
        continue;
      }

      // Blockquote (submitted responses, agent feedback, or status)
      if (trimmed.startsWith(">")) {
        var calloutGroups = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          var qContent = lines[i].trim().replace(/^>\s?/, "");
          if (/^\*\*(?:Feedback|Status|Ronde\s+\d+|Round\s+\d+)/i.test(qContent) || calloutGroups.length === 0) {
            calloutGroups.push(qContent);
          } else {
            // Continuation line of previous multi-line callout
            calloutGroups[calloutGroups.length - 1] += "\n" + qContent;
          }
          i += 1;
        }
        calloutGroups.forEach(function(ql) {
          var kind = "note";
          var roundNum = 0;
          var fieldId = "";
          if (/^\*\*Feedback/i.test(ql)) {
            kind = "feedback";
          } else if (/^\*\*Status/i.test(ql)) {
            kind = "status";
          } else {
            var am = ql.match(/^\*\*(?:Ronde|Round)\s+(\d+)(?:\s*\(([a-zA-Z0-9_-]+)\))?:\*\*\s*([\s\S]*)$/i);
            if (am) {
              kind = "attempt";
              roundNum = parseInt(am[1], 10) || 0;
              fieldId = am[2] || "";
              if (fieldId && roundNum === currentRound && fieldsById[fieldId]) {
                var rawVal = (am[3] || "").trim();
                var wasUnsure = false;
                if (/\s*`\?`\s*$/.test(rawVal)) {
                  wasUnsure = true;
                  rawVal = rawVal.replace(/\s*`\?`\s*$/, "").trim();
                }
                if (wasUnsure) fieldsById[fieldId].unsure = true;
                if (rawVal && rawVal !== "_(leeg)_" && rawVal !== "_(geen)_") {
                  fieldsById[fieldId].submittedValue = rawVal;
                }
              }
            }
          }
          blocks.push({ type: "callout", kind: kind, text: ql, round: roundNum, fieldId: fieldId });
        });
        continue;
      }

      // Read-only radio / checkbox list items (e.g., on passed items where [[radio:...]] was removed)
      if (/^-\s*(?:\([ xX]\)|\[[ xX]\])\s+/.test(trimmed)) {
        var roLines = [];
        while (i < lines.length && /^-\s*(?:\([ xX]\)|\[[ xX]\])\s+/.test(lines[i].trim())) {
          roLines.push(lines[i].trim());
          i += 1;
        }
        blocks.push({ type: "readonly_list", lines: roLines });
        continue;
      }

      // Regular paragraph
      var pLines = [trimmed];
      i += 1;
      while (i < lines.length) {
        var nxt = lines[i].trim();
        if (
          !nxt ||
          /^---+$/.test(nxt) ||
          /^#{1,3}\s+/.test(nxt) ||
          /^\[\[(input|textarea|radio|check|draft):/.test(nxt) ||
          nxt.startsWith(">") ||
          /^-\s*(?:\([ xX]\)|\[[ xX]\])\s+/.test(nxt)
        ) {
          break;
        }
        pLines.push(nxt);
        i += 1;
      }
      blocks.push({ type: "paragraph", text: pLines.join(" ") });
    }

    return {
      meta: parsed.meta,
      blocks: blocks,
      fields: fields,
      cleanBody: cleanBody,
      answerKeyBlock: answerKeyBlock
    };
  }

  function extractInitialState(parsedDoc) {
    var answers = {};
    var unsure = {};
    if (!parsedDoc || !Array.isArray(parsedDoc.fields)) return { answers: answers, unsure: unsure };
    parsedDoc.fields.forEach(function(f) {
      if (f.unsure) unsure[f.id] = true;
      if (f.type === "radio") {
        var hit = f.options.find(function(o) { return o.checked; });
        if (hit) answers[f.id] = hit.label;
        else if (f.submittedValue) answers[f.id] = f.submittedValue;
      } else if (f.type === "check") {
        var checked = f.options.filter(function(o) { return o.checked; }).map(function(o) { return o.label; });
        if (checked.length) answers[f.id] = checked;
        else if (f.submittedValue) answers[f.id] = f.submittedValue.split(/,\s*/).filter(Boolean);
        else answers[f.id] = [];
      } else {
        if (f.draftValue) answers[f.id] = f.draftValue;
        else if (f.submittedValue) answers[f.id] = f.submittedValue;
      }
    });
    return { answers: answers, unsure: unsure };
  }

  function formatFieldMarker(f, isUnsure) {
    var attrs = [];
    if (f.hasCustomPlaceholder && f.placeholder) {
      attrs.push('placeholder="' + String(f.placeholder).replace(/"/g, "'") + '"');
    }
    if (isUnsure) {
      attrs.push('unsure="true"');
    }
    return "[[" + f.type + ":" + f.id + (attrs.length ? (" | " + attrs.join(" | ")) : "") + "]]";
  }

  /* Serialize the single-file worksheet back to Markdown.
   * mode: "draft" (status: in_progress or feedback, answers in [[draft:...]] / (x) / [x])
   *       "submit" (status: submitted, answers in `> **Ronde N (id):** ...` tags)
   * Preserves `:::answer-key ... :::` verbatim at the bottom.
   */
  function serializeWorksheetMarkdown(parsedDoc, answersMap, unsureMap, mode, nowIso) {
    var meta = parsedDoc.meta || {};
    var roundNum = parseInt(meta.round || 1, 10) || 1;
    var isSubmit = mode === "submit";
    var iso = nowIso || new Date().toISOString();
    var shortStamp = iso.slice(0, 16).replace("T", " ");
    var answeredCount = 0;
    var unsureIds = [];

    parsedDoc.fields.forEach(function(f) {
      var val = answersMap[f.id];
      if (hasFieldAnswer(val)) answeredCount += 1;
      if (unsureMap[f.id]) unsureIds.push(f.id);
    });

    var prevStatus = effectiveWorksheetStatus(meta);
    var nextStatus = isSubmit
      ? "submitted"
      : (prevStatus === "feedback" ? "feedback" : (answeredCount > 0 ? "in_progress" : "open"));

    var out = [];
    out.push("---");
    out.push("id: " + (meta.id || "worksheet"));
    out.push("title: " + (meta.title || meta.id || "Worksheet"));
    if (meta.lesson) out.push("lesson: " + meta.lesson);
    if (meta.theme) out.push("theme: " + meta.theme);
    out.push("type: " + (meta.type || "worksheet"));
    out.push("round: " + roundNum);
    out.push("status: " + nextStatus);
    out.push("answered: " + answeredCount + "/" + parsedDoc.fields.length);
    out.push("unsure: [" + unsureIds.join(", ") + "]");
    out.push("updated_at: " + iso);
    if (isSubmit) {
      out.push("submitted_at: " + shortStamp);
    } else if (meta.submitted_at && prevStatus === "feedback") {
      out.push("submitted_at: " + meta.submitted_at);
    }
    if (meta.feedback_delay !== null && meta.feedback_delay !== undefined && meta.feedback_delay !== "") {
      out.push("feedback_delay: " + meta.feedback_delay);
    }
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
      } else if (b.type === "readonly_list") {
        b.lines.forEach(function(ln) { out.push(ln); });
        out.push("");
      } else if (b.type === "callout") {
        // When re-saving or re-submitting the SAME round, drop the old current-round attempt
        // callout for any still-open field so it is cleanly replaced without duplicates.
        if (b.kind === "attempt" && b.round === roundNum && b.fieldId) {
          var stillOpen = parsedDoc.fields.some(function(f) { return f.id === b.fieldId; });
          if (stillOpen) return;
        }
        var cLines = String(b.text || "").split("\n");
        cLines.forEach(function(cl) { out.push("> " + cl); });
        out.push("");
      } else if (b.type === "field") {
        var f = b.field;
        var val = answersMap[f.id];
        var isUnsure = !!unsureMap[f.id];
        var flagSuffix = isUnsure ? " `?`" : "";

        // Keep interactive marker so the single file stays editable across rounds / re-edits
        out.push(formatFieldMarker(f, !isSubmit && isUnsure));

        if (f.type === "radio") {
          var chosen = val ? String(val) : "";
          f.options.forEach(function(opt) {
            out.push("- (" + (opt.label === chosen ? "x" : " ") + ") " + opt.label);
          });
          if (isSubmit) {
            out.push("> **Ronde " + roundNum + " (" + f.id + "):** " + (chosen || "_(leeg)_") + flagSuffix);
          }
          out.push("");
        } else if (f.type === "check") {
          var chosenList = Array.isArray(val) ? val : [];
          f.options.forEach(function(opt) {
            var hit = chosenList.indexOf(opt.label) !== -1;
            out.push("- [" + (hit ? "x" : " ") + "] " + opt.label);
          });
          if (isSubmit) {
            out.push("> **Ronde " + roundNum + " (" + f.id + "):** " + (chosenList.length ? chosenList.join(", ") : "_(geen)_") + flagSuffix);
          }
          out.push("");
        } else {
          var txt = val ? String(val).trim().replace(/\r\n/g, "\n") : "";
          if (isSubmit) {
            var quotedTxt = txt ? txt.replace(/\n/g, "\n> ") : "_(leeg)_";
            out.push("> **Ronde " + roundNum + " (" + f.id + "):** " + quotedTxt + flagSuffix);
          } else if (txt) {
            out.push("[[draft:" + f.id + "]]");
            out.push(txt);
            out.push("[[/draft]]");
          }
          out.push("");
        }
      }
    });

    var bodyOut = out.join("\n").replace(/\n{3,}/g, "\n\n").trim();
    if (parsedDoc.answerKeyBlock) {
      bodyOut += "\n\n" + parsedDoc.answerKeyBlock;
    }
    return bodyOut + "\n";
  }

  // Backward-compatible alias for tests/callers
  function buildSubmissionMarkdown(parsedDoc, answersMap, unsureMap, nowIso) {
    return serializeWorksheetMarkdown(parsedDoc, answersMap, unsureMap, "submit", nowIso);
  }

  function sortWorksheets(entries, nowMs) {
    return (entries || []).slice().sort(function(a, b) {
      var aDone = effectiveWorksheetStatus(a && a.meta, nowMs) === "done" ? 1 : 0;
      var bDone = effectiveWorksheetStatus(b && b.meta, nowMs) === "done" ? 1 : 0;
      if (aDone !== bDone) return aDone - bDone;
      var aMod = a && a.file && a.file.modifiedTime ? Date.parse(a.file.modifiedTime) : 0;
      var bMod = b && b.file && b.file.modifiedTime ? Date.parse(b.file.modifiedTime) : 0;
      return (isNaN(bMod) ? 0 : bMod) - (isNaN(aMod) ? 0 : aMod);
    });
  }

  var WORKSHEET_STATUS_ORDER = {
    feedback: 0,
    in_progress: 1,
    open: 2,
    graded_pending: 3,
    submitted: 4,
    done: 5
  };

  function prettifyGroupSlug(slug) {
    return String(slug || "")
      .replace(/[_-]+/g, " ")
      .replace(/\s+/g, " ")
      .trim()
      .replace(/\b[a-z]/g, function(ch) { return ch.toUpperCase(); });
  }

  function deriveWorksheetGroup(entry) {
    var meta = (entry && entry.meta) || {};
    var file = (entry && entry.file) || {};
    var theme = String(meta.theme || meta.group || "").trim();
    var type = String(meta.type || "").trim().toLowerCase();
    var lessonRaw = String(meta.lesson || "").trim();
    var idOrName = String(meta.id || file.name || "").trim();

    if (type === "checkpoint" || /^checkpoint/i.test(lessonRaw) || /^checkpoint/i.test(idOrName)) {
      return {
        key: "checkpoints",
        label: "Checkpoints",
        stripPrefix: "Checkpoints",
        theme: "",
        kind: "checkpoint",
        lessonNum: 0
      };
    }

    var lesMatch = lessonRaw.match(/^(les|lesson|lezione|leccion|leçon|lektion)\s*0*(\d+)$/i)
      || idOrName.match(/^(les|lesson|lezione|leccion|leçon|lektion)0*(\d+)(?:[_-]|$)/i);
    if (lesMatch) {
      var prefix = lesMatch[1].charAt(0).toUpperCase() + lesMatch[1].slice(1).toLowerCase();
      var num = parseInt(lesMatch[2], 10) || 0;
      var baseLabel = prefix + " " + num;
      return {
        key: "lesson:" + prefix.toLowerCase() + ":" + num,
        label: baseLabel,
        stripPrefix: baseLabel,
        theme: theme,
        kind: "lesson",
        lessonNum: num
      };
    }

    if (theme) {
      return {
        key: "theme:" + theme.toLowerCase(),
        label: theme,
        stripPrefix: theme,
        theme: "",
        kind: "theme",
        lessonNum: 0
      };
    }

    if (lessonRaw) {
      return {
        key: "theme:" + lessonRaw.toLowerCase(),
        label: prettifyGroupSlug(lessonRaw),
        stripPrefix: prettifyGroupSlug(lessonRaw),
        theme: "",
        kind: "theme",
        lessonNum: 0,
        inferLabelFromTitles: true
      };
    }

    return {
      key: "other",
      label: "Other",
      stripPrefix: "",
      theme: "",
      kind: "other",
      lessonNum: 0
    };
  }

  function stripGroupPrefixFromTitle(title, groupLabel) {
    var t = String(title || "").trim();
    var g = String(groupLabel || "").trim();
    if (!t || !g) return t;
    var escaped = g.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    var re = new RegExp("^" + escaped + "\\s*(?:[\u2014\u2013:-]+)\\s*", "i");
    var stripped = t.replace(re, "").trim();
    return stripped || t;
  }

  function inferSharedThemeTitle(entries, fallbackLabel) {
    var prefixes = [];
    (entries || []).forEach(function(e) {
      var t = String((e && e.meta && e.meta.title) || "").trim();
      var m = t.match(/^(.+?)\s+(?:[\u2014\u2013-])\s+.+$/);
      if (m && m[1].trim().length >= 3) {
        prefixes.push(m[1].trim());
      }
    });
    if (!prefixes.length) return fallbackLabel;
    var first = prefixes[0];
    var allSame = prefixes.every(function(p) { return p.toLowerCase() === first.toLowerCase(); });
    return allSame ? first : fallbackLabel;
  }

  function groupWorksheets(entries, nowMs) {
    var byKey = {};
    var groups = [];

    (entries || []).forEach(function(entry) {
      var info = deriveWorksheetGroup(entry);
      var g = byKey[info.key];
      if (!g) {
        g = {
          key: info.key,
          label: info.label,
          stripPrefix: info.stripPrefix || info.label,
          theme: info.theme || "",
          kind: info.kind,
          lessonNum: info.lessonNum,
          inferLabelFromTitles: !!info.inferLabelFromTitles,
          entries: [],
          total: 0,
          doneCount: 0,
          incompleteCount: 0,
          feedbackCount: 0,
          lockedCount: 0,
          submittedCount: 0,
          latestModMs: 0,
          allDone: false,
          defaultOpen: true
        };
        byKey[info.key] = g;
        groups.push(g);
      } else if (!g.theme && info.theme) {
        g.theme = info.theme;
      }
      g.entries.push(entry);
      var st = effectiveWorksheetStatus(entry && entry.meta, nowMs);
      g.total += 1;
      if (st === "done") g.doneCount += 1;
      else g.incompleteCount += 1;
      if (st === "feedback") g.feedbackCount += 1;
      if (st === "graded_pending") g.lockedCount += 1;
      if (st === "submitted") g.submittedCount += 1;
      var modMs = entry && entry.file && entry.file.modifiedTime ? Date.parse(entry.file.modifiedTime) : 0;
      if (!isNaN(modMs) && modMs > g.latestModMs) g.latestModMs = modMs;
    });

    groups.forEach(function(g) {
      if (g.inferLabelFromTitles) {
        g.label = inferSharedThemeTitle(g.entries, g.label);
        g.stripPrefix = g.label;
      } else if (g.kind === "lesson" && g.theme) {
        g.label = g.label + " \u2014 " + g.theme;
      }
      delete g.inferLabelFromTitles;
      g.allDone = g.total > 0 && g.doneCount === g.total;
      g.defaultOpen = !g.allDone;

      g.entries.sort(function(a, b) {
        var sa = effectiveWorksheetStatus(a && a.meta, nowMs);
        var sb = effectiveWorksheetStatus(b && b.meta, nowMs);
        var oa = sa in WORKSHEET_STATUS_ORDER ? WORKSHEET_STATUS_ORDER[sa] : 9;
        var ob = sb in WORKSHEET_STATUS_ORDER ? WORKSHEET_STATUS_ORDER[sb] : 9;
        if (oa !== ob) return oa - ob;
        var ta = String((a && a.meta && a.meta.title) || (a && a.file && a.file.name) || "");
        var tb = String((b && b.meta && b.meta.title) || (b && b.file && b.file.name) || "");
        return ta.localeCompare(tb, undefined, { numeric: true, sensitivity: "base" });
      });
    });

    groups.sort(function(a, b) {
      if (a.allDone !== b.allDone) return a.allDone ? 1 : -1;
      if (!a.allDone) {
        var aFb = a.feedbackCount > 0 ? 1 : 0;
        var bFb = b.feedbackCount > 0 ? 1 : 0;
        if (aFb !== bFb) return bFb - aFb;
      }
      if (a.kind === "lesson" && b.kind === "lesson" && a.lessonNum !== b.lessonNum) {
        return b.lessonNum - a.lessonNum;
      }
      if (b.latestModMs !== a.latestModMs) return b.latestModMs - a.latestModMs;
      return a.label.localeCompare(b.label, undefined, { numeric: true, sensitivity: "base" });
    });

    return groups;
  }

  /* Decide whether an offline localStorage buffer should override the Drive file.
   * Drive is ALWAYS the single source of truth:
   *  - If Drive status is "submitted" or "done", never apply stale local edits.
   *  - Otherwise, only apply local edits if they are strictly newer than Drive's updated_at/modifiedTime.
   */
  function shouldUseLocalOfflineDraft(localDraft, remoteMeta, remoteModifiedMs) {
    if (!localDraft || !localDraft.ts) return false;
    var st = effectiveWorksheetStatus(remoteMeta);
    if (st === "submitted" || st === "done" || st === "graded_pending") return false;
    var remoteRound = parseInt((remoteMeta && remoteMeta.round) || 1, 10) || 1;
    if ((parseInt(localDraft.round || 1, 10) || 1) !== remoteRound) return false;
    var metaTs = remoteMeta && remoteMeta.updated_at ? Date.parse(remoteMeta.updated_at) : 0;
    var remoteTs = Math.max(isNaN(metaTs) ? 0 : metaTs, remoteModifiedMs || 0);
    return localDraft.ts > remoteTs + 3000;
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
    var reviewBtn = document.getElementById("practice-review-btn");
    var editBtn = document.getElementById("practice-edit-btn");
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
    var activeDoc = null;
    var activeSource = null;
    var isEditingMode = true;
    var saveTimer = null;
    var dirty = false;
    var saving = false;
    var savePromise = null;
    var submitting = false;
    var reviewingFiles = {};
    var groupOpenState = {};
    var openRequestSeq = 0;
    var answers = {};
    var unsure = {};

    function isViewingWorksheet(fileId) {
      return !!(fileId && formView && !formView.classList.contains("hidden") && activeSource && activeSource.fileId === fileId);
    }

    function baseWorksheetId(docOrId) {
      var id = typeof docOrId === "string" ? docOrId : ((docOrId && docOrId.meta && docOrId.meta.id) || "worksheet");
      return String(id).replace(/[^a-zA-Z0-9_-]/g, "_").toLowerCase();
    }

    function offlineKey(doc) {
      return "plt_ws_offline_" + app.getLang() + "_" + baseWorksheetId(doc);
    }

    function metaCacheKey(fileId) {
      return "plt_ws_meta_" + app.getLang() + "_" + fileId;
    }

    function readLocalBuffer(key) {
      try {
        var raw = localStorage.getItem(key);
        return raw ? JSON.parse(raw) : null;
      } catch (_) {
        return null;
      }
    }

    function clearLocalBuffer(doc) {
      if (!doc) return;
      try {
        localStorage.removeItem(offlineKey(doc));
        // Clean up any legacy pre-single-file keys too
        localStorage.removeItem("plt_ws_draft_" + app.getLang() + "_" + baseWorksheetId(doc) + "_r" + (doc.meta.round || 1));
      } catch (_) {}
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

    function hasDriveFile() {
      return !!(activeDoc && activeDoc.fields.length > 0 && activeSource && !activeSource.isDemo && activeSource.fileId);
    }

    function canSyncDrive() {
      return !!(hasDriveFile() && app.isConnected());
    }

    function formatClockNow() {
      var d = new Date();
      return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
    }

    function saveLocalBuffer() {
      if (!activeDoc) return;
      var c = countAnswered(activeDoc, answers);
      try {
        localStorage.setItem(offlineKey(activeDoc), JSON.stringify({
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

    function updateProgress() {
      if (!activeDoc) return;
      var c = countAnswered(activeDoc, answers);
      var flags = 0;
      activeDoc.fields.forEach(function(f) {
        if (unsure[f.id]) flags += 1;
      });
      if (c.total === 0) {
        formProgress.textContent = "Completed worksheet (read-only)";
      } else {
        formProgress.textContent = "Answered: " + c.done + " / " + c.total + (flags ? (" \u00b7 Flagged ?: " + flags) : "");
      }
    }

    async function patchDriveWorksheet(fileId, mdContent) {
      var resp = await app.driveFetch(
        "https://www.googleapis.com/upload/drive/v3/files/" + encodeURIComponent(fileId) + "?uploadType=media&fields=id,name,modifiedTime",
        {
          method: "PATCH",
          headers: { "Content-Type": "text/markdown; charset=UTF-8" },
          body: mdContent
        }
      );
      return resp.json();
    }

    async function saveProgressToDrive(manual) {
      if (!activeDoc || !activeDoc.fields.length || !isEditingMode || submitting) return false;
      saveLocalBuffer();
      var c = countAnswered(activeDoc, answers);
      var canAttemptDrive = manual ? hasDriveFile() : canSyncDrive();
      if (!canAttemptDrive) {
        if (!hasDriveFile()) dirty = false;
        if (manual) {
          setDraftStatus("Saved in this browser (" + c.done + "/" + c.total + ") \u2713 \u2014 sign in to Drive to sync across devices.");
        }
        return true;
      }
      if (saveTimer) {
        clearTimeout(saveTimer);
        saveTimer = null;
      }
      if (saving) return false;
      var doc = activeDoc;
      var source = activeSource;
      var fileId = source.fileId;
      saving = true;
      if (saveBtn) saveBtn.disabled = true;
      if (saveTopBtn) saveTopBtn.disabled = true;
      setDraftStatus("Saving to Drive (" + c.done + "/" + c.total + ")...");
      var doSave = (async function() {
        try {
          var nowIso = new Date().toISOString();
          var mdOut = serializeWorksheetMarkdown(doc, answers, unsure, "draft", nowIso);
          if (submitting) return false;
          var res = await patchDriveWorksheet(fileId, mdOut);
          doc.meta.updated_at = nowIso;
          if (doc.meta.status === "open" && c.done > 0) doc.meta.status = "in_progress";
          if (res && res.modifiedTime) {
            source.modifiedTime = res.modifiedTime;
            try {
              localStorage.setItem(metaCacheKey(fileId), JSON.stringify({
                modifiedTime: res.modifiedTime,
                meta: Object.assign({}, doc.meta, { answered: c.done + "/" + c.total })
              }));
            } catch (_) {}
          }
          // Clear offline local buffer once Drive has the latest state!
          clearLocalBuffer(doc);
          if (activeDoc === doc && activeSource === source) {
            dirty = false;
            setDraftStatus("Saved to Drive \u00b7 " + c.done + "/" + c.total + " \u2713 (" + formatClockNow() + ")");
          }
          return true;
        } catch (err) {
          if (activeDoc === doc && activeSource === source) {
            setDraftStatus("Offline buffer saved \u2014 Drive sync failed: " + err.message);
          }
          return false;
        } finally {
          saving = false;
          savePromise = null;
          if (saveBtn) saveBtn.disabled = false;
          if (saveTopBtn) saveTopBtn.disabled = false;
        }
      })();
      savePromise = doSave;
      return doSave;
    }

    function scheduleAutoSave() {
      if (!canSyncDrive()) return;
      if (saveTimer) clearTimeout(saveTimer);
      setDraftStatus("Unsaved changes (auto-saving to Drive...)");
      saveTimer = setTimeout(function() {
        saveTimer = null;
        if (dirty && canSyncDrive()) saveProgressToDrive(false);
      }, 2200);
    }

    function markChanged() {
      if (!activeDoc) return;
      saveLocalBuffer();
      dirty = true;
      updateProgress();
      scheduleAutoSave();
    }

    function renderFormBody() {
      formBody.innerHTML = "";
      var round = activeDoc.meta.round || 1;
      var locked = isFeedbackLocked(activeDoc.meta);
      if (locked) {
        var lockBanner = document.createElement("div");
        lockBanner.className = "ws-callout ws-callout-note";
        lockBanner.innerHTML = "<strong>Graded \u2713</strong> \u2014 Feedback unlocks at <strong>" +
          escapeHtml(formatReleaseClock(activeDoc.meta.feedback_release_at)) +
          "</strong> so Round 2 works as spaced retrieval.";
        formBody.appendChild(lockBanner);
      }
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
        } else if (b.type === "readonly_list") {
          var ul = document.createElement("div");
          ul.className = "ws-options";
          ul.style.marginBottom = "8px";
          b.lines.forEach(function(ln) {
            var checked = /^-\s*(?:\([xX]\)|\[[xX]\])/.test(ln);
            var txt = ln.replace(/^-\s*(?:\([ xX]\)|\[[ xX]\])\s+/, "");
            var div = document.createElement("div");
            div.className = "ws-opt" + (checked ? " chosen" : "");
            div.style.cursor = "default";
            div.innerHTML = "<span>" + (checked ? "\u25cf" : "\u25cb") + "</span><span>" + renderInlineMd(txt) + "</span>";
            ul.appendChild(div);
          });
          formBody.appendChild(ul);
        } else if (b.type === "callout") {
          // While feedback is held (graded_pending), hide feedback, status, and summary callouts
          if (locked && (b.kind === "feedback" || b.kind === "status" || /^\*\*Samenvatting/i.test(b.text || ""))) {
            return;
          }
          // While editing, hide the current-round attempt callout for open fields (the live input replaces it)
          if (isEditingMode && b.kind === "attempt" && b.round === round && b.fieldId) {
            var openField = activeDoc.fields.some(function(f) { return f.id === b.fieldId; });
            if (openField) return;
          }
          var c = document.createElement("div");
          c.className = "ws-callout ws-callout-" + b.kind;
          c.innerHTML = renderInlineMd(b.text).replace(/\n/g, "<br>");
          formBody.appendChild(c);
        } else if (b.type === "field") {
          if (isEditingMode && !locked) {
            formBody.appendChild(renderFieldWidget(b.field));
          }
        }
      });
    }

    function updateFormChrome() {
      var round = activeDoc.meta.round || 1;
      var st = effectiveWorksheetStatus(activeDoc.meta);
      var hasFields = activeDoc.fields.length > 0;

      if (st === "graded_pending") {
        formBadge.textContent = "Graded \u00b7 Locked";
        formBadge.className = "badge-sm badge-done";
      } else if (st === "feedback") {
        formBadge.textContent = "Round " + round + " \u00b7 Feedback";
        formBadge.className = "badge-sm badge-due";
      } else if (st === "done") {
        formBadge.textContent = "Done \u2713";
        formBadge.className = "badge-sm badge-new";
      } else if (st === "submitted") {
        formBadge.textContent = "Submitted R" + round;
        formBadge.className = "badge-sm badge-done";
      } else if (st === "in_progress") {
        formBadge.textContent = "In Progress \u00b7 R" + round;
        formBadge.className = "badge-sm badge-due";
      } else {
        formBadge.textContent = "Round " + round;
        formBadge.className = "badge-sm badge-new";
      }

      var isDriveSheet = !!(activeSource && !activeSource.isDemo && activeSource.fileId);
      if (reviewBtn) {
        var isReviewing = !!(activeSource && activeSource.fileId && reviewingFiles[activeSource.fileId]);
        reviewBtn.classList.toggle("hidden", !(st === "submitted" && hasFields && !isEditingMode && isDriveSheet && app.getGraderUrl && app.getGraderUrl()));
        reviewBtn.disabled = isReviewing;
        reviewBtn.textContent = isReviewing ? "Reviewing..." : "Review with AI";
      }
      if (editBtn) editBtn.classList.toggle("hidden", !(st === "submitted" && hasFields && !isEditingMode));
      if (saveTopBtn) saveTopBtn.classList.toggle("hidden", !(hasFields && isEditingMode));
      if (actionRow) actionRow.classList.toggle("hidden", !(hasFields && isEditingMode));
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.textContent = isDriveSheet ? "Save Progress" : "Save Locally";
      }
      submitBtn.classList.toggle("hidden", !(hasFields && isEditingMode));
      submitBtn.disabled = false;
      submitBtn.textContent = isDriveSheet
        ? ("Submit Round " + round)
        : ("Download Round " + round + " (.md)");
      downloadMdBtn.classList.toggle("hidden", !(hasFields && isEditingMode) || !isDriveSheet);
    }

    function openWorksheet(mdText, sourceInfo) {
      openRequestSeq += 1;
      if (saveTimer) {
        clearTimeout(saveTimer);
        saveTimer = null;
      }
      activeDoc = parseWorksheetMarkdown(mdText);
      activeSource = sourceInfo || { isDemo: true };
      dirty = false;

      var initState = extractInitialState(activeDoc);
      answers = initState.answers;
      unsure = initState.unsure;

      var st = effectiveWorksheetStatus(activeDoc.meta);
      var remoteModMs = activeSource.modifiedTime ? Date.parse(activeSource.modifiedTime) : 0;
      var localBuf = readLocalBuffer(offlineKey(activeDoc));

      if (activeSource.isDemo) {
        if (localBuf && localBuf.answers) answers = Object.assign(answers, localBuf.answers);
        if (localBuf && localBuf.unsure) unsure = Object.assign(unsure, localBuf.unsure);
      } else if (shouldUseLocalOfflineDraft(localBuf, activeDoc.meta, isNaN(remoteModMs) ? 0 : remoteModMs)) {
        if (localBuf.answers) answers = Object.assign(answers, localBuf.answers);
        if (localBuf.unsure) unsure = Object.assign(unsure, localBuf.unsure);
        dirty = true;
      } else {
        // Drive is equal or newer (or submitted/done/graded_pending) -> clear any stale local buffer!
        clearLocalBuffer(activeDoc);
      }

      isEditingMode = activeDoc.fields.length > 0 && st !== "submitted" && st !== "done" && st !== "graded_pending";

      formTitle.textContent = activeDoc.meta.title || activeDoc.meta.id || "Practice Worksheet";
      submitOk.classList.add("hidden");
      submitErr.classList.add("hidden");

      var c = countAnswered(activeDoc, answers);
      if (st === "done") {
        setDraftStatus("All items completed \u2713");
      } else if (st === "graded_pending") {
        setDraftStatus("Graded \u2713 \u2014 Feedback unlocks at " + formatReleaseClock(activeDoc.meta.feedback_release_at) + ".");
      } else if (st === "submitted") {
        setDraftStatus("Submitted (" + c.done + "/" + c.total + ") \u2014 waiting for agent review. Tap 'Edit Answers' to modify.");
      } else if (dirty) {
        setDraftStatus("Restored unsynced offline edits \u2014 syncing to Drive...");
      } else if (c.done > 0) {
        setDraftStatus("Loaded " + c.done + "/" + c.total + " saved answers from Drive \u2713");
      } else {
        setDraftStatus(canSyncDrive() ? "Auto-saves progress to Google Drive as you type." : "");
      }

      renderFormBody();
      updateFormChrome();
      updateProgress();

      listView.classList.add("hidden");
      formView.classList.remove("hidden");
      window.scrollTo(0, 0);

      if (dirty && canSyncDrive()) {
        saveProgressToDrive(false);
      }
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
        markChanged();
      });

      if (f.type === "input") {
        var inp = document.createElement("input");
        inp.type = "text";
        inp.className = "input ws-input";
        inp.placeholder = f.placeholder;
        inp.value = answers[f.id] || "";
        inp.addEventListener("input", function() {
          answers[f.id] = inp.value;
          markChanged();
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
          markChanged();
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
            markChanged();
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
            markChanged();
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

    async function ensureWorksheetsFolder() {
      var langId = await app.getLangFolderId();
      if (!wsFolderId) {
        wsFolderId = await app.findFolder("worksheets", langId);
        if (!wsFolderId) wsFolderId = await app.createFolder("worksheets", langId);
      }
    }

    function downloadMd(filename, content) {
      var blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = filename;
      a.click();
    }

    function isAllowedGraderUrl(raw) {
      var val = String(raw || "").trim().replace(/\/+$/, "");
      if (!val) return false;
      try {
        var u = new URL(val);
        if (u.username || u.password || u.search || u.hash) return false;
        if (u.pathname && u.pathname !== "/") return false;
        if (u.protocol === "https:") return /\.run\.app$/i.test(u.hostname);
        if (u.protocol === "http:" && (u.hostname === "localhost" || u.hostname === "127.0.0.1")) {
          var host = (typeof location !== "undefined" && location && location.hostname) || "localhost";
          return host === "localhost" || host === "127.0.0.1";
        }
        return false;
      } catch (_) {
        return false;
      }
    }

    function isTokenStateError(err) {
      var msg = String((err && err.message) || err || "").toLowerCase();
      if (!msg) return false;
      if (msg.indexOf("cancel") !== -1 || msg.indexOf("pop-up blocked") !== -1 || msg.indexOf("popup_failed_to_open") !== -1) {
        return false;
      }
      return /\b401\b/.test(msg) ||
        msg.indexOf("invalid_token") !== -1 ||
        msg.indexOf("invalid credentials") !== -1 ||
        msg.indexOf("unauthenticated") !== -1 ||
        msg.indexOf("unauthorized") !== -1 ||
        msg.indexOf("token") !== -1 ||
        msg.indexOf("expired") !== -1;
    }

    async function triggerAutoReview(fileId, round, fileName) {
      var graderUrl = (app.getGraderUrl ? app.getGraderUrl() : "").replace(/\/+$/, "");
      if (!graderUrl || !isAllowedGraderUrl(graderUrl) || !fileId || !app.getAccessToken) return false;
      var targetName = fileName || (activeSource && activeSource.fileId === fileId && activeSource.name) || "";
      reviewingFiles[fileId] = true;
      if (isViewingWorksheet(fileId)) {
        submitErr.classList.add("hidden");
        submitOk.textContent = "Submitted to Drive \u2713 \u2014 Reviewing Round " + round + " with Gemini AI (~5\u201315s)...";
        submitOk.classList.remove("hidden");
        setDraftStatus("Reviewing Round " + round + " with Gemini AI...");
        if (reviewBtn) {
          reviewBtn.disabled = true;
          reviewBtn.textContent = "Reviewing...";
        }
      }
      try {
        var tok = await app.getAccessToken();
        var reviewOpts = {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: "Bearer " + tok
          },
          body: JSON.stringify({ fileId: fileId, lang: app.getLang() })
        };
        var resp = await fetch(graderUrl + "/review", reviewOpts);
        if (resp.status === 401 && app.refreshAccessToken) {
          tok = await app.refreshAccessToken();
          reviewOpts.headers.Authorization = "Bearer " + tok;
          resp = await fetch(graderUrl + "/review", reviewOpts);
        }
        var data = await resp.json().catch(function() { return {}; });
        if (!resp.ok || !data.ok) {
          throw new Error(data.error || ("HTTP " + resp.status));
        }
        var updatedMd = data.updated_markdown || "";
        if (updatedMd) {
          var newMod = data.modified_time || new Date().toISOString();
          try {
            localStorage.setItem(metaCacheKey(fileId), JSON.stringify({
              modifiedTime: newMod,
              meta: parseFrontmatter(updatedMd).meta
            }));
          } catch (_) {}
          if (isViewingWorksheet(fileId)) {
            openWorksheet(updatedMd, {
              isDemo: false,
              fileId: fileId,
              name: targetName,
              modifiedTime: newMod
            });
          }
        }
        if (isViewingWorksheet(fileId)) {
          var msg = data.status === "done"
            ? ("AI Review complete \u2713 \u2014 All " + (data.passed || 0) + " items passed!")
            : data.status === "graded_pending" && data.feedback_release_at
              ? ("AI Review complete \u2713 \u2014 Feedback unlocks at " + formatReleaseClock(data.feedback_release_at) + " for spaced Round " + (data.round || (round + 1)) + ".")
              : ("AI Review complete \u2713 \u2014 " + (data.passed || 0) + " passed, " + (data.remaining || 0) + " ready for Round " + (data.round || (round + 1)) + ".");
          if (data.tracker_updated) msg += " Tracker updated!";
          submitOk.textContent = msg;
          submitOk.classList.remove("hidden");
        }
        refreshWorksheets();
        if (app.refreshTracker) app.refreshTracker();
        return true;
      } catch (err) {
        if (isViewingWorksheet(fileId)) {
          submitErr.textContent = "Saved to Drive \u2713 (Auto-review failed: " + err.message + " \u2014 tap 'Review with AI' to retry).";
          submitErr.classList.remove("hidden");
        }
        return false;
      } finally {
        delete reviewingFiles[fileId];
        if (isViewingWorksheet(fileId) && reviewBtn) {
          reviewBtn.disabled = false;
          reviewBtn.textContent = "Review with AI";
        }
      }
    }

    async function handleSubmit(forceDownload) {
      if (!activeDoc) return;
      submitOk.classList.add("hidden");
      submitErr.classList.add("hidden");
      var doc = activeDoc;
      var source = activeSource;
      var fileId = source && source.fileId;
      var round = doc.meta.round || 1;
      var counts = countAnswered(doc, answers);

      if (!forceDownload && counts.total > 0 && counts.done < counts.total) {
        var ok = window.confirm(
          "You answered " + counts.done + " of " + counts.total + " questions.\n\n" +
          "Submit now for review? (Press Cancel and tap 'Save Progress' to finish later.)"
        );
        if (!ok) return;
      }

      var nowIso = new Date().toISOString();
      var mdOut = serializeWorksheetMarkdown(doc, answers, unsure, "submit", nowIso);
      var filename = (source && source.name) || (baseWorksheetId(doc) + ".md");

      var isDriveSheet = !!(source && !source.isDemo && fileId);
      if (forceDownload || !isDriveSheet) {
        downloadMd(filename, mdOut);
        submitOk.textContent = "Downloaded " + filename + " \u2713";
        submitOk.classList.remove("hidden");
        return;
      }

      if (saveTimer) {
        clearTimeout(saveTimer);
        saveTimer = null;
      }
      submitting = true;
      submitBtn.disabled = true;
      submitBtn.textContent = "Submitting...";
      var submittedOk = false;
      try {
        if (!app.isConnected() && (app.refreshAccessToken || app.getAccessToken)) {
          submitBtn.textContent = "Refreshing sign-in...";
          await (app.refreshAccessToken ? app.refreshAccessToken() : app.getAccessToken());
          submitBtn.textContent = "Submitting...";
        }
        if (savePromise) {
          try { await savePromise; } catch (_) {}
        }
        var res;
        try {
          res = await patchDriveWorksheet(fileId, mdOut);
        } catch (patchErr) {
          if (isTokenStateError(patchErr) && (app.refreshAccessToken || app.getAccessToken)) {
            submitBtn.textContent = "Refreshing sign-in...";
            await (app.refreshAccessToken ? app.refreshAccessToken() : app.getAccessToken());
            submitBtn.textContent = "Submitting...";
            res = await patchDriveWorksheet(fileId, mdOut);
          } else {
            throw patchErr;
          }
        }
        var submittedDoc = parseWorksheetMarkdown(mdOut);
        if (res && res.modifiedTime) {
          source.modifiedTime = res.modifiedTime;
          try {
            localStorage.setItem(metaCacheKey(fileId), JSON.stringify({
              modifiedTime: res.modifiedTime,
              meta: submittedDoc.meta
            }));
          } catch (_) {}
        }
        clearLocalBuffer(submittedDoc);
        if (isViewingWorksheet(fileId)) {
          activeDoc = submittedDoc;
          dirty = false;
          isEditingMode = false;
          renderFormBody();
          updateFormChrome();
          updateProgress();
          setDraftStatus("Submitted (" + counts.done + "/" + counts.total + ") \u2713");
        }
        submittedOk = true;
      } catch (err) {
        if (isViewingWorksheet(fileId)) {
          submitErr.textContent = "Submit failed (" + err.message + "). You can download the .md below.";
          submitErr.classList.remove("hidden");
          submitBtn.disabled = false;
          submitBtn.textContent = "Retry Submit Round " + round;
        }
      } finally {
        submitting = false;
      }
      if (!submittedOk) return;
      var hasGrader = !!(app.getGraderUrl && app.getGraderUrl());
      if (hasGrader) {
        await triggerAutoReview(fileId, round, filename);
      } else {
        if (isViewingWorksheet(fileId)) {
          submitOk.textContent = "Updated road_to_B1/" + app.getLang() + "/worksheets/" + filename + " \u2713 \u2014 Ask your AI agent to review it!";
          submitOk.classList.remove("hidden");
        }
        refreshWorksheets();
      }
    }

    async function loadFileMeta(f) {
      try {
        var cachedRaw = localStorage.getItem(metaCacheKey(f.id));
        if (cachedRaw) {
          var cached = JSON.parse(cachedRaw);
          if (cached && cached.modifiedTime === f.modifiedTime && cached.meta) {
            return cached.meta;
          }
        }
      } catch (_) {}
      try {
        var resp = await app.driveFetch("https://www.googleapis.com/drive/v3/files/" + encodeURIComponent(f.id) + "?alt=media");
        var txt = await resp.text();
        var meta = parseFrontmatter(txt).meta;
        try {
          localStorage.setItem(metaCacheKey(f.id), JSON.stringify({ modifiedTime: f.modifiedTime, meta: meta }));
        } catch (_) {}
        return meta;
      } catch (_) {
        return { title: f.name.replace(/\.md$/i, "").replace(/_/g, " "), round: 1, status: "open", answered: "" };
      }
    }

    async function refreshWorksheets() {
      if (!app.isConnected()) {
        statusEl.textContent = "Click 'Sign in to Drive' in the top bar to load road_to_B1/" + app.getLang() + "/worksheets/, or try the sample below.";
        return;
      }
      statusEl.textContent = "Loading worksheets from road_to_B1/" + app.getLang() + "/worksheets/...";
      try {
        await ensureWorksheetsFolder();
        var qWs = "'" + wsFolderId + "' in parents and name contains '.md' and trashed = false";
        var resp = await app.driveFetch("https://www.googleapis.com/drive/v3/files?q=" + encodeURIComponent(qWs) + "&fields=files(id,name,modifiedTime)&orderBy=modifiedTime desc&pageSize=100");
        var data = await resp.json();
        var wsFiles = (data && data.files) || [];

        listEl.innerHTML = "";
        var feedbackCount = 0;
        if (!wsFiles.length) {
          statusEl.textContent = "Connected! No .md worksheets in road_to_B1/" + app.getLang() + "/worksheets/ yet.";
          return;
        }

        // Load live frontmatter metadata in parallel (cached by fileId + modifiedTime)
        var metas = await Promise.all(wsFiles.map(loadFileMeta));
        var rawEntries = wsFiles.map(function(f, idx) {
          return { file: f, meta: metas[idx] || {} };
        });
        var groups = groupWorksheets(rawEntries);
        var listSummary = wsFiles.length + " worksheet(s) across " + groups.length + " group(s):";

        groups.forEach(function(group) {
          var stateKey = app.getLang() + ":" + group.key;
          var isOpen = Object.prototype.hasOwnProperty.call(groupOpenState, stateKey)
            ? groupOpenState[stateKey]
            : group.defaultOpen;

          var details = document.createElement("details");
          details.className = "ws-group" + (group.allDone ? " ws-group-done" : "");
          if (isOpen) details.open = true;
          details.addEventListener("toggle", function() {
            groupOpenState[stateKey] = details.open;
          });

          var summary = document.createElement("summary");
          summary.className = "ws-group-head";

          var left = document.createElement("div");
          left.className = "ws-group-left";

          var chev = document.createElement("span");
          chev.className = "ws-group-chevron";
          chev.textContent = "\u25b8";
          left.appendChild(chev);

          var gTitle = document.createElement("span");
          gTitle.className = "ws-group-title";
          gTitle.textContent = group.label;
          left.appendChild(gTitle);

          if (group.feedbackCount > 0) {
            var fbPill = document.createElement("span");
            fbPill.className = "badge-sm badge-due";
            fbPill.textContent = group.feedbackCount + " feedback";
            left.appendChild(fbPill);
          } else if (group.lockedCount > 0) {
            var lkPill = document.createElement("span");
            lkPill.className = "badge-sm badge-done";
            lkPill.textContent = group.lockedCount + " locked";
            left.appendChild(lkPill);
          } else if (group.submittedCount > 0) {
            var subPill = document.createElement("span");
            subPill.className = "badge-sm badge-done";
            subPill.textContent = group.submittedCount + " submitted";
            left.appendChild(subPill);
          }

          var right = document.createElement("div");
          right.className = "ws-group-right";

          var cnt = document.createElement("span");
          cnt.className = "ws-group-count" + (group.allDone ? " all-done" : "");
          cnt.textContent = group.allDone
            ? (group.doneCount + " / " + group.total + " \u2713")
            : (group.doneCount + " / " + group.total + " done");
          right.appendChild(cnt);

          var bar = document.createElement("span");
          bar.className = "ws-group-bar";
          var fill = document.createElement("span");
          fill.className = "ws-group-fill" + (group.allDone ? " all-done" : "");
          var pct = group.total > 0 ? Math.round((group.doneCount / group.total) * 100) : 0;
          fill.style.width = pct + "%";
          bar.appendChild(fill);
          right.appendChild(bar);

          summary.appendChild(left);
          summary.appendChild(right);
          details.appendChild(summary);

          var body = document.createElement("div");
          body.className = "ws-group-body";
          var grid = document.createElement("div");
          grid.className = "ws-list-grid";

          group.entries.forEach(function(entry) {
            var f = entry.file;
            var meta = entry.meta || {};
            var st = effectiveWorksheetStatus(meta);
            var round = parseInt(meta.round || 1, 10) || 1;
            var ans = meta.answered || "";
            var rawTitle = meta.title || f.name.replace(/\.md$/i, "").replace(/_/g, " ");
            var title = stripGroupPrefixFromTitle(rawTitle, group.stripPrefix || group.label);
            var modDate = f.modifiedTime ? f.modifiedTime.slice(0, 10) : "";

            var badgeText = "NEW";
            var badgeClass = "badge-new";
            var subLabel = modDate;

            if (st === "done") {
              badgeText = "DONE \u2713";
              badgeClass = "badge-done";
              subLabel = "Completed \u00b7 " + modDate;
            } else if (st === "graded_pending") {
              badgeText = "LOCKED";
              badgeClass = "badge-done";
              subLabel = "Graded \u00b7 feedback unlocks at " + formatReleaseClock(meta.feedback_release_at);
            } else if (st === "feedback") {
              feedbackCount += 1;
              badgeText = "FEEDBACK \u00b7 R" + round;
              badgeClass = "badge-due";
              subLabel = ans && !ans.startsWith("0/")
                ? ("In progress (" + ans + ") \u2014 continue Round " + round)
                : ("Agent added feedback \u2014 tap for Round " + round);
            } else if (st === "in_progress") {
              badgeText = ans ? ("IN PROGRESS \u00b7 " + ans) : "IN PROGRESS";
              badgeClass = "badge-due";
              subLabel = "Saved " + modDate + " \u2014 tap to continue";
            } else if (st === "submitted") {
              badgeText = ans ? ("SUBMITTED R" + round + " \u00b7 " + ans) : ("SUBMITTED R" + round);
              badgeClass = "badge-done";
              subLabel = "Waiting for agent review \u00b7 " + modDate;
            }

            var btn = document.createElement("button");
            btn.type = "button";
            btn.className = "drill-item" + (st === "done" && !group.allDone ? " ws-card-done" : "");
            btn.innerHTML = '<div class="drill-item-top"><span class="drill-item-name"></span><span class="badge-sm"></span></div><div class="drill-item-meta"></div>';
            btn.querySelector(".drill-item-name").textContent = title;
            var bEl = btn.querySelector(".badge-sm");
            bEl.textContent = badgeText;
            bEl.className = "badge-sm " + badgeClass;
            btn.querySelector(".drill-item-meta").textContent = subLabel;
            btn.addEventListener("click", async function() {
              var reqId = ++openRequestSeq;
              statusEl.textContent = "Opening " + f.name + "...";
              try {
                var fResp = await app.driveFetch("https://www.googleapis.com/drive/v3/files/" + encodeURIComponent(f.id) + "?alt=media");
                var txt = await fResp.text();
                if (reqId !== openRequestSeq) return;
                openWorksheet(txt, { isDemo: false, fileId: f.id, name: f.name, modifiedTime: f.modifiedTime });
                statusEl.textContent = listSummary;
              } catch (err) {
                if (reqId !== openRequestSeq) return;
                statusEl.textContent = "Failed to open worksheet: " + err.message;
              }
            });
            grid.appendChild(btn);
          });

          body.appendChild(grid);
          details.appendChild(body);
          listEl.appendChild(details);
        });

        if (navBadge) {
          if (feedbackCount > 0) {
            navBadge.textContent = String(feedbackCount);
            navBadge.classList.remove("hidden");
          } else {
            navBadge.classList.add("hidden");
          }
        }
        statusEl.textContent = listSummary;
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
    if (reviewBtn) {
      reviewBtn.addEventListener("click", function() {
        if (!activeDoc || !activeSource || !activeSource.fileId) return;
        triggerAutoReview(activeSource.fileId, activeDoc.meta.round || 1, activeSource.name);
      });
    }
    if (editBtn) {
      editBtn.addEventListener("click", function() {
        if (!activeDoc) return;
        isEditingMode = true;
        renderFormBody();
        updateFormChrome();
        updateProgress();
        setDraftStatus("Editing Round " + (activeDoc.meta.round || 1) + " \u2014 save progress or re-submit when ready.");
      });
    }
    backBtn.addEventListener("click", async function() {
      openRequestSeq += 1;
      if (saveTimer) {
        clearTimeout(saveTimer);
        saveTimer = null;
      }
      if (dirty && canSyncDrive()) {
        await saveProgressToDrive(false);
      }
      formView.classList.add("hidden");
      listView.classList.remove("hidden");
      if (app.isConnected()) refreshWorksheets();
    });
    if (saveBtn) saveBtn.addEventListener("click", function() { saveProgressToDrive(true); });
    if (saveTopBtn) saveTopBtn.addEventListener("click", function() { saveProgressToDrive(true); });
    document.addEventListener("visibilitychange", function() {
      if (document.visibilityState === "hidden" && dirty && canSyncDrive()) {
        saveProgressToDrive(false);
      }
    });
    submitBtn.addEventListener("click", function() { handleSubmit(false); });
    downloadMdBtn.addEventListener("click", function() { handleSubmit(true); });

    app.onDriveReady(refreshWorksheets);
    return { refresh: refreshWorksheets, openWorksheet: openWorksheet };
  }

  return {
    parseFrontmatter: parseFrontmatter,
    isFeedbackLocked: isFeedbackLocked,
    effectiveWorksheetStatus: effectiveWorksheetStatus,
    extractAnswerKeyBlock: extractAnswerKeyBlock,
    stripAnswerKey: stripAnswerKey,
    parseWorksheetMarkdown: parseWorksheetMarkdown,
    extractInitialState: extractInitialState,
    serializeWorksheetMarkdown: serializeWorksheetMarkdown,
    buildSubmissionMarkdown: buildSubmissionMarkdown,
    shouldUseLocalOfflineDraft: shouldUseLocalOfflineDraft,
    sortWorksheets: sortWorksheets,
    deriveWorksheetGroup: deriveWorksheetGroup,
    stripGroupPrefixFromTitle: stripGroupPrefixFromTitle,
    groupWorksheets: groupWorksheets,
    initPracticeUI: initPracticeUI
  };
});
