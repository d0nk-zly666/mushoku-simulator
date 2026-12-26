# -*- coding: utf-8 -*-
"""
《无职转生：人生模拟器》v7.0 五轮架构迭代专项自动化测试套件 (tests/test_architecture_v7.py)
================================================================================
覆盖本轮 5 轮架构升级的全部核心不变量与回归场景（全部写盘测试隔离于临时沙箱）：
- Round 1: 分层零反向依赖 AST 检验、存储/补丁/编解码拆分兼容性、声明式主角预设与出生月推断；
- Round 2: 检定全对称生克与大成功/大失败不变量、--apply-mana、导演台本待结算检定隔离、蝴蝶顾问、回合差分与遥测统计；
- Round 3: 周目增量 FTS5 memory.db 同步与 recall 毫秒过滤、随身物/检定结构化回溯、world.db v7.0 配置指纹；
- Round 4: 纪年倒退、主语感知说话人归因防误报、多点/旁白信息差泄漏、10 条正史禁错、开篇复读与待结算失败检定校验；
- Round 5: 瘦身 CLI 新指令（start --preset / diff / stats / lint --all）与阅读馆 v7.0（IME 安全百科 / 分叉树 / 差分徽章）。
"""

import ast
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from core import analytics as ana_core
from core import corpus_search as corpus_core
from core import dice as dice_core
from core import director as dir_core
from core import doctor as doc_core
from core import linter as lint_core
from core import lore_search as lore_core
from core import paths as core_paths
from core import presets as presets_core
from core import reader_gen as reader_core
from core import recall as recall_core
from core import run_index as run_idx_core
from core import save_codec as codec_core
from core import state_patch as patch_core
from core import state_store as ss_core
from core import storage as storage_core
from core import world_db as db_core


