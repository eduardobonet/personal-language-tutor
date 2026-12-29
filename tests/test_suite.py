#!/usr/bin/env python3
"""Comprehensive automated test suite for the Dutch Tutoring Companion tooling.

Zero external Python dependencies (uses Python stdlib unittest + optional node
for browser/AnkiDroid JS template verification).

Run with:
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
DOCS_DUET_DIR = ROOT_DIR / "docs" / "duet"
sys.path.insert(0, str(SCRIPTS_DIR))

import anki_sync  # noqa: E402
import docx_tools  # noqa: E402
import duet_drill  # noqa: E402
import dutch_tts  # noqa: E402
import sheet_tools  # noqa: E402


class TestAnkiSync(unittest.TestCase):
    def test_keys_and_plain_sentence(self) -> None:
        s1 = "Ik {{c1::ben::hebben / zijn}} vroeg {{c2::opgestaan::got up}}."
        s2 = "Ik {{c1::ben::neutral}} vroeg {{c2::opgestaan::woke up}}."
        self.assertEqual(anki_sync.plain_sentence(s1), "ik ben vroeg opgestaan.")
        self.assertEqual(anki_sync.sentence_key(s1), anki_sync.sentence_key(s2))
        self.assertEqual(anki_sync.item_key("  Opzetten "), anki_sync.item_key("opzetten"))

    def test_validate_cloze_and_multicontext_csv(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            good_cloze = root / "good_cloze.csv"
            good_cloze.write_text(
                "#separator:comma\n#html:false\n#notetype:Cloze\n#tags column:3\n"
                '"Ik {{c1::heb::hebben / zijn}} de bus {{c2::genomen::taken}}.","I took the bus. (nemen = hebben)",les1 hebben-zijn\n',
                encoding="utf-8",
            )
            good_mc = root / "good_mc.csv"
            good_mc.write_text(
                "#separator:comma\n#html:false\n#notetype:Dutch Multi-Context\n#tags column:10\n"
                'opzetten,to put on,"scheidbaar: zette op - heeft opgezet",'
                '"Ik [[zet::put on]] mijn bril [[op::(prefix)]]. | I put on my glasses. | Hoofdzin splitst. | presens, separable",'
                '"Hij zei dat hij muziek [[opzet::puts on]]. | He said he puts on music. | Bijzin vast! | bijzin, separable",'
                '"","","","",les3 multicontext item::opzetten\n',
                encoding="utf-8",
            )
            ok, errors = anki_sync.validate_csv_files([good_cloze, good_mc])
            self.assertTrue(ok, f"Unexpected errors: {errors}")

            # Bad multi-context: only 1 sentence, unbalanced brackets, bad column count
            bad_mc = root / "bad_mc.csv"
            bad_mc.write_text(
                "#separator:comma\n#html:false\n#notetype:Dutch Multi-Context\n#tags column:10\n"
                'opzetten,to put on,note,"Ik [[zet::put on mijn bril. | trans | note","","","","","",tag1\n',
                encoding="utf-8",
            )
            ok_bad, errs_bad = anki_sync.validate_csv_files([bad_mc])
            self.assertFalse(ok_bad)
            joined = "\n".join(errs_bad)
            self.assertIn("at least 2 sentences", joined)
            self.assertIn("unbalanced", joined)

            # Duplicate Item across multi-context files
            ok_dup, errs_dup = anki_sync.validate_csv_files([good_mc, bad_mc])
            self.assertFalse(ok_dup)
            self.assertTrue(any("duplicate Item" in e for e in errs_dup))

            # Optional #deck: subdeck header is parsed cleanly
            subdeck_csv = root / "subdeck.csv"
            subdeck_csv.write_text(
                "#separator:comma\n#html:false\n#notetype:Cloze\n#deck:Dutch::Irregular Verbs\n#tags column:3\n"
                '"schrijven (to write) -> {{c1::schreef · heeft geschreven::imperfectum + perfectum}}","ij -> ee -> e",top50-irregular\n',
                encoding="utf-8",
            )
            headers_sub, cards_sub = anki_sync.parse_anki_csv(subdeck_csv)
            self.assertEqual(headers_sub.get("deck"), "Dutch::Irregular Verbs")
            self.assertEqual(len(cards_sub), 1)
            ok_sub, errs_sub = anki_sync.validate_csv_files([subdeck_csv])
            self.assertTrue(ok_sub, errs_sub)

    def test_summarize_tag_mastery_sorting(self) -> None:
        notes = [
            {"noteId": 1, "tags": ["les1", "bijzin"]},
            {"noteId": 2, "tags": ["les1", "hebben-zijn"]},
            {"noteId": 3, "tags": ["les2", "bijzin"]},
        ]
        cards = [
            {"note": 1, "reps": 5, "lapses": 3, "interval": 4, "factor": 2100},
            {"note": 2, "reps": 6, "lapses": 0, "interval": 35, "factor": 2650},
            {"note": 3, "reps": 0, "lapses": 0, "interval": 0, "factor": 0},
        ]
        rows = anki_sync.summarize_tag_mastery(notes, cards, min_lapses=2)
        by_tag = {r["tag"]: r for r in rows}
        self.assertEqual(rows[0]["tag"], "bijzin")  # highest lapse_rate among struggling
        self.assertEqual(by_tag["bijzin"]["struggling"], 1)
        self.assertEqual(by_tag["bijzin"]["new"], 1)
        self.assertEqual(by_tag["hebben-zijn"]["mature"], 1)
        self.assertAlmostEqual(by_tag["hebben-zijn"]["avg_ease"], 265.0)

    def test_multicontext_ankidroid_js_simulation(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not available")
        front_js = re.search(r"<script>(.*?)</script>", anki_sync.MULTICONTEXT_FRONT, re.S).group(1)
        back_js = re.search(r"<script>(.*?)</script>", anki_sync.MULTICONTEXT_BACK, re.S).group(1)
        slots = [
            "Ik [[zet::put on]] mijn bril [[op::(prefix)]]. | I put on my glasses. | Hoofdzin -> splitst. | presens, separable",
            "We hebben de tent [[opgezet::set up]]. | We set up the tent. | Perfectum <hebben>. | perfectum",
            "Hij zei dat hij muziek [[opzet::puts on]]. | He said he puts on music. | Bijzin vast & compleet! | bijzin",
        ]
        js_harness = f"""
        const itemText = "opzetten";
        const slots = {json.dumps(slots)};
        function mkStore() {{
          const m = new Map();
          return {{ getItem: k => m.has(k) ? m.get(k) : null, setItem: (k,v) => m.set(k, String(v)), removeItem: k => m.delete(k) }};
        }}
        const sessionStorage = mkStore();
        const localStorage = mkStore();
        function mkDoc() {{
          const els = {{}};
          const el = (id, t="") => ({{ id, textContent: t, innerHTML: "", style: {{}} }});
          for (const id of ["dmc-item","dmc-counter","dmc-front-sentence","dmc-back-meta","dmc-back-sentence","dmc-back-translation","dmc-back-note","dmc-others-wrap","dmc-others-summary","dmc-other-list"]) {{
            els[id] = el(id, id === "dmc-item" ? itemText : "");
          }}
          const slotEls = slots.map(s => ({{ textContent: s }}));
          return {{ els, getElementById: id => els[id] || null, querySelectorAll: sel => sel === "#dmc-pool .dmc-slot" ? slotEls : [] }};
        }}
        let prev = "";
        for (let i = 0; i < 12; i++) {{
          let window = {{}};
          let document = mkDoc();
          eval({json.dumps(front_js)});
          const badge = document.els["dmc-counter"].textContent;
          const frontHtml = document.els["dmc-front-sentence"].innerHTML;
          if (!frontHtml.includes("dmc-blank") || frontHtml.includes("[[")) throw new Error("Bad front: " + frontHtml);
          if (prev && prev === badge) throw new Error("Repeated consecutive slot: " + badge);
          prev = badge;
          // Simulate AnkiDroid WebView reload (wipe window!)
          window = {{}};
          document = mkDoc();
          eval({json.dumps(back_js)});
          const backMeta = document.els["dmc-back-meta"].innerHTML;
          const backHtml = document.els["dmc-back-sentence"].innerHTML;
          if (!backMeta.includes(badge)) throw new Error("Mismatch: " + badge + " vs " + backMeta);
          if (!backHtml.includes("dmc-answer") || backHtml.includes("[[")) throw new Error("Bad back: " + backHtml);
          // Re-render Back again (simulate Android screen rotation!)
          window = {{}};
          document = mkDoc();
          eval({json.dumps(back_js)});
          if (!document.els["dmc-back-meta"].innerHTML.includes(badge)) throw new Error("Rotation broke Back sync!");
        }}
        """
        res = subprocess.run(["node", "-e", js_harness], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)


class TestDocxTools(unittest.TestCase):
    def test_print_friendly_low_ink_and_proportional_columns(self) -> None:
        md = (
            "# Overzicht\n\n"
            "> Tip: gebruik `?` bij twijfel.\n\n"
            "| Nr | Infinitief | Engels | Imperfectum | Perfectum |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| 1 | **blijven** | to stay, remain |  |  |\n"
        )
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "print.docx"
            docx_tools.write_docx_from_md_text(md, out, print_friendly=True)
            with zipfile.ZipFile(out, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
                styles_xml = zf.read("word/styles.xml").decode("utf-8")
            # Low-ink: no blue header fill, no blue callout fill, no blue code shading
            self.assertNotIn("E8F0FE", doc_xml)
            self.assertNotIn("F4F8FC", doc_xml)
            self.assertNotIn("EEF4FA", doc_xml)
            self.assertNotIn("1F4E79", styles_xml)
            self.assertNotIn("2E75B6", styles_xml)
            # Compact 0.5" margins
            self.assertIn('w:top="720"', doc_xml)
            # Proportional columns: Nr column should be much narrower than blank write-in columns
            widths = [int(w) for w in re.findall(r'<w:gridCol w:w="(\d+)"/>', doc_xml)]
            self.assertEqual(len(widths), 5)
            self.assertLess(widths[0], 900)
            self.assertGreater(widths[3], 2400)
            self.assertGreater(widths[4], 2400)

    def test_roundtrip_and_sync_guards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dl_dir = root / ".tmp.drivedownload"
            dl_dir.mkdir()
            docx_path = root / "sample.docx"
            md_path = root / "sample.md"
            md_path.write_text(
                "# Titel\n\nEen **vet** woord en *cursief* en `code`.\n\n"
                "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
                "- Punt 1\n  - Subpunt\n\n"
                "<details>\n<summary>Antwoordmodel</summary>\n\n1. Goed antwoord.\n</details>\n",
                encoding="utf-8",
            )

            # 1. Write with --if-unchanged absent succeeds
            r1 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "docx_tools.py"), "write", str(docx_path), "--if-unchanged", "absent", "-i", str(md_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(r1.returncode, 0, r1.stderr)

            # 2. Absent now fails with exit 2
            r2 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "docx_tools.py"), "write", str(docx_path), "--if-unchanged", "absent", "-i", str(md_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 2)

            # 3. Read back & check content + [sync] metadata + zero stray asterisks
            r3 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "docx_tools.py"), "read", str(docx_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(r3.returncode, 0, r3.stderr)
            self.assertIn("[sync]", r3.stderr)
            self.assertIn("Antwoordmodel", r3.stdout)
            self.assertIn("1. Goed antwoord.", r3.stdout)
            self.assertNotIn("*", r3.stdout)

            # Verify Answer Key is rendered in invisible white text in document.xml
            with zipfile.ZipFile(docx_path, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8")
                self.assertIn('w:color w:val="FFFFFF"', doc_xml)

            # 4. --if-unchanged mtime_ns match vs mismatch
            mtime_ns = [t.split("=")[1] for t in r3.stderr.split() if t.startswith("mtime_ns=")][0]
            r4 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "docx_tools.py"), "write", str(docx_path), "--if-unchanged", mtime_ns, "-i", str(md_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(r4.returncode, 0, r4.stderr)

            r5 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "docx_tools.py"), "write", str(docx_path), "--if-unchanged", "99999", "-i", str(md_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(r5.returncode, 2)

            # 5. Active .tmp.drivedownload blocks write unless --force
            busy = dl_dir / "active.tmp"
            busy.write_text("downloading")
            r6 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "docx_tools.py"), "write", str(docx_path), "--wait-timeout", "0.2", "-i", str(md_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(r6.returncode, 2)
            r7 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "docx_tools.py"), "write", str(docx_path), "--wait-timeout", "0.1", "--force", "-i", str(md_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(r7.returncode, 0, r7.stderr)
            busy.unlink()

            # 6. No stray temp files left behind
            leftovers = [p.name for p in root.iterdir() if p.name.endswith(".tmp")]
            self.assertEqual(leftovers, [])


class TestSheetTools(unittest.TestCase):
    def test_col_helpers(self) -> None:
        self.assertEqual(sheet_tools.col_letter(1), "A")
        self.assertEqual(sheet_tools.col_letter(26), "Z")
        self.assertEqual(sheet_tools.col_letter(27), "AA")
        self.assertEqual(sheet_tools.col_index_from_letters("AA"), 27)

    def test_roundtrip_formulas_sharedstrings_and_guards(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dl_dir = root / ".tmp.drivedownload"
            dl_dir.mkdir()
            xlsx = root / "qmatrix.xlsx"
            spec_file = root / "spec.json"
            spec = {
                "sheets": [
                    {
                        "name": "Active KCs",
                        "headers": ["KC", "Pass", "Opps", "Pct"],
                        "rows": [
                            {"style": "normal", "cells": ["KC_A", 3, 4, {"f": 'IF(C2>0,B2/C2,"")', "fmt": "percent", "v": 0.75}]},
                            {"style": "summary", "cells": ["TOTAL", {"f": "SUM(B2:B2)", "style": "summary_int", "v": 3}, {"f": "SUM(C2:C2)", "style": "summary_int", "v": 4}, {"f": 'IF(C3>0,B3/C3,"")', "style": "summary_percent", "v": 0.75}]},
                        ],
                    },
                    {
                        "name": "History",
                        "headers": ["Date", "KC", "Modality"],
                        "rows": [["2026-12-10", "KC_A", "Spoken"]],
                    },
                ]
            }
            spec_file.write_text(json.dumps(spec), encoding="utf-8")

            r1 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "sheet_tools.py"), "write", str(xlsx), "--if-unchanged", "absent", "-i", str(spec_file)],
                capture_output=True, text=True,
            )
            self.assertEqual(r1.returncode, 0, r1.stderr)

            r2 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "sheet_tools.py"), "read", str(xlsx), "--json"],
                capture_output=True, text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertIn("[sync]", r2.stderr)
            data = json.loads(r2.stdout)
            self.assertEqual(len(data["sheets"]), 2)
            self.assertEqual(data["sheets"][0]["rows"][0], ["KC_A", 3, 4, 0.75])
            self.assertEqual(data["sheets"][1]["rows"][0], ["2026-12-10", "KC_A", "Spoken"])

            # Check sha256 --if-unchanged guard
            sha = sheet_tools.file_sha256(xlsx)
            r3 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "sheet_tools.py"), "write", str(xlsx), "--if-unchanged", f"sha256:{sha}", "-i", str(spec_file)],
                capture_output=True, text=True,
            )
            self.assertEqual(r3.returncode, 0, r3.stderr)
            r4 = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "sheet_tools.py"), "write", str(xlsx), "--if-unchanged", "sha256:deadbeef", "-i", str(spec_file)],
                capture_output=True, text=True,
            )
            self.assertEqual(r4.returncode, 2)

            # Verify sharedStrings.xml + sparse columns (Google Sheets export format)
            gs = root / "gsheets.xlsx"
            with zipfile.ZipFile(gs, "w") as zf:
                zf.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="S1" sheetId="1" r:id="rId1"/></sheets></workbook>')
                zf.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
                zf.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>Code</t></si><si><t>KC_X</t></si></sst>')
                zf.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="D1"><v>42</v></c></row><row r="2"><c r="A2" t="s"><v>1</v></c><c r="D2"><v>7</v></c></row></sheetData></worksheet>')
            wb = sheet_tools.read_xlsx(gs)
            self.assertEqual(wb["sheets"][0]["headers"], ["Code", "", "", 42])
            self.assertEqual(wb["sheets"][0]["rows"][0], ["KC_X", "", "", 7])


class TestDuetDrillAndTTS(unittest.TestCase):
    def test_pause_estimation_and_pcm(self) -> None:
        a_short, s_short = duet_drill.estimate_pause_seconds("Ik voel me goed.", 10.5, 4.0)
        a_long, s_long = duet_drill.estimate_pause_seconds(
            "Als jij je goed voorbereidt, haal je het examen zeker volgende week.", 10.5, 4.0
        )
        self.assertGreaterEqual(a_short, 10.5)
        self.assertGreater(a_long, a_short)
        self.assertGreater(s_long, s_short)
        self.assertEqual(len(duet_drill.make_silence_pcm(0.5, 24000)), 24000)
        self.assertGreater(len(duet_drill.make_tone_pcm(660.0, 0.1, 24000)), 4000)

    def test_all_cli_help_flags(self) -> None:
        for script in ("anki_sync.py", "docx_tools.py", "sheet_tools.py", "dutch_tts.py", "duet_drill.py"):
            res = subprocess.run([sys.executable, str(SCRIPTS_DIR / script), "--help"], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"{script} --help failed: {res.stderr}")
        res_sub = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "duet_drill.py"), "build", "--help"],
            capture_output=True, text=True,
        )
        self.assertEqual(res_sub.returncode, 0, res_sub.stderr)

    def test_cmd_build_concurrent_ordering_with_mock_synth(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spec = {
                "id": "unit_duet",
                "title": "Unit Test Duet",
                "focus_kcs": ["KC_BIJZIN_WO"],
                "items": [
                    {
                        "en": f"Sentence {i}",
                        "nl": f"Zin nummer {i}.",
                        "cue": "hoewel" if i == 1 else "",
                        "tip": "Check woordvolgorde." if i == 1 else "",
                        "kcs": ["KC_BIJZIN_WO"],
                        "note": f"note {i}",
                    }
                    for i in range(1, 7)
                ],
            }
            spec_path = root / "spec.json"
            out_path = root / "out.duet.json"
            spec_path.write_text(json.dumps(spec), encoding="utf-8")

            def fake_synth(text, *_args, **_kwargs):
                return f"FAKE:{text}".encode("utf-8"), "audio/mpeg"

            args = argparse.Namespace(
                spec=str(spec_path),
                lang="nl",
                out=str(out_path),
                en_voice=None,
                target_voice=None,
                target_rate=None,
                target_repeats=None,
                attempt_s=None,
                shadow_s=None,
                no_m4a=True,
                workers=3,
                require_neural=False,
            )
            with mock.patch.object(duet_drill, "synth_clip", side_effect=fake_synth):
                rc = duet_drill.cmd_build(args)
            self.assertEqual(rc, 0)
            bundle = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(bundle["lang"], "nl")
            self.assertEqual(bundle["target_rate"], "-25%")
            self.assertEqual(bundle["nl_rate"], "-25%")
            self.assertEqual(bundle["target_repeats"], 2)
            self.assertEqual(bundle["nl_repeats"], 2)
            self.assertEqual(len(bundle["items"]), 6)
            for idx, item in enumerate(bundle["items"], start=1):
                self.assertEqual(item["id"], idx)
                self.assertGreaterEqual(item["attempt_s"], 15.0)
                self.assertEqual(base64.b64decode(item["en_audio_b64"]).decode(), f"FAKE:Sentence {idx}")
                self.assertEqual(base64.b64decode(item["target_audio_b64"]).decode(), f"FAKE:Zin nummer {idx}.")
            self.assertEqual(bundle["items"][0]["cue"], "hoewel")
            self.assertEqual(bundle["items"][0]["tip"], "Check woordvolgorde.")
            self.assertEqual(base64.b64decode(bundle["items"][0]["cue_audio_b64"]).decode(), "FAKE:Gebruik: hoewel.")

            # Verify Italian multi-language build
            it_spec = {
                "id": "it_duet",
                "lang": "it",
                "title": "Italian Test",
                "items": [{"en": "Good morning", "target": "Buongiorno."}],
            }
            it_spec_path = root / "it_spec.json"
            it_out_path = root / "it_out.duet.json"
            it_spec_path.write_text(json.dumps(it_spec), encoding="utf-8")
            it_args = argparse.Namespace(
                spec=str(it_spec_path),
                lang=None,
                out=str(it_out_path),
                en_voice=None,
                target_voice=None,
                target_rate=None,
                target_repeats=None,
                attempt_s=None,
                shadow_s=None,
                no_m4a=True,
                workers=1,
                require_neural=False,
            )
            with mock.patch.object(duet_drill, "synth_clip", side_effect=fake_synth):
                self.assertEqual(duet_drill.cmd_build(it_args), 0)
            it_bundle = json.loads(it_out_path.read_text(encoding="utf-8"))
            self.assertEqual(it_bundle["lang"], "it")
            self.assertEqual(it_bundle["lang_code"], "IT")
            self.assertEqual(it_bundle["target_voice"], "it-IT-ElsaNeural")
            self.assertEqual(base64.b64decode(it_bundle["items"][0]["target_audio_b64"]).decode(), "FAKE:Buongiorno.")

            # Verify catalog.json generation
            cat_path = duet_drill.build_catalog(root)
            cat = json.loads(cat_path.read_text(encoding="utf-8"))
            self.assertEqual(len(cat["drills"]), 2)
            self.assertEqual(cat["drills"][0]["filename"], "it_out.duet.json")
            self.assertIn("hoewel", cat["drills"][1]["cues"])

    def test_dutch_tts_list_voices_cli(self) -> None:
        for script_name in ("tutor_tts.py", "dutch_tts.py"):
            res = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / script_name), "--list-voices"],
                capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("nl-NL-FennaNeural", res.stdout)
            self.assertIn("it-IT-ElsaNeural", res.stdout)
            self.assertIn("Xander", res.stdout)

        self.assertEqual(anki_sync.infer_lang_from_paths(["road_to_B1/it/anki/les01.csv"]), "it")
        self.assertEqual(anki_sync.infer_lang_from_paths(["road_to_B1/nl/anki/les01.csv"]), "nl")


class TestDuetWebPWA(unittest.TestCase):
    def test_manifest_and_sw_and_js_syntax(self) -> None:
        manifest = json.loads((DOCS_DUET_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["display"], "standalone")
        self.assertIn("start_url", manifest)
        self.assertIn("scope", manifest)
        self.assertIn("id", manifest)
        icons = manifest.get("icons", [])
        sizes = {ic.get("sizes") for ic in icons}
        self.assertIn("192x192", sizes)
        self.assertIn("512x512", sizes)
        self.assertTrue(any("maskable" in ic.get("purpose", "") for ic in icons))
        for ic in icons:
            icon_path = DOCS_DUET_DIR / ic["src"].lstrip("./")
            self.assertTrue(icon_path.is_file(), f"Missing PWA icon: {icon_path}")
            raw = icon_path.read_bytes()
            self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n", f"Not a valid PNG: {icon_path}")
            w, h = struct.unpack(">II", raw[16:24])
            self.assertEqual(f"{w}x{h}", ic["sizes"], f"PNG dimensions mismatch for {icon_path}")

        sw_src = (DOCS_DUET_DIR / "sw.js").read_text(encoding="utf-8")
        self.assertIn("url.origin !== self.location.origin", sw_src)

        html = (DOCS_DUET_DIR / "index.html").read_text(encoding="utf-8")
        scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
        self.assertEqual(len(scripts), 1)
        inline_js = scripts[0]

        # Key functional hooks must be present
        for needle in (
            "initTokenClient",
            "mediaSession",
            "setActionHandler",
            "nexttrack",
            "previoustrack",
            "createMediaStreamDestination",
            "upload/drive/v3/files?uploadType=multipart",
            "wakeLock",
            "nl_repeats",
            "target_repeats",
            "resolveLangFromUrl",
            "pickRecommendedDrill",
            "parseInboxHistory",
            "catalog.json",
            "target_audio_b64",
            "cue_audio_b64",
            "createSilentAudioTimer",
            "buildLightTip",
            "extendBtn",
            "beforeinstallprompt",
            "forceTimed",
        ):
            self.assertIn(needle, inline_js, f"Missing expected PWA hook: {needle}")
        self.assertNotIn('id="lang-select"', html, "Language picker dropdown should be removed in favor of URL routing")
        for route in ("nl/index.html", "it/index.html", "duet/nl/index.html", "duet/it/index.html", "404.html"):
            self.assertTrue((ROOT_DIR / "docs" / route).is_file(), f"Missing URL route file: docs/{route}")

        # Ensure waitWithProgress does NOT rely on requestAnimationFrame (breaks on locked phone!)
        m_wait = re.search(r"function waitWithProgress\(.*?\n    \}", inline_js, re.S)
        self.assertIsNotNone(m_wait)
        self.assertNotIn("requestAnimationFrame", m_wait.group(0))
        self.assertIn("createSilentAudioTimer", m_wait.group(0))

        if not shutil.which("node"):
            self.skipTest("node not available")
        with tempfile.TemporaryDirectory() as td:
            js_file = Path(td) / "inline.js"
            js_file.write_text(inline_js, encoding="utf-8")
            r1 = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            r2 = subprocess.run(["node", "--check", str(DOCS_DUET_DIR / "sw.js")], capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            r3 = subprocess.run(["node", "--check", str(DOCS_DUET_DIR / "practice.js")], capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stderr)
            r4 = subprocess.run(["node", "--check", str(DOCS_DUET_DIR / "tracker.js")], capture_output=True, text=True)
            self.assertEqual(r4.returncode, 0, r4.stderr)

    def test_practice_markdown_parser_and_submission_in_node(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not available")
        practice_js = str((DOCS_DUET_DIR / "practice.js").resolve())
        tracker_js = str((DOCS_DUET_DIR / "tracker.js").resolve())
        sample_md = str((DOCS_DUET_DIR / "sample_worksheet.md").resolve())
        harness = f"""
        const fs = require("fs");
        const P = require({json.dumps(practice_js)});
        const T = require({json.dumps(tracker_js)});
        const raw = fs.readFileSync({json.dumps(sample_md)}, "utf8");
        const doc = P.parseWorksheetMarkdown(raw);
        if (doc.meta.id !== "sample_practice_nl") throw new Error("Bad id: " + doc.meta.id);
        if (doc.meta.round !== 2 || doc.meta.status !== "feedback") throw new Error("Bad round/status");
        if (doc.cleanBody.includes(":::answer-key") || doc.cleanBody.includes("Na 'omdat' gaan alle")) {{
          throw new Error("Answer key leaked into rendered body!");
        }}
        if (doc.fields.length !== 4) throw new Error("Expected 4 fields, got " + doc.fields.length);
        const types = doc.fields.map(f => f.type).join(",");
        if (types !== "input,check,radio,textarea") throw new Error("Unexpected field types: " + types);
        const feedbackCallouts = doc.blocks.filter(b => b.type === "callout" && b.kind === "feedback");
        if (feedbackCallouts.length !== 1) throw new Error("Missing feedback callout");
        const sub = P.buildSubmissionMarkdown(
          doc,
          {{ q2: "Ik blijf thuis, omdat ik een drukke week heb gehad.", q3: ["daarom", "toch"], q4: "A) Sorry, ik ben te laat, omdat de trein vertraging had.", q5: "Na omdat staat het werkwoord achteraan." }},
          {{ q3: true }},
          "2026-12-13 13:45"
        );
        if (!sub.includes("status: submitted") || !sub.includes("answered: 4/4")) throw new Error("Bad frontmatter");
        if (!sub.includes("unsure: [q3]")) throw new Error("Missing unsure flag");
        if (!sub.includes("- [x] daarom") || !sub.includes("- [ ] omdat")) throw new Error("Bad checkbox state");
        if (!sub.includes("- (x) A) Sorry")) throw new Error("Bad radio state");
        if (!sub.includes("**Ronde 2 (q2):** Ik blijf thuis")) throw new Error("Missing Ronde 2 input answer");
        if (!sub.includes(":::answer-key") || !sub.includes("Na 'omdat' gaan alle")) throw new Error("Answer key lost on serialize!");
        // Test single-file draft save -> reload across devices (preserves [[draft:...]], (x), [x], unsure, and :::answer-key)
        const draftMd = P.serializeWorksheetMarkdown(
          doc,
          {{ q2: "", q3: ["daarom", "toch"], q4: "A) Sorry, ik ben te laat, omdat de trein vertraging had.", q5: "Regel 1\\nRegel 2" }},
          {{ q5: true }},
          "draft",
          "2026-12-13T17:58:00.000Z"
        );
        if (!draftMd.includes("status: feedback") || !draftMd.includes("answered: 3/4")) throw new Error("Bad draft frontmatter");
        if (!draftMd.includes("[[draft:q5]]") || !draftMd.includes(":::answer-key")) throw new Error("Missing draft block or answer key");
        const reparsedDraft = P.parseWorksheetMarkdown(draftMd);
        if (reparsedDraft.cleanBody.includes(":::answer-key")) throw new Error("Answer key leaked after reload!");
        const restored = P.extractInitialState(reparsedDraft);
        if (restored.answers.q2 !== undefined) throw new Error("Empty q2 should remain unanswered");
        if (JSON.stringify(restored.answers.q3) !== JSON.stringify(["daarom", "toch"])) throw new Error("Checkbox draft reload failed");
        if (!restored.answers.q4 || !restored.answers.q4.startsWith("A) Sorry")) throw new Error("Radio draft reload failed");
        if (restored.answers.q5 !== "Regel 1\\nRegel 2") throw new Error("Multi-line textarea draft reload failed: " + restored.answers.q5);
        if (!restored.unsure.q5) throw new Error("Unsure flag draft reload failed");
        // Test re-edit of submitted single file (must not duplicate Ronde 2 callouts)
        const reparsedSub = P.parseWorksheetMarkdown(sub);
        const subInit = P.extractInitialState(reparsedSub);
        if (subInit.answers.q2 !== "Ik blijf thuis, omdat ik een drukke week heb gehad.") throw new Error("Submitted answer reload failed");
        const resub = P.serializeWorksheetMarkdown(reparsedSub, subInit.answers, subInit.unsure, "submit", "2026-12-13T18:10:00.000Z");
        if ((resub.match(/\\*\\*Ronde 2 \\(q2\\):\\*\\*/g) || []).length !== 1) throw new Error("Duplicate Ronde 2 callout on resubmit!");
        // Test cross-device Web -> Mobile -> Web stale draft protection
        const tWeb = Date.parse("2026-12-13T17:00:00.000Z");
        const tMobile = Date.parse("2026-12-13T18:00:00.000Z");
        if (P.shouldUseLocalOfflineDraft({{ ts: tWeb, round: 1 }}, {{ status: "submitted", round: 1, updated_at: "2026-12-13T18:00:00.000Z" }}, tMobile)) {{
          throw new Error("Stale web draft must NEVER override submitted mobile worksheet");
        }}
        if (P.shouldUseLocalOfflineDraft({{ ts: tWeb, round: 1 }}, {{ status: "in_progress", round: 1, updated_at: "2026-12-13T18:00:00.000Z" }}, tMobile)) {{
          throw new Error("Older web draft must NEVER override newer mobile in_progress Drive file");
        }}
        if (!P.shouldUseLocalOfflineDraft({{ ts: tMobile + 10000, round: 1 }}, {{ status: "in_progress", round: 1, updated_at: "2026-12-13T18:00:00.000Z" }}, tMobile)) {{
          throw new Error("Newer offline buffer should be restored");
        }}
        // Test delayed feedback hold (graded_pending + feedback_release_at)
        const pendingMeta = P.parseFrontmatter("---\\nid: w1\\nstatus: graded_pending\\nfeedback_delay: 60\\nfeedback_release_at: 2026-12-21T13:00:00Z\\n---\\nBody").meta;
        if (pendingMeta.feedback_delay !== 60 || pendingMeta.feedback_release_at !== "2026-12-21T13:00:00Z") {{
          throw new Error("Frontmatter feedback_delay/feedback_release_at parse failed");
        }}
        if (!P.isFeedbackLocked(pendingMeta, Date.parse("2026-12-21T12:30:00Z"))) {{
          throw new Error("Feedback should be locked before release timestamp");
        }}
        if (P.effectiveWorksheetStatus(pendingMeta, Date.parse("2026-12-21T12:30:00Z")) !== "graded_pending") {{
          throw new Error("Effective status should be graded_pending while locked");
        }}
        if (P.isFeedbackLocked(pendingMeta, Date.parse("2026-12-21T13:00:00Z"))) {{
          throw new Error("Feedback should unlock at release timestamp");
        }}
        if (P.effectiveWorksheetStatus(pendingMeta, Date.parse("2026-12-21T13:00:00Z")) !== "feedback") {{
          throw new Error("Effective status should transition to feedback once unlocked");
        }}
        // Test worksheet list sorting: incomplete first (modifiedTime desc), then completed (modifiedTime desc)
        const sortedWs = P.sortWorksheets([
          {{ file: {{ id: "d1", modifiedTime: "2026-12-24T00:10:00Z" }}, meta: {{ status: "done" }} }},
          {{ file: {{ id: "o1", modifiedTime: "2026-12-20T10:00:00Z" }}, meta: {{ status: "open" }} }},
          {{ file: {{ id: "f1", modifiedTime: "2026-12-23T12:00:00Z" }}, meta: {{ status: "feedback" }} }},
          {{ file: {{ id: "d2", modifiedTime: "2026-12-22T09:00:00Z" }}, meta: {{ status: "done" }} }}
        ]);
        const sortedIds = sortedWs.map((x) => x.file.id).join(",");
        if (sortedIds !== "f1,o1,d1,d2") {{
          throw new Error("Expected incomplete worksheets before completed, got: " + sortedIds);
        }}
        if (T.parseSpokenPct("9/16 (56%)") !== 56) throw new Error("Bad parseSpokenPct");
        if (T.formatPctVal(0.876) !== 88) throw new Error("Bad formatPctVal");
        const mockTracker = {{
          sheets: {{
            trend: {{
              headers: ["KC Code", "Knowledge Component", "Priority", "2026-11-30", "2026-12-09 (23:18)", "2026-12-10 (Duet 1-3)", "2026-12-12 (Duet 5-7)", "2026-12-14 (CP2)", "Delta"],
              rows: [
                ["KC_BIJZIN_WO", "Bijzin word order", "High", 0.83, 0.33, 0.56, 0.68, 0.75, 0.42],
                ["KC_SOFT_IMP", "Imperfectum", "High", "", 0.0, 0.0, 0.14, 0.38, 0.38]
              ]
            }},
            audit: {{
              headers: ["Timestamp", "Batch", "Modality", "Total Opps", "Tier 1 High 1st %", "All KCs", "Flags", "Anki", "Bottleneck", "Highlights"],
              rows: [
                ["2026-11-30 23:42", "Les 1", "Written", 412, 0.925, 0.913, 0, "", "", "Baseline"],
                ["2026-12-10 08:08", "Duet 1-3", "Spoken", 108, 0.57, 0.528, 2, "", "", "Spoken jump"],
                ["2026-12-12 09:49", "Duet 5-7", "Spoken", 96, 0.589, 0.552, 1, "", "", "Bijzin spoken"],
                ["2026-12-14 22:46", "CP2 + Les 4", "Written", 812, 0.852, 0.825, 0, "", "", "CP2 done"]
              ]
            }}
          }}
        }};
        const wTrend = T.buildTrendSeries(mockTracker.sheets.trend, mockTracker.sheets.audit, "written");
        if (wTrend.cols.length !== 3 || wTrend.series.length !== 2) throw new Error("Bad written trend series");
        const sTrend = T.buildTrendSeries(mockTracker.sheets.trend, mockTracker.sheets.audit, "spoken");
        if (sTrend.cols.length !== 2 || sTrend.series.length !== 2) throw new Error("Bad spoken trend series");
        const svg = T.renderLineChartSvg(wTrend, wTrend.defaultSelected);
        if (!svg.includes("<svg") || !svg.includes("<polyline") || !svg.includes("80% target")) throw new Error("Bad SVG chart");
        const rep = T.computeWeeklyReport(mockTracker, Date.parse("2026-12-15T12:00:00Z"));
        if (rep.sessionCount !== 3 || rep.writtenOppsGained !== 400 || rep.spokenOppsWeek !== 204) {{
          throw new Error("Bad weekly report: " + JSON.stringify(rep));
        }}
        if (!rep.topGain || rep.topGain.shortCode !== "BIJZIN_WO" || rep.topGain.delta !== 42) {{
          throw new Error("Bad weekly topGain: " + JSON.stringify(rep.topGain));
        }}
        console.log("PRACTICE + TRACKER OK");
        """
        res = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("PRACTICE + TRACKER OK", res.stdout)

    def test_practice_background_review_does_not_clobber_active_sheet_in_node(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not available")
        practice_js = str((DOCS_DUET_DIR / "practice.js").resolve())
        harness = f"""
        const P = require({json.dumps(practice_js)});
        function makeClassList(initial) {{
          const s = new Set(initial || []);
          return {{
            add: (c) => s.add(c),
            remove: (c) => s.delete(c),
            contains: (c) => s.has(c),
            toggle: (c, force) => {{
              if (force === undefined) {{ if (s.has(c)) s.delete(c); else s.add(c); }}
              else if (force) s.add(c);
              else s.delete(c);
            }}
          }};
        }}
        function makeEl(tag, hidden) {{
          const listeners = {{}};
          const el = {{
            tagName: (tag || "div").toUpperCase(),
            className: "",
            classList: makeClassList(hidden ? ["hidden"] : []),
            textContent: "",
            innerHTML: "",
            value: "",
            disabled: false,
            style: {{}},
            children: [],
            appendChild(child) {{ this.children.push(child); return child; }},
            addEventListener(ev, fn) {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
            dispatch(ev) {{ return Promise.all((listeners[ev] || []).map((fn) => fn({{ target: el }}))); }},
            querySelector() {{ return makeEl("span"); }},
            querySelectorAll() {{ return []; }}
          }};
          return el;
        }}
        const ids = {{
          "practice-list-view": makeEl("div", false),
          "practice-form-view": makeEl("div", true),
          "practice-status": makeEl("div"),
          "practice-list": makeEl("div"),
          "practice-refresh-btn": makeEl("button"),
          "practice-sample-btn": makeEl("button"),
          "practice-back-btn": makeEl("button"),
          "practice-review-btn": makeEl("button", true),
          "practice-edit-btn": makeEl("button", true),
          "practice-form-title": makeEl("h2"),
          "practice-form-badge": makeEl("span"),
          "practice-form-progress": makeEl("div"),
          "practice-draft-status": makeEl("div"),
          "practice-form-body": makeEl("div"),
          "practice-save-top-btn": makeEl("button"),
          "practice-save-btn": makeEl("button"),
          "practice-action-row": makeEl("div"),
          "practice-submit-btn": makeEl("button"),
          "practice-download-btn": makeEl("button"),
          "practice-submit-ok": makeEl("div", true),
          "practice-submit-err": makeEl("div", true),
          "practice-nav-badge": makeEl("span", true)
        }};
        const store = {{}};
        global.localStorage = {{
          getItem: (k) => (k in store ? store[k] : null),
          setItem: (k, v) => {{ store[k] = String(v); }},
          removeItem: (k) => {{ delete store[k]; }}
        }};
        global.document = {{
          visibilityState: "visible",
          getElementById: (id) => ids[id] || null,
          createElement: (tag) => makeEl(tag),
          addEventListener: () => {{}}
        }};
        global.window = {{ confirm: () => true, scrollTo: () => {{}} }};

        const sheetAMd = "---\\nid: sheet_a\\ntitle: Sheet A\\nround: 1\\nstatus: open\\n---\\n1. Vraag A\\n[[input:q1]]\\n[[draft:q1]]\\nantwoord A\\n[[/draft]]\\n";
        const sheetAGradedMd = "---\\nid: sheet_a\\ntitle: Sheet A\\nround: 2\\nstatus: feedback\\n---\\n1. Vraag A\\n> **Feedback (Ronde 1):** Probeer opnieuw.\\n[[input:q1]]\\n";
        const sheetBMd = "---\\nid: sheet_b\\ntitle: Sheet B\\nround: 1\\nstatus: open\\n---\\n1. Vraag B\\n[[input:q1]]\\n";

        let pendingResolvers = [];
        let trackerRefreshes = 0;
        let drivePatches = [];
        global.fetch = (url) => {{
          if (String(url).endsWith("/review")) {{
            return new Promise((resolve) => {{ pendingResolvers.push(resolve); }});
          }}
          return Promise.resolve({{ ok: true, json: async () => ({{}}), text: async () => "" }});
        }};
        const app = {{
          getLang: () => "nl",
          isConnected: () => true,
          getLangFolderId: async () => "lang-folder",
          findFolder: async () => "ws-folder",
          createFolder: async () => "ws-folder",
          getGraderUrl: () => "https://grader.europe-west4.run.app",
          getAccessToken: async () => "tok",
          refreshTracker: () => {{ trackerRefreshes += 1; }},
          onDriveReady: () => {{}},
          driveFetch: async (url, opts) => {{
            if (opts && opts.method === "PATCH") {{
              drivePatches.push({{ url: String(url), body: opts.body }});
              return {{ ok: true, json: async () => ({{ id: "ok", modifiedTime: "2026-12-22T15:00:00Z" }}) }};
            }}
            return {{ ok: true, json: async () => ({{ files: [] }}), text: async () => "" }};
          }}
        }};

        (async () => {{
          const ui = P.initPracticeUI(app);

          // Case 1: Submit Sheet A, switch to Sheet B while Sheet A is being reviewed -> Sheet B must stay untouched!
          ui.openWorksheet(sheetAMd, {{ isDemo: false, fileId: "file-a", name: "sheet_a.md", modifiedTime: "2026-12-22T14:00:00Z" }});
          const submitPromise1 = ids["practice-submit-btn"].dispatch("click");
          // Wait until /review fetch is in flight
          while (pendingResolvers.length < 1) await new Promise((r) => setTimeout(r, 5));

          // Navigate back and open Sheet B while Sheet A review is still pending
          await ids["practice-back-btn"].dispatch("click");
          ui.openWorksheet(sheetBMd, {{ isDemo: false, fileId: "file-b", name: "sheet_b.md", modifiedTime: "2026-12-22T14:05:00Z" }});
          if (ids["practice-form-title"].textContent !== "Sheet B") throw new Error("Expected Sheet B open");

          // Verify saving Sheet B works even while Sheet A's AI review is still running
          const patchesBefore = drivePatches.length;
          await ids["practice-save-btn"].dispatch("click");
          if (drivePatches.length !== patchesBefore + 1 || !drivePatches[drivePatches.length - 1].url.includes("file-b")) {{
            throw new Error("Expected Sheet B save to succeed while Sheet A review is in flight");
          }}

          // Now Sheet A's review finishes!
          pendingResolvers.shift()({{
            ok: true,
            status: 200,
            json: async () => ({{
              ok: true,
              status: "feedback",
              round: 2,
              passed: 0,
              remaining: 1,
              tracker_updated: true,
              modified_time: "2026-12-22T15:01:00Z",
              updated_markdown: sheetAGradedMd
            }})
          }});
          await submitPromise1;
          await new Promise((r) => setTimeout(r, 20));

          if (ids["practice-form-title"].textContent !== "Sheet B") {{
            throw new Error("Background review clobbered active Sheet B with: " + ids["practice-form-title"].textContent);
          }}
          if (!ids["practice-submit-ok"].classList.contains("hidden")) {{
            throw new Error("Sheet A review banner leaked onto Sheet B!");
          }}
          const cachedA = JSON.parse(store["plt_ws_meta_nl_file-a"] || "{{}}");
          if (!cachedA.meta || cachedA.meta.status !== "feedback") {{
            throw new Error("Expected Sheet A metadata cache to be updated in background");
          }}
          if (trackerRefreshes < 1) throw new Error("Expected tracker refresh after background review");

          // Case 2: Submit Sheet A, go back to list view -> resolving review must NOT yank user out of list view
          ui.openWorksheet(sheetAMd, {{ isDemo: false, fileId: "file-a", name: "sheet_a.md", modifiedTime: "2026-12-22T14:00:00Z" }});
          const submitPromise2 = ids["practice-submit-btn"].dispatch("click");
          while (pendingResolvers.length < 1) await new Promise((r) => setTimeout(r, 5));
          await ids["practice-back-btn"].dispatch("click");
          pendingResolvers.shift()({{
            ok: true,
            status: 200,
            json: async () => ({{
              ok: true,
              status: "feedback",
              round: 2,
              passed: 0,
              remaining: 1,
              modified_time: "2026-12-22T15:02:00Z",
              updated_markdown: sheetAGradedMd
            }})
          }});
          await submitPromise2;
          await new Promise((r) => setTimeout(r, 20));
          if (!ids["practice-form-view"].classList.contains("hidden") || ids["practice-list-view"].classList.contains("hidden")) {{
            throw new Error("Background review yanked user out of list view!");
          }}

          // Case 3: Stay on Sheet A while review finishes -> SHOULD update view and show banner
          ui.openWorksheet(sheetAMd, {{ isDemo: false, fileId: "file-a", name: "sheet_a.md", modifiedTime: "2026-12-22T14:00:00Z" }});
          const submitPromise3 = ids["practice-submit-btn"].dispatch("click");
          while (pendingResolvers.length < 1) await new Promise((r) => setTimeout(r, 5));
          pendingResolvers.shift()({{
            ok: true,
            status: 200,
            json: async () => ({{
              ok: true,
              status: "feedback",
              round: 2,
              passed: 0,
              remaining: 1,
              modified_time: "2026-12-22T15:03:00Z",
              updated_markdown: sheetAGradedMd
            }})
          }});
          await submitPromise3;
          await new Promise((r) => setTimeout(r, 20));
          if (ids["practice-form-title"].textContent !== "Sheet A" || ids["practice-form-badge"].textContent !== "Round 2 · Feedback") {{
            throw new Error("Expected active Sheet A to update with Round 2 feedback, got: " + ids["practice-form-badge"].textContent);
          }}
          if (ids["practice-submit-ok"].classList.contains("hidden")) {{
            throw new Error("Expected review completion banner when still viewing Sheet A");
          }}
          console.log("BACKGROUND REVIEW GUARD OK");
        }})().catch((e) => {{ console.error(e); process.exit(1); }});
        """
        res = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("BACKGROUND REVIEW GUARD OK", res.stdout)

    def test_practice_submit_and_save_with_expired_token_in_node(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not available")
        practice_js = DOCS_DUET_DIR / "practice.js"
        harness = f"""
        const P = require({json.dumps(str(practice_js))});
        let downloadedFiles = [];
        function makeEl(tag, hidden = false) {{
          const classes = new Set(hidden ? ["hidden"] : []);
          const listeners = {{}};
          const el = {{
            tagName: tag.toUpperCase(),
            textContent: "",
            innerHTML: "",
            className: "",
            disabled: false,
            value: "",
            checked: false,
            href: "",
            download: "",
            classList: {{
              add: (c) => classes.add(c),
              remove: (c) => classes.delete(c),
              toggle: (c, force) => (force === undefined ? (classes.has(c) ? classes.delete(c) : classes.add(c)) : (force ? classes.add(c) : classes.delete(c))),
              contains: (c) => classes.has(c)
            }},
            style: {{}},
            children: [],
            appendChild(child) {{ this.children.push(child); return child; }},
            addEventListener(ev, fn) {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
            dispatch(ev) {{ return Promise.all((listeners[ev] || []).map((fn) => fn({{ target: el }}))); }},
            click() {{ if (this.download) downloadedFiles.push(this.download); }},
            querySelector() {{ return makeEl("span"); }},
            querySelectorAll() {{ return []; }}
          }};
          return el;
        }}
        const ids = {{
          "practice-list-view": makeEl("div", false),
          "practice-form-view": makeEl("div", true),
          "practice-status": makeEl("div"),
          "practice-list": makeEl("div"),
          "practice-refresh-btn": makeEl("button"),
          "practice-sample-btn": makeEl("button"),
          "practice-back-btn": makeEl("button"),
          "practice-review-btn": makeEl("button", true),
          "practice-edit-btn": makeEl("button", true),
          "practice-form-title": makeEl("h2"),
          "practice-form-badge": makeEl("span"),
          "practice-form-progress": makeEl("div"),
          "practice-draft-status": makeEl("div"),
          "practice-form-body": makeEl("div"),
          "practice-save-top-btn": makeEl("button"),
          "practice-save-btn": makeEl("button"),
          "practice-action-row": makeEl("div"),
          "practice-submit-btn": makeEl("button"),
          "practice-download-btn": makeEl("button"),
          "practice-submit-ok": makeEl("div", true),
          "practice-submit-err": makeEl("div", true),
          "practice-nav-badge": makeEl("span", true)
        }};
        const store = {{}};
        global.localStorage = {{
          getItem: (k) => (k in store ? store[k] : null),
          setItem: (k, v) => {{ store[k] = String(v); }},
          removeItem: (k) => {{ delete store[k]; }}
        }};
        global.document = {{
          visibilityState: "visible",
          getElementById: (id) => ids[id] || null,
          createElement: (tag) => makeEl(tag),
          addEventListener: () => {{}}
        }};
        global.window = {{ confirm: () => true, scrollTo: () => {{}} }};
        global.URL.createObjectURL = () => "blob:mock";
        global.Blob = function(parts) {{ this.parts = parts; }};

        const sheetMd = "---\\nid: les07_3\\ntitle: Les 7\\nround: 1\\nstatus: open\\n---\\n1. Vraag\\n[[input:q1]]\\n[[draft:q1]]\\nZij weten goed hoe zij met stress moeten omgaan\\n[[/draft]]\\n";
        let connected = true;
        let drivePatches = [];
        let refreshCalls = 0;
        let failNextDriveFetch = null;
        let reviewStatuses = [401, 200];
        let reviewCalls = 0;
        global.fetch = async (url) => {{
          if (String(url).endsWith("/review")) {{
            reviewCalls += 1;
            const st = reviewStatuses.length ? reviewStatuses.shift() : 200;
            if (st === 401) return {{ ok: false, status: 401, json: async () => ({{ ok: false, error: "Invalid token" }}) }};
            return {{ ok: true, status: 200, json: async () => ({{ ok: true, status: "done", passed: 1, remaining: 0 }}) }};
          }}
          return {{ ok: true, status: 200, json: async () => ({{ ok: true }}) }};
        }};
        let graderUrl = "";
        const app = {{
          getLang: () => "nl",
          isConnected: () => connected,
          getLangFolderId: async () => "lang-folder",
          findFolder: async () => "ws-folder",
          createFolder: async () => "ws-folder",
          getGraderUrl: () => graderUrl,
          getAccessToken: async () => "tok",
          refreshAccessToken: async () => {{
            refreshCalls += 1;
            connected = true;
            return "fresh-tok-" + refreshCalls;
          }},
          onDriveReady: () => {{}},
          driveFetch: async (url, opts) => {{
            if (failNextDriveFetch) {{
              const errMsg = failNextDriveFetch;
              failNextDriveFetch = null;
              throw new Error(errMsg);
            }}
            connected = true;
            if (opts && opts.method === "PATCH") {{
              drivePatches.push({{ url: String(url), body: opts.body }});
              return {{ ok: true, json: async () => ({{ id: "file-7", modifiedTime: "2026-12-29T15:00:00Z" }}) }};
            }}
            return {{ ok: true, json: async () => ({{ files: [] }}), text: async () => "" }};
          }}
        }};

        (async () => {{
          const ui = P.initPracticeUI(app);
          ui.openWorksheet(sheetMd, {{ isDemo: false, fileId: "file-7", name: "les07_karakter_doordat_3.md", modifiedTime: "2026-12-29T14:00:00Z" }});

          // 1) Manual Save Progress must still call driveFetch (to refresh token) instead of silently staying local
          connected = false;
          await ids["practice-save-btn"].dispatch("click");
          await new Promise((r) => setTimeout(r, 20));
          if (drivePatches.length !== 1 || !drivePatches[0].url.includes("file-7")) {{
            throw new Error("Expected manual Save Progress to PATCH Drive even when token expired");
          }}
          if (downloadedFiles.length !== 0) {{
            throw new Error("Save Progress should never download");
          }}

          // 2) Expire token again and click Submit Round 1 -> must proactively refresh token and PATCH Drive, NEVER download!
          connected = false;
          const refreshesBefore2 = refreshCalls;
          await ids["practice-submit-btn"].dispatch("click");
          await new Promise((r) => setTimeout(r, 20));
          if (refreshCalls !== refreshesBefore2 + 1) {{
            throw new Error("Expected Submit Round 1 to proactively call refreshAccessToken when expired");
          }}
          if (drivePatches.length !== 2 || !drivePatches[1].body.includes("status: submitted")) {{
            throw new Error("Expected Submit Round 1 to PATCH Drive with status: submitted even when token expired");
          }}
          if (downloadedFiles.length !== 0) {{
            throw new Error("Submit Round 1 must NOT silently download when token expired, downloaded: " + downloadedFiles.join(","));
          }}

          // 3) Token appears connected locally, but Drive PATCH fails with 401 -> must refresh token & retry PATCH + retry 401 on /review
          ui.openWorksheet(sheetMd, {{ isDemo: false, fileId: "file-7", name: "les07_karakter_doordat_3.md", modifiedTime: "2026-12-29T14:00:00Z" }});
          connected = true;
          graderUrl = "https://grader.europe-west4.run.app";
          failNextDriveFetch = "Drive API 401: Invalid Credentials";
          const refreshesBefore3 = refreshCalls;
          const patchesBefore3 = drivePatches.length;
          await ids["practice-submit-btn"].dispatch("click");
          await new Promise((r) => setTimeout(r, 30));
          if (refreshCalls !== refreshesBefore3 + 2) {{
            throw new Error("Expected 2 token refreshes (1 for Drive 401 retry + 1 for /review 401 retry), got: " + (refreshCalls - refreshesBefore3));
          }}
          if (drivePatches.length !== patchesBefore3 + 1) {{
            throw new Error("Expected retried PATCH to succeed after token refresh");
          }}
          if (reviewCalls !== 2) {{
            throw new Error("Expected /review to retry once after 401, calls: " + reviewCalls);
          }}
          graderUrl = "";

          // 4) If popup is blocked / user cancels sign-in, Submit must show error & retry, NOT silently download or loop
          ui.openWorksheet(sheetMd, {{ isDemo: false, fileId: "file-7", name: "les07_karakter_doordat_3.md", modifiedTime: "2026-12-29T14:00:00Z" }});
          connected = true;
          failNextDriveFetch = "Pop-up blocked — tap 'Sign in to Drive' to reconnect.";
          const refreshesBefore4 = refreshCalls;
          await ids["practice-submit-btn"].dispatch("click");
          await new Promise((r) => setTimeout(r, 20));
          if (refreshCalls !== refreshesBefore4) {{
            throw new Error("Popup-blocked error should not trigger a second refresh loop");
          }}
          if (downloadedFiles.length !== 0) {{
            throw new Error("Failed Submit must not silently download");
          }}
          if (ids["practice-submit-err"].classList.contains("hidden") || !ids["practice-submit-err"].textContent.includes("Submit failed")) {{
            throw new Error("Expected visible Submit failed error, got: " + ids["practice-submit-err"].textContent);
          }}

          // 5) Explicit Download Submission button still downloads
          await ids["practice-download-btn"].dispatch("click");
          await new Promise((r) => setTimeout(r, 20));
          if (downloadedFiles.length !== 1 || downloadedFiles[0] !== "les07_karakter_doordat_3.md") {{
            throw new Error("Expected explicit Download button to download .md");
          }}

          // 6) Demo worksheet still downloads on Submit
          ui.openWorksheet(sheetMd, {{ isDemo: true, name: "sample_worksheet.md" }});
          await ids["practice-submit-btn"].dispatch("click");
          await new Promise((r) => setTimeout(r, 20));
          if (downloadedFiles.length !== 2 || downloadedFiles[1] !== "sample_worksheet.md") {{
            throw new Error("Expected demo worksheet submit to download .md");
          }}

          console.log("EXPIRED TOKEN SUBMIT OK");
        }})().catch((e) => {{ console.error(e); process.exit(1); }});
        """
        res = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("EXPIRED TOKEN SUBMIT OK", res.stdout)

    def test_practice_worksheet_grouping_and_titles_in_node(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not available")
        practice_js = DOCS_DUET_DIR / "practice.js"
        harness = f"""
        const P = require({json.dumps(str(practice_js))});
        const entries = [
          {{ file: {{ name: "les05_1.md", modifiedTime: "2026-12-22T15:00:00Z" }}, meta: {{ lesson: "les05", title: "Les 5 — Oefenblad 1: Als ... dan ...", status: "done" }} }},
          {{ file: {{ name: "les06_1.md", modifiedTime: "2026-12-25T15:00:00Z" }}, meta: {{ lesson: "les06", title: "Les 6 — Oefenblad 1: Ook al", status: "done" }} }},
          {{ file: {{ name: "checkpoint_2.md", modifiedTime: "2026-12-22T20:00:00Z" }}, meta: {{ lesson: "checkpoint2", type: "checkpoint", title: "Zonder Hulp Checkpoint 2", status: "done" }} }},
          {{ file: {{ name: "les07_1.md", modifiedTime: "2026-12-29T14:00:00Z" }}, meta: {{ lesson: "les07", theme: "Karakter & Doordat / Daardoor", title: "Les 7 — Oefenblad 1: Doordat vs. Daardoor", status: "done" }} }},
          {{ file: {{ name: "les07_5.md", modifiedTime: "2026-12-29T13:00:00Z" }}, meta: {{ lesson: "les07", theme: "Karakter & Doordat / Daardoor", title: "Les 7 — Oefenblad 5: Mix", status: "open" }} }},
          {{ file: {{ name: "les07_3.md", modifiedTime: "2026-12-29T15:00:00Z" }}, meta: {{ lesson: "les07", theme: "Karakter & Doordat / Daardoor", title: "Les 7 — Oefenblad 3: Contrastparen", status: "feedback" }} }},
          {{ file: {{ name: "top50_2.md", modifiedTime: "2026-12-29T12:00:00Z" }}, meta: {{ lesson: "top50", theme: "Top 50 Onregelmatige Werkwoorden", type: "drill", title: "Top 50 Onregelmatige Werkwoorden — Deel 2", status: "open" }} }},
          {{ file: {{ name: "top50_1.md", modifiedTime: "2026-12-29T11:00:00Z" }}, meta: {{ lesson: "top50", theme: "Top 50 Onregelmatige Werkwoorden", type: "drill", title: "Top 50 Onregelmatige Werkwoorden — Deel 1", status: "open" }} }}
        ];

        const groups = P.groupWorksheets(entries);
        const labels = groups.map((g) => g.label);
        if (labels[0] !== "Les 7 — Karakter & Doordat / Daardoor") throw new Error("Expected Les 7 with theme subtitle first, got: " + JSON.stringify(labels));
        if (labels[1] !== "Top 50 Onregelmatige Werkwoorden") throw new Error("Expected Top 50 theme second, got: " + JSON.stringify(labels));

        // Incomplete groups expanded by default, completed groups collapsed by default
        if (!groups[0].defaultOpen || !groups[1].defaultOpen) throw new Error("Expected incomplete groups to be open by default");
        const doneGroups = groups.slice(2);
        if (doneGroups.some((g) => g.defaultOpen)) throw new Error("Expected all completed groups to be collapsed by default");
        if (doneGroups[0].label !== "Les 6") throw new Error("Expected Les 6 before Les 5 in completed groups, got: " + JSON.stringify(doneGroups.map((g) => g.label)));

        // Within Les 7: feedback -> open -> done
        const les7Statuses = groups[0].entries.map((e) => e.meta.status);
        if (JSON.stringify(les7Statuses) !== JSON.stringify(["feedback", "open", "done"])) {{
          throw new Error("Unexpected Les 7 card order: " + JSON.stringify(les7Statuses));
        }}

        // Within Top 50: natural numeric order Deel 1 before Deel 2
        const top50Titles = groups[1].entries.map((e) => P.stripGroupPrefixFromTitle(e.meta.title, groups[1].label));
        if (JSON.stringify(top50Titles) !== JSON.stringify(["Deel 1", "Deel 2"])) {{
          throw new Error("Unexpected Top 50 stripped titles: " + JSON.stringify(top50Titles));
        }}

        // Stripping lesson prefix uses stripPrefix ("Les 7") even when group label includes theme subtitle
        const stripped = P.stripGroupPrefixFromTitle("Les 7 — Oefenblad 1: Doordat vs. Daardoor", groups[0].stripPrefix);
        if (stripped !== "Oefenblad 1: Doordat vs. Daardoor") {{
          throw new Error("Unexpected stripped title: " + stripped);
        }}

        // serializeWorksheetMarkdown preserves theme frontmatter
        const parsedThemeDoc = P.parseWorksheetMarkdown("---\\nid: les07_1\\ntitle: Les 7 — Test\\nlesson: les07\\ntheme: Karakter & Doordat / Daardoor\\nround: 1\\nstatus: open\\n---\\n1. Vraag\\n[[input:q1]]\\n");
        const serializedTheme = P.serializeWorksheetMarkdown(parsedThemeDoc, {{ q1: "antwoord" }}, {{}}, "submit", "2026-12-29T16:00:00Z");
        if (!serializedTheme.includes("theme: Karakter & Doordat / Daardoor")) {{
          throw new Error("serializeWorksheetMarkdown dropped theme frontmatter!");
        }}

        // Multi-language lesson prefix support (Italian)
        const itGroup = P.deriveWorksheetGroup({{ meta: {{ lesson: "lezione03", title: "Lezione 3 — Passato Prossimo" }} }});
        if (itGroup.label !== "Lezione 3" || itGroup.lessonNum !== 3) {{
          throw new Error("Unexpected Italian lesson group: " + JSON.stringify(itGroup));
        }}

        console.log("WORKSHEET GROUPING OK");
        """
        res = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("WORKSHEET GROUPING OK", res.stdout)

    def test_silent_wav_header_and_b64_decoder_in_node(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not available")
        html = (DOCS_DUET_DIR / "index.html").read_text(encoding="utf-8")
        inline_js = re.findall(r"<script>(.*?)</script>", html, re.S)[0]
        # Extract createSilentWavUrl & b64ToArrayBuffer and test them directly in Node
        fn_wav = re.search(r"function createSilentWavUrl\(\) \{.*?\n    \}", inline_js, re.S).group(0)
        fn_b64 = re.search(r"function b64ToArrayBuffer\(b64\) \{.*?\n    \}", inline_js, re.S).group(0)
        harness = f"""
        let capturedBlob = null;
        const URL = {{ createObjectURL: (b) => {{ capturedBlob = b; return "blob:test"; }} }};
        {fn_wav}
        {fn_b64}
        const url = createSilentWavUrl();
        if (url !== "blob:test" || !capturedBlob) throw new Error("No blob created");
        capturedBlob.arrayBuffer().then(ab => {{
          const bytes = new Uint8Array(ab);
          const hdr = String.fromCharCode(...bytes.slice(0, 4));
          const wave = String.fromCharCode(...bytes.slice(8, 12));
          if (hdr !== "RIFF" || wave !== "WAVE") throw new Error("Bad WAV header: " + hdr + "/" + wave);
          if (bytes.length !== 44 + 8000 * 2) throw new Error("Unexpected WAV byte size: " + bytes.length);
          const dec = new Uint8Array(b64ToArrayBuffer(Buffer.from("hallo").toString("base64")));
          if (Buffer.from(dec).toString() !== "hallo") throw new Error("b64ToArrayBuffer failed");
          console.log("WAV + B64 OK");
        }});
        """
        res = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("WAV + B64 OK", res.stdout)

    def test_project_index_page_and_tracker_screenshots(self) -> None:
        docs_dir = ROOT_DIR / "docs"
        index_html = (docs_dir / "index.html").read_text(encoding="utf-8")
        self.assertIn("Personalized Language Tutor", index_html)
        self.assertIn("Learnable Topic Tracker", index_html)
        self.assertIn("SETUP.md", index_html)
        self.assertIn("Google Drive", index_html)
        self.assertIn("./duet/?demo=1", index_html)
        self.assertTrue((ROOT_DIR / "SETUP.md").is_file(), "Missing root SETUP.md")
        sample_path = DOCS_DUET_DIR / "sample.duet.json"
        self.assertTrue(sample_path.is_file(), "Missing docs/duet/sample.duet.json")
        sample = json.loads(sample_path.read_text(encoding="utf-8"))
        self.assertEqual(len(sample["items"]), 3)
        for it in sample["items"]:
            self.assertGreater(len(base64.b64decode(it["en_audio_b64"])), 1000)
            self.assertGreater(len(base64.b64decode(it["target_audio_b64"])), 1000)
        imgs = re.findall(r'src="(\./assets/[^"]+\.png)"', index_html)
        self.assertGreaterEqual(len(imgs), 3, "Expected at least 3 tracker screenshots referenced in docs/index.html")
        for rel in imgs:
            asset = docs_dir / rel.lstrip("./")
            self.assertTrue(asset.is_file() and asset.stat().st_size > 10_000, f"Missing or empty screenshot: {asset}")

        scripts = re.findall(r"<script>(.*?)</script>", index_html, re.S)
        self.assertEqual(len(scripts), 1)
        if shutil.which("node"):
            with tempfile.TemporaryDirectory() as td:
                js_file = Path(td) / "index_inline.js"
                js_file.write_text(scripts[0], encoding="utf-8")
                r = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)


class TestCloudGrader(unittest.TestCase):
    def test_grader_markdown_rewrite_and_qmatrix_update(self) -> None:
        from cloud_grader import app as grader_app
        from cloud_grader import grader

        raw = (DOCS_DUET_DIR / "sample_worksheet.md").read_text(encoding="utf-8")
        parsed = grader.parse_worksheet_for_grading(raw)
        self.assertEqual(len(parsed["fields"]), 4)
        # Verify Round 1 attempt + feedback history is captured for Round 2 consistency
        q2_field = next(f for f in parsed["fields"] if f["id"] == "q2")
        self.assertTrue(any("Ronde 1:" in a for a in q2_field["previous_attempts"]))
        self.assertTrue(len(q2_field["previous_feedback"]) >= 1)
        sys_p, usr_p = grader.build_grading_prompt(parsed, lang="nl")
        self.assertIn("Nederlands", sys_p)
        self.assertIn("Sample Practice", usr_p)
        self.assertIn("previous_feedback", usr_p)

        # Round 1 -> Round 2 leaves missed items open for a 2nd attempt
        raw_r1 = raw.replace("round: 2", "round: 1", 1)
        fake_grade = {
            "summary_target_lang": "Goed gedaan!",
            "items": [
                {"field_id": "q2", "passed": True, "status_note": "✅ Goed!", "feedback": "", "kcs": ["KC_BIJZIN_WO"]},
                {"field_id": "q3", "passed": False, "status_note": "", "feedback": "Kijk nog eens naar inversie.", "kcs": ["KC_INV"]},
                {"field_id": "q4", "passed": True, "status_note": "✅ Sterk!", "feedback": "", "kcs": ["KC_BIJZIN_WO"]},
                {"field_id": "q5", "passed": False, "status_note": "", "feedback": "Leg kort uit waar het werkwoord staat.", "kcs": ["KC_BIJZIN_WO"]},
            ],
        }
        updated_r1, stats_r1 = grader.apply_grading_to_worksheet(raw_r1, fake_grade, now_iso="2026-12-13T23:59:00Z")
        self.assertEqual(stats_r1["status"], "feedback")
        self.assertEqual(stats_r1["round"], 2)
        self.assertEqual(stats_r1["passed"], 2)
        self.assertEqual(stats_r1["remaining"], 2)
        self.assertIn(":::answer-key", updated_r1)
        self.assertNotIn("[[input:q2", updated_r1)
        self.assertIn("[[check:q3]]", updated_r1)
        self.assertIn("> **Status:** ✅ Goed!", updated_r1)
        self.assertIn("> **Feedback (Ronde 1):** Kijk nog eens naar inversie.", updated_r1)

        # Round 1 with 60-min feedback delay -> graded_pending + feedback_release_at
        updated_r1_delayed, stats_r1_delayed = grader.apply_grading_to_worksheet(
            raw_r1, fake_grade, now_iso="2026-12-13T23:59:00Z", default_feedback_delay_minutes=60
        )
        self.assertEqual(stats_r1_delayed["status"], "graded_pending")
        self.assertEqual(stats_r1_delayed["feedback_release_at"], "2026-12-14T00:59:00Z")
        self.assertIn("status: graded_pending", updated_r1_delayed)
        self.assertIn("feedback_release_at: 2026-12-14T00:59:00Z", updated_r1_delayed)

        # Round 1 with explicit feedback_delay: 0 overrides default delay (immediate feedback)
        raw_r1_imm = raw_r1.replace("round: 1", "round: 1\nfeedback_delay: 0", 1)
        updated_r1_imm, stats_r1_imm = grader.apply_grading_to_worksheet(
            raw_r1_imm, fake_grade, now_iso="2026-12-13T23:59:00Z", default_feedback_delay_minutes=60
        )
        self.assertEqual(stats_r1_imm["status"], "feedback")
        self.assertEqual(stats_r1_imm["feedback_release_at"], "")
        self.assertIn("feedback_delay: 0", updated_r1_imm)

        # Round 2 reveals final corrections immediately (even with default delay) and opens Round 3 reinforcement box
        updated_r2, stats_r2 = grader.apply_grading_to_worksheet(
            raw, fake_grade, now_iso="2026-12-13T23:59:00Z", default_feedback_delay_minutes=60
        )
        self.assertEqual(stats_r2["status"], "feedback")
        self.assertEqual(stats_r2["feedback_release_at"], "")
        self.assertEqual(stats_r2["round"], 3)
        self.assertEqual(stats_r2["remaining"], 2)
        self.assertIn(":::answer-key", updated_r2)
        self.assertIn("[[check:q3]]", updated_r2)
        self.assertIn("[[textarea:q5", updated_r2)
        self.assertIn("> **Feedback (Ronde 2):** Kijk nog eens naar inversie.", updated_r2)

        # Round 3 prompt builds cleanly and Round 3 closes cleanly (status: done, no Round 4 box)
        parsed_r3 = grader.parse_worksheet_for_grading(updated_r2)
        sys_p3, usr_p3 = grader.build_grading_prompt(parsed_r3, lang="nl")
        self.assertIn("ROUND 3", sys_p3)
        self.assertIn("Round: 3", usr_p3)
        updated_r3, stats_r3 = grader.apply_grading_to_worksheet(updated_r2, fake_grade, now_iso="2026-12-14T00:05:00Z")
        self.assertEqual(stats_r3["status"], "done")
        self.assertEqual(stats_r3["remaining"], 0)
        self.assertNotIn("[[check:q3]]", updated_r3)
        self.assertNotIn("[[textarea:q5", updated_r3)

        # Vertex AI global vs regional endpoint URL
        self.assertEqual(
            grader_app._vertex_generate_url("my-proj", "global", "gemini-3.8-flash"),
            "https://aiplatform.googleapis.com/v1/projects/my-proj/locations/global/publishers/google/models/gemini-3.8-flash:generateContent",
        )
        self.assertEqual(
            grader_app._vertex_generate_url("my-proj", "europe-west4", "gemini-3.8-flash"),
            "https://europe-west4-aiplatform.googleapis.com/v1/projects/my-proj/locations/europe-west4/publishers/google/models/gemini-3.8-flash:generateContent",
        )

        # WSGI health & auth guard check
        status_holder: list[str] = []

        def start_resp(status: str, headers: list[tuple[str, str]]) -> None:
            status_holder.append(status)

        body = b"".join(grader_app.application({"REQUEST_METHOD": "GET", "PATH_INFO": "/health"}, start_resp))
        self.assertEqual(status_holder[-1], "200 OK")
        self.assertTrue(json.loads(body)["ok"])

        body401 = b"".join(grader_app.application({"REQUEST_METHOD": "POST", "PATH_INFO": "/review"}, start_resp))
        self.assertEqual(status_holder[-1], "401 Unauthorized")
        self.assertFalse(json.loads(body401)["ok"])

        # Verify OAuth client ID (aud/azp) hardening
        with mock.patch.object(grader_app, "ALLOWED_CLIENT_IDS", {"expected-client.apps.googleusercontent.com"}):
            with mock.patch.object(
                grader_app,
                "_http_json",
                return_value=(200, json.dumps({"aud": "expected-client.apps.googleusercontent.com"}).encode("utf-8")),
            ):
                grader_app._verify_token_audience("tok-ok")
            with mock.patch.object(
                grader_app,
                "_http_json",
                return_value=(200, json.dumps({"aud": "other-app.apps.googleusercontent.com"}).encode("utf-8")),
            ):
                with self.assertRaises(PermissionError):
                    grader_app._verify_token_audience("tok-bad")

        # Verify fail-closed ALLOWED_EMAILS
        with mock.patch.object(grader_app, "ALLOWED_EMAILS", set()):
            with self.assertRaises(PermissionError):
                grader_app._verify_drive_user("tok-any")

        # Verify CORS prefix bypass & no wildcard fallback
        with mock.patch.object(grader_app, "ALLOWED_ORIGINS", {"https://trusted.github.io"}):
            self.assertEqual(grader_app._cors_origin("https://trusted.github.io"), "https://trusted.github.io")
            self.assertEqual(grader_app._cors_origin("http://localhost:8000"), "http://localhost:8000")
            self.assertEqual(grader_app._cors_origin("http://localhost:8000.evil.com"), "")
            self.assertEqual(grader_app._cors_origin("https://evil.example"), "")
            hdrs_evil = dict(grader_app._cors_headers("https://evil.example"))
            self.assertNotIn("Access-Control-Allow-Origin", hdrs_evil)

        # Verify Drive query escaping & input validation
        self.assertEqual(grader_app._escape_drive_query(r"a\'b"), r"a\\\'b")
        with mock.patch.object(grader_app, "_verify_drive_user", return_value="u@example.com"):
            with self.assertRaises(ValueError):
                grader_app.handle_review({"fileId": "bad/id", "lang": "nl"}, "tok")
            with self.assertRaises(ValueError):
                grader_app.handle_review({"fileId": "1234567890abcdef", "lang": "nl' or true"}, "tok")

        # Verify 413 payload size limit and masked 500 errors
        body413 = b"".join(
            grader_app.application(
                {
                    "REQUEST_METHOD": "POST",
                    "PATH_INFO": "/review",
                    "HTTP_AUTHORIZATION": "Bearer tok",
                    "CONTENT_LENGTH": str(grader_app.MAX_REVIEW_BODY_BYTES + 1),
                },
                start_resp,
            )
        )
        self.assertEqual(status_holder[-1], "413 Payload Too Large")
        self.assertFalse(json.loads(body413)["ok"])

        import io
        with mock.patch.object(grader_app, "handle_review", side_effect=RuntimeError("secret internal details")):
            raw_req = b'{"fileId":"1234567890abcdef","lang":"nl"}'
            body500 = b"".join(
                grader_app.application(
                    {
                        "REQUEST_METHOD": "POST",
                        "PATH_INFO": "/review",
                        "HTTP_AUTHORIZATION": "Bearer tok",
                        "CONTENT_LENGTH": str(len(raw_req)),
                        "wsgi.input": io.BytesIO(raw_req),
                    },
                    start_resp,
                )
            )
            self.assertEqual(status_holder[-1], "500 Internal Server Error")
            self.assertNotIn("secret internal details", body500.decode("utf-8"))

        # Verify no real Cloud Run URL / project number leaked in docs/duet/index.html
        duet_html = (ROOT_DIR / "docs" / "duet" / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(duet_html, r"tutor-grader-\d{6,}\.[a-z0-9-]+\.run\.app")

        qm = ROOT_DIR / "road_to_B1" / "nl" / "qmatrix.xlsx"
        if qm.exists():
            with tempfile.TemporaryDirectory() as td:
                tmp_xlsx = Path(td) / "qmatrix.xlsx"
                shutil.copy2(qm, tmp_xlsx)
                tj, updated = grader.update_qmatrix_workbook(tmp_xlsx, parsed, fake_grade)
                self.assertTrue(updated)
                self.assertTrue(tj.is_file())
                tj_data = json.loads(tj.read_text(encoding="utf-8"))
                self.assertIn("active", tj_data.get("sheets", {}))


class TestLiveWorkspaceDataIntegrity(unittest.TestCase):
    def test_all_anki_csvs_validate(self) -> None:
        anki_dir = ROOT_DIR / "road_to_B1" / "nl" / "anki"
        if not anki_dir.is_dir():
            self.skipTest("road_to_B1/nl/anki not present")
        csvs = sorted(anki_dir.glob("*.csv"))
        ok, errors = anki_sync.validate_csv_files(csvs)
        self.assertTrue(ok, f"Anki CSV errors: {errors}")

    def test_qmatrix_xlsx_readable_and_well_formed(self) -> None:
        qm = ROOT_DIR / "road_to_B1" / "nl" / "qmatrix.xlsx"
        if not qm.exists():
            self.skipTest("road_to_B1/nl/qmatrix.xlsx not present")
        wb = sheet_tools.read_xlsx(qm)
        names = [s["name"] for s in wb["sheets"]]
        self.assertEqual(
            names,
            [
                "Tier 1 - Active KCs",
                "KC Trend (Matrix)",
                "KC History (By Date)",
                "Tier 2 - B1 Roadmap",
                "Audit History",
            ],
        )
        t1 = wb["sheets"][0]
        self.assertIn("Spoken (1st-Pass)", t1["headers"])
        self.assertGreaterEqual(len(t1["rows"]), 18)  # 16 KCs + 2 TOTAL rows
        tj = ROOT_DIR / "road_to_B1" / "nl" / "tracker.json"
        if tj.exists():
            td = json.loads(tj.read_text(encoding="utf-8"))
            self.assertIn("active", td.get("sheets", {}))
            self.assertIn("audit", td.get("sheets", {}))
            self.assertIn("roadmap", td.get("sheets", {}))

    def test_index_docx_no_stray_asterisks(self) -> None:
        idx = ROOT_DIR / "road_to_B1" / "nl" / "index.docx"
        if not idx.exists():
            self.skipTest("road_to_B1/nl/index.docx not present")
        txt = docx_tools.read_docx(idx)
        self.assertNotIn("*", txt)

    def test_duet_bundles_integrity(self) -> None:
        drills_dir = ROOT_DIR / "road_to_B1" / "nl" / "audio" / "drills"
        if not drills_dir.is_dir():
            self.skipTest("road_to_B1/nl/audio/drills not present")
        bundles = sorted(drills_dir.glob("*.duet.json"))
        self.assertGreater(len(bundles), 0)
        for path in bundles:
            b = json.loads(path.read_text(encoding="utf-8"))
            items = b.get("items", [])
            self.assertGreater(len(items), 0, f"Empty items in {path.name}")
            for idx, item in enumerate(items, start=1):
                self.assertEqual(item["id"], idx, f"Out-of-order id in {path.name}")
                self.assertTrue(item["en"].strip())
                self.assertTrue((item.get("target") or item.get("nl") or "").strip())
                self.assertGreater(len(base64.b64decode(item["en_audio_b64"])), 1000)
                t_b64 = item.get("target_audio_b64") or item.get("nl_audio_b64")
                self.assertGreater(len(base64.b64decode(t_b64)), 1000)


    def test_webm_opus_to_ogg_remuxer_and_cli(self) -> None:
        # Build a minimal valid WebM (EBML + Segment + Tracks[A_OPUS] + Cluster[3 SimpleBlocks])
        def vint_size(n: int) -> bytes:
            assert n < 0x7F
            return bytes([0x80 | n])

        def elem(eid: bytes, body: bytes) -> bytes:
            return eid + vint_size(len(body)) + body

        opus_head = b"OpusHead" + struct.pack("<BBHIhB", 1, 2, 312, 48000, 0, 0)
        track_entry = elem(b"\xae", elem(b"\xd7", b"\x01") + elem(b"\x86", b"A_OPUS") + elem(b"\x63\xa2", opus_head))
        tracks = elem(b"\x16\x54\xae\x6b", track_entry)
        # 20ms CELT/SILK Opus packet: TOC byte 0xF8 (cfg=31 -> 960 samples @ 48kHz, c=0 -> 1 frame)
        pkt = bytes([0xF8, 0x11, 0x22, 0x33])
        blocks = b"".join(
            elem(b"\xa3", b"\x81" + struct.pack(">hB", i * 20, 0x80) + pkt)
            for i in range(5)
        )
        cluster = b"\x1f\x43\xb6\x75\x01\xff\xff\xff\xff\xff\xff\xff" + elem(b"\xe7", b"\x00") + blocks
        ebml = elem(b"\x1a\x45\xdf\xa3", elem(b"\x42\x82", b"webm"))
        segment = b"\x18\x53\x80\x67\x01\xff\xff\xff\xff\xff\xff\xff" + tracks + cluster

        with tempfile.TemporaryDirectory() as td:
            webm_path = Path(td) / "Duet_99_2026-12-26_1200.webm"
            webm_path.write_bytes(ebml + segment)
            info = duet_drill.webm_opus_to_ogg(webm_path)
            ogg_path = Path(info["output"])
            self.assertTrue(ogg_path.is_file())
            self.assertEqual(info["packets"], 5)
            # 5 * 960 = 4800 samples - 312 pre-skip = 4488 / 48000 = 0.0935s -> 94 ms
            self.assertEqual(info["duration_ms"], 94)
            self.assertEqual(duet_drill._ogg_duration_ms(ogg_path), 94)
            raw_ogg = ogg_path.read_bytes()
            self.assertTrue(raw_ogg.startswith(b"OggS"))
            self.assertIn(b"OpusHead", raw_ogg)
            self.assertIn(b"OpusTags", raw_ogg)

            # CLI prepare-audio should report [cached] on second run and [converted] on --force
            r1 = subprocess.run(
                [sys.executable, str(ROOT_DIR / "scripts" / "duet_drill.py"), "prepare-audio", str(webm_path)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r1.returncode, 0, r1.stderr)
            self.assertIn("[cached]", r1.stdout)
            r2 = subprocess.run(
                [sys.executable, str(ROOT_DIR / "scripts" / "duet_drill.py"), "prepare-audio", "--force", str(webm_path)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertIn("[converted]", r2.stdout)

    def test_pwa_inbox_history_dedupes_webm_and_ogg_pairs(self) -> None:
        if not shutil.which("node"):
            self.skipTest("node not available")
        html = (DOCS_DUET_DIR / "index.html").read_text(encoding="utf-8")
        inline_js = re.findall(r"<script>(.*?)</script>", html, re.S)[0]
        fn_hist = re.search(r"function parseInboxHistory\(inboxFiles\) \{.*?\n    \}", inline_js, re.S).group(0)
        fn_mime = re.search(r"function pickMimeType\(\) \{.*?\n    \}", inline_js, re.S).group(0)
        harness = f"""
        {fn_hist}
        {fn_mime}
        const hist = parseInboxHistory([
          {{ name: "Duet_8_2026-12-24_1447.webm", modifiedTime: "2026-12-24T14:47:00Z" }},
          {{ name: "Duet_8_2026-12-24_1447.ogg", modifiedTime: "2026-12-26T19:00:00Z" }},
          {{ name: "Duet_9_2026-12-24_1452.m4a", modifiedTime: "2026-12-24T14:52:00Z" }}
        ]);
        if (!hist.duet_8 || hist.duet_8.count !== 1) throw new Error("Expected duet_8 count=1, got " + JSON.stringify(hist.duet_8));
        if (!hist.duet_9 || hist.duet_9.count !== 1) throw new Error("Expected duet_9 count=1, got " + JSON.stringify(hist.duet_9));
        globalThis.MediaRecorder = {{ isTypeSupported: (t) => t === "audio/mp4" || t === "audio/webm;codecs=opus" }};
        const chosen = pickMimeType();
        if (chosen !== "audio/mp4") throw new Error("Expected audio/mp4 preferred over webm, got " + chosen);
        console.log("INBOX DEDUP + MIME OK");
        """
        res = subprocess.run(["node", "-e", harness], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("INBOX DEDUP + MIME OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
