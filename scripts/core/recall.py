# -*- coding: utf-8 -*-
"""
周目双轨历史记忆回溯引擎 3.0 (core/recall.py)
====================================================================
双轨融合检索当前周目全部历史记忆：
1. 结构化记忆层：联合检索 state.json（伏笔、NPC 已知/信息差/备注、蝴蝶效应、事件日志、随身物、目标）、
   episodes.jsonl（摘要/钩子）与 rolls.jsonl（历史公开检定记录）；
2. 章节全文层：优先调用周目增量 FTS5 记忆缓存（`core/run_index.py` -> `memory.db`）毫秒级过滤候选章
   并融合 BM25 相关性，支持同义译名扩展、话号区间过滤（--from-turn/--to-turn）与纯对白/心声过滤（--dialogue）。
"""

import glob
import os
import re
from typing import Any, Dict, List, Optional

from .characters import resolve_characters
from .paths import resolve_runtime_path
from .run_index import fts_filter_run_chapters
from .state_store import get_active_run_id, load_episodes, load_rolls, load_run_state
from .text_utils import expand_synonyms

_DIALOGUE_LINE_RE = re.compile(r"(?:「[^」\n]+」|『[^』\n]+』)")


def _expand_recall_terms(token: str) -> List[str]:
    expanded: List[str] = list(expand_synonyms(token))
    for rec in resolve_characters(token):
        expanded.append(rec["canonical_name"])
        for a in rec.get("aliases", []):
            if 2 <= len(a) <= 8 and not re.search(r"[A-Za-z/()（）]", a):
                expanded.append(a)
    return sorted(set(expanded), key=len, reverse=True)


def _search_structured_memory(
    st: Optional[Dict[str, Any]],
    episodes: List[Dict[str, Any]],
    rolls: List[Dict[str, Any]],
    group_res: List[re.Pattern],
    from_turn: Optional[int] = None,
    to_turn: Optional[int] = None,
) -> List[Dict[str, Any]]:
    hits: List[Dict[str, Any]] = []
    if st:
        for th in st.get("threads", []):
            hay = f"{th.get('id', '')} {th.get('title', '')} {' '.join(th.get('related_npcs', []))} {th.get('note', '')}"
            if all(r.search(hay) for r in group_res):
                hits.append({
                    "source": "伏笔追踪",
                    "tag": f"[{th.get('id')}|{th.get('status')}]",
                    "text": f"{th.get('title', '')}" + (f" — {th['note']}" if th.get("note") else ""),
                })
        for npc in st.get("npcs", []):
            for k in npc.get("knows", []):
                if all(r.search(f"{npc['name']} {k}") for r in group_res):
                    hits.append({"source": "NPC已知", "tag": npc["name"], "text": k})
            for u in npc.get("unaware_of", []):
                if all(r.search(f"{npc['name']} {u}") for r in group_res):
                    hits.append({"source": "NPC信息差", "tag": npc["name"], "text": u})
            if npc.get("notes") and all(r.search(f"{npc['name']} {npc['notes']}") for r in group_res):
                hits.append({"source": "NPC备注", "tag": npc["name"], "text": npc["notes"]})
        for it in st.get("inventory", []):
            if all(r.search(it) for r in group_res):
                hits.append({"source": "随身物", "tag": "装备", "text": it})
        for g in st.get("goals", []):
            if all(r.search(g) for r in group_res):
                hits.append({"source": "当前目标", "tag": "目标", "text": g})
        for bf in st.get("canon", {}).get("butterflies", []):
            if all(r.search(bf) for r in group_res):
                hits.append({"source": "蝴蝶效应", "tag": "正史偏离", "text": bf})
        for ev in st.get("event_log", []):
            if all(r.search(f"{ev.get('when', '')} {ev.get('event', '')}") for r in group_res):
                hits.append({"source": "事件日志", "tag": ev.get("when", ""), "text": ev.get("event", "")})

    for rl in rolls:
        tno = rl.get("turn")
        if tno is not None:
            if from_turn is not None and int(tno) < from_turn:
                continue
            if to_turn is not None and int(tno) > to_turn:
                continue
        hay = f"{rl.get('action', '')} {rl.get('tier', '')} {rl.get('style', '')} {rl.get('enemy_style', '')} {rl.get('consequence_hint', '')}"
        if all(r.search(hay) for r in group_res):
            t_lbl = f"第{int(tno):03d}话" if tno is not None else "检定"
            hits.append({
                "source": "公开检定",
                "tag": t_lbl,
                "text": f"{rl.get('action', '')} -> {rl.get('tier', '')} ({rl.get('total')} vs DC {rl.get('dc')})",
            })

    for ep in episodes:
        tno = ep.get("turn")
        if tno is not None:
            if from_turn is not None and int(tno) < from_turn:
                continue
            if to_turn is not None and int(tno) > to_turn:
                continue
        hay = f"{ep.get('title', '')} {ep.get('summary', '')} {ep.get('cliffhanger', '')}"
        if all(r.search(hay) for r in group_res):
            hits.append({
                "source": "账本摘要",
                "tag": f"第{int(tno):03d}话" if tno is not None else ep.get("title", ""),
                "text": ep.get("cliffhanger") or ep.get("summary", "")[:160],
            })
    return hits[:15]


