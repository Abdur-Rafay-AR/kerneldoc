"""Pure-stdlib PEP 440 version parsing and specifier matching.

Avoids requiring `packaging` so Notebook Env Doctor has zero third-party
dependencies and can inspect any Python environment safely.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Tuple

_VERSION_RE = re.compile(
    r"""
    ^\s*
    v?
    (?:(?P<epoch>[0-9]+)!)?
    (?P<release>[0-9]+(?:\.[0-9]+)*)
    (?P<pre>[-_.]?(?P<pre_l>a|alpha|b|beta|c|rc|pre|preview)[-_.]?(?P<pre_n>[0-9]+)?)?
    (?P<post>(?:-(?P<post_n1>[0-9]+))|(?:[-_.]?(?P<post_l>post|rev|r)[-_.]?(?P<post_n2>[0-9]+)?))?
    (?P<dev>[-_.]?dev[-_.]?(?P<dev_n>[0-9]+)?)?
    (?:\+(?P<local>[a-z0-9]+(?:[-_.][a-z0-9]+)*))?
    \s*$
    """,
    re.VERBOSE | re.IGNORECASE,
)

_SPEC_ITEM_RE = re.compile(
    r"^\s*(?P<op>===|==|~=|!=|<=|>=|<|>)\s*(?P<ver>[^\s,;]+)\s*$"
)

_PRE_MAP = {
    "a": "a",
    "alpha": "a",
    "b": "b",
    "beta": "b",
    "c": "rc",
    "rc": "rc",
    "pre": "rc",
    "preview": "rc",
}

_NORMALIZE_RE = re.compile(r"[-_.]+")


def normalize_name(name: str) -> str:
    """Normalize a Python distribution name per PEP 503."""
    return _NORMALIZE_RE.sub("-", name).lower().strip("-")


@dataclass(frozen=True)
class ParsedVersion:
    """Structured representation of a PEP 440 version for comparison."""

    raw: str
    epoch: int
    release: Tuple[int, ...]
    pre: Optional[Tuple[str, int]]
    post: Optional[int]
    dev: Optional[int]
    local: Optional[str]

    @classmethod
    def parse(cls, version_str: str) -> "ParsedVersion":
        match = _VERSION_RE.match(version_str.strip())
        if not match:
            raise ValueError(f"Invalid version string: {version_str!r}")

        epoch = int(match.group("epoch") or 0)
        release = tuple(int(p) for p in match.group("release").split("."))

        pre = None
        if match.group("pre"):
            pre_l = _PRE_MAP[match.group("pre_l").lower()]
            pre_n = int(match.group("pre_n") or 0)
            pre = (pre_l, pre_n)

        post = None
        if match.group("post"):
            post_num = match.group("post_n1") or match.group("post_n2") or "0"
            post = int(post_num)

        dev = None
        if match.group("dev"):
            dev = int(match.group("dev_n") or 0)

        local = match.group("local")
        return cls(
            raw=version_str.strip(),
            epoch=epoch,
            release=release,
            pre=pre,
            post=post,
            dev=dev,
            local=local.lower() if local else None,
        )

    def _cmp_key(self) -> Tuple:
        """PEP 440 ordering key (excluding local version for specifier matching)."""
        # Strip trailing zeros from release tuple for PEP 440 equality/comparison
        rel = list(self.release)
        while len(rel) > 1 and rel[-1] == 0:
            rel.pop()
        release_key = tuple(rel)

        # PEP 440 precedence within a release:
        # dev < pre < final < post
        if self.pre is None and self.post is None and self.dev is not None:
            pre_key = (-1, "", 0)
        elif self.pre is not None:
            pre_rank = {"a": 0, "b": 1, "rc": 2}[self.pre[0]]
            pre_key = (0, pre_rank, self.pre[1])
        else:
            pre_key = (1, 0, 0)

        post_key = (1, self.post) if self.post is not None else (0, 0)
        # dev attached to a pre/post sorts before the non-dev counterpart
        dev_key = (0, self.dev) if self.dev is not None else (1, 0)

        return (self.epoch, release_key, pre_key, post_key, dev_key)

    @property
    def is_prerelease(self) -> bool:
        return self.pre is not None or self.dev is not None

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ParsedVersion):
            return NotImplemented
        return self._cmp_key() == other._cmp_key()

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, ParsedVersion):
            return NotImplemented
        return self._cmp_key() < other._cmp_key()

    def __le__(self, other: object) -> bool:
        if not isinstance(other, ParsedVersion):
            return NotImplemented
        return self._cmp_key() <= other._cmp_key()

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, ParsedVersion):
            return NotImplemented
        return self._cmp_key() > other._cmp_key()

    def __ge__(self, other: object) -> bool:
        if not isinstance(other, ParsedVersion):
            return NotImplemented
        return self._cmp_key() >= other._cmp_key()


def _pad_release(release: Tuple[int, ...], length: int) -> Tuple[int, ...]:
    if len(release) >= length:
        return release
    return release + (0,) * (length - len(release))


def _match_wildcard(ver: ParsedVersion, pattern: str, negate: bool) -> bool:
    if not pattern.endswith(".*"):
        raise ValueError(f"Expected wildcard pattern, got {pattern!r}")
    prefix_ver = ParsedVersion.parse(pattern[:-2])
    same_epoch = ver.epoch == prefix_ver.epoch
    padded = _pad_release(ver.release, len(prefix_ver.release))
    matched = same_epoch and padded[: len(prefix_ver.release)] == prefix_ver.release
    return (not matched) if negate else matched


def matches_single_spec(version_str: str, spec_item: str) -> bool:
    """Check whether `version_str` satisfies a single specifier like '>=2.0'."""
    match = _SPEC_ITEM_RE.match(spec_item)
    if not match:
        raise ValueError(f"Unsupported version specifier: {spec_item!r}")

    op = match.group("op")
    target_raw = match.group("ver")
    ver = ParsedVersion.parse(version_str)

    if op in ("==", "!=") and target_raw.endswith(".*"):
        return _match_wildcard(ver, target_raw, negate=(op == "!="))

    if op == "===":
        return ver.raw == target_raw

    target = ParsedVersion.parse(target_raw)

    if op == "==":
        return ver == target
    if op == "!=":
        return ver != target
    if op == ">=":
        return ver >= target
    if op == "<=":
        return ver <= target
    if op == ">":
        return ver > target
    if op == "<":
        return ver < target
    if op == "~=":
        if len(target.release) < 2:
            raise ValueError(f"~= requires at least two release segments: {spec_item!r}")
        if ver < target:
            return False
        prefix = ".".join(str(x) for x in target.release[:-1]) + ".*"
        return _match_wildcard(ver, prefix, negate=False)

    raise ValueError(f"Unknown operator: {op!r}")


def matches_specifier(version_str: str, specifier: str) -> bool:
    """Check whether `version_str` satisfies a comma-separated PEP 440 specifier."""
    spec = specifier.strip()
    if not spec:
        return True

    # Strip surrounding parentheses if present (common in Requires-Dist)
    if spec.startswith("(") and spec.endswith(")"):
        spec = spec[1:-1].strip()

    clauses = [part.strip() for part in spec.split(",") if part.strip()]
    try:
        return all(matches_single_spec(version_str, clause) for clause in clauses)
    except ValueError:
        return False
