# -*- coding: utf-8 -*-
"""
全 24 卷时空元数据、世界时钟事件表与全景双视角映射编译器 (core/timeline_builder.py)
====================================================================
生成/维护三份权威数据：
1. data/canon_timeline.json : 283 话正传逐话年份、季节、大区、默认 POV 与节奏建议；
2. data/world_events.json   : 覆盖太古至甲龙历 505 年的结构化世界不可逆大事件；
3. data/dual_pov.json       : 覆盖第 1~24 卷的 50+ 组主线 ⇄ 附加篇/外传/特典精准伴随映射。
"""

import json
import os
from typing import Any, Dict, List

from .paths import (
    CANON_TIMELINE_FILE,
    DUAL_POV_FILE,
    GAIDEN_MANIFEST_FILE,
    WEB_MANIFEST_FILE,
    WORLD_EVENTS_FILE,
)

# 24 卷核心可选原著主角在场/去向矩阵（用于非鲁迪主角防瞬移穿帮预警）
# 状态值: "in_scene" 表示该卷主线在场；其他字符串说明其此刻实际所在舞台与事态
CAST_PRESENCE_BY_VOL: Dict[str, Dict[int, str]] = {
    "希露菲叶特": {
        1: "in_scene",
        2: "布耶纳村独自留守修行（鲁迪在罗亚町当家教，三年未返村）",
        3: "阿斯拉王都·银宫（大转移坠落王宫救下爱丽儿，化名守护术士菲兹）",
        4: "阿斯拉王都·银宫（贴身护卫爱丽儿应对政敌暗杀）",
        5: "赤龙上颚→拉诺亚王国夏利亚（护送流亡的爱丽儿突围北上入学）",
        6: "拉诺亚魔法大学（作为『无言的菲兹』就读并任学生会护卫）",
        7: "in_scene", 8: "in_scene", 9: "in_scene", 10: "in_scene", 11: "in_scene",
        12: "夏利亚·格雷拉特宅邸（身怀长女露西，留守家中等候鲁迪归来）",
        13: "夏利亚·格雷拉特宅邸（待产留守，与诺伦、爱夏共同持家）",
        14: "in_scene", 15: "in_scene", 16: "in_scene", 17: "in_scene", 18: "in_scene",
        19: "in_scene",
        20: "夏利亚·格雷拉特宅邸（留守照顾家人，鲁迪赴西隆处理政变）",
        21: "夏利亚·格雷拉特宅邸（留守家中，鲁迪与克里夫赴米里斯圣都）",
        22: "in_scene", 23: "夏利亚留守后方统筹（决战期守护格雷拉特家与孩子）", 24: "in_scene",
    },
    "艾莉丝": {
        1: "菲托亚领·罗亚町伯雷亚斯府（尚未结识鲁迪）",
        2: "in_scene", 3: "in_scene", 4: "in_scene", 5: "in_scene", 6: "in_scene",
        7: "中央大陆北方·剑之圣地（跟随剑神加尔与基列奴拼死闭关修剑）",
        8: "中央大陆北方·剑之圣地（与妮娜切磋成长，执念变强保护鲁迪）",
        9: "中央大陆北方·剑之圣地（继续修行剑神流奥义）",
        10: "中央大陆北方·剑之圣地（尚不知鲁迪已与希露菲成婚）",
        11: "中央大陆北方·剑之圣地（每日挥剑千次磨砺锋芒）",
        12: "中央大陆北方·剑之圣地（闭关修行中，不知贝卡利特战况）",
        13: "中央大陆北方·剑之圣地（与剑王级别对手实战突破）",
        14: "中央大陆北方·剑之圣地（即将击败妮娜晋升狂剑王）",
        15: "剑之圣地→收到鲁迪来信动身火速驰援夏利亚",
        16: "in_scene", 17: "in_scene", 18: "in_scene", 19: "in_scene", 20: "in_scene",
        21: "in_scene", 22: "in_scene", 23: "in_scene", 24: "in_scene",
    },
    "洛琪希": {
        1: "in_scene",
        2: "中央大陆·西隆王国王宫（担任帕克斯王子家庭教师）",
        3: "西隆离职→渡海赴魔大陆与艾莉娜丽洁、塔尔韩德组队寻找鲁迪一家",
        4: "魔大陆温恩港（与鲁迪擦肩而过，继续搜寻失踪者）",
        5: "魔大陆米格尔德村归乡→前往中央大陆探寻保罗线索",
        6: "经中央大陆前往贝卡利特大陆汇合保罗搜索团",
        7: "贝卡利特大陆·拉庞（随保罗搜索团攻略迷宫追查塞妮丝下落）",
        8: "贝卡利特大陆·转移迷宫（随队深入迷宫探索）",
        9: "贝卡利特大陆·转移迷宫（不慎触发转移陷阱被孤立困于深层绝境）",
        10: "贝卡利特大陆·转移迷宫深层（孤身苦撑魔物围攻，濒临极限）",
        11: "贝卡利特大陆·转移迷宫深层（等待救援的生死边缘）",
        12: "in_scene", 13: "in_scene", 14: "in_scene", 15: "in_scene", 16: "in_scene",
        17: "夏利亚·格雷拉特宅邸（魔术大学执教并留守家中）",
        18: "夏利亚留守（鲁迪携艾莉丝希露菲赴阿斯拉夺位）",
        19: "in_scene", 20: "in_scene",
        21: "夏利亚留守（魔法大学执教与照料家眷）",
        22: "in_scene", 23: "in_scene", 24: "in_scene",
    },
    "保罗": {
        1: "in_scene",
        2: "布耶纳村（任驻屯骑士照看塞妮丝与两幼女，未去罗亚町）",
        3: "米里斯大陆（大转移后携年幼诺伦于圣都建立菲托亚搜索团）",
        4: "米里斯大陆·圣都米里希昂（苦苦搜救妻儿，身心俱疲）",
        5: "in_scene",
        6: "贝卡利特大陆（率搜索团启程前往拉庞营救塞妮丝）",
        7: "贝卡利特大陆·拉庞（苦战转移迷宫寻找突破口）",
        8: "贝卡利特大陆·转移迷宫（筹措物资反复探索迷宫）",
        9: "贝卡利特大陆·转移迷宫（与洛琪希失散后焦急求援）",
        10: "贝卡利特大陆·拉庞（委托基斯向夏利亚的鲁迪寄出求救信）",
        11: "贝卡利特大陆·拉庞（等待儿子鲁迪驰援）",
        12: "in_scene", 13: "in_scene",
        14: "【正史已故】已于甲龙历425年转移迷宫九头龙一战中为护子壮烈牺牲",
        15: "【正史已故】", 16: "【正史已故】", 17: "【正史已故】", 18: "【正史已故】",
        19: "【正史已故】", 20: "【正史已故】", 21: "【正史已故】", 22: "【正史已故】",
        23: "【正史已故】", 24: "【正史已故】",
    },
    "瑞杰路德": {
        1: "魔大陆孤身流浪（试图洗刷斯佩路德族千年恶名）",
        2: "魔大陆孤身流浪",
        3: "in_scene", 4: "in_scene", 5: "in_scene", 6: "in_scene",
        7: "中央大陆各地游历（途中与保罗小队汇合受托照看诺伦与爱夏）",
        8: "护送诺伦与爱夏穿越大陆北上",
        9: "护送诺伦与爱夏穿行北方大地前往夏利亚",
        10: "即将护送诺伦与爱夏抵达夏利亚",
        11: "in_scene",
        12: "北方大地追查斯佩路德族幸存者与森林恶魔线索",
        13: "各地游历追寻族人踪迹", 14: "各地游历", 15: "各地游历", 16: "各地游历",
        17: "各地游历", 18: "各地游历", 19: "各地游历", 20: "各地游历", 21: "各地游历",
        22: "中央大陆东部·毕黑利尔斯佩路德隐居村（发现幸存族人但遭遇疫病）",
        23: "in_scene", 24: "in_scene",
    },
    "诺伦": {
        1: "布耶纳村婴幼儿期（412年初降生）",
        2: "布耶纳村幼年（与塞妮丝、保罗同住）",
        3: "米里斯大陆（大转移后随保罗流落圣都米里希昂）",
        4: "米里斯大陆·圣都米里希昂（与保罗相依为命）",
        5: "in_scene",
        6: "米里斯大陆→随保罗搜索团北上筹备营救",
        7: "中央大陆（由瑞杰路德受托护送与爱夏一同北上）",
        8: "中央大陆北上旅途（瑞杰路德护送中）",
        9: "中央大陆北方大地旅途（前往夏利亚）",
        10: "北方大地途中（即将抵达夏利亚）",
        11: "in_scene",
        12: "夏利亚·拉诺亚魔法大学学生宿舍（留守求学）",
        13: "夏利亚·拉诺亚魔法大学学生宿舍（留守等待父兄归来）",
        14: "in_scene", 15: "in_scene", 16: "in_scene",
        17: "夏利亚·魔法大学（任学生会成员，未赴阿斯拉）",
        18: "夏利亚·魔法大学留守",
        19: "in_scene",
        20: "夏利亚·魔法大学留守（任学生会长）",
        21: "夏利亚留守", 22: "in_scene", 23: "夏利亚留守后方", 24: "in_scene",
    },
    "爱夏": {
        1: "布耶纳村婴幼儿期（412年初降生）",
        2: "布耶纳村幼年（随母莉莉娅照料家务）",
        3: "西隆王国王宫（大转移后随母莉莉娅遭帕克斯囚禁）",
        4: "西隆王国王宫（与母被软禁于宫中）",
        5: "西隆王国王宫（软禁待援）",
        6: "in_scene",
        7: "中央大陆（由瑞杰路德护送与诺伦一同北上夏利亚）",
        8: "中央大陆北上旅途（瑞杰路德护送中）",
        9: "北方大地旅途（前往夏利亚）",
        10: "北方大地途中（即将抵达夏利亚）",
        11: "in_scene",
        12: "夏利亚·格雷拉特宅邸（天才女仆持家照料希露菲）",
        13: "夏利亚·格雷拉特宅邸（留守持家并打理宅务）",
        14: "in_scene", 15: "in_scene", 16: "in_scene",
        17: "夏利亚·格雷拉特宅邸（留守筹建卢多佣兵团前身）",
        18: "夏利亚留守（统筹宅邸与佣兵团后勤）",
        19: "in_scene",
        20: "夏利亚·卢多佣兵团总部（留守主持情报与后勤网）",
        21: "夏利亚·卢多佣兵团总部留守",
        22: "in_scene", 23: "夏利亚留守统筹后勤", 24: "in_scene",
    },
    "扎诺巴": {
        1: "中央大陆·西隆王国（第三王子，沉迷人偶制作）",
        2: "中央大陆·西隆王国（王宫内钻研工艺人偶）",
        3: "中央大陆·西隆王国", 4: "中央大陆·西隆王国", 5: "中央大陆·西隆王国",
        6: "in_scene",
        7: "in_scene", 8: "in_scene", 9: "in_scene", 10: "in_scene", 11: "in_scene",
        12: "夏利亚·拉诺亚魔法大学（留守人偶研究室教导茱莉）",
        13: "夏利亚·拉诺亚魔法大学（留守研究自动魔法人偶）",
        14: "in_scene", 15: "in_scene", 16: "in_scene",
        17: "夏利亚·魔法大学研究室（留守研制魔导铠零件）",
        18: "夏利亚留守（未随行阿斯拉）",
        19: "in_scene", 20: "in_scene",
        21: "夏利亚·人偶研究室留守（鲁迪赴米里斯期间坐镇工坊）",
        22: "in_scene", 23: "in_scene", 24: "in_scene",
    },
    "克里夫": {
        1: "米里斯大陆·圣都米里希昂（米里斯教团孤儿院长大）",
        2: "米里斯大陆·圣都米里希昂", 3: "米里斯大陆·圣都米里希昂",
        4: "米里斯大陆·圣都米里希昂（偶遇艾莉丝前夕）",
        5: "in_scene",
        6: "米里斯大陆→准备启程赴拉诺亚魔法大学深造",
        7: "in_scene", 8: "in_scene", 9: "in_scene", 10: "in_scene", 11: "in_scene",
        12: "夏利亚·魔法大学（留守研究缓解艾莉娜丽洁诅咒的魔道具）",
        13: "夏利亚·魔法大学（留守研究诅咒魔道具）",
        14: "in_scene", 15: "in_scene", 16: "in_scene",
        17: "夏利亚·魔法大学（留守改良防诅咒头饰与魔导铠魔石）",
        18: "夏利亚留守",
        19: "in_scene",
        20: "夏利亚留守（照料艾莉娜丽洁与幼子克莱夫）",
        21: "in_scene", 22: "in_scene", 23: "in_scene", 24: "in_scene",
    },
    "爱丽儿": {
        1: "阿斯拉王国王都阿尔斯·银宫（第二王女）",
        2: "阿斯拉王国王都阿尔斯·银宫（筹划王位班底）",
        3: "阿斯拉王都·银宫（大转移日遭魔物袭击被希露菲所救）",
        4: "阿斯拉王都·银宫（与第一王子及大流士派暗战）",
        5: "阿斯拉王都→赤龙上颚流亡北上拉诺亚",
        6: "拉诺亚魔法大学（任学生会长积蓄流亡势力）",
        7: "in_scene", 8: "in_scene", 9: "in_scene", 10: "in_scene", 11: "in_scene",
        12: "夏利亚·拉诺亚魔法大学学生会室（筹备返国夺嫡）",
        13: "夏利亚·拉诺亚魔法大学学生会室（暗中筹划阿斯拉返国）",
        14: "in_scene", 15: "in_scene", 16: "in_scene", 17: "in_scene", 18: "in_scene",
        19: "阿斯拉王国王都阿尔斯·银宫（已登基为阿斯拉女王处理朝政）",
        20: "阿斯拉王国王都阿尔斯（坐镇朝政）",
        21: "阿斯拉王国王都阿尔斯（女王执政）",
        22: "in_scene", 23: "阿斯拉王都坐镇后方统筹王国支援", 24: "in_scene",
    },
    "卢克": {
        1: "阿斯拉王国诺托斯家（菲列蒙次子，侍奉爱丽儿）",
        2: "阿斯拉王都（爱丽儿贴身骑士）",
        3: "阿斯拉王都·银宫（护卫爱丽儿结识菲兹）",
        4: "阿斯拉王都·银宫（与菲兹并肩抵御暗杀）",
        5: "阿斯拉王都→赤龙上颚护卫爱丽儿流亡拉诺亚",
        6: "拉诺亚魔法大学（爱丽儿护卫与学生会干事）",
        7: "in_scene", 8: "in_scene", 9: "in_scene", 10: "in_scene", 11: "in_scene",
        12: "夏利亚·魔法大学（随侍爱丽儿筹备返国）",
        13: "夏利亚·魔法大学（随侍爱丽儿）",
        14: "in_scene", 15: "in_scene", 16: "in_scene", 17: "in_scene", 18: "in_scene",
        19: "阿斯拉王都·银宫（任爱丽儿女王近卫大臣）",
        20: "阿斯拉王都（辅佐爱丽儿女王）",
        21: "阿斯拉王都（女王近臣）",
        22: "in_scene", 23: "阿斯拉王都坐镇护卫女王", 24: "in_scene",
    },
    "七星静香": {
        1: "【尚未召唤】仍在现代日本生活（甲龙历417年转移事件时才被召唤）",
        2: "【尚未召唤】仍在现代日本生活",
        3: "中央大陆（大转移当日被召唤至六面世界，得龙神奥尔斯帝德所救）",
        4: "中央大陆各地（随奥尔斯帝德同行游历）",
        5: "中央大陆各地（随龙神同行）",
        6: "in_scene",
        7: "in_scene", 8: "in_scene", 9: "in_scene", 10: "in_scene", 11: "in_scene",
        12: "夏利亚·魔法大学特别研究室（闭关钻研归乡召唤阵）",
        13: "夏利亚·魔法大学特别研究室（闭关研究召唤术式）",
        14: "in_scene", 15: "in_scene", 16: "in_scene",
        17: "夏利亚·魔法大学研究室（研究转移魔术与协助佩尔基乌斯）",
        18: "夏利亚/空中城塞（未参战阿斯拉政争）",
        19: "in_scene",
        20: "夏利亚/空中城塞（筹备长期休眠以待归乡契机）",
        21: "空中城塞混沌之城（准备时间冻结沉睡）",
        22: "in_scene", 23: "空中城塞混沌之城（时间冻结沉睡中）", 24: "in_scene",
    },
}


