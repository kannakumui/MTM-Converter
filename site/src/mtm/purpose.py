"""Resolve a complete predicate, then reconcile its source spans with the action ledger."""
from dataclasses import dataclass
from functools import lru_cache
import re

from .sequence import identity, refers
from .ledger import alias
from .models import Action
from .semantic_facts import apply_facts

@dataclass(frozen=True)
class Frame:
    actor: str
    patient: str
    before: str
    after: str
    goal: str
    verb: str
    target: str = ""

    @property
    def basis(self):
        return f"主体 {self.actor} · 对象 {self.patient or '沿用前文'} · {self.before} → {self.after} · {self.goal}"

# Complete clauses only. In particular a phrase with another independent
# predicate must fall through to the existing sequence and scope parsers.
_LEAD = r"^(?:随后|接着|然后|再|先)?(?:员工|作业员|操作员|操作者|工人)?"
_HAND = r"(?:双手|两只手|两手|左手|右手|手部|手臂|双臂|双手手指|手指)"
_PATH = r"(?:向|往|朝)(?:画面|身体|设备|工作台|台面|工位|工装|夹具|镜头|周转箱|操作台)?(?:左|右|上|下|前|后|外|内|斜){1,3}(?:侧|方|边|面)?"
_RETREAT = re.compile(_LEAD + rf"(?:将|把)?(?P<hand>{_HAND})(?:从)?(?:(?:离开|移离|撤离)(?P<obj>.{{1,25}}?)|(?P<src>.{{1,23}}?)(?:上|处)(?:移开|离开|撤回))?(?:并|再|随后)?(?:{_PATH})?(?P<v>移动|移开|移走|撤回|收回|缩回|抬起|退回|移回)?$")
_WALK = re.compile(_LEAD + rf"(?:离开|走出|从)(?P<site>.{{1,18}}?)(?:后|旁|处)?(?:并|继续)?{_PATH}(?P<v>走动|移动|行走|走去|步行|走开|走)$")
_STOP = re.compile(r"然后|随后|接着|同时|一边|再将|再把|依次|反复|多次|分别|并且|之后|过后|[，。；、,;!?！？]|未|没有|不再|准备|尝试|自动|如果|若|是否|正在|失败|无法|等待")
_OTHER = re.compile(r"拿起|取出|取下|拿取|拾起|握住|抓起|放入|放到|放上|放回|放下|装到|装入|插入|检查|查看|确认|观察|按下|按压|拧紧|启动|提起|走到|走向|松开|移动|抬起|取走|推入|拉出|翻转|转动|旋转|打开|合上|取来|抓住|递给|保持|调整|擦拭|扫描|摆放|放置|离开|伸入|伸向|移至|移开|关闭|拉动|推动|搬起|转身|弯腰|走动|取下|[并再后]|[左右双]手")
_PREFIX = _LEAD + rf"(?P<hand>{_HAND})?(?:用手)?"
_OPEN = re.compile(_PREFIX + r"(?P<v>翻开|掀起|掀开|打开|合上|盖合|盖回|盖上|合拢|关上)(?P<obj>.{0,14}?(?:箱盖|桶盖|盒盖|盖子|翻盖|上盖|罩盖|防尘盖|柜门|箱门|盒子盖))$")
_BAG = re.compile(_PREFIX + rf"(?:将|把)?(?P<pre>.{{0,12}}?(?:袋口|袋子|包装袋|塑料袋|布袋|薄膜袋))?(?:向两侧|往两边|向外|向两边)?(?P<v>撑开|张开|展开|打开|拉开|扯开)(?:并(?:整理|理顺|理开|抚平))?(?P<post>.{{0,12}}?(?:袋口|袋子|包装袋|塑料袋|布袋|薄膜袋))?$")
_ROT = re.compile(_PREFIX + r"(?:(?:将|把)(?P<pre>.{1,22}?)(?:在.{1,8}?(?:前|上|旁|处))?)?(?P<v>翻转|旋转|转动|调转|翻面)(?P<obj>.{0,20}?)(?P<end>使.{0,24}?(?:对齐|对准|重合|朝上|朝下|对正)|(?:并)?(?:调整方向|调转方向|对位|对正|对齐|翻面|调向|半圈|一圈))?$")
_ALIGN = re.compile(_PREFIX + r"(?P<v>调整|校正|调节)(?P<obj>.{0,18}?)(?:的)?(?:方向|朝向|角度)$")
_PLACE = re.compile(_PREFIX + r"(?:(?:把|将)(?P<obj>.{1,22}?))?(?P<v>放置到|放置在|放入|放到|放在|套入|套在|插入|装入|放进|装到|放上)(?P<dst>.{1,24})$")
_TRIGGER = re.compile(_PREFIX+r"(?P<v>按压|按下|按动|按)(?P<cmd>启动|停止|开启|关闭|复位)(?P<device>.{0,10}?(?:转盘|设备|工作台|压机|输送带|传送带|传送线|流水线|机器|电机|机床|装置|机构))(?:按钮|按键|键|开关)?$")
_TIME = re.compile(r"PT[:：=]?\d+(?:[.]\d+)?(?:秒|s|sec|分钟|min)",re.I)
_CONTROL = re.compile("开关|阀门|手柄|扳手|旋钮|调节钮|转盘|摇柄|旋柄|螺钉|螺丝|螺帽|螺母|电批|手轮|按钮|锁扣|卡扣|门锁|把手")
def _simple(value):
    return not _OTHER.search(value) and not re.search(r"\d|每个|两次|三次|多圈|和|以及|与|及|顺序|用力|反复|通过|紧固|松脱|检测|转向|并",value)