def recall_in_run(
    keyword: str,
    run_id: Optional[str] = None,
    limit: int = 6,
    context_lines: int = 2,
    from_turn: Optional[int] = None,
    to_turn: Optional[int] = None,
    dialogue_only: bool = False,
    include_state: bool = True,
) -> Dict[str, Any]:
    rid = run_id or get_active_run_id()
    if not rid:
        return {"error": "未找到活跃周目", "matches": [], "state_hits": []}

    st = load_run_state(rid)
    ch_dir = resolve_runtime_path(st["meta"]["chapter_dir"]) if st else resolve_runtime_path(f"chapters/{rid}")
    episodes = load_episodes(rid)
    rolls = load_rolls(rid)
    ep_by_file = {os.path.basename(e.get("chapter_file", "")): e for e in episodes}

    raw_tokens = [t.strip() for t in re.split(r"[\s,，、+]+", keyword.strip()) if t.strip()]
    if not raw_tokens:
        return {"run_id": rid, "keyword": keyword, "matches": [], "state_hits": []}

    token_groups = [_expand_recall_terms(t) for t in raw_tokens]
    group_res = [
        re.compile("|".join(re.escape(v) for v in grp), re.IGNORECASE)
        for grp in token_groups
    ]

    state_hits = (
        _search_structured_memory(st, episodes, rolls, group_res, from_turn=from_turn, to_turn=to_turn)
        if include_state and not dialogue_only
        else []
    )

    files = sorted(glob.glob(os.path.join(ch_dir, "*.md")))
    fts_ranks = fts_filter_run_chapters(rid, token_groups, from_turn=from_turn, to_turn=to_turn, auto_sync=True)
    engine = "fts5" if fts_ranks is not None else "scan"

    scanned = 0
    hits: List[Dict[str, Any]] = []

    for fpath in files:
        bn = os.path.basename(fpath)
        ep_meta = ep_by_file.get(bn, {})
        m_no = re.search(r"第(\d+)话", bn)
        turn_no = ep_meta.get("turn") or (int(m_no.group(1)) if m_no else None)
        if turn_no is not None:
            if from_turn is not None and int(turn_no) < from_turn:
                continue
            if to_turn is not None and int(turn_no) > to_turn:
                continue
        if fts_ranks is not None and bn not in fts_ranks:
            continue
        scanned += 1

        with open(fpath, "r", encoding="utf-8") as f:
            text = f.read()
        if not all(r.search(text) for r in group_res):
            continue
        lines = text.splitlines()
        snippets = []
        last_l = -10
        for idx, ln in enumerate(lines):
            if dialogue_only and not _DIALOGUE_LINE_RE.search(ln):
                continue
            if not any(r.search(ln) for r in group_res):
                continue
            w_s, w_e = max(0, idx - 8), min(len(lines), idx + 9)
            win = "\n".join(lines[w_s:w_e])
            if all(r.search(win) for r in group_res):
                if idx - last_l <= 4:
                    continue
                last_l = idx
                c_s, c_e = max(0, idx - context_lines), min(len(lines), idx + context_lines + 1)
                ctx = "\n".join(f"  L{i+1:03d}: {lines[i].strip()}" for i in range(c_s, c_e) if lines[i].strip())
                snippets.append({"line": idx + 1, "context": ctx})
                if len(snippets) >= 3:
                    break
        if not snippets and not dialogue_only:
            for idx, ln in enumerate(lines):
                if group_res[0].search(ln):
                    snippets.append({"line": idx + 1, "context": f"  L{idx+1:03d}: {ln.strip()[:160]}"})
                    break

        if not snippets:
            continue

        bm25_bonus = int(min(20, max(0.0, -fts_ranks[bn]))) if (fts_ranks is not None and bn in fts_ranks) else 0
        hits.append({
            "turn": turn_no,
            "file": bn,
            "absolute_path": os.path.abspath(fpath),
            "title": ep_meta.get("title", os.path.splitext(bn)[0]),
            "snippets": snippets,
            "score": len(snippets) * 10 + sum(len(r.findall(text)) for r in group_res) + bm25_bonus,
        })

    hits.sort(key=lambda x: (-x["score"], x.get("turn") or 0))
    return {
        "run_id": rid,
        "keyword": keyword,
        "engine": engine,
        "dialogue_only": dialogue_only,
        "from_turn": from_turn,
        "to_turn": to_turn,
        "total_chapters_on_disk": len(files),
        "total_chapters_scanned": scanned,
        "matched_chapters": len(hits),
        "state_hits": state_hits,
        "matches": hits[:limit],
    }


