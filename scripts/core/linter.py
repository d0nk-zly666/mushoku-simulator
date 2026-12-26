# -*- coding: utf-8 -*-
"""
章节写后上下文感知自动体检引擎 2.0 (core/linter.py v7.0)
====================================================================
覆盖静态文风与动态存档上下文双重质检：
1. 首行标准章节头校验（# 第XXX话 · [标题]（甲龙历 xxx 年...））；
2. 未闭合引号精确定位首个异常行号；
3. 主角第一人称滑坡检测（自动扩展主角所有别名）；
4. 全库译名统一漂移预警（data/style_rules.json，mtime 感知缓存）；
5. 典型角色口癖漂移检测（扎诺巴/瑞杰路德/希露菲/奥尔斯帝德/爱丽儿等）；
6. 正史硬核禁错表静态扫描（10 条权威红线）；
7. 【v7 强化】存档时空双向对齐（同时捕捉纪年倒退与纪年跳跃、话号跳号）；
8. 【v7 强化】NPC 信息差双轨泄漏检测（多行对白归因 + 多点上报 + 旁白显式剧透检测）；
9. 【v7 新增】待结算失败检定遵循提醒、开篇复读上话结尾检测与整周目批量体检 `lint_run_chapters()`。
"""

import glob
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from .characters import resolve_characters
from .paths import STYLE_RULES_FILE, atomic_write_text, count_cn_chars, load_json_safe, resolve_runtime_path
from .storage import get_active_run_id, load_episodes, load_rolls

_STYLE_RULES_CACHE: Optional[Dict[str, Any]] = None
_STYLE_RULES_MTIME: float = -1.0

_SECRET_NOISE_RE = re.compile(
    r"(?:尚不知|不知道|还不清楚|并不知|并未|还未|也不知|才知|才会得知|真相|详细安排|详细|关于|其实|就是|即是|正是|正在|即将|已经|已经准备|对|与|和|的|了|在|为|是|有|将|会|于|中|里|上|下|以及|并且|而且|但是|仍然|仍存|存有|怀中|藏着|给|来|去|自|向|把|被)"
)
_SECRET_GENERIC_SKIP = {
    "鲁迪", "鲁迪乌斯", "菲兹", "希露菲", "希露菲叶特", "爱丽儿", "前辈", "师父", "大人",
    "筹备", "准备", "消息", "事情", "秘密", "关系", "身份", "地方", "家里", "大家",
}
_DIALOGUE_LINE_RE = re.compile(r"「([^」\n]+)」")
_KNOW_ASSERT_RE = re.compile(r"(?:已经知道|早已知道|早就知道|已经得知|早已察觉|其实早就知晓)")
_NEGATION_BEFORE_RE = re.compile(r"(?:尚不知|并不知|还不知|不知道|毫不知情|蒙在鼓里|并未察觉|还没发现|还未得知|仍不知)")
_OBJECT_PREFIX_RE = re.compile(r"(?:斩杀|刺杀|保护|护住|救下|救|朝|向|对|把|将|看着|望着|盯着|问|告诉|递给|推开|扶住|拥住)$")


def _alias_acts_as_subject(text: str, alias_re: re.Pattern) -> bool:
    """判断角色名在叙述文本中是否作为主语/发言者（排除「斩杀爱丽儿」「向鲁迪」等宾语语境）"""
    for m in alias_re.finditer(text):
        prefix = text[max(0, m.start() - 4) : m.start()]
        if _OBJECT_PREFIX_RE.search(prefix):
            continue
        return True
    return False


def _is_dialogue_attributed_to(body_lines: List[str], idx: int, alias_re: re.Pattern) -> bool:
    """精准判断第 idx 行的对白「……」是否归属于目标角色"""
    outside = _DIALOGUE_LINE_RE.sub("", body_lines[idx]).strip()
    if outside:
        return _alias_acts_as_subject(outside, alias_re)
    # 纯对白行：向前回溯最近 1~2 行非空叙述，仅当目标角色作为主语/发言者出现时归因
    for back in (1, 2):
        if idx - back < 0:
            break
        prev_raw = body_lines[idx - back].strip()
        if not prev_raw:
            continue
        prev_out = _DIALOGUE_LINE_RE.sub("", prev_raw).strip()
        if prev_out:
            return _alias_acts_as_subject(prev_out, alias_re)
    return False