@lru_cache(maxsize=1024)
def read(q):
    # A soft pause can separate a purpose or a directional complement.
    # Preserve original evidence in the ledger, normalize only for matching.
    q=re.sub(r'[，,](?=(?:并)?(?:使|向|往|朝|对位|调整方向|整理))','',q)
    if re.fullmatch(r"(?:设备|机器|转盘|机床|上料转盘)(?:自动|自行)(?:运行|运转|加工|检测|旋转)[；，]"+_TIME.pattern,q,re.I):
        return Frame('设备','过程时间','自动运行','时间标注','过程标注','PT')
    if not q or len(q)>70 or _STOP.search(re.sub(_LEAD,'',q)):
        return None
    if _TIME.fullmatch(q):
        return Frame('设备','过程时间','自动运行','时间标注','过程标注','PT')
    m = _TRIGGER.fullmatch(q)
    if m and _simple(m['device']):
        return Frame(m['hand'] or '操作人',m['device'],'操作前','发出'+m['cmd']+'指令','控制',m['v'])
    m = _RETREAT.fullmatch(q)
    if m and (m["obj"] or m["src"] or m["v"] in ("移开","移走","撤回","收回","缩回","移回")):
        obj = m['obj'] or m['src'] or ''
        # Completed attributes belong to the stationary part, not to the hands.
        noun = re.sub(r"^已(?:经)?(?:放置|安装|装配|加工|固定|检查|装好|放好|装入|放入)(?:好|完毕|完成)?的", "", obj)
        if _simple(noun) and not re.search("拿|抓|持|握|托|搬|带着|夹着|捏|推|拉|携|翻|按|提着|转|抬|并|向|往|朝|放|装入|插入|回到",noun):
            return Frame(m['hand'],obj,'接触或靠近','空手移开','伴随撤手',m['v'] or '离开')
    m = _WALK.fullmatch(q)
    if m and not _OTHER.search(m['site']) and not re.search("手|臂|设备自行|小车|工件|物料|传送带|机器人|手指",m['site']):
        return Frame('人员',m['site'],'原位置','离开原位置','行走',m['v'])
    for pattern,goal in ((_BAG,'开袋'),(_OPEN,'开合'),(_ROT,'转向'),(_ALIGN,'调整'),(_PLACE,'放置')):
        m = pattern.fullmatch(q)
        if not m:
            continue
        d=m.groupdict()
        actor=d.get('hand') or '操作人'
        obj=d.get('pre') or d.get('obj') or d.get('post') or ''
        if not _simple(obj) or _CONTROL.search(obj) or (d.get('pre') and (d.get('obj') or d.get('post'))):
            continue
        if goal=='开袋' and obj:
            return Frame(actor,obj,'袋口未展开','袋口展开',goal,m['v'])
        if goal=='开合':
            return Frame(actor,obj,'开合前','开合位置改变',goal,m['v'])
        if goal=='转向':
            end=d.get('end') or ''
            if not obj or re.search('电机转子自动|设备$|机器$|机械臂|电机$|朝|到|使|至|对准|转过|拉紧|并|移到|装上|取下|接合|放进|对接',obj) or _OTHER.search(end.removeprefix('使').replace('调整方向','')):
                continue
            return Frame(actor,obj,'原朝向','朝向改变',goal,m['v'])
        if goal=='调整':
            return Frame(actor,obj,'原朝向','朝向改变',goal,m['v'])
        if goal=='放置' and _simple(m['dst']):
            return Frame(actor,obj,'持有','到达目标',goal,m['v'],m['dst'])
    return None


def _same(a,b):
    a,b=(re.sub(r"(?:零件|工件)$","",s) or s for s in (a,b))
    return bool(a and (not b or refers(b) or a==b or alias(a,b)))

def _compatible(a,b):
    return not ({a.actor,b.actor}=={'左手','右手'}) and _same(a.patient,b.patient)

