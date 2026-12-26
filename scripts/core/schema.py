# -*- coding: utf-8 -*-
"""
周目状态机 Schema v2 规范、自动迁移归一化与强校验引擎 (core/schema.py)
====================================================================
职责：
1. 定义 `state.json` 的权威数据结构（含 v2 新增一等公民 `threads` 伏笔/承诺追踪器）；
2. 提供幂等归一化 `normalize_state()`，无损兼容 v1 旧档升级；
3. 提供强校验 `validate_state()`，精准捕捉纪年/年龄自洽偏差、非法枚举、月份越界、
   伏笔编号重复、NPC 重复项与断链章节路径；
4. 提供精确年龄推算 `compute_exact_age()` 与魔力档位/季节推算，杜绝多处散落公式。
"""

import copy
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from .paths import now_iso, resolve_runtime_path
from .presets import infer_birth_month

STATE_SCHEMA_VERSION = 2

VALID_GAME_MODES = ("canon", "free")
VALID_OUTPUT_MODES = ("file", "chat")
VALID_COVERAGES = ("done", "half", "interlude")
VALID_THREAD_STATUSES = ("open", "resolved", "expired")
KNOWN_NPC_STAGES = ("陌生", "戒备", "同行", "亲近", "托付", "挚友", "死誓", "敌对", "宿敌")


def compute_mana_tier(mana_pct: int) -> str:
    if mana_pct >= 90:
        return "盈满"
    if mana_pct >= 60:
        return "充沛"
    if mana_pct >= 25:
        return "消耗"
    if mana_pct >= 5:
        return "濒竭"
    return "枯竭昏迷"


def infer_season(month: Optional[int], fallback: str = "春") -> str:
    if month is None:
        return fallback
    if month in (3, 4, 5):
        return "春"
    if month in (6, 7, 8):
        return "夏"
    if month in (9, 10, 11):
        return "秋"
    return "冬"


def compute_exact_age(
    birth_year: int,
    current_year: int,
    birth_month: Optional[int] = None,
    current_month: Optional[int] = None,
) -> int:
    """结合出生月份与当前月份精确计算周岁；若缺月份则按年份差推算"""
    age = current_year - birth_year
    if birth_month is not None and current_month is not None:
        if 1 <= birth_month <= 12 and 1 <= current_month <= 12 and current_month < birth_month:
            age -= 1
    return max(0, age)


def next_thread_id(threads: List[Dict[str, Any]]) -> str:
    max_num = 0
    for th in threads:
        m = re.match(r"^TH-(\d+)$", str(th.get("id", "")))
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"TH-{max_num + 1:03d}"


def normalize_thread(raw: Any, existing_threads: List[Dict[str, Any]], default_turn: int = 0) -> Dict[str, Any]:
    if isinstance(raw, str):
        return {
            "id": next_thread_id(existing_threads),
            "title": raw.strip(),
            "status": "open",
            "planted_turn": default_turn,
            "resolved_turn": None,
            "due_year": None,
            "related_npcs": [],
            "note": "",
        }
    rec = dict(raw) if isinstance(raw, dict) else {}
    status = str(rec.get("status") or "open").strip().lower()
    if status not in VALID_THREAD_STATUSES:
        status = "open"
    rel_npcs = rec.get("related_npcs") or []
    if isinstance(rel_npcs, str):
        rel_npcs = [x.strip() for x in re.split(r"[,，、/\s]+", rel_npcs) if x.strip()]
    due_y = rec.get("due_year")
    if isinstance(due_y, str) and re.match(r"^-?\d+$", due_y.strip()):
        due_y = int(due_y.strip())
    elif not isinstance(due_y, int):
        due_y = None
    return {
        "id": str(rec.get("id") or next_thread_id(existing_threads)).strip(),
        "title": str(rec.get("title") or "").strip(),
        "status": status,
        "planted_turn": int(rec.get("planted_turn") if rec.get("planted_turn") is not None else default_turn),
        "resolved_turn": int(rec["resolved_turn"]) if rec.get("resolved_turn") is not None else None,
        "due_year": due_y,
        "related_npcs": [str(x).strip() for x in rel_npcs if str(x).strip()],
        "note": str(rec.get("note") or "").strip(),
    }


def normalize_npc(raw: Dict[str, Any], default_turn: int = 0) -> Dict[str, Any]:
    knows = raw.get("knows") or []
    if isinstance(knows, str):
        knows = [knows] if knows.strip() else []
    unaware = raw.get("unaware_of") or []
    if isinstance(unaware, str):
        unaware = [unaware] if unaware.strip() else []
    return {
        "name": str(raw.get("name") or "").strip(),
        "age": str(raw.get("age") or "").strip(),
        "stage": str(raw.get("stage") or "同行").strip(),
        "relation": str(raw.get("relation") or "").strip(),
        "location": str(raw.get("location") or "").strip(),
        "knows": [str(x).strip() for x in knows if str(x).strip()],
        "unaware_of": [str(x).strip() for x in unaware if str(x).strip()],
        "last_seen_turn": int(raw.get("last_seen_turn") if raw.get("last_seen_turn") is not None else default_turn),
        "notes": str(raw.get("notes") or "").strip(),
    }


