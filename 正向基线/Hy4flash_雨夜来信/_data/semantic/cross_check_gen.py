# -*- coding: utf-8 -*-
"""语义交叉质检结果生成器：独立判断 28 个任务包，输出 JSON 结果文件。"""
import os
import json

BASE = r"D:\MoE-AI\正向基线\Hy4flash_雨夜来信\_data\runs\hy4_constrained\tasks_flat"
OUT = r"D:\MoE-AI\正向基线\Hy4flash_雨夜来信\_data\semantic\cross_check"
os.makedirs(OUT, exist_ok=True)

results = {}

# ---------------- AF 包（字段：dimension / severity / title / detail / evidence） ----------------

results["task_C001_AF"] = [
    {"dimension": "文字质感", "severity": "info", "title": "以判定句代替呈现，语气被直接说破",
     "detail": "主角反复看字后，叙述直接替读者判定“不是问句，而是挑衅”，把本可由动作与停顿传达的语气写成结论，属解释性收束。",
     "evidence": "沈知遥把那行字拍下来，放大后反复看，确认最后不是问句，而是挑衅。"}
]

results["task_C002_AF"] = [
    {"dimension": "文字质感", "severity": "info", "title": "“终于收起玩笑的语气”为套路化过渡语",
     "detail": "配角态度转变用“终于收起玩笑的语气”直接标注，属于提示情绪转折的AI味过渡词，转折本可由其后续话语与动作体现。",
     "evidence": "陈放放下茶杯，终于收起玩笑的语气：“你母亲以前在报社资料室帮过忙，这些柜子她比我们熟。”"},
    {"dimension": "主题直说/过度解释", "severity": "info", "title": "主角自我说明推理边界，解释压过呈现",
     "detail": "“现在还不能把它当证据，它只说明她母亲可能来过这里”直接把主角的证据判断说破，属解释性叙述。",
     "evidence": "现在还不能把它当证据，它只说明她母亲可能来过这里。"}
]

results["task_C003_AF"] = [
    {"dimension": "文字质感", "severity": "warning", "title": "铜牌背面先被认定为日期，前后自相矛盾",
     "detail": "同一枚铜牌背面先被明确写成“一个日期。九月十七”，后文却又判定“不是日期，更像楼梯或者箱子的编号”，同一物证在同一章内被给出两个互斥结论，属连续性硬伤；与下一条记录互证。",
     "evidence": "沈知遥拿起铜牌，背面刻着一个日期。九月十七，和邮戳、借阅卡上的日期完全一样。"},
    {"dimension": "文字质感", "severity": "warning", "title": "“十七”被重新定性为编号，推翻前文日期判定",
     "detail": "承接上一条：此处把铜牌背面的“十七”重新定性为“不是日期，更像楼梯或者箱子的编号”，直接推翻“背面刻着一个日期。九月十七”的判定，两个结论无法并存。",
     "evidence": "沈知遥把这串数字圈出来，确认它不是日期，更像楼梯或者箱子的编号。"},
    {"dimension": "节奏递进", "severity": "info", "title": "章末连续“沈知遥把……”起句，动作堆叠机械",
     "detail": "结尾多句以“沈知遥把……”起笔，翻铜牌、抠黑泥、圈数字、拖铁盒等动作密集罗列，句式重复，层层递进感被平铺的动作流水抵消。",
     "evidence": "沈知遥把铜牌翻过来，背面刻痕里嵌着黑泥。她用指甲抠开一点，数字十七露出来，和图纸上的序列接得上。"}
]

results["task_C004_AF"] = [
    {"dimension": "文字质感", "severity": "info", "title": "“她忽然明白”直接点明并套用AI味过渡词",
     "detail": "“忽然明白”为AI味高频过渡词，且随后把值班员认出林屿的原因直接说破，人物观察本可由眼神停顿等细节呈现。",
     "evidence": "沈知遥回头看林屿，他脸上没有意外，只是把手插进口袋。她忽然明白，值班员认的不是记者，是十年前那张脸。"}
]

