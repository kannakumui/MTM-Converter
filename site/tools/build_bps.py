"""Build the read-only BPS6 prefix index with openpyxl, outside the browser."""

import argparse
import json
import unicodedata
from collections import defaultdict
from pathlib import Path

from openpyxl import load_workbook

DATA = Path(__file__).resolve().parents[1] / "src" / "industrial"
SHEETS = {"verb": "4_动词_按部门", "noun": "3_名词_按部门", "tool": "2_工具_按部门"}
# Physical senses, never codes or times. Words serving as a modifier, result,
# negation or part name retain their source records without adding a predicate.
SENSES = {
    "acquire": "取出 补充 更换 预装 卸载 拿出 抓取 拔出 送检 回收 收集 选取 添加 替换 拿到 拆卸 抓住 取回 拔掉 选配 拆掉 摘下 抽出 拿走 吊起 取样 佩戴",
    "place": "放到 放入 放置 放在 装入 插入 倒入 放满 放进 送到 移至 摆放 流转 推入 装满 存放 悬挂 放下 摆满 转入 插进 插回 加满 放行 下放 落入 送回 加料 补足 推进 贴合 丢掉 暂放 嵌入 上装 贴紧",
    "assemble": "安装 连接 预装 对接 配合 组装 合并 拆装 组合",
    "move": "移动 靠近 转运 抬起 移送 转移 进入 运送 运输 释放 拉开 推回 穿过 移出 升起 推送 降下 退出 推动 拉动 中转 搬运 降低 推出 下降 搬出 升至 移走",
    "orient": "调整 翻转 旋转 转动 翻盘 引导 整理 倾斜 转转 改变 摇摆 倒置 调节 转过 外翻 打开 关闭",
    "inspect": "检查 检验 确认 查看 参考 抽检 核对 参阅 记数 分选 观察 筛选 判断 复测 读取 分级 匹配 预测 选配 识别 确定 了解 阅读 查阅 观测 分析 检测",
    "control": "启动 点击 选择（程序） 取消 触发 输入 打印 停止 修改 更改 删除 复位 切换 创建 拨动 解锁 开启 保存 跳转 锁住 上传",
    "force": "加工 拧紧 锁紧 填写 接触 按住 分离 清空 按压 拆除 处理 拧松 压缩 拉开 开门 拉拔 拧下 触摸 下压 压住 打包 塑封 顶住 预紧 分开 消除 加紧 压下去 压紧 签名",
    "tool": "测量 清洗 测试 拍照 吸尘 加油 冲洗 喷射 刷洗 涂抹 抛光 扫除 擦拭",
    "deform": "拆开 包裹 折叠 撕下",
    "hold": "扶住 握住 手持 支撑 夹持 捏住 抓握",
    "release": "松开 释放",
    "transfer": "接到 交与 交给 交到 递给",
    "body": "回到 往返 离开 返回 撤离",
    "process": "等待 震动 回流 闪烁 注塑 加热 振动 运转 报警 浸泡 运行 空转",
}
CONTEXT = set("""直到 料到 低压 到位 完毕 提示 直接 剩余 披头 生锈 并用 接口 磕碰 完全 烫手 缺陷 变化 进气 吸头 有无 进口 插销 损坏 来回 没有 不能 为止 出气 使得 吸风 横排 听到 做好 碰到 泄露 变成 优先 循环 通道 向下 切屑 初始 正反 进气口 有没有 感应 带有 待用 指示 不会 掉落 可见 堵塞 裸眼 提前 剩下 上空 节拍 碰伤 下图 适量 竖列 遵循 横向 熄灭 借助 无误 撞伤 位于 露出 留在 备用 处于 统一 才能 脱落 装完 落下 下落 每排 下班 正面 明确 碰撞 划伤 反向 所示 小于 受损""".split())


def read(name):
    return json.loads((DATA / (name + ".json")).read_text("utf-8"))


def build(path):
    ontology, extra = read("ontology"), read("bps_synonyms")
    senses, aliases = defaultdict(list), defaultdict(list)
    for concept, words in SENSES.items():
        for word in words.split():
            senses[word].append(concept)
    for concept, words in extra["expressions"].items():
        for word in words.split():
            aliases[word].append(concept)
    for entry in read("vocabulary")["entries"]:
        if entry["slot"] in ("VERB", "PROC") and entry["enabled"]:
            for word in [entry["name"], *entry["aliases"]]:
                senses[word].extend(entry.get("senses", {}).get(word, entry["concepts"]))

    rows, trie = [], {}

    def add(word, kind, source, given=(), **metadata):
        official = source != "扩展同义词"
        concepts = []
        if kind == "verb" and word not in CONTEXT:
            concepts = list(dict.fromkeys(senses[word] + aliases[word] if official else aliases[word]))
        inferred = list(dict.fromkeys(
            family for concept in concepts for family in ontology[concept]["families"]
        ))
        # Weak process words are still searchable, but cannot start new events.
        families = list(given) or inferred or (["Z", "P", "A"] if kind == "verb" else [])
        record = dict(id="BPS-" + str(len(rows) + 1), word=word, kind=kind,
                      source=source, supplied=list(given), concepts=concepts,
                      families=families, **metadata)
        node = trie
        for ch in unicodedata.normalize("NFKC", word).casefold():
            node = node.setdefault(ch, {})
        node.setdefault("", []).append(len(rows))
        rows.append(record)

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for kind, sheet in SHEETS.items():
            values = iter(workbook[sheet].values)
            header = next(values)
            freq = header.index("总出现次数")
            for line, row in enumerate(values, start=2):
                if not row[1]:
                    continue
                given = [str(x).strip() for x in row[2:5] if x] if kind == "verb" else []
                add(str(row[1]).strip(), kind, f"BPS6/{sheet}#{line}", given,
                    rank=row[0], group=row[2] if kind == "tool" else "",
                    frequency=row[freq], documents=row[freq + 1],
                    departments=dict(zip(header[freq + 2:], row[freq + 2:])))
    finally:
        workbook.close()
    for word in aliases:
        add(word, "verb", "扩展同义词")
    for word in extra["nouns"].split():
        add(word, "noun", "扩展同义词")
    result = dict(version=extra["version"], records=rows, trie=trie,
                  components=extra["components"], modifiers=extra["modifiers"].split())
    (DATA / "bps_index.json").write_text(
        json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    build(parser.parse_args().workbook)
