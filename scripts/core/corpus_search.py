# -*- coding: utf-8 -*-
"""
原著正传与外传语料库核心检索引擎 (core/corpus_search.py)
====================================================================
从 scripts/query_novel.py 解耦而出的纯领域检索层（零终端打印、零顶层脚本依赖）：
1. 进程内缓存正传/外传 manifest 与 data/dual_pov.json（带 mtime 感知）；
2. 同义译名双向扩展 + 停用词剥离 + 已知实体智能分词降级；
3. SQLite FTS5 毫秒级候选过滤 + 三级弹性共现窗口（紧邻 -> 场景 -> 全章保底）；
4. 双视角 / 外传特典伴随章路径精准解析（resolve_companions）。
"""

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from . import paths as core_paths
from . import text_utils as tu
from . import world_db as db_core

WEB_CORPUS_DIR = core_paths.WEB_CORPUS_DIR
GAIDEN_CORPUS_DIR = core_paths.GAIDEN_CORPUS_DIR
WEB_MANIFEST_PATH = core_paths.WEB_MANIFEST_FILE
GAIDEN_MANIFEST_PATH = core_paths.GAIDEN_MANIFEST_FILE
DUAL_POV_PATH = core_paths.DUAL_POV_FILE

MULTI_STOPWORDS = [
    "成为", "成了", "作为", "并且", "或者", "因为", "所以", "但是", "如果", "虽说",
    "一个", "一位", "一只", "一件", "一条", "什么", "怎么", "怎样", "为什么", "如何", "哪里",
    "非常", "十分", "真的", "更加", "觉得", "感觉", "没有", "没法", "不能", "不可",
    "为了", "关于", "对于", "由于", "哪怕", "哪怕是", "就是", "还是", "之后", "之前",
]

PURE_PARTICLES = set("的了着过得地在于从向对被把将给由让和与跟同及且或啊呀呢吧吗么")

PARTICLE_SPLIT_REGEX = re.compile(
    r"[\s,，+＋、/|·\-—]+|"
    + "|".join(
        re.escape(w)
        for w in sorted(
            MULTI_STOPWORDS + list("的之与和及在于从向对被把将给由让了着过得地啊呀呢吧吗么"),
            key=len,
            reverse=True,
        )
    )
)

_MANIFEST_CACHE: Dict[str, List[Dict[str, Any]]] = {}
_DUAL_POV_CACHE: Optional[Dict[int, List[Dict[str, Any]]]] = None
_DUAL_POV_MTIME: float = -1.0


def clear_caches() -> None:
    global _MANIFEST_CACHE, _DUAL_POV_CACHE, _DUAL_POV_MTIME
    _MANIFEST_CACHE.clear()
    _DUAL_POV_CACHE = None
    _DUAL_POV_MTIME = -1.0


def get_dual_pov_map() -> Dict[int, List[Dict[str, Any]]]:
    """mtime 感知加载 data/dual_pov.json 伴随章映射"""
    global _DUAL_POV_CACHE, _DUAL_POV_MTIME
    mtime = os.path.getmtime(DUAL_POV_PATH) if os.path.exists(DUAL_POV_PATH) else -1.0
    if _DUAL_POV_CACHE is not None and mtime == _DUAL_POV_MTIME:
        return _DUAL_POV_CACHE
    cfg = core_paths.load_json_safe(DUAL_POV_PATH, default={})
    _DUAL_POV_CACHE = {int(k): v for k, v in cfg.get("web_companions", {}).items()}
    _DUAL_POV_MTIME = mtime
    return _DUAL_POV_CACHE


