# XiaoYu-AI-Studio-Skills

一套给视频和图文创作者用的中文技能与离线工具。可以从[总入口](xy-guide/SKILL.md)选择任务，也可以直接打开[十三个专业模块](VERSIONS.md)中的一个。

这套文件独立维护，当前为候选版，尚未通过真人作品验收。仓库未挂载到创作环境，下载后不会自动注册技能、连接资料库或提交作品。

## 先试一个问题

例如，你有两遍讲解，想拿掉重复的半句，又怕删掉关键操作。

1. 从 GitHub 下载 ZIP 并解压，或用 Git 克隆到独立目录。保留目录结构，放在技能自动发现目录之外。
2. 打开[粗剪判断](modules/xy-rough/SKILL.md)和[剪点与补录](modules/xy-rough/references/剪点与补录.md)。可以自己阅读，也可以在能读取本地文件的独立会话中点名这两份文档。
3. 用虚构的两遍讲解描述试问“哪一句可以删？哪一个动作必须留？只给理由，不改工程。”缺少音画时，只判断文字能支持的部分。

其他任务见[分阶段提示](prompts.md)。对比两种方法时，按[单项对照](comparison.md)固定输入与条件，另存结果。试用结束后停止引用即可，无需卸载。

## 查看动效索引

下载后双击 [assets/index.html](assets/index.html)，在浏览器中离线筛选。索引记录 [11 个公开来源](assets/research.md)的 425 个分段。十作共 396 段，其中纯全屏图解 124 段。番外另计 29 段。**随包媒体为 0 段**。页面不会扫描本机素材，点击作品链接才会联网打开原作。

以下命令从仓库根目录运行。索引工具只用 Python 3.10 或更新版本的标准库。

```sh
python -B -X utf8 assets/library.py index --scope 十作 --category 纯全屏图解
python -B -X utf8 assets/library.py index --query "T08 任务举例"
```

## 换用自己的素材

在仓库旁新建 `my-media` 目录，把[空清单](assets/catalog.csv)复制为其中的 `catalog.csv`。按[清单示例](assets/README.md)填写条目，使用有权使用的 MP4 或 WebM 文件。媒体路径相对该目录填写，保留仓库内的空模板。

```sh
python -B -X utf8 assets/library.py check --root ../my-media
python -B -X utf8 assets/library.py list --root ../my-media
python -B -X utf8 assets/library.py build --root ../my-media
```

检查通过且有条目时，最后一条命令在自备目录新建 `preview.html`。打开它即可选片。换库时替换 `--root` 后面的目录。重新生成前先移走旧预览页。检查只核清单和文件结构，播放兼容性与使用授权需另行确认。

## 换一台电脑使用

- 阅读文档无需安装软件。文中的“本人”指当前创作者。拍摄分工、平台和工具选择沿用作者的工作习惯，使用前按自己的授权与实际条件核对。
- 没有私人资料库，也可以只用本次提供的材料。要接本地资料，先看[只读映射](resources/README.md)。目录名不同可按键指定路径，映射文件、媒体、输出和实测记录都留在仓库外。
- 专业模块和资料解析脚本需要 Python 3.11 或更新版本。媒体处理另有依赖，见[工具与适用范围](resources/tools.md)。本库不附模型、账号、外部软件或发布服务。

## 许可与素材

本项目自有技能、文档和代码采用 [MIT](LICENSE)。索引只提供公开出处、时码和自写分类，原视频权利归各自权利人。将来仅对逐项标明的自有原创素材采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。第三方内容保留原许可。

详见[许可范围与署名示例](LICENSING.md)和[第三方来源](NOTICES.md)。
