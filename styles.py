"""Resolve core EPUB styles without a browser or Calibre's Stylizer."""

from functools import lru_cache

import tinycss2 as css

from vendor import cssselect2
from vendor.kfxgen.converter import _css_size_px

INHERITED = frozenset("""
    color font-family font-weight font-style font-variant text-align white-space
    text-decoration text-transform letter-spacing direction writing-mode text-indent
""".split())


@lru_cache(maxsize=2048)
def declarations(text):
    values = []
    for prop in css.parse_declaration_list(text, skip_comments=True, skip_whitespace=True):
        if prop.type != "declaration":
            continue
        key = prop.lower_name
        value = css.serialize(prop.value).strip()
        if key in {"margin", "padding"}:
            parts = value.split()
            if 1 <= len(parts) <= 4:
                sides = parts * 4 if len(parts) < 3 else parts + parts[1:2]
                for side, size in zip(("top", "right", "bottom", "left"), sides):
                    values.append((key + "-" + side, size, prop.important))
                continue
        values.append((key, value, prop.important))
    return values


@lru_cache(maxsize=16)
def compile_rules(sheets):
    matcher = cssselect2.Matcher()
    warnings = set()
    for source in sheets:
        for rule in css.parse_stylesheet(source, skip_comments=True, skip_whitespace=True):
            if rule.type != "qualified-rule":
                if rule.type == "at-rule" and rule.lower_at_keyword in {"font-face", "media", "import"}:
                    warnings.add("未应用 @" + rule.lower_at_keyword)
                continue
            props = declarations(css.serialize(rule.content))
            try:
                selectors = cssselect2.compile_selector_list(rule.prelude)
            except (cssselect2.SelectorError, NotImplementedError):
                warnings.add("跳过无法解析的 CSS 选择器")
                continue
            for selector in selectors:
                if selector.pseudo_element is None:
                    matcher.add_selector(selector, props)
                else:
                    warnings.add("未应用 CSS 伪元素")
    return matcher, warnings


def resolve_styles(root, sheets, warnings):
    """Return a lookup function for the writer's block and inline styles."""
    matcher, messages = compile_rules(tuple(sheets))
    warnings.update(messages)
    computed = {}
    for node in cssselect2.ElementWrapper.from_xml_root(root).iter_subtree():
        elem = node.etree_element
        parent = computed.get(elem.getparent(), {})
        own, important = {}, {}
        groups = [m[3] for m in matcher.match(node)]
        if elem.get("style"):
            groups.append(declarations(elem.get("style")))
        for group in groups:
            for name, value, priority in group:
                (important if priority else own)[name] = value
        own.update(important)
        tag = node.local_name
        if tag in {"b", "strong", "th", "h1", "h2", "h3", "h4", "h5", "h6"}:
            own.setdefault("font-weight", "bold")
        if tag in {"em", "i"}:
            own.setdefault("font-style", "italic")
        if tag in {"sup", "sub", "small"}:
            own.setdefault("font-size", "smaller")
        if tag == "pre":
            own.setdefault("white-space", "pre")
        if tag == "img":
            for key in ("width", "height"):
                if elem.get(key):
                    own.setdefault(key, elem.get(key))
        style = {k: v for k, v in parent.items() if k in INHERITED}
        style.update({k: v for k, v in own.items() if v != "inherit"})
        style["own-text-align"] = own.get("text-align")
        style["font-size"] = round(_css_size_px(
            own.get("font-size"), parent.get("font-size", 16),
            lambda: computed.get(root, {}).get("font-size", 16)), 4)
        line = own.get("line-height", parent.get("line-height-declared"))
        style["line-height-declared"] = line
        if line and line != "normal":
            try:
                style["line-height"] = float(line)
            except ValueError:
                size = style["font-size"]
                style["line-height"] = _css_size_px(line, size, lambda: 16) / size
        computed[elem] = style
    return computed.get
