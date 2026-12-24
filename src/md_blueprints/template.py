from __future__ import annotations

import difflib
import json
import re

from .schema import ValidationError, breaking_change


def as_text(value: object) -> str:
    """Render YAML booleans, nulls, and nested values as JSON text, never as Python reprs."""
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    if isinstance(value, (bool, dict, list)):
        # YAML dates have no JSON type; write them as they render outside a nested value.
        return json.dumps(value, default=str)
    return str(value)


class Template:
    _REFERENCE = re.compile(r"(?<!\\)\$\{([^}]+)\}")
    _UNTERMINATED = re.compile(r"(?<!\\)\$\{")

    @classmethod
    def render(cls, value: object, context: dict[str, object]) -> object:
        """Resolve ``${path}`` references. ``\\${`` stays literal.

        Substituted text is data, such as a branch name, a rendered share name, or a variable's value.
        It is escaped before the final unescape, so a ``${`` inside it is never resolved or rejected.
        """
        if isinstance(value, str):
            rendered = cls._REFERENCE.sub(
                lambda match: as_text(cls.lookup(match.group(1), context)).replace("${", r"\${"), value,
            )
            if cls._UNTERMINATED.search(rendered):
                raise ValidationError(
                    f"Unterminated template reference in {value!r}: close it with }}, "
                    r"or write \${ for a literal ${." + breaking_change("unterminated-template-reference")
                )
            return rendered.replace(r"\${", "${")
        if isinstance(value, list):
            return [cls.render(item, context) for item in value]
        if isinstance(value, dict):
            return {str(cls.render(key, context)): cls.render(item, context) for key, item in value.items()}
        return value

    @staticmethod
    def lookup(path: str, context: dict[str, object]) -> object:
        node: object = context
        segments = path.split(".")
        for index, segment in enumerate(segments):
            if isinstance(node, dict) and segment in node:
                node = node[segment]
                continue
            hint = ""
            if isinstance(node, dict):
                close = difflib.get_close_matches(segment, [str(key) for key in node], n=1)
                if close:
                    hint = f". Did you mean ${{{'.'.join([*segments[:index], close[0], *segments[index + 1:]])}}}?"
            raise ValidationError(f"Unknown template reference ${{{path}}}{hint}")
        return node
