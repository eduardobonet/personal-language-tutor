#!/usr/bin/env python3
"""AnkiConnect management CLI for the Personalized Language Tutor.

Zero external dependencies (Python 3 stdlib only).
Manages Anki Cloze & Multi-Context CSV sets in road_to_B1/<lang>/anki/, validates
formatting offline, and pushes, updates, adopts, and inspects cards via AnkiConnect
(http://127.0.0.1:8765).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LANG = "nl"
LANG_DECK_DEFAULTS = {
    "nl": "Dutch",
    "it": "Italian",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
}
CURRENT_LANG = DEFAULT_LANG
ANKI_DIR = ROOT_DIR / "road_to_B1" / DEFAULT_LANG / "anki"
CONFIG_PATH = ANKI_DIR / "config.json"
MANIFEST_PATH = ANKI_DIR / "manifest.json"


def set_lang(lang: str) -> None:
    """Switch active language folder under road_to_B1/<lang>/anki/."""
    global CURRENT_LANG, ANKI_DIR, CONFIG_PATH, MANIFEST_PATH
    CURRENT_LANG = (lang or DEFAULT_LANG).strip().lower()
    ANKI_DIR = ROOT_DIR / "road_to_B1" / CURRENT_LANG / "anki"
    CONFIG_PATH = ANKI_DIR / "config.json"
    MANIFEST_PATH = ANKI_DIR / "manifest.json"


def infer_lang_from_paths(paths: list[str] | None) -> str | None:
    """Infer <lang> if any CLI path points inside road_to_B1/<lang>/anki/."""
    for p in paths or []:
        parts = Path(p).parts
        for idx, part in enumerate(parts):
            if part.lower() == "road_to_b1" and idx + 2 < len(parts) and parts[idx + 2] == "anki":
                cand = parts[idx + 1].lower()
                if re.fullmatch(r"[a-z]{2,5}", cand):
                    return cand
    return None

CLOZE_RE = re.compile(r"\{\{c(\d+)::([^}]+)\}\}")
BLANK_RE = re.compile(r"\[\[([^\[\]]+)\]\]")

MULTICONTEXT_NOTETYPE = "Dutch Multi-Context"
MULTICONTEXT_FIELDS = [
    "Item",
    "Meaning",
    "GrammarNote",
    "S1",
    "S2",
    "S3",
    "S4",
    "S5",
    "S6",
]
MULTICONTEXT_CARD_NAME = "Multi-Context Recall"

MULTICONTEXT_CSS = """\
.card {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  font-size: 20px;
  line-height: 1.5;
  text-align: left;
  color: #1f2937;
  background-color: #ffffff;
  max-width: 640px;
  margin: 0 auto;
  padding: 16px;
}
.dmc-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-bottom: 14px;
}
.dmc-badge {
  display: inline-block;
  font-size: 12px;
  font-weight: 600;
  color: #4b5563;
  background: #f3f4f6;
  border-radius: 999px;
  padding: 2px 10px;
}
.dmc-cat {
  display: inline-block;
  font-size: 12px;
  font-weight: 600;
  color: #1d4ed8;
  background: #eff6ff;
  border-radius: 999px;
  padding: 2px 9px;
}
.dmc-sentence {
  font-size: 22px;
  line-height: 1.55;
  margin: 8px 0 14px 0;
}
.dmc-blank {
  display: inline-block;
  font-weight: 700;
  color: #1d4ed8;
  background: #eff6ff;
  border-bottom: 2px solid #3b82f6;
  border-radius: 4px;
  padding: 0 6px;
}
.dmc-answer {
  font-weight: 700;
  color: #1d4ed8;
  background: #dbeafe;
  border-radius: 4px;
  padding: 0 5px;
}
.dmc-translation {
  font-size: 17px;
  color: #374151;
  margin-bottom: 8px;
}
.dmc-note {
  font-size: 15px;
  color: #4b5563;
  background: #f9fafb;
  border-left: 3px solid #3b82f6;
  padding: 8px 12px;
  border-radius: 0 6px 6px 0;
  margin: 10px 0 14px 0;
}
.dmc-hr {
  border: none;
  border-top: 1px solid #e5e7eb;
  margin: 14px 0;
}
.dmc-item-box {
  font-size: 15px;
  color: #374151;
}
.dmc-item-head {
  font-size: 16px;
  margin-bottom: 4px;
}
.dmc-item-grammar {
  font-size: 14px;
  color: #6b7280;
}
.dmc-others {
  margin-top: 14px;
  font-size: 14px;
  color: #4b5563;
}
.dmc-others summary {
  cursor: pointer;
  font-weight: 600;
  color: #2563eb;
  padding: 4px 0;
}
.dmc-other-list {
  list-style: none;
  padding: 6px 0 0 0;
  margin: 0;
}
.dmc-other-list li {
  padding: 8px 10px;
  margin-top: 6px;
  background: #f9fafb;
  border-radius: 6px;
}
.dmc-other-nl {
  color: #1f2937;
  margin-bottom: 2px;
}
.dmc-other-en {
  font-size: 13px;
  color: #6b7280;
}
.nightMode .card, .night_mode .card, .card.nightMode, .card.night_mode {
  color: #f3f4f6;
  background-color: #18181b;
}
.nightMode .dmc-badge, .night_mode .dmc-badge {
  color: #d1d5db;
  background: #27272a;
}
.nightMode .dmc-cat, .night_mode .dmc-cat {
  color: #93c5fd;
  background: #1e3a5f;
}
.nightMode .dmc-blank, .night_mode .dmc-blank {
  color: #93c5fd;
  background: #1e3a5f;
  border-bottom-color: #60a5fa;
}
.nightMode .dmc-answer, .night_mode .dmc-answer {
  color: #bfdbfe;
  background: #1e3a8a;
}
.nightMode .dmc-translation, .night_mode .dmc-translation,
.nightMode .dmc-item-box, .night_mode .dmc-item-box,
.nightMode .dmc-other-nl, .night_mode .dmc-other-nl {
  color: #e5e7eb;
}
.nightMode .dmc-note, .night_mode .dmc-note,
.nightMode .dmc-other-list li, .night_mode .dmc-other-list li {
  color: #d1d5db;
  background: #27272a;
}
.nightMode .dmc-hr, .night_mode .dmc-hr {
  border-top-color: #3f3f46;
}
.nightMode .dmc-item-grammar, .night_mode .dmc-item-grammar,
.nightMode .dmc-other-en, .night_mode .dmc-other-en {
  color: #9ca3af;
}
.nightMode .dmc-others summary, .night_mode .dmc-others summary {
  color: #60a5fa;
}
"""

MULTICONTEXT_FRONT = """\
<div id="dmc-item" style="display:none">{{Item}}</div>
<div id="dmc-pool" style="display:none">
  <div class="dmc-slot">{{S1}}</div>
  <div class="dmc-slot">{{S2}}</div>
  <div class="dmc-slot">{{S3}}</div>
  <div class="dmc-slot">{{S4}}</div>
  <div class="dmc-slot">{{S5}}</div>
  <div class="dmc-slot">{{S6}}</div>
