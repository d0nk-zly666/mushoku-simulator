# -*- coding: utf-8 -*-
"""
回合前导演台本装配引擎 v7.0 (core/director.py)
====================================================================
纯领域装配层（零顶层 CLI 依赖）：
- 纯数据装配 `build_director_brief()` 与纯排版输出 `render_director_brief()` 彻底分离；
- 支持三档 Token 预算控制（`compact` / `standard` / `full`）；
- 【v7.0 升级】：
  1. 修复检定窗口过滤（仅拉取本待写回合 `turn == cur_turn + 1` 的待执行检定，杜绝复演上轮结果）；
  2. 新增【蝴蝶效应与偏离涟漪顾问】（当 `divergence_pct < 100` 或存在 butterflies 时持续提醒因果回响）；
  3. 新增【人神暗线 / 重大转折点临近雷达】（基于世界时钟与当年事件提前预警）；
  4. 注入主角战力边界与缺陷特质短卡，防写正文时无视魔术/斗气/伤病硬限制。
"""

import os
import re
from typing import Any, Dict, List, Optional, Tuple

from . import characters as ch_core
from . import corpus_search as qn
from . import lore_search as ql
from . import paths as core_paths
from . import state_store as ss_core
from . import world_clock as wc_core


def build_director_brief(
    save_path: Optional[str] = None,
    free_mode: bool = False,
    chapter_id: Optional[int] = None,
    year: Optional[int] = None,
    chars: Optional[str] = None,
    topic: Optional[str] = None,
    budget: str = "standard",
) -> Dict[str, Any]:
    """装配回合前完整结构化导演台本 payload（纯逻辑，零终端打印）"""
    rich_state = None
    if not save_path:
        rich_state = ss_core.load_active_state()

    effective_save_path = save_path if save_path else core_paths.get_current_md_path()
    save_info = ss_core.parse_save_frontmatter(effective_save_path)
    if rich_state and not save_path:
        save_info["exists"] = True
        save_info["run_id"] = rich_state["meta"]["run_id"]
        save_info["turn"] = rich_state["meta"]["turn"]
        save_info["game_mode"] = rich_state["meta"]["game_mode"]
        save_info["output_mode"] = rich_state["meta"]["output_mode"]
        save_info["protagonist"] = rich_state["protagonist"]["name"]
        save_info["birth_year"] = rich_state["protagonist"]["birth_year"]
        save_info["current_year"] = rich_state["time_location"]["year"]
        save_info["age"] = rich_state["protagonist"]["age"]
        save_info["canon_chapter_id"] = rich_state["canon"]["chapter_id"]
        save_info["canon_coverage"] = rich_state["canon"]["coverage"]
        save_info["chapter_dir"] = rich_state["meta"]["chapter_dir"]
        save_info["last_chapter"] = rich_state["meta"]["last_chapter"]
        save_info["bond_names"] = [n["name"] for n in rich_state.get("npcs", [])]

    web_manifest = qn.load_manifest("web")
    web_by_id = {item["id"]: item for item in web_manifest}
    gaiden_manifest = qn.load_manifest("gaiden")
    gaiden_by_key = {
        f"{item.get('series_id', '')}/{item.get('chapter_id', item.get('id', 0))}": item
        for item in gaiden_manifest
    }

    is_free_mode = bool(free_mode) or (
        chapter_id is None and save_info.get("game_mode") in ("free", "interlude")
    )

    target_ch_id = None
    if not is_free_mode:
        target_ch_id = chapter_id
        current_ch_id = save_info.get("canon_chapter_id")
        if target_ch_id is None and current_ch_id is not None:
            if save_info.get("canon_coverage") in ("half", "interlude"):
                target_ch_id = current_ch_id
            else:
                target_ch_id = current_ch_id + 1

    target_year = year if year is not None else save_info.get("current_year")
    cur_region = (
        f"{rich_state['time_location'].get('region', '')} {rich_state['time_location'].get('location', '')}".strip()
        if rich_state
        else ""
    )

    payload: Dict[str, Any] = {
        "mode": "free" if is_free_mode else "canon",
        "budget": budget,
        "save": save_info,
        "continuity": None,
        "open_threads": [],
        "recent_rolls": [],
        "npc_knowledge_guards": [],
        "active_goals": rich_state.get("goals", []) if rich_state else [],
        "status_alerts": [],
        "tactical_profile": None,
        "divergence_advisor": None,
        "hitogami_radar": [],
        "target_chapter": None,
        "timeline_check": None,
        "presence_check": None,
        "prev_chapter": None,
        "companions": [],
        "auto_detected_cast": [],
        "mentioned_only_cast": [],
        "world_pulse": None,
        "timeline": None,
        "topic_lore": None,
        "characters": [],
        "age_check": None,
    }

    if rich_state:
        st_body = rich_state.get("status", {})
        if st_body.get("injuries"):
            payload["status_alerts"].append(f"当前带伤：{'、'.join(st_body['injuries'])}")
        elif any(k in st_body.get("health", "") for k in ("轻伤", "重伤", "残疾", "病")):
            payload["status_alerts"].append(f"健康异常：{st_body['health']}")
        if int(st_body.get("mana_pct", 100)) < 50:
            payload["status_alerts"].append(f"魔力负荷偏低：{st_body['mana_pct']}%（{st_body.get('mana_tier', '')}）")
        danger = rich_state.get("time_location", {}).get("danger_level", "")
        if any(k in danger for k in ("黄级", "红级", "黑级")):
            payload["status_alerts"].append(f"高危环境：{danger}")

        if budget != "compact":
            cb = rich_state.get("combat", {})
            flaw = str(rich_state.get("protagonist", {}).get("flaw") or "").strip()
            payload["tactical_profile"] = {
                "sword": cb.get("sword_styles", "未习得"),
                "magic": cb.get("magic_tiers", "无"),
                "touki": cb.get("touki", "未觉醒"),
                "eyes": cb.get("special_eyes", "无"),
                "mana_pct": int(st_body.get("mana_pct", 100)),
                "flaw": flaw if flaw not in ("", "无", "待定") else "",
            }

        # 蝴蝶效应与世界线偏离涟漪顾问
        cn = rich_state.get("canon", {})
        butterflies = cn.get("butterflies") or []
        div_pct = float(cn.get("divergence_pct", 100.0))
        if butterflies or div_pct < 100.0:
            payload["divergence_advisor"] = {
                "divergence_pct": div_pct,
                "butterflies": butterflies[-5:],
                "advice": "本世界线已产生不可逆蝴蝶效应，推进时务必让既有变动持续发酵，严禁被正史惯性强行吞没。",
            }

        # 活跃未解伏笔与到期提醒
        for th in rich_state.get("threads", []):
            if th.get("status") != "open":
                continue
            due_y = th.get("due_year")
            is_due = bool(due_y is not None and target_year is not None and int(due_y) <= int(target_year))
            payload["open_threads"].append({**th, "is_due": is_due})

    # 连续性锚点与【仅本待写回合】公开检定战果（修复旧版 >= cur_turn 混入上一轮已结算检定的问题）
    if save_info.get("run_id"):
        rid = save_info["run_id"]
        eps = ss_core.load_episodes(rid)
        last_ep_ts = ""
        if eps:
            last_ep = eps[-1]
            last_ep_ts = str(last_ep.get("updated_at") or "")
            payload["continuity"] = {
                "recent_episodes": [
                    {
                        "turn": e.get("turn"),
                        "title": e.get("title"),
                        "word_count": e.get("word_count"),
                        "cast": e.get("cast", []),
                    }
                    for e in eps[-3:]
                ],
                "last_turn": last_ep.get("turn"),
                "last_title": last_ep.get("title"),
                "cliffhanger": last_ep.get("cliffhanger", ""),
                "ending_excerpt": last_ep.get("ending_excerpt", ""),
            }
        rolls = ss_core.load_rolls(rid, limit=10)
        next_turn = int(save_info.get("turn") or 0) + 1
        pending_rolls = [
            r
            for r in rolls
            if (r.get("turn") is not None and int(r.get("turn")) == next_turn)
            or (r.get("turn") is None and (not last_ep_ts or str(r.get("timestamp", "")) >= last_ep_ts))
        ]
        payload["recent_rolls"] = pending_rolls[-4:]

    # 年龄自洽核验
    if (
        save_info.get("birth_year") is not None
        and save_info.get("current_year") is not None
        and save_info.get("age") is not None
    ):
        expected = save_info["current_year"] - save_info["birth_year"]
        diff = abs(expected - save_info["age"])
        payload["age_check"] = {
            "birth_year": save_info["birth_year"],
            "current_year": save_info["current_year"],
            "recorded_age": save_info["age"],
            "expected_range": f"{expected - 1}~{expected}",
            "ok": diff <= 1,
        }

    if target_ch_id is not None:
        payload["timeline_check"] = wc_core.check_timeline_consistency(target_year, target_ch_id)
        payload["presence_check"] = wc_core.check_protagonist_presence(
            save_info.get("protagonist", ""), target_ch_id
        )

    if target_year is not None:
        wp = wc_core.get_world_pulse(int(target_year), region=cur_region)
        payload["world_pulse"] = wp
        # 人神暗线与重大转折点临近雷达
        for ev in wp.get("current_events", []) + wp.get("upcoming_events", []):
            if ev.get("hitogami_related"):
                payload["hitogami_radar"].append({
                    "year": ev["year"],
                    "title": ev["title"],
                    "region": ev["region"],
                    "is_current": int(ev["year"]) == int(target_year),
                })

    def _format_web_entry(cid: int) -> Tuple[Optional[Dict[str, Any]], str]:
        item = web_by_id.get(cid)
        if not item:
            return None, ""
        abs_p = os.path.abspath(os.path.join(qn.WEB_CORPUS_DIR, item["relative_path"]))
        raw_text = ""
        tot_lines = 0
        if os.path.exists(abs_p):
            with open(abs_p, "r", encoding="utf-8") as f:
                raw_text = f.read()
            tot_lines = len(raw_text.splitlines())
        tmeta = wc_core.get_chapter_meta(cid) or {}
        return {
            "chapter_id": cid,
            "volume": item["volume"],
            "title": item["title"],
            "word_count": item["word_count"],
            "total_lines": tot_lines,
            "absolute_path": abs_p,
            "arc": tmeta.get("arc", ""),
            "years": f"{tmeta.get('year_start')}~{tmeta.get('year_end')}" if tmeta.get("year_start") else "",
            "pov": tmeta.get("pov", "鲁迪乌斯"),
            "pacing_advice": tmeta.get("pacing_advice", ""),
        }, raw_text

    target_raw_text = ""
    if target_ch_id is not None:
        payload["target_chapter"], target_raw_text = _format_web_entry(target_ch_id)
        if target_ch_id > 1:
            payload["prev_chapter"], _ = _format_web_entry(target_ch_id - 1)
        comps = qn.resolve_companions(target_ch_id, web_by_id, gaiden_by_key)
        for desc, cpath in comps:
            tot_l = 0
            if os.path.exists(cpath):
                with open(cpath, "r", encoding="utf-8") as f:
                    tot_l = len(f.read().splitlines())
            payload["companions"].append({
                "note": desc,
                "absolute_path": cpath,
                "total_lines": tot_l,
            })

    detected_cast: List[str] = []
    mentioned_only_cast: List[str] = []
    if target_raw_text:
        cast_info = ch_core.detect_active_cast(
            target_raw_text,
            protagonist=save_info.get("protagonist", ""),
            top_n=6,
        )
        detected_cast = [x["canonical_name"] for x in cast_info["active"]]
        mentioned_only_cast = [x["canonical_name"] for x in cast_info["mentioned_only"]]
        if payload["target_chapter"]:
            pov_raw = payload["target_chapter"].get("pov", "")
            prot_name = save_info.get("protagonist", "")
            for pv in ch_core.resolve_characters(pov_raw):
                if pv["canonical_name"] != prot_name and pv["canonical_name"] not in detected_cast:
                    detected_cast.insert(0, pv["canonical_name"])
        payload["auto_detected_cast"] = detected_cast
        payload["mentioned_only_cast"] = mentioned_only_cast

    char_names: List[str] = []
    if chars:
        for c in re.split(r"[\s,，、/]+", chars):
            if c.strip() and c.strip() not in char_names:
                char_names.append(c.strip())
    for c in detected_cast:
        if c not in char_names:
            char_names.append(c)
    if not char_names and save_info.get("bond_names"):
        char_names = save_info["bond_names"][:4]

    if rich_state and rich_state.get("npcs"):
        for npc in rich_state["npcs"]:
            if npc.get("unaware_of") or npc["name"] in char_names:
                payload["npc_knowledge_guards"].append({
                    "name": npc["name"],
                    "stage": npc.get("stage", ""),
                    "knows": npc.get("knows", []),
                    "unaware_of": npc.get("unaware_of", []),
                })

    if target_year is not None and budget != "compact":
        payload["timeline"] = ql.query_timeline(str(target_year))

    if topic:
        payload["topic_lore"] = ql.query_keyword(topic, max_results=4)

    max_chars = 5 if budget == "compact" else (10 if budget == "full" else 8)
    seen_char_ids = set()
    for cname in char_names[:max_chars]:
        for rec in ch_core.resolve_characters(cname):
            if rec["id"] in seen_char_ids:
                continue
            seen_char_ids.add(rec["id"])
            payload["characters"].append({
                "id": rec["id"],
                "query": cname,
                "canonical_name": rec["canonical_name"],
                "character": rec["display_title"],
                "identity": rec.get("identity", ""),
                "catchphrases": rec.get("catchphrases", ""),
                "tone": rec.get("tone", ""),
                "high_freq_lines": rec.get("high_freq_lines", ""),
                "sample_dialogue": rec.get("sample_dialogue", ""),
                "ooc_ban": rec.get("ooc_ban", ""),
                "sections": rec.get("sections", {}),
            })

    return payload


