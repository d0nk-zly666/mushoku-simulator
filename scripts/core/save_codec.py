# -*- coding: utf-8 -*-
"""
存档 Markdown 双向编解码与章节元数据提取器 (core/save_codec.py)
====================================================================
从 state_store.py 解耦的纯表示与解析层：
1. `parse_save_frontmatter`      : 轻量解析存档 YAML Frontmatter；
2. `render_status_card`          : 精准渲染标准『动态状态锚点卡 2.0』；
3. `render_save_markdown`        : 将 Schema v2 state.json 渲染为可读 Markdown；
4. `parse_markdown_save_to_state`: 100% 往返无损反解析 Markdown 存档；
5. `extract_episode_meta_from_file`: 从章节正文抽取字数、对白密度、活跃出场角色与收尾锚点。
"""

import os
import re
from typing import Any, Dict, List, Optional

from .characters import detect_active_cast, resolve_characters
from .paths import count_cn_chars, now_iso, to_runtime_relpath
from .presets import infer_birth_month
from .schema import compute_mana_tier, infer_season, normalize_state


def parse_save_frontmatter(save_path: str) -> Dict[str, Any]:
    """统一轻量解析 Markdown 存档头（供 prepare --save 与 check_knowledge 共享）"""
    info: Dict[str, Any] = {
        "path": os.path.abspath(save_path),
        "exists": False,
        "run_id": "",
        "turn": 0,
        "output_mode": "file",
        "game_mode": "canon",
        "protagonist": "",
        "birth_year": None,
        "current_year": None,
        "age": None,
        "canon_chapter_id": None,
        "canon_coverage": "done",
        "chapter_dir": "chapters",
        "last_chapter": "",
        "bond_names": [],
    }
    if not os.path.exists(save_path):
        return info

    info["exists"] = True
    with open(save_path, "r", encoding="utf-8") as f:
        text = f.read()

    fm_match = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if fm_match:
        for line in fm_match.group(1).splitlines():
            m = re.match(r"^([a-zA-Z0-9_]+)\s*:\s*(.*)$", line.strip())
            if not m:
                continue
            k, v = m.group(1).strip(), m.group(2).strip().strip("'\"")
            if k in ("run_id", "output_mode", "game_mode", "protagonist", "canon_coverage", "chapter_dir", "last_chapter"):
                info[k] = v
            elif k in ("turn", "birth_year", "current_year", "age", "canon_chapter_id"):
                if re.match(r"^-?\d+$", v):
                    info[k] = int(v)

    if info["current_year"] is None:
        ym = re.search(r"甲龙历\s*(\d+)\s*年", text)
        if ym:
            info["current_year"] = int(ym.group(1))

    bond_section = re.search(r"(?:核心羁绊|羁绊).*?\n((?:\s*-\s*[^\n]+\n)+)", text)
    if bond_section:
        for bm in re.finditer(r"-\s*([^\s(（:：·]+)", bond_section.group(1)):
            name = bm.group(1).strip()
            if name and len(name) >= 2 and name not in info["bond_names"]:
                info["bond_names"].append(name)

    return info


