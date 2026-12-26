# -*- coding: utf-8 -*-
"""
知识库切片、自动目录编译与周目电子书导出助手 (core/knowledge_ops.py)
====================================================================
从 turn_helper.py 解耦的非状态机文档/编译操作：
1. slice_knowledge_section : 按标题关键词动态切片读取 knowledge/01~08；
2. build_knowledge_index   : 扫描 knowledge/01~08 生成零断链 knowledge/_INDEX_AUTO.md；
3. export_run_book         : 将任意周目已落盘章节编译导出为整本 Markdown / TXT 电子书。
"""

import glob
import os
import re
from typing import Any, Dict, List, Optional

from . import lore_search as ql
from .paths import (
    KNOWLEDGE_DIR,
    atomic_write_text,
    count_cn_chars,
    get_runtime_root,
    resolve_runtime_path,
)
from .state_store import get_active_run_id, load_episodes, load_run_state


def slice_knowledge_section(module: str, heading: str) -> List[Dict[str, Any]]:
    files = ql.get_knowledge_files(module)
    if not files:
        return []

    kw = heading.strip().lower()
    matches: List[Dict[str, Any]] = []
    for fpath in files:
        with open(fpath, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
        i = 0
        while i < len(lines):
            m = re.match(r"^(#{1,6})\s+(.+)$", lines[i])
            if m and kw in m.group(2).lower():
                level = len(m.group(1))
                start_idx = i
                end_idx = len(lines)
                for j in range(i + 1, len(lines)):
                    mj = re.match(r"^(#{1,6})\s+", lines[j])
                    if mj and len(mj.group(1)) <= level:
                        end_idx = j
                        break
                matches.append({
                    "file": os.path.basename(fpath),
                    "absolute_path": os.path.abspath(fpath),
                    "heading": m.group(2).strip(),
                    "start_line": start_idx + 1,
                    "end_line": end_idx,
                    "content": "\n".join(lines[start_idx:end_idx]).strip(),
                })
                i = end_idx
            else:
                i += 1
    return matches


def build_knowledge_index(out_path: Optional[str] = None) -> Dict[str, Any]:
    target = out_path or os.path.join(KNOWLEDGE_DIR, "_INDEX_AUTO.md")
    files = sorted(glob.glob(os.path.join(KNOWLEDGE_DIR, "0[1-8]_*.md")))

    lines_out = [
        "# 知识库自动目录索引（由 `scripts/turn_helper.py build-index` 自动生成，勿手改）",
        "",
        "> 定位某节内容请优先运行：`python scripts/turn_helper.py section <模块编号> <标题词>`，或按下方精确行号使用 `read_file`。",
        "",
        "## 模块体量总览",
        "",
        "| 模块 | 文件 | 大小 | 总行数 | 一/二级节数 |",
        "|---|---|---:|---:|---:|",
    ]

    detail_blocks: List[str] = []
    for fpath in files:
        bn = os.path.basename(fpath)
        mod_id = bn[:2]
        kb = os.path.getsize(fpath) / 1024
        with open(fpath, "r", encoding="utf-8") as f:
            content_lines = f.read().splitlines()
        h_entries = []
        for idx, ln in enumerate(content_lines, 1):
            m = re.match(r"^(#{2,3})\s+(.+)$", ln)
            if m:
                lvl = len(m.group(1))
                title = m.group(2).strip()
                if mod_id == "07" and lvl == 3 and re.match(r"^【\d+\.", title):
                    continue
                h_entries.append((lvl, idx, title))

        lines_out.append(f"| {mod_id} | `{bn}` | {kb:.1f} KB | {len(content_lines)} | {len(h_entries)} |")
        block = [f"## 模块 {mod_id} · `{bn}`（共 {len(content_lines)} 行）", ""]
        for lvl, lno, title in h_entries:
            indent = "  " if lvl == 3 else ""
            block.append(f"{indent}- L{lno}: {title}")
        if mod_id == "07":
            block.append("  - *(64 位全员声音指纹请直接运行 `python scripts/query_lore.py -c <角色名>` 或 `--list` 调取)*")
        block.append("")
        detail_blocks.extend(block)

    lines_out.extend(["", "---", ""])
    lines_out.extend(detail_blocks)

    atomic_write_text(target, "\n".join(lines_out) + "\n")
    return {
        "output": os.path.abspath(target),
        "modules": len(files),
        "lines": len(lines_out),
    }


def export_run_book(
    run_id: Optional[str] = None,
    fmt: str = "md",
    out_path: Optional[str] = None,
) -> Dict[str, Any]:
    """将指定或当前活跃周目章节导出为整本可离线阅读的 Markdown / TXT 电子书"""
    rid = run_id or get_active_run_id()
    if not rid:
        raise RuntimeError("未找到活跃周目可供导出")
    st = load_run_state(rid)
    if not st:
        raise FileNotFoundError(f"未找到周目 `{rid}` 的状态机存档")

    ch_dir = resolve_runtime_path(st["meta"].get("chapter_dir", f"chapters/{rid}"))
    eps = load_episodes(rid)
    ep_by_file = {os.path.basename(e.get("chapter_file", "")): e for e in eps}

    chapters: List[Dict[str, Any]] = []
    if os.path.exists(ch_dir):
        for idx, fp in enumerate(sorted(glob.glob(os.path.join(ch_dir, "*.md"))), start=1):
            bn = os.path.basename(fp)
            with open(fp, "r", encoding="utf-8") as f:
                raw = f.read()
            lines = raw.splitlines()
            has_h1 = bool(lines and lines[0].startswith("# "))
            body = "\n".join(lines[1:] if has_h1 else lines).strip()
            ep_meta = ep_by_file.get(bn, {})
            m_no = re.search(r"第(\d+)话", bn)
            turn_no = ep_meta.get("turn") or (int(m_no.group(1)) if m_no else idx)
            title = ep_meta.get("title") or (
                lines[0].lstrip("# ").strip() if has_h1 else re.sub(r"^第\d+话_", "", os.path.splitext(bn)[0])
            )
            chapters.append({
                "turn": turn_no,
                "title": title,
                "year": ep_meta.get("year"),
                "location": ep_meta.get("location", ""),
                "word_count": count_cn_chars(body),
                "body": body,
            })

    if not chapters:
        raise RuntimeError(f"周目 `{rid}` 暂无已落盘章节")
    chapters.sort(key=lambda x: x["turn"])

    total_words = sum(c["word_count"] for c in chapters)
    prot_name = st["protagonist"]["name"]
    ext = "txt" if fmt.lower() == "txt" else "md"
    if not out_path:
        exports_dir = os.path.join(get_runtime_root(), "reader", "exports")
        os.makedirs(exports_dir, exist_ok=True)
        out_path = os.path.join(exports_dir, f"无职转生_{prot_name}_{rid}.{ext}")

    parts: List[str] = []
    if ext == "md":
        parts.append(f"# 《无职转生：人生模拟器 · {prot_name}线（{rid}）》\n\n")
        parts.append(f"> 共 {len(chapters)} 话 · 累计 {total_words:,} 汉字 · 纪年：甲龙历 {st['time_location']['year']} 年\n\n---\n")
        for c in chapters:
            meta_s = f"（甲龙历 {c['year']} 年" + (f" · {c['location']}" if c["location"] else "") + "）" if c.get("year") else ""
            parts.append(f"\n## 第{c['turn']:03d}话 · {c['title']}{meta_s}\n\n{c['body']}\n\n---\n")
    else:
        parts.append(f"《无职转生：人生模拟器 · {prot_name}线（{rid}）》\n")
        parts.append(f"共 {len(chapters)} 话 · 累计 {total_words:,} 汉字\n" + "=" * 48 + "\n\n")
        for c in chapters:
            parts.append(f"第{c['turn']:03d}话  {c['title']}\n" + "-" * 36 + "\n\n" + c["body"] + "\n\n\n")

    atomic_write_text(out_path, "".join(parts))
    return {
        "run_id": rid,
        "format": ext,
        "chapters": len(chapters),
        "total_words": total_words,
        "output": os.path.abspath(out_path),
        "size_kb": round(os.path.getsize(out_path) / 1024, 1),
    }
