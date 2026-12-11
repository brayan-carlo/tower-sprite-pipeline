import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SCRIPT = fileURLToPath(new URL("./transport_lock.py", import.meta.url));
const MAX_PIPE_BYTES = 16_384;
const HOST_ENV = ["SystemRoot", "WINDIR", "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH", "TEMP", "TMP"];

function lockError() {
  return Object.assign(new Error("TRANSPORT_LOCKED"), { code: "TRANSPORT_LOCKED" });
}

export function manifestLockPath(manifestPath) {
  const parent = fs.realpathSync.native(path.dirname(manifestPath));
  return path.join(parent, `.${path.basename(manifestPath)}.transport.lock`);
}

function runtimePython() {
  const windows = process.platform === "win32";
  const names = windows ? ["python.exe", "python3.exe"] : ["python3", "python"];
  const pythonName = windows ? /^python3?\.exe$/i : /^python(?:3(?:\.\d+)?t?)?$/i;
  const configured = process.env.TOWER_SPRITE_PYTHON_EXE;
  const candidates = configured === undefined
    ? (process.env.PATH ?? "").split(path.delimiter).filter((item) => path.isAbsolute(item))
      .flatMap((directory) => names.map((name) => path.join(directory, name)))
    : [configured];
  if (configured === undefined && windows) {
    candidates.push(path.join(os.homedir(), ".cache", "codex-runtimes", "codex-primary-runtime", "dependencies", "python", "python.exe"));
  }
  for (const candidate of candidates) {
    if (!path.isAbsolute(candidate) || !pythonName.test(path.basename(candidate))) continue;
    if (windows && candidate.slice(path.parse(candidate).root.length).includes(":")) continue;
    try {
      // Preserve a Unix virtual environment's launcher path.
      const physical = windows ? candidate : fs.realpathSync.native(candidate);
      if (!pythonName.test(path.basename(physical)) || !fs.lstatSync(physical).isFile()) continue;
      fs.accessSync(candidate, fs.constants.X_OK);
      return candidate;
    } catch { /* Look only among the host-selected candidates. */ }
  }
  throw lockError();
}

function onlyKey(value, key) {
  return value !== null && typeof value === "object"
    && Object.keys(value).length === 1 && Object.hasOwn(value, key);
}

function isOwnerLease(lease) {
  return lease !== null && typeof lease === "object" && Object.keys(lease).length === 2
    && lease.pid === process.pid && typeof lease.token === "string" && /^[a-f0-9]{32}$/.test(lease.token);
}

function invoke(request, timeoutMs) {
  const runtime = runtimePython();
  const input = JSON.stringify(request);
  if (Buffer.byteLength(input) > MAX_PIPE_BYTES || !fs.lstatSync(SCRIPT).isFile()) throw lockError();
  const env = Object.fromEntries(HOST_ENV.filter((name) => typeof process.env[name] === "string")
    .map((name) => [name, process.env[name]]));
  const result = spawnSync(runtime, ["-I", "-B", "-X", "utf8", SCRIPT], {
    input, encoding: "utf8", env, cwd: path.dirname(SCRIPT), shell: false,
    windowsHide: true, timeout: Math.ceil(timeoutMs) + 5000, maxBuffer: MAX_PIPE_BYTES,
  });
  if (result.error || result.signal || result.status !== 0
    || typeof result.stdout !== "string" || !/^\{[^\r\n]*\}\r?\n$/.test(result.stdout)
    || Buffer.byteLength(result.stdout) > MAX_PIPE_BYTES || result.stderr !== "") throw lockError();
  const parsed = JSON.parse(result.stdout);
  if (JSON.stringify(parsed) !== result.stdout.trimEnd()) throw lockError();
  return parsed;
}

export function acquireTransportLock(lockPath, { timeoutMs = 2000 } = {}) {
  if (!Number.isFinite(timeoutMs) || timeoutMs < 0 || timeoutMs > 60_000) throw lockError();
  try {
    const result = invoke({
      action: "acquire", lock_path: path.resolve(lockPath), owner_pid: process.pid, timeout: timeoutMs / 1000,
    }, timeoutMs);
    if (onlyKey(result, "lease") && isOwnerLease(result.lease)) return result.lease;
  } catch { /* Runtime, malformed reply and contention all fail closed. */ }
  throw lockError();
}

export function releaseTransportLock(lockPath, lease) {
  if (!isOwnerLease(lease)) return false;
  try {
    const result = invoke({ action: "release", lock_path: path.resolve(lockPath), lease }, 2000);
    return onlyKey(result, "released") && result.released === true;
  } catch {
    return false;
  }
}