def _new(seg, f, ids, book):
    q=seg['text']
    a=Action(segmentIds=ids,fragments=[(sid,book[sid]['text']) for sid in ids],
             sourceText='\n'.join(book[sid]['text'] for sid in ids),quote=q,
             station=seg.get('station',''),groupId=seg.get('groupId',''),stepId=seg.get('stepId',''),
             timestamp=seg.get('timestamp',''),hand=seg.get('hand','') or (f.actor if f.actor in ('双手','左手','右手') else ''),actor='人员',object=f.patient,verb=f.verb,target=f.target,
             evidence='uncertain',linkBasis=f.basis,standardDescription=q.rstrip('。')+'。').facts()

    if f.goal=='行走':
        a.update(actionFamily='K',ruleHints=['K01'],verb='行走')
        a['parameters']['类型']='行走或符合条件的转身及台阶'
    elif f.goal=='控制':
        a.update(actionFamily='B',ruleHints=['B01'])
        a['parameters']['类型']='单一'
    elif f.goal=='放置':
        a.update(actionFamily='P',ruleHints=['P01'],heldConfirmed=True)
    else:
        a.update(actionFamily='Z',ruleHints=['Z01','N02'])
        a['parameters']['类型']='一个动作'
        a['assumptions'].append('按一次连续操作推测，核对机构、行程和是否另有独立动作')
    apply_facts(a,q)
    return a

def reconcile(facts,ledger,excluded):
    """Prefer a complete state transition over lexical fragments. Do not cross
    unrelated evidence, simultaneous hands, user boundaries or a change of station."""
    from .scope import state
    book=ledger.segments
    blocked={e['segmentId'] for e in excluded}
    frames={sid:read(s['text'].strip(' 。')) for sid,s in book.items() if sid not in blocked}
    out=[]
    i=0
    while i<len(facts):
        a=facts[i]
        ids=a['segmentIds']
        f=frames.get(ids[0]) if ids else None
        if not f or f.goal in ('伴随撤手','过程标注') or a['parallelGroup'] or a.get('boundary') or a.get('manualFields') or a['actionFamily']=='PROC':
            out.append(a); i+=1; continue
        first=ids[0]
        seq=[first]
        if f.goal=='转向':
            for sid in ids[1:]:
                g=frames.get(sid)
                if not g or not _compatible(f,g) or g.goal not in ('调整','放置'):
                    break
                seq.append(sid)
                if g.goal=='放置':
                    break
        if seq!=ids or state(book[first]['text'])!='完成':
            out.append(a); i+=1; continue
        if f.goal in ('放置','调整'):
            prev=out[-1] if out else None
            last=prev['segmentIds'][-1] if prev and prev['segmentIds'] else None
            p=frames.get(last)
            # A part already in hand may be placed without another acquisition.
            # Use the object's state before this operation, never the later state.
            held=False
            if f.goal=='放置' and a['actionFamily'] in ('A','P','') and len(ids)==1:
                _,snapshot=ledger.snapshot(a)
                before=snapshot['before']
                held=bool(not before['uncertainty'] and any(
                    _same(obj,f.patient) and (f.actor not in ('左手','右手') or hand==f.actor)
                    for hand,obj in before['held'].items()))
                if held and (not f.patient or refers(f.patient)):
                    from dataclasses import replace
                    f=replace(f,patient=before['object'])
            if not held and not (p and p.goal in ('转向','调整') and prev['actionFamily']=='Z'
                    and ledger.order[last]+1==ledger.order[first] and identity(book[last])==identity(book[first])
                    and _same(prev["object"],f.patient) and {p.actor,f.actor}!={"左手","右手"}):
                out.append(a); i+=1; continue
            if not f.patient or refers(f.patient):
                from dataclasses import replace
                f=replace(f,patient=prev['object'])
        j=i+1
        while j<len(facts) and facts[j]['segmentIds']==ids and not any(facts[j].get(k) for k in ('parallelGroup','manualFields','boundary')):
            j+=1
        if f.goal=='调整':
            prev['fragments'].append((first,book[first]['text']))
            prev['segmentIds'].append(first)
            prev['standardDescription']=prev['standardDescription'].rstrip('。')+'，'+book[first]['text']+'。'
            prev['linkBasis']+=' · 同一物体的方向补述'
        else:
            turn=[sid for sid in seq if frames[sid].goal!='放置'] or [first]
            new=_new(book[first],f,turn,book)
            if len(turn)>1:
                new['standardDescription']='，'.join(book[s]['text'] for s in turn)+'。'
            out.append(new)
            if seq[-1]!=turn[-1]:
                sid=seq[-1]
                out.append(_new(book[sid],frames[sid],[sid],book))
        i=j
    return out