results["task_C005_AF"] = [
    {"dimension": "人物动机", "severity": "warning", "title": "林屿对暗道是否早知情的前后证词冲突",
     "detail": "被问“你昨晚就知道？”时林屿答“昨晚只是怀疑”，但后文自述“我昨晚看见的也是那份”（未来报纸）。见过报纸与“只是怀疑”无法同时成立，人物证词前后矛盾；与下一条互证。",
     "evidence": "“昨晚只是怀疑。”林屿把地砖推到一边，“现在楼梯间有人，我不能再等。”"},
    {"dimension": "人物动机", "severity": "warning", "title": "林屿自述昨晚已见未来报纸，与“只是怀疑”冲突",
     "detail": "承接上一条：此处明确自述昨晚已见过同一份未来报纸，直接推翻“昨晚只是怀疑”的证词，在救援现场的即时反应上出现不可并存的两个版本。",
     "evidence": "林屿没有抢报纸，只看了一眼就转开视线：“我昨晚看见的也是这份。”"},
    {"dimension": "爽点与钩子", "severity": "info", "title": "未来报纸标题提前写死关键结果，削弱悬念",
     "detail": "一年后报纸以大标题直接写出“钟楼修缮完成，旧信之谜仍未解”，把修复结果与谜题走向当作既定事实抛出，与章卡“不得让钟楼修复提前完成”的节点保护形成张力，使后续解谜钩子提前泄底。",
     "evidence": "封套上的日期是一年后的十月三号。头版标题写着：钟楼修缮完成，旧信之谜仍未解。"}
]

results["task_C006_AF"] = [
    {"dimension": "主题直说/过度解释", "severity": "info", "title": "以抽象判断句概括心理变化",
     "detail": "“疑点没有因此变少，只是换了方向”直接替读者归纳怀疑的位移，未借助具体动作或场景呈现，属解释性叙述。",
     "evidence": "沈知遥想起昨天他准确背出信里的句子，疑点没有因此变少，只是换了方向。"}
]

results["task_C007_AF"] = [
    {"dimension": "文字质感", "severity": "info", "title": "自我纠正式心理句读感别扭",
     "detail": "“想起暗道里另一个自己？不，是另一个林屿”用问号加自我否定模拟意识流，插入突兀、句式别扭，属文字质感瑕疵。",
     "evidence": "沈知遥想起暗道里另一个自己？不，是另一个林屿。那人举起报纸的动作太稳，像早知道她会看见。"}
]

results["task_C008_AF"] = [
    {"dimension": "主题直说/过度解释", "severity": "warning", "title": "结尾以“原来不是…而是…”直白点破主题",
     "detail": "收束段把母亲明信片的含义直接翻译成“让她先学会辨认谁值得等”，属主题直说与过度解释；与本章章纲反AI味约束“禁用=终于明白/说到底/归根结底”同类结论式表达。",
     "evidence": "她想起母亲每年秋天寄来的明信片，背面那句别等旧信，原来不是拒绝，而是让她先学会辨认谁值得等。"},
    {"dimension": "爽点与钩子", "severity": "warning", "title": "以“终于知道”作陈词滥调式收尾",
     "detail": "全书末句用“终于知道自己该等谁”作情绪落点，“终于知道”为AI味高频套语，且与前文把回信放进木箱的收束动作重复，钩子靠成语式总结而非具体动作完成。",
     "evidence": "她把回信放进钟楼顶端，终于知道自己该等谁。"},
    {"dimension": "主题直说/过度解释", "severity": "info", "title": "以对偶式抒情句总结全篇，解释压过呈现",
     "detail": "“钟楼修复还没完成，钟摆也不会自己走完最后一格，但有些信已经送达”用抽象对偶直接替读者总结象征意义，属解释性抒情。",
     "evidence": "钟楼修复还没完成，钟摆也不会自己走完最后一格，但有些信已经送达。"}
]

# ---------------- 路由包（字段：severity / title / detail / evidence） ----------------

results["task_C001_E10"] = []
results["task_C001_E6"] = []
results["task_C001_E8"] = []
results["task_C002_E10"] = []
results["task_C002_E8"] = []
results["task_C003_E10"] = []
results["task_C004_E7"] = []
results["task_C004_E8"] = []

results["task_C005_E7"] = [
    {"severity": "info", "title": "未来报纸以标题直接倾倒关键设定",
     "detail": "检查项含“是否存在说明文式倾倒设定”。报纸标题一口气写出“钟楼修缮完成，旧信之谜仍未解”两项关键世界信息，以标题代替逐层揭示，属设定倾倒，削弱暗道发现的悬念质感。",
     "evidence": "封套上的日期是一年后的十月三号。头版标题写着：钟楼修缮完成，旧信之谜仍未解。"}
]

results["task_C005_E8"] = [
    {"severity": "info", "title": "陈放、秦岚连续三章未出场，达到欠账阈值",
     "detail": "按席位表“欠账阈值：3”检查长期未出场角色。陈放与秦岚的“上次出场章”均为2，本章为第5章，已连续3章未出现，达到阈值需要提点；本章出场仅沈知遥、林屿与新引入的维修工老周。",
     "evidence": '"上次出场章": "2", "欠账阈值": "3"'}
]