def _load_style_rules(force_reload: bool = False) -> Dict[str, Any]:
    global _STYLE_RULES_CACHE, _STYLE_RULES_MTIME
    mtime = os.path.getmtime(STYLE_RULES_FILE) if os.path.exists(STYLE_RULES_FILE) else -1.0
    if _STYLE_RULES_CACHE is not None and not force_reload and mtime == _STYLE_RULES_MTIME:
        return _STYLE_RULES_CACHE
    _STYLE_RULES_CACHE = load_json_safe(STYLE_RULES_FILE, default={})
    _STYLE_RULES_MTIME = mtime
    return _STYLE_RULES_CACHE


def _find_first_unbalanced_quote_line(
    body_lines: List[str], open_ch: str, close_ch: str, start_line_no: int
) -> Optional[int]:
    depth = 0
    last_open_line = None
    for idx, ln in enumerate(body_lines, start=start_line_no):
        for ch in ln:
            if ch == open_ch:
                depth += 1
                last_open_line = idx
            elif ch == close_ch:
                depth -= 1
                if depth < 0:
                    return idx
    if depth != 0:
        return last_open_line
    return None


def _extract_secret_tokens(unaware_list: List[str], npc_name: str, protagonist: str = "") -> List[str]:
    """从 NPC 的 unaware_of 条目提取高信号秘密词"""
    tokens: List[str] = []
    skip = set(_SECRET_GENERIC_SKIP)
    skip.add(npc_name)
    for item in unaware_list:
        cleaned = _SECRET_NOISE_RE.sub(" ", item)
        for seg in re.findall(r"[\u4e00-\u9fff]{2,8}", cleaned):
            if 2 <= len(seg) <= 5 and seg not in skip:
                tokens.append(seg)
            elif len(seg) > 5:
                for key in ("女儿身", "结婚对象", "婚讯", "密信", "真实身份", "转生", "魔导铠", "人神", "使徒", "毒鼠", "暗杀", "怀有身孕", "怀孕", "披露宴"):
                    if key in seg and key not in tokens:
                        tokens.append(key)
        if protagonist and protagonist in item and protagonist not in tokens and len(protagonist) >= 2:
            if any(m in item for m in ("女儿身", "真身", "即是", "就是", "正是", "女性")):
                tokens.append(protagonist)
    return list(dict.fromkeys(tokens))[:8]


def _detect_knowledge_leaks(
    body_lines: List[str],
    body_start_no: int,
    state: Dict[str, Any],
) -> List[str]:
    """检测带 unaware_of 信息差的 NPC 是否在对白窗口（支持多行连续发言）或显式旁白中穿帮"""
    leaks: List[str] = []
    protagonist = str(state.get("protagonist", {}).get("name") or "")
    for npc in state.get("npcs") or []:
        unaware = npc.get("unaware_of") or []
        if not unaware:
            continue
        npc_name = str(npc.get("name") or "").strip()
        if not npc_name:
            continue
        secret_tokens = _extract_secret_tokens(unaware, npc_name=npc_name, protagonist=protagonist)
        if not secret_tokens:
            continue

        npc_names = {npc_name}
        for rec in resolve_characters(npc_name):
            for a in rec.get("aliases", []):
                if 2 <= len(a) <= 6 and not re.search(r"[A-Za-z/（）()]", a):
                    npc_names.add(a)
        npc_re = re.compile("|".join(re.escape(x) for x in sorted(npc_names, key=len, reverse=True)))
        sec_re = re.compile("|".join(re.escape(x) for x in sorted(secret_tokens, key=len, reverse=True)))

        npc_hits = 0
        for i, ln in enumerate(body_lines):
            if npc_hits >= 3:
                break
            dlgs = _DIALOGUE_LINE_RE.findall(ln)
            outside = _DIALOGUE_LINE_RE.sub("", ln)
            if dlgs:
                dlg_text = " ".join(dlgs)
                m_sec = sec_re.search(dlg_text)
                if m_sec:
                    attributed = _is_dialogue_attributed_to(body_lines, i, npc_re)
                    if attributed and not re.search(r"(?:难道|莫非|不会吧|怎么可能)", dlg_text):
                        leaks.append(
                            f"L{i + body_start_no}: {npc_name} 存在信息差（未知：{'；'.join(unaware)[:40]}），但对白窗口出现「{m_sec.group(0)}」，请核对是否穿帮"
                        )
                        npc_hits += 1
                        continue
            # 旁白显式剧透检查（如「扎诺巴早已知道菲兹是女儿身」，排除否定语境）
            if outside.strip() and npc_re.search(outside) and _KNOW_ASSERT_RE.search(outside) and not _NEGATION_BEFORE_RE.search(outside):
                m_narr = sec_re.search(outside)
                if m_narr:
                    leaks.append(
                        f"L{i + body_start_no}: 旁白疑似提前剧透 {npc_name} 已知「{m_narr.group(0)}」（若已破除信息差，提交时请附 --npc-know）"
                    )
                    npc_hits += 1
    return leaks


