"""Rank local Markdown passages. No network, generated index, model or project scan."""
from collections import Counter
from pathlib import Path
import json
import math
import re
import stat

from resolve import BASE, CATALOG, resolve

# Query vocabulary only. No work IDs, answers, stored passages or topic-specific rules.
GROUPS = [row.split() for row in """
开场 上来 一上来 第一屏 首屏 片头 开头 起手 前几秒 第一句
承诺 预告 答应 期待 悬念 兑现 揭晓 要求
成果 结果 效果 成品 成效 实播 成功 产出
先亮 先给 先摆 提前 先展示 先放 先看 先晒
结尾 收尾 最后 片尾 总结 回扣
末轮 最后一轮 这一轮 整个过程 全程 计时
核对 复验 验证 回执 证据 证明 确认 原始记录
等待 等太久 太久 隔了 实播 耗时 用时 花多久 多久 时间成本 代价
差异 对照 比较 对比 区别 差别 两版 前后
分母 样本 基数 总数 总量 总人数 口径 同一批 批次 基准 公平 测试集 控制变量 判定标准 评判标准 条件不同 不同条件 条件不一 同等条件
占比 比例 成功率 达标率 百分比 达标
分组 多组 每组 各组 几组 三组 类别 分类 一组
排名 高低 优劣 排序 输赢 横评 好坏 胜负 更优 可比性 是否可比 可比吗 直接比 谁赢 孰优 下结论 哪款更好 哪个更好 谁更好
拖动 滑块 拖拽 推杆 滑杆 调节 拉动 拖大
参数 数值 预览 生效 调整 变化 改动 更新
同框 一起看 同屏 并列 同时看到 并排
鼠标 光标 指针 箭头
跟随 跟丢 跟不上 迷失 失去位置 追着 跟着 跟到 移动 跑丢
放大 拉近 推近 局部 细节 特写 靠近 切近
找回 找不到 找不回 丢失 同一步 对不上 连续操作 对得上 参照物 参照
全窗 全景 退回 拉远 布局 方位 位置 迷路 全图
点击 点开 点完 点哪 点了 入口 按钮 控件
挡住 挡字 遮挡 盖住 遮住 抢位置 腾出
头像 小窗 两张脸 画中画 人像
真人 出镜 回人 回脸 人脸 正面
判断 解释 评价 说理 讲解
切换 一换 换了 效果转 换场 切走 转到 衔接 接上 接回 转场 换景 换镜 切镜 硬切 转段
视线 注意力 落点 目光 注视 眼睛 眼神 视野
重复 重说 第二遍 再说 复述 两遍 又说 一遍
删掉 剪掉 缩短 删减 删除 省掉 去掉 删去
同一项 两项 操作 状态 反馈 跟做
听清 声音 播报 画外音 旁白 配音 听出 听觉 原声 音效 试听
问题 疑问 新问题 困惑 难题 困难 麻烦
交接 接住 接着 下一步 接下来 下一段 继续看
案例 举例 例子 上一例 第二例 下一例 例证
误解 误以为 以为 漏了 漏步骤 误判
反转 揭示 推翻 表情 反差
原因 原理 内部 里面 机制 关系 去向
看清 读完 看不清 看不懂 读数 来不及 读清
重放 回放 再放 重播 起播
取舍 选项 选哪 选谁 适合谁
出发点 处境 痛点 成本 困境 难处
用途 功能 作用 分工 选哪个 选什么 干嘛 干什么 分别做什么 用来做
讲清 说明 交代 讲明
""".strip().splitlines()]
# Group names are the first terms above. A display request can also mention the sample.
CRITERIA = {"排名", "分母"}
DISPLAY = {"放大", "同框", "看清", "视线"}
CLOCK = re.compile(r"(?<!\d)\d{1,2}:\d\d(?:\.\d+)?(?:[–—~-]\d{1,2}:\d\d(?:\.\d+)?)?|"
                   r"\d+(?:\.\d+)?[–—~-]\d+(?:\.\d+)?\s*秒")
ROW = re.compile(r"^\|\s*([A-Z]\d+)\s*\|")
STOP = set("一个 什么 如何 怎样 怎么 时候 为什么 观众 视频 画面 需要 可以 还是 是不 是要 是什 看到 能不 不能 能否 可不 如果 应该 每个 一下 这个 要不 不要 没有".split())


def features(s):
    s = re.sub(r"\]\([^)]+\)|\[\[[^]]+\]\]", " ", s.lower())
    words = re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", s)
    grams = {g for w in words for g in ([w] if w.isascii() else
             [w[i:i+2] for i in range(len(w)-1)]) if len(g) >= 2 and not g.isdigit()}
    concepts = {group[0] for group in GROUPS if any(k in s for k in group)}
    return grams - STOP, concepts


def passages(key, lines):
    """Keep evidence and its limits together. Split numbered notes and individual shot rows."""
    heads = {}
    segment = None
    for n, line in enumerate(lines + ["## "], 1):
        h = re.match(r"^(#{1,6})\s+(.*)", line)
        item = re.match(r"^(?:- )?\*\*(\d+[.、．]\s*[^*]+)\*\*", line)
        visual = key == "visual" and line.startswith("|") and ".md#" in line
        if not (h or item or visual or ROW.match(line)):
            continue
        if segment:
            start, name, parent = segment
            end = n - 1
            while start <= end and not lines[start-1].strip():
                start += 1
            while end >= start and not lines[end-1].strip():
                end -= 1
            body = "\n".join(lines[start-1:end])
            if (body and not body.startswith(("**片源**", "|---", "[[来源/"))
                    and not body.endswith("|---|")
                    and not (body.startswith("|") and "](#" in body)
                    and not re.search(r"\|[-:| ]{5,}\|$", body)):
                if len(body) <= 2600:
                    yield key, start, end, name, parent, body
                else:
                    for index in range(start, end+1):
                        if lines[index-1].strip():
                            yield key, index, index, name, parent, lines[index-1]
        if h:
            level = len(h[1])
            heads = {i: v for i, v in heads.items() if i < level}
            heads[level] = (n, h[2])
            segment = (n+1, h[2], heads.get(2, (n, ""))) if level >= 2 else None
        elif visual:
            segment = (n, line.split("·")[0].strip("| "), heads.get(2, (1, "")))
        else:
            segment = (n, item[1] if item else ROW.match(line)[1], heads.get(2, (1, "")))