def resolve_companions(
    ch_id: int,
    web_by_id: Dict[int, Any],
    gaiden_by_key: Dict[str, Any],
) -> List[Tuple[str, str]]:
    """根据 data/dual_pov.json 解析正传与外传伴随章节绝对路径"""
    out: List[Tuple[str, str]] = []
    for entry in get_dual_pov_map().get(ch_id, []):
        scope = entry.get("scope", "web")
        note = entry.get("note", "")
        if scope == "web":
            comp = web_by_id.get(entry.get("chapter_id"))
            if comp:
                abs_p = os.path.abspath(os.path.join(WEB_CORPUS_DIR, comp["relative_path"]))
                out.append((note or comp["title"], abs_p))
        elif scope == "gaiden":
            key = f"{entry.get('series_id', '')}/{entry.get('chapter_id')}"
            comp = gaiden_by_key.get(key)
            if comp:
                abs_p = os.path.abspath(os.path.join(GAIDEN_CORPUS_DIR, comp["relative_path"]))
                out.append((note or comp["title"], abs_p))
    return out


def expand_token_variants(token: str) -> List[str]:
    return tu.expand_synonyms(token)


def load_manifest(scope: str = "web") -> List[Dict[str, Any]]:
    """加载并进程内缓存章节清单 (scope: 'web', 'gaiden', 'all')"""
    if scope in _MANIFEST_CACHE:
        return _MANIFEST_CACHE[scope]
    entries: List[Dict[str, Any]] = []
    if scope in ("web", "all") and os.path.exists(WEB_MANIFEST_PATH):
        with open(WEB_MANIFEST_PATH, "r", encoding="utf-8") as fp:
            for item in json.load(fp):
                rec = dict(item)
                rec["_scope"] = "web"
                rec["_base_dir"] = WEB_CORPUS_DIR
                entries.append(rec)

    if scope in ("gaiden", "all") and os.path.exists(GAIDEN_MANIFEST_PATH):
        with open(GAIDEN_MANIFEST_PATH, "r", encoding="utf-8") as fp:
            for item in json.load(fp):
                rec = dict(item)
                rec["_scope"] = "gaiden"
                rec["_base_dir"] = GAIDEN_CORPUS_DIR
                rec["id"] = rec.get("chapter_id", 0)
                rec["volume"] = rec.get("series", "")
                rec["volume_num"] = rec.get("chapter_id", 0)
                rec["relative_path"] = rec.get("rel_path", "")
                rec["light_novel_vol"] = rec.get("canonical_status", "外传")
                entries.append(rec)

    _MANIFEST_CACHE[scope] = entries
    return entries


def read_chapter_content(manifest_entry: Dict[str, Any]) -> str:
    base_dir = manifest_entry.get("_base_dir", WEB_CORPUS_DIR)
    fpath = os.path.join(base_dir, manifest_entry["relative_path"])
    if not os.path.exists(fpath):
        return ""
    with open(fpath, "r", encoding="utf-8") as fp:
        return fp.read()


def strip_stopwords(s: str) -> str:
    s = s.strip()
    changed = True
    while changed and len(s) > 1:
        changed = False
        for mw in MULTI_STOPWORDS:
            if s.startswith(mw):
                s = s[len(mw) :].strip()
                changed = True
            if s.endswith(mw):
                s = s[: -len(mw)].strip()
                changed = True
        if s and s[0] in PURE_PARTICLES:
            s = s[1:].strip()
            changed = True
        if len(s) > 1 and s[-1] in PURE_PARTICLES:
            s = s[:-1].strip()
            changed = True
    return s


def parse_query(raw_query: str) -> Tuple[List[str], bool]:
    raw_query = raw_query.strip()
    quoted = re.findall(r'["“]([^"”]+)["”]', raw_query)
    unquoted = re.sub(r'["“][^"”]+["”]', " ", raw_query)

    tokens = [q.strip() for q in quoted if q.strip()]
    for t in re.split(r"[\s,，+＋、/|]+", unquoted):
        t = t.strip()
        if t:
            tokens.append(t)

    is_multi = len(tokens) > 1
    if not tokens and raw_query:
        tokens = [raw_query]
    return tokens, is_multi


