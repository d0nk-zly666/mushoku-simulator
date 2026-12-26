# 场景卡 · save_load（统一存档格式与 `/status` `/save` `/load`）

> 本卡定义全工作区**唯一的分层状态与存档协议**：机读真相源为 `saves/runs/<run_id>/state.json` + `episodes.jsonl`，由引擎自动原子渲染可读视图 `saves/current.md` 与 `saves/slots/*.md`（双格式 `.json` + `.md`）。**禁止手工搬移或手改覆盖存档文件**，一律通过 `turn_helper.py` 执行。

## 一、`/status` 与 `/runs`
- `/status`：运行 `python scripts/turn_helper.py status`，直接输出引擎精确渲染的**状态锚点卡 2.0** 与周目累计字数进度。
- `/runs`：运行 `python scripts/turn_helper.py runs`，查看全部历史周目与快照槽位。

## 二、`/save [名称]`
运行 `python scripts/turn_helper.py save [名称]`：
- 原子同步 `state.json` 与 `saves/current.md`，并在 `saves/slots/` 下同时生成 `.json` + `.md` 命名快照；
- 在聊天框回显简洁存档摘要即可。

## 三、唯一标准存档格式（YAML Frontmatter + 结构化正文）

```markdown
---
run_id: sylphiette_canon
turn: 19
game_mode: canon          # canon（顺应正史） | free（自由偏离）
output_mode: file         # file（chapters/写盘） | chat（聊天框直出）
protagonist: 希露菲叶特
birth_year: 407
current_year: 423
age: 16
canon_chapter_id: 101     # Web 正传 manifest 真实 id（无对应原著填 0）
canon_coverage: done      # done（下轮演 id+1） | half（继续演本话） | interlude（停在空白插曲）
chapter_dir: chapters/sylphiette_canon
last_chapter: chapters/sylphiette_canon/第019话_被诅咒的新居与自动人偶之夜.md
---

# 存档状态：[周目名]（第 X 轮）

- **纪年与年龄**：甲龙历 xxx 年 x 月（季节） ｜ 主角 xx 岁
- **当前位置**：大陆 ＞ 国家/领地 ＞ 具体地点
- **身份与缺陷**：姓名 ｜ 种族/出身 ｜ 阶层 ｜ 缺陷特质
- **身心状态**：健康度 ｜ 心智/创伤 ｜ 魔力存量(%)
- **战力位阶**：剑术 ｜ 魔术 ｜ 斗气 ｜ 特殊能力
- **关键随身物**：核心物品清单
- **当前目标**：短期目标与待办
- **世界线节点**：当前对应原著进度或自由分支位置
- **正史偏离点**：无（或已造成的蝴蝶效应）

## 核心羁绊与认知范围
- 角色名 (年龄): 关系/阶段 ｜ 位置与当前认知

## 近期剧情摘要
（3~5 句，写清上一话结尾停驻的具体画面与未完对话）

## 关键事件日志
（按时间倒序，每条一行，最多保留 30 条，更早的合并为一句概括）
- 甲龙历 xxx 年 x 月：事件
```

## 四、`/load [名称]`、`/fork` 平行世界线与 `/rollback` 一键悔棋
- **无参数 `/load`**：运行 `python scripts/turn_helper.py status` 继续当前周目；
- **带名称 `/load [名称]`**：运行 `python scripts/turn_helper.py load "<名称>"`（自动备份当前档后无损切换并渲染新状态卡）；
- **平行世界线分叉 `/fork <新分支名>`**：运行 `python scripts/turn_helper.py fork "<新run_id>" --mode free --butterfly "<分叉点说明>"`（可选 `--from-turn N`），从任意节点克隆独立 IF 分支，父档 0 污染；
- **一键悔棋 `/rollback`**：运行 `python scripts/turn_helper.py rollback [--to-turn N]`，原子回退状态机与账本，被撤回章节安全移入 `chapters/<run_id>/_reverted/` 绝不丢字；
- **轻量直改 `set`**：切换 `/canon`/`/free`、`/file`/`/chat` 或调整目标/伏笔/资金/伤势/NPC 信息差时，一律用 `python scripts/turn_helper.py set ...`，严禁手改存档文件；
- **伏笔追踪 `threads` & 运行态自愈 `doctor`**：用 `turn_helper.py threads [list|add|resolve]` 追踪长线伏笔与到期承诺；若怀疑存档、账本或索引漂移，运行 `turn_helper.py doctor --fix` 一键无损校准。

读档后用简短衔接进入局面，附状态卡与行动选项；涉及正史节点转 `canon_guard.md`。