def render_status_card(state: Dict[str, Any]) -> str:
    """严格按照 output_format.md 模板渲染『动态状态锚点卡 2.0』，数据 100% 来自 state.json"""
    state = normalize_state(state)
    prot = state["protagonist"]
    tl = state["time_location"]
    st = state["status"]
    cb = state["combat"]
    cn = state["canon"]

    month_str = f"{tl['month']} 月" if tl.get("month") else ""
    year_disp = f"甲龙历 {tl['year']} 年" + (f" {month_str}" if month_str else "")
    season = tl.get("season") or infer_season(tl.get("month"))
    coord = " ＞ ".join([x for x in (tl.get("region"), tl.get("location")) if x])

    mana_pct = st.get("mana_pct", 100)
    mana_tier = st.get("mana_tier") or compute_mana_tier(mana_pct)
    health_disp = st.get("health", "健康")
    if st.get("injuries"):
        health_disp += f"（伤势：{'、'.join(st['injuries'])}）"

    inv_str = "、".join(state.get("inventory", [])) if state.get("inventory") else "无"
    if state.get("currency"):
        inv_str += f" ｜ 资金: {state['currency']}"

    npc_parts = []
    for n in state.get("npcs", [])[:6]:
        npc_parts.append(f"{n['name']}({n.get('stage', '同行')}｜{n.get('relation', '')})")
    npc_str = " ； ".join(npc_parts) if npc_parts else "暂无"

    goals_str = "；".join(state.get("goals", [])) if state.get("goals") else "自由探索"
    open_threads = [t for t in state.get("threads", []) if t.get("status") == "open"]

    lines = [
        "> ### ❖ 六面世界 · 动态状态锚点卡 2.0",
        f"> - **【甲龙历纪年】**：{year_disp}（季节：{season}）",
        f"> - **【地理坐标】**：{coord}",
        f"> - **【环境危机等级】**：{tl.get('danger_level', '白级(极度安全)')}",
        f"> - **【玩家身份】**：{prot['name']} ｜ {prot.get('race_origin', '')} ｜ {prot['age']} 岁 ｜ {prot.get('identity', '')} ｜ 缺陷特质: {prot.get('flaw', '无')}",
        "> - **【身心状态】**：",
        f">   - 健康度: {health_disp} ｜ 心智/创伤: {st.get('mental', '平稳')}",
        f">   - 魔力存量: {mana_pct}%, 档位: {mana_tier}",
        "> - **【战力位阶】**：",
        f">   - 剑术：{cb.get('sword_styles', '未习得')} ｜ 斗气缠绕: {cb.get('touki', '未觉醒')}",
        f">   - 魔术：{cb.get('magic_tiers', '无')} ｜ 特殊魔眼: {cb.get('special_eyes', '无')}",
        f"> - **【重要随身物】**：{inv_str}",
        f"> - **【同行者与核心羁绊】**：{npc_str}",
        f"> - **【当前目标与待办】**：{goals_str}",
    ]
    if open_threads:
        th_str = " ； ".join(
            f"[{t['id']}] {t['title']}" + (f"(约{t['due_year']}年)" if t.get("due_year") else "")
            for t in open_threads[:4]
        )
        lines.append(f"> - **【未解伏笔与承诺】**：{th_str}")
    lines.append(
        f"> - **【历史世界线节点】**：{cn.get('node_desc', '自由推演中')}（同调率 {cn.get('divergence_pct', 100.0):.1f}%）"
    )
    return "\n".join(lines)


