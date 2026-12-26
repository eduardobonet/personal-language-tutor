"""Google Cloud Run auto-grader service for Personalized Language Tutor.

Authenticates requests via the caller's existing Google Drive OAuth Bearer token
(verified against ALLOWED_EMAILS), grades single-file Markdown worksheets with
Vertex AI Gemini (zero API keys — uses Cloud Run's built-in service account IAM),
writes feedback directly back into the single .md file on Drive, and updates
qmatrix.xlsx + tracker.json automatically.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cloud_grader import grader

MAX_REVIEW_BODY_BYTES = 64 * 1024
MAX_WORKSHEET_BYTES = 2 * 1024 * 1024
MAX_QMATRIX_BYTES = 10 * 1024 * 1024
FILE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
LANG_CODE_RE = re.compile(r"^[a-z]{2,5}$")
LOCALHOST_ORIGIN_RE = re.compile(r"^http://(?:localhost|127\.0\.0\.1)(?::\d{1,5})?$")

GCP_PROJECT = os.environ.get("GCP_PROJECT", "").strip()
VERTEX_LOCATION = os.environ.get("VERTEX_LOCATION", "global").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash").strip()
try:
    DEFAULT_FEEDBACK_DELAY_MINUTES = max(0, int(os.environ.get("FEEDBACK_DELAY_MINUTES", "60").strip()))
except ValueError:
    DEFAULT_FEEDBACK_DELAY_MINUTES = 60
ALLOWED_EMAILS = {
    e.strip().lower()
    for e in os.environ.get("ALLOWED_EMAILS", "").split(",")
    if e.strip()
}
ALLOWED_CLIENT_IDS = {
    c.strip()
    for c in os.environ.get("ALLOWED_CLIENT_IDS", "").split(",")
    if c.strip()
}
ALLOWED_ORIGINS = {
    o.strip().rstrip("/")
    for o in os.environ.get("ALLOWED_ORIGINS", "").split(",")
    if o.strip()
}


def _escape_drive_query(val: str) -> str:
    return val.replace("\\", "\\\\").replace("'", "\\'")


def _http_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 90.0,
    max_bytes: int = MAX_QMATRIX_BYTES,
) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError(f"Response from {url.split('?')[0]} exceeded size limit ({max_bytes} bytes)")
            return resp.status, data
    except urllib.error.HTTPError as exc:
        err_body = exc.read(4096)
        raise RuntimeError(
            f"HTTP {exc.code} calling {url.split('?')[0]}: {err_body.decode('utf-8', errors='replace')[:400]}"
        ) from exc


def _get_gcp_metadata_token() -> str:
    url = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
    _, raw = _http_json(url, headers={"Metadata-Flavor": "Google"}, timeout=10.0)
    data = json.loads(raw.decode("utf-8"))
    tok = data.get("access_token", "")
    if not tok:
        raise RuntimeError("No access_token returned from GCE metadata server")
    return tok


def _verify_token_audience(drive_token: str) -> None:
    if not ALLOWED_CLIENT_IDS:
        return
    url = "https://www.googleapis.com/oauth2/v3/tokeninfo"
    form_body = urllib.parse.urlencode({"access_token": drive_token}).encode("utf-8")
    try:
        _, raw = _http_json(
            url,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            body=form_body,
            timeout=15.0,
            max_bytes=64 * 1024,
        )
        info = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise PermissionError("Failed to verify OAuth token audience.") from exc
    aud = str(info.get("aud") or "").strip()
    azp = str(info.get("azp") or "").strip()
    if aud not in ALLOWED_CLIENT_IDS and azp not in ALLOWED_CLIENT_IDS:
        raise PermissionError("OAuth token was not issued for an authorized client ID.")


def _verify_drive_user(drive_token: str) -> str:
    if not ALLOWED_EMAILS:
        raise PermissionError("Server ALLOWED_EMAILS is not configured.")
    _verify_token_audience(drive_token)
    url = "https://www.googleapis.com/drive/v3/about?fields=user(emailAddress)"
    _, raw = _http_json(url, headers={"Authorization": f"Bearer {drive_token}"}, timeout=15.0, max_bytes=64 * 1024)
    data = json.loads(raw.decode("utf-8"))
    email = str((data.get("user") or {}).get("emailAddress") or "").strip().lower()
    if not email:
        raise PermissionError("Could not determine Google account email from Drive token.")
    if email not in ALLOWED_EMAILS:
        raise PermissionError("Account is not authorized to invoke this grader.")
    return email


def _drive_get_bytes(file_id: str, drive_token: str, max_bytes: int = MAX_WORKSHEET_BYTES) -> bytes:
    url = f"https://www.googleapis.com/drive/v3/files/{urllib.parse.quote(file_id, safe='')}?alt=media"
    _, raw = _http_json(url, headers={"Authorization": f"Bearer {drive_token}"}, timeout=30.0, max_bytes=max_bytes)
    return raw


def _drive_patch_bytes(file_id: str, data: bytes, content_type: str, drive_token: str) -> dict[str, Any]:
    url = (
        f"https://www.googleapis.com/upload/drive/v3/files/{urllib.parse.quote(file_id, safe='')}"
        "?uploadType=media&fields=id,name,modifiedTime"
    )
    _, raw = _http_json(
        url,
        method="PATCH",
        headers={
            "Authorization": f"Bearer {drive_token}",
            "Content-Type": content_type,
        },
        body=data,
        timeout=30.0,
    )
    return json.loads(raw.decode("utf-8"))


def _drive_find_file(name: str, parent_id: str | None, drive_token: str, folder: bool = False) -> str:
    escaped = _escape_drive_query(name)
    q = f"name = '{escaped}' and trashed = false"
    if folder:
        q += " and mimeType = 'application/vnd.google-apps.folder'"
    if parent_id:
        q += f" and '{_escape_drive_query(parent_id)}' in parents"
    url = (
        "https://www.googleapis.com/drive/v3/files?"
        + urllib.parse.urlencode(
            {"q": q, "fields": "files(id,name)", "orderBy": "modifiedTime desc", "pageSize": 5}
        )
    )
    _, raw = _http_json(url, headers={"Authorization": f"Bearer {drive_token}"}, timeout=20.0)
    files = (json.loads(raw.decode("utf-8")).get("files")) or []
    return str(files[0]["id"]) if files else ""


def _drive_create_file(name: str, parent_id: str, data: bytes, content_type: str, drive_token: str) -> dict[str, Any]:
    boundary = f"-------pltGrader{secrets.token_hex(12)}"
    meta_part = (
        f"--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
        + json.dumps({"name": name, "parents": [parent_id]})
        + "\r\n"
    ).encode("utf-8")
    media_header = f"--{boundary}\r\nContent-Type: {content_type}\r\n\r\n".encode("utf-8")
    closing = f"\r\n--{boundary}--".encode("utf-8")
    body = meta_part + media_header + data + closing
    url = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,modifiedTime"
    _, raw = _http_json(
        url,
        method="POST",
        headers={
            "Authorization": f"Bearer {drive_token}",
            "Content-Type": f"multipart/related; boundary={boundary}",
        },
        body=body,
        timeout=30.0,
    )
    return json.loads(raw.decode("utf-8"))


def _vertex_generate_url(project: str, location: str, model: str) -> str:
    host = (
        "aiplatform.googleapis.com"
        if location == "global"
        else f"{location}-aiplatform.googleapis.com"
    )
    return (
        f"https://{host}/v1/"
        f"projects/{urllib.parse.quote(project, safe='')}/"
        f"locations/{urllib.parse.quote(location, safe='')}/"
        f"publishers/google/models/{urllib.parse.quote(model, safe='')}:generateContent"
    )


def _call_vertex_gemini(system_prompt: str, user_prompt: str) -> dict[str, Any]:
    if not GCP_PROJECT:
        raise RuntimeError("GCP_PROJECT env var is not configured on Cloud Run.")
    sa_token = _get_gcp_metadata_token()
    url = _vertex_generate_url(GCP_PROJECT, VERTEX_LOCATION, GEMINI_MODEL)
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "summary_target_lang": {"type": "STRING"},
                    "items": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "properties": {
                                "field_id": {"type": "STRING"},
                                "passed": {"type": "BOOLEAN"},
                                "status_note": {"type": "STRING"},
                                "feedback": {"type": "STRING"},
                                "kcs": {"type": "ARRAY", "items": {"type": "STRING"}},
                            },
                            "required": ["field_id", "passed", "status_note", "feedback", "kcs"],
                        },
                    },
                },
                "required": ["summary_target_lang", "items"],
            },
        },
    }
    _, raw = _http_json(
        url,
        method="POST",
        headers={
            "Authorization": f"Bearer {sa_token}",
            "Content-Type": "application/json",
        },
        body=json.dumps(payload).encode("utf-8"),
        timeout=90.0,
    )
    resp_json = json.loads(raw.decode("utf-8"))
    candidates = resp_json.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Vertex AI returned no candidates: {raw.decode('utf-8', errors='replace')[:300]}")
    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    text = "".join(str(p.get("text") or "") for p in parts).strip()
    if not text:
        raise RuntimeError("Vertex AI returned empty text response.")
    return json.loads(text)


def handle_review(payload: dict[str, Any], drive_token: str) -> dict[str, Any]:
    _verify_drive_user(drive_token)

    file_id = str(payload.get("fileId") or "").strip()
    lang = str(payload.get("lang") or "nl").strip().lower()
    if not file_id or not FILE_ID_RE.fullmatch(file_id):
        raise ValueError("Missing or invalid field: fileId")
    if not LANG_CODE_RE.fullmatch(lang):
        raise ValueError("Invalid language code: lang")

    md_text = _drive_get_bytes(file_id, drive_token, max_bytes=MAX_WORKSHEET_BYTES).decode("utf-8")
    parsed = grader.parse_worksheet_for_grading(md_text)

    cur_status = str(parsed["meta"].get("status", "")).lower()
    if not parsed["fields"] or cur_status in ("done", "graded_pending"):
        return {
            "ok": True,
            "already_done": cur_status == "done" or not parsed["fields"],
            "status": cur_status or "done",
            "round": parsed["round"],
            "passed": 0,
            "remaining": len(parsed["fields"]),
            "summary": "",
            "feedback_release_at": parsed["meta"].get("feedback_release_at", ""),
            "tracker_updated": False,
            "updated_markdown": md_text,
        }

    # Resolve language folder & qmatrix.xlsx (optional — grading still works if missing)
    lang_folder_id = ""
    qmatrix_file_id = ""
    tracker_file_id = ""
    known_kcs: list[dict[str, str]] = []
    qmatrix_bytes: bytes | None = None
    try:
        root_id = _drive_find_file("road_to_B1", None, drive_token, folder=True)
        if root_id:
            lang_folder_id = _drive_find_file(lang, root_id, drive_token, folder=True)
        if lang_folder_id:
            qmatrix_file_id = _drive_find_file("qmatrix.xlsx", lang_folder_id, drive_token, folder=False)
            tracker_file_id = _drive_find_file("tracker.json", lang_folder_id, drive_token, folder=False)
        if qmatrix_file_id:
            qmatrix_bytes = _drive_get_bytes(qmatrix_file_id, drive_token, max_bytes=MAX_QMATRIX_BYTES)
            with tempfile.TemporaryDirectory() as td:
                tmp_xlsx = Path(td) / "qmatrix.xlsx"
                tmp_xlsx.write_bytes(qmatrix_bytes)
                known_kcs = grader.read_known_kcs_from_qmatrix(tmp_xlsx)
    except Exception:
        known_kcs = []
        qmatrix_bytes = None

    sys_prompt, usr_prompt = grader.build_grading_prompt(parsed, lang=lang, known_kcs=known_kcs)
    grade_result = _call_vertex_gemini(sys_prompt, usr_prompt)

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    updated_md, stats = grader.apply_grading_to_worksheet(
        md_text,
        grade_result,
        now_iso=now_iso,
        default_feedback_delay_minutes=DEFAULT_FEEDBACK_DELAY_MINUTES,
    )

    patch_meta = _drive_patch_bytes(
        file_id,
        updated_md.encode("utf-8"),
        "text/markdown; charset=UTF-8",
        drive_token,
    )

    tracker_updated = False
    if qmatrix_file_id and qmatrix_bytes:
        try:
            with tempfile.TemporaryDirectory() as td:
                tmp_xlsx = Path(td) / "qmatrix.xlsx"
                tmp_xlsx.write_bytes(qmatrix_bytes)
                tracker_path, did_update = grader.update_qmatrix_workbook(
                    tmp_xlsx, parsed, grade_result, now_dt=now_dt
                )
                if did_update:
                    _drive_patch_bytes(
                        qmatrix_file_id,
                        tmp_xlsx.read_bytes(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        drive_token,
                    )
                    tj_bytes = tracker_path.read_bytes()
                    if tracker_file_id:
                        _drive_patch_bytes(tracker_file_id, tj_bytes, "application/json", drive_token)
                    elif lang_folder_id:
                        _drive_create_file("tracker.json", lang_folder_id, tj_bytes, "application/json", drive_token)
                    tracker_updated = True
        except Exception:
            traceback.print_exc()

    return {
        "ok": True,
        "status": stats["status"],
        "round": stats["round"],
        "graded_round": stats["graded_round"],
        "passed": stats["passed"],
        "remaining": stats["remaining"],
        "total": stats["total"],
        "summary": stats["summary"],
        "feedback_release_at": stats.get("feedback_release_at", ""),
        "tracker_updated": tracker_updated,
        "modified_time": patch_meta.get("modifiedTime", ""),
        "updated_markdown": updated_md,
    }


def _cors_origin(origin: str) -> str:
    clean = (origin or "").strip().rstrip("/")
    if not clean:
        return ""
    if clean in ALLOWED_ORIGINS:
        return clean
    if LOCALHOST_ORIGIN_RE.fullmatch(clean):
        return clean
    return ""


def _cors_headers(origin: str) -> list[tuple[str, str]]:
    allowed = _cors_origin(origin)
    headers: list[tuple[str, str]] = [
        ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
        ("Access-Control-Allow-Headers", "Authorization, Content-Type"),
        ("Access-Control-Max-Age", "3600"),
        ("Vary", "Origin"),
    ]
    if allowed:
        headers.insert(0, ("Access-Control-Allow-Origin", allowed))
    return headers


def _respond(
    start_response: Any,
    status: str,
    body_obj: dict[str, Any],
    origin: str,
) -> list[bytes]:
    data = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
    headers = [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(data))),
        ("X-Content-Type-Options", "nosniff"),
        ("Cache-Control", "no-store"),
        *_cors_headers(origin),
    ]
    start_response(status, headers)
    return [data]


def application(environ: dict[str, Any], start_response: Any) -> list[bytes]:
    method = (environ.get("REQUEST_METHOD") or "GET").upper()
    path = (environ.get("PATH_INFO") or "/").rstrip("/") or "/"
    origin = environ.get("HTTP_ORIGIN", "")

    if method == "OPTIONS":
        start_response("204 No Content", _cors_headers(origin))
        return [b""]

    if method == "GET" and path in ("/", "/health"):
        return _respond(
            start_response,
            "200 OK",
            {
                "ok": True,
                "service": "personal-language-tutor-grader",
            },
            origin,
        )

    if method == "POST" and path == "/review":
        auth = str(environ.get("HTTP_AUTHORIZATION") or "")
        if not auth.lower().startswith("bearer "):
            return _respond(start_response, "401 Unauthorized", {"ok": False, "error": "Missing Bearer token"}, origin)
        token = auth[7:].strip()
        if not token:
            return _respond(start_response, "401 Unauthorized", {"ok": False, "error": "Missing Bearer token"}, origin)
        try:
            raw_len = str(environ.get("CONTENT_LENGTH") or "0").strip()
            length = int(raw_len) if raw_len else 0
            if length < 0:
                raise ValueError("Invalid Content-Length")
            if length > MAX_REVIEW_BODY_BYTES:
                return _respond(
                    start_response,
                    "413 Payload Too Large",
                    {"ok": False, "error": "Request body too large"},
                    origin,
                )
            raw_body = environ["wsgi.input"].read(length) if length > 0 else b"{}"
            payload = json.loads(raw_body.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("JSON body must be an object")
            result = handle_review(payload, token)
            return _respond(start_response, "200 OK", result, origin)
        except PermissionError as exc:
            return _respond(start_response, "403 Forbidden", {"ok": False, "error": str(exc)}, origin)
        except ValueError as exc:
            return _respond(start_response, "400 Bad Request", {"ok": False, "error": str(exc)}, origin)
        except Exception:
            traceback.print_exc()
            return _respond(
                start_response,
                "500 Internal Server Error",
                {"ok": False, "error": "Internal server error"},
                origin,
            )

    return _respond(start_response, "404 Not Found", {"ok": False, "error": "Not found"}, origin)
