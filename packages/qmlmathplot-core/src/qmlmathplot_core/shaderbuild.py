"""Shader resources: load GLSL once, substitute placeholders, validate.

A library is bound to one package's ``shaders`` resource directory (for example
``qmlmathplot.shaders``). ``render`` refuses to return a source with an unresolved
placeholder: a missing substitution used to surface only as a cryptic qsb parse error.
"""
from __future__ import annotations

import re
from functools import lru_cache
from importlib.resources import files

__all__ = ["ShaderLibrary", "bind"]

_INCLUDE = re.compile(r"@INCLUDE:([A-Za-z0-9_./-]+)@")
_PLACEHOLDER = re.compile(r"@([A-Z][A-Z0-9_]*)@")


class ShaderLibrary:
    """Assembled shader sources from one resource package."""

    def __init__(self, package: str) -> None:
        self.package = package
        self._root = files(package)
        self._source = lru_cache(maxsize=None)(self._read_source)
        self._render = lru_cache(maxsize=None)(self._render_source)

    def _read_source(self, name: str) -> str:
        return (self._root / name).read_text(encoding="utf-8")

    def shader_source(self, name: str) -> str:
        """The raw shader text (cached; files are read once per process)."""
        return self._source(name)

    def _expand_includes(self, text: str, stack: tuple[str, ...] = ()) -> str:
        def replace(match: re.Match[str]) -> str:
            included = match.group(1)
            if included in stack:  # pragma: no cover - defensive
                chain = " -> ".join((*stack, included))
                raise ValueError(f"shader include cycle: {chain}")
            return self._expand_includes(
                self.shader_source(included).rstrip("\n"), (*stack, included)
            )

        return _INCLUDE.sub(replace, text)

    def _render_source(self, name: str, values: tuple[tuple[str, object], ...]) -> str:
        text = self._expand_includes(self.shader_source(name), (name,))
        if "@INCLUDE:" in text:
            raise ValueError(f"{name}: unresolved shader include")
        for key, value in values:
            text = text.replace(f"@{key}@", str(value))
        leftover = sorted(set(_PLACEHOLDER.findall(text)))
        if leftover:
            raise ValueError(f"{name}: unresolved shader placeholders {leftover}")
        return text

    def render(self, name: str, /, **values: object) -> str:
        """Expand includes, substitute ``@NAME@`` placeholders, and fail if any remain."""
        return self._render(name, tuple(sorted(values.items())))


@lru_cache(maxsize=None)
def bind(package: str) -> ShaderLibrary:
    """Return the cached shader library for a resource package such as ``pkg.shaders``."""
    return ShaderLibrary(package)
