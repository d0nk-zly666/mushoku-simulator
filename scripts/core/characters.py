# -*- coding: utf-8 -*-
"""
统一角色库编译、精准实体解析与原文出场人物识别 (core/characters.py)
====================================================================
解决三大核心痛点：
1. 06 家族谱系与 07 声音指纹跨文件精准归并（消除 21 组串名/重复条目）；
2. 严禁按间隔号 `·` 拆词与危险子串匹配（如 摩尔≠克里夫·格利摩尔、莉莉≠莉莉娅、加尔≠妮娜）；
3. 完整保留全部 7 项声音指纹，确保「高频词句」「经典对白」「严禁出现的OOC行为禁令」永不截断；
4. 原文出场人物识别按「对白关联 > 动作在场 > 普通提及」加权，区分真正在场角色与顺口提及。
"""

import json
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from .paths import ALIASES_FILE, CHARACTERS_FILE, KNOWLEDGE_DIR

MODULE_07_PATH = os.path.join(KNOWLEDGE_DIR, "07_理不尽孙之手文学引擎与全员声音指纹.md")
MODULE_06_PATH = os.path.join(KNOWLEDGE_DIR, "06_格雷拉特家族谱系与外传蛇足.md")

# 06 家族谱系标题 -> 07 规范短名显式清理前缀
_RELATION_PREFIX_RE = re.compile(
    r"^(?:正妻|二妻|三妻|长女|次子|次女|三女|长子|幺女|长男|次男)[·\s]+"
)

# 危险的通用共享姓氏/头衔，绝不自动加入单角色精确别名，防止串名
_SHARED_SURNAMES_BLACKLIST = {
    "格雷拉特",
    "伯雷亚斯",
    "诺托斯",
    "阿斯拉",
    "西隆",
    "拉托雷亚",
    "法利昂",
    "卡尔曼",
    "米格路迪亚",
    "泰德路迪亚",
    "亚德路迪亚",
    "格利摩尔",
    "剑王",
    "北帝",
    "魔王",
    "不死魔王",
}

# 真正由多位角色共享的称号（查询时显式返回多位，避免漏查或串名）
_MULTI_OWNER_TITLES = {
    "不死魔王": ["巴迪冈迪", "亚托菲"],
    "北帝": ["奥贝尔", "杜加"],
    "剑王": ["基列奴", "妮娜", "艾莉丝"],
}

# 角色说话/动作强信号模式（严禁包含单字身体/名词如 心/手/眼/脸，防止「保罗的心情」误判为在场！）
_VERB_FOLLOW_RE = (
    r"(?:说道|说着|笑着|叹道|叹了口气|问道|回答|喊道|叫道|点点头|点了点头|摇摇头|摇了摇头|"
    r"抬头|低头|转头|转身|走过来|走过去|走进|走出|站起身|坐下|靠过来|伸出手|拍了拍|推开|拉开|抱住|"
    r"递给|接过|拔出|挥舞|瞪大|皱眉|皱起|抿着|咬紧|握紧|按着|扶着|轻声|缓缓|连忙|赶紧|猛地|突然|"
    r"微笑|冷笑|苦笑|大笑|开口|插话|打断|嘟囔|低语|喝道|咆哮|厉喝|惊呼|眨了眨|微微|淡淡|平静地|"
    r"说|道|问|笑|叹|喊|答|看|望|盯|瞪|挥|举|刺|斩)"
)

# 回忆/书信/假设/传说提及的语境词（行内出现这些词紧挨角色名时，不计入在场动作）
_RECALL_CONTEXT_RE = re.compile(
    r"(?:想起|记得|寄给|写给|来信|信里|听说|据说|传说|如果|要是|叫上|通知函|像[^，。]{0,6}那样|理解[^，。]{0,12}的|那时的|当年|梦里|噩梦)"
)

_CACHE: Optional[Dict[str, Any]] = None
_CACHE_MTIME: float = -1.0
_CAST_MATCHERS_CACHE: Optional[List[Dict[str, Any]]] = None

_CAST_GENERIC_SKIP = {
    "老板", "社长", "大帝", "小姨", "救世主", "第二王女",
    "水神", "剑神", "北神", "水王", "剑王", "北帝", "死神", "冥王",
    "斯佩路德", "斯佩路德族",
}


