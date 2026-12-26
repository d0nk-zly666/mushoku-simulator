# -*- coding: utf-8 -*-
"""
引擎 CLI 子命令处理器集合 (core/cli_handlers.py v7.0)
====================================================================
从 turn_helper.py 解耦而出的命令执行层，令 turn_helper.py 仅保留参数解析与路由表。
覆盖全部核心与 v7.0 新增指令：
- prepare / section / lint (--all) / build-index
- status / runs / start (--preset / --list-presets) / save / load
- roll (--apply-mana) / recall / commit (自动记录 delta + 增量同步 memory.db)
- fork / rollback / set / threads / diff / stats
- doctor / export / migrate / timeskip / build-reader / build-db
"""

import argparse
import copy
import json
import os
import re
import sys
from typing import Any, Dict, Optional

from . import analytics as ana_core
from . import characters as ch_core
from . import dice as dice_core
from . import director as dir_core
from . import doctor as doc_core
from . import knowledge_ops as kb_ops
from . import linter as lint_core
from . import paths as core_paths
from . import presets as presets_core
from . import reader_gen as reader_core
from . import recall as recall_core
from . import run_index as run_idx_core
from . import state_store as ss_core
from . import timeline_builder as tl_builder
from . import world_clock as wc_core
from . import world_db as db_core


def _sync_reader_quietly(skip: bool = False) -> Optional[Dict[str, Any]]:
    if skip:
        return None
    try:
        return reader_core.build_reader_app()
    except Exception:
        return None


def _sync_run_index_quietly(run_id: str) -> None:
    try:
        run_idx_core.sync_run_memory_db(run_id)
    except Exception:
        pass


def extract_state_patch(args: argparse.Namespace, include_mode: bool = False) -> Dict[str, Any]:
    patch: Dict[str, Any] = {
        "year": args.year,
        "month": args.month,
        "season": args.season,
        "region": args.region,
        "location": args.location,
        "danger": args.danger,
        "health": args.health,
        "mental": args.mental,
        "mana": args.mana,
        "currency": args.currency,
        "sword": args.sword,
        "magic": args.magic,
        "touki": args.touki,
        "eyes": args.eyes,
        "add_items": args.add_item,
        "remove_items": args.remove_item,
        "add_goals": args.goal_add,
        "done_goals": args.goal_done,
        "thread_adds": args.thread_add,
        "thread_resolves": args.thread_resolve,
        "add_injuries": args.injury_add,
        "heal_injuries": args.injury_heal,
        "canon_id": args.canon_id,
        "coverage": args.coverage,
        "node_desc": args.node_desc,
        "butterflies": args.butterfly,
        "npc_updates": args.npc_update,
        "npc_knows": args.npc_know,
        "npc_unawares": args.npc_unaware,
        "npc_removes": args.npc_remove,
        "event": args.event,
    }
    if include_mode:
        patch["game_mode"] = args.mode
        patch["output_mode"] = args.output_mode
    return patch


def cmd_prepare(args: argparse.Namespace) -> int:
    budget = "compact" if args.compact else args.budget
    payload = dir_core.build_director_brief(
        save_path=args.save,
        free_mode=bool(args.free),
        chapter_id=args.chapter_id,
        year=args.year,
        chars=args.chars,
        topic=args.topic,
        budget=budget,
    )
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print(dir_core.render_director_brief(payload, topic=args.topic, chapter_id_override=args.chapter_id))
    return 0


def cmd_section(args: argparse.Namespace) -> int:
    matches = kb_ops.slice_knowledge_section(args.module, args.heading)
    if args.json:
        print(json.dumps({"module": args.module, "query": args.heading, "count": len(matches), "sections": matches}, ensure_ascii=False, indent=2))
        return 0 if matches else 1
    if not matches:
        print(f"未在模块 [{args.module}] 中找到标题包含「{args.heading}」的章节。")
        return 1
    for sec in matches[:3]:
        print("=" * 72)
        print(f"❖ [{sec['file']}] {sec['heading']} (L{sec['start_line']}~L{sec['end_line']})")
        print("=" * 72)
        print(sec["content"])
        print()
    return 0


