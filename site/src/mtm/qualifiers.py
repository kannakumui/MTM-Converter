"""Parameter statements do not constitute additional operator motions.

The input keeps literal evidence. Work with roles, compatible context and the
two nearest operations, without carrying a measurement through an interruption.
"""

from . import patterns as re
from functools import lru_cache
from .semantic_facts import NUM, apply_facts, review
from .professional import evidence_text
from .semantic import _compatible, _merge
from .sequence import identity, refers
from .ledger import alias

_METRIC = rf"{NUM}\s*(?:厘米|毫米|米|cm|mm|m(?![a-z]))"
_WEIGHT = rf"(?:{NUM}|半)\s*(?:千克|公斤|克|kg|g)(?![a-z])半?"
_LEN = re.compile(_METRIC, re.I)
_MASS = re.compile(_WEIGHT, re.I)
_DIM = re.compile(
    rf"(?:[长高宽厚]度?|主尺寸|直径|尺寸|边长|规格)\s*(?:为|约|达|[:：])?{_METRIC}",
    re.I,
)
_CLEAR = re.compile(
    r"(?:取[走出下]|拿[起出走]|按[下压动]|启动(?!键|按钮)|踩[下踏]|检查|确认|核对|目视|读取|拧紧|压紧|弯腰|蹲下|坐下|站起|上楼|步行|行走|走向|走到|放入|放下|放在|摆放到|搬到|装入|移入|插入|撕开|剥离|剪断|拣起|独立|另行|重新)"
)
_TRANSFER = re.compile(
    r"(?:再|又|另|随后|然后|接着|接下来|紧接|最后|单独|分开|改为|转而|仍握|已握|已拿|已持|手[中里上]|拿着|握着)"
)
_GRIP = re.compile(
    r"(?:很|非常|比较|不|极|挺|很不|特别|相当|太)?(?:易|容易|方便|便于|好|难|费劲|难以|不易|不便)(?:用手)?(?:抓|握|夹|拿|捏|拣)(?:住|取|起)?(?:的|的很|到|起来)?$"
)
_ATTRIBUTE = re.compile(
    r"(?:重量|单重|总重|净重|重约?|合计|共重|合重|有|只有|连同|加上|约为|称重|仅有|大约|一共|合起来|共|为|约|达|只有|总计)"
)
_MANNER = re.compile(
    r"(?:松配合|紧配合|大约放置|紧密配合|松弛配合|允许有?松动|允许偏差|公差|间隙|位置不限|位置随意|精度不限|对位置没要求|不要求对准|无需对准|不需对准|不要求精确|不用对准|不用对位|无定位要求|不需定位|无需定位|不必定位|不用定位|不需用力|配得紧|配得松|随便放即可)"
)
_PATH = re.compile(
    r"单程|往程|返程|回程|去程|伸手|手伸|手距|手程|指尖|手臂|指头|手指|食指|"
    r"(?:手|臂|指)(?:的|部|去|要|往|从|向|走|伸|前|离|移|需|够|到|挪|探|每|最)|"
    r"距(?:离|手)|相距|间距|路程|行程|路径|半径|相隔|够取|够到|够的|去够|取时|放时|移时|取送|取放|最远|最大手|最长|单次|每趟|每圈|每转|离手|手最远"
)
# Require a measurement at the end. A measured trip to a named target or
# a transfer with an explicit patient remains available to the motion parser.
_ELAPSED = re.compile(
    r"(?:挪|送|搬|端|移|移送|移动|放置|递|运)(?:去|来|过去|回来|过来|回去|动)?了?$"
)
_STROKE = re.compile(
    r"单程|来回|每趟|每圈|每转|每遍|每个?字符|每次|工作行程|一去一回|单次行程|往返|执行行程"
)
_TOOL = re.compile(
    r"归还|归架|回挂|放回|挂回|塞回|搁回|还[回时]|取送还|取送回|取放回|送回|取用还|放还|还原|回程|返程|取、|拿、"
)
_LOC = re.compile(
    r"(?:在|位于|从)?[^，。；]{1,12}(?:台|桌|工位|工装|工序|工作区|工段|机器|机|架|料盒|料盘|线上|设备|货架|料斗|料筐|料箱)(?:前|旁|旁边|边|边上|前面|上|上面|内|里|下方|处|左侧|右侧)"
)
_BARE = re.compile(
    rf"(?:有|长|大约|仅|约|共|总共|为|是|实际|约为|[:：=]|各|走|走了|各为|各走|了|需|只|超过|最远|一共|距离|相隔)*{_METRIC}",
    re.I,
)


