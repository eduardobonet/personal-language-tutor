#!/usr/bin/env python3
"""Generate hands-free multi-language Duet audio drills (Personalized Language Tutor).

4-beat loop per item:
  1. English prompt (neural EN voice)
  2. Pause -> learner's 1st spoken target-language attempt
  3. Native target-language model (neural voice, repeated 2x by default)
  4. Pause -> learner's shadow repeat

Outputs a self-contained `.duet.json` bundle (embedded base64 audio clips +
topic metadata) for the mobile Chrome Duet Recorder (`docs/duet/index.html`),
saved by default under `road_to_B1/<lang>/audio/drills/` so recordings auto-upload
to `road_to_B1/<lang>/audio/inbox/` for Spoken Learnable Topic Tracker scoring.

Optionally also renders a standalone listen-only `.m4a` using macOS `afconvert`
(zero ffmpeg dependency).
"""

from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import http.server
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LANG = "nl"
DRILLS_DIR = ROOT_DIR / "road_to_B1" / DEFAULT_LANG / "audio" / "drills"
WEB_DIR = ROOT_DIR / "docs" / "duet"

LANG_PROFILES: dict[str, dict[str, str]] = {
    "nl": {
        "label": "Dutch",
        "code": "NL",
        "voice": "nl-NL-FennaNeural",
        "macos_voice": "Xander",
        "rate": "-25%",
        "cue_prefix": "Gebruik",
    },
    "it": {
        "label": "Italian",
        "code": "IT",
        "voice": "it-IT-ElsaNeural",
        "macos_voice": "Alice",
        "rate": "-20%",
        "cue_prefix": "Usa",
    },
    "es": {
        "label": "Spanish",
        "code": "ES",
        "voice": "es-ES-ElviraNeural",
        "macos_voice": "Monica",
        "rate": "-20%",
        "cue_prefix": "Usa",
    },
    "fr": {
        "label": "French",
        "code": "FR",
        "voice": "fr-FR-DeniseNeural",
        "macos_voice": "Thomas",
        "rate": "-20%",
        "cue_prefix": "Utilise",
    },
    "de": {
        "label": "German",
        "code": "DE",
        "voice": "de-DE-KatjaNeural",
        "macos_voice": "Anna",
        "rate": "-20%",
        "cue_prefix": "Benutze",
    },
}

DEFAULT_EN_VOICE = "en-US-AndrewNeural"
DEFAULT_NL_VOICE = LANG_PROFILES["nl"]["voice"]
DEFAULT_NL_RATE = LANG_PROFILES["nl"]["rate"]
DEFAULT_NL_REPEATS = 2
DEFAULT_NL_REPEAT_GAP_S = 0.9
DEFAULT_BASE_ATTEMPT_S = 15.0
DEFAULT_BASE_SHADOW_S = 5.5


def get_lang_profile(lang: str) -> dict[str, str]:
    key = (lang or DEFAULT_LANG).strip().lower()
    if key in LANG_PROFILES:
        return LANG_PROFILES[key]
    return {
        "label": key.upper(),
        "code": key.upper(),
        "voice": DEFAULT_NL_VOICE,
        "macos_voice": "Samantha",
        "rate": "-20%",
        "cue_prefix": "Use",
    }


def drills_dir_for_lang(lang: str) -> Path:
    key = (lang or DEFAULT_LANG).strip().lower()
    return ROOT_DIR / "road_to_B1" / key / "audio" / "drills"


def inbox_dir_for_lang(lang: str) -> Path:
    key = (lang or DEFAULT_LANG).strip().lower()
    return ROOT_DIR / "road_to_B1" / key / "audio" / "inbox"


def find_edge_tts_bin() -> str | None:
    venv_bin = ROOT_DIR / ".venv" / "bin" / "edge-tts"
    if venv_bin.exists():
        return str(venv_bin)
    return shutil.which("edge-tts")