# 24 卷正传权威时空与舞台基准（对应原著正史编年史）
VOLUME_DEFAULTS: Dict[int, Dict[str, Any]] = {
    0: {"arc": "附录", "year_start": 407, "year_end": 481, "season": "—", "region": "六面世界", "location": "附录", "pov": "译者"},
    1: {"arc": "幼年期·布耶纳村", "year_start": 407, "year_end": 414, "season": "春~冬", "region": "中央大陆·阿斯拉王国·菲托亚领", "location": "布耶纳村", "pov": "鲁迪乌斯"},
    2: {"arc": "少年期·家庭教师篇", "year_start": 414, "year_end": 417, "season": "春~冬", "region": "中央大陆·阿斯拉王国·菲托亚领", "location": "罗亚町", "pov": "鲁迪乌斯"},
    3: {"arc": "少年期·魔大陆冒险者入门", "year_start": 417, "year_end": 418, "season": "冬~夏", "region": "魔大陆", "location": "荒原/利卡里斯镇", "pov": "鲁迪乌斯"},
    4: {"arc": "少年期·魔大陆南下与航海", "year_start": 418, "year_end": 419, "season": "秋~春", "region": "魔大陆→米里斯大陆", "location": "温恩港/大森林", "pov": "鲁迪乌斯"},
    5: {"arc": "少年期·米里斯重逢篇", "year_start": 419, "year_end": 419, "season": "夏~秋", "region": "米里斯大陆·米里斯神圣国", "location": "圣都米里希昂", "pov": "鲁迪乌斯"},
    6: {"arc": "少年期·西隆与归乡篇", "year_start": 419, "year_end": 420, "season": "冬~秋", "region": "中央大陆南部→菲托亚难民营", "location": "西隆王国/赤龙下颚/难民营", "pov": "鲁迪乌斯"},
    7: {"arc": "青少年期·拉诺亚入学篇", "year_start": 422, "year_end": 423, "season": "秋~春", "region": "中央大陆北方大地·拉诺亚王国", "location": "魔法都市夏利亚·拉诺亚魔法大学", "pov": "鲁迪乌斯"},
    8: {"arc": "青少年期·特别生掌握篇", "year_start": 423, "year_end": 423, "season": "春~秋", "region": "中央大陆北方大地·拉诺亚王国", "location": "拉诺亚魔法大学", "pov": "鲁迪乌斯"},
    9: {"arc": "青少年期·希露菲叶特篇", "year_start": 423, "year_end": 423, "season": "秋~冬", "region": "中央大陆北方大地·拉诺亚王国", "location": "魔法大学/雹之森", "pov": "鲁迪乌斯"},
    10: {"arc": "青少年期·新婚篇", "year_start": 423, "year_end": 424, "season": "冬~春", "region": "中央大陆北方大地·拉诺亚王国", "location": "夏利亚·格雷拉特宅邸", "pov": "鲁迪乌斯"},
    11: {"arc": "青少年期·妹篇", "year_start": 424, "year_end": 425, "season": "春~春", "region": "中央大陆北方大地·拉诺亚王国", "location": "夏利亚/魔法大学", "pov": "鲁迪乌斯"},
    12: {"arc": "青少年期·贝卡利特大陆篇", "year_start": 425, "year_end": 425, "season": "春~夏", "region": "贝卡利特大陆", "location": "拉庞与沙漠旅途", "pov": "鲁迪乌斯"},
    13: {"arc": "青少年期·转移迷宫篇", "year_start": 425, "year_end": 425, "season": "夏~秋", "region": "贝卡利特大陆", "location": "拉庞·转移迷宫", "pov": "鲁迪乌斯"},
    14: {"arc": "青年期·日常与婚礼篇", "year_start": 425, "year_end": 426, "season": "秋~春", "region": "中央大陆北方大地·拉诺亚王国", "location": "夏利亚·格雷拉特宅邸", "pov": "鲁迪乌斯"},
    15: {"arc": "青年期·空中城塞召唤篇", "year_start": 426, "year_end": 426, "season": "春~夏", "region": "北方大地/天界上空", "location": "空中城塞混沌之城/夏利亚", "pov": "鲁迪乌斯"},
    16: {"arc": "青年期·人神篇与龙神决斗", "year_start": 426, "year_end": 426, "season": "夏~秋", "region": "中央大陆北方大地", "location": "格雷拉特宅邸/夏利亚郊外断崖", "pov": "鲁迪乌斯"},
    17: {"arc": "青年期·王国前夜篇", "year_start": 426, "year_end": 427, "season": "秋~春", "region": "北方大地→阿斯拉边界", "location": "夏利亚/空中城塞/前往阿斯拉", "pov": "鲁迪乌斯"},
    18: {"arc": "青年期·阿斯拉王位争夺篇", "year_start": 427, "year_end": 427, "season": "春~夏", "region": "中央大陆·阿斯拉王国", "location": "王都阿尔斯·银宫", "pov": "鲁迪乌斯"},
    19: {"arc": "青年期·龙神部下与佣兵团篇", "year_start": 427, "year_end": 428, "season": "秋~春", "region": "中央大陆北方大地", "location": "夏利亚·卢多佣兵团", "pov": "鲁迪乌斯"},
    20: {"arc": "青年期·西隆政变与扎诺巴篇", "year_start": 428, "year_end": 428, "season": "春~秋", "region": "中央大陆纷争地带", "location": "西隆王国王都/卡隆要塞", "pov": "鲁迪乌斯"},
    21: {"arc": "青年期·米里斯与克里夫篇", "year_start": 428, "year_end": 429, "season": "冬~春", "region": "米里斯大陆·米里斯神圣国", "location": "圣都米里希昂·拉托雷亚宅", "pov": "鲁迪乌斯"},
    22: {"arc": "青年期·列强集结与组织篇", "year_start": 429, "year_end": 429, "season": "春~夏", "region": "魔大陆/北方大地/阿斯拉", "location": "阿托菲城/夏利亚", "pov": "鲁迪乌斯"},
    23: {"arc": "青年期·毕黑利尔最终决战篇", "year_start": 429, "year_end": 430, "season": "夏~秋", "region": "中央大陆东部·毕黑利尔王国", "location": "伊雷尔城/剑之圣地/斯佩路德村", "pov": "鲁迪乌斯"},
    24: {"arc": "完结篇·此生无悔", "year_start": 430, "year_end": 481, "season": "秋~冬", "region": "中央大陆北方大地/无之世界", "location": "夏利亚·格雷拉特宅邸", "pov": "鲁迪乌斯"},
}

