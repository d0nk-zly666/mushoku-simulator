# -*- coding: utf-8 -*-
"""
世界时钟与岁月流转结算引擎 (core/world_clock.py)
====================================================================
真正实现「世界不围绕玩家运转」：
1. 章节时空自洽核验（存档纪年 vs 原著 manifest 章节年份）；
2. 12 位非鲁迪原著主角舞台在场雷达（防把留守或分路角色瞬移进主线现场）；
3. 世界时钟后台脉冲（根据当前甲龙历年份与所在大区，自动提示本地/全球暗流）；
4. 岁月流转结算（/timeskip：精确月份年龄推算、区间 NPC 岁数无损增长、跨期到期伏笔预警、原子写盘）。
"""

import json
import os
import re
from typing import Any, Dict, List, Optional

from .paths import CANON_TIMELINE_FILE, WORLD_EVENTS_FILE
from .schema import compute_exact_age, infer_season
from .state_store import load_active_state, record_history_snapshot, save_run_state, save_snapshot

_TIMELINE_CACHE: Optional[Dict[int, Dict[str, Any]]] = None
_TIMELINE_MTIME: float = -1.0
_CAST_PRESENCE_CACHE: Optional[Dict[str, Dict[str, str]]] = None
_EVENTS_CACHE: Optional[List[Dict[str, Any]]] = None
_EVENTS_MTIME: float = -1.0


def clear_caches() -> None:
    global _TIMELINE_CACHE, _TIMELINE_MTIME, _CAST_PRESENCE_CACHE, _EVENTS_CACHE, _EVENTS_MTIME
    _TIMELINE_CACHE = None
    _TIMELINE_MTIME = -1.0
    _CAST_PRESENCE_CACHE = None
    _EVENTS_CACHE = None
    _EVENTS_MTIME = -1.0


def load_timeline_map() -> Dict[int, Dict[str, Any]]:
    global _TIMELINE_CACHE, _TIMELINE_MTIME, _CAST_PRESENCE_CACHE
    mtime = os.path.getmtime(CANON_TIMELINE_FILE) if os.path.exists(CANON_TIMELINE_FILE) else -1.0
    if _TIMELINE_CACHE is not None and mtime == _TIMELINE_MTIME:
        return _TIMELINE_CACHE
    if not os.path.exists(CANON_TIMELINE_FILE):
        return {}
    with open(CANON_TIMELINE_FILE, "r", encoding="utf-8") as f:
        raw = json.load(f)
    _TIMELINE_CACHE = {int(x["id"]): x for x in raw.get("chapters", [])}
    _CAST_PRESENCE_CACHE = raw.get("cast_presence_by_vol", {})
    _TIMELINE_MTIME = mtime
    return _TIMELINE_CACHE


def check_protagonist_presence(protagonist: str, chapter_id: Optional[int]) -> Optional[Dict[str, Any]]:
    """
    校验非鲁迪原著主角（覆盖 12 位主要角色）在目标正史章节是否真在主线舞台：
    若不在现场，返回明确分流提醒防瞬移穿帮。
    """
    if not protagonist or not chapter_id:
        return None
    meta = get_chapter_meta(chapter_id)
    if not meta:
        return None
    load_timeline_map()
    from .characters import resolve_characters

    resolved = resolve_characters(protagonist)
    canon_name = resolved[0]["canonical_name"] if len(resolved) == 1 else protagonist.strip()
    if canon_name == "鲁迪乌斯":
        return {"in_scene": True, "protagonist": canon_name, "note": ""}

    pov = meta.get("pov", "")
    if canon_name in pov or (canon_name == "希露菲叶特" and "希露菲" in pov):
        return {"in_scene": True, "protagonist": canon_name, "note": ""}

    vnum_str = str(meta.get("volume_num", 0))
    vol_map = (_CAST_PRESENCE_CACHE or {}).get(canon_name, {})
    status = vol_map.get(vnum_str) or vol_map.get(int(vnum_str))  # type: ignore[arg-type]
    if not status or status == "in_scene":
        return {"in_scene": True, "protagonist": canon_name, "note": ""}

    return {
        "in_scene": False,
        "protagonist": canon_name,
        "chapter_region": meta.get("region", ""),
        "protagonist_whereabouts": status,
        "advice": (
            f"原著本章主舞台位于「{meta.get('region', '')}」，但正史此刻 {canon_name} 实际在「{status}」。"
            f"严禁强行瞬移到主线现场！建议走当前留守/独立视角日常，或改用 `prepare --free` 自由推演。"
        ),
    }