def cmd_lint(args: argparse.Namespace) -> int:
    if getattr(args, "all", False):
        try:
            batch = lint_core.lint_run_chapters(
                run_id=getattr(args, "run_id", None),
                min_words=args.min_words,
                max_words=args.max_words,
            )
        except Exception as e:
            print(f"[ERROR] {e}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(batch, ensure_ascii=False, indent=2))
            return 1 if batch["summary"].get("FAIL", 0) else 0
        lint_core.print_batch_lint_report(batch)
        return 1 if batch["summary"].get("FAIL", 0) else 0

    fpath = args.file
    if not fpath:
        print("[ERROR] 请提供章节文件路径，或使用 `--all` 批量体检整周目章节", file=sys.stderr)
        return 2
    if not os.path.exists(fpath):
        print(f"[ERROR] 文件不存在: {fpath}", file=sys.stderr)
        return 2

    fix_res = None
    if args.fix:
        fix_res = lint_core.autofix_chapter_file(
            fpath=fpath,
            add_header=args.add_header,
            dry_run=args.dry_run,
        )

    active_st = None if args.no_state else ss_core.load_active_state()
    report = lint_core.lint_chapter_file(
        fpath=fpath,
        min_words=args.min_words,
        max_words=args.max_words,
        protagonist=args.protagonist,
        require_header=not args.no_header_check,
        state=active_st,
    )

    if args.json:
        out = {"lint": report, "autofix": fix_res} if fix_res is not None else report
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 1 if report["errors"] else 0

    if fix_res is not None:
        tag = "预览模式(未写盘)" if fix_res["dry_run"] else ("已自动修复" if fix_res["changed"] else "无需修复")
        print(f"🔧 自动格式化 [{tag}]:")
        for a in fix_res["actions"] or ["格式与译名已洁净，无变更。"]:
            print(f"   • {a}")
    lint_core.print_lint_report(report, min_words=args.min_words, max_words=args.max_words)
    return 1 if report["errors"] else 0


def cmd_build_index(args: argparse.Namespace) -> int:
    res = kb_ops.build_knowledge_index(out_path=args.output)
    print(f"✓ 已自动生成最新目录索引: {res['output']} ({res['lines']} 行)")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    st = ss_core.load_run_state(args.run_id) if args.run_id else ss_core.load_active_state()
    if not st:
        print("⚠️ 当前无活跃存档，请先运行 `turn_helper.py start` 或 `migrate`。", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(st, ensure_ascii=False, indent=2))
        return 0
    print(ss_core.render_status_card(st))
    eps = ss_core.load_episodes(st["meta"]["run_id"])
    tot_w = sum(e.get("word_count", 0) for e in eps)
    open_th = sum(1 for t in st.get("threads", []) if t.get("status") == "open")
    th_note = f" | 未解伏笔: {open_th}" if open_th else ""
    print(
        f"\n📚 周目 `{st['meta']['run_id']}` | 第 {st['meta']['turn']} 轮 | "
        f"已归档 {len(eps)} 话（累计 {tot_w:,} 汉字） | 模式: {st['meta']['game_mode']} / {st['meta']['output_mode']}{th_note}"
    )
    return 0


def cmd_runs(args: argparse.Namespace) -> int:
    data = ss_core.list_runs_and_slots()
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print("=" * 72)
    print(f"🗂️ 周目与存档槽位总览（当前活跃: {data['active_run_id'] or '无'}）")
    print("=" * 72)
    if data["runs"]:
        print("\n▶ 活跃/历史周目 (saves/runs/):")
        for r in data["runs"]:
            mark = "★" if r["active"] else " "
            fork_tag = f" [←{r['parent_run_id']}#t{r['forked_from_turn']}]" if r.get("parent_run_id") else ""
            print(
                f"  {mark} {r['run_id']:<24} | {r['protagonist']:<8} | 甲龙历{r['year']}年({r['age']}岁) | "
                f"第{r['turn']:02d}轮 | {r['episodes_logged']}话/{r['total_words']:,}字 | {r['game_mode']}{fork_tag}"
            )
    if data["slots"]:
        print("\n▶ 命名快照槽位 (saves/slots/):")
        for s in data["slots"]:
            fmt = "JSON+MD" if (s["has_json"] and s["has_md"]) else ("JSON" if s["has_json"] else "MD")
            print(f"  - {s['name']:<30} [{fmt}]")
    print("=" * 72)
    return 0


def cmd_start(args: argparse.Namespace) -> int:
    if getattr(args, "list_presets", False):
        plist = presets_core.list_protagonist_presets()
        if args.json:
            print(json.dumps({"count": len(plist), "presets": plist}, ensure_ascii=False, indent=2))
            return 0
        print("=" * 74)
        print(f"🎭 原著主角声明式开局预设清单（共 {len(plist)} 位，直接传 `--preset <角色名>`）")
        print("=" * 74)
        for p in plist:
            print(
                f"  • {p['canonical_name']:<6} | 生于 {p['birth_year']:>4}年{p['birth_month']}月 | "
                f"默认开局: 甲龙历 {p['default_start_year']} 年 (ch:{p['canon_chapter_id']:03d}) | {p['location']}"
            )
        print("=" * 74)
        return 0

    inv = [x.strip() for x in re.split(r"[,，、]+", args.inventory) if x.strip()] if args.inventory else None
    goals = [x.strip() for x in re.split(r"[;；]+", args.goals) if x.strip()] if args.goals else None

    if getattr(args, "preset", None):
        overrides = {
            "birth_year": args.birth_year,
            "birth_month": args.birth_month,
            "season": args.season,
            "region": args.region,
            "location": args.location,
            "race_origin": args.race,
            "identity": args.identity,
            "flaw": args.flaw,
            "canon_chapter_id": args.canon_chapter_id,
            "danger_level": args.danger,
            "sword_styles": args.sword,
            "magic_tiers": args.magic,
            "touki": args.touki,
            "special_eyes": args.eyes,
            "inventory": inv,
            "goals": goals,
        }
        try:
            st, archived = ss_core.create_new_run_from_preset(
                preset_name=args.preset,
                run_id=args.run_id,
                start_year=args.year,
                start_month=args.month,
                game_mode=args.mode,
                output_mode=args.output_mode,
                overrides=overrides,
            )
        except Exception as e:
            print(f"[ERROR] {e}", file=sys.stderr)
            return 1
    else:
        missing = [k for k, v in (("--run-id", args.run_id), ("--protagonist", args.protagonist), ("--birth-year", args.birth_year), ("--year", args.year)) if v is None]
        if missing:
            print(f"[ERROR] 非预设开局缺少必需参数: {', '.join(missing)}（或改用 `--preset <角色名>`）", file=sys.stderr)
            return 2
        st, archived = ss_core.create_new_run(
            run_id=args.run_id,
            protagonist=args.protagonist,
            birth_year=args.birth_year,
            birth_month=args.birth_month,
            start_year=args.year,
            start_month=args.month if args.month is not None else 1,
            season=args.season,
            region=args.region or "中央大陆",
            location=args.location or "布耶纳村",
            race_origin=args.race or "人族",
            identity=args.identity or args.protagonist,
            flaw=args.flaw or "待定",
            game_mode=args.mode,
            output_mode=args.output_mode,
            canon_chapter_id=args.canon_chapter_id if args.canon_chapter_id is not None else 0,
            danger_level=args.danger or "白级(极度安全)",
            sword_styles=args.sword or "未习得",
            magic_tiers=args.magic or "未习得",
            touki=args.touki or "未觉醒",
            special_eyes=args.eyes or "无",
            inventory=inv or [],
            goals=goals,
        )

    _sync_reader_quietly(skip=args.no_reader)
    if args.json:
        print(json.dumps({"state": st, "archived_previous": archived}, ensure_ascii=False, indent=2))
        return 0
    if archived:
        print(f"📦 已自动归档旧周目快照 -> {archived}")
    print(f"✨ 新周目已创建: `{st['meta']['run_id']}` (目录: {st['meta']['chapter_dir']})\n")
    print(ss_core.render_status_card(st))
    return 0


def cmd_save(args: argparse.Namespace) -> int:
    st = ss_core.load_active_state()
    if not st:
        print("[ERROR] 当前无活跃存档", file=sys.stderr)
        return 1
    ss_core.save_run_state(st, render_current=True, set_active=True)
    md_p, js_p = ss_core.save_snapshot(name=args.name, state=st)
    if args.json:
        print(json.dumps({"md": md_p, "json": js_p, "run_id": st["meta"]["run_id"]}, ensure_ascii=False, indent=2))
        return 0
    print(f"💾 已同步当前存档并生成快照：\n  - {md_p}\n  - {js_p}")
    return 0


def cmd_load(args: argparse.Namespace) -> int:
    if not args.target:
        return cmd_status(argparse.Namespace(run_id=None, json=args.json))
    try:
        st, archived = ss_core.load_run_or_slot(args.target)
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        return 1
    _sync_reader_quietly(skip=args.no_reader)
    if args.json:
        print(json.dumps({"state": st, "archived_previous": archived}, ensure_ascii=False, indent=2))
        return 0
    if archived:
        print(f"📦 已自动备份切换前的活跃周目 -> {archived}")
    print(f"📂 已切换至周目 `{st['meta']['run_id']}`（第 {st['meta']['turn']} 轮）\n")
    print(ss_core.render_status_card(st))
    return 0


def cmd_roll(args: argparse.Namespace) -> int:
    adv = "advantage" if args.advantage else ("disadvantage" if args.disadvantage else "normal")
    res = dice_core.perform_roll(
        action=args.action,
        dc=args.dc,
        style=args.style,
        enemy_style=args.enemy_style,
        terrain=args.terrain,
        fatigue=args.fatigue,
        bonus=args.bonus,
        advantage=adv,
        seed=args.seed,
        use_state=not args.no_state,
        log_to_run=not args.no_log,
        apply_mana_cost=bool(getattr(args, "apply_mana", False)),
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    dice_core.print_roll_report(res)
    return 0


def cmd_recall(args: argparse.Namespace) -> int:
    res = recall_core.recall_in_run(
        keyword=args.keyword,
        run_id=args.run_id,
        limit=args.limit,
        context_lines=args.context,
        from_turn=args.from_turn,
        to_turn=args.to_turn,
        dialogue_only=args.dialogue,
        include_state=not args.no_state,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    recall_core.print_recall_report(res)
    return 0


def cmd_commit(args: argparse.Namespace) -> int:
    """回合写后一站式原子结算（可选 --autofix -> 上下文体检 -> 回滚点 -> 补丁与差分 -> 账本 -> 增量FTS5 -> 阅读馆 -> 状态卡）"""
    st = ss_core.load_active_state()
    if not st:
        print("[ERROR] 未找到活跃周目存档", file=sys.stderr)
        return 1

    fpath = args.file
    if not os.path.exists(fpath):
        print(f"[ERROR] 章节文件不存在: {fpath}", file=sys.stderr)
        return 2

    autofix_res = None
    if args.autofix:
        autofix_res = lint_core.autofix_chapter_file(fpath=fpath, dry_run=False)

    report = lint_core.lint_chapter_file(
        fpath=fpath,
        min_words=args.min_words,
        max_words=args.max_words,
        protagonist=st["protagonist"]["name"],
        require_header=not args.no_header_check,
        state=st,
    )
    if report["errors"] and not args.force:
        if args.json:
            print(json.dumps({"committed": False, "autofix": autofix_res, "lint": report}, ensure_ascii=False, indent=2))
        else:
            lint_core.print_lint_report(report, min_words=args.min_words, max_words=args.max_words)
            print("❌ 体检未通过，已拦截回合提交。请修复上述错误后重跑 commit（或加 --autofix / --force）。")
        return 1

    before_snapshot = copy.deepcopy(st)
    ss_core.record_history_snapshot(st, label=f"before_commit_t{int(st['meta']['turn']) + 1}")

    new_turn = args.turn if args.turn is not None else int(st["meta"]["turn"]) + 1
    rel_ch = core_paths.to_runtime_relpath(fpath)
    st["meta"]["turn"] = new_turn
    st["meta"]["last_chapter"] = rel_ch

    patch_res = ss_core.apply_state_patch_detailed(st, extract_state_patch(args, include_mode=False))

    if args.summary:
        st["recent_summary"] = args.summary.strip()

    turn_delta = ss_core.compute_state_delta(before_snapshot, st)
    canon_ids = [st["canon"]["chapter_id"]] if st["canon"].get("chapter_id") else []
    ep = ss_core.extract_episode_meta_from_file(
        chapter_path=fpath,
        turn=new_turn,
        protagonist=st["protagonist"]["name"],
        year=st["time_location"]["year"],
        month=st["time_location"].get("month"),
        location=st["time_location"].get("location", ""),
        canon_ids=canon_ids,
        summary=args.summary or "",
        cliffhanger=args.cliffhanger or "",
        delta=turn_delta,
    )
    ss_core.append_episode(st["meta"]["run_id"], ep)
    ss_core.save_run_state(st, render_current=True, set_active=True)
    _sync_run_index_quietly(st["meta"]["run_id"])

    snap_md = None
    if args.snapshot or (new_turn % 5 == 0):
        snap_md, _ = ss_core.save_snapshot(state=st)

    reader_info = _sync_reader_quietly(skip=args.no_reader)
    card = ss_core.render_status_card(st)

    if args.json:
        print(json.dumps({
            "committed": True,
            "turn": new_turn,
            "autofix": autofix_res,
            "lint": report,
            "patch_warnings": patch_res["warnings"],
            "delta": turn_delta,
            "episode": ep,
            "snapshot": snap_md,
            "reader": reader_info,
            "status_card": card,
        }, ensure_ascii=False, indent=2))
        return 0

    if autofix_res and autofix_res["changed"]:
        print("🔧 提交前已自动修复: " + "；".join(autofix_res["actions"]))
    lint_core.print_lint_report(report, min_words=args.min_words, max_words=args.max_words)
    for pw in patch_res["warnings"]:
        print(f"⚠️ 参数提示: {pw}")
    print(f"✅ 第 {new_turn} 轮已原子落盘 -> `saves/runs/{st['meta']['run_id']}/state.json` & `saves/current.md`")
    if reader_info:
        print(f"📖 阅读馆已同步刷新 -> `{reader_info['output']}` ({reader_info['total_chapters']} 话)")
    if snap_md:
        print(f"💾 已自动生成里程碑快照 -> {snap_md}")
    print("\n--- 可直接复用的标准状态锚点卡 2.0 ---")
    print(card)
    return 0


def cmd_fork(args: argparse.Namespace) -> int:
    try:
        res = ss_core.fork_run(
            new_run_id=args.new_run_id,
            from_turn=args.from_turn,
            new_mode=args.mode,
            butterfly=args.butterfly or "",
            switch=not args.no_switch,
        )
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        return 1
    _sync_run_index_quietly(res["new_run_id"])
    _sync_reader_quietly(skip=args.no_reader)
    if args.json:
        print(json.dumps({k: v for k, v in res.items() if k != "state"}, ensure_ascii=False, indent=2))
        return 0
    print("=" * 70)
    print(f"🌿 平行世界线分叉成功: `{res['parent_run_id']}` (第{res['fork_turn']}轮) ==> `{res['new_run_id']}` [{res['game_mode']}]")
    print(
        f"   状态来源: {res['state_source']} | 复制章节: {res['copied_chapters']} 话 | "
        f"复制检定: {res['copied_rolls']} 条 | 切为活跃: {'是' if res['switched'] else '否'}"
    )
    print("=" * 70)
    if res["switched"]:
        print(ss_core.render_status_card(res["state"]))
    return 0


def cmd_rollback(args: argparse.Namespace) -> int:
    try:
        res = ss_core.rollback_run(to_turn=args.to_turn)
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        return 1
    _sync_run_index_quietly(res["run_id"])
    _sync_reader_quietly(skip=args.no_reader)
    if args.json:
        print(json.dumps({k: v for k, v in res.items() if k != "state"}, ensure_ascii=False, indent=2))
        return 0
    print("=" * 70)
    print(f"⏪ 已悔棋回滚周目 `{res['run_id']}`: 第 {res['from_turn']} 轮 -> 第 {res['to_turn']} 轮")
    print(f"   恢复自快照: {res['restored_from']}")
    if res["reverted_files"]:
        print("   被撤回章节已安全保留（未删除）:")
        for rf in res["reverted_files"]:
            print(f"     - {rf}")
    print("=" * 70)
    print(ss_core.render_status_card(res["state"]))
    return 0


def cmd_set(args: argparse.Namespace) -> int:
    st = ss_core.load_active_state()
    if not st:
        print("[ERROR] 未找到活跃周目存档", file=sys.stderr)
        return 1
    ss_core.record_history_snapshot(st, label="before_set")
    patch_res = ss_core.apply_state_patch_detailed(st, extract_state_patch(args, include_mode=True))
    ss_core.save_run_state(st, render_current=True, set_active=True)
    _sync_reader_quietly(skip=args.no_reader)
    if args.json:
        print(json.dumps({"changes": patch_res["changes"], "warnings": patch_res["warnings"], "state": st}, ensure_ascii=False, indent=2))
        return 0
    for pw in patch_res["warnings"]:
        print(f"⚠️ 参数提示: {pw}")
    print(f"⚙️ 状态机已原子更新 ({len(patch_res['changes'])} 项): " + ("、".join(patch_res["changes"]) if patch_res["changes"] else "无变化"))
    print(ss_core.render_status_card(st))
    return 0


def cmd_threads(args: argparse.Namespace) -> int:
    st = ss_core.load_active_state()
    if not st:
        print("[ERROR] 未找到活跃周目存档", file=sys.stderr)
        return 1
    action = args.action or "list"
    if action == "add":
        if not args.target:
            print("[ERROR] 请提供伏笔标题", file=sys.stderr)
            return 1
        ss_core.record_history_snapshot(st, label="before_thread_add")
        spec = {"title": args.target, "due_year": args.due_year, "related_npcs": args.npcs or "", "note": args.note or ""}
        res = ss_core.apply_state_patch_detailed(st, {"thread_adds": [spec]})
        ss_core.save_run_state(st, render_current=True, set_active=True)
        _sync_reader_quietly(skip=args.no_reader)
        if args.json:
            print(json.dumps({"changes": res["changes"], "threads": st["threads"]}, ensure_ascii=False, indent=2))
            return 0
        print(f"🧷 已登记伏笔: {'、'.join(res['changes']) or '已存在同名未解伏笔'}")
        return 0

    if action == "resolve":
        if not args.target:
            print("[ERROR] 请提供要回收的伏笔编号（如 TH-001）或标题关键词", file=sys.stderr)
            return 1
        ss_core.record_history_snapshot(st, label="before_thread_resolve")
        res = ss_core.apply_state_patch_detailed(st, {"thread_resolves": [args.target]})
        ss_core.save_run_state(st, render_current=True, set_active=True)
        _sync_reader_quietly(skip=args.no_reader)
        if args.json:
            print(json.dumps({"changes": res["changes"], "warnings": res["warnings"], "threads": st["threads"]}, ensure_ascii=False, indent=2))
            return 0
        print(f"✅ 已回收伏笔: {'、'.join(res['changes'])}" if res["changes"] else f"⚠️ 未找到匹配的未解伏笔: {args.target}")
        return 0

    threads = st.get("threads", [])
    shown = threads if args.all else [t for t in threads if t.get("status") == "open"]
    if args.json:
        print(json.dumps({"run_id": st["meta"]["run_id"], "count": len(shown), "threads": shown}, ensure_ascii=False, indent=2))
        return 0
    print("=" * 72)
    print(f"🧷 周目伏笔与承诺账本 [{st['meta']['run_id']}] ({len(shown)} 条{'·全部' if args.all else '·未解'})")
    print("=" * 72)
    if not shown:
        print("  （暂无记录。可用 `turn_helper.py threads add \"标题\" --due-year 425` 登记伏笔）")
    for th in shown:
        st_icon = "🟢" if th["status"] == "resolved" else "🟠"
        due = f" | 预计甲龙历 {th['due_year']} 年" if th.get("due_year") else ""
        npcs = f" | 关联: {','.join(th['related_npcs'])}" if th.get("related_npcs") else ""
        print(f"  {st_icon} [{th['id']}] {th['title']} (埋设第{th.get('planted_turn', 0)}轮{due}{npcs})")
        if th.get("note"):
            print(f"       备注: {th['note']}")
    print("=" * 72)
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    try:
        data = ana_core.build_run_diff(run_id=args.run_id, last_n=args.last)
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    ana_core.print_run_diff(data)
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    try:
        data = ana_core.build_run_stats(run_id=args.run_id)
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    ana_core.print_run_stats(data)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    rep = doc_core.run_doctor(fix=args.fix, run_id=args.run_id, check_global=not args.local_only)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 1 if rep["status"] == "ERROR" else 0
    doc_core.print_doctor_report(rep)
    return 1 if rep["status"] == "ERROR" else 0


def cmd_export(args: argparse.Namespace) -> int:
    try:
        res = kb_ops.export_run_book(run_id=args.run_id, fmt=args.format, out_path=args.output)
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    print(f"📚 已导出整本电子书 -> {res['output']} ({res['chapters']} 话 / {res['total_words']:,} 汉字 / {res['size_kb']} KB)")
    return 0


def cmd_migrate(args: argparse.Namespace) -> int:
    res = ss_core.migrate_workspace_saves()
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    print(f"✓ 已完成存档与周目账本迁移: {', '.join(res['migrated'])}")
    return 0


def cmd_timeskip(args: argparse.Namespace) -> int:
    try:
        res = wc_core.plan_timeskip(
            to_year=args.to_year,
            to_month=args.to_month,
            season=args.season,
            location=args.location,
            apply=args.apply,
            note=args.note or "",
        )
    except Exception as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        return 1
    if args.apply:
        _sync_reader_quietly(skip=args.no_reader)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    wc_core.print_timeskip_report(res)
    return 0


def cmd_build_reader(args: argparse.Namespace) -> int:
    info = reader_core.build_reader_app(out_path=args.output or "")
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    print(
        f"📖 本地沉浸式轻小说阅读馆 v{info['version']} 已生成 -> {info['output']} "
        f"（收录 {info['runs_embedded']} 个周目 / {info['total_chapters']} 话，体积 {info['size_kb']} KB）"
    )
    return 0


def cmd_build_db(args: argparse.Namespace) -> int:
    c_res = ch_core.build_characters_index(save=True)
    t_res = tl_builder.build_all_timeline_data()
    wc_core.clear_caches()
    d_res = db_core.build_world_db()
    summary = {"characters": c_res["_meta"], "timeline": t_res, "world_db": d_res}
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    print("=" * 68)
    print("✓ 全套引擎数据与 FTS5 索引重建完成")
    print(f"  - 角色结构化库 : {c_res['_meta']['main_count']} 主角 + {c_res['_meta']['group_count']} 组合 / {c_res['_meta']['alias_count']} 精确别名")
    print(f"  - 全卷时空映射 : {t_res['timeline_chapters']} 话元数据 | {t_res['world_events']} 项世界时钟事件 | {t_res['dual_pov_sources']} 源章 / {t_res['dual_pov_links']} 条双视角关联")
    print(f"  - FTS5 全文库  : {d_res['corpus_docs']} 篇语料 + {d_res['lore_sections']} 设定切片 ({d_res['size_mb']} MB, {d_res['elapsed_ms']} ms, fp={d_res['source_fingerprint'][:10]})")
    print("=" * 68)
    return 0


COMMAND_DISPATCH = {
    "prepare": cmd_prepare,
    "section": cmd_section,
    "lint": cmd_lint,
    "build-index": cmd_build_index,
    "status": cmd_status,
    "runs": cmd_runs,
    "start": cmd_start,
    "save": cmd_save,
    "load": cmd_load,
    "roll": cmd_roll,
    "recall": cmd_recall,
    "commit": cmd_commit,
    "fork": cmd_fork,
    "rollback": cmd_rollback,
    "set": cmd_set,
    "threads": cmd_threads,
    "diff": cmd_diff,
    "stats": cmd_stats,
    "doctor": cmd_doctor,
    "export": cmd_export,
    "migrate": cmd_migrate,
    "timeskip": cmd_timeskip,
    "build-reader": cmd_build_reader,
    "build-db": cmd_build_db,
}
