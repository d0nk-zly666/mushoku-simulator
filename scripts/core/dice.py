# -*- coding: utf-8 -*-
"""
真随机四维检定引擎 3.0 (core/dice.py)
====================================================================
实现 combat.md 四维判定机制，彻底告别 LLM 凭空口胡点数：
1. 间合与环境修正（terrain）；
2. 自动对称流派生克矩阵（剑/水/北三大剑派、乱魔术、无咏唱、魔导铠、斗神铠、预知魔眼、重力魔术、结界、奇袭）；
3. 生理与魔力负荷修正（同步读取 state.status.injuries + health + mana_pct）；
4. 境界/技能加值（bonus）+ 真随机 D100（支持优势/劣势 2d100 取高/取低 & --seed 单测复现）；
5. 【v7.0 修复】大成功/大失败与 success 布尔契约 100% 一致（绝不出现 大成功+success=False）；
6. 【v7.0 新增】解析主角战力位阶上下文与建议魔力消耗，支持可选 --apply-mana 自动扣魔。
"""

import random
import re
import secrets
from typing import Any, Dict, List, Optional, Tuple

from .paths import now_iso
from .schema import compute_mana_tier
from .state_store import append_roll, load_active_state, save_run_state

# 显式流派生克基础表：(我方流派, 敌方流派) -> (修正值, 原因)
_BASE_STYLE_MATCHUPS: Dict[Tuple[str, str], Tuple[int, str]] = {
    ("剑神流", "北神流"): (12, "剑神流极速先手压制北神流诡变节奏"),
    ("剑神流", "水神流"): (-12, "剑神流直线猛攻易被水神流借力反制"),
    ("剑神流", "常规咏唱"): (14, "剑神流突进斩击在吟唱完成前抢占先手"),
    ("剑神流", "范围魔术"): (-8, "超范围魔术限制剑神流直线突进空间"),
    ("水神流", "剑神流"): (12, "水神流后发先至专克剑神流极速斩击"),
    ("水神流", "北神流"): (-10, "水神流难防北神流环境奇招与乱战"),
    ("水神流", "范围魔术"): (-14, "水神流反制架势难以硬吃范围轰炸"),
    ("水神流", "无咏唱魔术"): (-8, "无咏唱多向连发打乱水神流单点接招节奏"),
    ("北神流", "水神流"): (10, "北神流诡变借势打破水神流静守架势"),
    ("北神流", "剑神流"): (-12, "北神流正面对速不及顶尖剑神流"),
    ("北神流", "常规咏唱"): (10, "北神流地形突袭与牵制压迫咏唱术士"),
    ("乱魔术", "常规咏唱"): (18, "乱魔术逆向共振打散未成型魔力回路"),
    ("乱魔术", "无咏唱魔术"): (8, "乱魔术可干扰近距无咏唱魔力成型"),
    ("无咏唱魔术", "常规咏唱"): (14, "无咏唱施法速度远超常规咏唱"),
    ("无咏唱魔术", "水神流"): (8, "无咏唱瞬发弹幕撕开水神流静守反制"),
    ("魔导铠", "剑神流"): (15, "魔导铠厚重魔导装甲与输出抵消剑神流初击"),
    ("魔导铠", "北神流"): (12, "魔导铠绝对物理防护压制北神流奇招"),
    ("魔导铠", "范围魔术"): (10, "魔导铠结界与装甲大幅减免范围魔术冲击"),
    ("斗神铠", "魔导铠"): (18, "黄金斗神铠绝对防御与再生力凌驾常规魔导铠"),
    ("斗神铠", "剑神流"): (18, "黄金斗神铠硬抗光之太刀并压制近战锋芒"),
    ("结界魔术", "范围魔术"): (12, "结界魔术吸收并偏转大范围魔力余波"),
    ("暗杀奇袭", "常规咏唱"): (16, "先手隐匿奇袭令常规咏唱者来不及起手"),
    ("预知魔眼", "剑神流"): (10, "预知魔眼提前洞察起手轨迹化解部分先手优势"),
    ("预知魔眼", "暗杀奇袭"): (14, "预知魔眼识破盲区突袭轨迹抢占反制先机"),
    ("重力魔术", "北神流"): (12, "重力场封锁诡异步法与环境借力机动"),
    ("光之太刀", "水神流"): (6, "极速光之太刀突破常规水神流中低阶防线"),
}