def synth_clip(
    text: str,
    voice_id: str,
    rate: str,
    macos_voice: str,
    macos_wpm: int,
    tmp_dir: Path,
    stem: str,
    require_neural: bool = False,
) -> tuple[bytes, str]:
    """Synthesize a single clip -> (audio_bytes, mime_type)."""
    edge_bin = find_edge_tts_bin()
    if edge_bin:
        mp3_path = tmp_dir / f"{stem}.mp3"
        last_err = ""
        for attempt in range(4):
            res = subprocess.run(
                [
                    edge_bin,
                    "--voice",
                    voice_id,
                    f"--rate={rate}",
                    f"--text={text}",
                    "--write-media",
                    str(mp3_path),
                ],
                capture_output=True,
                text=True,
            )
            if res.returncode == 0 and mp3_path.exists() and mp3_path.stat().st_size > 0:
                return mp3_path.read_bytes(), "audio/mpeg"
            if res.stderr:
                last_err = res.stderr.strip().splitlines()[-1]
            if "ClientConnector" in last_err or "nodename" in last_err:
                break
            import time as _time
            _time.sleep(0.7 * (attempt + 1))
        if require_neural:
            raise RuntimeError(f"edge-tts failed for {stem}: {last_err}")
        if last_err:
            print(f"[warn] edge-tts failed for {stem} ({last_err}); using macOS say.", file=sys.stderr)
    elif require_neural:
        raise RuntimeError("edge-tts binary not found.")

    # Offline macOS fallback -> m4a (AAC)
    aiff_path = tmp_dir / f"{stem}.aiff"
    m4a_path = tmp_dir / f"{stem}.m4a"
    subprocess.run(
        ["say", "-v", macos_voice, "-r", str(macos_wpm), "-o", str(aiff_path), "--", text],
        check=True,
    )
    subprocess.run(
        ["afconvert", "-f", "m4af", "-d", "aac", str(aiff_path), str(m4a_path)],
        check=True,
    )
    return m4a_path.read_bytes(), "audio/mp4"


def estimate_pause_seconds(target_text: str, base_attempt_s: float, base_shadow_s: float) -> tuple[float, float]:
    """Scale pauses generously by target sentence word count so learners never feel rushed."""
    words = len(target_text.split())
    attempt_s = round(max(base_attempt_s, 10.0 + 0.85 * words), 1)
    shadow_s = round(max(base_shadow_s, 3.0 + 0.55 * words), 1)
    return attempt_s, shadow_s


def decode_to_pcm_wav(audio_bytes: bytes, mime: str, tmp_dir: Path, stem: str) -> Path:
    """Convert mp3/m4a clip to 24kHz mono 16-bit PCM WAV using macOS afconvert."""
    ext = ".mp3" if mime == "audio/mpeg" else ".m4a"
    src = tmp_dir / f"{stem}_src{ext}"
    wav = tmp_dir / f"{stem}.wav"
    src.write_bytes(audio_bytes)
    subprocess.run(
        ["afconvert", "-f", "WAVE", "-d", "LEI16@24000", "-c", "1", str(src), str(wav)],
        check=True,
    )
    return wav