# A material can be introduced before the action. Require an attributive
# phrase with an actual noun and no finite operation after it. Identify this
# before extracting action heads, and use the *same* identity when attaching it.
_NAMED_MASS = re.compile(
    rf"(?:(?:该|本次|这种|当前|本工位|所用|所取)?(?:材料|工件|零件|物料|物体|部件|零件名称|对象|待取件)(?:是|为|为一件|为一只|是一个|[:：]))?"
    rf"(?:[一1](?:个|只|盒|箱|张|条|台|片|件|根|块|支|袋|包|捆|套|把|枚))?"
    rf"(?:单件|整件|单只|单张|单个|总|净|实际)?(?:重量|质量|重)?(?:是|为|约|大约|约为|达|为每件|不足|不到)?\s*{_WEIGHT}(?:左右|重)?的"
    r"(?P<part>[\w-]{1,16}?)(?:(?:摆放|排得|摆得|排列|平铺|摆列|散放|叠放|叠得|码放|放置)(?:很|十分|较|非常)?(?:整齐|杂乱|有序|分散|密集))?",
    re.I,
)
_NAMED_GRIP = re.compile(
    r"(?:[一两二三四五六七八九十0-9]+[个只片张把件枚粒颗根支条台盒块袋副卷套])?(?:(?:[一两三四五六七八九十0-9]+(?:小|大|整)?(?:串|捆|叠|组|堆|把|箱|群|包|对|排|层))?(?:互相|相互|容易相互|容易互相|彼此|松散|紧密|散乱)?"
    r"(?:缠绕|纠缠|勾住|缠在一起|叠在一起|粘在一起|交叠|混放|散乱堆叠|交错|交叉放置|独立摆放|单独摆放|单独放置|整齐摆放)|"
    r"(?:很|非常|特别|比较|相当|不太|不|很不|极)?(?:容易|易于|便于|能直接|好|难|难以|不易|不好|不便)(?:用手)?(?:抓取|捏起|拿取|抓起|夹取|抓|握|拿|捏))的(?P<part>[\w-]{1,15})"
)
_ASSERTED = re.compile(
    r"(?:然后|随后|后再|接着|同时|再次|仍然|仍在|才|依次|另行|走到|进行|启动(?!键|按钮|开关)|停止(?!键|按钮|开关)|打开|关闭|移位|复位到|松手|取走|跌落|滑入|落入|目视|按要求|要求|需要|只需|加工完|焊接好|锁住|压下|抬升|上升|下降|滑动|推开|[一两二三四0-9]次|右手|双手|左手|工人|操作者|作业员|机器自动|已经|开始|分别|移动|方向|取出|抓起|抓住|拿起|取下|靠近|捏起|放下|松开|递给|交给|翻转|调整到|有无|是否|检查是否|按下|按动|拨动|转动|旋转|贴合|到位|加上|安装到|拧紧|往返|定位好|后移)"
    r"|(?:搬|装|放|贴|移|拿|取|夹|压|推|送|落|挂|塞|运|提|抬|倒|扔|铺|摆|插|转|抱|搁|卸|翻|抓|举|抽|夹|走)(?:到|至|在|下|起|好|进|入|走|出来|出去|回|出|上|给|开|了)"
    r"|(?:从|把(?!手)|将|在|往|朝[上下前后左右]|(?<!导)向[上下前后左右内外]).{1,12}$"
)
_UNNAMED = re.compile(
    r"(?:空|它|其|这|该|其中|其中的|这个|这件|那|单独|其中的一个|起|平移|移动|约|往前|然后|随后|整块|整把|将其|提|先|一起|调整|仔细|随意|随便|轻轻|大约|直接|小心|分别|共同|同一|往[上下左右]|手指)*"
)
_QTY_ONLY = re.compile(
    r"(?:这|那|其中|其中的|随手|同)?[两一二三四五六七八九十0-9]+(?:个|件|粒|根|枚|张|条|片|块|套|个|台|箱|包|盒|袋|捆|卷|串|支|只|颗|把)(?:单独|一起|随意|随便|平移|直接|马上)?"
)


@lru_cache(maxsize=256)
def introduction(q):
    if len(q) > 54:
        return None
    if _MASS.search(q):
        m = _AT_REST.fullmatch(q) or _NAMED_MASS.fullmatch(q)
        if not m:
            # A copula or an initial disposal phrase supplies the
            # measured item. No action inside the part may be discarded.
            m = _NAMED_MASS.fullmatch(
                re.sub(
                    r"^(?:是|这是|接下来是|现在是|(?:把|将)(?:[\w-]{1,9}(?:台|桌|柜|地面|料盒|架|盘|箱)(?:上|内|中|里)(?:的)?)?)",
                    "",
                    q,
                )
            )
        tag = "mass"
    elif "的" in q:
        m = _NAMED_GRIP.fullmatch(q)
        tag = "grip"
    else:
        return None
    if not m or _ASSERTED.search(m["part"]) or _MASS.search(m["part"]):
        return None
    return tag, m["part"]


def _implicit(obj):
    return bool(
        not obj
        or refers(obj)
        or len(obj) < 25
        and (_UNNAMED.fullmatch(obj) or _QTY_ONLY.fullmatch(obj))
    )