def _build_symmetric_matchups() -> Dict[Tuple[str, str], Tuple[int, str]]:
    """自动补全所有反向生克关系，彻底消除玩家处于被克制侧时修正归零的漏洞"""
    table = dict(_BASE_STYLE_MATCHUPS)
    for (s_a, s_b), (val, why) in list(_BASE_STYLE_MATCHUPS.items()):
        if (s_b, s_a) not in table:
            rev_why = f"遭敌方「{s_a}」压制：{why}" if val > 0 else f"反制敌方「{s_a}」：{why}"
            table[(s_b, s_a)] = (-val, rev_why)
    return table


STYLE_MATCHUPS: Dict[Tuple[str, str], Tuple[int, str]] = _build_symmetric_matchups()

TERRAIN_MODS = {
    "极优": 15,
    "有利": 10,
    "常规": 0,
    "平稳": 0,
    "狭窄": -5,
    "泥泞": -8,
    "不利": -10,
    "恶劣": -15,
    "绝境": -20,
}

_SEVERE_INJURY_KEYS = ("重伤", "骨折", "断", "穿刺", "失血", "重创", "残疾", "内出血", "贯穿")
_LIGHT_INJURY_KEYS = ("擦伤", "轻伤", "淤青", "轻微", "酸痛", "皮外伤", "扭伤")
_MAGIC_STYLES = {"乱魔术", "无咏唱魔术", "常规咏唱", "范围魔术", "结界魔术", "重力魔术", "魔导铠"}
_TIER_KEYWORDS = ("神级", "剑神", "水神", "北神", "帝级", "剑帝", "水帝", "北帝", "王级", "剑王", "水王", "北王", "圣级", "剑圣", "上级", "中级", "初级")


def _injury_penalty(injury: str) -> int:
    if any(k in injury for k in _SEVERE_INJURY_KEYS):
        return -15
    if any(k in injury for k in _LIGHT_INJURY_KEYS):
        return -5
    return -8


def _compute_physiology_mod(state: Optional[Dict[str, Any]], fatigue: Optional[str] = None) -> List[Dict[str, Any]]:
    mods: List[Dict[str, Any]] = []
    if state:
        st = state.get("status", {})
        health = str(st.get("health", "健康"))
        injuries = [str(x).strip() for x in (st.get("injuries") or []) if str(x).strip()]
        mana_pct = int(st.get("mana_pct", 100))

        if injuries:
            raw_pen = sum(_injury_penalty(inj) for inj in injuries)
            capped_pen = max(-30, raw_pen)
            mods.append({
                "dim": "伤势负荷(存档)",
                "value": capped_pen,
                "reason": f"当前在身伤势：{'、'.join(injuries)}",
            })
        elif "重伤" in health or "残疾" in health:
            mods.append({"dim": "生理负荷(存档)", "value": -20, "reason": f"当前状态：{health}"})
        elif "轻伤" in health:
            mods.append({"dim": "生理负荷(存档)", "value": -8, "reason": f"当前状态：{health}"})

        if mana_pct < 5:
            mods.append({"dim": "魔力枯竭(存档)", "value": -35, "reason": f"魔力仅剩 {mana_pct}%，濒临昏迷咯血"})
        elif mana_pct < 25:
            mods.append({"dim": "魔力濒竭(存档)", "value": -15, "reason": f"魔力仅剩 {mana_pct}%，回路过载"})
        elif mana_pct < 50:
            mods.append({"dim": "魔力消耗(存档)", "value": -5, "reason": f"魔力余量 {mana_pct}%"})

    if fatigue:
        f_map = {"轻度": -5, "中度": -12, "重度": -22, "力竭": -30}
        if fatigue in f_map:
            mods.append({"dim": "即时疲劳", "value": f_map[fatigue], "reason": f"生理负荷：{fatigue}"})
    return mods