def render_director_brief(
    payload: Dict[str, Any],
    topic: Optional[str] = None,
    chapter_id_override: Optional[int] = None,
) -> str:
    """将结构化导演台本 payload 渲染为面向 AI 导演的高信噪比纯文本"""
    save_info = payload["save"]
    is_free_mode = payload["mode"] == "free"
    budget = payload.get("budget", "standard")
    include_dialogue = budget != "compact"

    lines: List[str] = []
    mode_label = "自由剧情 / 原著空白模式" if is_free_mode else "原著主线推进模式"
    lines.append("=" * 78)
    lines.append(f"🎬 导演台本 · 回合前一键备课包 [{mode_label} | {budget}] (turn_helper.py prepare)")
    lines.append("=" * 78)

    if save_info["exists"]:
        lines.append(
            f"📂 周目: `{save_info['run_id'] or '(未命名)'}` | 第 {save_info['turn']} 轮 -> 准备第 {save_info['turn'] + 1} 轮 | 模式: {save_info['game_mode']} / {save_info['output_mode']}"
        )
        lines.append(
            f"   主角: {save_info['protagonist'] or '(未填)'} | 甲龙历 {save_info['current_year']} 年 | 年龄: {save_info['age']} 岁"
        )
        if payload["age_check"] and not payload["age_check"]["ok"]:
            ac = payload["age_check"]
            lines.append(
                f"   🔴 年龄校验异常：出生 {ac['birth_year']} 年，当前 {ac['current_year']} 年，记录 {ac['recorded_age']} 岁（合理范围 {ac['expected_range']} 岁）"
            )
        if payload["timeline_check"] and not payload["timeline_check"]["ok"]:
            lines.append(f"   🔴 {payload['timeline_check']['warning']}")
        if payload["active_goals"]:
            lines.append(f"   🎯 当前目标: {' ； '.join(payload['active_goals'][:3])}")
        if payload["status_alerts"]:
            lines.append(f"   ⚠️ 身心/环境警戒: {' ｜ '.join(payload['status_alerts'])}")
        if payload.get("tactical_profile"):
            tp = payload["tactical_profile"]
            lines.append(f"   ⚔️ 战力边界: 魔术[{tp['magic'][:55]}] ｜ 剑术[{tp['sword'][:35]}] ｜ 魔力 {tp['mana_pct']}%")
            if tp.get("flaw"):
                lines.append(f"   🩹 缺陷约束: {tp['flaw'][:90]}")
    else:
        lines.append(f"⚠️ 未找到存档文件: {save_info.get('path', '')}")

    if payload.get("divergence_advisor"):
        da = payload["divergence_advisor"]
        lines.append(f"\n🦋 【世界线偏离与蝴蝶效应涟漪】（当前同调率 {da['divergence_pct']:.1f}%）：")
        for bf in da["butterflies"]:
            lines.append(f"   • {bf}")
        lines.append(f"   → {da['advice']}")

    if payload["presence_check"] and not payload["presence_check"].get("in_scene", True):
        pc = payload["presence_check"]
        lines.append("\n🧭 【非鲁迪主角舞台分流提示】（防瞬移穿帮）：")
        lines.append(f"   ⚠️ {pc['advice']}")

    if payload["continuity"]:
        cont = payload["continuity"]
        lines.append("\n🧵 【上话无缝衔接锚点】（严禁开篇跳戏/重复已演桥段）：")
        recent_str = " → ".join(f"第{e['turn']:03d}话《{e['title']}》" for e in cont["recent_episodes"])
        lines.append(f"   近期脉络: {recent_str}")
        if cont.get("cliffhanger"):
            lines.append(f"   未完钩子: {cont['cliffhanger']}")
        if cont.get("ending_excerpt"):
            tail_clean = cont["ending_excerpt"].replace("\n", " / ")
            lines.append(f"   上话收尾: 「…{tail_clean[-220:]}」")

    if payload.get("open_threads"):
        lines.append(f"\n🧷 【未解伏笔与待收承诺】({len(payload['open_threads'])} 项，推进时适机呼应/收束)：")
        for th in payload["open_threads"][:6]:
            due_tag = f" ⚠️[已至{th['due_year']}年]" if th.get("is_due") else (f" (约{th['due_year']}年)" if th.get("due_year") else "")
            npc_tag = f" ｜ 关联:{','.join(th['related_npcs'])}" if th.get("related_npcs") else ""
            lines.append(f"   • [{th['id']}] {th['title']}{due_tag}{npc_tag}")

    if payload.get("recent_rolls"):
        lines.append("\n🎲 【本轮待结算公开检定记录】（正文后果必须严格服从已掷结果）：")
        for r in payload["recent_rolls"]:
            lines.append(
                f"   • [{r.get('action', '')}] -> {r.get('tier', '')} (原骰 {r.get('raw_d100')} {r.get('net_mod', 0):+d} = {r.get('total')} vs DC {r.get('dc')})"
            )

    blinds = [g for g in payload["npc_knowledge_guards"] if g.get("unaware_of")]
    if blinds:
        lines.append("\n🔒 【NPC 信息差护栏】（下列角色尚蒙在鼓里，台词与反应严禁穿帮剧透！）：")
        for g in blinds:
            lines.append(f"   • {g['name']}（{g['stage']}）未知: {'；'.join(g['unaware_of'])}")

    target_ch_id = payload["target_chapter"]["chapter_id"] if payload.get("target_chapter") else None
    if is_free_mode:
        lines.append("\n🌿 【自由推演 / 原著空白插曲模式】：本回合不绑定下一话原著原文。")
        lines.append("   请依据世界时钟背景、设定切片与出场角色口癖自由演绎，不推进 canon_chapter_id。")
    elif payload["target_chapter"]:
        tc = payload["target_chapter"]
        tag = "继续演完本话" if save_info.get("canon_coverage") == "half" and chapter_id_override is None else "下一话主线"
        lines.append(
            f"\n📖 【{tag}】 [ID:{tc['chapter_id']:03d}] {tc['volume']} · {tc['title']} ({tc['word_count']:,} 字, {tc['total_lines']} 行)"
        )
        lines.append(f"   -> read_file Path=\"{tc['absolute_path']}\", StartLine=1, EndLine={min(tc['total_lines'], 800)}")
        if tc.get("pacing_advice"):
            lines.append(f"   ⏱️ 节奏建议: {tc['pacing_advice']}")
        if tc.get("pov") and save_info.get("protagonist") and tc["pov"] not in save_info["protagonist"]:
            lines.append(
                f"   👁️ 视角转译提醒: 原著本章为「{tc['pov']}」视角，请转译为当前主控「{save_info['protagonist']}」第一人称感官，仅保留主控亲历/听闻信息！"
            )
        if payload["auto_detected_cast"]:
            lines.append(f"   🎯 本话真正在场活跃角色: {'、'.join(payload['auto_detected_cast'])}")
        if payload["mentioned_only_cast"]:
            lines.append(f"   💬 (仅被提及/回忆角色，未必在场: {'、'.join(payload['mentioned_only_cast'])})")

    if payload["companions"]:
        lines.append("\n🔗 【双视角 / 外传特典伴随章】（合流必读）：")
        for cp in payload["companions"]:
            lines.append(f"   ★ {cp['note']} ({cp['total_lines']} 行)")
            lines.append(f"     -> read_file Path=\"{cp['absolute_path']}\", StartLine=1, EndLine={min(cp['total_lines'], 800)}")

    if payload["world_pulse"]:
        wp = payload["world_pulse"]
        if wp["current_events"] or wp["upcoming_events"]:
            lines.append(f"\n⏳ 【世界时钟后台脉冲 · 甲龙历 {wp['year']} 年】（世界在背后同步运转）：")
            for ev in wp["current_events"]:
                loc_tag = "📍本地" if ev.get("is_local") else "🌐远方"
                lines.append(f"   ▶ [{loc_tag}] {ev['title']} ({ev['region']}): {ev['impact'][:160]}")
            for ev in wp["upcoming_events"][:2]:
                lines.append(f"   ▷ [明年暗流·{ev['year']}年] {ev['title']} ({ev['region']})")

    if payload.get("hitogami_radar") and budget != "compact":
        lines.append("\n👁️ 【人神暗线 / 命运节点雷达】（涉及托梦或使徒时读 `hitogami.md` + `query_lore.py -d`）：")
        for hr in payload["hitogami_radar"][:2]:
            when_tag = f"当年({hr['year']}年)" if hr["is_current"] else f"临近({hr['year']}年)"
            lines.append(f"   • [{when_tag}] {hr['title']} ({hr['region']})")

    if payload["topic_lore"] and payload["topic_lore"].get("results"):
        lines.append(f"\n📚 【自由场景设定切片 · {topic or ''}】({payload['topic_lore']['matched_count']} 条)：")
        for hit in payload["topic_lore"]["results"]:
            sec = f"{hit['h2']} > {hit['h3']}" if hit["h3"] else hit["h2"]
            lines.append(f"   ▶ [{hit['file']}] {sec} (L{hit['line_number']})")
            lines.append(f"     {hit['snippet'].replace(chr(10), ' ')[:200]}...")

    if payload["characters"]:
        lines.append(f"\n🎭 【本话出场角色声音指纹 & 反OOC铁律】({len(payload['characters'])} 位)：")
        for ch_item in payload["characters"]:
            rec_like = {
                "display_title": ch_item["character"],
                "identity": ch_item.get("identity", ""),
                "catchphrases": ch_item.get("catchphrases", ""),
                "tone": ch_item.get("tone", ""),
                "high_freq_lines": ch_item.get("high_freq_lines", ""),
                "sample_dialogue": ch_item.get("sample_dialogue", ""),
                "ooc_ban": ch_item.get("ooc_ban", ""),
            }
            lines.extend(ch_core.format_voice_brief(rec_like, include_dialogue=include_dialogue))

    next_turn = save_info.get("turn", 0) + 1
    ch_dir = save_info.get("chapter_dir") or "chapters"
    lines.append(f"\n✅ 【写后闭环命令】：写入 `{ch_dir}/第{next_turn:03d}话_[标题].md` 后执行：")
    lines.append(
        f"   python scripts/turn_helper.py commit \"{ch_dir}/第{next_turn:03d}话_[标题].md\" --autofix --canon-id {target_ch_id or save_info.get('canon_chapter_id') or 0} --coverage done --summary \"...\" --cliffhanger \"...\""
    )
    lines.append("=" * 78)
    return "\n".join(lines)
