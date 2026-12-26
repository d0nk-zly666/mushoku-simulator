# -*- coding: utf-8 -*-
"""
知识库与世界观设定核心检索引擎 (core/lore_search.py)
====================================================================
从 scripts/query_lore.py 解耦而出的纯领域检索层（零终端打印、零顶层脚本依赖）：
1. 角色声音指纹与 06 家族谱系精准查询（list_characters / query_character）；
2. 甲龙历年份/跨年编年史与世界时钟融合检索（query_timeline）；
3. 人神十次托梦机密档案（query_dream）；
4. 《蛇足篇》与外传史料检索（query_redundancy）；
5. 高频问答判定库检索（query_qa）；
6. 原史同调模式规范（query_canon）；
7. 全文关键词极速检索（优先 SQLite FTS5 BM25，回退文本扫描，query_keyword）。
"""

import json
import os
import re
from typing import Any, Dict, List, Optional

from . import characters as ch_core
from . import paths as core_paths
from . import text_utils as tu
from . import world_clock as wc_core
from . import world_db as db_core

KNOWLEDGE_DIR = core_paths.KNOWLEDGE_DIR
QA_FILE = core_paths.QA_FILE


def expand_lore_token(token: str) -> List[str]:
    return tu.expand_synonyms(token, lowercase=True)


def get_knowledge_files(module_filter: Optional[str] = None) -> List[str]:
    """获取目标知识库 Markdown 文件列表"""
    if not os.path.exists(KNOWLEDGE_DIR):
        return []
    all_files = sorted(
        os.path.join(KNOWLEDGE_DIR, f)
        for f in os.listdir(KNOWLEDGE_DIR)
        if f.endswith(".md")
    )
    if module_filter:
        mod_str = str(module_filter).zfill(2)
        all_files = [
            f
            for f in all_files
            if os.path.basename(f).startswith(mod_str) or str(module_filter) in f
        ]
    return all_files


def list_characters() -> Dict[str, Any]:
    """获取 64 位全员角色清单"""
    mains = ch_core.list_main_characters()
    if mains:
        return {
            "count": len(mains),
            "characters": [{"id": c["id"], "title": c["display_title"]} for c in mains],
        }
    char_file = os.path.join(KNOWLEDGE_DIR, "07_理不尽孙之手文学引擎与全员声音指纹.md")
    if not os.path.exists(char_file):
        return {"error": "未找到 07 模块文件", "count": 0, "characters": []}
    with open(char_file, "r", encoding="utf-8") as f:
        content = f.read()
    matches = re.findall(r"### 【(\d+)\.\s*([^】\n]+)】", content)
    char_list = [{"id": int(idx_str), "title": title.strip()} for idx_str, title in matches]
    return {"count": len(char_list), "characters": char_list}


def query_character(char_name: str) -> Dict[str, Any]:
    """基于统一结构化角色库精准调取声音指纹与 06 家族谱系"""
    matched_recs = ch_core.resolve_characters(char_name)
    results = []
    for rec in matched_recs:
        results.append({
            "id": rec["id"],
            "canonical_name": rec["canonical_name"],
            "character": rec["display_title"],
            "source": " + ".join(rec.get("sources", [])),
            "sections": rec.get("sections", {}),
            "ooc_ban": rec.get("ooc_ban", ""),
            "catchphrases": rec.get("catchphrases", ""),
            "high_freq_lines": rec.get("high_freq_lines", ""),
            "sample_dialogue": rec.get("sample_dialogue", ""),
            "family_bio": rec.get("family_bio", ""),
        })
    return {
        "query": char_name,
        "matched_count": len(results),
        "results": results,
    }


