# -*- coding: utf-8 -*-
"""
状态机补丁归约器与回合结构化差分引擎 (core/state_patch.py)
====================================================================
从 state_store.py 解耦的状态变更纯逻辑层：
1. `_parse_thread_spec`      : 解析伏笔简写（标题|年份|关联NPC|备注）或结构化对象；
2. `apply_state_patch_detailed` / `apply_state_patch` : 统一状态变更引擎（commit/set/threads 共享）；
3. `compute_state_delta`     : 精准计算变更前后两份状态机的结构化回合差分（供账本审计与阅读馆展示）。
"""

import re
from typing import Any, Dict, List, Optional

from .schema import compute_exact_age, compute_mana_tier, infer_season, next_thread_id, normalize_thread


def _parse_thread_spec(
    spec: Any,
    existing_threads: List[Dict[str, Any]],
    turn_now: int,
) -> Optional[Dict[str, Any]]:
    """支持字符串格式 `标题` 或 `标题|年份|关联NPC|备注` 或字典"""
    if isinstance(spec, dict):
        rec = normalize_thread(spec, existing_threads, default_turn=turn_now)
        return rec if rec["title"] else None
    text = str(spec or "").strip()
    if not text:
        return None
    parts = [p.strip() for p in re.split(r"[|｜]", text)]
    title = parts[0]
    due_year = None
    rel_npcs: List[str] = []
    note = ""
    if len(parts) >= 2 and parts[1]:
        if re.match(r"^-?\d+$", parts[1]):
            due_year = int(parts[1])
        else:
            rel_npcs = [x.strip() for x in re.split(r"[,，、/]+", parts[1]) if x.strip()]
    if len(parts) >= 3 and parts[2]:
        if due_year is not None and not rel_npcs:
            rel_npcs = [x.strip() for x in re.split(r"[,，、/]+", parts[2]) if x.strip()]
        else:
            note = parts[2]
    if len(parts) >= 4 and parts[3]:
        note = parts[3]
    return {
        "id": next_thread_id(existing_threads),
        "title": title,
        "status": "open",
        "planted_turn": turn_now,
        "resolved_turn": None,
        "due_year": due_year,
        "related_npcs": rel_npcs,
        "note": note,
    }