def normalize_state(state: Dict[str, Any]) -> Dict[str, Any]:
    """幂等升级并补齐 state.json 至 Schema v2，保证所有读写边界零 KeyError"""
    st = copy.deepcopy(state) if isinstance(state, dict) else {}
    st["schema_version"] = STATE_SCHEMA_VERSION

    meta = dict(st.get("meta") or {})
    rid = str(meta.get("run_id") or "default_run").strip()
    turn = int(meta.get("turn") or 0)
    game_mode = str(meta.get("game_mode") or "canon").strip()
    if game_mode not in VALID_GAME_MODES:
        game_mode = "canon"
    output_mode = str(meta.get("output_mode") or "file").strip()
    if output_mode not in VALID_OUTPUT_MODES:
        output_mode = "file"
    meta["run_id"] = rid
    meta["turn"] = max(0, turn)
    meta["game_mode"] = game_mode
    meta["output_mode"] = output_mode
    meta["chapter_dir"] = str(meta.get("chapter_dir") or f"chapters/{rid}").replace("\\", "/")
    meta["last_chapter"] = str(meta.get("last_chapter") or "").replace("\\", "/")
    meta.setdefault("created_at", now_iso())
    meta.setdefault("updated_at", now_iso())
    st["meta"] = meta

    prot = dict(st.get("protagonist") or {})
    prot["name"] = str(prot.get("name") or "未命名").strip()
    prot.setdefault("char_id", None)
    prot["race_origin"] = str(prot.get("race_origin") or "人族").strip()
    prot["birth_year"] = int(prot.get("birth_year") if prot.get("birth_year") is not None else 407)
    bm = prot.get("birth_month")
    prot["birth_month"] = int(bm) if isinstance(bm, int) and 1 <= bm <= 12 else infer_birth_month(prot["name"])
    prot["identity"] = str(prot.get("identity") or prot["name"]).strip()
    prot["flaw"] = str(prot.get("flaw") or "无").strip()

    tl = dict(st.get("time_location") or {})
    tl["year"] = int(tl.get("year") if tl.get("year") is not None else prot["birth_year"])
    month_raw = tl.get("month")
    if month_raw is not None and str(month_raw).strip() != "":
        m_int = int(month_raw)
        tl["month"] = m_int if 1 <= m_int <= 12 else None
    else:
        tl["month"] = None
    tl["season"] = str(tl.get("season") or infer_season(tl["month"])).strip()
    tl["region"] = str(tl.get("region") or "中央大陆").strip()
    tl["location"] = str(tl.get("location") or "").strip()
    tl["danger_level"] = str(tl.get("danger_level") or "白级(极度安全)").strip()
    st["time_location"] = tl

    if prot.get("age") is None:
        prot["age"] = compute_exact_age(prot["birth_year"], tl["year"], prot["birth_month"], tl["month"])
    else:
        prot["age"] = max(0, int(prot["age"]))
    st["protagonist"] = prot

    status = dict(st.get("status") or {})
    mana_pct = max(0, min(100, int(status.get("mana_pct") if status.get("mana_pct") is not None else 100)))
    status["health"] = str(status.get("health") or "健康").strip()
    status["injuries"] = [str(x).strip() for x in (status.get("injuries") or []) if str(x).strip()]
    status["mental"] = str(status.get("mental") or "平稳").strip()
    status["mana_pct"] = mana_pct
    status["mana_tier"] = compute_mana_tier(mana_pct)
    st["status"] = status

    combat = dict(st.get("combat") or {})
    combat["sword_styles"] = str(combat.get("sword_styles") or "未习得").strip()
    combat["magic_tiers"] = str(combat.get("magic_tiers") or "无").strip()
    combat["touki"] = str(combat.get("touki") or "未觉醒").strip()
    combat["special_eyes"] = str(combat.get("special_eyes") or "无").strip()
    st["combat"] = combat

    st["inventory"] = [str(x).strip() for x in (st.get("inventory") or []) if str(x).strip()]
    st["currency"] = str(st.get("currency") or "").strip()

    canon = dict(st.get("canon") or {})
    canon["chapter_id"] = int(canon.get("chapter_id") or 0)
    cov = str(canon.get("coverage") or ("interlude" if game_mode == "free" else "done")).strip()
    if cov not in VALID_COVERAGES:
        cov = "done"
    canon["coverage"] = cov
    canon["node_desc"] = str(canon.get("node_desc") or "自由推进中").strip()
    div = float(canon.get("divergence_pct") if canon.get("divergence_pct") is not None else (100.0 if game_mode == "canon" else 0.0))
    canon["divergence_pct"] = max(0.0, min(100.0, round(div, 1)))
    canon["butterflies"] = [str(x).strip() for x in (canon.get("butterflies") or []) if str(x).strip()]
    st["canon"] = canon

    st["goals"] = [str(x).strip() for x in (st.get("goals") or []) if str(x).strip()]

    norm_threads: List[Dict[str, Any]] = []
    for th in st.get("threads") or []:
        t_rec = normalize_thread(th, norm_threads, default_turn=meta["turn"])
        if t_rec["title"]:
            norm_threads.append(t_rec)
    st["threads"] = norm_threads

    norm_npcs: List[Dict[str, Any]] = []
    for n in st.get("npcs") or []:
        if isinstance(n, dict) and str(n.get("name") or "").strip():
            norm_npcs.append(normalize_npc(n, default_turn=meta["turn"]))
    st["npcs"] = norm_npcs

    st["recent_summary"] = str(st.get("recent_summary") or "").strip()

    norm_events: List[Dict[str, str]] = []
    for ev in st.get("event_log") or []:
        if isinstance(ev, dict) and str(ev.get("event") or "").strip():
            norm_events.append({
                "when": str(ev.get("when") or "").strip(),
                "event": str(ev.get("event") or "").strip(),
            })
    st["event_log"] = norm_events[:50]

    return st