def _cn_bigrams(s: str) -> set:
    chars = re.findall(r"[\u4e00-\u9fff]", s or "")
    return {chars[i] + chars[i + 1] for i in range(len(chars) - 1)} if len(chars) >= 2 else set()


def _check_opening_duplication(body_lines: List[str], state: Dict[str, Any]) -> Optional[str]:
    """检查本章开篇是否误复制/重复演出了上一话的收尾桥段"""
    rid = state.get("meta", {}).get("run_id")
    if not rid:
        return None
    eps = load_episodes(rid)
    if not eps:
        return None
    tail = str(eps[-1].get("ending_excerpt") or "").strip()
    if len(tail) < 60:
        return None
    head_lines = [ln.strip() for ln in body_lines if ln.strip()][:5]
    head = "".join(head_lines)[:320]
    if len(head) < 60:
        return None
    bg_tail = _cn_bigrams(tail)
    bg_head = _cn_bigrams(head)
    if not bg_tail or not bg_head:
        return None
    overlap = len(bg_tail & bg_head) / max(1, min(len(bg_tail), len(bg_head)))
    if overlap >= 0.55:
        return f"开篇与上一话收尾文本高度重叠（相似度 {overlap:.0%}），请核对是否重复演出了已落盘桥段"
    return None


def _check_pending_roll_compliance(body: str, state: Dict[str, Any]) -> List[str]:
    """若本待写回合存在失败/大失败公开检定，核查正文是否体现了真实受挫代价"""
    rid = state.get("meta", {}).get("run_id")
    if not rid:
        return []
    next_turn = int(state.get("meta", {}).get("turn", 0)) + 1
    rolls = load_rolls(rid, limit=8)
    fail_rolls = [
        r
        for r in rolls
        if r.get("turn") is not None
        and int(r["turn"]) == next_turn
        and r.get("tier") in ("失败", "大失败")
    ]
    if not fail_rolls:
        return []
    cost_cues = re.compile(r"(?:鲜血|失血|剧痛|闷哼|倒飞|摔|脱力|反噬|擦伤|重创|失败|受挫|震麻|裂开|狼狈|失手|踉跄|咳血|喘息|压制)")
    if cost_cues.search(body):
        return []
    actions = "、".join(f"{r.get('action', '')}({r.get('tier', '')})" for r in fail_rolls[:2])
    return [f"本轮存在待结算的受挫检定 [{actions}]，但正文未检出明显受创/受阻代价描写，请核对是否违背公开骰果"]