def load_world_events() -> List[Dict[str, Any]]:
    global _EVENTS_CACHE, _EVENTS_MTIME
    mtime = os.path.getmtime(WORLD_EVENTS_FILE) if os.path.exists(WORLD_EVENTS_FILE) else -1.0
    if _EVENTS_CACHE is not None and mtime == _EVENTS_MTIME:
        return _EVENTS_CACHE
    if not os.path.exists(WORLD_EVENTS_FILE):
        return []
    with open(WORLD_EVENTS_FILE, "r", encoding="utf-8") as f:
        raw = json.load(f)
    _EVENTS_CACHE = raw.get("events", [])
    _EVENTS_MTIME = mtime
    return _EVENTS_CACHE


def get_chapter_meta(chapter_id: int) -> Optional[Dict[str, Any]]:
    return load_timeline_map().get(int(chapter_id))


def check_timeline_consistency(state_year: Optional[int], chapter_id: Optional[int]) -> Optional[Dict[str, Any]]:
    if state_year is None or not chapter_id:
        return None
    meta = get_chapter_meta(chapter_id)
    if not meta:
        return None
    ys, ye = int(meta["year_start"]), int(meta["year_end"])
    ok = (ys - 1) <= state_year <= (ye + 1)
    return {
        "state_year": state_year,
        "chapter_id": chapter_id,
        "chapter_years": f"{ys}" if ys == ye else f"{ys}~{ye}",
        "chapter_pov": meta.get("pov", "鲁迪乌斯"),
        "chapter_arc": meta.get("arc", ""),
        "pacing_advice": meta.get("pacing_advice", ""),
        "ok": ok,
        "warning": None
        if ok
        else f"时空错位警告：存档纪年为甲龙历 {state_year} 年，但目标原著章 [ID:{chapter_id:03d}] 对应 {ys}~{ye} 年（{meta['arc']}），请核查纪年或章节进度！",
    }


def get_world_pulse(year: int, region: str = "") -> Dict[str, Any]:
    """拉取当年正在发生的事件 + 明年即将逼近的大事件（后台世界暗流）"""
    events = load_world_events()
    current_year_events = []
    upcoming_events = []

    for ev in events:
        ey = int(ev["year"])
        if ey == year:
            ev_tokens = [tok for tok in re.split(r"[·＞>\s/]+", ev["region"]) if len(tok) >= 2]
            reg_tokens = [tok for tok in re.split(r"[·＞>\s/]+", region) if len(tok) >= 2]
            local_flag = bool(
                region
                and (
                    any(tok in region for tok in ev_tokens)
                    or any(tok in ev["region"] for tok in reg_tokens)
                )
            )
            current_year_events.append({**ev, "is_local": local_flag})
        elif year < ey <= year + 1:
            upcoming_events.append(ev)

    return {
        "year": year,
        "current_events": current_year_events,
        "upcoming_events": upcoming_events,
    }


def age_npc_string(age_str: str, delta_years: int) -> str:
    """无损递增 NPC 年龄文本，同时支持单数（16岁->18岁）与区间（15~16岁->17~18岁）"""
    if not age_str or delta_years <= 0:
        return age_str or (f"+{delta_years}年" if delta_years > 0 else "未知")
    # 区间年龄（如 15~16岁 / 15-16岁）
    m_range = re.search(r"(\d+)\s*([~～\-])\s*(\d+)", age_str)
    if m_range:
        a1, sep, a2 = int(m_range.group(1)), m_range.group(2), int(m_range.group(3))
        replaced = f"{a1 + delta_years}{sep}{a2 + delta_years}"
        return age_str[: m_range.start()] + replaced + age_str[m_range.end() :]
    m_single = re.search(r"(\d+)", age_str)
    if m_single:
        a = int(m_single.group(1))
        return age_str[: m_single.start()] + str(a + delta_years) + age_str[m_single.end() :]
    return f"{age_str}(+{delta_years}年)"


