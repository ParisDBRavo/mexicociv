"""Static integrity tests for web/ HTML, ES module imports/exports, data hooks, and i18n coverage."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DATA = WEB / "data"


def strip_js_comments_and_strings(src: str) -> tuple[str, list[str]]:
    """Lexically scan JS source, returning (skeleton_code_with_spaces, errors).

    Handles // line comments, /* block comments */, 'single', "double", nested `template ${...}` literals,
    and /regex/ literals after operator/keyword tokens so bracket/brace/paren balance is exact.
    """
    out: list[str] = []
    errs: list[str] = []
    stack: list[tuple[str, int]] = []
    i, n = 0, len(src)
    line = 1
    prev_sig = "("  # tracks last non-space char to distinguish /regex/ from division

    REGEX_PREV = set("=(,[!:?&|;{}~+-*%^<>")

    while i < n:
        ch = src[i]
        if ch == "\n":
            line += 1
            out.append("\n")
            i += 1
            continue
        # Line comment
        if ch == "/" and i + 1 < n and src[i + 1] == "/":
            while i < n and src[i] != "\n":
                i += 1
            continue
        # Block comment
        if ch == "/" and i + 1 < n and src[i + 1] == "*":
            start_line = line
            i += 2
            while i + 1 < n and not (src[i] == "*" and src[i + 1] == "/"):
                if src[i] == "\n":
                    line += 1
                i += 1
            if i + 1 >= n:
                errs.append(f"unterminated /* comment starting at line {start_line}")
                break
            i += 2
            out.append(" ")
            continue
        # Single or double quoted string
        if ch in ("'", '"'):
            q = ch
            start_line = line
            i += 1
            while i < n and src[i] != q:
                if src[i] == "\\":
                    i += 2
                    continue
                if src[i] == "\n":
                    errs.append(f"unterminated {q} string at line {start_line}")
                    break
                i += 1
            i += 1
            out.append('""')
            prev_sig = '"'
            continue
        # Template literal
        if ch == "`":
            stack.append(("`", line))
            out.append(" ")
            i += 1
            while i < n:
                c2 = src[i]
                if c2 == "\n":
                    line += 1
                    i += 1
                    continue
                if c2 == "\\":
                    i += 2
                    continue
                if c2 == "`":
                    stack.pop()
                    i += 1
                    prev_sig = "`"
                    break
                if c2 == "$" and i + 1 < n and src[i + 1] == "{":
                    stack.append(("${", line))
                    out.append("(")
                    i += 2
                    prev_sig = "("
                    break
                i += 1
            else:
                errs.append(f"unterminated ` template starting at line {stack[-1][1]}")
            continue
        # Inside template expression ${ ... } closing }
        if ch == "}" and stack and stack[-1][0] == "${":
            stack.pop()
            out.append(")")
            i += 1
            # Resume scanning rest of template literal
            while i < n:
                c2 = src[i]
                if c2 == "\n":
                    line += 1
                    i += 1
                    continue
                if c2 == "\\":
                    i += 2
                    continue
                if c2 == "`":
                    stack.pop()
                    i += 1
                    prev_sig = "`"
                    break
                if c2 == "$" and i + 1 < n and src[i + 1] == "{":
                    stack.append(("${", line))
                    out.append("(")
                    i += 2
                    prev_sig = "("
                    break
                i += 1
            else:
                if stack and stack[-1][0] == "`":
                    errs.append(f"unterminated ` template starting at line {stack[-1][1]}")
            continue
        # Regex literal heuristic
        if ch == "/" and prev_sig in REGEX_PREV:
            # Make sure it looks like a regex on this line
            j = i + 1
            in_class = False
            ok = False
            while j < n and src[j] != "\n":
                cj = src[j]
                if cj == "\\":
                    j += 2
                    continue
                if cj == "[":
                    in_class = True
                elif cj == "]":
                    in_class = False
                elif cj == "/" and not in_class:
                    ok = True
                    j += 1
                    while j < n and src[j].isalpha():
                        j += 1
                    break
                j += 1
            if ok:
                i = j
                out.append(" ")
                prev_sig = "/"
                continue

        # Brackets
        if ch in "({[":
            stack.append((ch, line))
        elif ch in ")}]":
            want = {")": "(", "}": "{", "]": "["}[ch]
            if not stack or stack[-1][0] != want:
                errs.append(f"unmatched {ch!r} at line {line} (top={stack[-1] if stack else None})")
            else:
                stack.pop()

        out.append(ch)
        if not ch.isspace():
            if ch.isalnum() or ch in "_$":
                # check if keyword like `return` ends here
                prev_sig = "a"
                # `return /foo/` allows regex
                if len(out) >= 6 and "".join(out[-6:]) == "return":
                    prev_sig = "("
            else:
                prev_sig = ch
        i += 1

    for tok, ln in stack:
        errs.append(f"unclosed {tok!r} opened at line {ln}")
    return "".join(out), errs


def parse_exports(js_path: Path, cache: dict[Path, set[str]]) -> set[str]:
    if js_path in cache:
        return cache[js_path]
    names: set[str] = set()
    cache[js_path] = names
    src = js_path.read_text(encoding="utf-8")
    # export function / async function / class / const / let / var
    for m in re.finditer(r"\bexport\s+(?:async\s+)?(?:function\*?|class)\s+([A-Za-z_$][\w$]*)", src):
        names.add(m.group(1))
    for m in re.finditer(r"\bexport\s+(?:const|let|var)\s+([^;\n]+)", src):
        chunk = m.group(1).strip()
        if chunk.startswith("{") or chunk.startswith("["):
            lhs = chunk.split("=", 1)[0]
            for idm in re.finditer(r"([A-Za-z_$][\w$]*)", lhs):
                names.add(idm.group(1))
        else:
            # Handle multiple comma-separated declarations: export const W = 1920, H = 1080
            depth = 0
            cur: list[str] = []
            parts: list[str] = []
            for ch in chunk:
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    depth = max(0, depth - 1)
                if ch == "," and depth == 0:
                    parts.append("".join(cur))
                    cur = []
                else:
                    cur.append(ch)
            if cur:
                parts.append("".join(cur))
            for part in parts:
                idm = re.match(r"\s*([A-Za-z_$][\w$]*)", part)
                if idm:
                    names.add(idm.group(1))
    if re.search(r"\bexport\s+default\b", src):
        names.add("default")
    # export { a, b as c } [from "./other.js"]
    for m in re.finditer(r"\bexport\s*\{([^}]+)\}(?:\s*from\s*['\"]([^'\"]+)['\"])?", src):
        for spec in m.group(1).split(","):
            spec = spec.strip()
            if not spec:
                continue
            parts = re.split(r"\s+as\s+", spec)
            names.add(parts[-1].strip())
    # export * from "./other.js"
    for m in re.finditer(r"\bexport\s*\*\s*from\s*['\"]([^'\"]+)['\"]", src):
        target = (js_path.parent / m.group(1)).resolve()
        if target.exists():
            names |= parse_exports(target, cache)
    return names


class WebIntegrityTest(unittest.TestCase):
    def test_all_js_files_have_balanced_syntax_and_valid_imports(self):
        js_files = sorted(WEB.rglob("*.js"))
        self.assertGreaterEqual(len(js_files), 50)
        export_cache: dict[Path, set[str]] = {}
        import_re = re.compile(
            r"""\bimport\s+(?:([\w$]+)\s*,?\s*)?(?:\*\s+as\s+[\w$]+\s*)?(?:\{([^}]+)\}\s*)?from\s*['"]([^'"]+)['"]""",
            re.MULTILINE,
        )
        side_effect_re = re.compile(r"""\bimport\s*['"]([^'"]+)['"]""")

        for f in js_files:
            src = f.read_text(encoding="utf-8")
            _, errs = strip_js_comments_and_strings(src)
            self.assertEqual(errs, [], f"{f.relative_to(ROOT)}: {errs}")

            for m in side_effect_re.finditer(src):
                spec = m.group(1)
                if spec.startswith("."):
                    target = (f.parent / spec).resolve()
                    self.assertTrue(target.exists(), f"{f.relative_to(ROOT)} imports missing {spec}")

            for m in import_re.finditer(src):
                default_imp, named_imp, spec = m.group(1), m.group(2), m.group(3)
                self.assertTrue(spec.startswith("."), f"{f.relative_to(ROOT)} uses non-relative import {spec}")
                target = (f.parent / spec).resolve()
                self.assertTrue(target.exists(), f"{f.relative_to(ROOT)} imports missing {spec}")
                exported = parse_exports(target, export_cache)
                if default_imp:
                    self.assertIn("default", exported, f"{f.relative_to(ROOT)}: {spec} has no default export")
                if named_imp:
                    for item in named_imp.split(","):
                        item = item.strip()
                        if not item:
                            continue
                        orig = re.split(r"\s+as\s+", item)[0].strip()
                        self.assertIn(
                            orig, exported,
                            f"{f.relative_to(ROOT)} imports {orig!r} from {spec}, which exports {sorted(exported)}",
                        )

    def test_i18n_covers_all_built_metadata(self):
        i18n_src = (WEB / "js" / "i18n.js").read_text(encoding="utf-8")
        nation = json.loads((DATA / "nation.json").read_text(encoding="utf-8"))
        lenses = json.loads((DATA / "lenses.json").read_text(encoding="utf-8"))
        resources = json.loads((DATA / "resources.json").read_text(encoding="utf-8"))

        for y in nation["yields"]:
            self.assertRegex(i18n_src, rf"\b{re.escape(y['key'])}\s*:", f"missing yield {y['key']} in i18n.js")
        for ind in nation["industries"]:
            self.assertRegex(i18n_src, rf"\b{re.escape(ind)}\s*:", f"missing industry {ind} in i18n.js")
        for g in lenses["groups"]:
            self.assertRegex(i18n_src, rf"\b{re.escape(g['id'])}\s*:", f"missing lens group {g['id']} in i18n.js")
        for l in lenses["lenses"]:
            self.assertRegex(i18n_src, rf"\b{re.escape(l['id'])}\s*:", f"missing lens {l['id']} in i18n.js")
            for c in l.get("categories") or []:
                self.assertRegex(i18n_src, rf"\b{re.escape(c['id'])}\s*:", f"missing category {c['id']} in i18n.js")
        for rt in resources["types"]:
            self.assertRegex(i18n_src, rf"\b{re.escape(rt['id'])}\s*:", f"missing resource {rt['id']} in i18n.js")

    def test_index_html_and_data_files_match_js_loaders(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        for dom_id in ("topbar", "btn-lang", "btn-lenses", "btn-res", "btn-pedia", "btn-share", "btn-help", "map", "minimap"):
            self.assertIn(f'id="{dom_id}"', html)
        self.assertIn("mexicociv", html.lower())

        # Every literal app.loadData("foo") must have web/data/foo.json built
        for f in WEB.rglob("*.js"):
            src = f.read_text(encoding="utf-8")
            for m in re.finditer(r"""loadData\(\s*['"]([a-z_]+)['"]\s*\)""", src):
                name = m.group(1)
                self.assertTrue((DATA / f"{name}.json").exists(), f"{f.name} loads missing data/{name}.json")


if __name__ == "__main__":
    unittest.main()
