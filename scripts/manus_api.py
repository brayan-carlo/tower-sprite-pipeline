"""Manus API v2. Credentials and signed attachment URLs stay out of workflow state."""
import argparse
import base64
import ctypes
import getpass
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sys
from urllib.parse import urlencode, urlsplit
import uuid

from sheet_workflow_state import WorkflowError

API_HOST = "api.manus.ai"
MAX_VIDEO = 100 * 1024 * 1024
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,160}")


def profile_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,47}", value):
        raise WorkflowError("MANUS_PROFILE_INVALID")
    return value.lower()


def key_variable(profile):
    name = profile_name(profile)
    return "MANUS_API_KEY" + ("" if name == "default" else "_" + name.upper())


def _vault(profile):
    if os.name != "nt" or not os.getenv("LOCALAPPDATA"):
        raise WorkflowError("MANUS_USE_PROFILE_ENVIRONMENT")
    return Path(os.environ["LOCALAPPDATA"]) / "tower-sprite-pipeline" / (key_variable(profile) + ".dpapi")


def _dpapi(payload, *, protect):
    # DPAPI binds the ciphertext to the current Windows user. Forbid UI prompts.
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]

    src = ctypes.create_string_buffer(payload)
    data = Blob(len(payload), ctypes.cast(src, ctypes.c_void_p))
    result = Blob()
    crypt = ctypes.windll.crypt32
    operation = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    if not operation(ctypes.byref(data), None, None, None, None, 1, ctypes.byref(result)):
        raise WorkflowError("MANUS_CREDENTIAL_UNAVAILABLE")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def _validated_key(key):
    if not key:
        raise WorkflowError("MANUS_API_KEY_MISSING")
    if not re.fullmatch(r"[\x21-\x7e]{1,4096}", key):
        raise WorkflowError("MANUS_API_KEY_INVALID")
    return key


def get_key(profile):
    # A named profile never falls through to the default account or another profile.
    var = key_variable(profile)
    if os.name == "nt" and os.getenv("LOCALAPPDATA"):
        path = _vault(profile)
        if path.exists():
            if path.is_symlink() or path.stat().st_size > 16384:
                raise WorkflowError("MANUS_CREDENTIAL_UNAVAILABLE")
            return _validated_key(_dpapi(path.read_bytes(), protect=False).decode("ascii"))
    return _validated_key(os.getenv(var))


