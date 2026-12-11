"""Small, strict, dependency-free HTML templates for the publication layer.

Repository-controlled templates are trusted presentation code. Values are
escaped by default; only explicit HTML fragments from the safe renderer or
another template may bypass escaping. Never wrap raw journal text in HTML.
"""
from functools import lru_cache
from html import escape
from importlib.resources import files
from string import Template


class HTML(str):
    """Trusted, already-escaped presentation fragment, not journal content."""


EMPTY = HTML("")


@lru_cache(maxsize=None)
def template(name):
    return Template(asset(name))


def asset(name):
    return files("luria_substrate").joinpath("publication_templates", name).read_text(encoding="utf-8")


def render(template_name, /, **values):
    return HTML(template(template_name).substitute({
        key: value if isinstance(value, HTML) else escape(str(value), quote=True)
        for key, value in values.items()
    }))


def join_html(items):
    result = list(items)
    if not all(isinstance(item, HTML) for item in result):
        raise TypeError("HTML composition requires rendered fragments")
    return HTML("".join(result))