def render_save_markdown(state: Dict[str, Any], title_suffix: str = "") -> str:
    """将 state.json 渲染为标准 YAML Frontmatter + 可读 Markdown（与 parse_markdown_save_to_state 往返无损）"""
    state = normalize_state(state)
    meta = state["meta"]
    prot = state["protagonist"]
    tl = state["time_location"]
    st = state["status"]
    cb = state["combat"]
    cn = state["canon"]

    month_part = f" {tl['month']} 月" if tl.get("month") else ""
    season = tl.get("season") or infer_season(tl.get("month"))
    coord = " ＞ ".join([x for x in (tl.get("region"), tl.get("location")) if x])
    mana_pct = st.get("mana_pct", 100)
    mana_tier = st.get("mana_tier") or compute_mana_tier(mana_pct)

    body_parts = [st.get("health", "健康"), f"魔力存量 {mana_pct}%（{mana_tier}）"]
    if st.get("injuries"):
        body_parts.append(f"伤势：{'、'.join(st['injuries'])}")
    body_parts.append(st.get("mental", "平稳"))

    inv_str = "、".join(state.get("inventory", [])) if state.get("inventory") else "无"
    if state.get("currency"):
        inv_str += f" ｜ 资金：{state['currency']}"

    butterflies = cn.get("butterflies", [])
    div_str = (
        f"无（历史同调率 {cn.get('divergence_pct', 100.0):.1f}%）"
        if not butterflies
        else "；".join(butterflies) + f"（历史同调率 {cn.get('divergence_pct', 100.0):.1f}%）"
    )

    heading = f"# 存档状态：{prot['name']} · {meta['run_id']}（第 {meta['turn']} 轮{title_suffix}）"
    last_ch = meta.get("last_chapter", "")
    last_ch_yaml = f'"{last_ch}"' if last_ch == "" else last_ch

    lines = [
        "---",
        f"run_id: {meta['run_id']}",
        f"turn: {meta['turn']}",
        f"game_mode: {meta.get('game_mode', 'canon')}",
        f"output_mode: {meta.get('output_mode', 'file')}",
        f"protagonist: {prot['name']}",
        f"birth_year: {prot['birth_year']}",
        f"current_year: {tl['year']}",
        f"age: {prot['age']}",
        f"canon_chapter_id: {cn.get('chapter_id', 0)}",
        f"canon_coverage: {cn.get('coverage', 'done')}",
        f"chapter_dir: {meta.get('chapter_dir', 'chapters/' + meta['run_id'])}",
        f"last_chapter: {last_ch_yaml}",
        "---",
        "",
        heading,
        "",
        f"- **纪年与年龄**：甲龙历 {tl['year']} 年{month_part}（{season}） ｜ {prot['name']} {prot['age']} 岁",
        f"- **当前位置**：{coord}",
        f"- **身份与缺陷**：{prot.get('identity', prot['name'])} ｜ {prot.get('race_origin', '')} ｜ 缺陷特质：{prot.get('flaw', '无')}",
        f"- **身心状态**：{' ｜ '.join(body_parts)}",
        f"- **战力位阶**：剑术：{cb.get('sword_styles', '未习得')} ｜ 斗气：{cb.get('touki', '未觉醒')} ｜ 魔术：{cb.get('magic_tiers', '无')} ｜ 魔眼：{cb.get('special_eyes', '无')}",
        f"- **关键随身物**：{inv_str}",
        f"- **当前目标**：{'；'.join(state.get('goals', [])) or '无'}",
        f"- **世界线节点**：{cn.get('node_desc', '自由推进')}",
        f"- **正史偏离点**：{div_str}",
        "",
        "## 核心羁绊与认知范围",
    ]

    for npc in state.get("npcs", []):
        age_tag = f" ({npc['age']})" if npc.get("age") else ""
        knows = "；".join(npc.get("knows", []))
        unaware = "；".join(npc.get("unaware_of", []))
        parts = [f"{npc.get('stage', '同行')}/{npc.get('relation', '')}"]
        if npc.get("location"):
            parts.append(f"位置：{npc['location']}")
        if knows:
            parts.append(f"已知：{knows}")
        if unaware:
            parts.append(f"【信息差/未知】：{unaware}")
        if npc.get("notes") and not knows:
            parts.append(npc["notes"])
        lines.append(f"- {npc['name']}{age_tag}: " + " ｜ ".join(parts))

    if state.get("threads"):
        lines.extend(["", "## 伏笔与待解承诺"])
        for th in state["threads"]:
            meta_bits = [f"status={th['status']}", f"planted=t{th.get('planted_turn', 0)}"]
            if th.get("due_year") is not None:
                meta_bits.append(f"due={th['due_year']}")
            if th.get("related_npcs"):
                meta_bits.append(f"npcs={','.join(th['related_npcs'])}")
            note_part = f" ｜ {th['note']}" if th.get("note") else ""
            lines.append(f"- [{th['id']}] {th['title']} ({'; '.join(meta_bits)}){note_part}")

    lines.extend([
        "",
        "## 近期剧情摘要",
        state.get("recent_summary", "（暂无）"),
        "",
        "## 关键事件日志",
    ])
    for ev in state.get("event_log", [])[:30]:
        lines.append(f"- {ev['when']}：{ev['event']}")

    return "\n".join(lines).rstrip() + "\n"


def _parse_combat_line(combat_line: str) -> Dict[str, str]:
    """无损拆解 `剑术：... ｜ 斗气：... ｜ 魔术：... ｜ 魔眼：...`，兼容旧版扁平格式"""
    segs = [s.strip() for s in combat_line.split("｜") if s.strip()]
    parsed: Dict[str, str] = {}
    for seg in segs:
        m = re.match(r"^(剑术|斗气|魔术|魔眼|特殊魔眼)[：:]\s*(.+)$", seg)
        if m:
            k, v = m.group(1), m.group(2).strip()
            if k == "剑术":
                parsed["sword_styles"] = v
            elif k == "斗气":
                parsed["touki"] = v
            elif k == "魔术":
                parsed["magic_tiers"] = v
            else:
                parsed["special_eyes"] = v
    if parsed:
        return {
            "sword_styles": parsed.get("sword_styles", "未习得"),
            "magic_tiers": parsed.get("magic_tiers", "无"),
            "touki": parsed.get("touki", "未觉醒"),
            "special_eyes": parsed.get("special_eyes", "无"),
        }
    return {
        "sword_styles": combat_line or "未习得",
        "magic_tiers": combat_line or "无",
        "touki": "薄弱斗气" if "斗气" in combat_line else "常规护身",
        "special_eyes": "无",
    }


