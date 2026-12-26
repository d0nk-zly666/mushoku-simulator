# -*- coding: utf-8 -*-
"""
周目回合差分审计与叙事遥测统计引擎 (core/analytics.py)
====================================================================
职责：
1. `build_run_diff`  : 按轮次展示状态变化轨迹（纪年/地点/魔力/伤势/道具/伏笔/NPC认知/蝴蝶效应）；
2. `build_run_stats` : 汇总周目体量、对白心声密度、角色出场榜、检定胜率与伏笔收束进度；
3. 纯数据输出与终端报表渲染解耦，供 CLI (`diff` / `stats`) 与阅读馆共享。
"""

from collections import Counter
from typing import Any, Dict, List, Optional

from .state_store import get_active_run_id, load_episodes, load_rolls, load_run_state


def build_run_diff(run_id: Optional[str] = None, last_n: int = 8) -> Dict[str, Any]:
    rid = run_id or get_active_run_id()
    if not rid:
        raise RuntimeError("当前无活跃周目")
    st = load_run_state(rid)
    if not st:
        raise FileNotFoundError(f"未找到周目 `{rid}`")

    eps = load_episodes(rid)
    entries: List[Dict[str, Any]] = []
    prev_year = None
    prev_loc = ""
    for ep in eps:
        delta = dict(ep.get("delta") or {})
        # 对旧话次未存结构化 delta 的记录，按相邻账本自动补齐纪年与地点迁移轨迹
        if not delta:
            cur_y = ep.get("year")
            cur_loc = ep.get("location") or ""
            if prev_year is not None and cur_y is not None and cur_y != prev_year:
                delta["year"] = [prev_year, cur_y]
            if prev_loc and cur_loc and cur_loc != prev_loc:
                delta["location"] = [prev_loc, cur_loc]
        if ep.get("year") is not None:
            prev_year = ep.get("year")
        if ep.get("location"):
            prev_loc = ep.get("location")

        entries.append({
            "turn": ep.get("turn"),
            "title": ep.get("title", ""),
            "year": ep.get("year"),
            "location": ep.get("location", ""),
            "word_count": ep.get("word_count", 0),
            "cast": ep.get("cast", []),
            "delta": delta,
        })

    shown = entries[-last_n:] if last_n > 0 else entries
    return {
        "run_id": rid,
        "protagonist": st["protagonist"]["name"],
        "total_turns": len(entries),
        "shown_turns": len(shown),
        "entries": shown,
    }


def _format_delta_brief(delta: Dict[str, Any]) -> List[str]:
    bits: List[str] = []
    if "year" in delta:
        bits.append(f"纪年 {delta['year'][0]}→{delta['year'][1]}")
    if "month" in delta:
        bits.append(f"月份 {delta['month'][0]}→{delta['month'][1]}")
    if "location" in delta:
        bits.append(f"地点 {delta['location'][0] or '—'}→{delta['location'][1]}")
    if "mana_pct" in delta:
        bits.append(f"魔力 {delta['mana_pct'][0]}%→{delta['mana_pct'][1]}%")
    if "health" in delta:
        bits.append(f"健康 {delta['health'][0]}→{delta['health'][1]}")
    if delta.get("injuries_added"):
        bits.append(f"+伤势:{','.join(delta['injuries_added'])}")
    if delta.get("injuries_healed"):
        bits.append(f"-伤势:{','.join(delta['injuries_healed'])}")
    if delta.get("items_added"):
        bits.append(f"+物品:{','.join(delta['items_added'][:3])}")
    if delta.get("items_removed"):
        bits.append(f"-物品:{','.join(delta['items_removed'][:3])}")
    if delta.get("threads_added"):
        bits.append(f"+伏笔:{len(delta['threads_added'])}项")
    if delta.get("threads_resolved"):
        bits.append(f"✓回收伏笔:{len(delta['threads_resolved'])}项")
    if delta.get("butterflies_added"):
        bits.append(f"🦋蝴蝶效应:{delta['butterflies_added'][0][:20]}")
    if delta.get("npc_changes"):
        bits.append("NPC:" + "、".join(delta["npc_changes"][:4]))
    return bits


def print_run_diff(data: Dict[str, Any]) -> None:
    print("=" * 74)
    print(f"🧭 回合状态差分轨迹 [{data['run_id']} · {data['protagonist']}]（展示近 {data['shown_turns']}/{data['total_turns']} 话）")
    print("=" * 74)
    if not data["entries"]:
        print("  （暂无已归档章节）")
        print("=" * 74)
        return
    for e in data["entries"]:
        yr = f"甲龙历{e['year']}年" if e.get("year") else ""
        bits = _format_delta_brief(e.get("delta") or {})
        delta_s = " ｜ ".join(bits) if bits else "（平稳推进，无显著状态字段跳变）"
        print(f"  第{int(e['turn'] or 0):03d}话《{e['title']}》 {yr} ({e['word_count']:,}字)")
        print(f"     Δ {delta_s}")
    print("=" * 74)