def rank(docs, question):
    q, concepts = features(question)
    compare = CRITERIA <= concepts and not DISPLAY & concepts
    rows = []
    counts = Counter()
    for key, lines in docs.items():
        for p in passages(key, lines):
            name, body = p[3], p[-1]
            terms, tags = features(name + " " + body)
            counts.update(terms)
            rows.append((p, terms, tags))
    out = []
    for p, terms, tags in rows:
        same = q & terms
        shared = concepts & tags
        # One common word is not a decision. Literal phrases can still find new vocabulary.
        if len(shared) < 2 and (len(same) < 2 or len(same) < .30 * len(q)):
            continue
        if len(concepts) >= 2 and len(shared) < 2 and len(same) < 3:
            continue
        title, hints = features(p[3])
        score = sum(math.log(1 + len(rows)/counts[t]) * (1.7 if t in title else 1)
                    for t in same) + 5*len(shared) + 3*len(shared & hints)
        score += 2 * len(same & title)
        if compare and not CRITERIA <= tags:
            score *= .45
        if shared and not title & q and len(shared & hints) < 1:
            score *= .85
        score /= 1 + len(terms)/480
        if p[0] == "visual" and len(docs) > 1:
            score *= .55
        if not CLOCK.search(p[-1]) and not re.search(r"\b[A-Z]\d+", p[-1]):
            score *= .76
        if ROW.match(p[-1]):
            score *= .72
        out.append((score, p))
    return [p for _, p in sorted(out, key=lambda v: -v[0])[:3]]


def check_local(path):
    if not path.is_absolute() or str(path).startswith(("//", "\\\\")) or ".." in path.parts:
        raise ValueError("请用本机绝对路径")
    for part in [*reversed(path.parents), path]:
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("跳过链接或重定向")


def load(config, source):
    check_local(config)
    config = config.resolve(strict=True)
    if config.is_relative_to(BASE.parent) or config.suffix.lower() != ".json":
        raise ValueError("请用套件外的项目映射")
    data = json.loads(config.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or any(not isinstance(data.get(k, {}), dict) for k in ("roots", "entries")):
        raise ValueError("映射格式不符")
    if source not in (None, "shots", "visual", "cuts"):
        raise ValueError("未知来源")
    docs = {}
    for key in ([source] if source else ["shots", "visual", "cuts"]):
        try:
            root, leaf, _ = CATALOG[key]
            entries = data.get("entries", {})
            raw = Path(entries[key]) if key in entries else Path(data.get("roots", {})[root]) / leaf
            check_local(raw)
            path = resolve(data, key)
            if path.suffix.lower() != ".md" or path.stat().st_size > 4_000_000:
                raise ValueError
            docs[key] = path.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, KeyError, TypeError, ValueError, RuntimeError):
            print(key, "不可用，跳过")
    return docs


def lookup(config, question, source=None, read=None):
    docs = load(config, source)
    if not docs:
        raise ValueError("无可用经验来源")
    matches = rank(docs, question)
    if not matches:
        print("未命中可比原段，按当前证据判断")
        return
    for i, (key, start, end, name, (h, parent), body) in enumerate(matches, 1):
        label = f"{parent} / {name}" if parent and parent != name else name
        print(f"{i}. {key} L{start}–{end} {label}",
              " ".join(CLOCK.findall(body)[:2]))
    if read:
        if read > len(matches):
            raise ValueError("无此候选")
        key, start, end, name, (h, parent), body = matches[read-1]
        lines = docs[key]
        print(f"历史原段 {key} L{start}–{end}（仅供本机判断，按当时覆盖范围使用，未经留存验证）")
        for i in range(h+1, min(h+5, start)):
            if lines[i-1].startswith(("**精度**", "**阅读边界**", "**读到哪里**")):
                print(i, lines[i-1])
        print(body)
        if start == end:
            print("单行定位，请回查所在小节的前后条件。")
        if key == "shots" and "visual" in docs:
            # A numbered note may sit under the section named in the visual index.
            heading = next((line.lstrip("# ").strip() for line in reversed(lines[:start-1])
                            if re.match(r"^#{2,6} ", line)), name)
            for i, line in enumerate(docs["visual"], 1):
                for match in re.finditer(r"\[([^\]]+)\]\([^)]*#([^)]*)\)\s*([^·|]+)", line):
                    if match[2] in (name, heading) and "://" not in match[0]:
                        print(f"视觉索引 visual L{i}", match[1], match[3].strip())
        ids = set(re.findall(r"(?<![A-Z0-9])[A-Z]\d{1,3}(?![A-Z0-9])", body))
        if ids and not CLOCK.search(body):
            for i, line in enumerate(lines[h:], h+1):
                if line.startswith("## "):
                    break
                row = ROW.match(line)
                if row and row[1] in ids:
                    print(i, line)
        print("旧例只提示核什么。依据本题描述或实物取舍，关键条件未知就只作条件判断。")
        if len(matches) > 1:
            print("本段不适用时，按上列标题用 --read 选更贴切的候选。")