def apply_state_patch_detailed(state: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, List[str]]:
    """统一的状态变更引擎（供 commit 与 set 共享），返回变更列表与格式告警"""
    changes: List[str] = []
    warnings: List[str] = []
    turn_now = int(state["meta"].get("turn", 0))

    if patch.get("game_mode") in ("canon", "free"):
        state["meta"]["game_mode"] = patch["game_mode"]
        changes.append(f"模式->{patch['game_mode']}")
    if patch.get("output_mode") in ("file", "chat"):
        state["meta"]["output_mode"] = patch["output_mode"]
        changes.append(f"输出->{patch['output_mode']}")

    year_or_month_changed = False
    if patch.get("year") is not None:
        state["time_location"]["year"] = int(patch["year"])
        year_or_month_changed = True
    if patch.get("month") is not None:
        m_val = int(patch["month"])
        if 1 <= m_val <= 12:
            state["time_location"]["month"] = m_val
            if not patch.get("season"):
                state["time_location"]["season"] = infer_season(m_val)
            changes.append(f"月份->{m_val}月")
            year_or_month_changed = True
        else:
            warnings.append(f"忽略非法月份值: {m_val}（应为 1~12）")
    if year_or_month_changed:
        new_age = compute_exact_age(
            int(state["protagonist"]["birth_year"]),
            int(state["time_location"]["year"]),
            state["protagonist"].get("birth_month"),
            state["time_location"].get("month"),
        )
        state["protagonist"]["age"] = new_age
        if patch.get("year") is not None:
            changes.append(f"纪年->{state['time_location']['year']}年({new_age}岁)")

    if patch.get("season"):
        state["time_location"]["season"] = patch["season"]
    if patch.get("region"):
        state["time_location"]["region"] = patch["region"]
    if patch.get("location"):
        state["time_location"]["location"] = patch["location"]
        changes.append(f"地点->{patch['location']}")
    if patch.get("danger"):
        state["time_location"]["danger_level"] = patch["danger"]

    if patch.get("health"):
        state["status"]["health"] = patch["health"]
        changes.append(f"健康->{patch['health']}")
    if patch.get("mental"):
        state["status"]["mental"] = patch["mental"]
    if patch.get("mana") is not None:
        mval = max(0, min(100, int(patch["mana"])))
        state["status"]["mana_pct"] = mval
        state["status"]["mana_tier"] = compute_mana_tier(mval)
        changes.append(f"魔力->{mval}%")
    for inj in patch.get("add_injuries") or []:
        inj = inj.strip()
        if inj and inj not in state["status"].setdefault("injuries", []):
            state["status"]["injuries"].append(inj)
            changes.append(f"新增伤势:{inj}")
    for inj in patch.get("heal_injuries") or []:
        inj = inj.strip()
        if inj:
            before = len(state["status"].get("injuries", []))
            state["status"]["injuries"] = [x for x in state["status"].get("injuries", []) if inj not in x]
            if len(state["status"]["injuries"]) < before:
                changes.append(f"治愈伤势:{inj}")

    # 战力与货币
    if patch.get("sword"):
        state["combat"]["sword_styles"] = patch["sword"]
        changes.append("剑术更新")
    if patch.get("magic"):
        state["combat"]["magic_tiers"] = patch["magic"]
        changes.append("魔术更新")
    if patch.get("touki"):
        state["combat"]["touki"] = patch["touki"]
    if patch.get("eyes"):
        state["combat"]["special_eyes"] = patch["eyes"]
    if patch.get("currency") is not None:
        state["currency"] = patch["currency"]
        changes.append(f"资金->{patch['currency']}")

    # 随身物与目标
    for it in patch.get("add_items") or []:
        it = it.strip()
        if it and it not in state.setdefault("inventory", []):
            state["inventory"].append(it)
            changes.append(f"+物品:{it}")
    for it in patch.get("remove_items") or []:
        it = it.strip()
        if it:
            state["inventory"] = [x for x in state.get("inventory", []) if x != it]
            changes.append(f"-物品:{it}")
    for g in patch.get("add_goals") or []:
        g = g.strip()
        if g and g not in state.setdefault("goals", []):
            state["goals"].append(g)
            changes.append(f"+目标:{g}")
    for g in patch.get("done_goals") or []:
        g = g.strip()
        if g:
            state["goals"] = [x for x in state.get("goals", []) if g not in x]
            changes.append(f"完成目标:{g}")

    # 伏笔与待解承诺（threads）
    threads_list = state.setdefault("threads", [])
    for spec in patch.get("thread_adds") or []:
        rec = _parse_thread_spec(spec, threads_list, turn_now=turn_now)
        if not rec:
            continue
        dup = next((x for x in threads_list if x["title"] == rec["title"] and x["status"] == "open"), None)
        if not dup:
            threads_list.append(rec)
            changes.append(f"+伏笔:{rec['id']}({rec['title'][:18]})")
    for ref in patch.get("thread_resolves") or []:
        ref_s = str(ref or "").strip()
        if not ref_s:
            continue
        matched_any = False
        for th in threads_list:
            if th["status"] != "open":
                continue
            if th["id"].lower() == ref_s.lower() or ref_s in th["title"]:
                th["status"] = "resolved"
                th["resolved_turn"] = turn_now
                changes.append(f"回收伏笔:{th['id']}")
                matched_any = True
        if not matched_any:
            warnings.append(f"未找到匹配的未解伏笔: {ref_s}")

    # 正史节点与蝴蝶效应
    if patch.get("canon_id") is not None:
        state["canon"]["chapter_id"] = int(patch["canon_id"])
    if patch.get("coverage"):
        state["canon"]["coverage"] = patch["coverage"]
    if patch.get("node_desc"):
        state["canon"]["node_desc"] = patch["node_desc"]
    for bf in patch.get("butterflies") or []:
        bf = bf.strip()
        if bf and bf not in state["canon"].setdefault("butterflies", []):
            state["canon"]["butterflies"].append(bf)
            state["canon"]["divergence_pct"] = max(0.0, float(state["canon"].get("divergence_pct", 100.0)) - 5.0)
            changes.append(f"蝴蝶效应:{bf}")

    # NPC 状态/关系/位置变更（格式：名字:阶段[:关系[:位置]]）
    for spec in patch.get("npc_updates") or []:
        segs = [s.strip() for s in spec.split(":")]
        if not segs or not segs[0]:
            warnings.append(f"忽略格式异常的 npc_update: {spec}")
            continue
        n_name = segs[0]
        target = next((x for x in state.setdefault("npcs", []) if x["name"] == n_name), None)
        if not target:
            target = {
                "name": n_name, "age": "", "stage": "同行", "relation": "",
                "location": "", "knows": [], "unaware_of": [], "last_seen_turn": turn_now, "notes": "",
            }
            state["npcs"].append(target)
        if len(segs) >= 2 and segs[1]:
            target["stage"] = segs[1]
        if len(segs) >= 3 and segs[2]:
            target["relation"] = segs[2]
        if len(segs) >= 4 and segs[3]:
            target["location"] = segs[3]
        target["last_seen_turn"] = turn_now
        changes.append(f"NPC:{n_name}({target['stage']})")

    for op in patch.get("npc_knows") or []:
        if ":" not in op:
            warnings.append(f"忽略缺少冒号的 npc_know（格式应为 角色名:情报）: {op}")
            continue
        n_name, fact = [s.strip() for s in op.split(":", 1)]
        if not n_name or not fact:
            continue
        target = next((x for x in state.setdefault("npcs", []) if x["name"] == n_name), None)
        if not target:
            target = {
                "name": n_name, "age": "", "stage": "同行", "relation": "",
                "location": "", "knows": [], "unaware_of": [], "last_seen_turn": turn_now, "notes": "",
            }
            state["npcs"].append(target)
        if fact not in target["knows"]:
            target["knows"].append(fact)
        target["unaware_of"] = [u for u in target["unaware_of"] if fact not in u]
        target["last_seen_turn"] = turn_now
        changes.append(f"{n_name}得知:{fact[:20]}")

    for op in patch.get("npc_unawares") or []:
        if ":" not in op:
            warnings.append(f"忽略缺少冒号的 npc_unaware（格式应为 角色名:未知秘密）: {op}")
            continue
        n_name, fact = [s.strip() for s in op.split(":", 1)]
        if not n_name or not fact:
            continue
        target = next((x for x in state.setdefault("npcs", []) if x["name"] == n_name), None)
        if not target:
            target = {
                "name": n_name, "age": "", "stage": "同行", "relation": "",
                "location": "", "knows": [], "unaware_of": [], "last_seen_turn": turn_now, "notes": "",
            }
            state["npcs"].append(target)
        if fact not in target["unaware_of"]:
            target["unaware_of"].append(fact)
        changes.append(f"{n_name}信息差:{fact[:20]}")

    for n_rm in patch.get("npc_removes") or []:
        n_rm = str(n_rm or "").strip()
        if n_rm:
            before = len(state.get("npcs", []))
            state["npcs"] = [x for x in state.get("npcs", []) if x["name"] != n_rm]
            if len(state["npcs"]) < before:
                changes.append(f"-NPC:{n_rm}")

    if patch.get("event"):
        when_lbl = f"甲龙历 {state['time_location']['year']} 年" + (
            f"{state['time_location']['month']}月"
            if state["time_location"].get("month")
            else state["time_location"].get("season", "")
        )
        state.setdefault("event_log", []).insert(0, {"when": when_lbl, "event": str(patch["event"]).strip()})
        state["event_log"] = state["event_log"][:50]
        changes.append("追加事件日志")

    return {"changes": changes, "warnings": warnings}


