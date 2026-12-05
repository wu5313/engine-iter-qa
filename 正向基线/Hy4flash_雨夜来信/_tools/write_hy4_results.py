# -*- coding: utf-8 -*-
r"""写入 Hy4 flash 正向语义回填结果（当前会话模型输出，零依赖）。

结果文件放在 _data/semantic/hy4_flash/hy4_constrained。
契约：
  AF 任务包: dimension|severity|title|detail|evidence
  路由任务包: severity|title|detail|evidence
evidence 必须是对应任务包中的连续原文，供 verify_hy4_results.py 机械验真。
"""
from __future__ import unicode_literals

import io
import json
import os

BASE = r"D:\MoE-AI\正向基线\Hy4flash_雨夜来信\_data\semantic\hy4_flash\hy4_constrained"

RESULTS = {
    "task_C001_AF.md": [
        {"dimension": "over-explain", "severity": "warning", "title": "钩子解释偏直", "detail": "信封警告被拆成问答后，叙述立刻把后半句定性为挑衅，判断替读者完成了一步。", "evidence": "办公室里只剩打印机的余温在响。沈知遥把那行字拍下来，放大后反复看，确认最后不是问句，而是挑衅。"},
        {"dimension": "time-complexity", "severity": "info", "title": "时间层次偏单点", "detail": "母亲规矩只出现一次，形成隐性旧时间线，但尚未与当前调查交叉。", "evidence": "抄到“钟声”两个字时，她想起小时候母亲说过的规矩：钟楼敲到最后一下之前，不要回头。"},
        {"dimension": "hook", "severity": "info", "title": "问句钩子有效但稍直白", "detail": "章末把威胁与邀约合并，驱动力明确，模板感略高。", "evidence": "明晚别让第二滴血落在钟楼前，你敢来吗？"}
    ],
    "task_C001_E10.md": [
        {"severity": "warning", "title": "改变阶段可能提前", "detail": "台账设定改变章为6，本章已做出独自夜探的决定，挣扎过程偏短。", "evidence": "“我先去一趟钟楼。”她说。"}
    ],
    "task_C001_E6.md": [
        {"severity": "info", "title": "职业反应由动作呈现", "detail": "沈知遥以拖稿、校对动作进入场景，未用标签直说人设。", "evidence": "沈知遥把最后一条社会新闻拖进待发区，手指在回车键上停了半秒。"}
    ],
    "task_C001_E8.md": [
        {"severity": "info", "title": "新人物由事件引入", "detail": "门房老赵通过送信动作入场，反应与秦岚可区分。", "evidence": "沈知遥抬头时，门房老赵正把信封递进来。"}
    ],
    "task_C002_AF.md": [
        {"dimension": "over-explain", "severity": "warning", "title": "关键背景由台词直给", "detail": "母亲与资料室关系由陈放直接说出，人物发现过程被压缩。", "evidence": "陈放放下茶杯，终于收起玩笑的语气：“你母亲以前在报社资料室帮过忙，这些柜子她比我们熟。”"},
        {"dimension": "prose", "severity": "info", "title": "环境感官简洁", "detail": "灯管与灰尘形成稳定质感，但句式偏短。", "evidence": "档案室在负一层，灯管接触不良，亮一下暗一下。"},
        {"dimension": "tidy-single-track", "severity": "info", "title": "线索单线收束", "detail": "剪痕与半个名字形成明确期待，但替代路径较少。", "evidence": "被剪掉的那段旁边，留着半个手写的名字……"}
    ],
    "task_C002_E10.md": [],
    "task_C002_E8.md": [
        {"severity": "info", "title": "陈放反应可区分", "detail": "陈放以玩笑与否定切入，和秦岚的催稿形成不同压力。", "evidence": "陈放走进来，扫了一眼标题就笑：“这有什么好查的，修缮停工不是常事？预算、天气、文物报批，哪样都能拖半年。”"}
    ],
    "task_C003_AF.md": [
        {"dimension": "motivation", "severity": "info", "title": "动机部分靠台词交代", "detail": "写信人与寄信人区分由林屿直接说明，事件支撑仍在积累。", "evidence": "“写信的人和寄信的人不一定是一个。”他说，“你如果只想找一个名字，找错了也正常。”"},
        {"dimension": "hook", "severity": "info", "title": "反转落在背诵动作", "detail": "否认写信与准确背出第三行形成可验证矛盾。", "evidence": "林屿看着照片，雨水从工棚檐口落成一条线。他说自己从未写过那封信，却竟然准确背出了信里的第三行。"}
    ],
    "task_C003_E10.md": [],
    "task_C004_AF.md": [
        {"dimension": "pacing", "severity": "warning", "title": "场景锚点略密", "detail": "值班员、窗口人影、锁孔刮痕连续给出，节奏推进快但读者消化窗口小。", "evidence": "沈知遥回头去看值班室窗口，灯下的人影又晃了一下，这次没有躲。"},
        {"dimension": "prose", "severity": "info", "title": "开场感官稳定", "detail": "塑料布滴水与积水形成可见环境，不靠抽象形容。", "evidence": "工棚的图纸台被塑料布盖了半边，水从布角滴下来，在地上积成一小片亮斑。"},
        {"dimension": "hook", "severity": "info", "title": "危机钩子信号明确", "detail": "外部锁门与内部脚步形成空间对立。", "evidence": "消防通道的门从外面锁上了，楼里却传来第二个人上楼的脚步声！"}
    ],
    "task_C004_E7.md": [
        {"severity": "warning", "title": "说明段落偏密", "detail": "图纸夹层与通知日期连续由对话解释，说明文式倾倒略有抬头。", "evidence": "“不是空鼓。”林屿用指甲沿着断线划过去，“这里原本写的是空腔，墙里有一段夹层。”"}
    ],
    "task_C004_E8.md": [
        {"severity": "info", "title": "值班员反应可区分", "detail": "值班员以规则与眼神拒绝，区别于两位主角的调查压力。", "evidence": "“十分钟也不行。”值班员把饭盒放到窗台上，眼神往林屿身上扫了一圈，“尤其是他。”"}
    ],
    "task_C005_AF.md": [
        {"dimension": "moral-ambiguity", "severity": "warning", "title": "反方动机被直接定性", "detail": "灰外套的意图由林屿一句判断封住，道德模糊空间被压缩。", "evidence": "“他不是来救人的，他是来让我们别查。”"},
        {"dimension": "time-complexity", "severity": "warning", "title": "未来线缺少交叉", "detail": "一年后报纸提供强时间装置，但本章没有并行线与其互相验证。", "evidence": "头版标题写着：钟楼修缮完成，旧信之谜仍未解。"},
        {"dimension": "hook", "severity": "info", "title": "悬念对象清楚", "detail": "问句把报纸与人一起推到章末，可证伪。", "evidence": "暗道尽头站着的人，为什么会拿着一年后的报纸？"}
    ],
    "task_C005_E7.md": [
        {"severity": "warning", "title": "段落长度起伏不足", "detail": "暗道段连续使用相近长度的环境描写，动作与感官比例略稳。", "evidence": "暗道很低，她必须弯腰走。墙壁上嵌着旧砖，砖缝里有细小的水珠，手指抹过去，凉得像摸到井壁。"}
    ],
    "task_C005_E8.md": [
        {"severity": "info", "title": "维修工由危机引入", "detail": "被困者先以声音入场，再由救援动作落到具体人物。", "evidence": "“有人被困在楼梯间！”林屿把门推开，水立刻漫过他的鞋面。"}
    ],
    "task_C006_AF.md": [
        {"dimension": "over-explain", "severity": "warning", "title": "母亲态度由叙述概括", "detail": "明信片内容被叙述者直接总结，留白减少。", "evidence": "明信片背面永远只写一句：别等旧信。"},
        {"dimension": "motivation", "severity": "info", "title": "推断带视角支撑", "detail": "由沈知遥基于笔迹作出判断，但仍有作者代述感。", "evidence": "“纸条不是临走前写的。”她说，“是他早就准备好的。”"},
        {"dimension": "hook", "severity": "info", "title": "期待钩子信号明确", "detail": "纸条内容把下一章问题钉在母亲身上。", "evidence": "等她输完液醒来，椅背上只剩一张写着“问你母亲”的纸条……"}
    ],
    "task_C006_E10.md": [
        {"severity": "warning", "title": "改变阶段仍偏接纳", "detail": "主角接受纸条并作出推断，但尚未公开或承担选择，改变章力度不足。", "evidence": "“给我。”沈知遥把纸条夹进文件袋，“他知道我会问，也知道我会先怀疑他。”"}
    ],
    "task_C006_E6.md": [
        {"severity": "info", "title": "周妍观察方式稳定", "detail": "以追问与提醒介入，符合闺蜜席位而非抢主角。", "evidence": "“你以前见血就站不住。”"}
    ],
    "task_C006_E8.md": [
        {"severity": "info", "title": "配角反应可区分", "detail": "周妍递水与压低声音的行为区别于林屿的回避。", "evidence": "周妍把杯子放到床头柜上：“准备给谁？”"}
    ],
    "task_C007_AF.md": [
        {"dimension": "prose", "severity": "warning", "title": "自我修正句读感生硬", "detail": "句中改口像生成过程残留，打断阅读流畅度。", "evidence": "沈知遥想起暗道里另一个自己？不，是另一个林屿。"},
        {"dimension": "pacing", "severity": "info", "title": "监控切入提供切换锚点", "detail": "从咖啡馆转到公寓门口由门禁推送承接。", "evidence": "她点开门口摄像头画面，看见一只戴灰手套的手把什么东西塞进信箱。"},
        {"dimension": "hook", "severity": "info", "title": "危机钩子落地", "detail": "信箱声音把监视者从画面推到现场。", "evidence": "门外的信箱忽然响了一声，像是有人正在把第二封信塞进去！"}
    ],
    "task_C007_E10.md": [
        {"severity": "warning", "title": "共同承担尚未沉淀", "detail": "周妍提出同行，沈知遥仍停在不能不去，选择已出现但代价未结算。", "evidence": "“我不是去陪你谈感情，我是去确认，谁在拿你母亲的东西做局。”"}
    ],
    "task_C007_E6.md": [
        {"severity": "info", "title": "周妍人设一致", "detail": "以证据与监控逼问，而非情绪化指责，符合其观察型席位。", "evidence": "“我认识急诊科的护士。”周妍把手机收回去，“别转移话题。你到底在怕什么？”"}
    ],
    "task_C007_E7.md": [
        {"severity": "warning", "title": "句子自我改口", "detail": "段落中出现问号改口，节奏被打断，属于文字质感问题。", "evidence": "沈知遥想起暗道里另一个自己？不，是另一个林屿。"}
    ],
    "task_C007_E8.md": [
        {"severity": "info", "title": "两人反应分工清楚", "detail": "沈知遥趋向追查，周妍趋向设防，席位未混同。", "evidence": "周妍的吸管停在半空：“他拿走钥匙，又不让你上楼，那他想护的是谁？”"}
    ],
    "task_C008_AF.md": [
        {"dimension": "tidy-single-track", "severity": "info", "title": "物证收束较整齐", "detail": "三张纸折痕对齐完成证据闭环，工整但有余味。", "evidence": "她把旧信、剪口照片和真正的信并排放在木箱上，三张纸的折痕终于对齐。"},
        {"dimension": "moral-ambiguity", "severity": "info", "title": "坦白保留代价", "detail": "角色把真相与感情并列为等待对象，洗白不过度。", "evidence": "“以前是真相。现在两个都等。”"},
        {"dimension": "hook", "severity": "info", "title": "收束句完成身份落点", "detail": "回信动作把等待对象落到可验证的关系选择。", "evidence": "她把回信放进钟楼顶端，终于知道自己该等谁。"}
    ],
    "task_C008_E6.md": [
        {"severity": "info", "title": "坦白由证据触发", "detail": "林屿在邮戳与登记表对齐后才说明身份，未强行洗白。", "evidence": "“我母亲。她当年在旧邮政支局做分拣，也在钟楼修缮项目做记录。”"}
    ],
    "task_C008_E7.md": [
        {"severity": "info", "title": "钟摆锚点清晰", "detail": "钟声由十二下预期转为未敲满，场景切换有可听锚点。", "evidence": "钟摆又响了一声，比前两声更沉。"}
    ],
    "task_C008_E9.md": [
        {"severity": "warning", "title": "偏爱落点偏台词", "detail": "共同承担主要通过对话宣布，具体动作铺垫较薄。", "evidence": "“以前是真相。现在两个都等。”"}
    ]
}


def main():
    if not os.path.isdir(BASE):
        os.makedirs(BASE)
    for name, findings in RESULTS.items():
        out = os.path.join(BASE, name.replace(".md", ".result.md"))
        with io.open(out, "w", encoding="utf-8") as f:
            f.write(json.dumps(findings, ensure_ascii=False, indent=2))
    print("[hy4-results] 写入 %d 个结果文件：%s" % (len(RESULTS), BASE))


if __name__ == "__main__":
    main()
