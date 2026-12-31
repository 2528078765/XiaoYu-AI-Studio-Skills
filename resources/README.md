# 本地资料如何接入

方法本身在套件里，资料和工具各自选用。默认没有私人映射。按项目授权使用套件仓库之外的本地 UTF-8 JSON 映射，沿用项目指定的位置。将下例占位文字替换为本机绝对路径，Windows 可用正斜线。只填所需项，不配也能用本次给定材料。

```json
{
  "roots": {
    "library": "<自媒体知识库目录>",
    "reports": "<平台汇总目录>",
    "assets": "<素材索引目录>"
  },
  "entries": {
    "character": "<本人选定的角色头部参考目录>",
    "motion": "<动效选片页完整路径>",
    "audio": "<配乐试听页完整路径>",
    "sfx": "<独立音效索引完整路径>",
    "logos": "<标志库说明完整路径>",
    "needs": "<仅含脱敏问题的目录>",
    "voice": "<本人授权的语料文件>"
  }
}
```

[目录映射](catalog.json)每项依次是根别名、相对位置、类型。entries 可按键覆盖到具体文件或目录，适用于换电脑或资料改名。单独的 footage、reels 和 logos 根分别指可用原素材目录、仅供分析的动效研究目录与标志库目录。不要指向主技能、用户主目录或整盘。

| 要解决的问题 | 只取这些键中需要的部分 |
| --- | --- |
| 选题与复盘 | profile 定位、topics 选题库、authors 参考作者、cases 实测、reports 账号汇总、needs 脱敏问题、reviews 复盘说明 |
| 讲法与拍法 | expressions 本人表达索引、voice 口播语料、takes 实拍对照、cuts 剪辑判断 |
| 素材与视觉 | character 角色原图、footage 本期允许的素材、reels 研究样本、motion 动效目录、audio 配乐试听、sfx 独立音效索引、logos 标志说明 |

音效按索引内的 `file` 相对索引目录取文件，`sync` 和 `duration` 以秒计。配乐与独立音效不互相回退。标志按说明中的相对链接定位，来源记录不代表对外授权。选片与试听可分别指定独立的本地页面，优先用 `entries` 对应键。切换版本后先核该版本的可剪母版或单独音轨，合辑、试听版和带声示例只用于预览。相对地址按页面所在位置解释，`file:` 地址按实际介质解码。仅在本次获准范围内读取，不把缺失版本替换成别的素材。

从套件根用 `python -B -X utf8 resources/resolve.py --map "<库外映射文件>" --check topics reports needs`。去掉 `--check` 才在私人本地显示实际位置。[解析器](resolve.py)只核给定键的路径和类型，不打开资料正文，不获取授权。缺项只影响那项。若不使用 Python，按表手动定位同样有效。

## 按问题查原文

本机 `entries` 按需指定 `knowledge`（正式 Markdown 取材索引）、`knowledgeTool`（库方维护的取材脚本）、`knowledgePage`（派生的离线筛选页）和 `expressions`（本项目本人表达索引）。只读检索时用上节命令去掉 `--check`，末尾换成 `knowledge knowledgeTool`，核实工具读取该索引。生成前另核 `knowledgePage` 与两者同库且为工具输出目标。只用项目确认过的工具，不执行资料内的命令。映射只定位，不授写权。

按[这次用途](取材与沉淀.md#先找原文)检索。支持本库接口时，例如 `python -B -X utf8 "<knowledgeTool 实际路径>" "<题中关键词>" --用途 "<取材表中的用途>"`。可加 `--人物`、`--原话` 或 `--出处`，原话筛选排除转述。日常检索不跑全索引核对或生成。没有工具就查 Markdown 对应小节。返回路径从知识库根解析，勿从自媒体子目录拼接。用 `#标题` 或 `#^块号` 定位原段。无索引时仍可查已核的相关键，待迁项、断链或无权项不猜路径。

只定位本次关键词，例如在 PowerShell 中将 `$file` 设为已解析且获准的单个文本文件，将 `$term` 设为具体动作或原句片段，执行 `Select-String -LiteralPath $file -SimpleMatch -Pattern $term -Encoding UTF8 | Select-Object -First 3 LineNumber`。按下节读相关行，追到可核原文。已读同版可复用。

## 口播原文

沿用项目的库外映射，按上例将末尾参数换成 `voice takes`，不用 `--check`。这两项默认相对 `library` 解析，保留现有覆盖项。手改经验走项目约定中的独立链接，按 `expressions` 场景定位，未配此键仍直接读手改经验。解析器只定位。

从返回的实际文件和手改经验先按场景找小节，再读对应正文和反例。Windows 可用 `Select-String -LiteralPath '文件全路径' -Pattern '^##' -Encoding UTF8` 定位。按获准的首末行号设置 `$start`、`$end` 后，用 `Get-Content -LiteralPath '文件全路径' -Encoding UTF8 | Select-Object -Skip ($start-1) -First ($end-$start+1)` 读原段。只看到路径、标题或检索摘要不能作为已读。取舍见[动笔前读什么](../modules/xy-voice/SKILL.md#动笔前读什么)。

取材只读，按具体问题选相关小段，不获取身份或私信原件。不把本地路径、账号、样片、本人原话或作品记录写入本库。引用共用素材须有本次授权，原件不改，副本只到批准的私人工作区。不能把已有文件当作已核对过的方法或本期证据。