def lint_chapter_file(
    fpath: str,
    min_words: int = 8000,
    max_words: int = 11500,
    protagonist: Optional[str] = None,
    require_header: bool = True,
    state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not os.path.exists(fpath):
        return {
            "file": os.path.abspath(fpath),
            "status": "ERROR",
            "errors": [f"文件不存在: {fpath}"],
            "warnings": [],
            "metrics": {},
        }

    rules = _load_style_rules()
    with open(fpath, "r", encoding="utf-8") as f:
        text = f.read()
    lines = text.splitlines()

    if not protagonist and state:
        protagonist = str(state.get("protagonist", {}).get("name") or "")

    has_h1 = bool(lines and lines[0].startswith("# "))
    header_line = lines[0].strip() if has_h1 else ""
    header_re = rules.get("chapter_header_regex", r"^#\s*第\d{3,}话\s*[·\-—:：]\s*.+")
    header_valid = bool(has_h1 and re.match(header_re, header_line))

    body_start_no = 2 if has_h1 else 1
    body_lines = lines[1:] if has_h1 else lines
    body = "\n".join(body_lines)

    cn_chars = count_cn_chars(body)
    total_chars = len(body)
    dialogues = re.findall(r"「[^」\n]+」", body)
    monologues = re.findall(r"『[^』\n]+』", body)

    open_l, close_l = body.count("「"), body.count("」")
    open_m, close_m = body.count("『"), body.count("』")
    unbal_l_line = _find_first_unbalanced_quote_line(body_lines, "「", "」", body_start_no) if open_l != close_l else None
    unbal_m_line = _find_first_unbalanced_quote_line(body_lines, "『", "』", body_start_no) if open_m != close_m else None

    bad_quotes: List[Tuple[int, str]] = []
    for idx, ln in enumerate(body_lines, start=body_start_no):
        if re.search(r'[\u201c\u201d"]', ln):
            bad_quotes.append((idx, ln.strip()[:60]))

    bad_headings: List[Tuple[int, str]] = []
    scene_tag_re = re.compile(
        r"^\s*(?:##+|【(?:第[一二三四五六七八九十0-9]+[幕场节]|场景[一二三四五六七八九十0-9]+|[起承转合])】|第[一二三四五六七八九十0-9]+[幕场]\s*[·：:])"
    )
    for idx, ln in enumerate(body_lines, start=body_start_no):
        if scene_tag_re.match(ln):
            bad_headings.append((idx, ln.strip()[:60]))

    third_person_hits: List[Tuple[int, str]] = []
    if protagonist:
        p_terms = {protagonist.strip()}
        for rec in resolve_characters(protagonist):
            for a in rec.get("aliases", []):
                if len(a) >= 2 and not re.search(r"[A-Za-z/（）()]", a):
                    p_terms.add(a)
        p_pat = "|".join(re.escape(x) for x in sorted(p_terms, key=len, reverse=True))
        tp_re = re.compile(
            rf"^(?!「|『).{{0,2}}(?:{p_pat})(?:轻轻|缓缓|连忙|赶紧|抬头|低头|咬|握|走|看|站|坐|想|心中|心里|感觉|觉得|叹了口气|深吸)"
        )
        for idx, ln in enumerate(body_lines, start=body_start_no):
            if tp_re.match(ln.strip()):
                third_person_hits.append((idx, ln.strip()[:60]))

    term_drifts: List[Dict[str, Any]] = []
    for rule in rules.get("preferred_terms", []):
        wrong = rule["wrong"]
        preferred = rule["preferred"]
        cnt = body.count(wrong)
        if cnt > 0:
            term_drifts.append({"wrong": wrong, "preferred": preferred, "count": cnt})

    voice_drifts: List[str] = []
    for vc in rules.get("voice_drift_checks", []):
        if vc.get("hint_only"):
            continue
        aliases = vc.get("aliases", [])
        if not aliases:
            continue
        alias_re = re.compile("|".join(re.escape(a) for a in sorted(aliases, key=len, reverse=True)))
        bad_pat = re.compile(vc["bad_pattern"])
        is_dlg_rule = bool(vc.get("dialogue_only"))
        for i, ln in enumerate(body_lines):
            if not bad_pat.search(ln):
                continue
            if is_dlg_rule:
                if _is_dialogue_attributed_to(body_lines, i, alias_re):
                    voice_drifts.append(f"L{i + body_start_no}: {vc['hint']}")
                    break
            else:
                win = "\n".join(body_lines[max(0, i - 2) : i + 3])
                if alias_re.search(win):
                    voice_drifts.append(f"L{i + body_start_no}: {vc['hint']}")
                    break

    canon_violations: List[str] = []
    for fc in rules.get("forbidden_canon_errors", []):
        if re.search(fc["pattern"], body):
            canon_violations.append(fc["message"])

    state_align_warns: List[str] = []
    knowledge_leaks: List[str] = []
    continuity_warns: List[str] = []
    if state:
        if header_line:
            tm = re.search(r"第(\d+)话", header_line)
            if tm:
                hdr_turn = int(tm.group(1))
                exp_turn = int(state.get("meta", {}).get("turn", 0)) + 1
                if hdr_turn > exp_turn:
                    state_align_warns.append(
                        f"首行话号跳号：标题为第 {hdr_turn:03d} 话，但存档当前第 {exp_turn - 1} 轮（预期第 {exp_turn:03d} 话）"
                    )
            ym = re.search(r"甲龙历\s*(\d{3,4})\s*年", header_line)
            if ym:
                hdr_year = int(ym.group(1))
                st_year = int(state.get("time_location", {}).get("year", hdr_year))
                if hdr_year < st_year:
                    state_align_warns.append(
                        f"首行纪年倒退：标题写甲龙历 {hdr_year} 年，早于存档当前 {st_year} 年（除非为回忆外传，请核对纪年）"
                    )
                elif hdr_year > st_year + 1:
                    state_align_warns.append(
                        f"首行纪年跳跃：标题写甲龙历 {hdr_year} 年，但存档当前为 {st_year} 年（提交时请附 --year {hdr_year} 或核对纪年）"
                    )
        knowledge_leaks = _detect_knowledge_leaks(body_lines, body_start_no, state)
        dup_warn = _check_opening_duplication(body_lines, state)
        if dup_warn:
            continuity_warns.append(dup_warn)
        continuity_warns.extend(_check_pending_roll_compliance(body, state))

    errors: List[str] = []
    warnings: List[str] = []

    if require_header and not has_h1:
        warnings.append("缺少首行标准章节标题（规范：# 第XXX话 · [章节标题]（甲龙历 xxx 年 x 月 · [地点]））")
    elif require_header and not header_valid:
        warnings.append(f"首行章节标题格式偏离规范：{header_line[:60]}")

    if cn_chars < min_words:
        errors.append(
            f"正文字数偏短：当前 {cn_chars} 汉字（低于下限 {min_words}，建议用 Append 补写）"
        )
    elif cn_chars > max_words:
        warnings.append(
            f"正文字数偏长：当前 {cn_chars} 汉字（高于上限 {max_words}，注意避免把多话原著塞进一轮）"
        )

    if len(dialogues) < 55:
        warnings.append(f"往返对白偏少：当前 {len(dialogues)} 句「……」（建议 ≥55 句）")
    if len(monologues) < 20:
        warnings.append(f"内心独白偏少：当前 {len(monologues)} 处『……』（建议 ≥20 处）")
    if open_l != close_l:
        loc = f"（首处疑似 L{unbal_l_line}）" if unbal_l_line else ""
        errors.append(f"单直角引号未闭合：「 共 {open_l} 个，」 共 {close_l} 个{loc}")
    if open_m != close_m:
        loc = f"（首处疑似 L{unbal_m_line}）" if unbal_m_line else ""
        errors.append(f"双直角引号未闭合：『 共 {open_m} 个，』 共 {close_m} 个{loc}")
    if bad_quotes:
        errors.append(f"检测到 {len(bad_quotes)} 行含禁用双引号（首处 L{bad_quotes[0][0]}）")
    if bad_headings:
        errors.append(
            f"检测到 {len(bad_headings)} 处正文分幕标题/小标题（首处 L{bad_headings[0][0]}: {bad_headings[0][1]}）"
        )
    if canon_violations:
        for cv in canon_violations:
            errors.append(f"触发正史禁错红线：{cv}")
    if third_person_hits:
        warnings.append(
            f"疑似第一人称滑坡为第三人称旁白 {len(third_person_hits)} 处（首处 L{third_person_hits[0][0]}）"
        )
    if term_drifts:
        summary = "、".join(
            f"{d['wrong']}→{d['preferred']}({d['count']}次)" for d in term_drifts[:6]
        )
        warnings.append(f"译名未按全库规范统一：{summary}")
    for vd in voice_drifts:
        warnings.append(f"角色口癖漂移预警：{vd}")
    for sa in state_align_warns:
        warnings.append(f"存档时空对齐提示：{sa}")
    for kl in knowledge_leaks:
        warnings.append(f"NPC 信息差泄漏预警：{kl}")
    for cw in continuity_warns:
        warnings.append(f"回合衔接与检定提醒：{cw}")

    status = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return {
        "file": os.path.abspath(fpath),
        "status": status,
        "metrics": {
            "has_header": has_h1,
            "header_valid": header_valid,
            "cn_chars": cn_chars,
            "total_chars": total_chars,
            "dialogues": len(dialogues),
            "monologues": len(monologues),
            "bad_quote_lines": len(bad_quotes),
            "bad_headings": len(bad_headings),
            "unclosed_quotes": (open_l != close_l) or (open_m != close_m),
            "third_person_suspects": len(third_person_hits),
            "term_drift_count": sum(d["count"] for d in term_drifts),
            "voice_drift_count": len(voice_drifts),
            "canon_violations": len(canon_violations),
            "state_alignment_warnings": len(state_align_warns),
            "knowledge_leak_suspects": len(knowledge_leaks),
            "continuity_warnings": len(continuity_warns),
        },
        "term_drifts": term_drifts,
        "knowledge_leaks": knowledge_leaks,
        "errors": errors,
        "warnings": warnings,
    }


def lint_run_chapters(
    run_id: Optional[str] = None,
    min_words: int = 8000,
    max_words: int = 11500,
) -> Dict[str, Any]:
    """批量体检指定（或活跃）周目下的全部章节正文，返回聚合质量指标"""
    from .state_store import load_run_state

    rid = run_id or get_active_run_id()
    if not rid:
        raise RuntimeError("当前无活跃周目")
    st = load_run_state(rid)
    if not st:
        raise FileNotFoundError(f"未找到周目 `{rid}`")

    ch_dir = resolve_runtime_path(st["meta"].get("chapter_dir", f"chapters/{rid}"))
    files = sorted(glob.glob(os.path.join(ch_dir, "第*话_*.md"))) if os.path.exists(ch_dir) else []
    prot = st["protagonist"]["name"]

    results = []
    counts = {"PASS": 0, "WARN": 0, "FAIL": 0}
    total_words = 0
    for fp in files:
        rep = lint_chapter_file(
            fpath=fp,
            min_words=min_words,
            max_words=max_words,
            protagonist=prot,
            require_header=True,
            state=None,  # 历史章节不与最新轮次存档强做未来年份对比
        )
        counts[rep["status"]] = counts.get(rep["status"], 0) + 1
        total_words += rep["metrics"].get("cn_chars", 0)
        results.append({
            "file": os.path.basename(fp),
            "status": rep["status"],
            "cn_chars": rep["metrics"].get("cn_chars", 0),
            "errors": rep["errors"],
            "warnings": rep["warnings"],
        })

    return {
        "run_id": rid,
        "protagonist": prot,
        "total_chapters": len(results),
        "total_words": total_words,
        "summary": counts,
        "chapters": results,
    }


def print_batch_lint_report(batch: Dict[str, Any]) -> None:
    s = batch["summary"]
    print("=" * 74)
    print(
        f"🧪 周目全量质检 [{batch['run_id']} · {batch['protagonist']}] | "
        f"共 {batch['total_chapters']} 话 ({batch['total_words']:,} 字) | "
        f"PASS {s.get('PASS', 0)} / WARN {s.get('WARN', 0)} / FAIL {s.get('FAIL', 0)}"
    )
    print("=" * 74)
    for ch in batch["chapters"]:
        icon = "✅" if ch["status"] == "PASS" else ("⚠️" if ch["status"] == "WARN" else "❌")
        detail = ""
        if ch["errors"]:
            detail = f" | ❌ {ch['errors'][0]}"
        elif ch["warnings"]:
            detail = f" | ⚠️ {ch['warnings'][0]}"
        print(f"  {icon} {ch['file']:<38} ({ch['cn_chars']:>6,}字){detail}")
    print("=" * 74)


def print_lint_report(report: Dict[str, Any], min_words: int = 8000, max_words: int = 11500) -> None:
    status = report["status"]
    m = report.get("metrics", {})
    icon = "✅" if status == "PASS" else ("⚠️" if status == "WARN" else "❌")
    print("=" * 70)
    print(f"{icon} 章节写后自动体检 [{status}] | {os.path.basename(report['file'])}")
    print("-" * 70)
    if m:
        print(
            f"  字数: {m['cn_chars']:,} 汉字 / {m['total_chars']:,} 总字符（标准区间 {min_words:,}~{max_words:,}）"
        )
        print(f"  密度: 对白「」 {m['dialogues']} 句 | 独白『』 {m['monologues']} 处")
        hdr_tag = "规范" if m.get("header_valid") else ("偏离" if m.get("has_header") else "缺失")
        q_tag = "异常" if m.get("unclosed_quotes") else "正常"
        print(
            f"  格式: 首行标题[{hdr_tag}] | 双引号 {m['bad_quote_lines']} 行 | 分幕标题 {m['bad_headings']} 处 | 引号闭合[{q_tag}]"
        )
        if m.get("term_drift_count", 0) or m.get("voice_drift_count", 0) or m.get("knowledge_leak_suspects", 0):
            print(
                f"  文风: 译名漂移 {m.get('term_drift_count', 0)} 处 | 口癖漂移 {m.get('voice_drift_count', 0)} 处 | 信息差预警 {m.get('knowledge_leak_suspects', 0)} 处"
            )
    if report.get("errors"):
        print("\n❌ 必须修复：")
        for e in report["errors"]:
            print(f"  - {e}")
    if report.get("warnings"):
        print("\n⚠️ 优化建议：")
        for w in report["warnings"]:
            print(f"  - {w}")
    print("=" * 70)


def autofix_chapter_file(
    fpath: str,
    add_header: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """一键无损自动修复机械格式（双引号 -> 「」）、全库规范译名与首行标准标题"""
    if not os.path.exists(fpath):
        raise FileNotFoundError(f"文件不存在: {fpath}")

    rules = _load_style_rules()
    with open(fpath, "r", encoding="utf-8") as f:
        original = f.read()

    updated = original
    actions: List[str] = []

    if add_header and not updated.lstrip().startswith("# "):
        hdr = add_header.strip()
        if not hdr.startswith("# "):
            hdr = "# " + hdr
        updated = hdr + "\n\n" + updated.lstrip("\r\n")
        actions.append(f"补齐首行章节标题: {hdr}")

    if "“" in updated or "”" in updated:
        cn_dq_count = updated.count("“") + updated.count("”")
        updated = updated.replace("“", "「").replace("”", "」")
        actions.append(f"转换中文双引号 “” -> 「」 ({cn_dq_count} 处)")

    en_dq_replaced = 0

    def _repl_en_dq(m: re.Match) -> str:
        nonlocal en_dq_replaced
        en_dq_replaced += 1
        return f"「{m.group(1)}」"

    updated = re.sub(r'"([^"\n]+)"', _repl_en_dq, updated)
    if en_dq_replaced:
        actions.append(f"转换英文双引号 \"\" -> 「」 ({en_dq_replaced} 对)")

    term_fixes: List[str] = []
    for rule in rules.get("preferred_terms", []):
        wrong, pref = rule["wrong"], rule["preferred"]
        cnt = updated.count(wrong)
        if cnt > 0:
            updated = updated.replace(wrong, pref)
            term_fixes.append(f"{wrong}→{pref}({cnt})")
    if term_fixes:
        actions.append("统一标准译名: " + "、".join(term_fixes))

    changed = updated != original
    if changed and not dry_run:
        atomic_write_text(fpath, updated)

    return {
        "file": os.path.abspath(fpath),
        "changed": changed,
        "dry_run": dry_run,
        "actions": actions,
    }