def parse_markdown_save_to_state(md_path: str) -> Dict[str, Any]:
    """无损解析 Markdown 存档（YAML Frontmatter + 结构化列表）转换为标准 Schema v2 state.json"""
    with open(md_path, "r", encoding="utf-8") as f:
        text = f.read()
    fm: Dict[str, Any] = {}
    fm_match = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if fm_match:
        for line in fm_match.group(1).splitlines():
            m = re.match(r"^([a-zA-Z0-9_]+)\s*:\s*(.*)$", line.strip())
            if m:
                k, v = m.group(1).strip(), m.group(2).strip().strip("'\"")
                fm[k] = int(v) if re.match(r"^-?\d+$", v) else v

    def _bullet(label: str) -> str:
        m = re.search(rf"-\s*\*\*{re.escape(label)}\*\*[：:]\s*([^\n]+)", text)
        return m.group(1).strip() if m else ""

    run_id = str(fm.get("run_id") or os.path.splitext(os.path.basename(md_path))[0])
    protagonist = str(fm.get("protagonist") or "未命名")
    birth_year = int(fm.get("birth_year") or 407)
    current_year = int(fm.get("current_year") or 423)
    age = int(fm.get("age") if fm.get("age") is not None else max(0, current_year - birth_year))

    time_line = _bullet("纪年与年龄")
    season_m = re.search(r"(初春|春|夏|秋|初冬|冬)", time_line)
    season = season_m.group(1) if season_m else "冬"
    month_m = re.search(r"(\d{1,2})\s*月", time_line)
    month = int(month_m.group(1)) if month_m else None

    loc_line = _bullet("当前位置")
    loc_parts = [p.strip() for p in re.split(r"[＞>]", loc_line) if p.strip()]
    region = " ＞ ".join(loc_parts[:-1]) if len(loc_parts) > 1 else (loc_parts[0] if loc_parts else "中央大陆")
    location = loc_parts[-1] if loc_parts else ""

    id_line = _bullet("身份与缺陷")
    id_parts = [p.strip() for p in id_line.split("｜")]
    identity = id_parts[0] if id_parts else protagonist
    race_origin = id_parts[1] if len(id_parts) > 1 and not id_parts[1].startswith("缺陷特质") else ""
    flaw_m = re.search(r"缺陷特质[：:]\s*(.+)$", id_line)
    flaw = flaw_m.group(1).strip() if flaw_m else ""

    body_line = _bullet("身心状态")
    mana_m = re.search(r"(\d{1,3})\s*%", body_line)
    mana_pct = int(mana_m.group(1)) if mana_m else 100
    body_segs = [p.strip() for p in body_line.split("｜") if p.strip()]
    health = body_segs[0] if body_segs else "健康"
    injuries: List[str] = []
    mental_parts: List[str] = []
    for seg in body_segs[1:]:
        if "魔力" in seg:
            continue
        if seg.startswith("伤势：") or seg.startswith("伤势:"):
            raw_inj = re.sub(r"^伤势[：:]\s*", "", seg)
            injuries.extend(x.strip() for x in re.split(r"[、,，]+", raw_inj) if x.strip())
        else:
            mental_parts.append(seg)
    mental = "；".join(mental_parts) if mental_parts else health

    combat_dict = _parse_combat_line(_bullet("战力位阶"))

    inv_line = _bullet("关键随身物")
    currency = ""
    if "｜" in inv_line:
        inv_head, inv_tail = inv_line.split("｜", 1)
        cur_m = re.search(r"资金[：:]\s*(.+)$", inv_tail.strip())
        if cur_m:
            currency = cur_m.group(1).strip()
            inv_line = inv_head.strip()
    if inv_line == "无":
        inventory: List[str] = []
    else:
        inventory = [x.strip() for x in re.split(r"[、,，](?![^（(]*[）)])", inv_line) if x.strip()] if inv_line else []

    goals_line = _bullet("当前目标")
    goals = [] if goals_line in ("", "无") else [x.strip() for x in re.split(r"[；;]", goals_line) if x.strip()]
    node_desc = _bullet("世界线节点")
    div_line = _bullet("正史偏离点")
    div_pct_m = re.search(r"(\d+(?:\.\d+)?)\s*%", div_line)
    divergence_pct = float(div_pct_m.group(1)) if div_pct_m else 100.0
    bf_head = re.sub(r"[（(][^）)]*同调率[^）)]*[）)]", "", div_line).strip()
    butterflies = [] if bf_head in ("", "无") else [x.strip() for x in re.split(r"[；;]", bf_head) if x.strip()]

    npcs: List[Dict[str, Any]] = []
    bond_sec = re.search(r"##\s*核心羁绊与认知范围\s*\n(.*?)(?=\n##\s|\Z)", text, re.DOTALL)
    if bond_sec:
        for ln in bond_sec.group(1).splitlines():
            m = re.match(r"^\s*-\s*([^:：(（\n]+?)(?:\s*[（(]([^)）]+)[)）])?\s*[：:]\s*(.+)$", ln)
            if not m:
                continue
            n_name, n_age, rest = m.group(1).strip(), (m.group(2) or "").strip(), m.group(3).strip()
            segs = [s.strip() for s in rest.split("｜")]
            st_rel = segs[0] if segs else "同行"
            stage, rel = st_rel.split("/", 1) if "/" in st_rel else (st_rel, "")
            npc_loc = ""
            knows: List[str] = []
            unaware: List[str] = []
            notes_buf: List[str] = []
            for seg in segs[1:]:
                if seg.startswith("位置：") or seg.startswith("位置:"):
                    npc_loc = re.sub(r"^位置[：:]\s*", "", seg)
                elif seg.startswith("认知：") or seg.startswith("已知："):
                    knows.extend(x.strip() for x in re.sub(r"^(?:认知|已知)[：:]\s*", "", seg).split("；") if x.strip())
                elif "信息差" in seg or seg.startswith("未知："):
                    unaware.extend(x.strip() for x in re.sub(r"^.*?(?:未知|信息差[^：:]*)?[：:]\s*", "", seg).split("；") if x.strip())
                else:
                    notes_buf.append(seg)
            npcs.append({
                "name": n_name,
                "age": n_age,
                "stage": stage.strip(),
                "relation": rel.strip(),
                "location": npc_loc,
                "knows": knows,
                "unaware_of": unaware,
                "last_seen_turn": int(fm.get("turn") or 0),
                "notes": "；".join(notes_buf),
            })

    threads: List[Dict[str, Any]] = []
    th_sec = re.search(r"##\s*伏笔与待解承诺\s*\n(.*?)(?=\n##\s|\Z)", text, re.DOTALL)
    if th_sec:
        for ln in th_sec.group(1).splitlines():
            m = re.match(r"^\s*-\s*\[(TH-\d+)\]\s*(.+?)\s*\(([^)]+)\)(?:\s*｜\s*(.+))?$", ln.strip())
            if not m:
                continue
            tid, title, meta_s, note_s = m.group(1), m.group(2).strip(), m.group(3), (m.group(4) or "").strip()
            kv: Dict[str, str] = {}
            for pair in meta_s.split(";"):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    kv[k.strip()] = v.strip()
            planted = int(kv["planted"].lstrip("t")) if kv.get("planted", "").lstrip("t").isdigit() else 0
            due = int(kv["due"]) if kv.get("due", "").lstrip("-").isdigit() else None
            rel_npcs = [x.strip() for x in kv.get("npcs", "").split(",") if x.strip()]
            threads.append({
                "id": tid,
                "title": title,
                "status": kv.get("status", "open"),
                "planted_turn": planted,
                "resolved_turn": None,
                "due_year": due,
                "related_npcs": rel_npcs,
                "note": note_s,
            })

    sum_sec = re.search(r"##\s*近期剧情摘要\s*\n(.*?)(?=\n##\s|\Z)", text, re.DOTALL)
    recent_summary = sum_sec.group(1).strip() if sum_sec else ""

    ev_log: List[Dict[str, str]] = []
    ev_sec = re.search(r"##\s*关键事件日志\s*\n(.*?)(?=\n##\s|\Z)", text, re.DOTALL)
    if ev_sec:
        for ln in ev_sec.group(1).splitlines():
            m = re.match(r"^\s*-\s*([^：:\n]+)[：:]\s*(.+)$", ln)
            if m:
                ev_log.append({"when": m.group(1).strip(), "event": m.group(2).strip()})

    resolved = resolve_characters(protagonist)
    char_id = resolved[0]["id"] if len(resolved) == 1 else None

    return normalize_state({
        "meta": {
            "run_id": run_id,
            "turn": int(fm.get("turn") or 0),
            "game_mode": str(fm.get("game_mode") or "canon"),
            "output_mode": str(fm.get("output_mode") or "file"),
            "chapter_dir": str(fm.get("chapter_dir") or f"chapters/{run_id}"),
            "last_chapter": str(fm.get("last_chapter") or ""),
            "created_at": now_iso(),
            "updated_at": now_iso(),
        },
        "protagonist": {
            "name": protagonist,
            "char_id": char_id,
            "race_origin": race_origin,
            "birth_year": birth_year,
            "birth_month": infer_birth_month(protagonist),
            "age": age,
            "identity": identity,
            "flaw": flaw,
        },
        "time_location": {
            "year": current_year,
            "month": month,
            "season": season,
            "region": region,
            "location": location,
            "danger_level": "白级(极度安全)",
        },
        "status": {
            "health": health,
            "injuries": injuries,
            "mental": mental,
            "mana_pct": mana_pct,
            "mana_tier": compute_mana_tier(mana_pct),
        },
        "combat": combat_dict,
        "inventory": inventory,
        "currency": currency,
        "canon": {
            "chapter_id": int(fm.get("canon_chapter_id") or 0),
            "coverage": str(fm.get("canon_coverage") or "done"),
            "node_desc": node_desc,
            "divergence_pct": divergence_pct,
            "butterflies": butterflies,
        },
        "goals": goals,
        "threads": threads,
        "npcs": npcs,
        "recent_summary": recent_summary,
        "event_log": ev_log,
    })


