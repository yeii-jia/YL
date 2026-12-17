# -*- coding: utf-8 -*-
"""EchoWay 文档链接审计：检查 README / docs 里所有站内相对链接是否指向存在的文件。

- 覆盖范围：README.md、docs/ 下所有 .md 与 .html（含 docs/demo/slides/*.html、docs/index.html）
- 跳过：外部链接（http/https/mailto/tel/data/javascript）、页内锚点（#）、模板占位（{{ }}、${ }）
- 校验：相对路径按所在文件目录解析；#锚点去掉后校验文件是否存在；%20 等做 URL 解码
- 退出码：0 全部通过；1 有断链（打印 文件:行号 → 原链接 及解析后的路径）

运行：python tools/link_audit.py [--verbose]
"""
from __future__ import annotations

import re
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SKIP_PREFIXES = ("http://", "https://", "mailto:", "tel:", "data:", "javascript:", "#", "//")
# Markdown 行内链接/图片：[text](target "title") 或 ![alt](target)
MD_INLINE_RE = re.compile(r"!?\[[^\]]*\]\(\s*(<[^>]+>|[^)\s]+)(?:\s+\"[^\"]*\")?\s*\)")
# Markdown 引用式定义：[id]: target
MD_REF_RE = re.compile(r"^\s*\[[^\]]+\]:\s*(\S+)")
# HTML href/src（docs/index.html、slides 等）
HTML_ATTR_RE = re.compile(r"""(?:href|src)\s*=\s*["']([^"']+)["']""")
# 代码块围栏（``` / ~~~），代码块内示例链接不校验
FENCE_RE = re.compile(r"^\s*(```|~~~)")


def iter_targets(text: str, is_html: bool):
    """产出 (行号, 原始目标)。代码围栏/行内代码里的内容对 Markdown 跳过。"""
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not is_html and FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        stripped = line
        if not is_html:
            # 去掉行内代码 `...`，避免把示例当链接
            stripped = re.sub(r"`[^`]*`", "", line)
        if is_html:
            targets = (m.group(1) for m in HTML_ATTR_RE.finditer(stripped))
        else:
            targets = []
            targets.extend(m.group(1) for m in MD_INLINE_RE.finditer(stripped))
            m = MD_REF_RE.match(stripped)
            if m:
                targets.append(m.group(1))
        for raw in targets:
            yield lineno, raw.strip()


def resolve(base_dir: Path, raw: str):
    """把原始链接解析为（可校验的）目标路径；不需要校验时返回 None。"""
    target = raw.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    if not target:
        return None
    low = target.lower()
    for prefix in SKIP_PREFIXES:
        if low.startswith(prefix):
            return None
    if "{{" in target or "${" in target or "{%" in target:
        return None
    # 去掉查询串与锚点
    path_part = target.split("#", 1)[0].split("?", 1)[0].strip()
    if not path_part:
        return None
    path_part = urllib.parse.unquote(path_part)
    candidate = (base_dir / path_part).resolve()
    return candidate


def audit(verbose: bool = False) -> tuple[int, int, list[tuple[str, int, str, str]]]:
    files: list[Path] = []
    readme = ROOT / "README.md"
    if readme.is_file():
        files.append(readme)
    docs = ROOT / "docs"
    if docs.is_dir():
        files.extend(sorted(p for p in docs.rglob("*.md") if p.is_file()))
        files.extend(sorted(p for p in docs.rglob("*.html") if p.is_file()))

    total_links = 0
    broken: list[tuple[str, int, str, str]] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = path.read_text(encoding="utf-8", errors="replace")
        is_html = path.suffix.lower() == ".html"
        rel = path.relative_to(ROOT).as_posix()
        file_links = 0
        for lineno, raw in iter_targets(text, is_html):
            resolved = resolve(path.parent, raw)
            if resolved is None:
                continue
            file_links += 1
            total_links += 1
            if not resolved.exists():
                try:
                    shown = resolved.relative_to(ROOT).as_posix()
                except ValueError:
                    shown = str(resolved)
                broken.append((rel, lineno, raw, shown))
        if verbose:
            print(f"  {rel}: {file_links} 个站内链接")
    return len(files), total_links, broken


def main() -> int:
    verbose = "--verbose" in sys.argv or "-v" in sys.argv
    file_count, link_count, broken = audit(verbose=verbose)
    print(f"审计文件 {file_count} 个，站内链接 {link_count} 个；断链 {len(broken)} 个。")
    if broken:
        print("\n断链明细：")
        for rel, lineno, raw, shown in broken:
            print(f"  {rel}:{lineno}  {raw}  ->  {shown}")
        return 1
    print("全部站内链接有效 ✔")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