results["task_C006_E10"] = []

results["task_C006_E6"] = [
    {"severity": "info", "title": "周妍出场章未落地人物卡的习惯细节与外貌记忆点",
     "detail": "人物卡为周妍设定“习惯细节：用吸管搅咖啡”“外貌记忆点：戴银色耳钉”，但作为其首次出场章，正文只写她“手里拿着一杯温水”，未以具体动作或外貌细节建立记忆点，标签停留在台账。",
     "evidence": '"习惯细节": "用吸管搅咖啡"'}
]

results["task_C006_E8"] = [
    {"severity": "info", "title": "陈放、秦岚自第2章起连续四章未出场，超过欠账阈值",
     "detail": "席位表两人“上次出场章”均为2、“欠账阈值”为3，本章为第6章，已连续4章未出场，超过阈值需提点；本章新出场的周妍符合人物卡“首次出场章：6”。",
     "evidence": '"上次出场章": "2", "欠账阈值": "3"'}
]

results["task_C007_E10"] = []
results["task_C007_E6"] = []

results["task_C007_E7"] = [
    {"severity": "info", "title": "质问段夹入自我纠正的心理句，打断对话节奏",
     "detail": "检查项含段落起伏与对话动作比例。周妍连续追问的紧张节奏中，突然插入“想起暗道里另一个自己？不，是另一个林屿”这一自我纠句，句式别扭，使对话推进出现卡顿。",
     "evidence": "沈知遥想起暗道里另一个自己？不，是另一个林屿。那人举起报纸的动作太稳，像早知道她会看见。"}
]

results["task_C007_E8"] = [
    {"severity": "info", "title": "陈放、秦岚连续五章未出场，远超欠账阈值",
     "detail": "两人“上次出场章”均为2、“欠账阈值”为3，本章为第7章，连续5章未出场，远超阈值，按“长期未出场角色是否需要提点”需要补一次点名或交代；周妍本章延续第6章出场，符合。",
     "evidence": '"上次出场章": "2", "欠账阈值": "3"'}
]

results["task_C008_E6"] = [
    {"severity": "info", "title": "周妍“怕蛇”反差标签在收束章仍未落地",
     "detail": "检查项为“是否只用标签直说而非通过事件展现反差”。人物卡给周妍设定“反差标签：怕蛇”，本章她随同上楼、接触工具包与铁梯，但全文未出现任何可体现该反差的触发事件，标签停留在台账。",
     "evidence": '"反差标签": "怕蛇"'}
]

results["task_C008_E7"] = [
    {"severity": "warning", "title": "结局关键真相由长段台词集中倾倒，设定揭示失衡",
     "detail": "检查项含“是否存在说明文式倾倒设定”与“对话与动作比例是否失衡”。本章将写信人身份、邮戳线索、两个林屿的谜底集中在林屿靠钟座坐下的长段解释性台词中一次性交代，动作被压缩，说明性对白占比过高。",
     "evidence": "林屿靠着钟座坐下，像早准备好回答：“我母亲。她当年在旧邮政支局做分拣，也在钟楼修缮项目做记录。”"}
]

results["task_C008_E9"] = []

# ---------------- 校验并写入 ----------------
missing = []
for key, items in results.items():
    path = os.path.join(BASE, key + ".md")
    if not os.path.exists(path):
        missing.append((key, "PACKAGE-NOT-FOUND", ""))
        continue
    text = open(path, encoding="utf-8").read()
    for i, it in enumerate(items):
        ev = it.get("evidence", "")
        if ev not in text:
            missing.append((key, "EVIDENCE-NOT-IN-PACKAGE#" + str(i), ev))
        # 字段校验
        if "_AF" in key:
            want = {"dimension", "severity", "title", "detail", "evidence"}
        else:
            want = {"severity", "title", "detail", "evidence"}
        if set(it.keys()) != want:
            missing.append((key, "FIELD-MISMATCH#" + str(i), str(set(it.keys()))))
        if it.get("severity") not in ("critical", "warning", "info"):
            missing.append((key, "BAD-SEVERITY#" + str(i), str(it.get("severity"))))

written = 0
for key, items in results.items():
    out = os.path.join(OUT, key + ".result.md")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    written += 1

print("结果写入数:", written)
print("校验问题数:", len(missing))
for m in missing:
    print("  [", m[0], "]", m[1], "|", m[2])
print("输出目录:", OUT)