def print_recall_report(data: Dict[str, Any]) -> None:
    print("=" * 72)
    flags = []
    if data.get("dialogue_only"):
        flags.append("仅对白/心声")
    if data.get("from_turn") is not None or data.get("to_turn") is not None:
        flags.append(f"话号 {data.get('from_turn') or 1}~{data.get('to_turn') or '最新'}")
    if data.get("engine"):
        flags.append(data["engine"].upper())
    flag_s = f" [{', '.join(flags)}]" if flags else ""
    print(f"🧠 周目双轨记忆回溯 [{data.get('run_id', '')}]{flag_s} | 关键词: 「{data.get('keyword', '')}」")
    print(
        f"   结构化记忆命中: {len(data.get('state_hits', []))} 条 | "
        f"细扫章节: {data.get('total_chapters_scanned', 0)}/{data.get('total_chapters_on_disk', data.get('total_chapters_scanned', 0))} 话 | 正文命中: {data.get('matched_chapters', 0)} 话"
    )
    print("=" * 72)

    if data.get("state_hits"):
        print("\n📌 【结构化档案记忆命中】（伏笔 / NPC认知 / 随身物 / 检定 / 事件日志 / 账本摘要）：")
        for sh in data["state_hits"]:
            print(f"  • [{sh['source']}·{sh['tag']}] {sh['text']}")

    if not data.get("matches") and not data.get("state_hits"):
        print("  （本周目结构化档案与已写章节中均未找到相关记录）")
        print("=" * 72)
        return

    for item in data.get("matches", []):
        t_str = f"第{item['turn']:03d}话" if item.get("turn") else item["file"]
        print(f"\n▶ [{t_str}] {item['title']}")
        print(f"  路径: {item['absolute_path']}")
        for sn in item["snippets"]:
            print(sn["context"])
    print("=" * 72)