def _extract_combat_context(state: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not state:
        return {}
    cb = state.get("combat", {})
    sword = str(cb.get("sword_styles") or "")
    magic = str(cb.get("magic_tiers") or "")
    touki = str(cb.get("touki") or "")
    eyes = str(cb.get("special_eyes") or "")
    highest_sword = next((k for k in _TIER_KEYWORDS if k in sword), "")
    highest_magic = next((k for k in _TIER_KEYWORDS if k in magic), "")
    return {
        "sword_tier": highest_sword or ("实战级" if "实战" in sword else "未习得"),
        "magic_tier": highest_magic or ("具备魔术" if magic and magic not in ("无", "未习得") else "无"),
        "chantless": "无咏唱" in magic,
        "has_touki": not any(x in touki for x in ("未觉醒", "绝缘", "无")),
        "special_eyes": eyes if eyes and eyes != "无" else "",
    }


def _estimate_mana_cost(action: str, style: Optional[str], tier: str) -> int:
    is_magic_act = bool(
        (style and style.strip() in _MAGIC_STYLES)
        or re.search(r"(魔术|乱魔|治愈|结界|岩炮弹|水球|雷|火球|风|魔导铠|转移|召唤)", action or "")
    )
    if not is_magic_act:
        return 0
    base = 12 if style in ("范围魔术", "魔导铠", "重力魔术") else 6
    if tier == "大失败":
        return base * 2
    if tier == "险胜":
        return base + 4
    if tier == "大成功":
        return max(3, base - 2)
    return base


def perform_roll(
    action: str,
    dc: int = 50,
    style: Optional[str] = None,
    enemy_style: Optional[str] = None,
    terrain: str = "常规",
    fatigue: Optional[str] = None,
    bonus: int = 0,
    advantage: str = "normal",
    seed: Optional[int] = None,
    use_state: bool = True,
    log_to_run: bool = True,
    apply_mana_cost: bool = False,
) -> Dict[str, Any]:
    state = load_active_state() if use_state else None
    rng = random.Random(seed) if seed is not None else secrets.SystemRandom()

    adv_mode = advantage if advantage in ("normal", "advantage", "disadvantage") else "normal"
    if adv_mode == "normal":
        raw_d100 = rng.randint(1, 100)
        rolls_pair: Optional[List[int]] = None
    else:
        r1, r2 = rng.randint(1, 100), rng.randint(1, 100)
        rolls_pair = [r1, r2]
        raw_d100 = max(r1, r2) if adv_mode == "advantage" else min(r1, r2)

    modifiers: List[Dict[str, Any]] = []

    # 1. 间合与环境
    if terrain in TERRAIN_MODS:
        if TERRAIN_MODS[terrain] != 0:
            modifiers.append({"dim": "间合与环境", "value": TERRAIN_MODS[terrain], "reason": f"环境态势：{terrain}"})
    elif terrain and terrain.lstrip("+-").isdigit():
        val = int(terrain)
        if val != 0:
            modifiers.append({"dim": "间合与环境", "value": val, "reason": "自定义环境修正"})

    # 2. 流派生克（自动对称查表）
    if style and enemy_style:
        pair = (style.strip(), enemy_style.strip())
        if pair in STYLE_MATCHUPS:
            val, why = STYLE_MATCHUPS[pair]
            modifiers.append({"dim": "流派生克", "value": val, "reason": why})

    # 3. 生理与魔力负荷
    modifiers.extend(_compute_physiology_mod(state, fatigue=fatigue))

    # 4. 境界/外物/熟练加值
    if bonus != 0:
        modifiers.append({"dim": "位阶与加值", "value": bonus, "reason": "技能/装备/境界修正"})

    net_mod = sum(m["value"] for m in modifiers)
    total = raw_d100 + net_mod
    margin = total - dc

    is_nat_crit = raw_d100 >= 96
    is_nat_fumble = raw_d100 <= 5
    natural_event = ""

    # 严格不变量：success == (tier in ("大成功", "成功", "险胜"))
    if margin >= 35 or (is_nat_crit and margin >= 0):
        tier = "大成功"
        success = True
        consequence = "干净利落压制/突破，动作行云流水，旁观者产生强烈震撼回馈。"
        if is_nat_crit:
            natural_event = "nat_crit"
    elif is_nat_fumble and margin >= 0:
        tier = "险胜"
        success = True
        natural_event = "nat_low_recovered"
        consequence = "虽凭绝对实力勉强压过难度线，但临场出现天然失手破绽，仍须付出意外擦伤、失位或额外魔力损耗。"
    elif margin >= 8:
        tier = "成功"
        success = True
        consequence = "达成行动意图，承受常规魔力或体力消耗。"
    elif margin >= 0:
        tier = "险胜"
        success = True
        consequence = "勉强过关，但需付出轻度擦伤、失位、魔力过载或暴露破绽的代价。"
    elif is_nat_crit and margin < 0:
        tier = "失败"
        success = False
        natural_event = "nat_high_overmatched"
        consequence = "虽掷出极高天然骰，但双方实力或绝境差距过于悬殊仍未能正面破局；可换取一线保命契机或体面脱身窗口。"
    elif is_nat_fumble or margin <= -35:
        tier = "大失败"
        success = False
        if is_nat_fumble:
            natural_event = "nat_fumble"
        consequence = "严重受挫！触发不可逆凡胎代价（重创/脱力/魔力反噬/器物损毁/局面失控），严禁强行美化挽尊。"
    else:
        tier = "失败"
        success = False
        consequence = "意图受阻，陷入下风或遭受对手反击，必须如实结算物理与心理后果。"

    flaw_note = ""
    if state:
        raw_flaw = str(state.get("protagonist", {}).get("flaw") or "").strip()
        if raw_flaw and raw_flaw not in ("无", "待定"):
            flaw_note = raw_flaw

    suggested_mana_cost = _estimate_mana_cost(action, style, tier)
    mana_applied: Optional[Dict[str, Any]] = None
    if apply_mana_cost and state and suggested_mana_cost > 0:
        old_mana = int(state["status"].get("mana_pct", 100))
        new_mana = max(0, old_mana - suggested_mana_cost)
        state["status"]["mana_pct"] = new_mana
        state["status"]["mana_tier"] = compute_mana_tier(new_mana)
        save_run_state(state, render_current=True, set_active=True)
        mana_applied = {"before": old_mana, "after": new_mana, "cost": suggested_mana_cost}

    result: Dict[str, Any] = {
        "timestamp": now_iso(),
        "run_id": state["meta"]["run_id"] if state else "",
        "turn": int(state["meta"]["turn"]) + 1 if state else None,
        "action": action,
        "dc": dc,
        "style": style or "",
        "enemy_style": enemy_style or "",
        "advantage": adv_mode,
        "rolls_pair": rolls_pair,
        "raw_d100": raw_d100,
        "modifiers": modifiers,
        "net_mod": net_mod,
        "total": total,
        "margin": margin,
        "success": success,
        "tier": tier,
        "natural_event": natural_event,
        "consequence_hint": consequence,
        "flaw_reminder": flaw_note,
        "combat_context": _extract_combat_context(state),
        "suggested_mana_cost": suggested_mana_cost,
        "mana_applied": mana_applied,
    }

    if log_to_run and state:
        append_roll(state["meta"]["run_id"], result)

    return result


def print_roll_report(res: Dict[str, Any]) -> None:
    icon = "🎯" if res["tier"] == "大成功" else ("✅" if res["success"] else ("💀" if res["tier"] == "大失败" else "❌"))
    adv_tag = ""
    if res.get("advantage") == "advantage":
        adv_tag = f" [优势 2d100={res.get('rolls_pair')} 取高]"
    elif res.get("advantage") == "disadvantage":
        adv_tag = f" [劣势 2d100={res.get('rolls_pair')} 取低]"
    print("=" * 68)
    print(f"🎲 四维公开检定 [{res['action']}]  ->  {icon} {res['tier']} (净差 {res['margin']:+d})")
    print("-" * 68)
    print(f"  公开 D100 原骰 : {res['raw_d100']}{adv_tag}")
    if res["modifiers"]:
        for m in res["modifiers"]:
            print(f"  {m['dim']:<12}: {m['value']:+d}  （{m['reason']}）")
    else:
        print("  四维修正       : +0  （常规条件）")
    print(f"  最终结果       : {res['raw_d100']} ({res['net_mod']:+d}) = {res['total']}  vs  DC {res['dc']}")
    print(f"  因果裁定指引   : {res['consequence_hint']}")
    if res.get("suggested_mana_cost"):
        if res.get("mana_applied"):
            ma = res["mana_applied"]
            print(f"  💧 魔力已结算  : -{ma['cost']}% ({ma['before']}% -> {ma['after']}%)")
        else:
            print(f"  💧 建议魔力消耗: 约 -{res['suggested_mana_cost']}%（提交时可附 --mana 扣减，或传 --apply-mana 自动扣魔）")
    if res.get("flaw_reminder"):
        print(f"  ⚠️ 缺陷特质提醒: {res['flaw_reminder']}")
    print("=" * 68)