# 精确逐话覆写（非鲁迪 POV、回忆时间倒流、关键年份节点）
CHAPTER_OVERRIDES: Dict[int, Dict[str, Any]] = {
    1: {"year_start": 407, "year_end": 407, "season": "春"},
    5: {"year_start": 410, "year_end": 412, "season": "春~秋", "location": "布耶纳村（洛琪希家教期）"},
    8: {"year_start": 412, "year_end": 412, "season": "夏", "location": "布耶纳村山丘"},
    12: {"year_start": 414, "year_end": 414, "season": "春", "location": "布耶纳村→罗亚町"},
    15: {"pov": "菲利普/基列奴", "year_start": 414, "year_end": 414},
    22: {"pov": "洛琪希/保罗/众人", "year_start": 417, "year_end": 418, "location": "菲托亚转移半年后各地"},
    40: {"pov": "洛琪希", "year_start": 418, "year_end": 418, "location": "温恩港"},
    48: {"pov": "保罗", "year_start": 417, "year_end": 419, "location": "米里希昂"},
    53: {"pov": "艾莉丝", "year_start": 419, "year_end": 419, "location": "米里希昂近郊"},
    55: {"pov": "洛琪希", "year_start": 419, "year_end": 419, "location": "魔大陆·米格尔德村"},
    64: {"year_start": 420, "year_end": 420, "location": "赤龙下颚（初遇龙神奥尔斯帝德）"},
    69: {"pov": "艾莉丝/基列奴", "year_start": 420, "year_end": 420, "location": "剑之圣地"},
    87: {"pov": "艾莉丝", "year_start": 423, "year_end": 423, "location": "剑之圣地"},
    88: {"pov": "希露菲叶特", "year_start": 412, "year_end": 417, "location": "布耶纳村（希露菲视角回忆）"},
    89: {"pov": "希露菲叶特", "year_start": 417, "year_end": 418, "location": "阿斯拉王宫·白百合花园"},
    90: {"pov": "希露菲叶特", "year_start": 418, "year_end": 419, "location": "阿斯拉王宫→赤龙上颚→夏利亚"},
    91: {"pov": "希露菲叶特", "year_start": 422, "year_end": 423, "location": "拉诺亚魔法大学（入学初日附加篇）"},
    92: {"pov": "希露菲叶特", "year_start": 423, "year_end": 423, "location": "拉诺亚魔法大学大图书馆"},
    99: {"year_start": 423, "year_end": 423, "season": "冬"},
    100: {"year_start": 423, "year_end": 423, "season": "冬"},
    101: {"year_start": 423, "year_end": 423, "season": "冬"},
    102: {"year_start": 423, "year_end": 424, "season": "冬"},
    103: {"year_start": 424, "year_end": 424, "season": "冬"},
    104: {"year_start": 424, "year_end": 424, "season": "冬"},
    112: {"pov": "扎诺巴/茱莉", "year_start": 424, "year_end": 424, "location": "魔法大学人偶研究室"},
    115: {"pov": "诺伦", "year_start": 424, "year_end": 424, "location": "拉诺亚魔法大学学生宿舍"},
    118: {"pov": "艾莉丝", "year_start": 425, "year_end": 425, "location": "剑之圣地"},
    142: {"pov": "艾莉丝", "year_start": 425, "year_end": 425, "location": "剑之圣地"},
    154: {"pov": "艾莉丝", "year_start": 426, "year_end": 426, "location": "剑之圣地（加冕狂剑王）"},
    164: {"year_start": 426, "year_end": 426, "location": "夏利亚宅邸地下室（老卢迪穿越示警）"},
    166: {"pov": "老卢迪(日记)", "year_start": 426, "year_end": 426, "location": "被粉碎的IF线日记"},
    167: {"pov": "老卢迪(日记)", "year_start": 426, "year_end": 426, "location": "被粉碎的IF线日记"},
    173: {"year_start": 426, "year_end": 426, "location": "夏利亚郊外（魔导铠MK-I迎战龙神）"},
    174: {"year_start": 426, "year_end": 426, "location": "夏利亚郊外（艾莉丝驰援）"},
    182: {"pov": "希露菲/洛琪希/艾莉丝", "year_start": 426, "year_end": 427, "location": "格雷拉特宅邸"},
    188: {"pov": "基列奴", "year_start": 427, "year_end": 427, "location": "前往阿斯拉途中"},
    204: {"pov": "爱夏/莉妮亚", "year_start": 427, "year_end": 428, "location": "卢多佣兵团"},
    229: {"pov": "帕克斯/群像", "year_start": 428, "year_end": 428, "location": "西隆→夏利亚"},
    230: {"pov": "诺伦/爱夏", "year_start": 428, "year_end": 428, "location": "夏利亚（15岁成人式）"},
    245: {"pov": "艾莉丝/神子", "year_start": 429, "year_end": 429, "location": "米里斯圣都"},
    251: {"pov": "鲁迪/众人", "year_start": 429, "year_end": 429, "location": "夏利亚"},
    280: {"pov": "历史学家", "year_start": 481, "year_end": 500, "location": "阿斯拉王国人物录"},
    281: {"year_start": 481, "year_end": 481, "location": "格雷拉特宅邸→无之世界"},
    282: {"pov": "再生之神子/阿奇托", "year_start": 500, "year_end": 530, "location": "阿斯拉王宫地下/召唤阵"},
}

