"""Persistent AlgoBridge preferences and read-only discovery of visible Codex models."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading

from ab_lock import exclusive
from ab_runtime import read_json
from ab_solvers import SLOTS, solver_env

MODES = ("auto", "confirm", "manual")
DEFAULTS = {"count": 2, "model": "auto", "mode": "auto"}


def settings_path():
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    if not home.is_absolute():
        raise ValueError("CODEX_HOME must be absolute")
    path = home.resolve() / "algobridge" / "settings.json"
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("unexpected AlgoBridge settings path")
    return path


def valid_model(model):
    return isinstance(model, str) and bool(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}", model))


def validate(config):
    if not isinstance(config, dict) or config.keys() != DEFAULTS.keys():
        raise ValueError("invalid AlgoBridge settings, use settings reset")
    if type(config["count"]) is not int or not 1 <= config["count"] <= len(SLOTS):
        raise ValueError(f"count must be 1..{len(SLOTS)}")
    if not valid_model(config["model"]):
        raise ValueError("use a Codex model ID or auto")
    if config["mode"] not in MODES:
        raise ValueError("mode must be auto, confirm or manual")
    return config


def read(path):
    if not path.exists():
        return DEFAULTS.copy()
    config = read_json(path)
    if isinstance(config, dict) and config.keys() == {"count", "model"}:
        config["mode"] = DEFAULTS["mode"]
    return validate(config)


def effective(count=None, model=None, mode=None):
    config = read(settings_path())
    if count is not None:
        config["count"] = count
    if model is not None:
        config["model"] = model
    if mode is not None:
        config["mode"] = mode
    return validate(config)


def catalog(request):
    """Read picker-visible model slugs, including paginated catalogs. Never send a turn."""
    cursor, seen, models = None, set(), {}
    while True:
        params = {"limit": 100, "includeHidden": False}
        if cursor:
            params["cursor"] = cursor
        page = request("model/list", params)
        for item in page["data"]:
            slug = item.get("model") or item.get("id")
            if not item.get("hidden") and valid_model(slug) and slug != "auto":
                models[slug] = dict(id=slug, name=item.get("displayName") or slug,
                                    default=bool(item.get("isDefault")))
        cursor = page.get("nextCursor")
        if not cursor:
            break
        if cursor in seen or len(seen) >= 100:
            raise ValueError("invalid model catalog pagination")
        seen.add(cursor)
    if not models:
        raise ValueError("no visible Codex models, check the CLI login")
    return list(models.values())


def list_models():
    exe = shutil.which("codex")
    if not exe:
        raise ValueError("Codex CLI is required to query models")
    with tempfile.TemporaryDirectory(prefix="ab-models-") as tmp, subprocess.Popen(
            [exe, "app-server"], cwd=tmp, env=solver_env(), encoding="utf-8",
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        timer = threading.Timer(25, proc.kill)
        timer.start()
        seq = 0

        def request(method, params):
            nonlocal seq
            seq += 1
            msg = dict(id=seq, method=method, params=params)
            print(json.dumps(msg), file=proc.stdin, flush=True)
            for line in proc.stdout:
                result = json.loads(line)
                if result.get("id") == seq and "method" not in result:
                    if "error" in result:
                        raise ValueError("Codex could not list models, check login and CLI version")
                    return result["result"]
            raise ValueError("Codex model query timed out or stopped")

        try:
            request("initialize", {"clientInfo": {"name": "algobridge-settings", "version": "1.0"}})
            print('{"method":"initialized"}', file=proc.stdin, flush=True)
            return catalog(request)
        finally:
            timer.cancel()
            proc.stdin.close()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def require_available(model):
    if model != "auto" and not any(row["id"] == model for row in list_models()):
        raise ValueError("model unavailable, use settings models to choose a visible ID or auto")


def update(count=None, model=None, reset=False, *, mode=None):
    if not reset and count is None and model is None and mode is None:
        raise ValueError("settings set needs --count, --model or --mode")
    if model is not None:
        validate(dict(DEFAULTS, model=model))
        require_available(model)
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with exclusive(path.with_suffix(".lock")):
        config = DEFAULTS.copy() if reset else effective(count, model, mode)
        # Older versions accept exactly two keys. Keep the default and reset readable there.
        if config["mode"] == DEFAULTS["mode"]:
            del config["mode"]
        temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        tmp = Path(temp.name)
        try:
            with temp:
                temp.write((json.dumps(config, indent=2) + "\n").encode())
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
        return read(path)


def options(subs):
    settings = subs.add_parser("settings", help="view or change your AlgoBridge solver defaults")
    commands = settings.add_subparsers(dest="command")
    commands.add_parser("show", help="show user defaults without starting Codex")
    commands.add_parser("models", help="list visible Codex models without sending a prompt")
    commands.add_parser("reset", help="restore automatic solving, two solvers and the Codex CLI default model")
    change = commands.add_parser("set", help="save only specified fields")
    change.add_argument("--count", type=int)
    change.add_argument("--model")
    change.add_argument("--mode", choices=MODES, help="default solver workflow")


def handle(args):
    if args.command == "models":
        return dict(models=list_models(), automatic="auto", calls=0)
    if args.command == "reset":
        config = update(reset=True)
    elif args.command == "set":
        config = update(args.count, args.model, mode=args.mode)
    else:
        config = effective()
    return dict(settings=config, path=str(settings_path()), saved=settings_path().exists(),
                min_count=1, max_count=len(SLOTS), modes=MODES, calls=0)
