# 《无职转生：人生模拟器》玩家指南

> 『即使在这个残酷而真实的世界里，我也想认真地活下去。』

基于《无职转生》正传（Web 版 24 卷 283 话）、外传与《蛇足篇》（8 分支 162 篇）的引擎化硬核文字人生模拟器。确定性逻辑（状态机、真随机检定、NPC 信息差、世界时钟、写后体检与周目记忆检索）全部由本地 Python 引擎接管，AI 专注第一人称轻小说级叙事与角色演绎。

## 快速开始
- **继续当前周目**：直接发送你的行动，或发送 `1` / `/canon` 顺应正史推进；
- **开启全新周目**：发送 `/start`，选择 **降生时代 → 出身 → 不可逆缺陷特质**，或直接指定原著角色降生（旧周目自动归档不丢档）；
- **沉浸阅读连载与仪表盘**：双击打开 [reader/index.html](file:///e:/无职转生/reader/index.html)（零依赖离线单页，每次落盘自动刷新，支持羊皮纸/暗夜/宣纸三主题、全文搜索、角色状态面板、NPC 信息差卡片与带防剧透开关的世界时钟）。

## 常用指令

| 指令 | 变体 | 作用 |
|---|---|---|
| `/start` | `/开局` | 建卡向导或指定角色开启新周目（自动归档旧周目） |
| `/status` | `/状态` | 由状态机精准渲染动态状态锚点卡 2.0 与字数统计 |
| `/runs` | — | 查看全部历史周目与命名快照槽位 |
| `/save [名称]` | `/存档` | 同步状态并生成 JSON + MD 双格式快照到 `saves/slots/` |
| `/load [名称]` | `/读档` | 无损切换历史周目或任意快照（切换前自动备份当前档） |
| `/fork [新分支名]` | `/分叉` | 从当前或指定历史话号克隆平行 IF 世界线，父周目零污染 |
| `/rollback` | `/悔棋` | 一键回退至上一状态点，撤回章节安全移入 `_reverted/` 不丢字 |
| `/roll [项目] [DC]` | `/检定` | 真随机 D100 + 四维修正（自动读取当前伤病与魔力负荷） |
| `/recall [关键词]` | — | 检索本周目已写章节，毫秒级回溯早年伏笔与对话 |
| `/canon` | `/顺应正史` `/原史同调` | 顺应正史见证者模式（`canon` 模式下选项 1 恒定绑定） |
| `/sync [对象]` | `/校准` | 核查并校准角色设定、年份、译名或文风格式（支持 `lint --fix` 秒修） |
| `/file` / `/chat` | — | 切换正文写入 `chapters/` 文件（默认，防截断）或聊天框直出 |

## v7.0 核心架构亮点
- **清晰分层与模块解耦（`scripts/core/`）**：核心检索下沉为 `corpus_search` 与 `lore_search`（零反向依赖顶层 CLI）；原状态存储拆分为 `storage`、`state_patch`、`save_codec` 与 `state_store` 门面；`turn_helper.py` 瘦身为 270 行纯路由入口（子命令逻辑归入 `cli_handlers`），原子写盘采用唯一临时文件与 Windows 锁重试；可变数据支持 `MT_RUNTIME_DIR` 沙箱隔离。
- **对称检定、导演台本与 13 主角预设（`dice` / `director` / `presets` / `analytics`）**：`dice` 补全自动对称流派生克表，严格保证大成功/大失败与 `success` 契约一致并支持 `--apply-mana` 自动扣魔；`prepare` 精准隔离本待写回合检定，新增蝴蝶效应涟漪顾问、人神暗线雷达与战力/缺陷短卡；`start --preset <角色>` 基于 `data/protagonist_presets.json` 一键生成原著主角开局（含初始 NPC 与信息差）；`commit` 自动记录结构化回合差分 `delta`，新增 `diff` 与 `stats` 遥测命令。
- **周目增量 FTS5 记忆与 mtime 缓存治理（`run_index` / `recall` / `world.db`）**：每个周目在 `saves/runs/<run_id>/memory.db` 自动维护按 mtime/size 增量同步的 FTS5 索引，`recall` 毫秒级直筛候选章并联合检索 `rolls.jsonl` 与随身物；`world.db` v7.0 指纹纳入全部核心配置 JSON，进程内缓存全员 mtime 感知失效。
- **上下文质检 2.0 与自愈诊断（`linter` / `style_rules` / `doctor`）**：`style_rules.json` 扩充至 10 条正史禁错红线与说话人归因防漂移规则；`linter` 补齐纪年倒退、主语感知对白归因、旁白信息差剧透、开篇复读上话与失败检定遵循检查，新增 `lint --all` 全周目批量体检；`doctor --fix` 同步巡检修复 `memory.db` 与主角预设完整性。
- **离线阅读馆 v7.0（[reader/index.html](file:///e:/无职转生/reader/index.html)）**：修复角色百科搜索打断中文 IME 输入法的 DOM 重绘问题，全文搜索新增 160ms 防抖与单话多段命中直跳，新增平行世界线族谱树、章节状态变动 `Δ` 徽章、名场面收藏 JSON 导入导出与 `?` 快捷键浮层。

## 目录结构

| 路径 | 作用 |
|---|---|
| [AGENTS.md](file:///e:/无职转生/AGENTS.md) | 唯一常驻规则（精简至 ~4.2 KB） |
| [INDEX.md](file:///e:/无职转生/INDEX.md) | 意图路由表与完整 CLI 速查 |
| `knowledge/_cards/` | 10 张场景卡（单一真相源，零重复） |
| `knowledge/01~08` | 8 卷世界观设定与 64 位角色声音指纹 |
| `data/` | 结构化角色库 `characters.json`、全卷元数据 `canon_timeline.json`、双视角表 `dual_pov.json`、世界时钟 `world_events.json`、译名规则 `style_rules.json`、FTS5 索引 `world.db` |
| `corpus/` | 319 万字原著一手语料（正传 283 话 + 外传特典 162 篇） |
| `scripts/` & `scripts/core/` | 回合引擎 `turn_helper.py`、检索 CLI、核心引擎包（状态机/掷骰/体检/时钟/FTS5/阅读馆） |
| `saves/runs/<run_id>/` | 周目权威状态机 `state.json` + 剧情账本 `episodes.jsonl` + 掷骰日志 `rolls.jsonl`（自动渲染 `saves/current.md`） |
| `chapters/<run_id>/` | 按周目隔离存放的每话小说正文 |
| [reader/index.html](file:///e:/无职转生/reader/index.html) | 本地沉浸轻小说阅读馆与冒险仪表盘（双击即开） |
| `tests/` | 引擎自动化单元测试与全生命周期回归套件 |

## AI 偏离时
直接说「校准」并说明问题，AI 会按 [recovery.md](file:///e:/无职转生/knowledge/_cards/recovery.md) 与 `turn_helper.py lint` / `status` 立即纠正。