# 世界时钟结构化大事件表（太古至甲龙历 505 年）
WORLD_EVENTS: List[Dict[str, Any]] = [
    {"id": "WE-001", "year": -100000, "season": "太古", "region": "六面世界", "title": "五界崩毁与龙族大迁徙", "impact": "伪人神挑拨神战致龙/魔/兽/海/天五界崩毁，初代龙神托孤拉普拉斯与奥尔斯帝德，残存生灵迁入人之世界。", "visibility": "神话史诗", "hitogami_related": True, "can_butterfly": False},
    {"id": "WE-002", "year": -7000, "season": "远古", "region": "巨大陆", "title": "第一次人魔大战", "impact": "初代魔界大帝奇希莉卡统帅五大魔王肆虐，初代勇者亚尔斯率七人同盟讨伐大帝。", "visibility": "全球", "hitogami_related": False, "can_butterfly": False},
    {"id": "WE-003", "year": -4200, "season": "远古", "region": "巨大陆", "title": "第二次人魔大战与巨大陆裂解", "impact": "魔龙王拉普拉斯与斗神巴迪冈迪死战，轰碎巨大陆中央形成林古斯海，六大陆格局成型。", "visibility": "全球", "hitogami_related": True, "can_butterfly": False},
    {"id": "WE-004", "year": 1, "season": "春", "region": "中央大陆", "title": "拉普拉斯战役终结 · 甲龙历元年确立", "impact": "三英雄（甲龙王佩尔基乌斯、北神卡尔曼、黄金骑士阿鲁曼菲/乌鲁佩）讨伐魔神拉普拉斯，斯佩路德族遭魔枪诅咒背负千年恶名。", "visibility": "全球", "hitogami_related": True, "can_butterfly": False},
    {"id": "WE-005", "year": 330, "season": "未知", "region": "中央大陆", "title": "第100代龙神奥尔斯帝德降临轮回起点", "impact": "奥尔斯帝德每隔200年重启时间轮回的锚点开启，暗中搜寻拉普拉斯因子与人神使徒。", "visibility": "绝对隐秘", "hitogami_related": True, "can_butterfly": False},
    {"id": "WE-006", "year": 400, "season": "全年", "region": "中央大陆·阿斯拉王国", "title": "黑狼之牙解散与保罗隐居布耶纳村", "impact": "S级小队黑狼之牙分道扬镳，保罗携塞妮丝退隐任布耶纳村驻屯骑士，艾莉娜丽洁/基斯/塔尔韩德/基列奴各自飘零。", "visibility": "区域", "hitogami_related": False, "can_butterfly": True},
    {"id": "WE-007", "year": 407, "season": "春", "region": "中央大陆·菲托亚领", "title": "鲁迪乌斯与希露菲叶特降生", "impact": "甲龙历407年鲁迪乌斯与希露菲叶特（4月）同岁降生于布耶纳村；同年艾莉丝（405年生）在罗亚町显露狂犬脾性。", "visibility": "局部", "hitogami_related": False, "can_butterfly": True},
    {"id": "WE-008", "year": 410, "season": "春", "region": "中央大陆·菲托亚领", "title": "洛琪希受聘成为布耶纳村家庭教师", "impact": "水圣级魔术师洛琪希赴布耶纳村执教两年（410~412年），并在毕业考见证鲁迪晋升水圣级。", "visibility": "局部", "hitogami_related": False, "can_butterfly": True},
    {"id": "WE-009", "year": 412, "season": "初春", "region": "中央大陆·菲托亚领", "title": "诺伦与爱夏出生；鲁迪与希露菲结为挚友", "impact": "塞妮丝诞下诺伦、莉莉娅诞下爱夏（均生于412年初）；同年夏鲁迪与希露菲在山丘结识并传授无咏唱魔术。", "visibility": "局部", "hitogami_related": False, "can_butterfly": True},
    {"id": "WE-010", "year": 414, "season": "春", "region": "中央大陆·菲托亚领", "title": "鲁迪赴罗亚町任伯雷亚斯家家庭教师", "impact": "保罗强制分离鲁迪与希露菲，鲁迪前往罗亚町教导艾莉丝三年（414~417年），期间从未返回布耶纳村。", "visibility": "区域", "hitogami_related": False, "can_butterfly": True},
    {"id": "WE-011", "year": 417, "season": "冬", "region": "中央大陆·阿斯拉王国·菲托亚领", "title": "【不可逆大灾变】菲托亚领特大转移事件", "impact": "天顶红球引发时空反冲，整片菲托亚领十余万人被随机抛散至世界各地；希露菲坠落阿斯拉王宫救下爱丽儿发色转白；鲁迪与艾莉丝坠落魔大陆遇瑞杰路德；塞妮丝失踪于贝卡利特转移迷宫。", "visibility": "全球震动", "hitogami_related": True, "can_butterfly": False},
    {"id": "WE-012", "year": 418, "season": "春~冬", "region": "魔大陆 / 阿斯拉王都", "title": "死路小队崛起 & 阿斯拉王宫暗杀潮", "impact": "魔大陆『Dead End』声名鹊起，鲁迪获奇希莉卡赠『预知眼』；同期阿斯拉王都大流士与第一王子派对爱丽儿发动刺杀，守护术士『菲兹』诞生并率队流亡北方。", "visibility": "区域", "hitogami_related": True, "can_butterfly": True},
    {"id": "WE-013", "year": 419, "season": "夏~秋", "region": "米里斯大陆 / 北方大地", "title": "米里希昂父子重逢 & 爱丽儿一行穿越赤龙上颚", "impact": "保罗在米里斯建立菲托亚领搜索团与鲁迪爆发宿醉冲突后和解；同期爱丽儿、希露菲、卢克血战赤龙上颚抵达拉诺亚魔法大学。", "visibility": "区域", "hitogami_related": False, "can_butterfly": True},
    {"id": "WE-014", "year": 420, "season": "春~秋", "region": "中央大陆南部·西隆王国 / 赤龙下颚", "title": "西隆政变救出莉莉娅爱夏 & 【转折点2】龙神初遇", "impact": "鲁迪依人神第5次托梦赴西隆遭帕克斯设伏，扎诺巴反水救场；归途在赤龙下颚遭遇龙神奥尔斯帝德洞胸重创，获七星求情捡回一命；艾莉丝断发独自赴剑之圣地修行。", "visibility": "局部/隐秘", "hitogami_related": True, "can_butterfly": True},
    {"id": "WE-015", "year": 421, "season": "全年", "region": "中央大陆北方大地", "title": "『泥沼之鲁迪乌斯』扬名北方 & 菲托亚难民重建", "impact": "鲁迪在北方大地以A级独行冒险者『泥沼』闻名搜寻母亲下落；巴榭兰特/拉诺亚一带北方魔物活跃；艾莉娜丽洁携情报北上寻找鲁迪。", "visibility": "区域", "hitogami_related": False, "can_butterfly": True},
    {"id": "WE-016", "year": 422, "season": "秋~冬", "region": "中央大陆北方大地·拉诺亚王国", "title": "拉诺亚魔法大学特招入学 & 菲兹重逢", "impact": "鲁迪听从人神第7次托梦入学拉诺亚魔法大学，在第二练习场与『无言的菲兹』模拟战；七星静香启动召唤魔术研究。", "visibility": "区域", "hitogami_related": True, "can_butterfly": True},
    {"id": "WE-017", "year": 423, "season": "春~冬", "region": "北方大地·夏利亚 / 剑之圣地", "title": "魔王巴迪冈迪来袭、雹之森相认与新婚筹备", "impact": "不死魔王巴迪冈迪现身魔法大学遭鲁迪岩炮弹击碎半身；冬日雹之森山洞鲁迪与希露菲相认治愈心魔，购置翻修百年鬼屋；同期艾莉丝在剑之圣地突飞猛进。", "visibility": "区域", "hitogami_related": False, "can_butterfly": True},
    {"id": "WE-018", "year": 424, "season": "冬~秋", "region": "北方大地·夏利亚 / 贝卡利特大陆", "title": "格雷拉特披露宴、诺伦爱夏抵夏利亚 & 转移迷宫求援", "impact": "披露宴公开希露菲女儿身与婚约，鲁迪雪地一招击败卢克；瑞杰路德护送诺伦与爱夏抵达夏利亚；希露菲怀孕；年末收到基斯发自贝卡利特大陆的求救信。", "visibility": "区域", "hitogami_related": True, "can_butterfly": True},
    {"id": "WE-019", "year": 425, "season": "春~秋", "region": "贝卡利特大陆·拉庞 / 转移迷宫", "title": "【转移迷宫决战】讨伐九头龙与保罗牺牲", "impact": "鲁迪违背人神第8次托梦赴贝卡利特，于迷宫深层救出陷入绝境的洛琪希；小队死战九头龙救出塞妮丝，保罗为护鲁迪战死，鲁迪失左手；返程迎娶洛琪希。", "visibility": "区域震动", "hitogami_related": True, "can_butterfly": True},
    {"id": "WE-020", "year": 426, "season": "春~秋", "region": "北方大地·夏利亚 / 剑之圣地", "title": "【转折点4】老卢迪示警斩魔鼠 & 魔导铠战龙神臣服", "impact": "长女露西诞生；艾莉丝于剑之圣地晋升狂剑王；老卢迪穿越示警粉碎魔石病惨剧，鲁迪斩杀地下室毒鼠保住洛琪希母女；受人神胁迫穿魔导铠MK-I决战龙神惨败，艾莉丝驰援，鲁迪宣誓效忠龙神获王级卷轴再生左手并迎娶艾莉丝。", "visibility": "隐秘/格局巨变", "hitogami_related": True, "can_butterfly": False},
    {"id": "WE-021", "year": 427, "season": "春~秋", "region": "中央大陆·阿斯拉王国", "title": "阿斯拉王位争夺血战 & 女王爱丽儿登基", "impact": "鲁迪辅佐爱丽儿返国，于水神列妲与北帝奥贝尔伏击下破局，斩杀大流士；爱丽儿加冕阿斯拉女王，希露菲卸下护卫回夏利亚安家；卢多佣兵团在夏利亚正式成立。", "visibility": "全球震动", "hitogami_related": True, "can_butterfly": True},
    {"id": "WE-022", "year": 428, "season": "春~冬", "region": "中央大陆纷争地带·西隆王国", "title": "西隆王国政变与帕克斯自尽（龙神轮回最大变数）", "impact": "帕克斯弑父夺权建立共和雏形，却遭多国联军与死神蓝道夫围困在卡隆要塞自尽；因帕克斯之死，本该诞生的拉普拉斯转生国『王龙王国建国史』彻底改写，龙神轮回出现前所未有的变数。", "visibility": "区域震动", "hitogami_related": True, "can_butterfly": True},
    {"id": "WE-023", "year": 429, "season": "春~秋", "region": "米里斯大陆 / 魔大陆 / 毕黑利尔王国", "title": "米里斯圣都破局 & 毕黑利尔最终决战", "impact": "鲁迪借神子之力揭开塞妮丝心声化解拉托雷亚家族恩怨；率列强联军赴毕黑利尔迎战人神最后三使徒（基斯、北神三世、黄金斗神铠巴迪冈迪）；艾莉丝与瑞杰路德斩杀剑神加尔，鲁迪击败北神三世登临第七列强『泥沼』，封印斗神。", "visibility": "全球震动", "hitogami_related": True, "can_butterfly": False},
    {"id": "WE-024", "year": 430, "season": "春~冬", "region": "中央大陆", "title": "战后盛世开启 · 《蛇足篇》和平纪元", "impact": "人神棋子尽灭陷入沉寂，鲁迪携三妻与卢多佣兵团推进魔导科技、通信石板与全球友好网；瑞杰路德与诺伦渐生情愫。", "visibility": "全球", "hitogami_related": False, "can_butterfly": True},
    {"id": "WE-025", "year": 435, "season": "全年", "region": "剑之圣地 / 格雷拉特家", "title": "奇诺夺取剑神之位 & 格雷拉特儿女成长", "impact": "奇诺·布里兹于剑之圣地彻底蜕变击败加尔（或承袭剑神统绪），成为新任剑神；露西、菈菈、阿尔斯、齐格、莉莉、克莉丝汀娜陆续成长。", "visibility": "区域", "hitogami_related": False, "can_butterfly": True},
    {"id": "WE-026", "year": 445, "season": "全年", "region": "北方大地 / 纷争地带", "title": "《Jobless Oblige》齐格与帕克斯二世", "impact": "次子齐格哈鲁特告别家门游历，结识帕克斯二世并走上成为『死神（冥王）』守护纷争地带的道路。", "visibility": "区域", "hitogami_related": False, "can_butterfly": True},
    {"id": "WE-027", "year": 481, "season": "冬", "region": "北方大地·夏利亚 / 无之世界", "title": "鲁迪乌斯 74 岁安息 · 白房间终局告别", "impact": "鲁迪乌斯在儿孙与挚爱陪伴下寿终正寝，于无之世界从容告别陷入绝望的人神，此生无悔。", "visibility": "史诗节点", "hitogami_related": True, "can_butterfly": False},
    {"id": "WE-028", "year": 500, "season": "未知", "region": "六面世界", "title": "【终极绝对锚点】魔神拉普拉斯复活与第二次终局圣战", "impact": "魔神拉普拉斯于甲龙历 500 年前后完全复活；救世主菈菈、龙神奥尔斯帝德与阿奇托迎来终结人神万年轮回的终局圣战。", "visibility": "全球/终局", "hitogami_related": True, "can_butterfly": False},
]