def validate_state(state: Dict[str, Any], check_files: bool = False) -> Dict[str, Any]:
    """对 state.json 执行强 Schema 与逻辑自洽校验，返回 errors 与 warnings"""
    errors: List[str] = []
    warnings: List[str] = []

    if not isinstance(state, dict):
        return {"valid": False, "errors": ["state 根节点必须是 JSON 对象"], "warnings": []}

    required_sections = ("meta", "protagonist", "time_location", "status", "combat", "canon")
    for sec in required_sections:
        if not isinstance(state.get(sec), dict):
            errors.append(f"缺少必需对象字段: {sec}")
    if errors:
        return {"valid": False, "errors": errors, "warnings": warnings}

    meta = state["meta"]
    prot = state["protagonist"]
    tl = state["time_location"]
    status = state["status"]
    canon = state["canon"]

    if not str(meta.get("run_id") or "").strip():
        errors.append("meta.run_id 不能为空")
    if not isinstance(meta.get("turn"), int) or meta["turn"] < 0:
        errors.append(f"meta.turn 非法: {meta.get('turn')}")
    if meta.get("game_mode") not in VALID_GAME_MODES:
        errors.append(f"meta.game_mode 非法: {meta.get('game_mode')}")
    if meta.get("output_mode") not in VALID_OUTPUT_MODES:
        errors.append(f"meta.output_mode 非法: {meta.get('output_mode')}")

    if not str(prot.get("name") or "").strip():
        errors.append("protagonist.name 不能为空")

    by = prot.get("birth_year")
    cy = tl.get("year")
    age = prot.get("age")
    if not isinstance(by, int) or not isinstance(cy, int) or not isinstance(age, int):
        errors.append("birth_year / time_location.year / age 必须为整数")
    else:
        exp = cy - by
        if abs(exp - age) > 1:
            errors.append(f"年龄与纪年不自洽: 出生 {by} 年，当前 {cy} 年，记录 {age} 岁（合理范围 {exp - 1}~{exp}）")

    m = tl.get("month")
    if m is not None and (not isinstance(m, int) or not (1 <= m <= 12)):
        errors.append(f"time_location.month 越界: {m}（应为 1~12 或 null）")

    mana = status.get("mana_pct")
    if not isinstance(mana, int) or not (0 <= mana <= 100):
        errors.append(f"status.mana_pct 越界: {mana}（应为 0~100）")

    if canon.get("coverage") not in VALID_COVERAGES:
        errors.append(f"canon.coverage 非法: {canon.get('coverage')}")

    # 检查 NPC 重复与阶段
    seen_npcs = set()
    for npc in state.get("npcs") or []:
        n_name = str(npc.get("name") or "").strip()
        if not n_name:
            errors.append("npcs 中存在空角色名条目")
            continue
        if n_name in seen_npcs:
            warnings.append(f"npcs 存在重复角色记录: {n_name}")
        seen_npcs.add(n_name)
        stage = str(npc.get("stage") or "").strip()
        if stage and stage not in KNOWN_NPC_STAGES and len(stage) <= 6:
            warnings.append(f"NPC {n_name} 使用了非标准关系阶段: {stage}")

    # 检查伏笔 threads 完整性
    seen_tids = set()
    for th in state.get("threads") or []:
        tid = str(th.get("id") or "").strip()
        if not tid:
            errors.append("threads 中存在缺少 id 的伏笔条目")
        elif tid in seen_tids:
            errors.append(f"threads 存在重复 id: {tid}")
        seen_tids.add(tid)
        if not str(th.get("title") or "").strip():
            errors.append(f"伏笔 {tid} 缺少 title")
        if th.get("status") not in VALID_THREAD_STATUSES:
            errors.append(f"伏笔 {tid} 状态非法: {th.get('status')}")

    if state.get("schema_version") != STATE_SCHEMA_VERSION:
        warnings.append(f"state.json 为旧 schema_version={state.get('schema_version')}（最新为 v{STATE_SCHEMA_VERSION}，可运行 doctor --fix 升级）")

    if check_files:
        last_ch = str(meta.get("last_chapter") or "").strip()
        if last_ch:
            abs_p = resolve_runtime_path(last_ch)
            if not os.path.exists(abs_p):
                errors.append(f"meta.last_chapter 指向文件不存在: {last_ch}")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}
