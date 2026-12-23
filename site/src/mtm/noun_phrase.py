"""Chinese complement slots shared by atomization and action evidence.

An operation may modify an equipment name, storage destination, person or
material. Require both a governed left slot and a complete right noun. These
checks never set a code. Keep the original offsets in all consumers.
"""

from . import patterns as re
from .bps import NOUN_HEADS

# A classifier, possessive, disposal or spatial preposition opens a slot;
# keep directional motion and actual newly introduced actors outside it.
_SLOT = re.compile(
    r"(?:第[一两二三四五六七八九十0-9]+个?|[一两二三四五六七八九十0-9]+(?:个|架|箱|只|根|粒|条|组|枚|份|片|张|件|盒|把|套|支|瓶|捆|块|台|包|卷|批|罐|种|对|副)|"
    r"取[出起来走下]?|抽出|取下|夹出|拾起|归还|挂回|放回|接过|捡起|拿[出来起下走取]?|抓[起取]|挑[出起]|夹[取出起]|拎起|举起|抬起|抱起|的|手[中里上]|捏住|手持|托着|捧着|拿着|握着|握住|夹着|抓着|抓住|提着|举着|用|经|从|由|在|到|至|向|入|进|放上|靠近|碰到|抵住|贴住|靠住|靠在|给|装有|装着|带有|带|把|将)"
    r"(?:(?:[大小粗轻细短长薄新旧原上下高低左右空黄红黑绿蓝白灰紫金银铜铝钢橙]|左侧|右侧|上层|下层|中央|一侧|透明|塑料|金属|光电|光学|专用|备用|手动|电动|气动|临时|通用|防静电|防护|一号|二号|色|的)){0,5}$"
)
_PURPOSE = re.compile(
    r"(?:记录|测试|取料|配料|送料|下料|上料|来料|退料|补料|存料|装料|传料|回收|备料|返工|周转|配送|接料|取样|"
    r"清[洁洗]|调整|调节|安装|润滑|复测|复检|操作|检测|检查|观察|检验|压装|检修|插接|连接|卡接|焊接|装配|控制|切换|换向|分选|折叠|伸缩|卷绕|"
    r"缠绕|拉伸|标记|打标|标识|打印|核对|移送|定位|对准|吸附|引导|打磨|打孔|钻孔|计量|测量|试验|校验|校准|缓冲|导向|扫描|锁紧|止动|紧固|夹紧|固定|防错|快换|快拆|移动|支撑|旋转|点检|复位|热封|划线|对照|扫码|手持式?|通电|识别|读码|读数|出货|入库|入厂|出库|退货|发货|出厂|运输|冷却|测温|指示|计数|脚踏|复归|运行|接触|中转|回位|联接|压紧|密封)"
)
_HEAD = re.compile(
    r"^(?:料[箱筐盒盘袋斗篮车桶架]|托盘|工具[车箱台]|作业台|控制台|装置|工作[区台]|工位|工装|夹具|检具|治具|用具|"
    r"框|凳|膜|[挡档]位?|编码器|灯罩|支撑架|转盘|控制器|打印机|规盒|工作台组件|电子秤|包装[盒箱袋]|座组件|检测头|扫码器|读码器|识别枪|螺环|螺帽|螺柱|螺丝|垫片|垫圈|垫板|支架|插座|接头|接头体|零件|工件|外壳|套筒|开关|手柄|把手|按钮|传感器|卡片|量具|容器|螺[钉母栓]|仪表|设备|通道|阀门|工单|量规|合格[证卡单]|结果[表单卡]|记录[表单本]|清单|标志|标签|枪头|点位|工票|印?章|"
    r"[枪表仪器具架槽箱筐盒瓶罐桶篮袋塔仓盘斗车板座销套环罩帽头棒尺卡片轮管杆钳嘴孔位点区台站库件垫球轴帽键阀盖线单纸表带牌机柜门夹针笔刷刀规塞柱泵块绳口窗])"
    r"(?=$|[的与及和里上下前后中内外侧边面处端底间旁正子空手卡件槽口轮管板安装台轴架首尾顶号段部线托座位工防]|[A-Za-z0-9一两三二四五六七八九十、，。；/（）\-]|沿|朝|平|向|叠|转|翻|举|定位|放|送|移|装|插|推进|推入|拿|取|挂|贴|压|套|推|搁|挪|搬|递|交|对|摆|拧|敲|再|然后|并|直接|将|把|从|慢慢|轻轻|就|用|后|先|过|回|靠|是否|夹|握|至|到|不放|不松|未放|按|踩|扳|拨|扣|触|向|往|朝|开关|检查|核对|观察|判读|读取|瞄准|测量)"
)
_TRADE = re.compile(
    r"(?:装配|质检|作业|操作|搬运|打包|检测|检验|加工|取料|配料|上料|下料|包装|装卸|配送|分拣|转运|检修|焊接|维修)"
)
_ROLE = re.compile(
    r"^(?:工(?!件|具|位|装|艺|序|作|程|厂|单|段|时|况|种|法|号|站|步|装夹|业)|员|人员|师傅|技术员|员工)"
)
_LOADED = re.compile(
    r"^(?:放置?|摆放?|搁|平放|存放|堆放|挂|装|贴|卡|插|安放|插放|套|压|夹|收)(?:在|于|入|至|进|到)[^，。；的]{1,14}的"
)
_GOVERNED = re.compile(
    r"^(?:[\w-]{1,16}?)(?:由|让|被|是由|现在由|要由)(?:[左右双]手|两手|操作[工员者]|工人|作业员)(?:从|先|拿|取|抓|搬|抱|抬|捏|捧|端|夹|拎|提|举|直接)"
)
_ATTRIBUTE = re.compile(
    r"(?:专用|通用|备用|暂存|回收|摆放|存放|存储|分装|放置|装配|取出|拆卸|分选|使用|混放|堆放|加工|放好|交叠|重叠|堆叠|检测|涂装|涂层|取样|清洗|包装|纠缠|缠绕|夹杂|分开|打包|交叉|定位|装好|夹紧|固定|调整|折叠|摆好|捆扎)的(?=[\w-])"
)
_REL = re.compile(
    r"(?:从|由|把|将|拿起|拿取|拿|取出|取|选取|夹取|捡起|是|在|挑出|拣起|一[只片件个把张枚块套根盒卷]|带有|装着)(?:原先|刚刚|刚|已|已经|尚未|完成|容易|难以|相互|互相|成堆|单独|通常|预先|常常|被){0,3}$"
)