@lru_cache(maxsize=384)
def kind(text):
    """Only classify full, non-agentive clauses. Unknown verbs remain actions."""
    q = text.strip(" ，。；")
    if re.fullmatch(r"(?:按|采用|以)(?:松弛|紧密|松|紧|间隙|过盈)配合", q):
        return "fit"
    if re.fullmatch(
        rf"(?:同一动作|这一步|本动作|该动作|上述动作|相同动作|这个动作|同样的动作)?(?:共计|总共|合计|一共|共|连续|反复|重复|接连|总计)(?:重复|连续)?(?:操作|执行|进行|做|完成|循环)?(?:了)?{NUM}(?:次|遍)",
        q,
    ):
        return "cycles"
    if re.fullmatch(
        r"(?:明确|要求|实际|属于|判为)?抓取(?:难度)?(?:为|是|很|较|比较)?(?:容易|困难|满手)",
        q,
    ):
        return "grip"
    if re.fullmatch(
        r"放得(?:大致|随意|随便|松散|大概|大约|粗略)(?:点|些)?(?:就行|即可|就好|就可以了?)",
        q,
    ):
        return "fit"
    if re.fullmatch(
        r"(?:不|没有|不需|不用|不要求|不需要|不必|无须|无需)(?:再|另外)?(?:逐个|逐件|逐一|一一|分别|单件|单个|每件|每个)(?:分发|分配|分开|分离|分拣|放置|摆放|定位|对准)",
        q,
    ):
        return "fit"
    if not q or len(q) > 76 or re.search("[，,；。]", q):
        return ""
    if material := introduction(q):
        return material[0]
    if re.fullmatch(
        r"(?:两者|三者|上述两点|这几处|几个点|这两处|两处|各点|这些点|[二两三四0-9]个点)(?:均|都|在|位于|同在){1,3}(?:同一|同一个|一个|正常的同一)(?:正常)?(?:视野|视野范围|视区|画面)(?:内|中|之内|之中)?",
        q,
    ):
        return "visual"
    if re.fullmatch(
        r"(?:工位|操作台|工作台|设备|控制台|仪表盘|机台|机床|控制箱|面板|操作面板|工装|机器)(?:上|边|旁|一侧|正面)?(?:配有|设有|装有|带有|安装有|装着)(?:一|二|两|三|四|[1-9])?(?:个|只|套|支)?[^，。；]{0,8}(?:按钮|开关|按键|键|档杆|手柄|拉杆|控制杆|旋钮|拨杆|控制器|传感器|指示灯|踏板)",
        q,
    ):
        return "scene"
    if re.fullmatch(
        r"(?:[左右双]手|手|始终|仍然?|保持|全程|中途){0,3}(?:不|未|没有)(?:释放|放开|松开)(?:物体|工件|该件|它|此件|同一物件)?",
        q,
    ):
        return "continuity"
    if re.fullmatch(
        r"(?:相互|互相|彼此|有点|紧密|整齐|松散|紧紧){1,2}(?:缠着|缠绕|交叠|交错|重叠|缠在一起|贴在一起|叠放|叠在一起|勾连|挤在一起|勾住|相连|粘连|黏连|粘在一起|卡在一起|堆叠)(?:着|的|状态)?",
        q,
    ):
        return "grip"
    if re.fullmatch(
        r"(?:仅|只|只是|本次仅|这次只|没有额外操作仅)(?:作|进行|做|为|用作)(?:普通|一般|最后|最终)?(?:初步|大致|简单)?(?:定位|移放|对齐|放置|导向|辅助定位)(?:用途|而已)?",
        q,
    ):
        return "fit"
    if re.fullmatch(
        r"(?:手|手指|双手|左手|右手)?(?:一直|保持|仍|始终|继续|依旧|依然|全程){1,3}(?:对(?:它|其|同一件|该零件|同一物体)的)?(?:控制|接触|抓持|抓握|夹持|握持|握住|捏住|拿住|托住|抱紧|握紧|抓牢|拿着|夹住|原来的抓握|原握持方式)(?:不变|不动|不放|状态)?",
        q,
    ) or re.fullmatch(
        r"(?:手|两手|双手|手指|右手|左手)(?:仍|持续|一直|始终)?(?:不|未|没有)(?:松|松开|松手|放开|离开)(?:过|原物|物件)?",
        q,
    ):
        return "continuity"
    if re.fullmatch(
        r"(?:同一|这|上述|一个|两个|两|三个|三|[1-3]|两次|全部|各|所有|两个点|三个点){0,2}(?:点|位置|特征|标记|检验点|个点|个孔|项|项检查|处|个标记|个特征|次)?"
        r"(?:均|都|分别|仅|只|属于|需要?|在|要|同时|合并|各|是|可|同一|一个|正常|视野|中|内|一起|构成|做|作|组成|进行|形成|共同|轮廓|整体|的|一次|1次|简单|是非|独立|单独|两次|单一){1,13}"
        r"(?:判断|轮廓|整体|三角形|是非判定|形状|视野内|视野中|视野范围内)",
        q,
    ) and not re.search(
        r"目测|比对|检查是否|观察|复核|是否|有无|出现|再次|去看|读取|核对|有没有", q
    ):
        return "visual"
    if re.fullmatch(
        r"[\w·-]{1,14}(?:工位|工作站|作业区|工作区|工作位置|工段|工序|区域|工位旁|工位上|线上|组装线)",
        q,
    ) and not re.search(
        r"按|移|去|送|到|走|向|回|转身|抬|搬|步|递|从|人|抓|拿|取|拧|切换|操作员|换|至|站在|离开|进入|装入|放入|放在|放上|放回|送回|放置|摆在|搁在|置于|落在|投入|装在|将|把",
        q,
    ):
        return "scene"
    if re.fullmatch(
        r"(?:趁|在|当|待|等到)?[\w-]{0,9}(?:传送带|设备|机器|机|机构|系统|工装|滑台|生产线|滚筒|传送链|机械臂|主轴)(?:已经|仍然|还|暂时|完全|已|保持)?(?:静止|停止|停稳|固定|不动|关闭|打开|空闲|处于原位)(?:期间|状态|时|后|的时候)?",
        q,
    ) and not re.search(
        r"按|转动|拉|推|打开.{1,8}机|将|把|给|令|使|检查|确认|观察|操作员|再次|启动|取出|放|搬",
        q,
    ):
        return "scene"
    if re.fullmatch(
        r"(?:作为|用作|用来(?!回)|以便|便于|是为了|用途是|供|用于|目的是|为了|仅用于)(?:后续|下一步|下一道|下道|以后|之后|后面|别处)?[\w·-]{1,18}",
        q,
    ) and not re.search(
        r"方法|办法|方式|操作|实际|另外|然后|随后|手|继续|再|按下|拿起|送入|装入|放到|取出|完成|开始|独立",
        q,
    ):
        return "continuity"
    if re.fullmatch(
        r"(?:短暂|略作|稍作|中途|中间|在此|稍微|短时|暂时|短时间|短暂地)?(?:停顿|停下|停留|暂停|稍停|停一下|稍作停顿|到位|站稳|移动到位)(?:一下|片刻|后|之后|以后的?|了一下|了一会儿)?",
        q,
    ):
        return "boundary"
    if re.fullmatch(
        r"(?:再|然后|随后|接着)?(?:松开?|收回|抬起)(?:脚|脚尖|脚掌|手指|手掌|食指|拇指)(?:后)?",
        q,
    ):
        return "withdrawal"
    if re.fullmatch(
        r"(?:[左右双]手|手|手指|指尖|拇指|食指|脚|脚尖)?(?:离开|收回|移开|挪开|抬起|离开了|放开|抬开|缩回)(?:手指|手掌|手|指尖|脚尖|脚|食指|拇指)(?:后|之后)?",
        q,
    ):
        return "withdrawal"
    if re.fullmatch(
        r"(?:现|目前|本次|工人|操作者|操作员)?(?:在|位于)[\w·-]{1,14}(?:工段|工位|作业区|区域|操作区|区|线旁|线边|线上|区内|车间|工作站|现场|工位上|工作区内)",
        q,
    ) and not re.search(
        "然后|伸手|按下|拿起|转身|移到|放到|走到|到达|进入|走进|拿出|取出|把|将", q
    ):
        return "scene"
    if re.fullmatch(
        r"(?:仍然?|接着|继续|接下来|随后|然后|此时|同样)?(?:用|沿用|使用|以|改用|换用)(?:同一只)?(?:左手|右手|双手|两手)",
        q,
    ):
        return "scene"
    if re.fullmatch(
        r"(?:所有|上述|前后|整个|全部|两|这两|这几|这几项|全程){0,2}(?:动作|阶段|步骤|操作|步|过程|控制|取放|运行)?(?:保持|始终|全程|始终保持|一次|一次性)?(?:连贯|连续|不中断|不间断|一气呵成|不分开|接连|没有中断)(?:完成|进行|操作|执行)?",
        q,
    ):
        return "continuity"
    if re.fullmatch(
        r"(?:两个?|这两|各个?|不同的?|[2-9]个?)(?:个|处)?(?:目标|目的地|落点|位置|动作|目标位置)(?:各自|分别|彼此|互相)?(?:独立|分开|相同|同一|相互独立|单独|不一样|不同)(?:进行|完成|定位|操作|处理)?",
        q,
    ):
        return "continuity"
    if re.fullmatch(
        r"(?:全|整个|从头到尾|全部|这段|这个|操作|全段)(?:过程|取放|动作|操作|移动|行程|期间|步骤){1,2}(?:中|内|期间|之中)",
        q,
    ):
        return "scene"
    if re.fullmatch(
        r"(?:全程|中途|整个动作|这次|本次|始终|只有|只有这){1,2}(?:只有|仅有|只有这|仅)?(?:一个|同一个|唯一的?)(?:放置|移放|定位|放下|最终)?(?:目标|目标位置|目的地|落点|位置|终点|放置点)",
        q,
    ):
        return "continuity"
    if re.fullmatch(
        r"(?:手腕|手|[左右]手|手掌|腕部)?(?:随之|顺势|途中|同时|边移边)(?:翻转|翻面|转正|摆正|翻过来|调正|转过来|调整姿态|调转方向)(?:过来|一下)?",
        q,
    ):
        return "orientation"
    if (
        _MANNER.fullmatch(q)
        or re.fullmatch(
            r"(?:摆放|放置)?(?:落点|位置|方位|朝向|方向|精度)(?:没有要求|无要求|随意|任意|不限|无所谓|不重要)",
            q,
        )
        or re.fullmatch(
            r"(?:[大粗]致|随意|随便|大概|大约|平稳|靠边)(?:放|搁|摆)(?:置|下|好)?(?:即可|就行|就可以|便可)",
            q,
        )
        or re.fullmatch(
            r"(?:不需(?:要)?|不用|无需|不必|不要)(?:准确|精确|特意)?(?:放正|对正|对中|定位|对齐|对准|施压|对位|对位置|校准|精确)",
            q,
        )
        or re.fullmatch(r"[^，。]{1,12}配得[紧松]", q)
        or re.fullmatch(
            r"(?:[一-龥]{1,5})?(?:之间的?|配合)?(?:公差|间隙|误差)(?:为|约|是|只有|约为|在|[:：±])?[\d.±]+(?:mm|毫米|cm|厘米)(?:以内|左右|以下)?",
            q,
            re.I,
        )
    ):
        return "fit"
    if re.fullmatch(
        r"(?:整个|全|这次|中间|整段|全部|全程)(?:取放|搬运|操作|动作|过程|工序|取送)?(?:一直|都|保持)?(?:连续|连贯|不停顿|不间断|一气呵成|没有停顿|没有停下|不中断)(?:进行|完成)?",
        q,
    ):
        return "continuity"
    if re.fullmatch(
        r"(?:本|每|每一)(?:箱|批|包|筐|盒|盘|组|层|袋)(?:装的是|装有|共装|含有|包含|共|有|内含|内有|放有|计|为|包括|是)"
        + NUM
        + r"(?:件|个|只|包|卷|盒|本|支|张|根|批|组|管|瓶|盘|颗|枚|袋)[一-龥A-Za-z0-9]{0,9}",
        q,
    ):
        return "batch"
    if re.fullmatch(
        r"(?:[两二多几]个?|不同的?|相同的?)?(?:目的地|目标位置|目标|放置位置|定位点)(?:是|要|需)?(?:不同|相同|一致|分开|不一样|分开算|不相同)",
        q,
    ):
        return "continuity"
    if re.fullmatch(
        r"(?:两|二|每|各|这两)(?:处|个|个目标|个不同的)?(?:位置|地点|地方|工位|放置点|目标点)(?:都|均|各自)?(?:有|要|须|需|应|需要)(?:停留|停一下|停顿|暂停|停下|逗留|放稳|校对位置)",
        q,
    ):
        return "continuity"
    if re.fullmatch(
        r"(?:用手|手|左手|右手|抓取|拿取|拾取|夹取|抓握)(?:难度|条件|方式|情况)?(?:[为是很较均:=：]|比较|非常|十分|特别|相当|很不){0,3}(?:难|困难|较难|容易|轻松|不易|费劲|难以抓取|难抓|简单|不方便|方便|一把抓)",
        q,
    ) or re.fullmatch(
        r"(?:物料|物品|零件|产品|工件|样件|制件|配件|材料|零部件|部件|各件|这些|它们)?(?:原本|全部|在一起|随意|相互|互相|很|特别|杂乱|散乱|凌乱|堆叠|都|彼此){0,3}(?:杂乱|散乱|混放|堆放|叠放|散放|重叠|粘在一起|混杂|堆在一起|排列整齐|摆放整齐|相互缠绕|挤在一起)",
        q,
    ):
        return "grip"
    if re.fullmatch(
        r"(?:大致|大概|粗略|大约|随意)(?:放置|摆放|定位)|(?:紧密|松弛)(?:定位|放置)", q
    ):
        return "fit"
    if re.fullmatch(
        rf"(?:[左右双]?手|伸手|指尖|手指)(?:向[前左右上下外])?(?:要|仅需|只要|只需|需)?(?:伸出|伸|探出|移动|伸出去)?(?:去|了|约)?{_METRIC}(?:就|即可|才|可|刚好)?(?:能|能刚好|刚好)?(?:够到|触及|触到|碰到|接触到|够得着)(?:[一-龥A-Za-z0-9]{{0,10}})",
        q,
        re.I,
    ) and not re.search("按下|抓住|推动|拿起|放入|扳动|再|并|接着", q):
        return "reach"
    if re.fullmatch(
        r"(?:这|前后)?(?:每|各|两|二|2|三|3)(?:个|处|回|次|段|趟)(?:动作|移送|接触|移放|定位|放置)?(?:都|各自|分别|均|各)?(?:是|要|需要|有|要求|有各自的)?(?:独立的?|共同的?|相同的?|不同的?|单独的?|一致的?)?(?:位置|定位|目标|精度|落点|定位点|目的地)(?:要求|要求不同|需定位|相同|不同)?",
        q,
    ):
        return "continuity"
    if re.fullmatch(
        r"(?:拉开|关上|打开|开着|半开|敞开|空|锁好|已经?打开|移开|关闭|放好|装好)的[^，。；]{1,15}?(?:中|内|里|上|旁|旁边|下面|侧面)(?:原先|原来|已经?)?(?:有|放着|装有|放有|摆着|挂着|堆着|存放着|搁着|立着).{1,22}",
        q,
    ) and not re.search(
        r"再|并|取出|手持|拿起|抓取|放进|移走|送到|按下|压下|检查|确认|拧紧|装入|旋转|抬起",
        q,
    ):
        return "scene"
    if (
        _MASS.search(q)
        and not _CLEAR.search(q)
        and not re.search(
            r"称一下|核实|核对|秤重|测量|测得|查看|上秤|搬运|拿|提起|取|送到|摆到|挪|一边|拉动|放在|放到|装入|倒入|重量差|添加|每次|加入|加注",
            q,
        )
    ):
        if _AT_REST.fullmatch(q):
            return "mass"
        if re.fullmatch(
            rf"[\w·-]{{0,20}}?(?:连同|含|带|包括|连|加上|随|含有)?(?:外?包装|盒|箱|袋|托盘|料盘|箱子|包装箱|料筐|筐|夹具)?(?:后|在内)?(?:总共|总计|净|一共|共|合|总|实际|合计)?(?:重量|质量|重)(?:为|约|约为|是|等于|达到|[:：=])?\s*{_WEIGHT}(?:重|左右|整)?",
            q,
            re.I,
        ):
            return "mass"
        if re.fullmatch(
            rf"(?:单[个件只片颗盒箱枚条支块套袋粒]|每[个件只片颗盒枚条支块袋箱])?{_WEIGHT}的?[^，。；]{{1,18}}(?:排得|摆得|摆放|排列|平铺|摆列|散放|叠放|叠得)(?:很|非常|比较|特别)?(?:整齐|杂乱|有序|分散|密集)",
            q,
            re.I,
        ):
            return "mass"
    if _CLEAR.search(q) or _TRANSFER.search(q):
        return ""
    if _LOC.fullmatch(q) and not re.search(
        "把|将|到|移|搬|放|取|抓|捡|贴|送|走|拿|拧|扳|推|操作|拉|插|点|拨|开|合|关|转|看|读|检|组装|拆|擦|举|蹲|松|踏|按|站|刷|夹住|扫|(?:搁|摆|挂|靠|叠|铺|平铺)在",
        q,
    ):
        return "scene"
    if re.fullmatch(
        r"(?:距.{1,7}|相距.{1,7})?(?:的)?.{1,16}(?:[里中内上]有|放有|摆有|放着|装有)(?:一?[个件只片枚条块]?)?.{0,12}(?:难抓|难拿|难捏|容易抓|不好拿|难以抓取|易抓|容易抓取)的.{1,12}",
        q,
    ) and not _CLEAR.search(q):
        return "grip"
    if _GRIP.search(q) and not re.search(
        r"拿起|取出|拿出|抓起|放[到入]|拎起|提起|取了", q
    ):
        return "grip"
    if (m := _MASS.search(q)) and not q[m.end() :].strip(
        "上下左右而已重罢了。，的多整"
    ):
        prefix = q[: m.start()]
        if (
            len(prefix) < 25
            and not re.search(
                r"按|搬|举|抬|拿|取|提|称出|(?<!包)装|递|放|推|拉|加注|倒入|夹起|捞|抓取|测量",
                prefix,
            )
            and (not prefix or _ATTRIBUTE.search(prefix) or len(prefix) <= 7)
        ):
            return "mass"
    if (
        _DIM.search(q)
        and _LEN.search(q)
        and not re.search(
            "取|搬|提|挪|抬|放|拿|抓|画|量取|测|看|验|切|裁|锯|剥|剪|拉|推|擦|磨|刷|打|按|钻|弯|转|装|折|穿|压|绕|旋|刮|插|走|拧|划|移动|移到|送到|搬到",
            q,
        )
    ):
        return "size"
    if not _LEN.search(q):
        return ""
    tail = re.sub(r"(?:左右|上下|远|长|罢了|而已|即可|就行|整)$", "", q)
    measures = list(_LEN.finditer(tail))
    if not measures or measures[-1].end() != len(tail):
        return ""
    stem = tail[: measures[0].start()]
    if re.search(
        "走路|后退|倒退|迈步|跨步|往前走|向前走|前行|绕行|退后|向后走|行进|进退|登上|左转|右转|跑|起身|前进",
        stem,
    ):
        return ""
    if re.fullmatch(
        r"(?:按压|压合|切割|刮削|刮|划|敲|打|拧|剪|锯|刷|擦|拉|推|执行|锉|压|涂|冲|扳)(?:时|的|一次时)(?:手|手指|工具)(?:行程|走|移|移动|走了|移了|移动了)",
        stem,
    ):
        return "stroke"
    if _TOOL.search(stem) and re.search(
        "各|和|均|、|最长|最远|行程|回程|返程|距离", stem
    ):
        return "tool"
    if _STROKE.search(stem) and not re.search(
        "夹紧|单向|旋转|转动|摇动|手拧|按|打磨|擦|写|折|撕|剥|刮|刷|拉|推|敲", stem
    ):
        return "stroke"
    if re.search(
        r"(?:按|触|拉|推|刮|擦|切|夹紧|剪|摇|旋|转动|刷|磨|锯|划|送丝|敲|写|握住|装配|剥|撕|折|扳|切|上升|涂|压|插|搅|滑|缠|绕|拿起|打|拧|捏|抹|抽|换|挑|拨|踩|拍|卷|翻|拣|接|单向|冲)",
        stem,
    ):
        return ""
    if _PATH.search(stem) or _BARE.fullmatch(tail) and not stem.startswith("走"):
        return (
            "reach" if re.search(r"伸|探|够|离手|距手|手到|相隔|手距", stem) else "path"
        )
    if (
        _ELAPSED.search(stem)
        and (len(stem) <= 6 or "手" in stem)
        and not re.search("向|往|把|将|从|再|后|了又|沿|转|原地", stem)
    ):
        return "travel"
    return ""