def apply_state_patch(state: Dict[str, Any], patch: Dict[str, Any]) -> List[str]:
    """保持向下兼容的补丁入口，返回人类可读变更列表"""
    return apply_state_patch_detailed(state, patch)["changes"]


def compute_state_delta(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    """计算两份状态机快照之间的精准结构化差分（用于回合账本追溯与 diff 审计）"""
    delta: Dict[str, Any] = {}

    b_tl, a_tl = before.get("time_location", {}), after.get("time_location", {})
    if b_tl.get("year") != a_tl.get("year"):
        delta["year"] = [b_tl.get("year"), a_tl.get("year")]
    if b_tl.get("month") != a_tl.get("month"):
        delta["month"] = [b_tl.get("month"), a_tl.get("month")]
    if b_tl.get("location") != a_tl.get("location"):
        delta["location"] = [b_tl.get("location", ""), a_tl.get("location", "")]

    b_st, a_st = before.get("status", {}), after.get("status", {})
    if b_st.get("mana_pct") != a_st.get("mana_pct"):
        delta["mana_pct"] = [b_st.get("mana_pct"), a_st.get("mana_pct")]
    if b_st.get("health") != a_st.get("health"):
        delta["health"] = [b_st.get("health", ""), a_st.get("health", "")]
    b_inj, a_inj = set(b_st.get("injuries") or []), set(a_st.get("injuries") or [])
    if a_inj - b_inj:
        delta["injuries_added"] = sorted(a_inj - b_inj)
    if b_inj - a_inj:
        delta["injuries_healed"] = sorted(b_inj - a_inj)

    b_inv, a_inv = set(before.get("inventory") or []), set(after.get("inventory") or [])
    if a_inv - b_inv:
        delta["items_added"] = sorted(a_inv - b_inv)
    if b_inv - a_inv:
        delta["items_removed"] = sorted(b_inv - a_inv)

    b_th = {t["id"]: t for t in (before.get("threads") or []) if t.get("id")}
    a_th = {t["id"]: t for t in (after.get("threads") or []) if t.get("id")}
    added_th = [f"{tid}:{a_th[tid]['title']}" for tid in a_th if tid not in b_th]
    resolved_th = [
        f"{tid}:{a_th[tid]['title']}"
        for tid in a_th
        if tid in b_th and b_th[tid].get("status") == "open" and a_th[tid].get("status") == "resolved"
    ]
    if added_th:
        delta["threads_added"] = added_th
    if resolved_th:
        delta["threads_resolved"] = resolved_th

    b_cn, a_cn = before.get("canon", {}), after.get("canon", {})
    if b_cn.get("chapter_id") != a_cn.get("chapter_id"):
        delta["canon_chapter_id"] = [b_cn.get("chapter_id"), a_cn.get("chapter_id")]
    if b_cn.get("divergence_pct") != a_cn.get("divergence_pct"):
        delta["divergence_pct"] = [b_cn.get("divergence_pct"), a_cn.get("divergence_pct")]
    new_bf = [x for x in (a_cn.get("butterflies") or []) if x not in (b_cn.get("butterflies") or [])]
    if new_bf:
        delta["butterflies_added"] = new_bf

    b_npcs = {n["name"]: n for n in (before.get("npcs") or []) if n.get("name")}
    a_npcs = {n["name"]: n for n in (after.get("npcs") or []) if n.get("name")}
    npc_changes: List[str] = []
    for name, an in a_npcs.items():
        if name not in b_npcs:
            npc_changes.append(f"+{name}({an.get('stage', '')})")
            continue
        bn = b_npcs[name]
        if bn.get("stage") != an.get("stage"):
            npc_changes.append(f"{name}:{bn.get('stage')}->{an.get('stage')}")
        new_knows = [k for k in (an.get("knows") or []) if k not in (bn.get("knows") or [])]
        if new_knows:
            npc_changes.append(f"{name}得知:{new_knows[0][:24]}")
        cleared_unaware = [u for u in (bn.get("unaware_of") or []) if u not in (an.get("unaware_of") or [])]
        if cleared_unaware:
            npc_changes.append(f"{name}破除信息差")
    for name in b_npcs:
        if name not in a_npcs:
            npc_changes.append(f"-{name}")
    if npc_changes:
        delta["npc_changes"] = npc_changes

    return delta