# Parse a short sequence of attributes as a unit. A process can be a
# modifier only inside a governed slot AND before a physical/document head.
# For example [quantifier] [measured attribute] [process] [device].
_DIMENSION = re.compile(
    r"温度|压力|流量|气压|液压|湿度|电压|电流|电阻|电气|电极|电源|速度|转速|外径|内径|长度|厚度|尺寸|高度|液位|噪声|扭矩|拉力|粒度|"
    r"焊点|密封性|气密性|外观|质量|安全|磨损|精度|异常|表面|强度|功能|状态|工艺|物料|生产|首件|工序|操作|装配|设备|工件用|工装用"
)
_DOCUMENT = re.compile(
    r"(?:(?:记录|状态|作业|操作|使用|结果|跟踪|信息|清单|工艺|流程|质量|计划|标签|指导|维修)){0,3}"
    r"(?:指导书|说明书|规范书|流程图|图纸|凭证|清单|清册|工票|标识牌|标牌|手册|规程|报告|表格|表单|卡片|单据|[表本卡单牌图册簿])"
)
_SPECIFIC_HEAD = re.compile(
    "|".join(
        map(
            re.escape,
            sorted(
                NOUN_HEADS
                | {
                    "电池",
                    "护罩",
                    "插座",
                    "夹头",
                    "机台",
                    "护板",
                    "探头",
                    "电缆",
                    "触点",
                    "读头",
                    "工装板",
                    "标尺",
                    "套管",
                    "计时器",
                    "仪器",
                    "枪头",
                    "水箱",
                    "旋钮",
                    "按钮",
                    "踏板",
                    "踏键",
                    "系统",
                    "模块",
                    "控制台",
                    "配件",
                    "滑轨",
                    "触发器",
                    "控制杆",
                    "弹簧片",
                    "开关",
                    "保护膜",
                    "面板",
                    "位置传感器",
                },
                key=lambda v: (-len(v), v),
            ),
        )
    )
)
_BUTTON_SLOT = re.compile(
    r"(?:按下|点按|轻按|点击|按压|按动|按|触动|点触|触碰|踩下|踏下|踩|压下|扣动|拨动)(?:一[下次]|[两三四五六七八九十\d]次)?"
    r"(?:控制柜|操作台|机床|面板|靠近|左侧|右侧|夹具|工装|设备|工具|台面|机器|仪表|机台)?(?:上|上面)?的?$"
)
_NOUN_END = re.compile(
    r"^(?:$|的|内|外|间|上|下|里|旁|边|中|处|后|前|面|侧|[，。；、]|拿|放|挂|摆|移|取|贴|交|转|把|再|就|并|先|装|套|送|从|插|搁|不放|直接|对准|对齐|按|踩|扣|拨|推|旋|扭|压|轻|一起|各|沿|朝|在|到|向|往|[一二两三四五六七八九十\d])"
)