class TestV7Round1LayeringAndDecomposition(unittest.TestCase):
    def test_zero_inverted_imports_in_core(self):
        forbidden = {"query_lore", "query_novel", "turn_helper", "check_knowledge"}
        core_files = sorted(glob.glob(os.path.join(SCRIPTS_DIR, "core", "*.py")))
        self.assertGreaterEqual(len(core_files), 15)
        for cf in core_files:
            with open(cf, "r", encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertNotIn(a.name, forbidden, f"{cf} 反向导入 {a.name}")
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    self.assertNotIn(node.module, forbidden, f"{cf} 反向导入 {node.module}")

    def test_state_store_facade_preserves_split_module_exports(self):
        self.assertIs(ss_core.load_episodes, storage_core.load_episodes)
        self.assertIs(ss_core.apply_state_patch_detailed, patch_core.apply_state_patch_detailed)
        self.assertIs(ss_core.compute_state_delta, patch_core.compute_state_delta)
        self.assertIs(ss_core.render_status_card, codec_core.render_status_card)
        self.assertIs(ss_core.parse_markdown_save_to_state, codec_core.parse_markdown_save_to_state)

    def test_declarative_presets_replace_hardcoded_birth_month(self):
        plist = presets_core.list_protagonist_presets()
        self.assertGreaterEqual(len(plist), 12)
        self.assertEqual(presets_core.infer_birth_month("希露菲叶特"), 4)
        self.assertEqual(presets_core.infer_birth_month("菲兹"), 4)
        self.assertEqual(presets_core.infer_birth_month("艾莉丝"), 1)
        self.assertEqual(presets_core.get_protagonist_preset("洛琪希")["birth_year"], 373)

    def test_core_search_domain_works_standalone(self):
        res, _ = corpus_core.search_novel("豪雷", limit=2)
        self.assertGreater(len(res), 0)
        q_lore = lore_core.query_character("希露菲")
        self.assertEqual(q_lore["matched_count"], 1)


class TestV7Round2GameplayDiceDirectorAndAnalytics(unittest.TestCase):
    def test_dice_symmetric_matchups_and_tier_success_invariant(self):
        for (a, b), (val, _) in list(dice_core.STYLE_MATCHUPS.items()):
            self.assertIn((b, a), dice_core.STYLE_MATCHUPS)
            self.assertEqual(dice_core.STYLE_MATCHUPS[(b, a)][0], -val)

        # 验证处于被克制侧时获得准确负修正
        r_rev = dice_core.perform_roll("常规反击", dc=50, style="常规咏唱", enemy_style="乱魔术", seed=1, use_state=False, log_to_run=False)
        self.assertEqual(r_rev["net_mod"], -18)

        # 300 组随机与极端难度下验证 success == (tier in 胜级) 绝不矛盾
        for seed in range(100):
            for dc in (5, 55, 160):
                r = dice_core.perform_roll("极限检定", dc=dc, seed=seed, use_state=False, log_to_run=False)
                self.assertEqual(r["success"], r["tier"] in ("大成功", "成功", "险胜"), f"契约冲突: {r}")

    def test_director_isolates_pending_rolls_and_emits_divergence_and_radar(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with core_paths.override_runtime_root(tmpdir):
                st, _ = ss_core.create_new_run_from_preset("艾莉丝", run_id="eris_test", start_year=417)
                st["meta"]["turn"] = 2
                ss_core.apply_state_patch_detailed(st, {"butterflies": ["提前向保罗发信示警"]})
                ss_core.save_run_state(st, render_current=True, set_active=True)

                # 写入一条属于第 2 轮（已完成）的旧骰，与一条属于第 3 轮（待写）的新骰
                ss_core.append_roll("eris_test", {"turn": 2, "action": "上一轮已结算检定", "raw_d100": 20, "net_mod": 0, "total": 20, "dc": 50, "tier": "失败"})
                ss_core.append_roll("eris_test", {"turn": 3, "action": "本轮待执行拔剑", "raw_d100": 88, "net_mod": 12, "total": 100, "dc": 60, "tier": "大成功"})

                brief = dir_core.build_director_brief(free_mode=True)
                roll_actions = [r["action"] for r in brief["recent_rolls"]]
                self.assertEqual(roll_actions, ["本轮待执行拔剑"])
                self.assertIsNotNone(brief["divergence_advisor"])
                self.assertTrue(brief["hitogami_radar"])  # 417年菲托亚大转移为人神暗线节点
                self.assertIsNotNone(brief["tactical_profile"])

                rendered = dir_core.render_director_brief(brief)
                self.assertIn("世界线偏离与蝴蝶效应涟漪", rendered)
                self.assertIn("本轮待执行拔剑", rendered)
                self.assertNotIn("上一轮已结算检定", rendered)

    def test_apply_mana_and_state_delta_and_analytics(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with core_paths.override_runtime_root(tmpdir):
                st, _ = ss_core.create_new_run_from_preset("希露菲叶特", run_id="syl_v7", start_year=412)
                self.assertEqual(st["protagonist"]["birth_month"], 4)
                self.assertEqual(len(st["npcs"]), 1)
                self.assertEqual(st["npcs"][0]["name"], "鲁迪乌斯")

                roll_res = dice_core.perform_roll("无咏唱水球", dc=40, style="无咏唱魔术", seed=42, apply_mana_cost=True)
                self.assertIsNotNone(roll_res["mana_applied"])
                st_after = ss_core.load_active_state()
                self.assertLess(st_after["status"]["mana_pct"], 100)

                delta = patch_core.compute_state_delta(st, st_after)
                self.assertIn("mana_pct", delta)

                stats = ana_core.build_run_stats("syl_v7")
                self.assertEqual(stats["rolls"]["total"], 1)
                self.assertEqual(stats["npcs"]["with_info_gap"], 1)


class TestV7Round3PerRunFTS5MemoryAndCache(unittest.TestCase):
    def test_incremental_run_memory_db_and_fts5_recall(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with core_paths.override_runtime_root(tmpdir):
                st, _ = ss_core.create_new_run_from_preset("鲁迪乌斯", run_id="rudeus_mem", start_year=410)
                ch_dir = core_paths.resolve_runtime_path(st["meta"]["chapter_dir"])
                ch1 = os.path.join(ch_dir, "第001话_布耶纳村雷雨.md")
                ch2 = os.path.join(ch_dir, "第002话_王都暗巷.md")
                with open(ch1, "w", encoding="utf-8") as f:
                    f.write("# 第001话 · 布耶纳村雷雨（甲龙历 410 年 5 月 · 布耶纳村）\n\n洛琪希举起魔杖咏唱豪雷积雨云，青色雷光撕裂雨幕。\n")
                with open(ch2, "w", encoding="utf-8") as f:
                    f.write("# 第002话 · 王都暗巷（甲龙历 410 年 6 月 · 阿斯拉王都）\n\n白百合花园外巡逻的护卫低声议论着王室动向。\n")

                s1 = run_idx_core.sync_run_memory_db("rudeus_mem")
                self.assertEqual(s1["added"], 2)
                self.assertEqual(s1["indexed_docs"], 2)

                # 无变更二次同步零重建
                s2 = run_idx_core.sync_run_memory_db("rudeus_mem")
                self.assertEqual(s2["added"], 0)
                self.assertEqual(s2["updated"], 0)

                # 查「豪雷积雨云」仅细扫 1/2 话
                ss_core.append_roll("rudeus_mem", {"turn": 1, "action": "豪雷魔术共鸣", "total": 90, "dc": 60, "tier": "大成功", "success": True})
                rec = recall_core.recall_in_run("豪雷", run_id="rudeus_mem")
                self.assertEqual(rec["engine"], "fts5")
                self.assertEqual(rec["total_chapters_scanned"], 1)
                self.assertEqual(rec["total_chapters_on_disk"], 2)
                self.assertTrue(any(h["source"] == "公开检定" for h in rec["state_hits"]))

                # 随身物命中结构化回溯
                rec_item = recall_core.recall_in_run("魔术入门书", run_id="rudeus_mem")
                self.assertTrue(any(h["source"] == "随身物" for h in rec_item["state_hits"]))

                # 修改第 1 话内容后增量更新（验证 DELETE+INSERT 更新 FTS5 无异常）
                with open(ch1, "w", encoding="utf-8") as f:
                    f.write("# 第001话 · 布耶纳村雷雨（甲龙历 410 年 5 月 · 布耶纳村）\n\n洛琪希举起魔杖咏唱豪雷积雨云，顺带演示了无咏唱水球术。\n")
                s_upd = run_idx_core.sync_run_memory_db("rudeus_mem")
                self.assertEqual(s_upd["updated"], 1)

                # 删除第 2 话后增量同步自动清理
                os.remove(ch2)
                s3 = run_idx_core.sync_run_memory_db("rudeus_mem")
                self.assertEqual(s3["removed"], 1)
                self.assertTrue(run_idx_core.check_run_memory_db("rudeus_mem")["fresh"])

    def test_world_db_v7_freshness(self):
        fresh = db_core.check_world_db_freshness()
        self.assertTrue(fresh["exists"])
        self.assertEqual(fresh["version"], "7.0")
        self.assertTrue(fresh["fresh"])


class TestV7Round4LinterV2AndDoctor(unittest.TestCase):
    def test_linter_v2_year_regression_speaker_attribution_narration_leak_and_rolls(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with core_paths.override_runtime_root(tmpdir):
                st, _ = ss_core.create_new_run(
                    run_id="lint_v7",
                    protagonist="希露菲叶特",
                    birth_year=407,
                    start_year=423,
                    start_month=11,
                )
                ss_core.apply_state_patch_detailed(st, {
                    "npc_unawares": ["扎诺巴:尚不知菲兹即是女儿身希露菲叶特"],
                })
                ss_core.save_run_state(st, render_current=True, set_active=True)
                ss_core.append_roll("lint_v7", {"turn": 1, "action": "雪地拦截刺客", "tier": "大失败", "success": False})

                ch_path = os.path.join(tmpdir, "第001话_质检测试.md")
                # 包含：纪年倒退(422<423)、刺客对着爱丽儿喊去死吧(不应误报爱丽儿)、扎诺巴多行对白信息差+旁白剧透、10条新禁错之一
                text = (
                    "# 第001话 · 质检测试（甲龙历 422 年 10 月 · 夏利亚）\n\n"
                    "刺客放弃斩杀爱丽儿殿下，举刀朝我猛扑而来：\n"
                    "「找死的小鬼！去死吧！」\n"
                    "扎诺巴推了推眼镜，爽快地开口说道：\n"
                    "「师父，您放心吧。」\n"
                    "「既然菲兹前辈其实是女儿身，那就应该早点办喜宴嘛！」\n"
                    "其实扎诺巴早已知道菲兹是女儿身了。\n"
                    "听闻领主绍罗斯亲赴布耶纳村调查天顶红球。\n"
                    "今天阳光明媚，一切顺利极了，我毫发无伤地漫步回家。\n"
                )
                with open(ch_path, "w", encoding="utf-8") as f:
                    f.write(text)

                rep = lint_core.lint_chapter_file(ch_path, min_words=20, max_words=5000, protagonist="希露菲叶特", state=st)
                # 1. 新正史禁错：绍罗斯亲赴布耶纳村
                self.assertTrue(any("绍罗斯" in e for e in rep["errors"]))
                # 2. 纪年倒退必须告警
                self.assertTrue(any("纪年倒退" in w for w in rep["warnings"]))
                # 3. 刺客喊「去死吧」绝不误报到爱丽儿头上
                self.assertFalse(any("爱丽儿" in w for w in rep["warnings"]))
                # 4. 扎诺巴多行对白穿帮 + 旁白剧透两条都应捕获
                self.assertGreaterEqual(len(rep["knowledge_leaks"]), 2)
                # 5. 待结算大失败检定未写受挫代价应提醒
                self.assertTrue(any("待结算的受挫检定" in w for w in rep["warnings"]))

                # 验证「多余/余光」绝不误触发扎诺巴口癖漂移
                clean_zanoba = os.path.join(tmpdir, "第002话_洁净对白.md")
                with open(clean_zanoba, "w", encoding="utf-8") as f:
                    f.write("# 第002话 · 洁净对白（甲龙历 423 年 11 月 · 夏利亚）\n\n扎诺巴抚摸人偶道：「小生绝不会留下任何多余的毛刺，余光所及皆须完美。」\n")
                rep2 = lint_core.lint_chapter_file(clean_zanoba, min_words=10, max_words=5000, protagonist="希露菲叶特")
                self.assertFalse(any("口癖漂移" in w for w in rep2["warnings"]))

    def test_doctor_checks_and_fixes_run_memory_db(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with core_paths.override_runtime_root(tmpdir):
                st, _ = ss_core.create_new_run_from_preset("爱丽儿", run_id="doc_mem_test")
                ch_dir = core_paths.resolve_runtime_path(st["meta"]["chapter_dir"])
                ch1 = os.path.join(ch_dir, "第001话_银宫暗影.md")
                with open(ch1, "w", encoding="utf-8") as f:
                    f.write("# 第001话 · 银宫暗影（甲龙历 417 年 12 月 · 银宫）\n\n「卢克，守住门口。」我压低声音。\n")
                rep1 = doc_core.run_doctor(fix=False, run_id="doc_mem_test", check_global=False)
                self.assertTrue(any("memory.db" in i["scope"] for i in rep1["issues"]))
                rep2 = doc_core.run_doctor(fix=True, run_id="doc_mem_test", check_global=False)
                self.assertTrue(any("记忆缓存" in fx for fx in rep2["fixes_applied"]))
                self.assertTrue(run_idx_core.check_run_memory_db("doc_mem_test")["fresh"])


class TestV7Round5CLIAndReaderV7(unittest.TestCase):
    def test_v7_cli_preset_diff_stats_and_batch_lint_in_sandbox(self):
        with tempfile.TemporaryDirectory() as sandbox:
            env = dict(os.environ)
            env["MT_RUNTIME_DIR"] = sandbox
            th = os.path.join(SCRIPTS_DIR, "turn_helper.py")

            r_list = subprocess.run([sys.executable, th, "start", "--list-presets", "--json"], capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual(r_list.returncode, 0, r_list.stderr)
            self.assertGreaterEqual(json.loads(r_list.stdout)["count"], 12)

            r_start = subprocess.run(
                [sys.executable, th, "start", "--preset", "洛琪希", "--run-id", "roxy_v7", "--no-reader", "--json"],
                capture_output=True, text=True, encoding="utf-8", env=env,
            )
            self.assertEqual(r_start.returncode, 0, r_start.stderr)
            st_out = json.loads(r_start.stdout)["state"]
            self.assertEqual(st_out["protagonist"]["birth_year"], 373)
            self.assertEqual(st_out["protagonist"]["age"], 37)

            ch1 = os.path.join(sandbox, "chapters", "roxy_v7", "第001话_布耶纳村初遇神童.md")
            with open(ch1, "w", encoding="utf-8") as f:
                f.write("# 第001话 · 布耶纳村初遇神童（甲龙历 410 年 4 月 · 布耶纳村）\n\n" + ("「老师，请教我水魔术。」我点点头，握紧长魔杖。\n『这孩子的天赋远超常人。』\n\n" * 12))

            r_com = subprocess.run(
                [sys.executable, th, "commit", ch1, "--min-words", "100", "--mana", "82", "--location", "格雷拉特家院子", "--summary", "初见三岁神童", "--no-reader", "--json"],
                capture_output=True, text=True, encoding="utf-8", env=env,
            )
            self.assertEqual(r_com.returncode, 0, r_com.stderr)
            com_data = json.loads(r_com.stdout)
            self.assertIn("mana_pct", com_data["delta"])
            self.assertIn("location", com_data["delta"])

            r_diff = subprocess.run([sys.executable, th, "diff", "--json"], capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual(r_diff.returncode, 0, r_diff.stderr)
            self.assertEqual(json.loads(r_diff.stdout)["shown_turns"], 1)

            r_stats = subprocess.run([sys.executable, th, "stats", "--json"], capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual(r_stats.returncode, 0, r_stats.stderr)
            self.assertEqual(json.loads(r_stats.stdout)["episodes_count"], 1)

            r_lint_all = subprocess.run([sys.executable, th, "lint", "--all", "--min-words", "100", "--json"], capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual(r_lint_all.returncode, 0, r_lint_all.stderr)
            self.assertEqual(json.loads(r_lint_all.stdout)["total_chapters"], 1)

            # 构建 v7.0 阅读馆并验证 IME 安全 DOM 隔离、分叉树、差分徽章与版本
            with core_paths.override_runtime_root(sandbox):
                info = reader_core.build_reader_app()
                self.assertEqual(info["version"], "7.0")
                with open(info["output"], "r", encoding="utf-8") as hf:
                    html = hf.read()
                self.assertIn("compositionstart", html)
                self.assertIn("renderWorldlineTree", html)
                self.assertIn("formatDeltaPills", html)
                self.assertIn("exportBookmarksJson", html)
                m = re.search(r"const APP_DATA = (\{.*?\});\n", html, re.DOTALL)
                self.assertIsNotNone(m)
                app_data = json.loads(m.group(1).replace("<\\/", "</"))
                self.assertEqual(app_data["version"], "7.0")
                self.assertIn("mana_pct", app_data["runs"][0]["chapters"][0]["delta"])


if __name__ == "__main__":
    unittest.main()