# 全 24 卷主线 ⇄ 外传/附加篇/特典 精准双视角映射表（由 18 组大幅扩充至 48+ 组）
ENHANCED_DUAL_POV: Dict[str, List[Dict[str, Any]]] = {
    "1": [
        {"scope": "gaiden", "series_id": "06_Paul_Gaiden", "chapter_id": 1, "note": "《保罗外传》第一话《简妮斯》（保罗与塞妮丝相识退隐前史）"},
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 1, "note": "动画BD1特典《布耶纳村驻扎骑士的一天》（保罗日常视角）"},
    ],
    "3": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 24, "note": "Special Book《骑士随从最初的工作》（莉莉娅视角前史）"},
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 9, "note": "广播剧特典《莉莉娅篇 骑士侍从最初的工作》"},
    ],
    "5": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 16, "note": "Special Book《鲁迪乌斯无法学到无咏唱治愈魔术》（幼年魔术启蒙补完）"},
    ],
    "8": [
        {"scope": "web", "chapter_id": 88, "note": "第09卷 第八十一话《希露菲的过去》（希露菲视角回忆布耶纳村相识与无咏唱学习）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 1, "note": "Special Book《希露菲的父亲》（罗尔斯与布耶纳村幼年背景补充）"},
    ],
    "12": [
        {"scope": "web", "chapter_id": 88, "note": "第09卷 第八十一话《希露菲的过去》（希露菲视角送别鲁迪与独自修行）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 8, "note": "Special Book《鲁迪乌斯的夏天》（幼年期温暖插曲）"},
    ],
    "13": [
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 2, "note": "动画BD2特典《菲托亚领要塞都市罗亚市长遇上的问题》（菲利普视角）"},
    ],
    "15": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 5, "note": "Special Book《艾莉丝的初次跑腿》（艾莉丝罗亚町日常视角）"},
    ],
    "19": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 34, "note": "Special Book《练习跳舞》（十岁舞会前夕艾莉丝与鲁迪插曲）"},
    ],
    "22": [
        {"scope": "web", "chapter_id": 89, "note": "第09卷 第八十二话《守护术士菲兹登场》（大转移瞬间希露菲坠落阿斯拉王宫线）"},
        {"scope": "web", "chapter_id": 48, "note": "第05卷 第四十五话《一年半的保罗》（大转移后保罗搜索团视角）"},
    ],
    "27": [
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 3, "note": "动画BD3特典《他的枪柄有点短》（魔大陆冒险插曲）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 17, "note": "Special Book《鲁迪乌斯与楼阁沙城》（魔大陆旅途补完）"},
    ],
    "37": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 6, "note": "Special Book《魔界大帝的超级成人恋爱故事》（奇希莉卡视角补完）"},
    ],
    "39": [
        {"scope": "web", "chapter_id": 40, "note": "第04卷《间话 失之交臂 附加篇》（洛琪希与艾莉娜丽洁、塔尔韩德视角擦肩而过）"},
    ],
    "40": [
        {"scope": "web", "chapter_id": 39, "note": "第04卷 第三十六话《失之交臂·后篇》（鲁迪主线视角港口擦肩）"},
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 4, "note": "动画BD4特典《你不是被骗了吧？》（魔大陆/航海同期插曲）"},
    ],
    "48": [
        {"scope": "web", "chapter_id": 50, "note": "第05卷 第四十七话《与保罗的再会》（米里希昂酒馆冲突正戏）"},
    ],
    "52": [
        {"scope": "web", "chapter_id": 53, "note": "第05卷《间章 艾莉丝的哥布林讨伐》（米里希昂逗留期间艾莉丝与克里夫独行冒险）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 7, "note": "Special Book《特别的赠礼》（旅途温情插曲）"},
    ],
    "54": [
        {"scope": "web", "chapter_id": 55, "note": "第05卷《间话 洛琪希的归乡》（洛琪希回米格尔德村线）"},
    ],
    "58": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 4, "note": "Special Book《西隆王国的精锐兵》（西隆王宫内部视角）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 10, "note": "Special Book《拔头王子的工作》（扎诺巴在西隆的过往）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 29, "note": "Special Book《幽禁的王子》（帕克斯视角补完）"},
    ],
    "64": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 38, "note": "Special Book《离别之际要给对方的东西》（艾莉丝与鲁迪离别前夜心境）"},
    ],
    "69": [
        {"scope": "web", "chapter_id": 87, "note": "第08卷 第八十话间话《燃烧吧狂犬》（艾莉丝剑之圣地修行后续）"},
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 5, "note": "第二季BD1特典《狂犬来过了》（艾莉丝同期视角）"},
    ],
    "72": [
        {"scope": "web", "chapter_id": 91, "note": "第09卷 第八十四话《入学第一天 附加篇》【必读希露菲/爱丽儿视角：听到初次见面的崩溃、学生会室扑膝痛哭、爱丽儿嫉妒与卢克怀疑】"},
    ],
    "74": [
        {"scope": "web", "chapter_id": 91, "note": "第09卷 第八十四话《入学第一天 附加篇》【必读希露菲视角：替爱丽儿洗内衣原委、阳台手滑、看见鲁迪双腿发抖忆起童年】"},
    ],
    "75": [
        {"scope": "web", "chapter_id": 91, "note": "第09卷 第八十四话《入学第一天 附加篇》"},
        {"scope": "web", "chapter_id": 92, "note": "第09卷 第八十五话《敏锐的迟钝》【必读希露菲视角：图书馆并肩查资料的暗恋推拉】"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 35, "note": "Special Book《起疑心的菲兹》（菲兹视角校园细节补完）"},
    ],
    "88": [
        {"scope": "web", "chapter_id": 8, "note": "第01卷 第七话《朋友》（布耶纳村初遇与无咏唱教学正面详写）"},
        {"scope": "web", "chapter_id": 9, "note": "第01卷 第八话《迟钝》（雨后发现女孩身份与大树下立誓正面详写）"},
        {"scope": "web", "chapter_id": 12, "note": "第01卷 第十一话《离别》（保罗敲晕送走鲁迪与村口分别正面详写）"},
    ],
    "89": [
        {"scope": "web", "chapter_id": 88, "note": "第09卷 第八十一话《希露菲的过去》（大转移前布耶纳村与天顶红球）"},
        {"scope": "web", "chapter_id": 90, "note": "第09卷 第八十三话《公主与骑士与术师》（王宫护卫、刺客死斗与赤龙上颚突围）"},
    ],
    "90": [
        {"scope": "web", "chapter_id": 89, "note": "第09卷 第八十二话《守护术士菲兹登场》（坠落王宫白百合花园瞬杀蟒蛇终结者）"},
        {"scope": "web", "chapter_id": 91, "note": "第09卷 第八十四话《入学第一天 附加篇》（入学后日常与重逢）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 13, "note": "Special Book《路克·诺托斯·格雷拉特不需要的东西》（卢克护卫视角补完）"},
    ],
    "91": [
        {"scope": "web", "chapter_id": 72, "note": "第07卷 第六十六话《入学考试》【必读主线：耐魔砖修炼楼模拟战、乱魔与岩炮弹完整正面细节】"},
        {"scope": "web", "chapter_id": 73, "note": "第07卷 第六十七话《入学初日 前篇》【必读主线：开学典礼、特别生教室与扎诺巴/克里夫出场】"},
        {"scope": "web", "chapter_id": 74, "note": "第07卷 第六十八话《入学初日 后篇》【必读主线：大图书馆推荐书目 + 宿舍解围逐句对话】"},
        {"scope": "web", "chapter_id": 75, "note": "第07卷 第六十九话《菲兹前辈》【必读主线：让出坐热的椅子、并肩调查转移事件】"},
    ],
    "92": [
        {"scope": "web", "chapter_id": 75, "note": "第07卷 第六十九话《菲兹前辈》"},
        {"scope": "web", "chapter_id": 76, "note": "第08卷 第七十话《无法企及之力 前编》（巴迪冈迪校门挑战）"},
        {"scope": "web", "chapter_id": 77, "note": "第08卷 第七十一话《无法企及之力 后篇》"},
    ],
    "102": [
        {"scope": "web", "chapter_id": 103, "note": "第10卷 第九十六话《披露宴 召开》（紧接准备后的宴席正戏、公开希露菲女儿身与卢克决斗）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 11, "note": "Special Book《艾莉娜丽洁想要静静守候》（祖母艾莉娜丽洁视角补完）"},
    ],
    "103": [
        {"scope": "web", "chapter_id": 104, "note": "第10卷 第九十七话《披露宴 终了》（卢克雪地试炼决斗与宴席收束）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 11, "note": "Special Book《艾莉娜丽洁想要静静守候》（祖母艾莉娜丽洁视角）"},
    ],
    "110": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 19, "note": "Special Book《天才女仆受到夸奖》（爱夏在格雷拉特家视角）"},
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 10, "note": "广播剧特典《爱莎篇 天才女仆被表扬了》"},
    ],
    "115": [
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 8, "note": "动画特典《第二季BD4 诺伦，去往学生会》（诺伦校园日常视角补完）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 32, "note": "Special Book《诺伦的打工》（诺伦独立成长插曲）"},
    ],
    "117": [
        {"scope": "web", "chapter_id": 118, "note": "第11卷《间话 磨牙砾爪》（转折点3同期剑之圣地艾莉丝视角）"},
    ],
    "128": [
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 12, "note": "转移迷宫篇广播剧《剑士和盗贼的某次花钱经历》（保罗与基斯回忆）"},
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 13, "note": "转移迷宫篇广播剧《读书人和长耳族的战士》（洛琪希与艾莉娜丽洁）"},
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 14, "note": "转移迷宫篇广播剧《剑士和炭矿族的酒力较量》（保罗与塔尔韩德）"},
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 15, "note": "转移迷宫篇广播剧《禁酒剑士就贪杯一次》（保罗心声）"},
    ],
    "133": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 25, "note": "Special Book《洛琪希的报恩》（迷宫获救后洛琪希心境补完）"},
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 16, "note": "联动特典 IF《如果保罗还活着的话》（仅供对比，非正史）"},
    ],
    "141": [
        {"scope": "web", "chapter_id": 142, "note": "第13卷《间话 狂犬之剑，是重？是锐？》（剑之圣地艾莉丝修行同步视角）"},
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 12, "note": "转移迷宫篇广播剧《剑士和盗贼的某次花钱经历》（保罗小队回忆补完）"},
    ],
    "143": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 12, "note": "Special Book《洛琪希的福音书》（洛琪希魔法大学执教插曲）"},
        {"scope": "gaiden", "series_id": "08_Bonus_Stories", "chapter_id": 6, "note": "第二季BD2特典《夏日的课外辅导》"},
    ],
    "149": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 15, "note": "Special Book《克里夫想要的东西》（克里夫与艾莉娜丽洁同期心境）"},
    ],
    "154": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 2, "note": "Special Book《狂犬王，成为饲犬》（艾莉丝成为狂剑王后的心境与返程）"},
    ],
    "164": [
        {"scope": "web", "chapter_id": 166, "note": "第16卷 第一百五十五话《日记 前篇》（紧接转折点4老卢迪日记全文）"},
    ],
    "166": [
        {"scope": "web", "chapter_id": 167, "note": "第16卷 第一百五十六话《日记 后篇》（老卢迪日记完整收束与警示）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 27, "note": "Special Book《恶梦》（老卢迪阴影余韵补完）"},
    ],
    "169": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 28, "note": "Special Book《七星的赔罪现场》（七星静香互动补完）"},
    ],
    "173": [
        {"scope": "web", "chapter_id": 174, "note": "第16卷 第一百六十三话《狂剑王对龙神》（艾莉丝驰援迎战龙神紧接章节）"},
    ],
    "175": [
        {"scope": "web", "chapter_id": 176, "note": "第16卷 第一百六十五话《艾莉丝·格雷拉特 后篇》（迎娶艾莉丝完整收束）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 2, "note": "Special Book《狂犬王，成为饲犬》（艾莉丝视角补完）"},
    ],
    "192": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 31, "note": "Special Book《场面话与真心话》（阿斯拉宫廷交锋补完）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 37, "note": "Special Book《王之椅》（爱丽儿登基心境）"},
    ],
    "203": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 30, "note": "Special Book《IF 如果鲁迪乌斯想到的不是佣兵团的话》（趣味IF对照）"},
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 33, "note": "Special Book《假日上午》（格雷拉特家温馨日常）"},
    ],
    "250": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 26, "note": "Special Book《说东忘西的阿托菲》（不死魔王阿托菲与摩尔视角）"},
    ],
    "277": [
        {"scope": "gaiden", "series_id": "07_Special_Book", "chapter_id": 39, "note": "Special Book《菲托亚城 落成典礼》（战后菲托亚领重建后日谈）"},
        {"scope": "gaiden", "series_id": "01_Redundancy", "chapter_id": 1, "note": "《蛇足篇》第一卷《诺伦的婚礼》（战后和平纪元首篇正史）"},
    ],
    "281": [
        {"scope": "gaiden", "series_id": "01_Redundancy", "chapter_id": 49, "note": "《蛇足篇》Web篇《最后的离巢（鲁迪乌斯安息）》（完整临终家眷视角补完）"},
        {"scope": "gaiden", "series_id": "02_Jobless_Oblige", "chapter_id": 14, "note": "《专职篇 Jobless Oblige》最终话《未来的英雄》（死神齐格后续正史）"},
    ],
}