def query_timeline(year: Any) -> Dict[str, Any]:
    """查询指定甲龙历年份、跨年区间（如 423~425）或历史大事件（联合 world_events + 02 编年史）"""
    year_str = str(year).strip()
    range_m = re.match(r"^(-?\d+)\s*[~～\-至到]\s*(-?\d+)$", year_str)
    year_range = None
    year_num = None
    if range_m:
        y1, y2 = int(range_m.group(1)), int(range_m.group(2))
        year_range = (min(y1, y2), max(y1, y2))
    else:
        num_match = re.search(r"\d+", year_str)
        year_num = num_match.group(0) if num_match else None

    merged_events: List[Dict[str, Any]] = []

    for ev in wc_core.load_world_events():
        ey = int(ev["year"])
        hit = False
        if year_range and (year_range[0] <= ey <= year_range[1]):
            hit = True
        elif year_num and str(ey) == year_num:
            hit = True
        elif (not year_range and not year_num) and (year_str.lower() in (ev["title"] + ev["impact"]).lower()):
            hit = True
        if hit:
            merged_events.append({
                "file": "data/world_events.json",
                "section": f"世界时钟 · 甲龙历 {ey} 年 ({ev['region']})",
                "line_number": 0,
                "snippet": f"【{ev['title']}】{ev['impact']}",
            })

    chronicle_file = os.path.join(KNOWLEDGE_DIR, "02_殿堂级万年世界编年史.md")
    if not os.path.exists(chronicle_file):
        return {"year": year_str, "matched_count": len(merged_events), "events": merged_events}

    with open(chronicle_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    raw_hits = []
    current_header = ""
    target_years = (
        [str(y) for y in range(year_range[0], year_range[1] + 1)]
        if year_range
        else ([year_num] if year_num else [])
    )
    year_patterns = [
        re.compile(rf"(?:甲龙历\s*{re.escape(yn)}\s*年|【时代{re.escape(yn)}】|前{re.escape(yn)}年|(?<!\d){re.escape(yn)}\s*年)")
        for yn in target_years
    ]

    for i, line in enumerate(lines):
        line_str = line.strip()
        if line_str.startswith("#"):
            current_header = line_str.lstrip("#").strip()
        matched = (
            any(yp.search(line_str) for yp in year_patterns)
            if year_patterns
            else (year_str.lower() in line_str.lower())
        )
        if matched:
            raw_hits.append((i, current_header))

    last_line_idx = -999
    for line_idx, header in raw_hits:
        if line_idx - last_line_idx <= 3:
            continue
        last_line_idx = line_idx
        start_idx = max(0, line_idx - 1)
        end_idx = min(len(lines), line_idx + 4)
        merged_events.append({
            "file": os.path.basename(chronicle_file),
            "section": header,
            "line_number": line_idx + 1,
            "snippet": "\n".join(lines[j].strip() for j in range(start_idx, end_idx)),
        })

    return {
        "year": year_str,
        "matched_count": len(merged_events),
        "events": merged_events,
    }


def query_dream(dream_input: Any) -> Dict[str, Any]:
    """从 05 模块快速查询人神在白房间对鲁迪乌斯的具体托梦档案"""
    dream_str = str(dream_input).strip()
    num_match = re.search(r"\d+", dream_str)
    dream_num = num_match.group(0) if num_match else None

    hitogami_file = os.path.join(KNOWLEDGE_DIR, "05_人神十次托梦全景与因果暗线.md")
    if not os.path.exists(hitogami_file):
        return {"error": "未找到 05 模块文件", "dream": dream_str, "matched_count": 0, "results": []}

    with open(hitogami_file, "r", encoding="utf-8") as f:
        content = f.read()

    pattern = re.compile(
        r"(####\s*【(人神第\d+次托梦[^\n]+)】\s*\n(.*?))(?=\n####|\n###|\n##|\n\d+\.|\Z)",
        re.DOTALL,
    )
    results = []
    for full_block, dream_title, body in pattern.findall(content):
        matched = (
            (f"第{dream_num}次" in dream_title)
            if dream_num
            else (dream_str.lower() in dream_title.lower() or dream_str.lower() in body.lower())
        )
        if matched:
            results.append({
                "dream_title": dream_title.strip(),
                "body": body.strip(),
                "full_text": full_block.strip(),
            })
    return {
        "query": dream_input,
        "matched_count": len(results),
        "results": results,
    }


def query_redundancy(story_input: Any) -> Dict[str, Any]:
    """从 06 模块快速查询《蛇足篇》（Redundancy）全部核心故事与外传史料"""
    query_str = str(story_input).strip()
    num_match = re.search(r"^\d+$", query_str)
    story_num = num_match.group(0) if num_match else None

    redundancy_file = os.path.join(KNOWLEDGE_DIR, "06_格雷拉特家族谱系与外传蛇足.md")
    if not os.path.exists(redundancy_file):
        return {"error": "未找到 06 模块文件", "query": query_str, "matched_count": 0, "results": []}

    with open(redundancy_file, "r", encoding="utf-8") as f:
        content = f.read()

    pattern = re.compile(
        r"(?:###\s*(?:2\.)?(\d+)\.?|\b(\d+)\.)\s*《([^》]+)》([^\n]*)\n(.*?)(?=\n(?:###\s*(?:2\.)?\d+\.?|\d+\.)\s*《|\n## |\Z)",
        re.DOTALL,
    )
    aliases_cfg = tu.load_aliases_config()
    redundancy_aliases = aliases_cfg.get("redundancy_story_aliases", {})
    clean_query = query_str.lower().strip()
    alias_target_num = redundancy_aliases.get(clean_query)
    tokens = [t for t in re.split(r"[\s\-_与和的·]+", clean_query) if t]

    results = []
    for sub_id, num_id, title, subtitle, body in pattern.findall(content):
        idx_str = sub_id if sub_id else num_id
        full_text_lower = f"{title} {subtitle} {body}".lower()
        matched = False
        if story_num:
            matched = idx_str == story_num
        elif alias_target_num:
            matched = str(alias_target_num) == idx_str
        elif clean_query in full_text_lower:
            matched = True
        elif tokens and all(t in full_text_lower for t in tokens):
            matched = True

        if matched:
            results.append({
                "id": int(idx_str),
                "title": f"《{title}》",
                "subtitle": subtitle.strip(" :："),
                "body": body.strip(),
            })

    return {
        "query": query_str,
        "matched_count": len(results),
        "results": results,
    }


def query_qa(question_kw: str) -> Dict[str, Any]:
    """从 data/qa.json 中检索最相关的高频问答与判定依据"""
    if not os.path.exists(QA_FILE):
        return {"error": "data/qa.json 不存在", "query": question_kw, "matched_count": 0, "results": []}

    with open(QA_FILE, "r", encoding="utf-8") as f:
        qa_payload = json.load(f)

    results = []
    kw_lower = question_kw.strip().lower()
    words = [w for w in re.split(r"[\s,，、]+", kw_lower) if w]

    for item in qa_payload.get("items", []):
        q = item.get("question", "")
        ans = item.get("answer_principle", "")
        hay = (q + " " + ans).lower()
        if kw_lower in hay or (words and any(w in hay for w in words)):
            results.append({
                "id": item.get("id", ""),
                "question": q,
                "answer_principle": ans,
                "link_text": item.get("link_text", ""),
                "link_url": item.get("link_url", ""),
            })

    return {
        "query": question_kw,
        "matched_count": len(results),
        "results": results,
    }


def query_canon() -> Dict[str, Any]:
    """获取【原史同调 / 顺应正史见证者模式】规范与每轮固化选项生成规则"""
    kb_08 = os.path.join(KNOWLEDGE_DIR, "08_模拟器运行规则_交互指令与检定系统.md")
    if not os.path.exists(kb_08):
        return {"error": "08 模块未找到", "matched": False}
    with open(kb_08, "r", encoding="utf-8") as f:
        content = f.read()
    m = re.search(r"(### 原史同调与顺应正史见证者模式规范\s*\n(.*?))(?=\n## |\Z)", content, re.DOTALL)
    body = m.group(2).strip() if m else ""
    return {
        "mode": "原史同调 / 顺应正史见证者模式 (Canonical Witness Mode)",
        "command": "/canon",
        "aliases": ["/顺应正史", "/原史同调"],
        "core_principle": "贴合原剧情发展，不对未来剧情做出改变，以见证者与同行者视角沉浸体验原汁原味的无职世界，坚决不产生蝴蝶效应",
        "option_rule": "AI 在每轮剧情推进后向玩家提供的 2~4 个行动建议分支中，必须显式提供并固化一条标识为【原史同调 / 顺应正史】的专属选项",
        "example_option": "【原史同调 / 顺应正史】：贴合原剧情发展，不对未来剧情做出改变（如：默默守候在旁，见证保罗与鲁迪的宿醉和解，不干涉正史走向）",
        "awakening_incantation": "【原史同调校准】：请锁定【顺应正史模式】，接下来的剧情严格贴合原剧情发展，不对未来走向做出改变，我将以见证者与同行者视角沉浸体验原汁原味的无职世界，不产生蝴蝶效应。请给出符合正史发展的推进与选项。",
        "raw_text": body,
    }


def query_keyword(
    keyword: str,
    module_filter: Optional[str] = None,
    max_results: int = 5,
) -> Dict[str, Any]:
    """在知识库中进行全文关键词检索（优先 SQLite FTS5 BM25，未建库时自动回退文本扫描）"""
    raw_tokens = [t.strip() for t in re.split(r"[\s,，、]+", keyword.strip()) if t.strip()]
    if not raw_tokens:
        return {"keyword": keyword, "module_filter": module_filter, "matched_count": 0, "results": []}

    token_groups = [expand_lore_token(t) for t in raw_tokens]

    fts_hits = db_core.fts_search_lore(token_groups, module_filter=module_filter, limit=max_results)
    if fts_hits:
        return {
            "keyword": keyword,
            "module_filter": module_filter,
            "engine": "fts5",
            "matched_count": len(fts_hits),
            "results": fts_hits,
        }

    target_files = get_knowledge_files(module_filter)
    all_candidates = []

    for fpath in target_files:
        with open(fpath, "r", encoding="utf-8") as f:
            lines = f.readlines()
        lines_lower = [ln.lower() for ln in lines]
        current_h2 = ""
        current_h3 = ""
        last_hit_line = -10

        for i, line in enumerate(lines):
            line_str = line.strip()
            if line_str.startswith("## "):
                current_h2 = line_str.lstrip("#").strip()
            elif line_str.startswith("### "):
                current_h3 = line_str.lstrip("#").strip()
            if not line_str:
                continue

            line_low = lines_lower[i]
            if not any(any(v in line_low for v in grp) for grp in token_groups):
                continue

            win_start = max(0, i - 6)
            win_end = min(len(lines), i + 7)
            win_text = "\n".join(lines_lower[win_start:win_end])
            if all(any(v in win_text for v in grp) for grp in token_groups):
                if i - last_hit_line <= 4:
                    continue
                last_hit_line = i
                same_line_groups = sum(1 for grp in token_groups if any(v in line_low for v in grp))
                score = same_line_groups * 20
                if any(
                    any(v in current_h2.lower() or v in current_h3.lower() for v in grp)
                    for grp in token_groups
                ):
                    score += 15

                start_line = max(0, i - 2)
                end_line = min(len(lines), i + 3)
                all_candidates.append({
                    "file": os.path.basename(fpath),
                    "h2": current_h2,
                    "h3": current_h3,
                    "line_number": i + 1,
                    "matched_line": line_str,
                    "snippet": "".join(lines[start_line:end_line]).strip(),
                    "score": score,
                })

    all_candidates.sort(key=lambda x: (-x["score"], x["file"], x["line_number"]))
    hits = all_candidates[:max_results]
    for h in hits:
        h.pop("score", None)

    return {
        "keyword": keyword,
        "module_filter": module_filter,
        "engine": "scan",
        "matched_count": len(hits),
        "results": hits,
    }
