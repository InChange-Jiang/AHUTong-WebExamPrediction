"""Read the current semester out of the course-table page.

The live page declares `var currentSemester = {...}` as a JS object literal with single-quoted
keys; two JSON forms have been seen in older deployments and stay supported.
"""
import json
import re


def balanced_object(text, start):
    """The object literal beginning at text[start] == '{', honouring quoted strings."""
    depth, quote, escaped = 0, "", False
    for index in range(start, len(text)):
        char = text[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
            continue
        if char in "'\"":
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def object_fields(obj_text):
    """Top-level `key: value` pairs of a JS object literal, one level deep."""
    fields = {}
    depth, quote, escaped = 0, "", False
    key, begin = None, 1
    for index in range(1, len(obj_text) - 1):
        char = obj_text[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
        elif char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
        elif char == ":" and depth == 0 and key is None:
            key = obj_text[begin:index].strip().strip("'\"")
            begin = index + 1
        elif char == "," and depth == 0:
            if key is not None:
                fields[key] = obj_text[begin:index].strip().strip("'\"")
            key, begin = None, index + 1
    if key is not None:
        fields[key] = obj_text[begin:len(obj_text) - 1].strip().strip("'\"")
    return fields


def extract_semester(html):
    """{"id": int, "name": str} of the current semester, or None when the page has changed."""
    match = re.search(r"currentSemester\s*=\s*\{", html)
    if match:
        obj_text = balanced_object(html, match.end() - 1)
        if obj_text:
            fields = object_fields(obj_text)
            if fields.get("id", "").isdigit() and fields.get("name"):
                return {"id": int(fields["id"]), "name": fields["name"]}
    match = re.search(r"(?:var|let|const)\s+currentSemester\s*=\s*(\{.*?\}|JSON\.parse\(.*?\))\s*;",
                      html, re.S)
    if match:
        text = match.group(1)
        if text.startswith("JSON.parse("):
            inner = re.search(r"'([^']*)'", text)
            text = inner.group(1).replace('\\"', '"') if inner else ""
        try:
            parsed = json.loads(text)
            if parsed.get("id") and parsed.get("name"):
                return {"id": int(parsed["id"]), "name": str(parsed["name"])}
        except (ValueError, AttributeError, TypeError):
            pass
    literal = re.search(r"\bsemesterId\s*=\s*(\d+)\s*;", html)
    if literal:
        return {"id": int(literal.group(1)), "name": ""}
    return None