# Static descriptions can introduce an object before a sentence about
# its acquisition. Keep the subject so the mass cannot leak to a neighbour.
_AT_REST = re.compile(
    rf"(?:单件|总|净|每件|单个)?(?:重量|重|质量)?(?:为|约|有)?\s*{_WEIGHT}(?:重|左右)?的"
    r"(?P<part>[\w·-]{1,14}?)(?:一直|本来|原先|目前|现在)?(?:堆放|平放|叠放|摆|散落|堆|存放|纠缠|缠|装|平铺|躺|竖|横放|混)?在"
    r"[\w·-]{1,14}?(?:里|中|内|上|边|旁|下|间|外|前|侧|面|处|底部|顶部|底层|上层|中间|下面|前方|中央|上面|侧面)",
    re.I,
)


def _subject_matches(a, q, tag):
    # Reject an attribute explicitly describing a different part. Short class
    # references such as “该件” still require temporal and hand compatibility.
    if tag not in ("mass", "size", "grip"):
        return True
    if material := introduction(q.split("，", 1)[0]):
        from .carry_path import same_item

        obj = a["object"].split("从", 1)[0]
        return bool(
            _implicit(obj)
            or same_item(material[1], obj)
            or material[1] in evidence_text(a)
        )
    if tag == "mass" and (state := _AT_REST.fullmatch(q.split("，", 1)[0])):
        return (
            refers(a["object"])
            or alias(a["object"], state["part"])
            or state["part"] in evidence_text(a)
            or (
                not a["object"]
                and bool(re.search(r"取一|挑出|拿起一|捏起一|拣出", evidence_text(a)))
            )
        )
    m = re.match(
        r"^(?:这|该|此|那)?(?:件|个|块|支|只|枚|根|条)?(.{1,12}?)(?:的)?(?:总重|净重|单重|重量|质量|重(?![量物心板块锤])|长|宽|厚|尺寸|很好抓)",
        q,
    )
    if not m:
        return True
    name = m[1]
    # Match both ends on the material name, independent of classifiers and
    # inclusive packaging. A differently qualified item must not inherit it.
    if tag == "mass":
        term = re.sub(
            r"(?:带|含|连同|包括|加上|连|随)(?:外?包装|盒|箱|袋|托盘|料盘|箱子|包装箱|料筐|筐)(?:在内|后)?(?:一共|合计|总计|总|共)?$",
            "",
            name,
        )
        term = re.sub(
            r"^(?:单|该|一|每|这|那|1)(?:个|件|只|片|颗|盒|枚|条|支|块|袋|箱|根|把|套|包|筐|瓶|台|卷)",
            "",
            term,
        )
        other = re.split(r"从|拿起|移到|送到", a["object"])[0]
        other = re.sub(
            r"^(?:该|一|同一|这|那|1)(?:个|件|只|片|颗|盒|枚|条|支|块|袋|箱|根|把|套|包|筐|瓶|台|卷)",
            "",
            other,
        )
        other = re.sub("^(?:带|含|连)(?:外?包装|盒|箱|袋)的?", "", other)
        from .carry_path import same_item

        if re.fullmatch(
            "板|棒|筐|袋|箱|管|纸|片|环|杆|盘|卷|盒|桶", other
        ) and same_item(term, other):
            return True
        if (
            len(term) >= 2
            and len(other) >= 2
            and (
                term == other
                or (term.endswith(other) or other.endswith(term))
                and not re.search(
                    r"[A-Z\d]|[黑白黄蓝红绿]|[左右前后]侧|[大小]号", term + other
                )
            )
        ):
            return True
    if refers(a["object"]) and re.match(
        r"(?:一|1|这|该|此)[台盒枚颗张只件块支包袋盘根支卷]", name
    ):
        return True
    if tag == "size" and _DIM.match(q):
        return True
    if len(name) < 2 or re.fullmatch(
        r"物料|部件|零件|组件|物体|工件|制品|产品|物品|整把|每[颗件个枚片块节管瓶只根份盒包张支条卷]|单[件颗个枚片块管瓶只根份盒包张支条卷]|这个|整[包箱件盘筐盒卷套袋]|一共|实际|合计|合起来|总计|一个|共计|含包装",
        name,
    ):
        return True
    noun = name.removesuffix("子")
    if re.fullmatch("箱|盒|袋|盘|包|卷|筐|篮|桶|托盘|组|罐|车|瓶", noun) and re.search(
        rf"(?:整|满|一|1|这|那|连|把|将|提起|搬起|搬运|拎起|拿起|端起){noun}",
        evidence_text(a),
    ):
        return True
    return (
        alias(a["object"], name)
        or name in evidence_text(a)
        or bool(noun and a["object"].endswith(noun))
    )


