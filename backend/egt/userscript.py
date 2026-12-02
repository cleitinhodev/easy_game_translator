"""Modo Scripts: o usuário escolhe um arquivo (script/programa) que faz a tradução no lugar dos tradutores e da IA.

Contrato (versão 1) — o mesmo para canal único e duplo:

  ENTRADA  (stdin, UTF-8, um único JSON):
      {"version": 1, "mode": "single" | "dual",
       "inputs": ["texto 1"] ou ["texto do canal A", "texto do canal B"],
       "source_lang": "en" (ou "auto"), "target_lang": "pt",
       "channels": ["uni"] ou ["a", "b"]}

  SAÍDA    (stdout, UTF-8), uma das duas formas:
      1) JSON: {"outputs": ["tradução 1"]} ou {"outputs": ["tradução A", "tradução B"]}
               (opcional: {"error": "mensagem"} para avisar um erro ao usuário)
      2) Texto puro: canal único → todo o texto impresso;
                     canal duplo → as duas traduções separadas por uma linha contendo só  ---

  Código de saída diferente de 0 = erro (as últimas linhas do stderr aparecem para o usuário).

Camadas leves de segurança: sem shell; ambiente limpo (nenhuma chave, token ou variável do app vai para o script);
o usuário confirma o arquivo vendo o caminho e o SHA-256 — se o arquivo mudar, o EGT para e pede nova confirmação;
tempo limite (o processo é encerrado) e limite de tamanho da saída.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

CONTRACT_VERSION = 1
MAX_OUTPUT = 1_000_000          # bytes lidos do stdout (acima disso: erro)
MAX_STDERR = 64_000
MAX_INPUT_CHARS = 5000
MAX_FILE = 256 * 1024 * 1024    # só para calcular o hash (ninguém escolhe um script de 256 MB… mas um .exe pode ser grande)
SEPARATOR = "---"
DEFAULT_TIMEOUT = 15.0

# variáveis que o script recebe (o resto do ambiente do app NÃO passa: chaves, EGT_TOKEN, LD_LIBRARY_PATH do PyInstaller…)
_ENV_KEEP = {
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "HOME",
    "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES",
    "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES", "PUBLIC", "USERNAME", "USER", "LOGNAME",
    "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS",
    "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "DISPLAY", "SHELL", "TERM",
}
_ENV_DENY_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL", "AUTH")


class ScriptError(Exception):
    """`code`: no_script | not_found | not_approved | hash_changed | no_runtime | unsupported | timeout | exit |
    bad_output | count | too_big | empty | script_error | start."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail

    def user_message(self) -> str:
        """Texto que vai para a interface (ela traduz pelo código entre colchetes)."""
        return f"Script [{self.code}]" + (f": {self.detail}" if self.detail else "")


@dataclass
class ScriptResult:
    outputs: list[str]
    ms: float = 0.0
    format: str = "json"          # json | text
    stderr: str = ""
    extra: dict = field(default_factory=dict)


# ------------------------------------------------------------------ arquivo / hash
def sha256_file(path: str | os.PathLike) -> str:
    h = hashlib.sha256()
    p = Path(path)
    if p.stat().st_size > MAX_FILE:
        raise ScriptError("too_big", "arquivo grande demais")
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_hash_cache: dict[str, tuple[tuple, str]] = {}
_hash_lock = threading.Lock()


def _stat_key(st: os.stat_result) -> tuple:
    return (st.st_size, st.st_mtime_ns, getattr(st, "st_ctime_ns", 0), getattr(st, "st_ino", 0))


def current_hash(path: str, fresh: bool = False) -> str:
    """SHA-256 com cache por (tamanho, mtime/ctime em ns, inode): não relê o arquivo inteiro a cada tradução.
    fresh=True relê sempre e atualiza o cache (usado na confirmação: reaprovar não mostra mais "alterado")."""
    st = os.stat(path)
    key = os.path.abspath(path)
    sk = _stat_key(st)
    if not fresh:
        with _hash_lock:
            hit = _hash_cache.get(key)
            if hit and hit[0] == sk:
                return hit[1]
    h = sha256_file(path)
    with _hash_lock:
        _hash_cache[key] = (sk, h)
    return h


# ------------------------------------------------------------------ como executar
RUNTIMES = {   # extensão → (nome amigável, candidatos [(executável, args antes do arquivo)])
    ".py": ("Python", "python"),
    ".pyw": ("Python", "python"),
    ".js": ("Node.js", "node"), ".mjs": ("Node.js", "node"), ".cjs": ("Node.js", "node"),
    ".ps1": ("PowerShell", "powershell"),
    ".bat": ("cmd", "cmd"), ".cmd": ("cmd", "cmd"),
    ".sh": ("bash", "bash"),
    ".rb": ("Ruby", "ruby"), ".php": ("PHP", "php"), ".lua": ("Lua", "lua"), ".pl": ("Perl", "perl"),
    ".exe": ("", "direct"),
}