def smart_decompose(query: str) -> Tuple[str, List[str]]:
    cleaned = strip_stopwords(query)
    known_entities: List[str] = tu.load_aliases_config().get("known_entities", [])
    found_entities: List[str] = []
    temp = cleaned
    for entity in sorted(known_entities, key=len, reverse=True):
        if entity in temp:
            found_entities.append(entity)
            temp = temp.replace(entity, " ")

    for p in PARTICLE_SPLIT_REGEX.split(temp):
        p = strip_stopwords(p)
        if p and p not in found_entities:
            if len(p) >= 2 or (len(p) == 1 and p in "剑魔枪铠神"):
                found_entities.append(p)

    if len(found_entities) < 2:
        direct_tokens = [
            p.strip()
            for p in PARTICLE_SPLIT_REGEX.split(cleaned)
            if len(p.strip()) >= 2
            and p.strip() not in MULTI_STOPWORDS
            and p.strip() not in PURE_PARTICLES
        ]
        if len(direct_tokens) >= 2:
            return cleaned, direct_tokens

    return cleaned, found_entities


def highlight_tokens(text: str, all_variants: List[str]) -> str:
    return tu.highlight_single_pass(text, all_variants, left="【", right="】")


def scan_chapter_for_tokens(
    lines: List[str],
    tokens: List[str],
    window_size: int = 5,
    dialogue_only: bool = False,
    context_lines: int = 2,
    start_line: int = 1,
) -> Tuple[List[Dict[str, Any]], int]:
    """三级弹性窗口扫描：紧邻窗口 -> 60行场景窗口 -> 全章保底召回"""
    token_variant_groups = [expand_token_variants(t) for t in tokens]
    all_variants_flat = [v for grp in token_variant_groups for v in grp]
    token_patterns = [
        re.compile("|".join(re.escape(v) for v in sorted(grp, key=len, reverse=True)), re.IGNORECASE)
        for grp in token_variant_groups
    ]
    dialogue_regex = re.compile(r'(「[^」]+」|『[^』]+』|"[^"]+"|[“][^”]+[”])')

    line_hits = []
    chapter_found_tokens = set()
    for idx, line in enumerate(lines):
        if (idx + 1) < start_line:
            continue
        hits = set()
        for t, pat in zip(tokens, token_patterns):
            if pat.search(line):
                hits.add(t)
                chapter_found_tokens.add(t)
        has_dialogue = bool(dialogue_regex.search(line))
        if hits:
            line_hits.append((idx, hits, has_dialogue))

    if len(chapter_found_tokens) < len(tokens) or not line_hits:
        return [], 0

    def find_windows(max_span: int) -> List[Tuple[int, int, int]]:
        ranges = []
        for i in range(len(line_hits)):
            curr_hits = set(line_hits[i][1])
            s_line = line_hits[i][0]
            any_dialogue = line_hits[i][2]
            for j in range(i, len(line_hits)):
                e_line = line_hits[j][0]
                if e_line - s_line > max_span:
                    break
                curr_hits.update(line_hits[j][1])
                if line_hits[j][2]:
                    any_dialogue = True
                if len(curr_hits) == len(tokens):
                    if dialogue_only and not any_dialogue:
                        continue
                    dist = e_line - s_line
                    score = max(25, 120 - dist * (12 if dist <= 5 else 2))
                    ranges.append((s_line, e_line, score))
                    break
        return ranges

    matched_ranges = find_windows(max(window_size, 8))
    if not matched_ranges:
        matched_ranges = find_windows(60)
    if not matched_ranges:
        for idx, hits, has_dlg in line_hits:
            if dialogue_only and not has_dlg:
                continue
            matched_ranges.append((idx, idx, 20 + len(hits) * 15))

    if not matched_ranges:
        return [], 0

    merged_windows = []
    curr_s, curr_e, curr_score = matched_ranges[0]
    for s, e, sc in matched_ranges[1:]:
        if s <= curr_e + 3 and (e - curr_s) <= 25:
            curr_e = max(curr_e, e)
            curr_score = max(curr_score, sc)
        else:
            merged_windows.append((curr_s, curr_e, curr_score))
            curr_s, curr_e, curr_score = s, e, sc
    merged_windows.append((curr_s, curr_e, curr_score))

    chapter_score = max(w[2] for w in merged_windows) + min(len(merged_windows), 12) * 10

    snippets = []
    for s_line, e_line, sc in merged_windows:
        ctx_s = max(0, s_line - context_lines)
        ctx_e = min(len(lines), min(e_line, s_line + 12) + 1 + context_lines)
        ctx_lines_formatted = []
        for lno in range(ctx_s, ctx_e):
            raw_l = lines[lno]
            is_matched_line = (s_line <= lno <= e_line) and any(p.search(raw_l) for p in token_patterns)
            hl_l = highlight_tokens(raw_l.strip(), all_variants_flat)
            prefix = " >> " if is_matched_line else "    "
            ctx_lines_formatted.append(f"{prefix}{lno + 1:4d}: {hl_l}")

        snippets.append({
            "line_num": s_line + 1,
            "end_line_num": e_line + 1,
            "type": "dialogue" if dialogue_only else "narrative",
            "score": sc,
            "text": lines[s_line].strip(),
            "context": "\n".join(ctx_lines_formatted),
        })

    snippets.sort(key=lambda x: (-x["score"], x["line_num"]))
    return snippets, chapter_score