def build_all_timeline_data() -> Dict[str, Any]:
    web_manifest = json.load(open(WEB_MANIFEST_FILE, "r", encoding="utf-8"))
    gaiden_manifest = json.load(open(GAIDEN_MANIFEST_FILE, "r", encoding="utf-8"))
    web_ids = {x["id"] for x in web_manifest}
    gaiden_keys = {f"{x.get('series_id', '')}/{x.get('chapter_id')}" for x in gaiden_manifest}

    # 1. 编译 canon_timeline.json
    chapters_meta: List[Dict[str, Any]] = []
    for item in web_manifest:
        cid = int(item["id"])
        vnum = int(item.get("volume_num", 0))
        base = dict(VOLUME_DEFAULTS.get(vnum, VOLUME_DEFAULTS[0]))
        if cid in CHAPTER_OVERRIDES:
            base.update(CHAPTER_OVERRIDES[cid])
        wc = int(item.get("word_count", 0))
        if wc >= 9500:
            pacing = "原著本话体量很大（建议分两轮演：首轮 coverage=half 演前半，次轮演完后半）"
        elif wc >= 4800:
            pacing = "原著体量适中（标准 1 轮演完本话，扩充微距感官与心理暗流至 8,500~10,000 字）"
        else:
            pacing = "原著篇幅较短（严禁一次硬吞多话；应把原著略写处扩为完整实景剧场，单轮最多推进 1 话）"

        chapters_meta.append(
            {
                "id": cid,
                "volume_num": vnum,
                "volume": item["volume"],
                "title": item["title"],
                "arc": base["arc"],
                "year_start": base["year_start"],
                "year_end": base["year_end"],
                "season": base["season"],
                "region": base["region"],
                "location": base["location"],
                "pov": base["pov"],
                "word_count": wc,
                "pacing_advice": pacing,
            }
        )

    timeline_payload = {
        "_meta": {
            "description": "《无职转生》Web 版正传全 24 卷 283 话逐话时空、视角、节奏与 12 位核心主角去向矩阵（由 core/timeline_builder.py 编译）",
            "version": "6.0",
            "count": len(chapters_meta),
        },
        "cast_presence_by_vol": CAST_PRESENCE_BY_VOL,
        "chapters": chapters_meta,
    }
    with open(CANON_TIMELINE_FILE, "w", encoding="utf-8") as f:
        json.dump(timeline_payload, f, ensure_ascii=False, indent=2)

    # 2. 编译 world_events.json
    events_payload = {
        "_meta": {
            "description": "《无职转生》六面世界时钟 · 不可逆历史大事件表（供自由模式与岁月快进使用）",
            "version": "4.0",
            "count": len(WORLD_EVENTS),
        },
        "events": WORLD_EVENTS,
    }
    with open(WORLD_EVENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(events_payload, f, ensure_ascii=False, indent=2)

    # 3. 校验并写出扩充版 dual_pov.json
    validated_dp: Dict[str, List[Dict[str, Any]]] = {}
    invalid_refs = []
    total_links = 0
    for src_str, entries in ENHANCED_DUAL_POV.items():
        if int(src_str) not in web_ids:
            invalid_refs.append(f"src:{src_str}")
            continue
        ok_list = []
        for e in entries:
            if e["scope"] == "web" and e["chapter_id"] not in web_ids:
                invalid_refs.append(f"web:{e['chapter_id']}")
                continue
            if e["scope"] == "gaiden":
                gk = f"{e['series_id']}/{e['chapter_id']}"
                if gk not in gaiden_keys:
                    invalid_refs.append(f"gaiden:{gk}")
                    continue
            ok_list.append(e)
            total_links += 1
        if ok_list:
            validated_dp[src_str] = ok_list

    dp_payload = {
        "_meta": {
            "description": "主线 ⇄ 外传/附加篇/特典 全24卷双视角必读关联映射表（由 core/timeline_builder.py 校验编译）",
            "version": "4.0",
            "source_chapters": len(validated_dp),
            "total_links": total_links,
        },
        "web_companions": validated_dp,
    }
    with open(DUAL_POV_FILE, "w", encoding="utf-8") as f:
        json.dump(dp_payload, f, ensure_ascii=False, indent=2)

    return {
        "timeline_chapters": len(chapters_meta),
        "world_events": len(WORLD_EVENTS),
        "dual_pov_sources": len(validated_dp),
        "dual_pov_links": total_links,
        "invalid_refs": invalid_refs,
    }


if __name__ == "__main__":
    r = build_all_timeline_data()
    print(json.dumps(r, ensure_ascii=False, indent=2))