</div>

<div class="dmc-meta">
  <span id="dmc-counter" class="dmc-badge"></span>
</div>
<div id="dmc-front-sentence" class="dmc-sentence"></div>

<script>
(function() {
  function esc(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
  function renderMasked(raw) {
    return esc(raw).replace(/\\[\\[([^\\[\\]]+)\\]\\]/g, function(_, inner) {
      var parts = inner.split("::");
      var hint = parts.length > 1 && parts[1].trim() ? parts[1].trim() : "...";
      return '<span class="dmc-blank">[' + hint + ']</span>';
    });
  }
  var itemEl = document.getElementById("dmc-item");
  var item = itemEl ? itemEl.textContent.trim() : "default";
  var key = "dmc_" + item;
  var slots = document.querySelectorAll("#dmc-pool .dmc-slot");
  var pool = [];
  for (var i = 0; i < slots.length; i++) {
    var txt = slots[i].textContent.trim();
    if (txt) pool.push(txt);
  }
  var out = document.getElementById("dmc-front-sentence");
  var badge = document.getElementById("dmc-counter");
  if (!pool.length) {
    if (out) out.textContent = "(Geen zinnen in deze kaart)";
    return;
  }
  var lastIdx = -1;
  try {
    var storedLast = localStorage.getItem(key + "_last");
    if (storedLast !== null) lastIdx = parseInt(storedLast, 10);
  } catch (e) {}
  var idx = 0;
  if (pool.length === 1) {
    idx = 0;
  } else if (lastIdx >= 0 && lastIdx < pool.length) {
    var pick = Math.floor(Math.random() * (pool.length - 1));
    idx = pick >= lastIdx ? pick + 1 : pick;
  } else {
    idx = Math.floor(Math.random() * pool.length);
  }
  try { sessionStorage.setItem(key, String(idx)); } catch (e) {}
  try { localStorage.setItem(key + "_last", String(idx)); } catch (e) {}
  window.__dmcState = window.__dmcState || {};
  window.__dmcState[key] = idx;

  var parts = pool[idx].split("|");
  var sentence = (parts[0] || "").trim();
  if (badge) badge.textContent = "Context " + (idx + 1) + " / " + pool.length;
  if (out) out.innerHTML = renderMasked(sentence);
})();
</script>
"""

MULTICONTEXT_BACK = """\
<div id="dmc-item" style="display:none">{{Item}}</div>
<div id="dmc-pool" style="display:none">
  <div class="dmc-slot">{{S1}}</div>
  <div class="dmc-slot">{{S2}}</div>
  <div class="dmc-slot">{{S3}}</div>
  <div class="dmc-slot">{{S4}}</div>
  <div class="dmc-slot">{{S5}}</div>
  <div class="dmc-slot">{{S6}}</div>
</div>

<div id="dmc-back-meta" class="dmc-meta"></div>
<div id="dmc-back-sentence" class="dmc-sentence"></div>
<div id="dmc-back-translation" class="dmc-translation"></div>
<div id="dmc-back-note" class="dmc-note"></div>

<hr class="dmc-hr">
<div class="dmc-item-box">
  <div class="dmc-item-head"><strong>{{Item}}</strong> &mdash; {{Meaning}}</div>
  <div class="dmc-item-grammar">{{GrammarNote}}</div>
</div>

<details id="dmc-others-wrap" class="dmc-others" style="display:none">
  <summary id="dmc-others-summary"></summary>
  <ul id="dmc-other-list" class="dmc-other-list"></ul>
</details>

<script>
(function() {
  function esc(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
  function renderRevealed(raw) {
    return esc(raw).replace(/\\[\\[([^\\[\\]]+)\\]\\]/g, function(_, inner) {
      var answer = inner.split("::")[0].trim();
      return '<span class="dmc-answer">' + answer + '</span>';
    });
  }
  function parseEntry(raw) {
    var parts = raw.split("|");
    var cats = [];
    if (parts[3]) {
      var rawCats = parts[3].split(",");
      for (var c = 0; c < rawCats.length; c++) {
        var t = rawCats[c].trim();
        if (t) cats.push(t);
      }
    }
    return {
      sentence: (parts[0] || "").trim(),
      translation: (parts[1] || "").trim(),
      note: (parts[2] || "").trim(),
      cats: cats
    };
  }
  var itemEl = document.getElementById("dmc-item");
  var item = itemEl ? itemEl.textContent.trim() : "default";
  var key = "dmc_" + item;
  var slots = document.querySelectorAll("#dmc-pool .dmc-slot");
  var pool = [];
  for (var i = 0; i < slots.length; i++) {
    var txt = slots[i].textContent.trim();
    if (txt) pool.push(txt);
  }
  if (!pool.length) return;

  var idx = null;
  try {
    var s = sessionStorage.getItem(key);
    if (s !== null) idx = parseInt(s, 10);
  } catch (e) {}
  if ((idx === null || isNaN(idx)) && window.__dmcState && typeof window.__dmcState[key] === "number") {
    idx = window.__dmcState[key];
  }
  if (idx === null || isNaN(idx) || idx < 0 || idx >= pool.length) {
    idx = 0;
  }

  var cur = parseEntry(pool[idx]);
  var metaEl = document.getElementById("dmc-back-meta");
  if (metaEl) {
    var metaHtml = '<span class="dmc-badge">Context ' + (idx + 1) + ' / ' + pool.length + '</span>';
    for (var j = 0; j < cur.cats.length; j++) {
      metaHtml += '<span class="dmc-cat">' + esc(cur.cats[j]) + '</span>';
    }
    metaEl.innerHTML = metaHtml;
  }
  var sentEl = document.getElementById("dmc-back-sentence");
  if (sentEl) sentEl.innerHTML = renderRevealed(cur.sentence);
  var transEl = document.getElementById("dmc-back-translation");
  if (transEl) transEl.textContent = cur.translation;
  var noteEl = document.getElementById("dmc-back-note");
  if (noteEl) {
    if (cur.note) {
      noteEl.textContent = cur.note;
    } else {
      noteEl.style.display = "none";
    }
  }

  if (pool.length > 1) {
    var wrap = document.getElementById("dmc-others-wrap");
    var sum = document.getElementById("dmc-others-summary");
    var ul = document.getElementById("dmc-other-list");
    if (wrap && sum && ul) {
      sum.textContent = "Andere contexten (" + (pool.length - 1) + ")";
      var html = "";
      for (var k = 0; k < pool.length; k++) {
        if (k === idx) continue;
        var o = parseEntry(pool[k]);
        var pills = "";
        for (var m = 0; m < o.cats.length; m++) {
          pills += ' <span class="dmc-cat">' + esc(o.cats[m]) + '</span>';
        }
        html += '<li><div class="dmc-other-nl">' + renderRevealed(o.sentence) + pills + '</div>';
        if (o.translation) html += '<div class="dmc-other-en">' + esc(o.translation) + '</div>';
        html += '</li>';
      }
      ul.innerHTML = html;
      wrap.style.display = "block";
    }
  }
})();
</script>
"""


class AnkiConnectError(RuntimeError):
    """Raised when AnkiConnect returns an error or cannot be reached."""


def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def load_config() -> dict[str, Any]:
    return load_json(
        CONFIG_PATH,
        {
            "ankiconnect_url": "http://127.0.0.1:8765",
            "deck": LANG_DECK_DEFAULTS.get(CURRENT_LANG, CURRENT_LANG.upper()),
            "notetype": "Cloze",
            "auto_sync_ankiweb": True,
        },
    )


def load_manifest() -> dict[str, Any]:
    return load_json(MANIFEST_PATH, {"version": 1, "sets": {}})


def anki_invoke(action: str, params: dict[str, Any] | None = None, url: str | None = None) -> Any:
    cfg = load_config()
    endpoint = url or cfg["ankiconnect_url"]
    payload = {"action": action, "version": 6}
    if params is not None:
        payload["params"] = params

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise AnkiConnectError(
            f"Could not connect to AnkiConnect at {endpoint}. "
            "Make sure Anki Desktop is running with add-on 2055492159 installed."
        ) from exc

    if body.get("error") is not None:
        raise AnkiConnectError(f"AnkiConnect error for '{action}': {body['error']}")
    return body.get("result")


def card_key(text: str) -> str:
    normalized = " ".join(text.strip().split())
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]


def plain_sentence(text: str) -> str:
    """Strip Cloze markup {{cN::answer::hint}} -> answer for stable matching across hint edits."""
    def _repl(match: re.Match[str]) -> str:
        return match.group(2).split("::", 1)[0]

    rendered = CLOZE_RE.sub(_repl, text)
    return " ".join(rendered.strip().lower().split())


def sentence_key(text: str) -> str:
    return "s:" + hashlib.sha1(plain_sentence(text).encode("utf-8")).hexdigest()[:12]


def item_key(item: str) -> str:
    normalized = " ".join(item.strip().lower().split())
    return "item:" + hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]


def is_multicontext_notetype(notetype: str) -> bool:
    return notetype.strip().lower() == MULTICONTEXT_NOTETYPE.lower()


def parse_anki_csv(path: Path) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """Parse an Anki CSV (Cloze or Dutch Multi-Context) with #header directives."""
    headers: dict[str, str] = {}
    data_lines: list[tuple[int, str]] = []

    raw_lines = path.read_text(encoding="utf-8-sig").splitlines()
    for idx, line in enumerate(raw_lines, start=1):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            if ":" in stripped[1:]:
                k, v = stripped[1:].split(":", 1)
                headers[k.strip().lower()] = v.strip()
            continue
        data_lines.append((idx, line))

    sep_map = {"comma": ",", "tab": "\t", "semicolon": ";"}
    delimiter = sep_map.get(headers.get("separator", "comma").lower(), ",")
    notetype = headers.get("notetype", "")

    cards: list[dict[str, Any]] = []
    for line_no, raw in data_lines:
        row = next(csv.reader([raw], delimiter=delimiter))
        if is_multicontext_notetype(notetype):
            slots = [row[i].strip() if len(row) > i else "" for i in range(3, 9)]
            cards.append(
                {
                    "line": line_no,
                    "kind": "multicontext",
                    "raw_cols": row,
                    "item": row[0].strip() if len(row) > 0 else "",
                    "meaning": row[1].strip() if len(row) > 1 else "",
                    "grammar_note": row[2].strip() if len(row) > 2 else "",
                    "slots": slots,
                    "tags": row[9].strip().split() if len(row) > 9 else [],
                }
            )
        else:
            cards.append(
                {
                    "line": line_no,
                    "kind": "cloze",
                    "raw_cols": row,
                    "text": row[0].strip() if len(row) > 0 else "",
                    "extra": row[1].strip() if len(row) > 1 else "",
                    "tags": row[2].strip().split() if len(row) > 2 else [],
                }
            )
    return headers, cards


def validate_csv_files(paths: list[Path]) -> tuple[bool, list[str]]:
    errors: list[str] = []
    seen_texts: dict[str, str] = {}
    seen_items: dict[str, str] = {}

    for path in paths:
        if not path.exists():
            errors.append(f"{path}: file not found")
            continue

        headers, cards = parse_anki_csv(path)
        notetype = headers.get("notetype", "")
        if not cards:
            errors.append(f"{path}: contains no cards")

        if is_multicontext_notetype(notetype):
            if headers.get("tags column") != "10":
                errors.append(f"{path}: missing or invalid '#tags column:10' header")

            for card in cards:
                loc = f"{path.name}:{card['line']}"
                if len(card["raw_cols"]) != 10:
                    errors.append(f"{loc}: expected 10 columns, got {len(card['raw_cols'])}")
                    continue
                item = card["item"]
                meaning = card["meaning"]
                grammar_note = card["grammar_note"]
                slots = card["slots"]
                tags = card["tags"]

                if not item:
                    errors.append(f"{loc}: empty Item (column 1)")
                if not meaning:
                    errors.append(f"{loc}: empty Meaning (column 2)")
                if not grammar_note:
                    errors.append(f"{loc}: empty GrammarNote (column 3)")
                if not tags:
                    errors.append(f"{loc}: missing tags (column 10)")

                non_empty_slots = [(idx + 1, s) for idx, s in enumerate(slots) if s]
                if len(non_empty_slots) < 2:
                    errors.append(
                        f"{loc}: multi-context item needs at least 2 sentences in S1..S6 (got {len(non_empty_slots)})"
                    )

                for slot_num, slot_val in non_empty_slots:
                    parts = [p.strip() for p in slot_val.split("|")]
                    if len(parts) not in (3, 4):
                        errors.append(
                            f"{loc} (S{slot_num}): expected 'sentence | translation | note [| categories]' (3-4 pipe parts, got {len(parts)})"
                        )
                        continue
                    sent, trans, note = parts[0], parts[1], parts[2]
                    if not sent:
                        errors.append(f"{loc} (S{slot_num}): empty sentence")
                    if not trans:
                        errors.append(f"{loc} (S{slot_num}): empty translation")
                    if not note:
                        errors.append(f"{loc} (S{slot_num}): empty grammar/usage note")
                    if not BLANK_RE.findall(sent):
                        errors.append(f"{loc} (S{slot_num}): no valid [[answer::hint]] blank found")
                    if sent.count("[[") != sent.count("]]"):
                        errors.append(f"{loc} (S{slot_num}): unbalanced '[[' / ']]' brackets")

                norm_item = " ".join(item.lower().split())
                if norm_item:
                    if norm_item in seen_items:
                        errors.append(f"{loc}: duplicate Item '{item}' (also in {seen_items[norm_item]})")
                    else:
                        seen_items[norm_item] = loc
        else:
            if notetype.lower() != "cloze":
                errors.append(
                    f"{path}: missing or invalid '#notetype:Cloze' or '#notetype:{MULTICONTEXT_NOTETYPE}' header"
                )
            if headers.get("tags column") != "3":
                errors.append(f"{path}: missing or invalid '#tags column:3' header")

            for card in cards:
                loc = f"{path.name}:{card['line']}"
                if len(card["raw_cols"]) != 3:
                    errors.append(f"{loc}: expected 3 columns, got {len(card['raw_cols'])}")
                    continue
                text = card["text"]
                extra = card["extra"]
                tags = card["tags"]

                if not text:
                    errors.append(f"{loc}: empty Text (column 1)")
                if not extra:
                    errors.append(f"{loc}: empty Back Extra (column 2)")
                if not tags:
                    errors.append(f"{loc}: missing tags (column 3)")

                matches = CLOZE_RE.findall(text)
                if not matches:
                    errors.append(f"{loc}: no valid {{c1::...}} cloze deletion found")
                if text.count("{{") != text.count("}}"):
                    errors.append(f"{loc}: unbalanced '{{{{' / '}}}}' braces")

                norm = " ".join(text.lower().split())
                if norm in seen_texts:
                    errors.append(f"{loc}: duplicate card text (also in {seen_texts[norm]})")
                else:
                    seen_texts[norm] = loc

    return (len(errors) == 0), errors


def ensure_multicontext_model(update_existing: bool = False) -> str:
    """Create (or optionally update templates/CSS of) the Dutch Multi-Context note type."""
    models = anki_invoke("modelNames") or []
    templates = {
        MULTICONTEXT_CARD_NAME: {
            "Front": MULTICONTEXT_FRONT,
            "Back": MULTICONTEXT_BACK,
        }
    }
    if MULTICONTEXT_NOTETYPE not in models:
        anki_invoke(
            "createModel",
            {
                "modelName": MULTICONTEXT_NOTETYPE,
                "inOrderFields": MULTICONTEXT_FIELDS,
                "css": MULTICONTEXT_CSS,
                "isCloze": False,
                "cardTemplates": [
                    {
                        "Name": MULTICONTEXT_CARD_NAME,
                        "Front": MULTICONTEXT_FRONT,
                        "Back": MULTICONTEXT_BACK,
                    }
                ],
            },
        )
        return "created"

    if update_existing:
        anki_invoke(
            "updateModelTemplates",
            {"model": {"name": MULTICONTEXT_NOTETYPE, "templates": templates}},
        )
        anki_invoke(
            "updateModelStyling",
            {"model": {"name": MULTICONTEXT_NOTETYPE, "css": MULTICONTEXT_CSS}},
        )
        return "updated"

    return "exists"


def multicontext_fields_for_card(card: dict[str, Any]) -> dict[str, str]:
    fields = {
        "Item": card["item"],
        "Meaning": card["meaning"],
        "GrammarNote": card["grammar_note"],
    }
    for idx in range(6):
        fields[f"S{idx + 1}"] = card["slots"][idx]
    return fields


def resolve_cloze_fields(notetype: str) -> tuple[str, str]:
    """Detect Text and Back Extra/Extra field names for the Cloze model."""
    fields = anki_invoke("modelFieldNames", {"modelName": notetype})
    if not fields or len(fields) < 2:
        raise AnkiConnectError(f"Note type '{notetype}' not found or has <2 fields: {fields}")
    text_field = "Text" if "Text" in fields else fields[0]
    if "Back Extra" in fields:
        extra_field = "Back Extra"
    elif "Extra" in fields:
        extra_field = "Extra"
    else:
        extra_field = fields[1]
    return text_field, extra_field


def find_existing_note_id(
    value: str,
    field_name: str,
    model_name: str | None = None,
) -> int | None:
    """Search Anki for an existing note with exact matching field value."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    query = f'"{field_name}:{escaped}"'
    if model_name:
        escaped_model = model_name.replace("\\", "\\\\").replace('"', '\\"')
        query = f'note:"{escaped_model}" {query}'
    ids = anki_invoke("findNotes", {"query": query})
    if not ids:
        return None
    infos = anki_invoke("notesInfo", {"notes": ids})
    for info in infos:
        field_val = info.get("fields", {}).get(field_name, {}).get("value", "")
        if field_val.strip() == value.strip():
            return int(info["noteId"])
    return None


def cmd_validate(args: argparse.Namespace) -> int:
    paths = [Path(p) for p in args.files] if args.files else sorted(ANKI_DIR.glob("*.csv"))
    if not paths:
        print(f"No CSV files found in road_to_B1/{CURRENT_LANG}/anki/.")
        return 0

    ok, errors = validate_csv_files(paths)
    total_cards = 0
    for path in paths:
        if path.exists():
            _, cards = parse_anki_csv(path)
            total_cards += len(cards)
            print(f"  {path.name}: {len(cards)} cards")

    if ok:
        print(f"OK: {len(paths)} file(s), {total_cards} total cards validated with 0 errors.")
        return 0

    print("\nValidation errors:")
    for err in errors:
        print(f"  - {err}")
    return 1


def cmd_status(_args: argparse.Namespace) -> int:
    cfg = load_config()
    manifest = load_manifest()
    print(f"Configured deck: {cfg['deck']} | Note type: {cfg['notetype']}")
    print(f"AnkiConnect URL: {cfg['ankiconnect_url']}")

    print("\nLocal CSV sets:")
    for csv_path in sorted(ANKI_DIR.glob("*.csv")):
        _, cards = parse_anki_csv(csv_path)
        meta = manifest.get("sets", {}).get(csv_path.name, {})
        status = meta.get("status", "untracked")
        tracked = len(meta.get("notes", {}))
        print(f"  - {csv_path.name}: {len(cards)} cards | status={status} | tracked_ids={tracked}")

    print("\nAnkiConnect check:")
    try:
        version = anki_invoke("version")
        decks = anki_invoke("deckNames")
        models = anki_invoke("modelNames") or []
        text_field, extra_field = resolve_cloze_fields(cfg["notetype"])
        print(f"  Connected! AnkiConnect v{version}")
        print(f"  Cloze fields: {text_field!r}, {extra_field!r}")
        print(f"  '{MULTICONTEXT_NOTETYPE}' note type installed: {MULTICONTEXT_NOTETYPE in models}")
        print(f"  Configured deck exists: {cfg['deck'] in decks}")
        print(f"  Available decks: {', '.join(decks)}")
        return 0
    except AnkiConnectError as exc:
        print(f"  NOT CONNECTED: {exc}")
        return 1


def cmd_setup_multicontext(args: argparse.Namespace) -> int:
    cfg = load_config()
    status = ensure_multicontext_model(update_existing=True)
    print(f"Note type '{MULTICONTEXT_NOTETYPE}': {status}")
    if not args.no_sync and cfg.get("auto_sync_ankiweb", True):
        print("Triggering AnkiWeb sync...")
        anki_invoke("sync")
        print("AnkiWeb sync complete.")
    return 0


def cmd_adopt(args: argparse.Namespace) -> int:
    cfg = load_config()
    manifest = load_manifest()
    text_field, _ = resolve_cloze_fields(cfg["notetype"])

    for file_str in args.files:
        path = Path(file_str)
        if not path.is_absolute() and not path.exists():
            path = ANKI_DIR / file_str
        _, cards = parse_anki_csv(path)
        entry = manifest.setdefault("sets", {}).setdefault(
            path.name, {"status": "synced", "notes": {}}
        )
        notes_map: dict[str, int] = entry.setdefault("notes", {})
        matched = 0
        missing = 0
        found_decks: set[str] = set()

        for card in cards:
            nid = find_existing_note_id(card["text"], text_field)
            if nid is not None:
                notes_map[card_key(card["text"])] = nid
                matched += 1
                cids = anki_invoke("findCards", {"query": f"nid:{nid}"})
                if cids:
                    cinfos = anki_invoke("cardsInfo", {"cards": cids[:1]})
                    if cinfos:
                        found_decks.add(cinfos[0].get("deckName", ""))
            else:
                missing += 1

        entry["status"] = "synced" if missing == 0 else "already_synced"
        print(
            f"{path.name}: adopted {matched}/{len(cards)} notes "
            f"(missing={missing}, decks={sorted(d for d in found_decks if d)})"
        )

    save_json(MANIFEST_PATH, manifest)
    print(f"Updated {MANIFEST_PATH.relative_to(ROOT_DIR)}")
    return 0


def cmd_push(args: argparse.Namespace) -> int:
    cfg = load_config()
    manifest = load_manifest()
    default_deck = args.deck or cfg["deck"]
    cloze_notetype = cfg["notetype"]

    if args.all:
        paths = []
        for csv_path in sorted(ANKI_DIR.glob("*.csv")):
            meta = manifest.get("sets", {}).get(csv_path.name, {})
            if meta.get("status") == "already_synced" and not args.include_already_synced:
                print(f"Skipping {csv_path.name} (status=already_synced; use 'adopt' or --include-already-synced)")
                continue
            paths.append(csv_path)
    else:
        paths = []
        for f in args.files:
            p = Path(f)
            if not p.is_absolute() and not p.exists():
                p = ANKI_DIR / f
            paths.append(p)

    if not paths:
        print("No CSV files selected to push.")
        return 0

    ok, errors = validate_csv_files(paths)
    if not ok:
        print("Validation failed; aborting push:")
        for err in errors:
            print(f"  - {err}")
        return 1

    parsed_files = [(p, *parse_anki_csv(p)) for p in paths]
    needs_cloze = any(not is_multicontext_notetype(h.get("notetype", "")) for _, h, _ in parsed_files)
    needs_mc = any(is_multicontext_notetype(h.get("notetype", "")) for _, h, _ in parsed_files)

    text_field = extra_field = ""
    if needs_cloze:
        text_field, extra_field = resolve_cloze_fields(cloze_notetype)
    if needs_mc and not args.dry_run:
        mc_status = ensure_multicontext_model(update_existing=args.update_template)
        if mc_status != "exists":
            print(f"Note type '{MULTICONTEXT_NOTETYPE}': {mc_status}")
    created_decks: set[str] = set()
    if not args.dry_run:
        anki_invoke("createDeck", {"deck": default_deck})
        created_decks.add(default_deck)

    total_added = 0
    total_updated = 0
    total_adopted = 0
    total_unchanged = 0

    for path, headers, cards in parsed_files:
        file_deck = args.deck or headers.get("deck") or default_deck
        if not args.dry_run and file_deck not in created_decks:
            anki_invoke("createDeck", {"deck": file_deck})
            created_decks.add(file_deck)
        is_mc = is_multicontext_notetype(headers.get("notetype", ""))
        target_notetype = MULTICONTEXT_NOTETYPE if is_mc else cloze_notetype
        entry = manifest.setdefault("sets", {}).setdefault(
            path.name, {"status": "pending", "notes": {}}
        )
        notes_map: dict[str, int] = entry.setdefault("notes", {})

        # Preload existing tracked notes so edits update in place without duplicates.
        tracked_by_sentence: dict[str, tuple[str, int]] = {}
        tracked_by_item: dict[str, tuple[str, int]] = {}
        tracked_ids = [nid for nid in notes_map.values() if isinstance(nid, int)]
        if tracked_ids:
            id_to_mkey = {nid: mk for mk, nid in notes_map.items()}
            for info in anki_invoke("notesInfo", {"notes": tracked_ids}):
                if info and info.get("noteId"):
                    tnid = int(info["noteId"])
                    if is_mc:
                        cur_item = info["fields"].get("Item", {}).get("value", "").strip()
                        if cur_item:
                            tracked_by_item[item_key(cur_item)] = (id_to_mkey[tnid], tnid)
                    else:
                        cur_txt = info["fields"].get(text_field, {}).get("value", "").strip()
                        if cur_txt:
                            tracked_by_sentence[sentence_key(cur_txt)] = (id_to_mkey[tnid], tnid)

        print(f"\nProcessing {path.name} ({target_notetype}) -> deck '{file_deck}' ({len(cards)} items):")
        for card in cards:
            tags = card["tags"]
            if is_mc:
                mkey = item_key(card["item"])
                nid = notes_map.get(mkey)
                if nid is None and mkey in tracked_by_item:
                    old_key, matched_nid = tracked_by_item[mkey]
                    nid = matched_nid
                    if not args.dry_run:
                        notes_map.pop(old_key, None)
                        notes_map[mkey] = nid
                fields = multicontext_fields_for_card(card)
                preview_label = card["item"]
                if nid is None:
                    existing_nid = find_existing_note_id(card["item"], "Item", MULTICONTEXT_NOTETYPE)
                    if existing_nid is not None:
                        nid = existing_nid
                        notes_map[mkey] = nid
                        total_adopted += 1
                        print(f"  [adopt]   line {card['line']} ({preview_label}) -> existing note {nid}")
            else:
                key = card_key(card["text"])
                mkey = sentence_key(card["text"])
                nid = notes_map.get(mkey) or notes_map.get(key)
                if nid is None and mkey in tracked_by_sentence:
                    old_key, matched_nid = tracked_by_sentence[mkey]
                    nid = matched_nid
                    if not args.dry_run:
                        notes_map.pop(old_key, None)
                        notes_map[mkey] = nid
                fields = {text_field: card["text"], extra_field: card["extra"]}
                preview_label = card["text"][:60]
                if nid is None:
                    existing_nid = find_existing_note_id(card["text"], text_field)
                    if existing_nid is not None:
                        nid = existing_nid
                        notes_map[mkey] = nid
                        total_adopted += 1
                        print(f"  [adopt]   line {card['line']} -> existing note {nid}")

            if nid is not None:
                infos = anki_invoke("notesInfo", {"notes": [nid]})
                if infos and infos[0].get("noteId"):
                    info = infos[0]
                    cur_tags = set(info.get("tags", []))
                    desired_tags = set(tags)

                    needs_field_update = any(
                        info["fields"].get(fname, {}).get("value", "").strip() != fval
                        for fname, fval in fields.items()
                    )
                    missing_tags = desired_tags - cur_tags

                    if not needs_field_update and not missing_tags:
                        total_unchanged += 1
                        continue

                    if args.dry_run:
                        print(f"  [update]  line {card['line']} ({preview_label}, note {nid}) [dry-run]")
                    else:
                        if needs_field_update:
                            anki_invoke("updateNoteFields", {"note": {"id": nid, "fields": fields}})
                        if missing_tags:
                            anki_invoke(
                                "addTags",
                                {"notes": [nid], "tags": " ".join(sorted(missing_tags))},
                            )
                        print(f"  [update]  line {card['line']} ({preview_label}, note {nid})")
                    total_updated += 1
                    continue

            if args.dry_run:
                print(f"  [add]     line {card['line']}: {preview_label} [dry-run]")
                total_added += 1
            else:
                new_id = anki_invoke(
                    "addNote",
                    {
                        "note": {
                            "deckName": file_deck,
                            "modelName": target_notetype,
                            "fields": fields,
                            "tags": tags,
                            "options": {"allowDuplicate": False},
                        }
                    },
                )
                notes_map[mkey] = int(new_id)
                total_added += 1
                print(f"  [add]     line {card['line']} ({preview_label}) -> note {new_id}")

        if not args.dry_run:
            entry["status"] = "synced"

    if not args.dry_run:
        save_json(MANIFEST_PATH, manifest)
        if not args.no_sync and cfg.get("auto_sync_ankiweb", True) and (total_added or total_updated):
            print("\nTriggering AnkiWeb sync...")
            anki_invoke("sync")
            print("AnkiWeb sync complete.")

    print(
        f"\nSummary: added={total_added}, updated={total_updated}, "
        f"adopted={total_adopted}, unchanged={total_unchanged}"
    )
    return 0


def fetch_cards_info(card_ids: list[int], chunk_size: int = 250) -> list[dict[str, Any]]:
    """Fetch cardsInfo in chunks to stay well within AnkiConnect payload limits."""
    results: list[dict[str, Any]] = []
    for i in range(0, len(card_ids), chunk_size):
        chunk = card_ids[i : i + chunk_size]
        if chunk:
            results.extend(anki_invoke("cardsInfo", {"cards": chunk}) or [])
    return results


def summarize_tag_mastery(
    note_infos: list[dict[str, Any]],
    card_infos: list[dict[str, Any]],
    min_lapses: int = 2,
) -> list[dict[str, Any]]:
    """Aggregate card review telemetry grouped by note tag."""
    note_tags: dict[int, list[str]] = {}
    for info in note_infos:
        nid = info.get("noteId")
        if nid is not None:
            note_tags[int(nid)] = list(info.get("tags", []))

    stats: dict[str, dict[str, Any]] = {}
    for ci in card_infos:
        nid = ci.get("note")
        if nid is None:
            continue
        tags = note_tags.get(int(nid), [])
        reps = int(ci.get("reps", 0) or 0)
        lapses = int(ci.get("lapses", 0) or 0)
        interval = int(ci.get("interval", 0) or 0)
        factor = int(ci.get("factor", 0) or 0)

        for tag in tags:
            row = stats.setdefault(
                tag,
                {
                    "tag": tag,
                    "cards": 0,
                    "new": 0,
                    "mature": 0,
                    "reviewed": 0,
                    "lapses": 0,
                    "struggling": 0,
                    "ease_sum": 0,
                    "ease_count": 0,
                    "ivl_sum": 0,
                },
            )
            row["cards"] += 1
            if reps == 0:
                row["new"] += 1
            else:
                row["reviewed"] += 1
                row["ivl_sum"] += max(interval, 0)
            if interval >= 21:
                row["mature"] += 1
            row["lapses"] += lapses
            if lapses >= min_lapses:
                row["struggling"] += 1
            if factor > 0:
                row["ease_sum"] += factor
                row["ease_count"] += 1

    rows: list[dict[str, Any]] = []
    for row in stats.values():
        avg_ease = (row["ease_sum"] / row["ease_count"] / 10.0) if row["ease_count"] else None
        avg_ivl = (row["ivl_sum"] / row["reviewed"]) if row["reviewed"] else None
        lapse_rate = row["lapses"] / row["cards"] if row["cards"] else 0.0
        rows.append(
            {
                "tag": row["tag"],
                "cards": row["cards"],
                "new": row["new"],
                "mature": row["mature"],
                "lapses": row["lapses"],
                "struggling": row["struggling"],
                "avg_ease": avg_ease,
                "avg_ivl": avg_ivl,
                "lapse_rate": lapse_rate,
            }
        )

    # Sort weakest / most struggling tags first so spiral review targets pop to the top.
    rows.sort(
        key=lambda r: (
            -r["struggling"],
            -r["lapse_rate"],
            r["avg_ease"] if r["avg_ease"] is not None else 999.0,
            -r["cards"],
            r["tag"],
        )
    )
    return rows


def cmd_sync(_args: argparse.Namespace) -> int:
    print("Triggering AnkiWeb sync...")
    anki_invoke("sync")
    print("AnkiWeb sync complete.")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    cfg = load_config()
    if getattr(args, "sync", False):
        print("Triggering AnkiWeb sync...")
        anki_invoke("sync")
        print("AnkiWeb sync complete.\n")
    deck = args.deck or cfg["deck"]
    query = f'deck:"{deck}"'
    if args.tag:
        query += f" tag:{args.tag}"

    note_ids = anki_invoke("findNotes", {"query": query})
    print(f"Deck '{deck}' (query: {query}): {len(note_ids)} notes")
    if not note_ids:
        return 0

    infos = anki_invoke("notesInfo", {"notes": note_ids})
    if args.by_tag:
        card_ids: list[int] = []
        for info in infos:
            card_ids.extend(int(cid) for cid in info.get("cards", []))
        card_infos = fetch_cards_info(card_ids)
        rows = summarize_tag_mastery(infos, card_infos, min_lapses=args.min_lapses)
        print(
            f"\nTag mastery summary (weakest first; struggling = lapses >= {args.min_lapses}):"
        )
        print(
            f"  {'Tag':22s} {'Cards':>5s} {'New':>4s} {'Mat':>4s} "
            f"{'Lapses':>6s} {'Strug':>5s} {'AvgEase':>8s} {'AvgIvl':>7s}"
        )
        print("  " + "-" * 68)
        for r in rows:
            ease_s = f"{r['avg_ease']:.0f}%" if r["avg_ease"] is not None else "—"
            ivl_s = f"{r['avg_ivl']:.1f}d" if r["avg_ivl"] is not None else "—"
            print(
                f"  {r['tag']:22s} {r['cards']:5d} {r['new']:4d} {r['mature']:4d} "
                f"{r['lapses']:6d} {r['struggling']:5d} {ease_s:>8s} {ivl_s:>7s}"
            )
    else:
        tag_counts: dict[str, int] = {}
        for info in infos:
            for tag in info.get("tags", []):
                tag_counts[tag] = tag_counts.get(tag, 0) + 1

        print("\nTag distribution:")
        for tag, count in sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"  {tag:20s} {count}")

    if args.struggling:
        lapse_query = f'{query} prop:lapses>={args.min_lapses}'
        card_ids = anki_invoke("findCards", {"query": lapse_query})
        print(f"\nStruggling cards (lapses >= {args.min_lapses}): {len(card_ids)}")
        if card_ids:
            card_infos = anki_invoke("cardsInfo", {"cards": card_ids[:25]})
            text_field, _ = resolve_cloze_fields(cfg["notetype"])
            for ci in sorted(card_infos, key=lambda c: -c.get("lapses", 0)):
                cfields = ci.get("fields", {})
                if "Item" in cfields:
                    txt = f"[Multi-Context] {cfields['Item'].get('value', '').strip()} — {cfields.get('Meaning', {}).get('value', '').strip()}"
                else:
                    txt = cfields.get(text_field, {}).get("value", "").strip()
                print(f"  - [lapses={ci.get('lapses', 0)}] {txt}")

    return 0


def build_parser() -> argparse.ArgumentParser:
    lang_parent = argparse.ArgumentParser(add_help=False)
    lang_parent.add_argument(
        "--lang",
        default=argparse.SUPPRESS,
        help="Target language folder under road_to_B1/<lang>/anki/ (default: nl, or auto-detected from file path)",
    )

    parser = argparse.ArgumentParser(
        description="Manage Personalized Language Tutor Anki Cloze & Multi-Context sets via AnkiConnect."
    )
    parser.add_argument(
        "--lang",
        default=None,
        help="Target language folder under road_to_B1/<lang>/anki/ (default: nl, or auto-detected from file path)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", parents=[lang_parent], help="Validate CSV files offline.")
    p_val.add_argument("files", nargs="*", help="CSV files to validate (default: all road_to_B1/<lang>/anki/*.csv)")
    p_val.set_defaults(func=cmd_validate)

    p_stat = sub.add_parser("status", parents=[lang_parent], help="Check AnkiConnect status and local CSV manifest.")
    p_stat.set_defaults(func=cmd_status)

    p_sync = sub.add_parser("sync", parents=[lang_parent], help="Trigger an AnkiWeb sync via AnkiConnect.")
    p_sync.set_defaults(func=cmd_sync)

    p_adopt = sub.add_parser("adopt", parents=[lang_parent], help="Link already-imported CSV cards to Anki note IDs.")
    p_adopt.add_argument("files", nargs="+", help="CSV file(s) to adopt")
    p_adopt.set_defaults(func=cmd_adopt)

    p_mc = sub.add_parser(
        "setup-multicontext",
        parents=[lang_parent],
        help="Install or update the rotating-sentence Multi-Context note type in Anki.",
    )
    p_mc.add_argument("--no-sync", action="store_true", help="Skip AnkiWeb sync after updating model")
    p_mc.set_defaults(func=cmd_setup_multicontext)

    p_push = sub.add_parser("push", parents=[lang_parent], help="Push/update CSV card sets into Anki via AnkiConnect.")
    p_push.add_argument("files", nargs="*", help="CSV file(s) to push")
    p_push.add_argument("--all", action="store_true", help="Push all non-already_synced CSVs in road_to_B1/<lang>/anki/")
    p_push.add_argument(
        "--include-already-synced",
        action="store_true",
        help="Also check sets marked already_synced when using --all",
    )
    p_push.add_argument("--deck", help="Override target Anki deck name")
    p_push.add_argument("--dry-run", action="store_true", help="Preview changes without modifying Anki")
    p_push.add_argument("--no-sync", action="store_true", help="Skip AnkiWeb sync after push")
    p_push.add_argument(
        "--update-template",
        action="store_true",
        help="Also refresh 'Dutch Multi-Context' templates/CSS if the model already exists",
    )
    p_push.set_defaults(func=cmd_push)

    p_insp = sub.add_parser("inspect", parents=[lang_parent], help="Inspect Anki deck tag counts, tag mastery, and struggling cards.")
    p_insp.add_argument("--sync", action="store_true", help="Sync with AnkiWeb before inspecting")
    p_insp.add_argument("--deck", help="Deck name (default from config.json)")
    p_insp.add_argument("--tag", help="Filter by tag")
    p_insp.add_argument(
        "--by-tag",
        action="store_true",
        help="Show per-tag mastery stats (new, mature, lapses, struggling, avg ease & interval)",
    )
    p_insp.add_argument("--struggling", action="store_true", help="Show cards with lapses")
    p_insp.add_argument("--min-lapses", type=int, default=2, help="Minimum lapses threshold (default: 2)")
    p_insp.set_defaults(func=cmd_inspect)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    lang = getattr(args, "lang", None) or infer_lang_from_paths(getattr(args, "files", None)) or DEFAULT_LANG
    set_lang(lang)
    try:
        return args.func(args)
    except AnkiConnectError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