def plan_timeskip(
    to_year: int,
    to_month: Optional[int] = None,
    season: Optional[str] = None,
    location: Optional[str] = None,
    apply: bool = False,
    note: str = "",
) -> Dict[str, Any]:
    st = load_active_state()
    if not st:
        raise RuntimeError("当前无活跃周目存档")

    from_year = int(st["time_location"]["year"])
    if to_year < from_year:
        raise ValueError(f"快进目标年份 ({to_year}) 不能早于当前纪年 ({from_year})")

    delta_years = to_year - from_year
    birth_year = int(st["protagonist"]["birth_year"])
    birth_month = st["protagonist"].get("birth_month")
    old_age = int(st["protagonist"]["age"])
    new_age = max(old_age, compute_exact_age(birth_year, to_year, birth_month, to_month))

    events = load_world_events()
    span_events = [ev for ev in events if from_year <= int(ev["year"]) <= to_year]
    hitogami_alerts = [ev for ev in span_events if ev.get("hitogami_related")]

    # 检查跨期内将到期或超期的未解伏笔
    due_threads = [
        th for th in st.get("threads", [])
        if th.get("status") == "open"
        and th.get("due_year") is not None
        and int(th["due_year"]) <= to_year
    ]

    npc_aging = []
    for npc in st.get("npcs", []):
        age_str = npc.get("age", "")
        new_age_s = age_npc_string(age_str, delta_years) if age_str else f"+{delta_years}年"
        npc_aging.append({"name": npc["name"], "old_age": age_str or "未知", "new_age": new_age_s})

    snapshot_before = None
    if apply:
        record_history_snapshot(st, label=f"before_timeskip_{from_year}to{to_year}")
        snapshot_before, _ = save_snapshot(
            name=f"{st['meta']['run_id']}_before_skip_{from_year}to{to_year}",
            state=st,
        )
        st["time_location"]["year"] = to_year
        if to_month is not None:
            st["time_location"]["month"] = to_month
            st["time_location"]["season"] = season or infer_season(to_month)
        elif season:
            st["time_location"]["season"] = season
        if location:
            st["time_location"]["location"] = location
        st["protagonist"]["age"] = new_age
        for npc in st.get("npcs", []):
            if npc.get("age") and delta_years > 0:
                npc["age"] = age_npc_string(npc["age"], delta_years)
        ev_text = note or f"岁月流转：自甲龙历 {from_year} 年快进至 {to_year} 年（跨越 {delta_years} 年，主角 {new_age} 岁）"
        st["event_log"].insert(0, {"when": f"甲龙历 {from_year}~{to_year} 年", "event": ev_text})
        st["event_log"] = st["event_log"][:50]
        save_run_state(st, render_current=True, set_active=True)

    return {
        "run_id": st["meta"]["run_id"],
        "protagonist": st["protagonist"]["name"],
        "from_year": from_year,
        "to_year": to_year,
        "delta_years": delta_years,
        "old_age": old_age,
        "new_age": new_age,
        "span_events": span_events,
        "hitogami_alerts": hitogami_alerts,
        "due_threads": due_threads,
        "npc_aging": npc_aging,
        "applied": apply,
        "snapshot_before": snapshot_before,
    }


def print_timeskip_report(res: Dict[str, Any]) -> None:
    print("=" * 74)
    tag = "已原子写盘" if res["applied"] else "推演预览（加 --apply 写盘）"
    print(f"⏳ 【岁月流转结算底座】[{tag}] | {res['protagonist']} ({res['run_id']})")
    print("=" * 74)
    print(
        f"  1. 纪年与年龄 : 甲龙历 {res['from_year']} 年 -> {res['to_year']} 年（跨越 {res['delta_years']} 年） | "
        f"主角 {res['old_age']} 岁 -> {res['new_age']} 岁"
    )
    if res["npc_aging"]:
        aging_s = "、".join(f"{x['name']}({x['old_age']}→{x['new_age']})" for x in res["npc_aging"][:8])
        print(f"  2. 羁绊岁数   : {aging_s}")
    print(f"\n  3. 跨期六面世界大势（共 {len(res['span_events'])} 项不可逆/重大节点）：")
    if res["span_events"]:
        for ev in res["span_events"]:
            tag_h = " [人神暗线]" if ev.get("hitogami_related") else ""
            print(f"     • 甲龙历 {ev['year']} 年 ({ev['region']}): {ev['title']}{tag_h}")
            print(f"       {ev['impact']}")
    else:
        print("     • 该时间段为相对平稳过渡期，无全球级灾变节点。")
    if res.get("due_threads"):
        print(f"\n  4. 🧵 跨期到期/待收束伏笔（{len(res['due_threads'])} 项，切勿遗忘！）：")
        for th in res["due_threads"]:
            print(f"     • [{th['id']}] {th['title']} (预计甲龙历 {th['due_year']} 年)")
    if res["hitogami_alerts"]:
        print(f"\n  5. ⚠️ 人神暗线提醒：期间共有 {len(res['hitogami_alerts'])} 个与人神/龙神棋局相关的暗线节点，请按 hitogami.md 审慎判定。")
    if res["snapshot_before"]:
        print(f"\n  💾 快进前已自动留档保护 -> {res['snapshot_before']}")
    print("=" * 74)