def _which(name: str) -> Optional[str]:
    p = shutil.which(name)
    if not p:
        return None
    if getattr(sys, "frozen", False):          # nunca usa o próprio executável do app como "python"
        try:
            if os.path.samefile(p, sys.executable):
                return None
        except OSError:
            pass
    return p


def _python_cmd() -> Optional[list[str]]:
    if os.name == "nt":
        py = _which("py")
        if py:
            return [py, "-3"]
        for n in ("python", "python3"):
            p = _which(n)
            if p and "WindowsApps" not in p:      # o "python.exe" falso da Microsoft Store só abre a loja
                return [p]
        p = _which("python")
        return [p] if p else None
    for n in ("python3", "python"):
        p = _which(n)
        if p:
            return [p]
    return None


def build_command(path: str) -> tuple[list[str], str]:
    """(argv, nome do interpretador). Levanta ScriptError(no_runtime/unsupported). Nunca usa shell."""
    ext = Path(path).suffix.lower()
    kind = RUNTIMES.get(ext, (None, None))[1]
    label = RUNTIMES.get(ext, ("", ""))[0]
    if kind == "python":
        cmd = _python_cmd()
        if not cmd:
            raise ScriptError("no_runtime", "Python")
        return cmd + ["-X", "utf8", path], "Python"
    if kind == "node":
        p = _which("node")
        if not p:
            raise ScriptError("no_runtime", "Node.js")
        return [p, path], label
    if kind == "powershell":
        p = _which("powershell") or _which("pwsh") if os.name == "nt" else _which("pwsh")
        if not p:
            raise ScriptError("no_runtime", "PowerShell")
        return [p, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", path], "PowerShell"
    if kind == "cmd":
        if os.name != "nt":
            raise ScriptError("unsupported", ext + " (Windows)")
        return [os.environ.get("COMSPEC") or "cmd.exe", "/d", "/c", path], "cmd"
    if kind == "bash":
        p = _which("bash") or _which("sh")
        if not p:
            raise ScriptError("no_runtime", "bash")
        return [p, path], "bash"
    if kind in ("ruby", "php", "lua", "perl"):
        p = _which(kind)
        if not p:
            raise ScriptError("no_runtime", label)
        return [p, path], label
    if kind == "direct":
        return [path], "exe"
    # sem extensão conhecida: executável direto (Linux: chmod +x com #!; Windows: só .exe/.com)
    if os.name == "nt":
        if ext == ".com":
            return [path], "exe"
        raise ScriptError("unsupported", ext or "?")
    if os.access(path, os.X_OK):
        return [path], "exe"
    try:
        with open(path, "rb") as fh:
            head = fh.read(2)
    except OSError:
        head = b""
    raise ScriptError("unsupported", (ext or "?") + (" (chmod +x)" if head == b"#!" else ""))


def runtime_info(path: str) -> dict:
    try:
        cmd, label = build_command(path)
        return {"runtime": label, "runtime_found": True, "runtime_path": cmd[0] if label != "exe" else ""}
    except ScriptError as exc:
        return {"runtime": exc.detail, "runtime_found": False, "runtime_error": exc.code}


def clean_env() -> dict[str, str]:
    env = {}
    for k, v in os.environ.items():
        ku = k.upper()
        if ku not in _ENV_KEEP or any(w in ku for w in _ENV_DENY_WORDS):
            continue
        env[k] = v
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["EGT_SCRIPT_CONTRACT"] = str(CONTRACT_VERSION)
    return env


# ------------------------------------------------------------------ execução
def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            import signal
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:  # noqa: BLE001
        pass
    try:
        proc.kill()
    except Exception:  # noqa: BLE001
        pass


def _reader(stream, cap: int, buf: list, flag: list) -> None:
    total = 0
    read = getattr(stream, "read1", stream.read)     # read1: entrega o que já chegou (não espera 64 KB / o fim)
    try:
        while True:
            chunk = read(65536)
            if not chunk:
                break
            if total < cap:
                buf.append(chunk[: cap - total])
            total += len(chunk)
            if total > cap:
                flag[0] = True
    except Exception:  # noqa: BLE001
        pass


_JSON_START = re.compile(r'\{\s*"')
# caracteres de controle (menos \t \n \r) e os que invertem/isolam a direção do texto (U+202A–202E, U+2066–2069)
_UNSAFE_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def strip_unsafe(text: str) -> str:
    """Remove só controles e "overrides" de direção (ZWJ, ZWNJ, LRM e RLM ficam: árabe, hebraico e índico usam)."""
    return _UNSAFE_CHARS.sub("", text) if text else text


def looks_like_json(text: str) -> bool:
    """Só `{"…` conta como JSON (4.1 beta 2). Texto puro que começa com "{" — ex.: "{player} venceu" — continua texto."""
    return bool(_JSON_START.match(text))


def parse_output(raw: str, n: int) -> tuple[list[str], str]:
    """(saídas, formato). JSON {"outputs": [...]} ou texto puro (dual: separado por uma linha '---')."""
    outs, fmt = _parse_output(strip_unsafe(raw), n)
    return [strip_unsafe(o) for o in outs], fmt         # de novo: o JSON pode trazer "\u0000"/"\u202e" escapados


def _parse_output(raw: str, n: int) -> tuple[list[str], str]:
    text = raw.lstrip("\ufeff").strip()
    if not text:
        raise ScriptError("empty")
    if looks_like_json(text):
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ScriptError("bad_output", f"JSON inválido: {exc}"[:200]) from None
        if not isinstance(data, dict):
            raise ScriptError("bad_output", "JSON inválido")
        if isinstance(data, dict):
            if data.get("error"):
                raise ScriptError("script_error", str(data["error"])[:300])
            outs = data.get("outputs")
            if isinstance(outs, str):
                outs = [outs]
            if not isinstance(outs, list) or not all(isinstance(o, str) for o in outs):
                raise ScriptError("bad_output", '"outputs" deve ser uma lista de textos')
            if len(outs) != n:
                raise ScriptError("count", f"{len(outs)}/{n}")
            return [o.strip() for o in outs], "json"
    if n == 1:
        return [text], "text"
    parts, cur = [], []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.strip() == SEPARATOR:
            parts.append("\n".join(cur).strip())
            cur = []
        else:
            cur.append(line)
    parts.append("\n".join(cur).strip())
    if len(parts) != n:
        raise ScriptError("count", f"{len(parts)}/{n}")
    return parts, "text"


def execute(path: str, payload: dict, timeout: float = DEFAULT_TIMEOUT) -> tuple[str, str, float]:
    """Roda o arquivo UMA vez: JSON no stdin → (stdout, stderr, ms). Sem shell, ambiente limpo, tempo limite e limite
    de tamanho. Levanta ScriptError(not_found/no_runtime/unsupported/start/timeout/too_big/exit). Não confere o hash."""
    if not path or not os.path.isfile(path):
        raise ScriptError("not_found", os.path.basename(path or ""))
    path = os.path.abspath(path)                 # o processo roda na pasta do script: caminho relativo quebraria
    cmd, _label = build_command(path)
    data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    kw: dict = {}
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kw["start_new_session"] = True
    t0 = time.perf_counter()
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=os.path.dirname(os.path.abspath(path)) or None, env=clean_env(), shell=False, **kw)
    except FileNotFoundError as exc:
        raise ScriptError("no_runtime", os.path.basename(cmd[0])) from exc
    except OSError as exc:
        raise ScriptError("start", f"{type(exc).__name__}: {exc}"[:200]) from exc
    out_buf: list = []
    err_buf: list = []
    out_big, err_big = [False], [False]
    th = [threading.Thread(target=_reader, args=(proc.stdout, MAX_OUTPUT, out_buf, out_big), daemon=True),
          threading.Thread(target=_reader, args=(proc.stderr, MAX_STDERR, err_buf, err_big), daemon=True)]
    for t in th:
        t.start()
    def _feed():
        try:
            proc.stdin.write(data)
        except (BrokenPipeError, OSError, ValueError):
            pass                                     # o script não leu a entrada: tudo bem, vale o que ele imprimir
        try:
            proc.stdin.close()
        except (BrokenPipeError, OSError, ValueError):
            pass
    # 4.1 beta 2: a entrada vai numa thread — um script que não lê o stdin (com imagem grande em base64) não
    # trava mais antes do relógio do tempo limite começar.
    feeder = threading.Thread(target=_feed, daemon=True, name="egt-script-stdin")
    try:
        feeder.start()
        try:
            proc.wait(timeout=max(0.5, float(timeout)))
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            raise ScriptError("timeout", f"{float(timeout):g} s")
        for t in th:
            t.join(2.0)
    finally:
        if proc.poll() is None:
            _kill_tree(proc)
    ms = (time.perf_counter() - t0) * 1000
    stderr = b"".join(err_buf).decode("utf-8", "replace")
    if out_big[0]:
        raise ScriptError("too_big", f"> {MAX_OUTPUT // 1000} KB")
    if proc.returncode != 0:
        tail = " ".join(stderr.strip().splitlines()[-3:])[:300]
        raise ScriptError("exit", f"{proc.returncode}" + (f" — {tail}" if tail else ""))
    return b"".join(out_buf).decode("utf-8", "replace"), stderr[-2000:], ms