def _modifier_slot(left):
    # Strip at most three complete attributes, scanning backwards; never
    # skip an unrecognised noun, which could be a separate object.
    for _ in range(4):
        if _SLOT.search(left) or _BUTTON_SLOT.search(left):
            return True
        for length in (3, 2):
            if len(left) >= length and (
                _PURPOSE.fullmatch(left[-length:])
                or _DIMENSION.fullmatch(left[-length:])
            ):
                left = left[:-length]
                break
        else:
            break
    return False


def _nominal_chain(left, verb, right):
    if not right or not _PURPOSE.fullmatch(verb):
        return False
    if not _modifier_slot(left[-36:]):
        return False
    rest = right[:40]
    for _ in range(4):
        if _HEAD.match(rest):
            return True
        for head in (_SPECIFIC_HEAD, _DOCUMENT):
            if (m := head.match(rest)) and _NOUN_END.match(rest[m.end() :]):
                return True
        if token := (
            _DIMENSION.match(rest)
            or _PURPOSE.match(rest)
            or re.match("式|用|专用", rest)
        ):
            rest = rest[token.end() :]
        else:
            break
    return False


def governed(left, verb, right):
    if not verb:
        return False
    if _nominal_chain(left, verb, right):
        return True
    if verb in ("标记", "划线", "刻度", "定位") and re.search(
        r"(?:移到|移至|对准|对正|对齐|靠近|指向|放到|推到|送到|停在|贴到|转到|调到|转至|放在)(?:第?[一二两三四五六七八九十0-9A-Z]+(?:个|条|号|处|道)?|另一个|左侧|右侧)$",
        left,
    ):
        return not right or bool(re.match("处|点|线|旁|上|位置|下|后|再|并|，", right))
    # Do not detach a job title from its own predicate. A following
    # workpiece/tool noun (检验工件、装配工具) is an independent reading.
    if (
        verb in ("释放", "解锁", "松开", "锁紧", "夹紧", "启动", "停止")
        and re.match(r"^(?:开关|按钮|按键|键|旋钮)", right)
        and re.search(
            r"(?:按下|触碰|点击|点按|按压|单击|按|按动)(?:独立的?|绿色的?|红色的?|同一|另一个|第二个|右侧的?|左侧的?|这个|机台上的?){0,3}$",
            left,
        )
    ):
        return True
    if _TRADE.fullmatch(verb) and _ROLE.match(right):
        return True
    if verb in (
        "后退",
        "前进",
        "返回",
        "回到",
        "启动",
        "停止",
        "上升",
        "下降",
        "复位",
        "前行",
        "移动",
        "转动",
        "退回",
        "点动",
        "开门",
        "关门",
        "行走",
    ) and re.match(r"^(?:按钮|键|开关|手柄|踏板|按键|控制杆|摇杆|指示灯)", right):
        return True
    # A control label describes what the key does. The worker's verb
    # precedes the label. A release or an action on the workpiece is distinct.
    if (
        verb
        in (
            "输入",
            "输出",
            "放行",
            "解锁",
            "上升",
            "下降",
            "给料",
            "退料",
            "补料",
            "切换",
            "复位",
            "结束",
            "返回",
            "执行",
            "装载",
            "卸载",
            "开始",
            "停止",
            "关闭",
            "打印",
            "确认",
            "锁紧",
            "退出",
        )
        and re.match(
            r"(?:按钮|电钮|开关|键|钮|按键|指令键)(?:$|之后|后|上|的|并|一下|一次|和|或|及|各|再|[0-9一二三四五六七八九十次，。；、])",
            right,
        )
        and (
            re.search(
                r"(?:按|点|踩|拨|扳|触|单击|碰|旋转|点击|启动|操作|开关|按键|键|按钮|钮|踏板|操纵)[\w-]{0,12}$",
                left,
            )
            or _SLOT.search(left[-28:])
        )
    ):
        return True
    if (
        verb == "换手"
        and left.endswith(("转", "切", "切转"))
        and right.startswith("柄")
    ):
        return True
    if verb == "取" and re.match(
        r"物手(?:把|将|移|放|继续|保持|仍|再|拿|交|送|向|握|松|抬|伸|递|插|让|跟)",
        right,
    ):
        return True
    if (
        verb == "装配"
        and re.search(r"(?:盒|箱|袋|盘|散|包)$", left)
        and re.match(r"件(?:$|[，。；]|放|移|送|摆|递|并|直接)", right)
    ):
        return True
    if (
        verb in ("紧固", "固定", "锁紧", "夹紧", "压紧", "调节", "限位")
        and re.search(
            r"松开|旋松|拧开|拧松|卸下|拔出|放回|归还|取下|套上|插入|扳松|换上|取出|旋紧|拧紧",
            left[-8:],
        )
        and re.match(
            r"(?:螺栓|螺帽|螺丝|螺母|螺钉|插销|卡扣|夹头|套筒|卡圈|杆|垫圈|环)(?:$|[的，。；]|一|再|后|到|并|至|时)",
            right,
        )
    ):
        return True
    if (
        verb
        in (
            "分离",
            "分开",
            "取出",
            "拿取",
            "抓取",
            "拾取",
            "捏住",
            "拣出",
            "抓出",
            "拿起",
            "拆开",
        )
        and re.search(
            r"(?:难以|难于|容易|方便|不易|很难|不好|易于|不能|不便|便于|无法)$", left
        )
        and re.match(r"的[\w-]", right)
    ):
        return True
    if verb == "扣" and (
        right.startswith(("件", "环", "片", "板", "盖", "带"))
        and _SLOT.search(left[-28:])
        or left.endswith(
            ("塑料", "尼龙", "金属", "卡", "弹簧", "皮带", "搭", "带", "纽", "背", "挂")
        )
        and re.match(r"中|里|内|上|的|[，。；]|从|放|拿|握|取|$|再|按|并", right)
    ):
        return True
    if (
        len(verb) == 1
        and verb in "撕拉折开揭扣拆"
        and left.endswith(("易", "快", "速", "自"))
        and re.match(r"(?:带|膜|条|纸|标签|扣|盖|夹|片|拉链)", right)
    ):
        return True
    if (
        verb in ("标记", "定位", "标注", "打标")
        and re.match(
            r"^(?:线|点|处|刻度|符号|槽|面|孔)(?:$|[左右上下端旁边前后第内外]|独立|处|位置|先|摆|放|插|定位|安装|再|移动|贴)",
            right,
        )
        and _SLOT.search(left[-28:])
    ):
        return True
    if verb == "配合" and re.search(
        r"(?:按|用|以|为|是|采用)(?:松|紧|间隙|过盈|松弛|紧密|宽松|大约)$", left
    ):
        return True
    if (
        verb in ("放", "摆", "叠", "装", "插", "挂", "堆", "排", "置")
        and right.startswith("的")
        and re.search(
            r"(?:散|平|堆|斜|竖|并|倒|错|混|横|交错|分散|分层|随意|成排|悬|组合|紧密)$",
            left,
        )
    ):
        return True
    # Nominal compounds for feed paths, signs, equipment and notices.
    # Do not turn a stage or station name into another body/visual action.
    if verb == "走" and re.match(
        r"^(?:料|纸|丝|刀|带|线|向|针|气)(?:指示|方向|装置|台|架|键|信号|开关|区|位|灯|板|调节|图|槽|机构|速|路径|滚轮|标|按钮|控制|机|辊|轮|通道|导向)",
        right,
    ):
        return True
    if (
        verb == "看"
        and re.match(
            r"^板(?:$|位|处|旁|前|墙|边|区|架|卡|夹|盒|台|站|框|[的上里外]|看|读|检查|核对|辨认|后)",
            right,
        )
        and re.search(
            r"(?:到|到达|走向|向|至|在|从|将|把|取下|拿起|查看|看|看清|接近|面向|靠近|生产|调度|信息|电子|班组|物料|工位|厂内|工单|作业|安全|质量|车间|张贴|现场|告示|检验|管理|门口|工段|线边|一块|一张|数字|展示|物资|循环|数据|状态|排产|宣传|工艺|派工|[A-Z0-9])$",
            left,
        )
    ):
        return True
    # A referenced command is the complement of "not carried out".
    # Preserve its scope even if the command itself starts with a verb.
    if re.search(
        r"(?:未|并未|没|没有|无需|不再|还未|不准备|不打算)(?:做|执行|实施|进行|开始|完成)"
        r"(?:前面|前文|上面|刚才|先前|原来|计划中|后续|随后|之前|文中|指导书中|先前步骤中)"
        r"(?:已|已经)?(?:提到|提及|说明|描述|列出|写|规定|说|记录|要求|标明|安排|指定|注明|描述过|计划)的$",
        left,
    ):
        return True
    if verb in (
        "签字",
        "标记",
        "刻字",
        "印刷",
        "检查",
        "抛光",
        "擦拭",
        "清洁",
        "吸附",
        "打标",
        "研磨",
        "书写",
        "绘图",
        "签名",
        "记录",
        "签收",
    ) and re.match(
        r"^(?:板|纸|笔|棒|布|条|片|块|带|牌|章|栏|格|区|处|页)(?:$|[的里上下旁内外前后边位面处中第、，。；]|拿|后|有无|是否|并|贴|送|放|移|归还|取|挂|收|在|从|对|看|划|使用|向|用于)",
        right,
    ):
        return True
    # A document, instrument or control can be named for an activity.
    # Protect the longest ordinary noun but allow a following predicate.
    if (
        verb
        in (
            "交接",
            "记录",
            "确认",
            "移交",
            "领料",
            "检验",
            "检查",
            "测量",
            "检修",
            "放行",
            "接收",
            "生产",
            "检测",
            "登记",
            "领取",
            "操作",
            "验收",
        )
        and re.match(
            r"^(?:单据?|卡片?|报表|表格|记录表|记录单|清单|台账|手册|卡|规|仪|工单|证书|证明|日志|票据|点检表)(?:$|[上前下的里内外处中、和及与端页]|[，。；]|再|并|后|交|送|取|递|拿|放|移|通过|摆|带|装|插|按|走)",
            right,
        )
        and not re.match(
            r"^(?:单独|单件|单位|单个|卡住|卡扣|卡簧|规定|规范|规格|仪表读数)", right
        )
    ):
        return True
    if (
        verb in ("夹取", "抓取", "取出", "拿取", "握持", "捏取", "取下", "够取")
        and re.search(
            r"(?:轻松|轻易|直接|容易|难以|难于|易于|便于|方便|很难|不好|不易|可|可直接)$",
            left,
        )
        and re.match(r"^(?:出|下)?的[\w-]", right)
    ):
        return True
    if (
        verb
        in (
            "存放",
            "放置",
            "暂存",
            "堆放",
            "摆放",
            "摆",
            "放",
            "悬挂",
            "搁置",
            "安装",
            "装",
            "插",
        )
        and re.search(
            r"(?:将|把|从|在|取|拿|夹|捡)[\w-]{1,13}(?:上|内|里|中|旁|处|外|下|边)$",
            left,
        )
        and re.match(r"^(?:着|好)?的[\w-]", right)
    ):
        return True
    if (
        verb
        in (
            "点检",
            "检查",
            "检测",
            "调节",
            "调整",
            "测试",
            "生产",
            "启动",
            "停止",
            "加工",
            "退回",
            "前进",
            "运行",
            "复位",
            "转动",
            "开",
            "关",
            "装配",
            "清洗",
        )
        and re.match(r"^(?:挡|档|位|模式|位置|状态)(?:$|[，。；]|再|后|时|并)", right)
        and re.search("(?:至|到|入|进|向|在|于|回|切换为)$", left)
    ):
        return True
    if verb in (
        "测试",
        "检测",
        "测量",
        "试验",
        "分选",
        "扫描",
        "校验",
        "称量",
    ) and re.match(
        r"^(?:仪|台|器|机|装置|系统)(?:随后|接着|会|立即|开始)?(?:自动|自行)", right
    ):
        return True
    if (
        verb in ("拉", "压", "扭", "弹", "拉伸", "压缩", "扭转")
        and right.startswith("簧")
        and (
            not left
            or re.search(
                r"(?:的|拿起|取出|抓起|装入|[根把只枚个]|把|将|捡起|更换|插入|放入|[大小粗细新旧])$",
                left,
            )
        )
    ):
        return True
    # A result complement and a guarded state do not start a new event.
    if (
        verb == "走"
        and left.endswith(
            (
                "带",
                "送",
                "运",
                "推",
                "拉",
                "拽",
                "拖",
                "领",
                "拿",
                "搬",
                "取",
                "移",
                "抬",
                "抽",
                "捧",
                "抱",
                "挑",
                "扔",
                "递",
                "提",
                "捡",
                "扫",
            )
        )
        and not re.match("向|到|回|出|入|进", right)
    ):
        return True
    if verb in (
        "移动",
        "滚动",
        "翻转",
        "旋转",
        "转动",
        "掉落",
        "倾倒",
        "滑动",
        "松动",
        "脱开",
        "松脱",
        "滑落",
        "松开",
        "转",
        "滑",
        "移",
        "动",
        "翻",
    ) and re.search(
        r"(?:防止|避免|以免|防着|防其|不让)(?:其|它|物体|零件|工件|产品)?(?:意外|突然|发生|自行)?$",
        left,
    ):
        return True
    if verb == "分开" and re.match(
        r"^(?:查看|目检|目视|核对|检验|观察|比对|核实|判别|检查|读取|辨认)", right
    ):
        return True
    if (
        verb in ("贴上", "贴", "卡上", "签上", "纸上", "片上")
        and re.search(
            r"(?:核对|看|查看|读|检查|辨认|目视|核验|对照|查验|观察)[^，。；]{0,14}(?:贴纸|标|铭|面|表|背|外|图|装箱|标识|标签|工艺|名|卡|试样|样|提示|覆膜)$",
            left,
        )
        and re.match(
            r"^(?:的|所|显示|印有|写|有无|有没有|是否|刻|.*?(?:位数|数字|字母|文字|序号|符号|图案|标记|代码|件号|批号|字符|颜色|号码))",
            right,
        )
        and not re.search(r"随后|然后|再|确认后|检查后|并|之后|接着|将|把", left[-6:])
    ):
        return True
    # "读数" is the observed value in a visual predicate. Protect the
    # noun, never an independent instruction such as 随后读数.
    if (
        (
            verb == "读数"
            or verb == "读"
            and right.startswith("数")
            and not right.startswith(("数字", "数值"))
        )
        and re.search(
            r"(?:看|比较|比对|对比|核对|目视|检查|查看|比对|核实|确认|记录|判断|判读|查验|观察|辨认|核验|读取|读出|目测)[\w-]{0,16}$",
            left,
        )
        and not re.search(
            r"(?:先后|依次|并|再|后来|然后|接着|随后|独立|单独|后|重新|另行|再次|并且|一边|分开)$",
            left,
        )
    ):
        return True
    # Surface/inspection-site names and process results may contain a
    # productive work verb. A noun suffix alone is not sufficient.
    if (
        verb
        in (
            "加工",
            "磨削",
            "打磨",
            "抛光",
            "切削",
            "冲压",
            "贴合",
            "定位",
            "涂装",
            "粘接",
            "装配",
            "检测",
            "测试",
            "检验",
            "观察",
            "检查",
            "测量",
            "试验",
            "调试",
        )
        and re.match(
            r"^(?:面|孔|槽|缝|端|窗|数据|数值|值|报告|结论|结果|参数|记录|信息|曲线|显示|指示|进度)(?!包|板件|给|并|料)",
            right,
        )
        and (
            re.search(
                r"(?:看|读|判断|确认|检|核对|观察|判别|读出|测试|对比|显示|目测|查看|标记|拭|抹|清洗|擦过|擦|研磨|刷|对准|放到|送到|表面|工件|产品|零件)[^，。；]{0,15}$",
                left,
            )
            or re.match(
                r"^(?:面|值|窗|结果|数据|数值)(?:是否|有没有|有无|上|旁|下|前|处)",
                right,
            )
        )
        and not re.search(r"(?:随后|接着|然后|再|另|继续|开始|准备|重新|接下来)$", left)
    ):
        return True
    if (
        verb in ("读", "读数", "读取")
        and left.endswith("的")
        and re.search("比较|对比|读|核对|检查|查看|比对|确认|记录|判断", left)
    ):
        return True
    if (
        verb in ("取", "摘取", "抓取", "拿取", "捏取")
        and re.search(r"(?:容易|方便|便于|难以|不易|易于)(?:摘|抓|拿|捏)?$", left)
        and right.startswith("的")
    ):
        return True
    # The head + locative of a destination (e.g. 套+上) can look
    # like a further imperative. An actual operator or sequence resets it.
    if (
        len(verb) == 2
        and verb[1] in "上下"
        and verb[0] in "盖板套罩座盘夹轴"
        and re.search(
            r"(?:在|至|到|入|于)(?:[\w-]{0,6})(?:定位|复位|保护|导向|测试|调节|校正|密封|防护|安装|连接|装配|固定|夹持|锁紧|冷却|测量)$",
            left,
        )
        and (
            not right
            or right.startswith(("面", "部", "端", "并", "再", "然后", "后", "时"))
        )
    ):
        return True
    if not right:
        return False
    if verb in ("标记", "划线", "打点", "打标", "压印", "刻印", "打孔") and (
        re.match("^(?:笔|器|机|模|针|头|冲子|章|工具|装置)", right)
        or re.search("移回|移至|回到|指向|贴到|移到|退回|对准|对正|对齐", left[-2:])
        and re.match("^(?:原点|起点|终点|位置|刻度|线|区域|处|点|区|孔)", right)
    ):
        return True
    if (
        verb
        in (
            "夹紧",
            "测试",
            "复测",
            "启动",
            "停止",
            "复位",
            "切换",
            "锁紧",
            "确认",
            "测量",
            "检测",
            "定位",
            "打开",
            "关门",
            "开门",
        )
        and re.match(r"^(?:脚?踏板|按钮|按键|键|控制杆|开关|拉杆|手柄|旋钮)", right)
        and re.search(
            r"(?:按|碰|触|踩|踏|压|推|扳|拨|叩|旋|握|拉|用|操作)[\w-]{0,12}$", left
        )
    ):
        return True
    if (
        verb == "用"
        and left.endswith(("专", "通", "备", "使", "常", "待", "选"))
        and right.startswith("的")
    ):
        return True
    if (
        verb in ("放", "摆放", "放置", "存放", "堆放", "摆", "摆好", "摆正")
        and re.search(
            r"[一二三两四五六七八九十0-9][个只件片枚块根盒卷把支](?:单独|独立|整齐|混合|成堆|分开|分散|有序|无序|零散|随意|随便|集中)$",
            left,
        )
        and re.match(r"(?:[、且和并][^，。；]{1,20})?的[\w-]", right)
    ):
        return True
    if len(verb) <= 4:
        tail = left[-1:] + verb + right[:20]
        if _ATTRIBUTE.match(verb + right[:5]) and _REL.search(left[-24:]):
            return True
        if _ATTRIBUTE.match(tail) and _REL.search(left[-25:-1]):
            return True
    if verb in (
        "放",
        "放在",
        "摆放",
        "放置",
        "搁在",
        "摆在",
        "插在",
        "挂在",
        "套在",
        "贴在",
        "装在",
        "固定在",
        "夹在",
        "堆放",
        "存放",
    ) and (m := _LOADED.match(verb + right[:48])):
        if _GOVERNED.match((verb + right)[m.end() : m.end() + 36]) and not left:
            return True
        if re.search(
            r"(?:取|捡|拿|提|抓|拎|抱|搬|抬|捏|夹|拣|端|捧|拾|抽|扛|挑)(?:出|起|走|取|来|下)(?:了)?(?:存|摆|堆|平|暂)?$",
            left,
        ):
            return True
    # A functional name can be nested below another head ("…器包装盒",
    # "…枪支架"). Require a governed head on the left and a finite noun
    # chain on the right; a standalone operator command stays active.
    if (
        _PURPOSE.fullmatch(verb)
        and re.match(
            r"^(?:(?:式|用|专用|的)?(?:手持|识别|读码|扫码|检测|清洗|操作|锁紧|测量|调节|控制|固定|复位)?"
            r"(?:器|枪|台|机|头|笔|规|座|表|架|盒|杆|开关|装置|夹具|控制器))"
            r"(?:的)?(?:包装|防尘|防护|固定|存放|收纳|保护|运输|周转|放置|安装|密封|缓冲)?"
            r"(?:支架|托架|底座|盒|袋|箱|组件|标签|壳体|罩|板|盖|托盘|座|套|封套|衬垫)"
            r"(?=$|的|从|在|放|摆|拿|取|移|上|下|装|直接|送|递|并|再)",
            right,
        )
        and (
            _SLOT.search(left[-28:])
            or re.search(r"(?:带有?|握着|捧着|局部|已有)[\w-]{1,9}的$", left)
            or len(left) > 2
            and _PURPOSE.fullmatch(left[-2:])
            and _SLOT.search(left[-30:-2])
        )
    ):
        return True
    if _PURPOSE.fullmatch(verb) and _HEAD.match(right):
        if _SLOT.search(left[-28:]):
            return True
        # Additional process modifier nested in the same form or label.
        if (
            len(left) >= 2
            and _PURPOSE.fullmatch(left[-2:])
            and _SLOT.search(left[-30:-2])
        ):
            return True
    # A trie can return a shorter action inside a noun compound.
    if (
        len(verb) == 1
        and left
        and _PURPOSE.fullmatch(left[-1] + verb)
        and _HEAD.match(right)
    ):
        return bool(_SLOT.search(left[-29:-1]) or left.endswith(("快", "易", "缓")))
    if (
        len(verb) == 1
        and _PURPOSE.fullmatch(verb + right[0])
        and _HEAD.match(right[1:])
    ):
        return bool(_SLOT.search(left[-28:]))
    return False
