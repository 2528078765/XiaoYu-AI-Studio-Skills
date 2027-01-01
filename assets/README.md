# 离线素材目录

下载后双击 [index.html](index.html)，即可离线检索 **425 条真实分段记录**。页面自带数据，不需要安装软件或启动服务器。**随包媒体为 0 段**。原片、重建视频、工程、图标、缩略图和音乐均未收录。

| 2026-12-27 记录 | 总数 | 纯全屏图解 | 模拟与混合 | 其他种类 |
| --- | ---: | ---: | ---: | ---: |
| 十作 | 396 | 124 | 107 | 165 |
| 番外 | 29 | 4 | 15 | 10 |

先选范围，再选作品和种类。可搜索片段编号、标签、作品 ID 或时码，用空格组合条件。例如输入 `T08 任务举例`。作品编号链接直达原作公开详情，需要联网，按索引时间自行定位。页面不嵌入原片。时码含入点、不含出点，时长单独四舍五入到毫秒，可能与两端之差相差 1 毫秒。编号沿用原记录，按原作时间排列。

| 相对路径 | 用途 |
| --- | --- |
| [index.html](index.html) | 内含 425 条研究记录的离线检索页 |
| [library.py](library.py) | 查询随包索引、校验自备目录、生成本地选片页 |
| [catalog.csv](catalog.csv) | 可复制到仓库外的空清单模板 |
| [research.md](research.md) | 公开出处与观察提示，独立于素材库 |
| [test_library.py](test_library.py) | 复核索引，另用临时占位文件测试自备库 |

命令行用户可用 Python 3.10+ 从同一页面读取索引。此命令只读取内嵌数据，不执行网页脚本，也不访问链接。

```text
python -B library.py index --scope 十作 --category 纯全屏图解
python -B library.py index --scope 番外 --category 模拟与混合
python -B library.py index --query "T08 任务举例"
```

## 接入自己的库

已有项目映射、逐件盘点和使用限制时，直接从套件根用[按镜查素材](../resources/README.md#按镜查素材)。原件、预览和正式判断留在本机，勿转成下面的简表或混入随包研究记录。

以下命令在本目录运行，无需安装依赖。`check` 默认检查空模板，结果为 0 条。自备素材与 425 条研究索引分开管理。

```text
python -B library.py check
python -B test_library.py
```

在仓库外自建一个目录，例如下图中的 `my-media`。把表头复制到其中的 `catalog.csv`，将自己的可用文件放入 `media/`。示例文件与数据均为虚构，需换成自己的实件、作者和实际许可。

```text
my-media/
  catalog.csv
  media/
    example.mp4
```

```csv
id,collection,title,category,path,credit,license
demo-01,练习集,示例一,图解,media/example.mp4,示例作者,仅限内部测试
```

每个字段必填。使用 UTF-8 CSV，含逗号的文本用英文双引号包围。编号忽略大小写后唯一，每个文件只登记一次。路径一律相对所选库根，用正斜杠连接，文件名可用中英文、数字、下划线、连字符、点和内部空格。仅接受非空 MP4 或 WebM 文件。禁止绝对路径、网址、上级引用、软链接和目录联接。校验覆盖结构和文件存在性，编码兼容性、内容和授权仍需另查。

```text
python -B library.py check --root ../../my-media
python -B library.py list --root ../../my-media --group 练习集 --category 图解 --query 示例
python -B library.py build --root ../../my-media
```

`--root` 由使用者指定，请换成自己的可信目录。清单另有位置时，用 `--manifest lists/index.csv` 指定库内相对路径，媒体路径仍从库根计算。切换库只需更换根目录或清单。筛选项可组合，`--group` 和 `--category` 精确匹配，`--query` 在编号、合集、标题和分类中查找。

`check` 和 `list` 只读。`build` 仅在自备库根新建 `preview.html`，拒绝空结果和覆盖已有文件。双击该页，搜索后点选分段，以 1× 起播。页面记录所选条目的相对路径、标题和署名等信息，留在本地。更新前先自行移走旧页面。请在校验与使用期间保持库内容稳定。

## 已有本地研究清单

已有研究目录可保留原选片页和原速播放入口。命令行另支持 UTF-8 CSV 含 `范围,作品,作品ID,编号,标题,汇总分类,分段` 七列的清单，允许其他列。仅解析其中所需字段，组合“作品ID-编号”为条目标识，组合“范围/作品”为合集。研究模式只允许校验和检索。以下相对路径仅作示例，需自备研究清单及获准使用的文件。

```text
python -B library.py check --research --root ../../study --manifest lists/review.csv
python -B library.py list --research --root ../../study --manifest lists/review.csv --scope 十作 --category 纯全屏图解
```

省略 `--scope` 将合并所有范围。研究清单、查询输出、预览页和自备媒体请保留在仓库外。

## 许可边界

本目录的工具和页面代码使用 MIT。未来明确标注为本项目独立原创并获准分发的素材使用 CC BY 4.0，随素材列出作者、来源、许可与修改说明。当前无随包原创媒体。填写清单不会授予任何权利，外链作品与自备文件均不随工具一并授权。