def search_novel(
    keyword: str,
    scope: str = "web",
    volume: Optional[str] = None,
    series: Optional[str] = None,
    chapter: Optional[str] = None,
    dialogue_only: bool = False,
    limit: int = 5,
    context_lines: int = 2,
    window_size: int = 5,
    exact_mode: bool = False,
    start_line: int = 1,
    max_matches: int = 5,
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    manifest = load_manifest(scope)

    filtered_manifest = []
    for item in manifest:
        if volume is not None:
            v_str = str(volume).strip()
            if v_str.isdigit():
                if item.get("volume_num") != int(v_str):
                    continue
            elif v_str.lower() not in item.get("volume", "").lower():
                continue

        if series is not None:
            s_str = str(series).strip().lower()
            item_series = item.get("series", "") + " " + item.get("series_id", "")
            if s_str not in item_series.lower():
                continue

        if chapter is not None:
            c_str = str(chapter).strip()
            if c_str.isdigit():
                if item.get("id") != int(c_str):
                    continue
            elif c_str.lower() not in item.get("title", "").lower():
                continue

        filtered_manifest.append(item)

    if not keyword:
        results = []
        for item in filtered_manifest[: limit if limit > 0 else None]:
            content = read_chapter_content(item)
            body = tu.strip_frontmatter(content)
            lines = body.splitlines()
            base_dir = item.get("_base_dir", WEB_CORPUS_DIR)
            abs_path = os.path.abspath(os.path.join(base_dir, item["relative_path"]))
            results.append({
                "scope": item.get("_scope", "web"),
                "chapter_id": item["id"],
                "volume": item["volume"],
                "series": item.get("series", ""),
                "title": item["title"],
                "canonical_status": item.get("canonical_status", item.get("light_novel_vol", "")),
                "word_count": item["word_count"],
                "relative_path": item["relative_path"],
                "absolute_path": abs_path,
                "total_lines": len(lines),
                "matched_count": 0,
                "score": 0,
                "matches": [],
                "content_preview": body[:1500] if len(body) > 1500 else body,
            })
        return results, None

    tokens, _ = parse_query(keyword)

    def execute_query_plan(search_tokens: List[str]) -> List[Dict[str, Any]]:
        plan_results = []
        token_variant_groups = [expand_token_variants(t) if not exact_mode else [t] for t in search_tokens]

        fts_candidates = None
        if not exact_mode and all(any(len(v) >= 2 for v in grp) for grp in token_variant_groups):
            fts_candidates = db_core.fts_filter_corpus_keys(token_variant_groups, scope=scope)

        for item in filtered_manifest:
            if fts_candidates is not None:
                key = (item.get("_scope", "web"), item.get("relative_path", ""))
                if key not in fts_candidates:
                    continue
            content = read_chapter_content(item)
            if not content:
                continue

            content_low = content.lower()
            if not all(any(v.lower() in content_low for v in grp) for grp in token_variant_groups):
                continue

            body = tu.strip_frontmatter(content)
            lines = body.splitlines()

            snippets, ch_score = scan_chapter_for_tokens(
                lines=lines,
                tokens=search_tokens,
                window_size=window_size,
                dialogue_only=dialogue_only,
                context_lines=context_lines,
                start_line=start_line,
            )

            if snippets:
                if keyword in body:
                    ch_score += 200
                title_str = item.get("title", "")
                for grp in token_variant_groups:
                    if any(v in title_str for v in grp):
                        ch_score += 80

                base_dir = item.get("_base_dir", WEB_CORPUS_DIR)
                abs_path = os.path.abspath(os.path.join(base_dir, item["relative_path"]))

                plan_results.append({
                    "scope": item.get("_scope", "web"),
                    "chapter_id": item["id"],
                    "volume": item["volume"],
                    "series": item.get("series", ""),
                    "title": item["title"],
                    "canonical_status": item.get("canonical_status", item.get("light_novel_vol", "")),
                    "word_count": item["word_count"],
                    "relative_path": item["relative_path"],
                    "absolute_path": abs_path,
                    "total_lines": len(lines),
                    "matched_count": len(snippets),
                    "score": ch_score,
                    "matched_terms": search_tokens,
                    "matches": snippets[:max_matches],
                })

        plan_results.sort(key=lambda x: x["score"], reverse=True)
        return plan_results

    results = execute_query_plan(tokens)
    fallback_info = None

    if not results and not exact_mode:
        cleaned_stem, subterms = smart_decompose(keyword)
        if cleaned_stem and cleaned_stem != keyword and len(cleaned_stem) >= 2:
            stem_results = execute_query_plan([cleaned_stem])
            if stem_results:
                results = stem_results
                fallback_info = {
                    "mode": "stem_strip",
                    "original": keyword,
                    "target": cleaned_stem,
                    "terms": [cleaned_stem],
                }
        if not results and len(subterms) >= 2:
            subterm_results = execute_query_plan(subterms)
            if subterm_results:
                results = subterm_results
                fallback_info = {
                    "mode": "subterm_cooccurrence",
                    "original": keyword,
                    "terms": subterms,
                }

    if not results and scope == "web" and not volume and not chapter:
        gaiden_res, gaiden_fb = search_novel(
            keyword=keyword,
            scope="gaiden",
            series=series,
            dialogue_only=dialogue_only,
            limit=limit,
            context_lines=context_lines,
            window_size=window_size,
            exact_mode=exact_mode,
            start_line=start_line,
            max_matches=max_matches,
        )
        if gaiden_res:
            results = gaiden_res
            fallback_info = gaiden_fb or {
                "mode": "auto_gaiden_expansion",
                "original": keyword,
            }

    final_results = results[:limit] if limit > 0 else results

    if not final_results and keyword and (chapter is not None or volume is not None or series is not None):
        unfiltered_res, _ = search_novel(
            keyword=keyword,
            scope=scope,
            limit=3,
            dialogue_only=dialogue_only,
            exact_mode=exact_mode,
            start_line=start_line,
            max_matches=max_matches,
        )
        if unfiltered_res:
            active_filters = []
            if chapter is not None:
                active_filters.append(f"-c {chapter}")
            if volume is not None:
                active_filters.append(f"-v {volume}")
            if series is not None:
                active_filters.append(f"-s {series}")
            fallback_info = {
                "mode": "filter_restricted",
                "filters": " ".join(active_filters),
                "examples": [f"第 {r['chapter_id']} 话《{r['title']}》" for r in unfiltered_res],
                "count": len(unfiltered_res),
            }

    return final_results, fallback_info