def _accept(tag, a):
    f = a["actionFamily"]
    if tag in ("mass", "size", "grip"):
        return f == "A"
    if tag == "visual":
        return f == "VA"
    if tag == "withdrawal":
        return f == "B"
    if tag == "fit":
        return f in ("A", "H", "P")
    if tag == "stroke":
        return f == "Z"
    if tag == "tool":
        return f == "H" or (f == "P" and _TOOL.search(evidence_text(a)))
    if tag == "travel":
        return (
            f == "Z"
            and a["parameters"].get("类型") != "固定或松开"
            or f in ("A", "H", "P")
            and bool(a["target"] or _PATH.search(evidence_text(a)))
        )
    if tag in ("scene", "batch", "continuity", "cycles"):
        return f in ("A", "H", "K", "P", "B", "Z", "VA")
    return f in ("A", "P", "Z", "B", "H")


def _same(a, b):
    return (
        a
        and identity(a) == identity(b)
        and _compatible(a, b)
        and not (
            a["parallelGroup"]
            or b["parallelGroup"]
            or a.get("manualFields")
            or b.get("manualFields")
            or a.get("boundary")
            or b.get("boundary")
        )
    )


def _join(a, b, tag):
    q = evidence_text(b)
    if (
        tag in ("mass", "grip")
        and (material := introduction(b["fragments"][0][1]))
        and _implicit(a["object"])
    ):
        a["object"] = material[1]
        a["assumptions"].append("根据相邻物料说明补全取物对象，请核实物料是否一致")
    if (
        tag == "mass"
        and (at_rest := _AT_REST.fullmatch(q.split("，", 1)[0]))
        and (not a["object"] or refers(a["object"]))
    ):
        a["object"] = at_rest["part"]
        a["assumptions"].append("按邻接的物料状态关联对象及重量，请核实")
    if tag == "scene" and not a["hand"] and (hand := re.search("[左右双两]手$", q)):
        a["hand"] = hand[0]
    _merge(a, b, False)
    a["ruleHints"] = list(dict.fromkeys(a["ruleHints"] + ["N02"]))
    a["linkBasis"] = a.get("linkBasis") or "邻接的条件说明，不另计动作"
    if tag == "cycles":
        apply_facts(a, q)
        a["assumptions"].append("按紧邻动作的总次数折算，请核实重复范围")
        return
    if tag == "batch":
        review(a, "核对包装件数及是否需要折算发生频率")
    if tag in ("mass", "size", "grip", "fit"):
        apply_facts(a, q)
        if tag == "size" and re.search("自由(?:搬|移|运)", evidence_text(a)):
            apply_facts(a, "自由搬运" + q)
    elif (
        tag not in ("scene", "batch", "continuity")
        and a["parameters"].get("类型") != "固定或松开"
    ):
        if tag == "path" and a["actionFamily"] in ("A", "H", "P"):
            for _, value in b["fragments"]:
                if kind(value) == "fit":
                    apply_facts(a, value)
        for d in _LEN.finditer(q):
            apply_facts(a, d[0])
        if tag == "stroke" and re.search("单程|每趟", q):
            review(a, "请核对完整往返的执行距离")


