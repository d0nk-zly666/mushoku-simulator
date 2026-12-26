# -*- coding: utf-8 -*-
"""
《无职转生：人生模拟器》v4.0 核心引擎自动化测试与端到端沙箱回归套件 (tests/test_engine.py)
运行方式：python -m unittest discover -s tests -v
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from core import characters as ch_core
from core import dice as dice_core
from core import linter as lint_core
from core import paths as core_paths
from core import reader_gen as reader_core
from core import recall as recall_core
from core import schema as schema_core
from core import state_store as ss_core
from core import world_clock as wc_core
from core import world_db as db_core


class TestCharacterEngine(unittest.TestCase):
    def test_64_main_characters_and_ooc_complete(self):
        idx = ch_core.load_characters_index()
        self.assertEqual(idx["_meta"]["main_count"], 64)
        for rec in idx["characters"]:
            if rec["id"] <= 64:
                self.assertTrue(rec.get("ooc_ban"), f"{rec['canonical_name']} 缺少反OOC铁律")
                self.assertTrue(rec.get("catchphrases"), f"{rec['canonical_name']} 缺少口癖特征")

    def test_zero_collision_on_tricky_names(self):
        cases = {
            "加尔·法利昂": ["加尔·法利昂"],
            "妮娜": ["妮娜"],
            "摩尔": ["摩尔"],
            "克里夫": ["克里夫"],
            "莉莉": ["莉莉"],
            "莉莉娅": ["莉莉娅"],
            "帕克斯": ["帕克斯"],
            "小帕克思": ["小帕克思"],
            "洛琪希": ["洛琪希"],
            "艾莉丝": ["艾莉丝"],
            "希露菲叶特": ["希露菲叶特"],
            "菲兹": ["希露菲叶特"],
            "艾莉娜丽洁": ["艾莉娜丽洁"],
            "爱瑟尔": ["伊索尔缇"],
            "不死魔王": ["巴迪冈迪", "亚托菲"],
            "北帝": ["奥贝尔", "杜加"],
            "爱丽儿,卢克": ["爱丽儿", "卢克"],
        }
        for q, expected in cases.items():
            res = [r["canonical_name"] for r in ch_core.resolve_characters(q)]
            self.assertEqual(res, expected, f"查询 {q} 结果异常: {res}")

    def test_voice_brief_never_truncates_ooc_ban(self):
        rudeus = ch_core.resolve_characters("鲁迪乌斯")[0]
        brief = "\n".join(ch_core.format_voice_brief(rudeus))
        self.assertIn("🔴 反OOC铁律:", brief)
        self.assertIn(rudeus["ooc_ban"], brief)
        self.assertIn("高频词句:", brief)

    def test_active_cast_distinguishes_narration_and_quotes(self):
        sample = (
            "爱丽儿笑着推开学生会室大门。\n"
            "「今天鲁迪乌斯来得挺早嘛，保罗在信里说一切安好吗？」\n"
            "总觉得有些理解当回骑士的保罗的心情了。\n"
            "卢克按着剑柄微微点头。\n"
            "「鲁迪，关于披露宴的事，我有些话要说。」\n"
        )
        res = ch_core.detect_active_cast(sample, protagonist="希露菲叶特")
        active_names = [x["canonical_name"] for x in res["active"]]
        self.assertIn("爱丽儿", active_names)
        self.assertIn("卢克", active_names)
        self.assertNotIn("保罗", active_names)

    def test_real_corpus_cast_precision_ch008_ch102_ch064_ch133(self):
        # Ch008 译名「希露」必须命中 希露菲叶特
        with open(os.path.join(ROOT_DIR, "corpus/web_novel/第01章_幼年期/008_第七话_朋友.md"), encoding="utf-8") as f:
            c8 = ch_core.detect_active_cast(f.read(), protagonist="鲁迪乌斯")
        self.assertIn("希露菲叶特", [x["canonical_name"] for x in c8["active"]])

        # Ch102 绝不能把远在贝卡利特的「保罗的心情」判为在场
        with open(os.path.join(ROOT_DIR, "corpus/web_novel/第10章_青少年时期_新婚篇/102_第九十五话_披露宴_准备.md"), encoding="utf-8") as f:
            c102 = ch_core.detect_active_cast(f.read(), protagonist="希露菲叶特")
        self.assertNotIn("保罗", [x["canonical_name"] for x in c102["active"]])
        self.assertIn("爱丽儿", [x["canonical_name"] for x in c102["active"]])

        # Ch064 绝不把仅被龙神口头质问的「人神」判为肉身在场
        with open(os.path.join(ROOT_DIR, "corpus/web_novel/第06章_少年期_归乡篇/064_第五十九话_转折点2.md"), encoding="utf-8") as f:
            c64 = ch_core.detect_active_cast(f.read(), protagonist="鲁迪乌斯")
        self.assertNotIn("人神", [x["canonical_name"] for x in c64["active"]])
        self.assertIn("奥尔斯帝德", [x["canonical_name"] for x in c64["active"]])

        # Ch133 转移迷宫守护者全员 6 人在场
        with open(os.path.join(ROOT_DIR, "corpus/web_novel/第13章_青少年期_迷宫篇/133_第一百二十四话_转移迷宫的守护者.md"), encoding="utf-8") as f:
            c133 = ch_core.detect_active_cast(f.read(), protagonist="鲁迪乌斯")
        a133 = [x["canonical_name"] for x in c133["active"]]
        for member in ("保罗", "洛琪希", "艾莉娜丽洁", "基斯", "塔尔韩德"):
            self.assertIn(member, a133)


class TestLinterEngine(unittest.TestCase):
    def _lint_text(self, content: str, protagonist: str = "希露菲叶特", min_words: int = 50):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as tf:
            tf.write(content)
            path = tf.name
        try:
            return lint_core.lint_chapter_file(path, min_words=min_words, max_words=5000, protagonist=protagonist)
        finally:
            os.remove(path)

    def test_detects_missing_header_and_drift_and_ooc(self):
        text = (
            "我在阿苏拉王宫里走过走廊，听见札诺巴笑着开口：\n"
            "「哈哈，余当年成亲时可准备了不少聘礼呢。」\n"
            "希露菲叶特轻轻抬头望向窗外的风雪，心里想着路克大人。\n"
        ) * 4
        rep = self._lint_text(text)
        self.assertFalse(rep["metrics"]["has_header"])
        self.assertGreater(rep["metrics"]["term_drift_count"], 0)
        self.assertGreater(rep["metrics"]["voice_drift_count"], 0)
        self.assertGreater(rep["metrics"]["third_person_suspects"], 0)

    def test_detects_unclosed_quote_and_canon_error_and_headings(self):
        text = (
            "# 第001话 · 测试章节（甲龙历 423 年冬 · 夏利亚）\n\n"
            "### 第一幕：测试违规标题\n"
            "「未闭合的台词在这里。\n"
            "听说诺伦生于410年，而且圣级治愈可以断肢再生。\n"
            "“这里还有禁用双引号”。\n"
        )
        rep = self._lint_text(text, min_words=10)
        self.assertEqual(rep["status"], "FAIL")
        self.assertTrue(rep["metrics"]["unclosed_quotes"])
        self.assertEqual(rep["metrics"]["bad_headings"], 1)
        self.assertEqual(rep["metrics"]["bad_quote_lines"], 1)
        self.assertEqual(rep["metrics"]["canon_violations"], 2)

    def test_autofix_replaces_quotes_terms_and_adds_header_idempotently(self):
        raw = '阿苏拉王宫里，札诺巴对路克说：“今天天气真好”，又补充道"真的"。'
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as tf:
            tf.write(raw)
            path = tf.name
        try:
            res1 = lint_core.autofix_chapter_file(
                path,
                add_header="# 第001话 · 测试标题（甲龙历 423 年冬 · 夏利亚）",
                dry_run=False,
            )
            self.assertTrue(res1["changed"])
            with open(path, "r", encoding="utf-8") as f:
                fixed = f.read()
            self.assertTrue(fixed.startswith("# 第001话 · 测试标题"))
            self.assertNotIn("“", fixed)
            self.assertNotIn('"', fixed)
            self.assertIn("阿斯拉", fixed)
            self.assertIn("扎诺巴", fixed)
            self.assertIn("卢克", fixed)
            self.assertIn("「今天天气真好」", fixed)
            # 再次执行必须幂等（无变更）
            res2 = lint_core.autofix_chapter_file(path, add_header="# 第001话 · 测试标题", dry_run=False)
            self.assertFalse(res2["changed"])
        finally:
            os.remove(path)


class TestDiceEngine(unittest.TestCase):
    def test_deterministic_seed_and_style_matchup(self):
        r1 = dice_core.perform_roll(
            action="乱魔反制",
            dc=60,
            style="乱魔术",
            enemy_style="常规咏唱",
            terrain="有利",
            bonus=5,
            seed=12345,
            use_state=False,
            log_to_run=False,
        )
        r2 = dice_core.perform_roll(
            action="乱魔反制",
            dc=60,
            style="乱魔术",
            enemy_style="常规咏唱",
            terrain="有利",
            bonus=5,
            seed=12345,
            use_state=False,
            log_to_run=False,
        )
        self.assertEqual(r1["raw_d100"], r2["raw_d100"])
        self.assertEqual(r1["net_mod"], 10 + 18 + 5)
        self.assertEqual(r1["total"], r1["raw_d100"] + 33)

    def test_sword_triangle_matchups(self):
        r_adv = dice_core.perform_roll("斩击", style="水神流", enemy_style="剑神流", seed=1, use_state=False, log_to_run=False)
        r_dis = dice_core.perform_roll("斩击", style="剑神流", enemy_style="水神流", seed=1, use_state=False, log_to_run=False)
        self.assertEqual(r_adv["net_mod"], 12)
        self.assertEqual(r_dis["net_mod"], -12)


class TestWorldClockAndFTS5(unittest.TestCase):
    def test_timeline_consistency_detection(self):
        ok = wc_core.check_timeline_consistency(423, 102)
        bad = wc_core.check_timeline_consistency(417, 150)
        self.assertTrue(ok["ok"])
        self.assertFalse(bad["ok"])
        self.assertIn("时空错位警告", bad["warning"])

    def test_world_pulse_local_detection(self):
        pulse = wc_core.get_world_pulse(423, region="中央大陆北方大地 夏利亚")
        self.assertTrue(pulse["current_events"])
        self.assertTrue(any(e["is_local"] for e in pulse["current_events"]))

    def test_fts5_corpus_and_lore_search(self):
        docs = db_core.fts_filter_corpus_keys([["希露菲", "菲兹"], ["乱魔"]], scope="all")
        self.assertIsNotNone(docs)
        self.assertGreater(len(docs), 0)
        lore = db_core.fts_search_lore([["龙神", "奥尔斯帝德"], ["诅咒"]], limit=3)
        self.assertIsNotNone(lore)
        self.assertGreater(len(lore), 0)

    def test_non_rudeus_protagonist_presence_radar(self):
        # 希露菲在第13卷迷宫篇应不在贝卡利特，而在夏利亚留守
        p_syl = wc_core.check_protagonist_presence("希露菲叶特", 133)
        self.assertFalse(p_syl["in_scene"])
        self.assertIn("夏利亚", p_syl["protagonist_whereabouts"])
        # 希露菲在第9卷希露菲附加篇(ID 91)必须在场
        p_syl_ok = wc_core.check_protagonist_presence("希露菲叶特", 91)
        self.assertTrue(p_syl_ok["in_scene"])
        # 艾莉丝在第10卷披露宴(ID 102)应在剑之圣地
        p_eris = wc_core.check_protagonist_presence("艾莉丝", 102)
        self.assertFalse(p_eris["in_scene"])
        self.assertIn("剑之圣地", p_eris["protagonist_whereabouts"])
        # 保罗在第14卷应提示正史已故
        p_paul = wc_core.check_protagonist_presence("保罗", 145)
        self.assertFalse(p_paul["in_scene"])
        self.assertIn("已故", p_paul["protagonist_whereabouts"])

    def test_query_lore_year_range_and_no_ansi_in_pipe(self):
        out = subprocess.check_output(
            [sys.executable, os.path.join(SCRIPTS_DIR, "query_lore.py"), "-y", "423~425"],
            text=True,
            encoding="utf-8",
            cwd=ROOT_DIR,
        )
        self.assertNotIn("\x1b[", out)
        self.assertIn("423", out)
        self.assertIn("424", out)
        self.assertIn("425", out)

    def test_v6_reader_html_embedded_data_and_glossary(self):
        html_path = os.path.join(ROOT_DIR, "reader", "index.html")
        self.assertTrue(os.path.exists(html_path))
        with open(html_path, "r", encoding="utf-8") as f:
            html = f.read()
        for ph in ("__READER_CSS__", "__READER_JS__", "__APP_DATA_JSON__"):
            self.assertNotIn(ph, html)
        import re
        m = re.search(r"const APP_DATA = (\{.*?\});\n", html, re.DOTALL)
        self.assertIsNotNone(m)
        data = json.loads(m.group(1).replace("<\\/", "</"))
        self.assertEqual(data.get("version"), "7.0")
        self.assertEqual(len(data.get("glossary", {})), 64)
        self.assertGreaterEqual(len(data.get("runs", [])), 2)


class TestSchemaAndStorageRound1(unittest.TestCase):
    """第1轮架构回归：Schema v2 校验、Markdown 无损往返、rolls 回滚/分叉与无历史快照反推"""

    def test_schema_validation_and_exact_age(self):
        self.assertEqual(schema_core.compute_exact_age(407, 423, birth_month=4, current_month=2), 15)
        self.assertEqual(schema_core.compute_exact_age(407, 423, birth_month=4, current_month=4), 16)
        self.assertEqual(schema_core.compute_exact_age(407, 423, birth_month=4, current_month=None), 16)

        bad_state = schema_core.normalize_state({
            "meta": {"run_id": "bad_run", "turn": 1, "game_mode": "canon", "output_mode": "file"},
            "protagonist": {"name": "测试者", "birth_year": 407, "age": 30},
            "time_location": {"year": 423, "month": 5},
        })
        res = schema_core.validate_state(bad_state)
        self.assertFalse(res["valid"])
        self.assertTrue(any("年龄与纪年不自洽" in e for e in res["errors"]))

    def test_markdown_roundtrip_preserves_currency_combat_injuries_and_threads(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with core_paths.override_runtime_root(tmpdir):
                st, _ = ss_core.create_new_run(
                    run_id="rt_check",
                    protagonist="希露菲叶特",
                    birth_year=407,
                    start_year=423,
                    start_month=11,
                    sword_styles="宫廷近卫剑步",
                    magic_tiers="水圣级无咏唱",
                    touki="初级护身斗气",
                    special_eyes="无",
                    inventory=["木牌项链", "白银短魔杖（右臂袖内）"],
                )
                patch_res = ss_core.apply_state_patch_detailed(st, {
                    "currency": "阿斯拉金币 2 枚",
                    "add_injuries": ["左腕扭伤"],
                    "butterflies": ["提前向爱丽儿摊牌"],
                    "thread_adds": ["寻找失踪父母线索|425|鲁迪乌斯,爱丽儿|披露宴后查探"],
                    "npc_knows": ["无效格式无冒号"],
                })
                self.assertTrue(any("缺少冒号" in w for w in patch_res["warnings"]))
                ss_core.save_run_state(st, render_current=True, set_active=True)

                parsed = ss_core.parse_markdown_save_to_state(core_paths.get_current_md_path())
                self.assertEqual(parsed["currency"], "阿斯拉金币 2 枚")
                self.assertEqual(parsed["inventory"], ["木牌项链", "白银短魔杖（右臂袖内）"])
                self.assertEqual(parsed["combat"]["sword_styles"], "宫廷近卫剑步")
                self.assertEqual(parsed["combat"]["magic_tiers"], "水圣级无咏唱")
                self.assertEqual(parsed["combat"]["touki"], "初级护身斗气")
                self.assertEqual(parsed["status"]["injuries"], ["左腕扭伤"])
                self.assertEqual(len(parsed["threads"]), 1)
                self.assertEqual(parsed["threads"][0]["id"], "TH-001")
                self.assertEqual(parsed["threads"][0]["due_year"], 425)
                self.assertEqual(parsed["canon"]["butterflies"], ["提前向爱丽儿摊牌"])

    def test_rolls_rollback_and_episode_inferred_fork(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with core_paths.override_runtime_root(tmpdir):
                st, _ = ss_core.create_new_run(
                    run_id="fork_src",
                    protagonist="雷恩",
                    birth_year=408,
                    start_year=420,
                    start_month=5,
                    game_mode="free",
                )
                # 模拟两话账本（无历史快照），验证 from_turn=1 分叉能从 episodes.jsonl 反推 420 年
                ss_core.save_episodes("fork_src", [
                    {"turn": 1, "chapter_file": "chapters/fork_src/第001话_初入王都.md", "title": "初入王都", "year": 420, "month": 5, "location": "阿尔斯南街", "canon_ids": [60], "summary": "第1话摘要"},
                    {"turn": 2, "chapter_file": "chapters/fork_src/第002话_北上夏利亚.md", "title": "北上夏利亚", "year": 423, "month": 10, "location": "夏利亚", "canon_ids": [95], "summary": "第2话摘要"},
                ])
                st["meta"]["turn"] = 2
                st["time_location"]["year"] = 423
                st["time_location"]["location"] = "夏利亚"
                ss_core.save_run_state(st, render_current=True, set_active=True)

                # 先记一次历史快照，再追加一条掷骰，验证 rollback 能同步恢复 rolls.jsonl
                ss_core.append_roll("fork_src", {"action": "前期检定", "turn": 1, "raw_d100": 60})
                ss_core.record_history_snapshot(st, label="before_t3")
                ss_core.append_roll("fork_src", {"action": "后期检定", "turn": 2, "raw_d100": 12})
                st["meta"]["turn"] = 3
                ss_core.save_run_state(st, render_current=True, set_active=True)

                rb = ss_core.rollback_run()
                self.assertEqual(rb["to_turn"], 2)
                self.assertEqual(len(ss_core.load_rolls("fork_src")), 1)
                self.assertEqual(ss_core.load_rolls("fork_src")[0]["action"], "前期检定")

                fk = ss_core.fork_run("fork_branch_t1", from_turn=1, new_mode="free", butterfly="在南街改变路线", switch=False)
                self.assertEqual(fk["state_source"], "episode_inferred")
                self.assertEqual(fk["state"]["time_location"]["year"], 420)
                self.assertEqual(fk["state"]["time_location"]["location"], "阿尔斯南街")
                self.assertEqual(fk["copied_rolls"], 1)


class TestEndToEndSandboxLifecycle(unittest.TestCase):
    """完整沙箱端到端演练（100% 隔离于临时目录，绝不触碰真实 saves/chapters/reader）"""

    def test_full_game_lifecycle_isolated(self):
        with tempfile.TemporaryDirectory() as sandbox_dir:
            sub_env = dict(os.environ)
            sub_env["MT_RUNTIME_DIR"] = sandbox_dir

            with core_paths.override_runtime_root(sandbox_dir):
                test_rid = "ut_oc_sandbox"
                fork_rid = "ut_oc_fork"
                test_ch_dir = core_paths.resolve_runtime_path(f"chapters/{test_rid}")
                fork_ch_dir = core_paths.resolve_runtime_path(f"chapters/{fork_rid}")

                # 1. 开启新自由周目
                st, archived = ss_core.create_new_run(
                    run_id=test_rid,
                    protagonist="雷恩",
                    birth_year=408,
                    start_year=420,
                    start_month=5,
                    region="中央大陆·阿斯拉王国",
                    location="王都阿尔斯南街",
                    race_origin="人族·流浪见习剑士",
                    flaw="左肩旧伤遇阴雨酸痛",
                    game_mode="free",
                    canon_chapter_id=0,
                )
                self.assertEqual(st["protagonist"]["age"], 12)
                self.assertEqual(ss_core.get_active_run_id(), test_rid)

                # 2. 写入合规测试章节并通过 CLI commit 提交（含新增目标、资金、NPC阶段更新）
                ch_file = os.path.join(test_ch_dir, "第001话_雨夜酒馆的青铜徽章.md")
                body_para = (
                    "雨点砸在阿尔斯王都南街的石板路上，我摸了摸口袋里那枚刻着『青铜双狼』纹章的旧铁牌，左肩的旧伤又开始隐隐发酸。\n\n"
                    "「喂，小子，这种天气还敢独自往黑巷里钻，不怕被巡夜卫兵当成贼抓起来吗？」酒馆老板老巴克一边擦着木杯一边沉声问道。\n\n"
                    "『不能把信件交给阿斯拉商会的人，至少在确认雇主身份之前绝不能露底。』我压低帽檐，指尖不动声色地抵住了腰间短剑的木柄。\n\n"
                    "「只是找个避雨的地方喝口热汤罢了，老板，给我来一碗黑麦浓汤和半块黑面包。」我放下一枚铁币，听见屋檐外的风声卷过长街。\n\n"
                )
                with open(ch_file, "w", encoding="utf-8") as f:
                    f.write("# 第001话 · 雨夜酒馆的青铜徽章（甲龙历 420 年 5 月 · 阿尔斯南街）\n\n" + body_para * 5)

                cmd = [
                    sys.executable,
                    os.path.join(SCRIPTS_DIR, "turn_helper.py"),
                    "commit",
                    ch_file,
                    "--min-words",
                    "200",
                    "--mana",
                    "80",
                    "--currency",
                    "阿斯拉银币 3 枚",
                    "--add-item",
                    "青铜双狼铁牌",
                    "--goal-add",
                    "将密信安全送达伯雷亚斯家",
                    "--npc-update",
                    "老巴克:戒备:酒馆线人:南街酒馆",
                    "--npc-know",
                    "老巴克:知道雷恩独自来到南街避雨",
                    "--npc-unaware",
                    "老巴克:尚不知雷恩怀中藏着给伯雷亚斯家的密信",
                    "--summary",
                    "雷恩在雨夜潜入阿尔斯南街酒馆，隐藏密信身份试探老巴克。",
                    "--cliffhanger",
                    "酒馆木门突然被推开，两名佩着银徽的骑士跨步而入。",
                    "--json",
                ]
                r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", cwd=ROOT_DIR, env=sub_env)
                self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
                payload = json.loads(r.stdout)
                self.assertTrue(payload["committed"])
                self.assertEqual(payload["turn"], 1)

                # 3. 验证 set 命令轻量直改模式、伤势与魔力
                r_set = subprocess.run(
                    [
                        sys.executable,
                        os.path.join(SCRIPTS_DIR, "turn_helper.py"),
                        "set",
                        "--injury-add",
                        "左臂擦伤",
                        "--mana",
                        "40",
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    cwd=ROOT_DIR,
                    env=sub_env,
                )
                self.assertEqual(r_set.returncode, 0, r_set.stderr)
                st_after_set = json.loads(r_set.stdout)["state"]
                self.assertIn("左臂擦伤", st_after_set["status"]["injuries"])
                self.assertEqual(st_after_set["status"]["mana_pct"], 40)

                # 4. 验证 recall 能跨周目精准捞回刚写的「青铜双狼」伏笔
                rec = recall_core.recall_in_run("青铜双狼", run_id=test_rid)
                self.assertEqual(rec["matched_chapters"], 1)

                # 5. 验证 free 模式导演台本带入上话收尾、信息差红牌、目标、伤病警戒与世界时钟
                r_prep = subprocess.run(
                    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "prepare", "--free", "--compact", "--json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    cwd=ROOT_DIR,
                    env=sub_env,
                )
                self.assertEqual(r_prep.returncode, 0, r_prep.stderr)
                prep_j = json.loads(r_prep.stdout)
                self.assertEqual(prep_j["continuity"]["last_turn"], 1)
                self.assertIn("酒馆木门突然被推开", prep_j["continuity"]["cliffhanger"])
                self.assertTrue(any(g["name"] == "老巴克" and g["unaware_of"] for g in prep_j["npc_knowledge_guards"]))
                self.assertTrue(any("左臂擦伤" in a for a in prep_j["status_alerts"]))
                self.assertEqual(prep_j["world_pulse"]["year"], 420)

                # 6. 验证 fork 平行世界线分叉（父档零污染）
                fk = ss_core.fork_run(fork_rid, new_mode="free", butterfly="在酒馆当场向银徽骑士摊牌", switch=False)
                self.assertEqual(fk["parent_run_id"], test_rid)
                self.assertEqual(fk["copied_chapters"], 1)
                self.assertEqual(ss_core.get_active_run_id(), test_rid)
                self.assertTrue(os.path.exists(os.path.join(fork_ch_dir, "第001话_雨夜酒馆的青铜徽章.md")))

                # 7. 验证 timeskip --apply 原子推进，再用 rollback 一键悔棋回到快进前
                ts = wc_core.plan_timeskip(to_year=422, to_month=3, location="夏利亚郊外", apply=True)
                self.assertEqual(ts["new_age"], 14)
                rb1 = ss_core.rollback_run()
                self.assertEqual(rb1["state"]["time_location"]["year"], 420)
                # 继续回滚到第 0 轮，验证第 001 话被安全移至 _reverted/ 而非删除
                rb2 = ss_core.rollback_run(to_turn=0)
                self.assertEqual(rb2["to_turn"], 0)
                self.assertEqual(len(rb2["reverted_files"]), 1)
                self.assertTrue(os.path.exists(os.path.join(test_ch_dir, "_reverted", "第001话_雨夜酒馆的青铜徽章.md")))


class TestGameplayEngineRound2(unittest.TestCase):
    """第2轮架构回归：出场识别去噪提速、伤势/优势检定、上下文信息差质检、12角色时空雷达与导演台本伏笔"""

    def test_cast_detection_filters_superd_tribe_in_ch001(self):
        ch001 = os.path.join(ROOT_DIR, "chapters", "sylphiette_canon", "第001话_翠色恶魔与山丘上的暖风.md")
        if os.path.exists(ch001):
            with open(ch001, "r", encoding="utf-8") as f:
                res = ch_core.detect_active_cast(f.read(), protagonist="希露菲叶特")
            active_names = [x["canonical_name"] for x in res["active"]]
            self.assertNotIn("瑞杰路德", active_names)
            self.assertIn("鲁迪乌斯", active_names)

    def test_dice_reads_injuries_and_advantage_modes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with core_paths.override_runtime_root(tmpdir):
                st, _ = ss_core.create_new_run(
                    run_id="dice_ut",
                    protagonist="雷恩",
                    birth_year=408,
                    start_year=420,
                    flaw="左肩旧伤遇阴雨酸痛",
                    game_mode="free",
                )
                ss_core.apply_state_patch(st, {"add_injuries": ["左臂骨折", "右颊擦伤"]})
                ss_core.save_run_state(st, render_current=True, set_active=True)

                r_adv = dice_core.perform_roll("突围斩击", dc=55, advantage="advantage", seed=42, use_state=True, log_to_run=True)
                self.assertEqual(r_adv["advantage"], "advantage")
                self.assertEqual(r_adv["raw_d100"], max(r_adv["rolls_pair"]))
                self.assertEqual(r_adv["net_mod"], -20)  # 骨折(-15) + 擦伤(-5)
                self.assertEqual(r_adv["turn"], 1)
                self.assertIn("左肩旧伤", r_adv["flaw_reminder"])

                r_dis = dice_core.perform_roll("强行施法", dc=55, advantage="disadvantage", seed=42, use_state=True, log_to_run=False)
                self.assertEqual(r_dis["raw_d100"], min(r_dis["rolls_pair"]))

    def test_context_aware_linter_catches_info_leak_and_year_jump(self):
        mock_state = schema_core.normalize_state({
            "meta": {"run_id": "lint_ctx", "turn": 5, "game_mode": "canon", "output_mode": "file"},
            "protagonist": {"name": "希露菲叶特", "birth_year": 407, "age": 16},
            "time_location": {"year": 423, "season": "冬"},
            "npcs": [
                {
                    "name": "扎诺巴",
                    "stage": "同行",
                    "relation": "友人",
                    "knows": [],
                    "unaware_of": ["尚不知菲兹即是女儿身希露菲叶特，也不知师父结婚对象正是菲兹前辈"],
                }
            ],
        })
        sample = (
            "# 第008话 · 失控测试（甲龙历 426 年冬 · 夏利亚）\n\n"
            "扎诺巴捧着陶瓷人偶大笑着开口：\n"
            "「哈哈，原来菲兹前辈就是女儿身希露菲叶特，真是太令人吃惊了！」\n"
        ) * 3
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as tf:
            tf.write(sample)
            path = tf.name
        try:
            rep = lint_core.lint_chapter_file(path, min_words=20, state=mock_state)
            self.assertGreater(rep["metrics"]["knowledge_leak_suspects"], 0)
            self.assertGreaterEqual(rep["metrics"]["state_alignment_warnings"], 2)
        finally:
            os.remove(path)

    def test_12_cast_presence_and_timeskip_range_age_and_due_threads(self):
        wc_core.clear_caches()
        self.assertFalse(wc_core.check_protagonist_presence("七星静香", 8)["in_scene"])
        self.assertIn("尚未召唤", wc_core.check_protagonist_presence("七星静香", 8)["protagonist_whereabouts"])
        self.assertFalse(wc_core.check_protagonist_presence("扎诺巴", 133)["in_scene"])
        self.assertIn("夏利亚", wc_core.check_protagonist_presence("扎诺巴", 133)["protagonist_whereabouts"])
        self.assertEqual(wc_core.age_npc_string("15~16岁", 2), "17~18岁")
        self.assertEqual(wc_core.age_npc_string("26岁", 3), "29岁")

        with tempfile.TemporaryDirectory() as tmpdir:
            with core_paths.override_runtime_root(tmpdir):
                st, _ = ss_core.create_new_run(
                    run_id="ts_ut",
                    protagonist="希露菲叶特",
                    birth_year=407,
                    start_year=423,
                    start_month=11,
                )
                st["npcs"].append({"name": "鲁迪乌斯", "age": "15~16岁", "stage": "死誓", "relation": "未婚夫"})
                ss_core.apply_state_patch(st, {"thread_adds": ["筹备披露宴|424|爱丽儿"]})
                ss_core.save_run_state(st, render_current=True, set_active=True)

                ts = wc_core.plan_timeskip(to_year=425, to_month=3, apply=True)
                self.assertEqual(ts["new_age"], 17)  # 407年4月生，425年3月仍满17周岁
                self.assertEqual(len(ts["due_threads"]), 1)
                reloaded = ss_core.load_run_state("ts_ut")
                self.assertEqual(reloaded["npcs"][0]["age"], "17~18岁")


class TestSearchAndRecallRound3(unittest.TestCase):
    """第3轮架构回归：world.db 源指纹新鲜度、FTS5 居中切片、单遍高亮、年份边界与双轨 recall 2.0"""

    def test_world_db_freshness_and_centered_lore_snippet(self):
        fresh = db_core.check_world_db_freshness()
        self.assertTrue(fresh["exists"])
        self.assertTrue(fresh["fresh"], f"world.db 应保持新鲜: {fresh}")
        hits = db_core.fts_search_lore([["王级治愈"], ["断肢", "左手"]], limit=3)
        self.assertTrue(hits)
        # 居中切片必须真实包含命中关键词，而不是只截标题头部
        self.assertTrue(any(("王级" in h["snippet"] or "治愈" in h["snippet"]) and h.get("matched_line") for h in hits))

    def test_single_pass_highlight_and_case_insensitive_novel_search(self):
        from core import text_utils as tu
        import query_novel as qn
        import query_lore as ql

        hl = tu.highlight_single_pass("希露菲叶特与希露菲对视", ["希露菲", "希露菲叶特", "露菲"])
        self.assertEqual(hl, "【希露菲叶特】与【希露菲】对视")
        self.assertNotIn("【【", hl)

        # 英文小写查 "dead end" 必须大小写不敏感命中
        res, _ = qn.search_novel("dead end", scope="web", limit=2)
        self.assertTrue(res, "小写 dead end 检索应命中正传")

        # 查甲龙历元年(1)不得误命中 401年/421年
        tl1 = ql.query_timeline("1")
        for ev in tl1["events"]:
            if ev["file"].startswith("02_"):
                self.assertNotRegex(ev["snippet"], r"^甲龙历\s*421\s*年$")

    def test_recall_v2_structured_memory_turn_range_and_dialogue_filter(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with core_paths.override_runtime_root(tmpdir):
                st, _ = ss_core.create_new_run(
                    run_id="rec_v2",
                    protagonist="希露菲叶特",
                    birth_year=407,
                    start_year=423,
                )
                ss_core.apply_state_patch(st, {
                    "thread_adds": ["翠绿屋顶誓言|425|鲁迪乌斯|绝不再消失"],
                    "npc_knows": ["爱丽儿:知晓翠绿屋顶新居的购置细节"],
                })
                ss_core.save_run_state(st, render_current=True, set_active=True)
                ch_dir = core_paths.resolve_runtime_path("chapters/rec_v2")
                with open(os.path.join(ch_dir, "第001话_序幕.md"), "w", encoding="utf-8") as f:
                    f.write("# 第001话 · 序幕\n\n旁白里提到了翠绿屋顶。\n")
                with open(os.path.join(ch_dir, "第002话_约定.md"), "w", encoding="utf-8") as f:
                    f.write("# 第002话 · 约定\n\n「这座翠绿屋顶的新家，以后就是我们的港湾了。」\n")

                r_all = recall_core.recall_in_run("翠绿屋顶", run_id="rec_v2")
                self.assertGreaterEqual(len(r_all["state_hits"]), 2)
                self.assertEqual(r_all["matched_chapters"], 2)

                r_dlg = recall_core.recall_in_run("翠绿屋顶", run_id="rec_v2", dialogue_only=True)
                self.assertEqual(r_dlg["matched_chapters"], 1)
                self.assertEqual(r_dlg["matches"][0]["turn"], 2)

                r_rng = recall_core.recall_in_run("翠绿屋顶", run_id="rec_v2", from_turn=2, to_turn=2)
                self.assertEqual(r_rng["total_chapters_scanned"], 1)
                self.assertEqual(r_rng["matched_chapters"], 1)


class TestModularCLIRound4(unittest.TestCase):
    """第4轮架构回归：commit --autofix、threads 管理、doctor 自愈修复与 CLI export 导出"""

    def test_commit_autofix_threads_doctor_and_export_in_sandbox(self):
        with tempfile.TemporaryDirectory() as sandbox:
            sub_env = dict(os.environ)
            sub_env["MT_RUNTIME_DIR"] = sandbox

            with core_paths.override_runtime_root(sandbox):
                # 1. 开新周目（验证 start 自动同步生成 reader/index.html）
                r_start = subprocess.run(
                    [
                        sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"),
                        "start", "--run-id", "r4_run", "--protagonist", "希露菲叶特",
                        "--birth-year", "407", "--year", "423", "--month", "11", "--mode", "free", "--json",
                    ],
                    capture_output=True, text=True, encoding="utf-8", cwd=ROOT_DIR, env=sub_env,
                )
                self.assertEqual(r_start.returncode, 0, r_start.stderr)
                self.assertTrue(os.path.exists(os.path.join(sandbox, "reader", "index.html")))

                # 2. 写含双引号与异译名「札诺巴」的草稿，用 commit --autofix 一键修好并落盘
                ch_path = os.path.join(sandbox, "chapters", "r4_run", "第001话_冬夜密谈.md")
                draft = (
                    "# 第001话 · 冬夜密谈（甲龙历 423 年 11 月 · 夏利亚）\n\n"
                    '我推开宅邸大门，看见札诺巴与路克站在庭院里。\n'
                    '“菲兹前辈，今晚风雪真大啊。”\n'
                    '『不能露出破绽，必须先核对明天的安排。』\n'
                ) * 6
                with open(ch_path, "w", encoding="utf-8") as f:
                    f.write(draft)

                r_com = subprocess.run(
                    [
                        sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"),
                        "commit", ch_path, "--autofix", "--min-words", "80",
                        "--thread-add", "核对披露宴宾客名单|424|爱丽儿,卢克|务必保密",
                        "--summary", "冬夜与众人碰头。", "--json",
                    ],
                    capture_output=True, text=True, encoding="utf-8", cwd=ROOT_DIR, env=sub_env,
                )
                self.assertEqual(r_com.returncode, 0, r_com.stderr + r_com.stdout)
                com_j = json.loads(r_com.stdout)
                self.assertTrue(com_j["committed"])
                self.assertTrue(com_j["autofix"]["changed"])
                with open(ch_path, "r", encoding="utf-8") as f:
                    fixed_txt = f.read()
                self.assertIn("扎诺巴", fixed_txt)
                self.assertIn("卢克", fixed_txt)
                self.assertNotIn("“", fixed_txt)

                # 3. 验证 threads list / add / resolve CLI
                r_th_add = subprocess.run(
                    [
                        sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"),
                        "threads", "add", "追查父母失踪下落", "--due-year", "425", "--npcs", "鲁迪乌斯", "--no-reader", "--json",
                    ],
                    capture_output=True, text=True, encoding="utf-8", cwd=ROOT_DIR, env=sub_env,
                )
                self.assertEqual(r_th_add.returncode, 0, r_th_add.stderr)
                r_th_res = subprocess.run(
                    [
                        sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"),
                        "threads", "resolve", "TH-001", "--no-reader", "--json",
                    ],
                    capture_output=True, text=True, encoding="utf-8", cwd=ROOT_DIR, env=sub_env,
                )
                self.assertEqual(r_th_res.returncode, 0, r_th_res.stderr)
                th_list = json.loads(r_th_res.stdout)["threads"]
                self.assertEqual(th_list[0]["status"], "resolved")
                self.assertEqual(th_list[1]["status"], "open")

                # 4. 验证 doctor --local-only --fix 能检测并净化 state.json 里的旧译名
                st = ss_core.load_run_state("r4_run")
                st["recent_summary"] = "与札诺巴和路克会面。"
                ss_core.save_run_state(st, render_current=True, set_active=True)

                r_doc = subprocess.run(
                    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "doctor", "--local-only", "--fix", "--json"],
                    capture_output=True, text=True, encoding="utf-8", cwd=ROOT_DIR, env=sub_env,
                )
                self.assertEqual(r_doc.returncode, 0, r_doc.stderr)
                doc_j = json.loads(r_doc.stdout)
                self.assertEqual(doc_j["status"], "FIXED")
                st_clean = ss_core.load_run_state("r4_run")
                self.assertIn("扎诺巴", st_clean["recent_summary"])
                self.assertIn("卢克", st_clean["recent_summary"])

                # 5. 验证 CLI export 导出整本 Markdown 与 TXT
                r_exp = subprocess.run(
                    [sys.executable, os.path.join(SCRIPTS_DIR, "turn_helper.py"), "export", "--format", "txt", "--json"],
                    capture_output=True, text=True, encoding="utf-8", cwd=ROOT_DIR, env=sub_env,
                )
                self.assertEqual(r_exp.returncode, 0, r_exp.stderr)
                exp_j = json.loads(r_exp.stdout)
                self.assertTrue(os.path.exists(exp_j["output"]))
                self.assertEqual(exp_j["chapters"], 1)


class TestReaderAndHealthRound5(unittest.TestCase):
    """第5轮架构回归：模块化阅读馆资产打包 v6.0（伏笔/检定联动/百科浏览/零残留占位符）"""

    def test_modular_reader_v6_build_in_sandbox(self):
        with tempfile.TemporaryDirectory() as sandbox:
            with core_paths.override_runtime_root(sandbox):
                st, _ = ss_core.create_new_run(
                    run_id="rdr_v6",
                    protagonist="希露菲叶特",
                    birth_year=407,
                    start_year=423,
                )
                ss_core.apply_state_patch(st, {"thread_adds": ["披露宴公开真身|424|爱丽儿,鲁迪乌斯"]})
                ss_core.save_run_state(st, render_current=True, set_active=True)
                dice_core.perform_roll("庭院演示", dc=45, seed=9, use_state=True, log_to_run=True)

                ch_path = os.path.join(sandbox, "chapters", "rdr_v6", "第001话_冬日清晨.md")
                with open(ch_path, "w", encoding="utf-8") as f:
                    f.write("# 第001话 · 冬日清晨（甲龙历 423 年冬 · 夏利亚）\n\n雪落在了翠绿的屋顶上。\n")

                info = reader_core.build_reader_app()
                self.assertEqual(info["version"], "7.0")
                self.assertEqual(info["glossary_count"], 64)
                with open(info["output"], "r", encoding="utf-8") as f:
                    html = f.read()
                for ph in ("__READER_CSS__", "__READER_JS__", "__APP_DATA_JSON__"):
                    self.assertNotIn(ph, html)
                self.assertIn("openGlossaryBrowser", html)
                self.assertIn("jumpToSearchHit", html)
                self.assertIn("披露宴公开真身", html)
                self.assertIn("庭院演示", html)


if __name__ == "__main__":
    unittest.main()