def save_key(profile, value):
    path = _vault(profile)
    encrypted = _dpapi(_validated_key(value).encode("ascii"), protect=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix("." + uuid.uuid4().hex)
    try:
        with temp.open("xb") as stream:
            stream.write(encrypted)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _request(host, path, *, key=None, body=None, maximum=8 * 1024 * 1024):
    # No redirects, retries, debug logging, or credential forwarding to attachment hosts.
    headers = {}
    if key is not None:
        if host != API_HOST or not path.startswith("/v2/"):
            raise WorkflowError("MANUS_ENDPOINT_INVALID")
        headers = {"x-manus-api-key": key, "Content-Type": "application/json"}
    conn = http.client.HTTPSConnection(host, timeout=60)
    try:
        conn.request("POST" if body is not None else "GET", path, body=body, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            errors = {401: "MANUS_AUTH_FAILED", 403: "MANUS_PERMISSION_DENIED",
                      429: "MANUS_RATE_LIMITED", 400: "MANUS_REQUEST_REJECTED"}
            raise WorkflowError(errors.get(response.status, "MANUS_HTTP_ERROR") if key else "MANUS_DOWNLOAD_FAILED")
        data = response.read(maximum + 1)
        if len(data) > maximum or response.length:
            raise WorkflowError("MANUS_RESPONSE_INVALID")
        return data
    except (OSError, http.client.HTTPException, UnicodeError):
        raise WorkflowError("MANUS_CONNECTION_FAILED") from None
    finally:
        conn.close()


def download(url):
    try:
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or parts.port not in (443, None)
                or parts.username is not None or parts.password is not None or parts.fragment
                or not re.fullmatch(r"[A-Za-z0-9.-]+", parts.hostname)):
            raise ValueError()
        addresses = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or not all(ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError()
    except (AttributeError, ValueError, TypeError, OSError):
        raise WorkflowError("MANUS_ATTACHMENT_URL_INVALID") from None
    target = (parts.path or "/") + ("?" + parts.query if parts.query else "")
    return checked_video(_request(parts.hostname, target, maximum=MAX_VIDEO))


def checked_video(data):
    if len(data) < 16 or len(data) > MAX_VIDEO or data[4:8] != b"ftyp":
        raise WorkflowError("MANUS_MP4_INVALID")
    return data


class Client:
    def __init__(self, profile):
        self._key = get_key(profile)

    def _api(self, endpoint, *, payload=None, **params):
        path = "/v2/" + endpoint + ("?" + urlencode(params) if params else "")
        body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
        raw = _request(API_HOST, path, key=self._key, body=body)
        try:
            response = json.loads(raw)
        except (ValueError, RecursionError):
            raise WorkflowError("MANUS_RESPONSE_INVALID") from None
        if not isinstance(response, dict) or response.get("ok") is not True:
            raise WorkflowError("MANUS_RESPONSE_INVALID")
        return response

    def owner(self):
        user = self._api("user.me").get("user_id")
        if not isinstance(user, str) or not user:
            raise WorkflowError("MANUS_ACCOUNT_UNVERIFIED")
        return hashlib.sha256(user.encode()).hexdigest()

    def create(self, agent, prompt, images):
        parts = [{"type": "text", "text": prompt}]
        for filename, png in images:
            parts.append(dict(type="file", mime_type="image/png", filename=filename,
                              file_data="data:image/png;base64," + base64.b64encode(png).decode("ascii")))
        response = self._api("task.create", payload=dict(
            message=dict(content=parts), agent_profile=agent, interactive_mode=False, share_visibility="private"))
        task_id = response.get("task_id")
        if not isinstance(task_id, str) or not IDENTIFIER.fullmatch(task_id):
            raise WorkflowError("MANUS_TASK_ID_MISSING")
        return task_id

    def status(self, task_id):
        task = self._api("task.detail", task_id=task_id).get("task")
        if not isinstance(task, dict) or task.get("id") != task_id:
            raise WorkflowError("MANUS_TASK_MISMATCH")
        state = task.get("status")
        if state not in ("waiting", "running", "stopped", "error", "deleted"):
            raise WorkflowError("MANUS_STATUS_INVALID")
        if state == "stopped" and task.get("has_running_background_jobs"):
            state = "running"
        credits = task.get("credit_usage")
        if credits is not None and (type(credits) is not int or credits < 0):
            raise WorkflowError("MANUS_USAGE_INVALID")
        return state, credits

    def video(self, task_id):
        params = dict(task_id=task_id, order="desc", limit=50)
        seen, videos = set(), {}
        for _ in range(20):
            page = self._api("task.listMessages", **params)
            if page.get("task_id") != task_id or not isinstance(page.get("messages"), list):
                raise WorkflowError("MANUS_TASK_MISMATCH")
            for event in page["messages"]:
                if event.get("type") != "assistant_message":
                    continue
                for item in event["assistant_message"].get("attachments") or []:
                    if not str(item.get("filename", "")).lower().endswith(".mp4"):
                        continue
                    version = item.get("version_uid") or item.get("url")
                    videos[(item.get("file_uid"), version)] = item.get("url")
            if not page.get("has_more"):
                if len(videos) != 1:
                    raise WorkflowError("MANUS_MULTIPLE_VIDEOS" if videos else "MANUS_VIDEO_MISSING")
                return download(next(iter(videos.values())))
            cursor = page.get("next_cursor")
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                break
            seen.add(cursor)
            params["cursor"] = cursor
        raise WorkflowError("MANUS_PAGINATION_INCOMPLETE")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("setup", "status", "verify"))
    cli.add_argument("--profile", default="default")
    args = cli.parse_args()
    try:
        name = profile_name(args.profile)
        if args.command == "setup":
            _vault(name)
            if not sys.stdin.isatty():
                raise WorkflowError("MANUS_INTERACTIVE_CONSOLE_REQUIRED")
            save_key(name, getpass.getpass("Manus API key (" + name + "): "))
        if args.command == "verify":
            Client(name).owner()
        else:
            get_key(name)
        print(json.dumps(dict(profile=name, configured=True, verified=args.command == "verify")))
        return 0
    except (WorkflowError, OSError, UnicodeError, EOFError) as error:
        print(json.dumps(dict(state="KEY_SETUP_REQUIRED", block_reason=getattr(error, "code", "MANUS_CREDENTIAL_UNAVAILABLE"))))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