def make_tone_pcm(freq_hz: float, duration_s: float, sample_rate: int = 24000, amp: float = 0.18) -> bytes:
    n = int(sample_rate * duration_s)
    frames = bytearray()
    for i in range(n):
        env = min(1.0, i / 200.0, (n - 1 - i) / 400.0)
        val = int(32767 * amp * env * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
        frames.extend(struct.pack("<h", max(-32768, min(32767, val))))
    return bytes(frames)


def make_silence_pcm(duration_s: float, sample_rate: int = 24000) -> bytes:
    return b"\x00\x00" * int(sample_rate * duration_s)


def build_listen_only_m4a(bundle: dict[str, Any], out_m4a: Path, tmp_dir: Path) -> None:
    """Stitch a standalone listen-only .m4a (EN -> ding -> silence -> Target -> ding -> silence)."""
    if not shutil.which("afconvert"):
        print("[warn] afconvert not available; skipping standalone .m4a generation.", file=sys.stderr)
        return

    sample_rate = 24000
    stitched_wav = tmp_dir / "stitched.wav"
    ding_try = make_tone_pcm(660.0, 0.14, sample_rate)
    ding_shadow = make_tone_pcm(520.0, 0.11, sample_rate)

    target_repeats = max(1, int(bundle.get("target_repeats", bundle.get("nl_repeats", DEFAULT_NL_REPEATS))))
    target_gap_s = float(bundle.get("target_repeat_gap_s", bundle.get("nl_repeat_gap_s", DEFAULT_NL_REPEAT_GAP_S)))

    with wave.open(str(stitched_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(make_silence_pcm(0.5, sample_rate))

        for item in bundle["items"]:
            en_bytes = base64.b64decode(item["en_audio_b64"])
            t_b64 = item.get("target_audio_b64") or item["nl_audio_b64"]
            t_mime = item.get("target_mime") or item["nl_mime"]
            t_bytes = base64.b64decode(t_b64)
            en_wav = decode_to_pcm_wav(en_bytes, item["en_mime"], tmp_dir, f"i{item['id']}_en")
            t_wav = decode_to_pcm_wav(t_bytes, t_mime, tmp_dir, f"i{item['id']}_target")

            with wave.open(str(en_wav), "rb") as rf:
                wf.writeframes(rf.readframes(rf.getnframes()))
            if item.get("cue_audio_b64"):
                cue_bytes = base64.b64decode(item["cue_audio_b64"])
                cue_wav = decode_to_pcm_wav(cue_bytes, item.get("cue_mime", "audio/mpeg"), tmp_dir, f"i{item['id']}_cue")
                wf.writeframes(make_silence_pcm(0.25, sample_rate))
                with wave.open(str(cue_wav), "rb") as rf:
                    wf.writeframes(rf.readframes(rf.getnframes()))
            wf.writeframes(make_silence_pcm(0.35, sample_rate))
            wf.writeframes(ding_try)
            wf.writeframes(make_silence_pcm(item["attempt_s"], sample_rate))

            with wave.open(str(t_wav), "rb") as rf:
                t_pcm = rf.readframes(rf.getnframes())
            for rep in range(target_repeats):
                wf.writeframes(t_pcm)
                if rep < target_repeats - 1:
                    wf.writeframes(make_silence_pcm(target_gap_s, sample_rate))

            wf.writeframes(make_silence_pcm(0.25, sample_rate))
            wf.writeframes(ding_shadow)
            wf.writeframes(make_silence_pcm(item["shadow_s"], sample_rate))
            wf.writeframes(make_silence_pcm(0.6, sample_rate))

    out_m4a.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["afconvert", "-f", "m4af", "-d", "aac", "-b", "64000", str(stitched_wav), str(out_m4a)],
        check=True,
    )


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec)
    if not spec_path.exists():
        print(f"Error: spec file not found: {spec_path}", file=sys.stderr)
        return 1

    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    items_in: list[dict[str, Any]] = spec.get("items", [])
    if not items_in:
        print("Error: spec contains no items.", file=sys.stderr)
        return 1

    lang = (getattr(args, "lang", None) or spec.get("lang") or DEFAULT_LANG).strip().lower()
    profile = get_lang_profile(lang)

    title = spec.get("title", spec_path.stem)
    drill_id = spec.get("id") or f"duet_{dt.date.today().isoformat()}_{spec_path.stem}"
    en_voice = args.en_voice or spec.get("en_voice", DEFAULT_EN_VOICE)
    target_voice = (
        getattr(args, "target_voice", None)
        or getattr(args, "nl_voice", None)
        or spec.get("target_voice")
        or spec.get("nl_voice")
        or profile["voice"]
    )
    target_rate = (
        getattr(args, "target_rate", None)
        or getattr(args, "nl_rate", None)
        or spec.get("target_rate")
        or spec.get("nl_rate")
        or profile["rate"]
    )
    cli_repeats = getattr(args, "target_repeats", None)
    if cli_repeats is None:
        cli_repeats = getattr(args, "nl_repeats", None)
    target_repeats = int(
        cli_repeats
        if cli_repeats is not None
        else spec.get("target_repeats", spec.get("nl_repeats", DEFAULT_NL_REPEATS))
    )
    base_attempt_s = float(args.attempt_s if args.attempt_s is not None else spec.get("base_attempt_s", DEFAULT_BASE_ATTEMPT_S))
    base_shadow_s = float(args.shadow_s if args.shadow_s is not None else spec.get("base_shadow_s", DEFAULT_BASE_SHADOW_S))

    out_json = Path(args.out) if args.out else (drills_dir_for_lang(lang) / f"{drill_id}.duet.json")
    out_json.parent.mkdir(parents=True, exist_ok=True)

    items_out: list[dict[str, Any]] = [{} for _ in items_in]
    workers = max(1, int(args.workers))
    with tempfile.TemporaryDirectory() as td:
        tmp_dir = Path(td)

        def _build_one(idx: int, item: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            en_text = str(item["en"]).strip()
            target_text = str(item.get("target") or item.get("nl") or item.get(lang) or "").strip()
            if not target_text:
                raise ValueError(f"Item {idx} missing target-language text ('target' or '{lang}').")
            kcs = list(item.get("kcs", []))
            note = str(item.get("note", "")).strip()
            tip = str(item.get("tip", "")).strip()
            cue = str(item.get("cue", "")).strip()
            attempt_s, shadow_s = estimate_pause_seconds(target_text, base_attempt_s, base_shadow_s)
            if "attempt_s" in item:
                attempt_s = float(item["attempt_s"])
            if "shadow_s" in item:
                shadow_s = float(item["shadow_s"])

            en_bytes, en_mime = synth_clip(
                en_text, en_voice, "-5%", "Samantha", 160, tmp_dir, f"item{idx}_en",
                require_neural=args.require_neural,
            )
            t_bytes, t_mime = synth_clip(
                target_text, target_voice, target_rate, profile["macos_voice"], 125, tmp_dir, f"item{idx}_{lang}",
                require_neural=args.require_neural,
            )
            cue_b64 = ""
            cue_mime = ""
            if cue:
                cue_spoken = cue if ":" in cue else f"{profile['cue_prefix']}: {cue}."
                c_bytes, cue_mime = synth_clip(
                    cue_spoken, target_voice, "-12%", profile["macos_voice"], 140, tmp_dir, f"item{idx}_cue",
                    require_neural=args.require_neural,
                )
                cue_b64 = base64.b64encode(c_bytes).decode("ascii")
            print(f"  [{idx:02d}/{len(items_in):02d}] Done: {target_text[:58]}", flush=True)
            rec: dict[str, Any] = {
                "id": idx,
                "en": en_text,
                "target": target_text,
                "kcs": kcs,
                "note": note,
                "attempt_s": attempt_s,
                "shadow_s": shadow_s,
                "en_mime": en_mime,
                "target_mime": t_mime,
                "en_audio_b64": base64.b64encode(en_bytes).decode("ascii"),
                "target_audio_b64": base64.b64encode(t_bytes).decode("ascii"),
            }
            if tip:
                rec["tip"] = tip
            if cue:
                rec["cue"] = cue
                rec["cue_mime"] = cue_mime
                rec["cue_audio_b64"] = cue_b64
            if lang == "nl":
                rec["nl"] = target_text
            return idx - 1, rec

        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = [ex.submit(_build_one, idx, it) for idx, it in enumerate(items_in, start=1)]
            for fut in futures:
                pos, rec = fut.result()
                items_out[pos] = rec

        bundle: dict[str, Any] = {
            "version": 2,
            "lang": lang,
            "lang_label": profile["label"],
            "lang_code": profile["code"],
            "id": drill_id,
            "title": title,
            "created_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "focus_kcs": spec.get("focus_kcs", []),
            "en_voice": en_voice,
            "target_voice": target_voice,
            "target_rate": target_rate,
            "target_repeats": target_repeats,
            "target_repeat_gap_s": DEFAULT_NL_REPEAT_GAP_S,
            "items": items_out,
        }
        if lang == "nl":
            bundle["nl_voice"] = target_voice
            bundle["nl_rate"] = target_rate
            bundle["nl_repeats"] = target_repeats
            bundle["nl_repeat_gap_s"] = DEFAULT_NL_REPEAT_GAP_S

        out_json.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        rel_json = out_json.resolve().relative_to(ROOT_DIR) if out_json.resolve().is_relative_to(ROOT_DIR) else out_json
        print(f"Wrote Duet bundle: {rel_json} ({out_json.stat().st_size // 1024} KB, {len(items_out)} items, lang={lang})")
        if not args.out:
            build_catalog(out_json.parent)

        if not args.no_m4a:
            out_m4a = out_json.with_name(out_json.name.replace(".duet.json", "_listen_only.m4a"))
            if out_m4a == out_json:
                out_m4a = out_json.with_suffix(".m4a")
            build_listen_only_m4a(bundle, out_m4a, tmp_dir)
            if out_m4a.exists():
                rel_m4a = out_m4a.resolve().relative_to(ROOT_DIR) if out_m4a.resolve().is_relative_to(ROOT_DIR) else out_m4a
                print(f"Wrote listen-only audio: {rel_m4a} ({out_m4a.stat().st_size // 1024} KB)")

    return 0


def _natural_sort_key(name: str) -> list[Any]:
    parts = re.split(r"(\d+)", name.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def build_catalog(drills_dir: Path) -> Path:
    """Scan a language's drills/ directory and write a lightweight catalog.json index."""
    entries: list[dict[str, Any]] = []
    for path in sorted(drills_dir.glob("*.duet.json"), key=lambda p: _natural_sort_key(p.name)):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        items = data.get("items", [])
        if not items:
            continue
        words = [len(str(it.get("target") or it.get("nl") or "").split()) for it in items]
        cues: list[str] = []
        for it in items:
            c = str(it.get("cue") or "").strip()
            if c and c not in cues:
                cues.append(c)
        kc_counts: dict[str, int] = {}
        for it in items:
            for k in it.get("kcs", []):
                norm = str(k).replace("KC_", "")
                kc_counts[norm] = kc_counts.get(norm, 0) + 1
        top_kcs = [k for k, _ in sorted(kc_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:4]]
        entries.append(
            {
                "filename": path.name,
                "id": data.get("id") or path.name.replace(".duet.json", ""),
                "title": data.get("title") or path.name.replace(".duet.json", "").replace("_", " "),
                "lang": data.get("lang") or "nl",
                "created_at": data.get("created_at") or "",
                "item_count": len(items),
                "cued_count": sum(1 for it in items if it.get("cue")),
                "avg_words": round(sum(words) / len(words), 1) if words else 0.0,
                "focus_kcs": top_kcs,
                "cues": cues[:8],
            }
        )
    catalog = {
        "version": 1,
        "updated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "drills": entries,
    }
    out = drills_dir / "catalog.json"
    out.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def cmd_catalog(args: argparse.Namespace) -> int:
    lang = (args.lang or DEFAULT_LANG).strip().lower()
    drills_dir = Path(args.dir) if args.dir else drills_dir_for_lang(lang)
    if not drills_dir.is_dir():
        print(f"Error: drills directory not found: {drills_dir}", file=sys.stderr)
        return 1
    out = build_catalog(drills_dir)
    cat = json.loads(out.read_text(encoding="utf-8"))
    rel = out.resolve().relative_to(ROOT_DIR) if out.resolve().is_relative_to(ROOT_DIR) else out
    print(f"Wrote {rel} ({len(cat['drills'])} drills, {out.stat().st_size} B)")
    return 0


# ---------------------------------------------------------------------------
# Pure-stdlib WebM-Opus -> Ogg-Opus remuxer (lossless, zero ffmpeg dependency)
# ---------------------------------------------------------------------------

_OGG_CRC_TABLE: list[int] = []
for _i in range(256):
    _r = _i << 24
    for _ in range(8):
        _r = ((_r << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if (_r & 0x80000000) else ((_r << 1) & 0xFFFFFFFF)
    _OGG_CRC_TABLE.append(_r)

_EBML_TOP_IDS = frozenset({
    0x1A45DFA3,  # EBML
    0x18538067,  # Segment
    0x114D9B74,  # SeekHead
    0x1549A966,  # Info
    0x1654AE6B,  # Tracks
    0x1F43B675,  # Cluster
    0x1C53BB6B,  # Cues
    0x1941A469,  # Attachments
    0x1043A770,  # Chapters
    0x1254C367,  # Tags
})


def _ogg_crc(data: bytes | bytearray) -> int:
    crc = 0
    for b in data:
        crc = ((crc << 8) ^ _OGG_CRC_TABLE[((crc >> 24) ^ b) & 0xFF]) & 0xFFFFFFFF
    return crc


def _ogg_page(serial: int, seq: int, granule: int, header_type: int, segments: list[int], payload: bytes) -> bytes:
    header = bytearray(
        struct.pack(
            "<4sBBQIIIB",
            b"OggS",
            0,
            header_type,
            granule & 0xFFFFFFFFFFFFFFFF,
            serial & 0xFFFFFFFF,
            seq & 0xFFFFFFFF,
            0,
            len(segments),
        )
    )
    header.extend(segments)
    page = header + payload
    crc = _ogg_crc(page)
    struct.pack_into("<I", page, 22, crc)
    return bytes(page)


def _read_vint(buf: memoryview, pos: int, keep_marker: bool) -> tuple[int, int, bool]:
    """Read an EBML VINT. Returns (value, new_pos, is_unknown_size)."""
    if pos >= len(buf):
        raise ValueError("Unexpected EOF reading EBML VINT")
    first = buf[pos]
    if first == 0:
        raise ValueError(f"Invalid EBML VINT leading zero at offset {pos}")
    mask = 0x80
    length = 1
    while length <= 8 and not (first & mask):
        mask >>= 1
        length += 1
    if pos + length > len(buf):
        raise ValueError("Truncated EBML VINT")
    val = first if keep_marker else (first & ~mask)
    for i in range(1, length):
        val = (val << 8) | buf[pos + i]
    unknown = (not keep_marker) and (val == (1 << (7 * length)) - 1)
    return val, pos + length, unknown


def _opus_packet_samples(pkt: bytes) -> int:
    """Return duration of one Opus packet in 48 kHz samples (RFC 6716 §3.1)."""
    if not pkt:
        return 0
    toc = pkt[0]
    cfg = (toc >> 3) & 0x1F
    if cfg < 12:
        frame_samples = (480, 960, 1920, 2880)[cfg & 3]
    elif cfg < 16:
        frame_samples = (480, 960)[cfg & 1]
    else:
        frame_samples = (120, 240, 480, 960)[cfg & 3]
    c = toc & 3
    if c == 0:
        n_frames = 1
    elif c in (1, 2):
        n_frames = 2
    else:
        n_frames = (pkt[1] & 0x3F) if len(pkt) > 1 else 1
    return frame_samples * max(1, n_frames)


def _unpack_block_frames(block: memoryview, target_track: int | None) -> list[bytes]:
    """Extract raw codec frames from a Matroska SimpleBlock or Block."""
    if len(block) < 4:
        return []
    track_num, p, _ = _read_vint(block, 0, keep_marker=False)
    if target_track is not None and track_num != target_track:
        return []
    if p + 3 > len(block):
        return []
    flags = block[p + 2]
    p += 3
    lacing = (flags >> 1) & 0x03
    if lacing == 0:
        return [bytes(block[p:])] if p < len(block) else []
    if p >= len(block):
        return []
    n_frames = block[p] + 1
    p += 1
    if lacing == 2:  # fixed-size lacing
        rem = len(block) - p
        if n_frames <= 0 or rem % n_frames != 0:
            return [bytes(block[p:])]
        sz = rem // n_frames
        return [bytes(block[p + i * sz : p + (i + 1) * sz]) for i in range(n_frames)]
    sizes: list[int] = []
    if lacing == 1:  # Xiph lacing
        for _ in range(n_frames - 1):
            sz = 0
            while p < len(block):
                b = block[p]
                p += 1
                sz += b
                if b != 255:
                    break
            sizes.append(sz)
    elif lacing == 3:  # EBML lacing
        first_sz, p, _ = _read_vint(block, p, keep_marker=False)
        sizes.append(first_sz)
        prev = first_sz
        for _ in range(n_frames - 2):
            start_p = p
            raw, p, _ = _read_vint(block, p, keep_marker=False)
            nbytes = p - start_p
            bias = (1 << (7 * nbytes - 1)) - 1
            prev += raw - bias
            sizes.append(max(0, prev))
    frames: list[bytes] = []
    for sz in sizes:
        frames.append(bytes(block[p : p + sz]))
        p += sz
    if p <= len(block):
        frames.append(bytes(block[p:]))
    return [f for f in frames if f]


def _extract_webm_opus(data: bytes) -> tuple[bytes, list[bytes]]:
    """Parse a WebM/Matroska file and return (opus_head_bytes, opus_packets)."""
    mv = memoryview(data)
    n = len(mv)
    opus_head: bytes | None = None
    opus_track: int | None = None
    packets: list[bytes] = []

    def parse_track_entry(start: int, end: int) -> None:
        nonlocal opus_head, opus_track
        tnum: int | None = None
        codec_id = ""
        codec_private: bytes | None = None
        pos = start
        while pos < end:
            try:
                eid, pos, _ = _read_vint(mv, pos, keep_marker=True)
                esz, pos, unk = _read_vint(mv, pos, keep_marker=False)
            except ValueError:
                break
            eend = end if unk else min(end, pos + esz)
            if eid == 0xD7:  # TrackNumber
                tnum = int.from_bytes(mv[pos:eend], "big")
            elif eid == 0x86:  # CodecID
                codec_id = bytes(mv[pos:eend]).decode("ascii", errors="ignore").rstrip("\x00")
            elif eid == 0x63A2:  # CodecPrivate
                codec_private = bytes(mv[pos:eend])
            pos = eend
        if codec_id == "A_OPUS":
            opus_track = tnum
            if codec_private and codec_private.startswith(b"OpusHead"):
                opus_head = codec_private

    def parse_container(start: int, end: int, in_cluster: bool = False) -> int:
        pos = start
        while pos < end:
            elem_start = pos
            try:
                eid, pos, _ = _read_vint(mv, pos, keep_marker=True)
                esz, pos, unk = _read_vint(mv, pos, keep_marker=False)
            except ValueError:
                break
            if in_cluster and eid in _EBML_TOP_IDS:
                return elem_start
            eend = end if unk else min(end, pos + esz)
            if eid == 0x18538067:  # Segment
                pos = parse_container(pos, eend, in_cluster=False)
            elif eid == 0x1654AE6B:  # Tracks
                pos = parse_container(pos, eend, in_cluster=False)
            elif eid == 0xAE:  # TrackEntry
                parse_track_entry(pos, eend)
                pos = eend
            elif eid == 0x1F43B675:  # Cluster
                pos = parse_container(pos, eend, in_cluster=True)
            elif eid == 0xA0:  # BlockGroup
                pos = parse_container(pos, eend, in_cluster=True)
            elif eid in (0xA3, 0xA1):  # SimpleBlock / Block
                packets.extend(_unpack_block_frames(mv[pos:eend], opus_track))
                pos = eend
            else:
                pos = eend
        return pos

    parse_container(0, n, in_cluster=False)
    if not opus_head:
        # Standard 19-byte OpusHead fallback (version 1, 2 ch, 0 pre-skip, 48 kHz)
        opus_head = b"OpusHead" + struct.pack("<BBHIhB", 1, 2, 0, 48000, 0, 0)
    return opus_head, packets


def webm_opus_to_ogg(webm_path: Path, ogg_path: Path | None = None) -> dict[str, Any]:
    """Losslessly remux an audio-only WebM (Opus) file to an Ogg Opus (.ogg) file."""
    data = webm_path.read_bytes()
    opus_head, packets = _extract_webm_opus(data)
    if not packets:
        raise ValueError(f"No Opus audio packets found in {webm_path}")

    out_path = ogg_path or webm_path.with_suffix(".ogg")
    serial = (abs(hash(webm_path.name)) & 0xFFFFFFFF) or 0x5455544F
    pre_skip = struct.unpack_from("<H", opus_head, 10)[0] if len(opus_head) >= 12 else 0

    vendor = b"duet_drill.py"
    opus_tags = b"OpusTags" + struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", 0)

    pages: list[bytes] = []
    seq = 0

    def emit_single_packet_page(pkt: bytes, granule: int, header_type: int) -> None:
        nonlocal seq
        segs = [255] * (len(pkt) // 255) + [len(pkt) % 255]
        pages.append(_ogg_page(serial, seq, granule, header_type, segs, pkt))
        seq += 1

    emit_single_packet_page(opus_head, 0, 0x02)  # BOS
    emit_single_packet_page(opus_tags, 0, 0x00)

    granule = 0
    total_samples = 0
    cur_segs: list[int] = []
    cur_buf = bytearray()
    cur_pkts = 0
    max_pkts_per_page = 40  # ~0.8 s at 20 ms Opus frames

    def flush_page(page_granule: int, is_eos: bool = False) -> None:
        nonlocal seq, cur_segs, cur_buf, cur_pkts
        if not cur_segs:
            return
        pages.append(_ogg_page(serial, seq, page_granule, 0x04 if is_eos else 0x00, cur_segs, bytes(cur_buf)))
        seq += 1
        cur_segs = []
        cur_buf = bytearray()
        cur_pkts = 0

    for idx, pkt in enumerate(packets):
        pkt_segs = [255] * (len(pkt) // 255) + [len(pkt) % 255]
        # Flush before adding if lacing table would overflow 255 or batch full
        if cur_segs and (len(cur_segs) + len(pkt_segs) > 255 or cur_pkts >= max_pkts_per_page):
            flush_page(granule, is_eos=False)
        samples = _opus_packet_samples(pkt)
        granule += samples
        total_samples += samples
        is_last = idx == len(packets) - 1
        if len(pkt_segs) <= 255:
            cur_segs.extend(pkt_segs)
            cur_buf.extend(pkt)
            cur_pkts += 1
            if is_last:
                flush_page(granule, is_eos=True)
        else:
            # Rare multi-page packet fallback
            offset = 0
            first_part = True
            while pkt_segs:
                chunk_segs = pkt_segs[:255]
                pkt_segs = pkt_segs[255:]
                chunk_len = sum(chunk_segs)
                chunk_data = pkt[offset : offset + chunk_len]
                offset += chunk_len
                htype = 0x00 if first_part else 0x01
                if not pkt_segs and is_last:
                    htype |= 0x04
                pg_granule = granule if not pkt_segs else 0xFFFFFFFFFFFFFFFF
                pages.append(_ogg_page(serial, seq, pg_granule, htype, chunk_segs, chunk_data))
                seq += 1
                first_part = False

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp_path.write_bytes(b"".join(pages))
    os.replace(tmp_path, out_path)

    duration_s = max(0.0, (total_samples - pre_skip) / 48000.0)
    return {
        "source": str(webm_path),
        "output": str(out_path),
        "packets": len(packets),
        "duration_s": round(duration_s, 2),
        "duration_ms": int(round(duration_s * 1000)),
        "size_bytes": out_path.stat().st_size,
    }


def _ogg_duration_ms(ogg_path: Path) -> int | None:
    """Read exact duration in ms from an Ogg Opus file's final page granule position."""
    try:
        data = ogg_path.read_bytes()
    except OSError:
        return None
    if not data.startswith(b"OggS"):
        return None
    pre_skip = 0
    head_idx = data.find(b"OpusHead", 0, 256)
    if head_idx != -1 and head_idx + 12 <= len(data):
        pre_skip = struct.unpack_from("<H", data, head_idx + 10)[0]
    last_idx = data.rfind(b"OggS")
    if last_idx == -1 or last_idx + 14 > len(data):
        return None
    granule = struct.unpack_from("<Q", data, last_idx + 6)[0]
    if granule == 0xFFFFFFFFFFFFFFFF or granule <= pre_skip:
        return None
    return int(round(((granule - pre_skip) / 48000.0) * 1000))


def _fmt_mmss(ms: int | None) -> str:
    if ms is None:
        return "?:??"
    secs = int(round(ms / 1000.0))
    return f"{secs // 60}:{secs % 60:02d}"


def cmd_prepare_audio(args: argparse.Namespace) -> int:
    lang = (args.lang or DEFAULT_LANG).strip().lower()
    targets: list[Path] = []
    if args.paths:
        for raw in args.paths:
            p = Path(raw)
            if p.is_dir():
                targets.extend(sorted(p.glob("*.webm")))
            elif p.is_file():
                targets.append(p)
            else:
                print(f"Warning: path not found: {p}", file=sys.stderr)
    else:
        inbox = inbox_dir_for_lang(lang)
        if not inbox.is_dir():
            print(f"Error: inbox directory not found: {inbox}", file=sys.stderr)
            return 1
        targets = sorted(inbox.glob("*.webm"))

    if not targets:
        print("No .webm files found to convert.")
        return 0

    results: list[dict[str, Any]] = []
    for src in targets:
        if src.suffix.lower() != ".webm":
            dur = _ogg_duration_ms(src) if src.suffix.lower() in (".ogg", ".opus") else None
            results.append({
                "source": str(src),
                "output": str(src),
                "status": "already_audio",
                "duration_ms": dur,
            })
            continue
        out = src.with_suffix(".ogg")
        if out.exists() and not args.force and out.stat().st_mtime >= src.stat().st_mtime and out.stat().st_size > 0:
            dur = _ogg_duration_ms(out)
            results.append({
                "source": str(src),
                "output": str(out),
                "status": "cached",
                "duration_ms": dur,
            })
            continue
        try:
            info = webm_opus_to_ogg(src, out)
            info["status"] = "converted"
            results.append(info)
        except Exception as exc:
            print(f"Error converting {src}: {exc}", file=sys.stderr)
            return 1

    for r in results:
        out_p = Path(r["output"])
        rel = out_p.resolve().relative_to(ROOT_DIR) if out_p.resolve().is_relative_to(ROOT_DIR) else out_p
        dur_ms = r.get("duration_ms")
        window_hint = f" (pass AudioOptions StartTime=0, EndTime={dur_ms + 1000})" if dur_ms and dur_ms > 300000 else ""
        print(f"[{r['status']}] {rel}  duration={_fmt_mmss(dur_ms)} ({dur_ms} ms){window_hint}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    if not WEB_DIR.is_dir():
        print(f"Error: web directory not found: {WEB_DIR}", file=sys.stderr)
        return 1
    handler = lambda *a, **kw: http.server.SimpleHTTPRequestHandler(*a, directory=str(WEB_DIR), **kw)
    server = http.server.ThreadingHTTPServer((args.host, args.port), handler)
    print(f"Serving Duet Player at http://{args.host}:{args.port}/ (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and serve hands-free multi-language Duet audio drills.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="Generate a .duet.json bundle (and optional listen-only .m4a) from a JSON spec.")
    p_build.add_argument("spec", help="Path to drill spec JSON")
    p_build.add_argument("--lang", help="Target language code (e.g. nl, it, es, fr, de; default: spec.lang or nl)")
    p_build.add_argument("--out", help="Destination .duet.json path (default: road_to_B1/<lang>/audio/drills/<id>.duet.json)")
    p_build.add_argument("--en-voice", help=f"English edge-tts voice (default: {DEFAULT_EN_VOICE})")
    p_build.add_argument("--target-voice", "--nl-voice", dest="target_voice", help="Target-language edge-tts voice")
    p_build.add_argument("--target-rate", "--nl-rate", dest="target_rate", help="Target-language speaking rate (e.g. -25%%)")
    p_build.add_argument("--target-repeats", "--nl-repeats", dest="target_repeats", type=int, help=f"How many times to play the native model (default: {DEFAULT_NL_REPEATS})")
    p_build.add_argument("--attempt-s", type=float, help=f"Minimum attempt pause in seconds (default: {DEFAULT_BASE_ATTEMPT_S})")
    p_build.add_argument("--shadow-s", type=float, help=f"Minimum shadow pause in seconds (default: {DEFAULT_BASE_SHADOW_S})")
    p_build.add_argument("--no-m4a", action="store_true", help="Skip generating the standalone listen-only .m4a")
    p_build.add_argument("--workers", type=int, default=3, help="Concurrent TTS workers (default: 3)")
    p_build.add_argument("--require-neural", action="store_true", help="Fail fast if neural edge-tts is unreachable")
    p_build.set_defaults(func=cmd_build)

    p_cat = sub.add_parser("catalog", help="Rebuild catalog.json metadata index for a language's drills/ folder.")
    p_cat.add_argument("--lang", default=DEFAULT_LANG, help="Target language code (default: nl)")
    p_cat.add_argument("--dir", help="Optional custom drills directory path")
    p_cat.set_defaults(func=cmd_catalog)

    p_prep = sub.add_parser(
        "prepare-audio",
        help="Losslessly remux audio-only .webm inbox recordings to .ogg (Opus) so read_file can listen to them.",
    )
    p_prep.add_argument("paths", nargs="*", help="Optional .webm file(s) or directory (default: road_to_B1/<lang>/audio/inbox/)")
    p_prep.add_argument("--lang", default=DEFAULT_LANG, help="Target language code (default: nl)")
    p_prep.add_argument("--force", action="store_true", help="Re-convert even if up-to-date .ogg already exists")
    p_prep.set_defaults(func=cmd_prepare_audio)

    p_serve = sub.add_parser("serve", help="Serve docs/duet/ locally for desktop/localhost testing.")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8787)
    p_serve.set_defaults(func=cmd_serve)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