def classify(a):
    tags = [kind(q) for _, q in a["fragments"]]
    if not tags or not all(tags):
        return ""
    if len(set(tags)) == 1:
        return tags[0]
    if set(tags) <= {"mass", "grip", "size", "fit", "path", "reach"} and any(
        t in ("mass", "grip", "size") for t in tags
    ):
        return "mass"
    if set(tags) <= {"reach", "path", "travel", "fit", "continuity"}:
        return "path"
    return ""


def resolve_trailing(actions, pending, excluded):
    """A property following a placement belongs to its pickup only if
    the two actually formed one unit. Never cross an unmerged P or VA."""
    for placement, note, tag, records in pending:
        matches = [
            row
            for row in actions
            if row["actionFamily"] == "A"
            and _same(row, note)
            and set(placement["fragments"]).issubset(row["fragments"])
            and _subject_matches(row, evidence_text(note), tag)
        ]
        if len(matches) == 1 and records:
            _join(matches[0], note, tag)
            excluded[:] = [
                e for e in excluded if all(e is not item for item in records)
            ]


def connect(actions, ledger, excluded, pending=None):
    """Bind compatible runs of attributes. Unassigned measurements remain reviewable."""
    order = {sid: i for i, sid in enumerate(ledger.segments)}
    out = []
    tags = [
        classify(a) if not (a["parallelGroup"] or a.get("manualFields")) else ""
        for a in actions
    ]
    # A stack or bundle condition is ambiguous in isolation. Bind it
    # only if a distinct subsequent selection actually refers to its members.
    for i, a in enumerate(actions):
        if (
            tags[i]
            or a.get("parallelGroup")
            or a.get("manualFields")
            or len(a["fragments"]) != 1
        ):
            continue
        if not (
            group := re.fullmatch(
                r"(?:两|[二三四五六七八九十几多]|[2-9]|一[排叠堆])[张枚件个片只根条颗块]?(?P<material>[^，。；]{1,9}?)(?:互相|相互|彼此|紧紧|松散|紧密){0,2}(?:粘|贴|黏|缠|叠|重叠|钩|勾|套|卷|混|吸|挤|挨|堆)(?:在|成)(?:一起|一团|一叠|一堆)",
                evidence_text(a),
            )
            or re.fullmatch(
                r"(?P<material>[^，。；]{1,10}?)(?:互相|相互|彼此)(?:纠缠|勾连|缠绕|交叠|粘连|缠住|钩连)(?:在一起)?",
                evidence_text(a),
            )
        ):
            continue
        if re.search(
            r"把|将|按|操作|同时|取出|拿|推|手|工人|粘贴|动作", group["material"]
        ):
            continue
        for j in range(i + 1, min(i + 5, len(actions))):
            b = actions[j]
            if (
                not _same(a, b)
                or order[b["segmentIds"][0]]
                > order[actions[j - 1]["segmentIds"][-1]] + 1
            ):
                break
            if tags[j] in ("grip", "mass", "size"):
                continue
            if (
                b["actionFamily"] == "A"
                and re.search(
                    r"其中|从中|取出一|拣出一|挑出一|捏起一|分出一", evidence_text(b)
                )
                and (group["material"] in evidence_text(b) or _implicit(b["object"]))
            ):
                tags[i] = "grip"
                if _implicit(b["object"]):
                    b["object"] = group["material"]
            break
    for i, (a, tag) in enumerate(zip(actions, tags)):
        if not tag:
            out.append(a)
            continue
        prev = out[-1] if out else None
        nxt = next(
            (actions[j] for j in range(i + 1, min(len(actions), i + 7)) if not tags[j]),
            None,
        )
        if (
            not _same(prev, a)
            or order[a["segmentIds"][0]] > order[prev["segmentIds"][-1]] + 1
            and not (
                tag in ("path", "reach", "fit")
                and prev["actionFamily"] in ("A", "P", "H")
                and i > 0
                and tags[i - 1] in ("mass", "grip", "size")
                and _same(prev, actions[i - 1])
                and order[a["segmentIds"][0]] == order[prev["segmentIds"][-1]] + 2
            )
        ):
            prev = None
        if (
            not _same(nxt, a)
            or order[nxt["segmentIds"][0]] > order[a["segmentIds"][-1]] + 6
        ):
            nxt = None
        # The nearest compatible operation must be unambiguous. Scene and
        # reach descriptors preceding a new pickup belong to that pickup.
        adjacent = [prev, nxt]
        if (
            tag in ("scene", "batch")
            or (tag in ("mass", "grip") and introduction(a["fragments"][0][1]))
            or (tag == "mass" and _AT_REST.fullmatch(a["fragments"][0][1]))
            or (
                tag == "reach"
                and nxt
                and nxt["actionFamily"] in ("B", "A")
                and prev
                and prev["actionFamily"] in ("VA", "K", "Z")
            )
        ):
            adjacent = [nxt, prev]
        if (
            tag == "stroke"
            and prev
            and prev["actionFamily"] in ("A", "P", "H")
            and re.fullmatch(
                rf"(?:去程|单程|去时|取时|送回|往程)(?:为|距离|约|距离为)?{_METRIC}",
                evidence_text(a),
                re.I,
            )
        ):
            tag = "path"
            adjacent = [prev]
        if tag == "tool":
            # A tool's return distance can follow the independent work stroke.
            for earlier in reversed(out[-6:]):
                if not _same(earlier, a):
                    break
                if earlier["actionFamily"] == "H":
                    adjacent = [earlier] + adjacent
                    break
                if earlier["actionFamily"] not in ("B", "Z", "VA"):
                    break
        if tag == "boundary":
            # Keep a pause as its own source span. Do not create a new
            # movement or bridge this gap to a second, independent site.
            adjacent = []
        if tag == "withdrawal" and not (
            prev and prev["actionFamily"] == "B" and nxt and nxt["actionFamily"] == "B"
        ):
            out.append(a)
            continue
        if tag == "orientation":
            if not (
                prev
                and prev["actionFamily"] in ("A", "P")
                and not prev["target"]
                and nxt
                and nxt["actionFamily"] == "P"
                and nxt["target"]
            ):
                out.append(a)
                continue
            tag = "continuity"
            adjacent = [prev]
        if tag in ("travel", "cycles"):
            adjacent = [prev]
        owner = next(
            (
                x
                for x in adjacent
                if x and _accept(tag, x) and _subject_matches(x, evidence_text(a), tag)
            ),
            None,
        )
        if (
            tag in ("reach", "path", "mass", "travel")
            and out
            and out[-1]["actionFamily"] == "K"
            and len(out) >= 2
        ):
            other = out[-2]
            if (
                _same(other, a)
                and other["actionFamily"] in ("A", "P", "H")
                and order[other["segmentIds"][-1]] == order[a["segmentIds"][0]] - 1
                and _accept(tag, other)
                and _subject_matches(other, evidence_text(a), tag)
            ):
                owner = other
        # A measured load is resting on a surface, immediately followed
        # by carrying that same load to another site. The grip precedes
        # the transfer even if the transcript does not spell out "pick up".
        if (
            not owner
            and tag == "mass"
            and nxt
            and nxt["actionFamily"] == "P"
            and (rest := _AT_REST.fullmatch(a["fragments"][0][1]))
            and _subject_matches(nxt, evidence_text(a), tag)
            and re.search(
                r"(?:搬|抬|抱|捧|端|提|拎|扛|挪)(?:运|动)?(?:到|往|上|至|去|进)",
                evidence_text(nxt),
            )
            and not re.search(
                r"仍|手中|手里|已[握拿]|小车推|机械|交给|中途|换手|夹持",
                evidence_text(nxt),
            )
            and order[nxt["segmentIds"][0]] == order[a["segmentIds"][-1]] + 1
        ):
            from .handling import _acquire
            from .carry_path import same_item

            if (
                nxt["object"]
                and not _implicit(nxt["object"])
                and same_item(rest["part"], nxt["object"])
            ):
                _acquire(
                    nxt, ledger, "前文明确同一物料静置，随后搬至新位置，按需先取物处理"
                )
                owner = nxt
        if owner:
            if tag in ("fit", "continuity"):
                for e in ledger.linked(a):
                    if kind(e["quote"]) in ("fit", "continuity"):
                        e.update(standalone=False, relation="伴随动作")
            _join(owner, a, tag)
            owner["segmentIds"].sort(key=order.get)
            owner["fragments"].sort(key=lambda pair: order[pair[0]])
            continue
        if (
            tag == "visual"
            and re.search("判断|判定", evidence_text(a))
            and not (
                prev
                and prev["actionFamily"] == "VA"
                or nxt
                and nxt["actionFamily"] == "VA"
            )
        ):
            out.append(a)
            continue
        if tag in ("travel", "reach", "path", "tool", "stroke") and not (prev or nxt):
            out.append(a)
            continue
        if tag == "travel" or (
            tag == "reach" and not prev and nxt and not nxt["actionFamily"]
        ):
            out.append(a)
            continue
        before = len(excluded)
        for sid, q in a["fragments"]:
            start = ledger.segments[sid]["text"].find(q)
            if start < 0:
                continue
            excluded.append(
                dict(
                    segmentId=sid,
                    quote=q,
                    start=start,
                    end=start + len(q),
                    completion="伴随",
                    negated=False,
                    reason="补充条件尚未关联到唯一动作，保留原文核实",
                    ruleIds=["N02"],
                    eligible=False,
                    stateOnly=True,
                )
            )
            for e in ledger.linked(a):
                e.update(standalone=False, relation="伴随动作")
        if (
            pending is not None
            and tag in ("mass", "grip", "size")
            and prev
            and prev["actionFamily"] == "P"
            and not introduction(a["fragments"][0][1])
        ):
            pending.append((prev, a, tag, excluded[before:]))
    for a in out:
        a["segmentIds"].sort(key=order.get)
        a["fragments"].sort(key=lambda pair: order[pair[0]])
        if len(a["segmentIds"]) > 1:
            a["sourceText"] = "\n".join(
                ledger.segments[sid]["text"] for sid in a["segmentIds"]
            )
    return out
