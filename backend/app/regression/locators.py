"""Deterministic locator selection.

Given the evidence attached to a :class:`BugFinding`, this module picks the most
stable locator available, in the fixed priority order the specification
requires:

1. a stable test id (``data-testid``),
2. an accessible role together with its name,
3. an associated label,
4. a stable HTML element id,
5. a constrained CSS selector built from the recorded element token.

Two rules make this trustworthy:

* **Nothing is invented.** If the evidence does not contain enough to build one
  of the strategies above, the function returns ``None`` and the caller marks
  the finding *unsupported* rather than guessing a selector.
* **Positional selectors are rejected.** A recorded token like ``button:3``
  depends on document order and is exactly the kind of fragile selector the
  specification asks us to avoid, so it is never turned into a locator.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, TypeGuard, get_args

from ..detection.models import BugFinding
from .models import Locator, LocatorStrategy

#: A recorded element token: ``#id``, ``tag[role=x]``, ``tag[type=x]``, ``tag:index``.
_ROLE_TOKEN = re.compile(r"^([a-z0-9]+)\[role=([^\]]+)\]$")
_TYPE_TOKEN = re.compile(r"^([a-z0-9]+)\[type=([^\]]+)\]$")
_INDEX_TOKEN = re.compile(r"^([a-z0-9]+):(\d+)$")
_SIMPLE_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")

# Reject unknown roles before Playwright evaluates a locator. Fall back to a
# recorded label or ID when the page specifies a non-interactive role.
ControlRole = Literal[
    "button",
    "checkbox",
    "combobox",
    "gridcell",
    "link",
    "listbox",
    "menuitem",
    "menuitemcheckbox",
    "menuitemradio",
    "option",
    "radio",
    "searchbox",
    "slider",
    "spinbutton",
    "switch",
    "tab",
    "textbox",
    "treeitem",
]


def control_role(value: str) -> TypeGuard[ControlRole]:
    return value in get_args(ControlRole)


#: Input ``type`` values that can stand in for a field identity in a CSS selector.
_INPUT_TYPES = {
    "text",
    "email",
    "password",
    "search",
    "tel",
    "url",
    "number",
    "date",
    "checkbox",
    "radio",
    "submit",
    "reset",
    "file",
}


@dataclass
class LocatorChoice:
    """Result of locator selection: the locator plus why it was chosen."""

    locator: Locator | None
    reasons: list[str]


def id_selector(value: str) -> str:
    """Return a CSS ``#id`` selector, falling back to an attribute selector.

    Simple identifiers use the short form; anything unusual is expressed as an
    ``[id="..."]`` attribute selector so the value is never misinterpreted as
    selector syntax.
    """
    if _SIMPLE_ID.fullmatch(value):
        return f"#{value}"
    escaped = "".join(
        f"\\{ord(ch):x} "
        if ord(ch) < 32 or ord(ch) == 127
        else "\\" + ch
        if ch in {'"', "\\"}
        else ch
        for ch in value
    )
    return f'[id="{escaped}"]'


def type_selector(field: str) -> str | None:
    """Return a CSS selector for an input type such as ``email``, else ``None``."""
    if field in _INPUT_TYPES:
        return f'input[type="{field}"]'
    return None


def locator_from_token(token: str) -> Locator | None:
    """Turn a recorded element token into a locator, or ``None`` if fragile.

    ``#id`` -> element id, ``tag[role=x]`` -> role with no name, ``tag[type=x]``
    -> constrained CSS. ``tag:index`` is positional and therefore rejected.
    """
    token = (token or "").strip()
    if not token:
        return None
    if token.startswith("#"):
        value = token[1:]
        if value:
            return Locator(
                strategy=LocatorStrategy.element_id,
                value=value,
                note="recorded element id",
            )
        return None
    if (match := _ROLE_TOKEN.fullmatch(token)) and control_role(match.group(2)):
        role = match.group(2)
        return Locator(
            strategy=LocatorStrategy.role_name,
            value=role,
            note="recorded role token without an accessible name",
        )
    if match := _TYPE_TOKEN.fullmatch(token):
        tag, field_type = match.group(1), match.group(2)
        return Locator(
            strategy=LocatorStrategy.css,
            value=f'{tag}[type="{field_type}"]',
            note="recorded element type token",
        )
    if _INDEX_TOKEN.match(token):
        return None
    return None


def input_field_locator(field: str) -> Locator | None:
    """Locate a form field recorded as ``id`` or as an input ``type``."""
    field = (field or "").strip()
    if not field:
        return None
    css = type_selector(field)
    if css is not None:
        return Locator(
            strategy=LocatorStrategy.css,
            value=css,
            note="recorded input type",
        )
    if _SIMPLE_ID.match(field) or field:
        return Locator(
            strategy=LocatorStrategy.element_id,
            value=field,
            note="recorded field id",
        )
    return None


def _evidence_attributes(finding: BugFinding) -> dict[str, str]:
    """Collect the locator-relevant attributes from every evidence blob."""
    attributes: dict[str, str] = {}
    order = (
        "test_id",
        "role",
        "accessible_name",
        "name",
        "label",
        "id",
        "locator",
        "target",
    )
    for kind in order:
        for evidence in finding.evidence:
            value = evidence.data.get(kind)
            if isinstance(value, str) and value.strip():
                attributes.setdefault(kind, value.strip())
    return attributes


def select_locator(finding: BugFinding) -> LocatorChoice:
    """Pick the highest-priority locator the finding's evidence supports."""
    attributes = _evidence_attributes(finding)
    reasons: list[str] = []

    test_id = attributes.get("test_id", "")
    if test_id:
        return LocatorChoice(
            Locator(
                strategy=LocatorStrategy.test_id,
                value=test_id,
                note="stable data-testid",
            ),
            ["selected stable test id"],
        )

    role = attributes.get("role", "")
    name = attributes.get("accessible_name") or attributes.get("name") or ""
    if control_role(role) and name:
        return LocatorChoice(
            Locator(
                strategy=LocatorStrategy.role_name,
                value=role,
                name=name,
                note="accessible role and name",
            ),
            ["selected accessible role and name"],
        )

    label = attributes.get("label", "")
    if label:
        return LocatorChoice(
            Locator(
                strategy=LocatorStrategy.label,
                value=label,
                note="associated label",
            ),
            ["selected associated label"],
        )

    element_id = attributes.get("id", "")
    if not element_id:
        token = attributes.get("locator") or attributes.get("target") or ""
        if token.startswith("#"):
            element_id = token[1:]
    if element_id:
        return LocatorChoice(
            Locator(
                strategy=LocatorStrategy.element_id,
                value=element_id,
                note="stable element id",
            ),
            ["selected element id"],
        )

    token = attributes.get("locator") or attributes.get("target") or ""
    fallback = locator_from_token(token)
    if fallback is not None:
        return LocatorChoice(
            fallback,
            [f"fell back to {fallback.strategy.value} from the recorded token"],
        )

    if token:
        reasons.append(
            f"the recorded element token {token!r} is positional and cannot be "
            "used as a stable locator"
        )
    else:
        reasons.append(
            "the finding carries no test id, role, label, element id or stable token"
        )
    return LocatorChoice(None, reasons)


def human(locator: Locator) -> str:
    """A short, human-readable description of a locator for reports and titles."""
    if locator.strategy is LocatorStrategy.test_id:
        return f'test id "{locator.value}"'
    if locator.strategy is LocatorStrategy.role_name:
        return (
            f"role {locator.value!r} named {locator.name!r}"
            if locator.name
            else f"role {locator.value!r}"
        )
    if locator.strategy is LocatorStrategy.label:
        return f'label "{locator.value}"'
    if locator.strategy is LocatorStrategy.element_id:
        return f'element id "{locator.value}"'
    return f'selector "{locator.value}"'