def _load_aliases_raw() -> Dict[str, Any]:
    if os.path.exists(ALIASES_FILE):
        with open(ALIASES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _extract_short_name(display_title: str) -> str:
    """从 07 标题中提取主名（去掉括号英文/称号，再剥离常见称号前缀）"""
    head = re.split(r"[（(]", display_title, maxsplit=1)[0].strip()
    # 处理如 "甲龙王佩尔基乌斯·朵拉" / "不死魔王巴迪冈迪" / "魔界大帝奇希莉卡·奇希里斯" / "魔龙王拉普拉斯"
    for prefix in ("甲龙王", "不死魔王", "魔界大帝", "魔龙王"):
        if head.startswith(prefix) and len(head) > len(prefix) + 1:
            head = head[len(prefix):]
    # 处理 "茱莉叶特 / 茱莉" 或 "特莉丝 / 特蕾莎·拉托雷亚"
    if " / " in head:
        head = head.split(" / ")[0].strip()
    return head


def _primary_given_name(short_name: str) -> str:
    """提取人名核心主干（如 '鲁迪乌斯·格雷拉特' -> '鲁迪乌斯'）"""
    if "&" in short_name:
        return short_name.strip()
    # 特殊保留全名防歧义的角色
    if short_name in ("加尔·法利昂", "亚历山大·卡尔曼·卡隆"):
        return short_name
    return short_name.split("·")[0].strip()


def _parse_07_characters() -> List[Dict[str, Any]]:
    if not os.path.exists(MODULE_07_PATH):
        return []
    content = open(MODULE_07_PATH, "r", encoding="utf-8").read()
    pattern = re.compile(
        r"(### 【(\d+)\.\s*([^】\n]+)】\s*\n(.*?))(?=\n### 【\d+\.|\n### 【面向玩家|\n## |\Z)",
        re.DOTALL,
    )
    records = []
    for full_block, idx_str, header_title, body in pattern.findall(content):
        cid = int(idx_str)
        display_title = header_title.strip()
        short_full = _extract_short_name(display_title)
        primary = _primary_given_name(short_full)

        # 解析全部 ■ 板块
        sections: Dict[str, str] = {}
        sub_sections = re.findall(
            r"(■\s*[^：:\n]+[：:])\s*(.*?)(?=\n■|\n### |\n## |\Z)", body, re.DOTALL
        )
        for s_title, s_content in sub_sections:
            clean_st = s_title.strip().lstrip("■").strip().rstrip("：:")
            sections[clean_st] = s_content.strip()

        # 提取标准核心字段（兼容如塞妮丝 '高频词句（神子视界念话）'）
        high_freq = ""
        ooc_ban = ""
        sample_dialogue = ""
        for k, v in sections.items():
            if "高频词句" in k:
                high_freq = v
            elif "OOC" in k or "禁令" in k:
                ooc_ban = v
            elif "对白示范" in k:
                sample_dialogue = v

        # 收集基础精确别名
        aliases: Set[str] = {display_title, short_full, primary}
        # 标题斜杠分隔名（如 "茱莉叶特 / 茱莉", "特莉丝 / 特蕾莎·拉托雷亚"）
        head_no_paren = re.split(r"[（(]", display_title, maxsplit=1)[0].strip()
        aliases.add(head_no_paren)
        if "/" in head_no_paren:
            for part in head_no_paren.split("/"):
                p = part.strip()
                if p:
                    aliases.add(p)
                    aliases.add(p.split("·")[0].strip())
        # 多人组合条目（如 "罗因 & 洛卡希·米格路迪亚", "蒂莫西 & 米米尔 & 帕特里斯", "薇拉 & 雪拉"）
        if "&" in head_no_paren:
            for part in head_no_paren.split("&"):
                p = part.strip()
                if p:
                    aliases.add(p)
                    aliases.add(p.split("·")[0].strip())
        # 括号中的英文名和独特称号（过滤掉共享称号）
        paren_m = re.search(r"[（(]([^）)]+)[）)]", display_title)
        if paren_m:
            for part in paren_m.group(1).split("/"):
                p = part.strip()
                if p and p not in _SHARED_SURNAMES_BLACKLIST and len(p) >= 2:
                    aliases.add(p)

        records.append(
            {
                "id": cid,
                "canonical_name": primary,
                "short_full_name": short_full,
                "display_title": display_title,
                "is_group": "&" in head_no_paren,
                "aliases": sorted(
                    a for a in aliases if a and len(a) >= 2 and a not in _SHARED_SURNAMES_BLACKLIST
                ),
                "sections": sections,
                "identity": sections.get("身份底色", ""),
                "catchphrases": sections.get("口癖特征", ""),
                "tone": sections.get("语速声调", ""),
                "defense": sections.get("心理防御机制", ""),
                "high_freq_lines": high_freq,
                "sample_dialogue": sample_dialogue,
                "ooc_ban": ooc_ban,
                "family_bio": "",
                "sources": ["07_理不尽孙之手文学引擎与全员声音指纹.md"],
            }
        )
    return records


def _parse_06_profiles() -> List[Dict[str, Any]]:
    if not os.path.exists(MODULE_06_PATH):
        return []
    content = open(MODULE_06_PATH, "r", encoding="utf-8").read()
    pattern = re.compile(
        r"(\d+\.\s*【([^】]+)】[：:]\s*(.*?))(?=\n\d+\.\s*【|\n### |\n## |\Z)",
        re.DOTALL,
    )
    items = []
    for full_block, header_title, body in pattern.findall(content):
        clean_title = header_title.strip()
        stripped = _RELATION_PREFIX_RE.sub("", clean_title)
        head = re.split(r"[（(]", stripped, maxsplit=1)[0].strip()
        primary = head.split("·")[0].strip()

        sections: Dict[str, str] = {}
        sub_bullets = re.findall(
            r"-\s*(【[^】]+】)[：:]\s*([^\n]+(?:\n(?!-)[^\n]+)*)", body
        )
        if sub_bullets:
            for b_title, b_content in sub_bullets:
                sections[b_title.strip().strip("【】")] = b_content.strip()
        bio_text = body.strip().lstrip("- ").strip()

        items.append(
            {
                "raw_title": clean_title,
                "head": head,
                "primary": primary,
                "bio_text": bio_text,
                "sections": sections,
                "is_group": ("与" in head),
            }
        )
    return items


def build_characters_index(save: bool = True) -> Dict[str, Any]:
    """编译 07 + 06 + aliases.json 为零串名统一角色索引 data/characters.json"""
    aliases_cfg = _load_aliases_raw()
    char_aliases_map: Dict[str, str] = aliases_cfg.get("character_aliases", {})
    synonym_groups: List[List[str]] = aliases_cfg.get("synonym_groups", [])

    chars = _parse_07_characters()
    profiles_06 = _parse_06_profiles()

    # 建立主干名 -> 角色记录映射，用于精准合并 06 模块
    by_primary: Dict[str, Dict[str, Any]] = {}
    for rec in chars:
        by_primary[rec["canonical_name"].lower()] = rec
        by_primary[rec["short_full_name"].lower()] = rec
        # 同时索引主名第一段
        first_seg = rec["short_full_name"].split("·")[0].strip().lower()
        if first_seg not in by_primary:
            by_primary[first_seg] = rec

    # 合并 06 模块档案
    group_records: List[Dict[str, Any]] = []
    next_group_id = 101
    for p06 in profiles_06:
        if p06["is_group"]:
            # 双人组合档案（如 杜加与伊泽尔缇、阿尔斯与爱夏）独立为 group 条目，不污染单人检索
            g_aliases = {p06["raw_title"], p06["head"]}
            if "阿尔斯" in p06["head"] and "爱夏" in p06["head"]:
                g_aliases.update(["阿尔斯与爱夏", "爱夏与阿尔斯", "爱夏阿尔斯", "阿尔斯爱夏"])
            elif "杜加" in p06["head"]:
                g_aliases.update(["杜加与伊泽尔缇", "杜加与爱瑟尔", "杜加伊泽尔缇"])
            group_records.append(
                {
                    "id": next_group_id,
                    "canonical_name": p06["head"],
                    "short_full_name": p06["head"],
                    "display_title": p06["raw_title"],
                    "is_group": True,
                    "aliases": sorted(g_aliases),
                    "sections": p06["sections"] or {"身份与生平纪实": p06["bio_text"]},
                    "identity": p06["bio_text"][:200],
                    "catchphrases": "",
                    "tone": "",
                    "defense": "",
                    "high_freq_lines": "",
                    "sample_dialogue": "",
                    "ooc_ban": "",
                    "family_bio": p06["bio_text"],
                    "sources": ["06_格雷拉特家族谱系与外传蛇足.md"],
                }
            )
            next_group_id += 1
            continue

        # 精确归并单人 06 档案到对应 07 角色
        target = by_primary.get(p06["head"].lower()) or by_primary.get(p06["primary"].lower())
        if target:
            target["family_bio"] = p06["bio_text"]
            target["sections"]["家族谱系与生平正史（06模块）"] = p06["bio_text"]
            if "06_格雷拉特家族谱系与外传蛇足.md" not in target["sources"]:
                target["sources"].append("06_格雷拉特家族谱系与外传蛇足.md")
            # 把 06 里的洁净姓名变体加入别名（不含亲属前缀和父母括号）
            if p06["head"] and p06["head"] not in target["aliases"]:
                target["aliases"].append(p06["head"])
        else:
            # 若 06 有 07 未收录的独立人物，保留为扩展角色
            group_records.append(
                {
                    "id": next_group_id,
                    "canonical_name": p06["primary"],
                    "short_full_name": p06["head"],
                    "display_title": p06["raw_title"],
                    "is_group": False,
                    "aliases": sorted({p06["head"], p06["primary"]}),
                    "sections": p06["sections"] or {"身份与生平纪实": p06["bio_text"]},
                    "identity": p06["bio_text"][:200],
                    "catchphrases": "",
                    "tone": "",
                    "defense": "",
                    "high_freq_lines": "",
                    "sample_dialogue": "",
                    "ooc_ban": "",
                    "family_bio": p06["bio_text"],
                    "sources": ["06_格雷拉特家族谱系与外传蛇足.md"],
                }
            )
            next_group_id += 1

    all_records = chars + group_records

    # 把 aliases.json 的 character_aliases 和 synonym_groups 精准并入对应角色的 aliases
    # 先用已有 aliases 建立快速反查
    def _find_owner(target_name: str) -> Optional[Dict[str, Any]]:
        tl = target_name.strip().lower()
        for r in all_records:
            if tl == r["canonical_name"].lower() or tl == r["short_full_name"].lower():
                return r
        for r in all_records:
            if any(tl == a.lower() for a in r["aliases"]):
                return r
        return None

    for alias, target_name in char_aliases_map.items():
        owner = _find_owner(target_name)
        if owner and alias not in _SHARED_SURNAMES_BLACKLIST:
            if alias not in owner["aliases"]:
                owner["aliases"].append(alias)

    # 补充历史上 07 曾用过的旧译名 "艾莉娜丽洁·洁洁尔" 以便向下兼容
    elinalise = _find_owner("艾莉娜丽洁")
    if elinalise:
        for extra in ("艾莉娜丽洁·洁洁尔", "莉兹"):
            if extra not in elinalise["aliases"]:
                elinalise["aliases"].append(extra)

    # 补充同义词组里的角色译名变体
    for grp in synonym_groups:
        owners = []
        for term in grp:
            ow = _find_owner(term)
            if ow and ow not in owners:
                owners.append(ow)
        # 只有该同义词组唯一归属一个角色时才并入，杜绝跨角色污染
        if len(owners) == 1:
            ow = owners[0]
            for term in grp:
                if term not in _SHARED_SURNAMES_BLACKLIST and term not in ow["aliases"]:
                    ow["aliases"].append(term)

    # 构建精确别名索引（alias_lower -> char_id），检测冲突
    alias_index: Dict[str, int] = {}
    for rec in all_records:
        rec["aliases"] = sorted(set(rec["aliases"]), key=lambda x: (-len(x), x))
        for a in rec["aliases"]:
            al = a.lower()
            # 主角色(1..64)优先于组合条目(>100)
            if al not in alias_index or (rec["id"] <= 64 and alias_index[al] > 64):
                alias_index[al] = rec["id"]

    payload = {
        "_meta": {
            "description": "《无职转生：人生模拟器》64位主角色与外传组合档案统一结构化索引（由 scripts/core/characters.py 编译）",
            "version": "4.0",
            "main_count": len(chars),
            "group_count": len(group_records),
            "alias_count": len(alias_index),
        },
        "characters": all_records,
        "alias_index": alias_index,
    }

    if save:
        os.makedirs(os.path.dirname(CHARACTERS_FILE), exist_ok=True)
        with open(CHARACTERS_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

    global _CACHE, _CACHE_MTIME, _CAST_MATCHERS_CACHE
    _CACHE = payload
    _CACHE_MTIME = os.path.getmtime(CHARACTERS_FILE) if (save and os.path.exists(CHARACTERS_FILE)) else -1.0
    _CAST_MATCHERS_CACHE = None
    return payload


def load_characters_index(force_reload: bool = False) -> Dict[str, Any]:
    global _CACHE, _CACHE_MTIME, _CAST_MATCHERS_CACHE
    mtime = os.path.getmtime(CHARACTERS_FILE) if os.path.exists(CHARACTERS_FILE) else -1.0
    if _CACHE is not None and not force_reload and mtime == _CACHE_MTIME:
        return _CACHE
    if not os.path.exists(CHARACTERS_FILE):
        return build_characters_index(save=True)
    with open(CHARACTERS_FILE, "r", encoding="utf-8") as f:
        _CACHE = json.load(f)
    _CACHE_MTIME = mtime
    _CAST_MATCHERS_CACHE = None
    return _CACHE


def _get_compiled_cast_matchers() -> List[Dict[str, Any]]:
    """预编译并缓存 64 位主角色的出场识别正则，避免每次调用重复编译 ~192 条正则"""
    global _CAST_MATCHERS_CACHE
    if _CAST_MATCHERS_CACHE is not None:
        return _CAST_MATCHERS_CACHE

    data = load_characters_index()
    compiled: List[Dict[str, Any]] = []
    for rec in data["characters"]:
        if rec["id"] > 64:
            continue
        terms = [
            a
            for a in rec["aliases"]
            if len(a) >= 2
            and not re.search(r"[A-Za-z&/（）()]", a)
            and a not in _CAST_GENERIC_SKIP
        ]
        if not terms:
            continue
        pat_parts = []
        for t in sorted(set(terms), key=len, reverse=True):
            esc = re.escape(t)
            if t == "莉莉":
                esc = r"莉莉(?!娅|雅)"
            elif t == "帕克斯":
                esc = r"帕克斯(?!二世)"
            elif t == "摩尔":
                esc = r"(?<!格利)摩尔"
            pat_parts.append(esc)
        joined_pat = "|".join(pat_parts)
        compiled.append({
            "id": rec["id"],
            "canonical_name": rec["canonical_name"],
            "display_title": rec["display_title"],
            "term_re": re.compile(joined_pat),
            "action_re": re.compile(rf"(?:{joined_pat})(?:也|正|则|却|又|就|便|忽|悄)?{_VERB_FOLLOW_RE}"),
            "possessive_re": re.compile(rf"(?:{joined_pat})的"),
        })
    _CAST_MATCHERS_CACHE = compiled
    return compiled


def list_main_characters() -> List[Dict[str, Any]]:
    data = load_characters_index()
    return [c for c in data["characters"] if c["id"] <= 64]


def resolve_characters(query: str) -> List[Dict[str, Any]]:
    """
    精准解析单个或多个角色（零串名）：
    1. 优先整串查精确 alias_index；
    2. 再按逗号/顿号/空格/斜杠拆分（绝不按间隔号 `·` 拆！）逐一精确查；
    3. 仅在精确未命中时，对单段做严格前缀或全名匹配（跳过组合/父母注释括号）。
    """
    if not query or not query.strip():
        return []
    data = load_characters_index()
    alias_index: Dict[str, int] = data["alias_index"]
    by_id: Dict[int, Dict[str, Any]] = {c["id"]: c for c in data["characters"]}

    q_raw = query.strip()
    q_low = q_raw.lower()

    # 1. 整串精确命中（先查多角色共享称号，再查唯一精确别名）
    if q_low in _MULTI_OWNER_TITLES:
        res_multi = []
        for target_cn in _MULTI_OWNER_TITLES[q_low]:
            cid = alias_index.get(target_cn.lower())
            if cid and cid in by_id:
                res_multi.append(by_id[cid])
        if res_multi:
            return res_multi
    if q_low in alias_index:
        return [by_id[alias_index[q_low]]]

    # 2. 按明确多角色分隔符拆分（保留间隔号 · 和英文名空格）
    # 如果包含中文顿号/逗号/斜杠，直接按这些拆；否则按空白拆（但先检查是否为英文全名）
    if re.search(r"[,，、;/；]", q_raw):
        parts = [p.strip() for p in re.split(r"[,，、;/；\s]+", q_raw) if p.strip()]
    else:
        parts = [p.strip() for p in re.split(r"\s+", q_raw) if p.strip()]

    found_ids: List[int] = []
    unmatched_parts: List[str] = []

    for p in parts:
        pl = p.lower()
        if pl in alias_index:
            cid = alias_index[pl]
            if cid not in found_ids:
                found_ids.append(cid)
        else:
            unmatched_parts.append(p)

    # 3. 对未精确命中的词做受控回退：仅匹配 canonical_name / short_full_name 的明确前缀（且至少 2 字）
    for p in unmatched_parts:
        pl = p.lower()
        if len(pl) < 2:
            continue
        # 优先匹配完全以查询词开头的主角色（如 "希露菲叶" 匹配 "希露菲叶特"），不匹配中间子串
        matched_here = []
        for rec in data["characters"]:
            if rec["id"] > 64:
                continue
            head_cn = rec["short_full_name"].lower()
            canon_cn = rec["canonical_name"].lower()
            if head_cn.startswith(pl) or canon_cn.startswith(pl):
                matched_here.append(rec["id"])
        # 仅当不会大面积误命中时采用
        if matched_here:
            for cid in matched_here:
                if cid not in found_ids:
                    found_ids.append(cid)

    return [by_id[cid] for cid in found_ids]


def detect_active_cast(
    text: str, protagonist: str = "", top_n: int = 7
) -> Dict[str, List[Dict[str, Any]]]:
    """
    分析原著/章节文本，精准区分【真正在场开口/行动的角色】与【仅被提及的角色】。
    修复三大边界：
    1. 绝不把「保罗的心情 / 爱丽丝的剑」这类所有格名词误判为在场动作；
    2. 排除回忆/书信/假设提及语境（如「寄给保罗」「理解保罗的心情」「人神」）；
    3. 兼顾高频当面呼唤、紧邻对白与大群像章（默认 top_n=7），避免遗漏关键在场人物（如第8话希露菲、第103话卢克）。
    """
    if not text:
        return {"active": [], "mentioned_only": []}

    prot_ids: Set[int] = set()
    if protagonist:
        for r in resolve_characters(protagonist):
            prot_ids.add(r["id"])

    lines = text.splitlines()
    has_quote = [bool(re.search(r"[「」『』“”]", ln)) for ln in lines]
    outside_lines = [re.sub(r"「[^」]*」|『[^』]*』|“[^”]*”", "", ln) for ln in lines]
    scored: List[Dict[str, Any]] = []

    for m_rec in _get_compiled_cast_matchers():
        if m_rec["id"] in prot_ids:
            continue
        term_re = m_rec["term_re"]
        # 快速整文预判，跳过全文零提及角色
        if not term_re.search(text):
            continue
        action_re = m_rec["action_re"]
        possessive_re = m_rec["possessive_re"]

        raw_mentions = 0
        narration_mentions = 0
        dialogue_adjacent = 0
        action_hits = 0
        recall_penalties = 0

        for idx, ln in enumerate(lines):
            if not ln.strip():
                continue
            ms = term_re.findall(ln)
            if not ms:
                continue
            raw_mentions += len(ms)
            outside_quotes = outside_lines[idx]
            out_ms = term_re.findall(outside_quotes)
            if out_ms:
                is_recall_line = bool(_RECALL_CONTEXT_RE.search(outside_quotes))
                is_only_possessive = bool(possessive_re.search(outside_quotes)) and not action_re.search(outside_quotes)
                if is_recall_line:
                    recall_penalties += 1
                    continue
                narration_mentions += len(out_ms)
                if action_re.search(outside_quotes):
                    action_hits += 1
                if not is_only_possessive:
                    adj_q = (
                        has_quote[idx]
                        or (idx > 0 and has_quote[idx - 1])
                        or (idx + 1 < len(lines) and has_quote[idx + 1])
                    )
                    if adj_q:
                        dialogue_adjacent += len(out_ms)

        if raw_mentions == 0:
            continue

        # 人神（Hitogami）只有在白房间/梦境或高频直接对话出现时才视作在场，平时旁白提「人神」不算在场
        is_hitogami = m_rec["canonical_name"] == "人神"
        if is_hitogami:
            in_white_room = ("白色房间" in text or "白房间" in text or "梦中" in text) and (action_hits >= 2 or dialogue_adjacent >= 3)
            is_active = in_white_room
            presence_score = (action_hits * 5 + dialogue_adjacent * 3) if is_active else raw_mentions
        else:
            in_quote_mentions = raw_mentions - narration_mentions
            is_active = (
                (action_hits >= 1)
                or (dialogue_adjacent >= 2)
                or (narration_mentions >= 3)
                or (in_quote_mentions >= 5)
            )
            presence_score = (
                action_hits * 6
                + dialogue_adjacent * 3
                + narration_mentions * 2
                + in_quote_mentions
                - recall_penalties * 2
            )

        if raw_mentions >= 2 or action_hits >= 1:
            scored.append(
                {
                    "id": m_rec["id"],
                    "canonical_name": m_rec["canonical_name"],
                    "display_title": m_rec["display_title"],
                    "mentions": raw_mentions,
                    "dialogue_hits": dialogue_adjacent,
                    "action_hits": action_hits,
                    "score": presence_score,
                    "is_active": is_active,
                }
            )

    active = sorted(
        [s for s in scored if s["is_active"]], key=lambda x: (-x["score"], -x["mentions"])
    )[:top_n]
    mentioned_only = sorted(
        [s for s in scored if not s["is_active"]], key=lambda x: (-x["mentions"], -x["score"])
    )[:4]
    return {"active": active, "mentioned_only": mentioned_only}


def format_voice_brief(rec: Dict[str, Any], include_dialogue: bool = True) -> List[str]:
    """
    生成面向 AI 导演的高信噪比声音指纹简报：
    - 永不截断「严禁出现的OOC行为禁令」；
    - 必带「口癖特征」「语速声调」「高频词句」；
    - 可选附一条经典对白示范。
    """
    lines = [f"   ▶ {rec['display_title']}"]
    if rec.get("identity"):
        lines.append(f"     • 身份底色: {rec['identity'][:140]}")
    if rec.get("catchphrases"):
        lines.append(f"     • 口癖特征: {rec['catchphrases']}")
    if rec.get("tone"):
        lines.append(f"     • 语速声调: {rec['tone'][:160]}")
    if rec.get("high_freq_lines"):
        lines.append(f"     • 高频词句: {rec['high_freq_lines'][:220]}")
    if include_dialogue and rec.get("sample_dialogue"):
        # 取首段经典对白做语感锚定，避免整块过长
        first_demo = rec["sample_dialogue"].splitlines()[0].strip()
        if len(first_demo) > 220:
            first_demo = first_demo[:220] + "..."
        lines.append(f"     • 语感示范: {first_demo}")
    if rec.get("ooc_ban"):
        # 反 OOC 禁令绝对完整输出，永不截断！
        lines.append(f"     • 🔴 反OOC铁律: {rec['ooc_ban']}")
    return lines


if __name__ == "__main__":
    res = build_characters_index(save=True)
    print(
        f"✓ 编译完成: {CHARACTERS_FILE} | 主角色={res['_meta']['main_count']} | "
        f"组合档案={res['_meta']['group_count']} | 精确别名={res['_meta']['alias_count']}"
    )