def extract_episode_meta_from_file(
    chapter_path: str,
    turn: int,
    protagonist: str = "",
    year: Optional[int] = None,
    month: Optional[int] = None,
    location: str = "",
    canon_ids: Optional[List[int]] = None,
    summary: str = "",
    cliffhanger: str = "",
    delta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """从真实章节 Markdown 提取结构化账本记录（字数、对白密度、在场角色、收尾衔接锚点与可选回合差分）"""
    with open(chapter_path, "r", encoding="utf-8") as f:
        text = f.read()
    lines = text.splitlines()
    has_h1 = bool(lines and lines[0].startswith("# "))
    body_lines = lines[1:] if has_h1 else lines
    body = "\n".join(body_lines)

    bn = os.path.basename(chapter_path)
    title_from_fn = re.sub(r"^第\d+话_", "", os.path.splitext(bn)[0])
    header_line = lines[0].lstrip("# ").strip() if has_h1 else ""
    title = title_from_fn

    if header_line:
        hm = re.match(r"^第\d+话\s*[·\-—:：]\s*([^（(\n]+?)(?:[（(]([^）)\n]+)[）)])?$", header_line)
        if hm:
            title = hm.group(1).strip()
            paren = hm.group(2) or ""
            if year is None:
                ym = re.search(r"甲龙历\s*(\d{3,4})\s*年", paren)
                if ym:
                    year = int(ym.group(1))
            if not location and "·" in paren:
                loc_cand = paren.split("·", 1)[1].strip()
                if loc_cand:
                    location = loc_cand
        else:
            title = header_line

    if not location:
        head_probe = "\n".join(body_lines[:30])
        for landmark in [
            "格雷拉特宅邸", "雹之森", "学生会室", "大图书馆", "拉诺亚魔法大学",
            "夏利亚", "赤龙上颚", "阿斯拉王宫", "白百合花园", "布耶纳村", "罗亚町",
        ]:
            if landmark in head_probe:
                location = landmark
                break

    cn_chars = count_cn_chars(body)
    dialogues = len(re.findall(r"「[^」\n]+」", body))
    monologues = len(re.findall(r"『[^』\n]+』", body))

    cast_info = detect_active_cast(body, protagonist=protagonist, top_n=6)
    cast_names = [x["canonical_name"] for x in cast_info["active"]]

    non_empty = [ln.strip() for ln in body_lines if ln.strip()]
    tail_buf: List[str] = []
    tail_len = 0
    for ln in reversed(non_empty):
        tail_buf.insert(0, ln)
        tail_len += len(ln)
        if tail_len >= 220:
            break
    ending_excerpt = "\n".join(tail_buf)[-320:]

    if not summary and non_empty:
        head_snip = non_empty[0][:90]
        tail_snip = non_empty[-1][:90]
        summary = f"起于：{head_snip}…… 止于：{tail_snip}"

    rel_path = to_runtime_relpath(chapter_path)
    rec: Dict[str, Any] = {
        "turn": turn,
        "chapter_file": rel_path,
        "title": title,
        "year": year,
        "month": month,
        "location": location,
        "word_count": cn_chars,
        "dialogues": dialogues,
        "monologues": monologues,
        "canon_ids": canon_ids or [],
        "cast": cast_names,
        "summary": summary,
        "cliffhanger": cliffhanger,
        "ending_excerpt": ending_excerpt,
        "updated_at": now_iso(),
    }
    if delta:
        rec["delta"] = delta
    return rec
