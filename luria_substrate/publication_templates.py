"""Strict, escaped rendering over a caller-supplied presentation snapshot.

Template role names describe interfaces, not package filenames. Files are
trusted local presentation code; native record values are data.
"""
from copy import deepcopy
import hashlib
from html import escape
import json
from pathlib import Path
from string import Template
import tomllib
from types import MappingProxyType


class HTML(str):
    """Trusted already-escaped presentation fragment, not journal content."""


EMPTY = HTML("")


def join_html(items):
    result = list(items)
    if not all(isinstance(item, HTML) for item in result):
        raise TypeError("HTML composition requires rendered fragments")
    return HTML("".join(result))


def output_name(name):
    if (type(name) is not str or not name or name in (".", "..", "manifest.json")
            or Path(name).name != name or any(c in name for c in "/\\\0")
            or any(ord(c) < 32 for c in name)):
        raise ValueError("publication output must be a flat safe filename")
    return name


def _bytes(root, name):
    if type(name) is not str or not name or Path(name).is_absolute() or "\\" in name:
        raise ValueError("presentation resource must be a relative path")
    path = root / name
    if ".." in Path(name).parts or not path.resolve().is_relative_to(root):
        raise ValueError("presentation resource escapes config root")
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"missing regular presentation resource: {name}")
    return path.read_bytes()


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


class Presentation:
    """One in-memory snapshot; no global cache or implicit package resources.

    The mapping is a trusted external input. Resolve resources once and use
    those exact bytes for rendering, delivery, and provenance. All mapped
    resources (even unused roles) are included in the presentation digest.
    """
    def __init__(self, mapping, *, root, overrides=()):
        config = deepcopy(mapping)
        if type(config) is not dict or not config.keys() <= {"version", "templates", "assets", "site", "publications"} or type(config.get("version")) is not int or config["version"] != 1:
            raise ValueError("unsupported presentation configuration")
        root = Path(root).resolve()
        if not root.is_dir():
            raise ValueError("presentation root must be a directory")
        config.setdefault("templates", {})
        config.setdefault("assets", {})
        config.setdefault("publications", {})
        for key in ("templates", "assets"):
            if type(config[key]) is not dict or any(type(k) is not str or not k.strip() or type(v) is not str for k,v in config[key].items()):
                raise ValueError(f"invalid {key} mapping")
        if type(config["publications"]) is not dict:
            raise ValueError("invalid publication bindings")
        for code, binding in config["publications"].items():
            if type(code) is not str or not code.strip() or type(binding) is not dict or not binding.keys() <= {"text", "html", "role"} or any(type(v) is not str or not v.strip() for v in binding.values()):
                raise ValueError("invalid standalone publication binding")
            if "role" in binding and binding["role"] not in config["templates"]:
                raise ValueError("unmapped standalone template role")
            names = [output_name(binding[k]) for k in ("text", "html") if k in binding]
            if len(set(names)) != len(names):
                raise ValueError("conflicting standalone output")
        # Reject non-JSON TOML types before any render.
        json.dumps(config, allow_nan=False)
        seen = set()
        for override in overrides:
            role, sep, path = override.partition("=")
            if not sep or role not in config["templates"] or role in seen:
                raise ValueError(f"unknown or repeated template override: {override}")
            config["templates"][role] = path
            seen.add(role)
        for key in config["assets"]:
            output_name(key)
        # All mapped input bytes are snapshotted at construction. Read the
        # same resolved pathname just once even if multiple roles share it.
        raw = {}
        def load(path):
            if path not in raw:
                raw[path] = _bytes(root, path)
            return raw[path]
        self._templates = MappingProxyType({role: Template(load(path).decode("utf-8"))
                                             for role,path in config["templates"].items()})
        self._assets = MappingProxyType({name: load(path) for name,path in config["assets"].items()})
        self._config = config
        self._hashes = {path: _hash(data) for path,data in sorted(raw.items())}

    @classmethod
    def load(cls, path, *, overrides=()):
        path = Path(path).resolve()
        return cls(tomllib.loads(path.read_text(encoding="utf-8")), root=path.parent, overrides=overrides)

    @property
    def config(self):
        return deepcopy(self._config)

    @property
    def assets(self):
        return dict(self._assets)

    @property
    def hashes(self):
        return dict(self._hashes)

    def metadata(self):
        value = {"configuration": self.config, "resources": self.hashes}
        value["digest"] = _hash(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                          ensure_ascii=True, allow_nan=False).encode("ascii"))
        return value

    def render(self, role, /, **values):
        if role not in self._templates:
            raise ValueError(f"unmapped template role: {role}")
        return HTML(self._templates[role].substitute({
            key: value if isinstance(value, HTML) else escape(str(value), quote=True)
            for key, value in values.items()
        }))
