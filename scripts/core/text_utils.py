# -*- coding: utf-8 -*-
"""
共享文本处理、同义词词典缓存与单遍高亮/居中切片助手 (core/text_utils.py)
====================================================================
消除 query_lore / query_novel / recall / world_db 之间的重复逻辑与边界 Bug：
1. 进程内缓存 data/aliases.json 与同义词映射表；
2. 单遍最长优先正则高亮（杜绝多轮 re.sub 导致的嵌套标记破坏）；
3. 关键词居中切片提取（解决 FTS5 返回长段落只截头部 420 字导致看不到命中行的痛点）。
"""

import os
import re
from typing import Any, Dict, List, Optional, Tuple

from .paths import ALIASES_FILE, load_json_safe

_ALIASES_CACHE: Optional[Dict[str, Any]] = None
_ALIASES_MTIME: float = -1.0
_SYNONYM_MAP_CACHE: Optional[Dict[str, List[str]]] = None
_FRONTMATTER_RE = re.compile(r"^---.*?---\s*", re.DOTALL)


def load_aliases_config(force_reload: bool = False) -> Dict[str, Any]:
    global _ALIASES_CACHE, _ALIASES_MTIME, _SYNONYM_MAP_CACHE
    mtime = os.path.getmtime(ALIASES_FILE) if os.path.exists(ALIASES_FILE) else -1.0
    if _ALIASES_CACHE is not None and not force_reload and mtime == _ALIASES_MTIME:
        return _ALIASES_CACHE
    _ALIASES_CACHE = load_json_safe(ALIASES_FILE, default={})
    _ALIASES_MTIME = mtime
    syn_map: Dict[str, List[str]] = {}
    for grp in _ALIASES_CACHE.get("synonym_groups", []):
        for term in grp:
            syn_map[term.lower()] = grp
    _SYNONYM_MAP_CACHE = syn_map
    return _ALIASES_CACHE


def get_synonym_map() -> Dict[str, List[str]]:
    load_aliases_config()
    return _SYNONYM_MAP_CACHE or {}


def expand_synonyms(token: str, lowercase: bool = False) -> List[str]:
    """扩展单个词的同义译名组（支持精确命中与专名子串衍生）"""
    cfg = load_aliases_config()
    syn_map = get_synonym_map()
    t_strip = token.strip()
    t_low = t_strip.lower()
    if t_low in syn_map:
        out = list(syn_map[t_low])
    else:
        out = [t_strip]
        for grp in cfg.get("synonym_groups", []):
            for member in grp:
                if member in t_strip and member != t_strip:
                    for alt in grp:
                        v = t_strip.replace(member, alt)
                        if v not in out:
                            out.append(v)
    if lowercase:
        return sorted({x.lower() for x in out if x}, key=len, reverse=True)
    return sorted(set(out), key=len, reverse=True)


def strip_frontmatter(text: str) -> str:
    return _FRONTMATTER_RE.sub("", text or "", count=1)


def highlight_single_pass(
    text: str,
    terms: List[str],
    left: str = "【",
    right: str = "】",
) -> str:
    """单遍最长优先交替正则高亮，彻底避免子串嵌套破坏（如【希【露菲】叶特】）"""
    cleaned = sorted({t for t in terms if t}, key=len, reverse=True)
    if not cleaned or not text:
        return text
    pat = re.compile("(" + "|".join(re.escape(t) for t in cleaned) + ")", re.IGNORECASE)
    return pat.sub(lambda m: f"{left}{m.group(0)}{right}", text)


def extract_centered_snippet(
    content: str,
    token_variant_groups: List[List[str]],
    base_line: int = 1,
    max_chars: int = 420,
    context_lines: int = 2,
) -> Tuple[int, str, str]:
    """
    在较长的知识库切片正文中定位命中词组最密集的核心行，返回：
    (绝对行号, 命中行文本, 居中上下文片段)
    """
    lines = (content or "").splitlines()
    if not lines:
        return base_line, "", ""

    best_idx = 0
    best_score = -1
    for i, ln in enumerate(lines):
        low = ln.lower()
        if not low.strip():
            continue
        grp_hits = sum(1 for grp in token_variant_groups if any(v.lower() in low for v in grp))
        if grp_hits <= 0:
            continue
        # 同行多组命中权重更高，非纯标题正文行略优
        sc = grp_hits * 20 + (0 if ln.lstrip().startswith("#") else 3)
        if sc > best_score:
            best_score = sc
            best_idx = i

    if best_score < 0:
        snippet = content[:max_chars].strip()
        return base_line, lines[0].strip(), snippet

    start_i = max(0, best_idx - context_lines)
    end_i = min(len(lines), best_idx + context_lines + 1)
    snippet = "\n".join(lines[start_i:end_i]).strip()
    if len(snippet) > max_chars:
        # 优先围绕核心命中行截断
        core = lines[best_idx].strip()
        if len(core) >= max_chars:
            snippet = core[: max_chars - 3] + "..."
        else:
            snippet = snippet[: max_chars - 3] + "..."
    return base_line + best_idx, lines[best_idx].strip(), snippet