def run_script(path: str, inputs: list[str], src: str = "", tgt: str = "pt", timeout: float = DEFAULT_TIMEOUT,
               channels: Optional[list[str]] = None) -> ScriptResult:
    """Executa o script de TRADUÇÃO uma vez com 1 ou 2 entradas. Não confere o hash (veja ScriptRunner)."""
    if not inputs or len(inputs) > 2:
        raise ScriptError("count", str(len(inputs)))
    if not path or not os.path.isfile(path):
        raise ScriptError("not_found", os.path.basename(path or ""))
    payload = {"version": CONTRACT_VERSION, "mode": "dual" if len(inputs) == 2 else "single",
               "inputs": [str(x)[:MAX_INPUT_CHARS] for x in inputs], "source_lang": src or "auto",
               "target_lang": tgt, "channels": channels or (["a", "b"] if len(inputs) == 2 else ["uni"])}
    raw, stderr, ms = execute(path, payload, timeout)
    outs, fmt = parse_output(raw, len(inputs))
    return ScriptResult(outs, ms, fmt, stderr)


class ScriptRunner:
    """Liga o script às configurações: caminho, hash aprovado e tempo limite.

    `section` = "script" (script de tradução, 4.0.9) ou "ocr_script" (script de OCR, 4.1 beta) — cada um com o seu
    arquivo, a sua aprovação (SHA-256) e o seu tempo limite."""

    def __init__(self, settings, section: str = "script", default_timeout: float = DEFAULT_TIMEOUT):
        self.settings = settings
        self.section = section
        self.default_timeout = float(default_timeout)
        self._lock = threading.Lock()
        self.last_error: Optional[ScriptError] = None
        self.last_ok = 0.0
        self.runs = 0

    def _get(self, key: str, default=None):
        return self.settings.get(f"{self.section}.{key}", default)

    def active(self) -> bool:
        return bool(self._get("enabled", False))

    def path(self) -> str:
        return str(self._get("path", "") or "")

    def timeout(self) -> float:
        try:
            return float(self._get("timeout", self.default_timeout) or self.default_timeout)
        except (TypeError, ValueError):
            return self.default_timeout

    def check(self) -> str:
        """Confere arquivo + hash aprovado. Devolve o caminho. Levanta ScriptError."""
        path = self.path()
        if not path:
            raise ScriptError("no_script")
        if not os.path.isfile(path):
            raise ScriptError("not_found", os.path.basename(path))
        approved = str(self._get("sha256", "") or "")
        if not approved:
            raise ScriptError("not_approved")
        try:
            h = current_hash(path)
        except OSError as exc:
            raise ScriptError("not_found", type(exc).__name__) from exc
        if h != approved:
            raise ScriptError("hash_changed", h[:12])
        return path

    def run(self, inputs: list[str], src: str, tgt: str, channels: Optional[list[str]] = None) -> ScriptResult:
        """Script de tradução (seção "script")."""
        return self.guarded(lambda path: run_script(path, inputs, src, tgt, self.timeout(), channels))

    def guarded(self, fn):
        """Confere arquivo + hash e chama fn(caminho) um de cada vez, guardando o último erro/sucesso."""
        path = self.check()
        with self._lock:                         # um de cada vez (canal A e B chegam juntos numa só chamada)
            try:
                res = fn(path)
            except ScriptError as exc:
                self.last_error = exc
                raise
            self.last_error = None
            self.last_ok = time.time()
            self.runs += 1
            return res

    def info(self) -> dict:
        path = self.path()
        d = {"enabled": self.active(), "path": path, "name": os.path.basename(path) if path else "",
             "sha256": str(self._get("sha256", "") or ""), "exists": bool(path and os.path.isfile(path)),
             "timeout": self.timeout(), "runs": self.runs,
             "last_ok": self.last_ok, "error": self.last_error.code if self.last_error else "",
             "error_detail": self.last_error.detail if self.last_error else "", "current_sha256": "", "changed": False}
        if d["exists"]:
            try:
                d["current_sha256"] = current_hash(path)
                d["changed"] = bool(d["sha256"]) and d["current_sha256"] != d["sha256"]
                d["size"] = os.path.getsize(path)
            except (OSError, ScriptError):
                pass
            d.update(runtime_info(path))
        return d


def inspect(path: str) -> dict:
    """Dados para a confirmação (caminho, nome, tamanho, SHA-256, interpretador). Levanta ScriptError."""
    p = os.path.abspath(os.path.expanduser(path or ""))
    if not path or not os.path.isfile(p):
        raise ScriptError("not_found", os.path.basename(path or ""))
    d = {"path": p, "name": os.path.basename(p), "size": os.path.getsize(p), "sha256": current_hash(p, fresh=True)}
    d.update(runtime_info(p))
    return d