def build_run_stats(run_id: Optional[str] = None) -> Dict[str, Any]:
    rid = run_id or get_active_run_id()
    if not rid:
        raise RuntimeError("当前无活跃周目")
    st = load_run_state(rid)
    if not st:
        raise FileNotFoundError(f"未找到周目 `{rid}`")

    eps = load_episodes(rid)
    rolls = load_rolls(rid)
    word_counts = [int(e.get("word_count", 0)) for e in eps]
    total_words = sum(word_counts)
    total_dialogues = sum(int(e.get("dialogues", 0)) for e in eps)
    total_monologues = sum(int(e.get("monologues", 0)) for e in eps)
    years = [int(e["year"]) for e in eps if e.get("year") is not None]

    cast_counter: Counter = Counter()
    for e in eps:
        for c in e.get("cast", []):
            cast_counter[c] += 1

    roll_total = len(rolls)
    roll_wins = sum(1 for r in rolls if r.get("success"))
    roll_crits = sum(1 for r in rolls if r.get("tier") == "大成功")
    roll_fumbles = sum(1 for r in rolls if r.get("tier") == "大失败")

    threads = st.get("threads", [])
    open_threads = [t for t in threads if t.get("status") == "open"]
    resolved_threads = [t for t in threads if t.get("status") == "resolved"]
    cur_year = int(st["time_location"]["year"])
    overdue_threads = [t for t in open_threads if t.get("due_year") is not None and int(t["due_year"]) <= cur_year]

    npcs = st.get("npcs", [])
    blind_npcs = [n["name"] for n in npcs if n.get("unaware_of")]

    return {
        "run_id": rid,
        "protagonist": st["protagonist"]["name"],
        "game_mode": st["meta"].get("game_mode", "canon"),
        "turn": int(st["meta"].get("turn", 0)),
        "current_year": cur_year,
        "age": int(st["protagonist"]["age"]),
        "divergence_pct": float(st["canon"].get("divergence_pct", 100.0)),
        "butterflies_count": len(st["canon"].get("butterflies", [])),
        "episodes_count": len(eps),
        "total_words": total_words,
        "avg_words": round(total_words / len(eps)) if eps else 0,
        "min_words": min(word_counts) if word_counts else 0,
        "max_words": max(word_counts) if word_counts else 0,
        "avg_dialogues": round(total_dialogues / len(eps), 1) if eps else 0.0,
        "avg_monologues": round(total_monologues / len(eps), 1) if eps else 0.0,
        "year_span": [min(years), max(years)] if years else [cur_year, cur_year],
        "top_cast": [{"name": k, "appearances": v} for k, v in cast_counter.most_common(8)],
        "rolls": {
            "total": roll_total,
            "wins": roll_wins,
            "win_rate_pct": round(roll_wins * 100.0 / roll_total, 1) if roll_total else 0.0,
            "crits": roll_crits,
            "fumbles": roll_fumbles,
        },
        "threads": {
            "total": len(threads),
            "open": len(open_threads),
            "resolved": len(resolved_threads),
            "overdue": len(overdue_threads),
        },
        "npcs": {
            "total": len(npcs),
            "with_info_gap": len(blind_npcs),
            "blind_names": blind_npcs,
        },
    }


def print_run_stats(st_data: Dict[str, Any]) -> None:
    print("=" * 72)
    print(f"📊 周目叙事与因果遥测报告 [{st_data['run_id']} · {st_data['protagonist']}]")
    print("=" * 72)
    print(
        f"  连载进度 : 第 {st_data['turn']} 轮 / {st_data['episodes_count']} 话 | "
        f"模式: {st_data['game_mode']} | 同调率: {st_data['divergence_pct']:.1f}%（蝴蝶效应 {st_data['butterflies_count']} 项）"
    )
    print(
        f"  体量密度 : 累计 {st_data['total_words']:,} 汉字 | 均话 {st_data['avg_words']:,} 字 "
        f"(区间 {st_data['min_words']:,}~{st_data['max_words']:,})"
    )
    print(f"  节奏指标 : 均话对白 {st_data['avg_dialogues']} 句「」 | 均话心声 {st_data['avg_monologues']} 处『』")
    ys = st_data["year_span"]
    print(f"  时间跨度 : 甲龙历 {ys[0]}~{ys[1]} 年（当前 {st_data['current_year']} 年，{st_data['age']} 岁）")
    r = st_data["rolls"]
    if r["total"]:
        print(f"  四维检定 : 共 {r['total']} 次 | 胜率 {r['win_rate_pct']}% ({r['wins']}/{r['total']}) | 大成功 {r['crits']} / 大失败 {r['fumbles']}")
    else:
        print("  四维检定 : 暂无公开 /roll 记录")
    th = st_data["threads"]
    print(f"  伏笔追踪 : 未解 {th['open']} / 已收 {th['resolved']} / 到期待收 {th['overdue']}（共 {th['total']} 条）")
    np = st_data["npcs"]
    blind_s = f"（信息差角色：{'、'.join(np['blind_names'])}）" if np["blind_names"] else ""
    print(f"  羁绊网络 : 已登记 {np['total']} 位 NPC{blind_s}")
    if st_data["top_cast"]:
        top_s = "、".join(f"{x['name']}({x['appearances']}话)" for x in st_data["top_cast"][:6])
        print(f"  高频同框 : {top_s}")
    print("=" * 72)
