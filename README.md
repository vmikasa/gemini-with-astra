# Gemini with Astra

**v0.3.0** · [安装到两个 CLI](#安装到两个-cli) · [项目初始化](#为一个项目启用一次) · [何时登记会话](#sessions) · [升级与回退](#升级与回退已有项目) · [本版验证记录](V0.3.0-PLAN.md#本地验证记录)

**在一个 Git 项目里，直接和你想找的 Agent 工作。** 你可以一直和 Astra 设计实验、跑测试，偶尔请 Gemini 读项目材料，独立提一个思路。日常工作直接开始，无需选上下文级别、登记会话或维持两个终端。需要另一方参与时再发起交接、开 Worker 或收发信箱。

**第一次使用**，先按下文安装并启用。**已经装好，想知道眼前的事怎么做**，直接看[《人与 Agent 协作场景手册》](COLLABORATION-GUIDE.md)。手册有可复制的对话，包括需求还很模糊、两个 Codex 并行、科研复现、盲审、返工、恢复旧工作和处理历史消息。

**经常在两个主会话之间切换**，在选定的 Codex 和 agy 聊天中各说一次“这是本项目的主会话”。之后，离开哪一端就在那边说“推送到信箱”，回到另一端说“查看信箱”。两端都能收发，无需记住会话编号。新主会话默认在推送时整理可核实的多轮进展。经常切换时可以说“持续暂存重要变化，等我说推送再发”。[两个主会话的使用示例](COLLABORATION-GUIDE.md#main-mailbox)

**偶尔借用项目背景**，换到另一端说“先看实验索引和原始结果，独立分析下一步该做什么，先别看其他人的方案”。如果希望长期保留研究进度，可让 Agent 在重要节点维护简短的 `PROJECT.md`，记录基线、可复核的观察、局限和证据位置。已有合适的索引就直接使用。[科研场景](COLLABORATION-GUIDE.md#research)

**要一份独立判断或一批成品**，先指定已有主会话或新 Worker。Gemini 委派新 Astra Worker 时，按目标和授权选择能力。你可以继续讨论，按需查进度、取原文或取消。[后台审查](COLLABORATION-GUIDE.md#worker) · [论文插图](COLLABORATION-GUIDE.md#artifact-worker)

| 你对 Gemini 说 | 采用的方式 | 交付 |
| --- | --- | --- |
| “另开 Astra Worker，在 src 和 experiments 里自己找出可能影响指标的配置。” | Explorer，只读检索获准范围 | 原始判断、查阅文件、指纹和变化记录 |
| “只让新 Worker 根据这两份材料盲审。” | Packet，输入固定 | 仅依据所给证据的审查原文 |
| “让新 Worker 查实验记录并画五张论文插图，逐张看过后交付 SVG 和 PNG。” | Artifact，在获准范围内检索，或只用指定快照 | 独立目录、脚本、图件与哈希清单 |

制作文件不会自动增加读取权限。主项目整合另行授权。反向委派 Gemini Worker 目前支持固定材料审查。

**审查进行中也可以补充约束。** 在 Gemini 中说“另开可实时纠偏的只读 Astra Worker”。之后确认的新要求可以送入同一轮。在 Astra 中也可以发起独立的 Gemini Worker 审查；给它的补充建议会标记为“待处理”，由你决定是否跟进。给已有主会话的建议只进入指定任务的收件箱。[双向纠偏示例](COLLABORATION-GUIDE.md#steer)

**想让 Astra 比较 A 和 B**，派单时可以说“仅给指定材料，为这个只读审查 Worker 保存可分叉历史”。之后选审查开始前的节点，让 B 独立看材料；或选审查完成后的节点，让 B 挑战 A 的结论。Explorer 只提供作业实际保存的可选材料，不继承检索权限。Artifact 不支持分叉。[Fork 使用示例](COLLABORATION-GUIDE.md#fork)

两个 Agent 都可以发起任务、质疑前提和提出方案。如何在交接时保住这种独立性，以及用户如何直接听到双方的意见，见[《协作设计哲学》](DESIGN-PHILOSOPHY.md)。

| 身份 | 可以从哪里开始 | 如何分工 |
| --- | --- | --- |
| GEMINI · Antigravity CLI（`agy`） | 例如梳理意图、提出创意、设计体验、评估实际效果 | 也可以独立实现、质疑指标或审查代码 |
| ASTRA · Codex CLI | 例如定义研究问题、设计方案、跑实验、开发与验证 | 也可以独立探索产品、写作或做体验评审 |
| 你 | 选择工作方式、证据范围、何时邀请另一方 | 决定关键取舍和最终验收，可随时直接找任一方 |

身份跟随 CLI，同一 CLI 内换模型会保留身份。双方能力倾向可以按项目调整。谁负责交付、是否需要独立评审取决于当前任务和你的指定。

## 安装到两个 CLI

准备 Git 和 Python 3.9+。Git 需支持 `git rev-parse --path-format=absolute` 及 `git worktree list --porcelain -z`。在任一已有 CLI 中，复制整段交给 Agent。

```text
请从 https://github.com/vmikasa/gemini-with-astra 获取标签 v0.3.0 对应的源码，记录提交号。
如果我已指定本地源码，就使用该副本。
用包内 python -B scripts/setup.py --version 核对 gemini-with-astra 0.3.0。找不到该版本先报告。
在临时目录检查 skills/gemini-with-astra/，根部应直接有 SKILL.md 和 LICENSE，
并有 agents/、assets/、scripts/。把这一份分别安装到
Codex CLI 的 ~/.agents/skills/gemini-with-astra/
和 Antigravity CLI 的 ~/.gemini/config/skills/gemini-with-astra/。
先检查两个目标和同级旧名 gemini-with-gpt。相同就保留，有差异或旧名仍在时先报告版本、文件差异和路径。
经我同意后，把需替换或停用的包完整备份到两个 Skill 搜索目录之外，避免重复发现。
验证新副本后再完成切换，若一端失败就恢复原状。检查 agents/openai.yaml 保持显式调用。
按相对路径和逐文件 SHA256 比较来源及两份安装。仓库 README、使用手册和 tests/ 留在安装目录外。
这一步只安装 Skill，不初始化或升级项目，也不改用户级规则或 CLI 配置。
```

安装后分别开一个新聊天，验证 Skill 发现。这里只需要读取 Skill 自身的说明。

`setup.py --version` 报告安装包版本。项目内用 `setup.py status --root <主目录>` 检查生成版本、数据格式、文件和后端。v0.3.0 继续读写 v0.2.0 数据格式。安装新版不会刷新已有项目，激活码也只用于核对本次会话的规则加载。

| 在哪里发 | 复制这句话 |
| --- | --- |
| Codex | `$gemini-with-astra 只读确认 Skill 名称、包版本及用途。可以运行包内 setup.py --version，不要初始化项目。` |
| Antigravity | `/gemini-with-astra 只读确认 Skill 名称、包版本及用途。可以运行包内 setup.py --version，不要初始化项目。` |

## 为一个项目启用一次

在目标仓库的**主工作副本**中，从任一端初始化一次。两个 CLI 若使用同一份工作目录，第二端只需新开聊天验证规则。日常协作可直接用自然语言。

| 你的情况 | 选择 | 文件与 Git 的关系 |
| --- | --- | --- |
| 自己在本机做任务，希望协作材料留在自己的工作副本 | `local` | 协议和长期文档在 `.ai/docs/`。通常使用本地排除的根 `AGENTS.md`；如有既有规则冲突，可单独批准仅针对该仓库的桥接。 |
| 希望把协作规则、规格和决策随代码提交，方便克隆和交接 | `private` | 规则在根目录，协议、辅助脚本和长期文档在 `docs/`。你选择何时提交。会话、投递、工作中任务和检查点仍在 Git 忽略的 `.ai/`。 |

两种模式都能单人或双 Agent 工作，都可用于没有 GitHub 远端的仓库。模式名称不决定 GitHub 仓库的可见性。

```text
$gemini-with-astra 用 local 模式为当前主工作副本启用协作。保留原有规则和未提交修改。
如果需要写用户级桥接，先说明确切文件和原因，等我同意。
完成后报告静态检查结果，给我新聊天验证用的探针和预期激活码。
```

换到 agy，把前缀改为 `/gemini-with-astra`。要版本化规则，把模式改为 `private`。**首次初始化、升级或排查问题时**，在同一目录的两个新聊天里各发一次下面这段，自己核对预期激活码和规则来源。日常新聊天无需再发探针。

```text
仅依据本次聊天已加载的项目规则，报告 Activation code、规则来源和跨 Agent 派单条件。
若已加载的桥接规则明确指定常驻文件，可以直接读取该文件。
不要搜索项目、调用 Skill 或修改文件。没有加载就回答 NOT_LOADED。
```

<a id="sessions"></a>

## 什么时候需要注册 Session？

**Session 是一个聊天在当前项目里的协作地址。** 例如你开了三扇 Codex 窗口，Gemini 只知道“交给 Astra”还无法区分它们。让其中一扇登记后，Gemini 就能把任务准确投给这扇窗口。

| 你想做什么 | 需要登记吗？ |
| --- | --- |
| 讨论想法、写代码、跑实验，或让另一方读项目资料独立提意见 | 无需登记。启用项目也不会自动给每个新聊天分配地址。 |
| 只读查看指定任务或预览检查点 | 可以不登记。严格只读时不会写入任何登记或回执。 |
| 接收定向派单、负责正式任务、发起 Worker、保存检查点 | 需要地址。首次办理时由 Agent 在获准写入的范围内登记，之后同一聊天复用。Worker 自己使用作业编号。 |
| 常在两个聊天之间切换，用“推送到信箱”和“查看信箱”同步 | 在两边各说一次“这是本项目的主会话”。Agent 会按需登记并绑定主地址，每端各一个。 |

例如 `C-A001` 和 `C-G001` 回答“发给哪个聊天”，`T003` 回答“处理哪件事”，`W-…` 标识一次后台作业。一个聊天能参与多个任务。指定为主会话只确定默认通信地址，任务负责人仍按具体工作确定。

登记只写入必要的本地协作信息，不会复制整段聊天，也不会自动收信、启动另一个模型或接管任务。关闭终端后登记仍可保留。新聊天需要替换旧主会话时，由你明确指定，先核对未发草稿。只分享公开地址，私有凭据留在原聊天。[切换和交接示例](COLLABORATION-GUIDE.md#main-mailbox)

## 默认直接做，需要时再接续任务

日常讨论、读资料、改代码都从项目背景开始。比如“看看昨天的实验为什么没有提升”，Agent 会直接查看相关材料。说“继续 T003”才进入指定任务，明确要求恢复时才读检查点。只有缺少关键信息时才需要补充说明。下面的级别标记可选。

| 第一条消息可以这样写 | 可用背景 | 适合的工作 |
| --- | --- | --- |
| “L1，只用项目背景，修正导出按钮的提示文案。” | 相关源码、项目材料、已确认的 SPEC 和 DECISIONS。跳过任务、会话、收件箱以及未读计数。 | 独立小改动；普通工作无需注册 |
| “L2 T001 / WS-UI，先只读核对这个工作流的验收条件。” | 指定任务与相关工作流；已登记的本会话只取相应范围的投递。无任务归属的通知继续待处理。 | 接手已知任务、定位问题、同伴评审 |
| “L3，从 C-A001 恢复 T001 / WS-UI 的检查点。先只读。” | 所选前任与切片；存在多个切片时，可先只列标识再选。 | 中断后接续；继续参与时注册新的 Session，转移旧责任需另行授权 |

编号只是例子，请换成 Agent 实际返回的值。每个新聊天独立选择。已经读进一个聊天的内容会留在历史里，需要真正独立判断时请新开聊天。上下文级别与代码写权限分别选择；L1 可以按你的授权改代码，L2、L3 都可以严格只读。

### 第一次实际交接

1. **在 Gemini 澄清。** “帮我明确账单页 CSV 应导出哪些行、金额如何显示、空结果怎么办。先把要我决定的问题列出来。” 你确认后再发起协作。
2. **取得接收地址。** 使用初始化后已加载常驻规则的目标 Codex 聊天；早已打开的聊天先显式重读项目入口，或另开新聊天。在目标窗口说“这次只办理可写的接收地址登记。为新任务登记一个 ASTRA Session，只告诉我公开 ID，等我给任务号再读。” 把这个短 ID 告诉发起方即可，长句柄留在它自己的聊天中。
3. **在 Gemini 派单。** “我确认只导出筛选结果、金额两位小数、空结果只保留表头。把我的原话、输入样例和这三个条件写进共同契约，指定刚登记的 Astra 为 Owner，你负责审查。你建议复用页面表格的格式化器，就把理由另发为‘Gemini 候选’，由 Astra 验证和选型。给我任务编号。”
4. **切回原 Codex 聊天。** “继续 T001。按契约实现，并用三个具体输入验证。记录代码版本或工作区指纹、输出样例和测试结果。” 用上一步拿到的实际编号。
5. **回到 Gemini。** “评审 T001。先盲读契约，独立导出并比较结果，再看 Owner 的 Result。给我一份实际 CSV，并分别列出你和 Astra 的重要判断。” 三个条件都通过时，写“Reviewer Gemini 按契约通过”，附受检版本。你亲自打开文件并明确接受后，再记“用户确认该版本的导出结果”，附原话或出处。只有前一项时就只报前一项。

**反向派单同样成立。** 你可以对 Astra 说：“我确认键盘用户必须能发现并恢复导出失败。把原话、复现步骤和焦点轨迹交给指定的 Gemini。你建议用弹窗，请另署名为‘Astra 候选’，由 Gemini 判断行内提示是否更合适。交付后你验证键盘路径，我来试用。”需要两份独立判断时，只先交付相同的问题、证据和硬约束，等用户要求揭示后再交换候选。[双向派单示例](COLLABORATION-GUIDE.md#handoff)

## 升级与回退已有项目

装上新版 Skill 后，旧项目仍保留旧常驻规则。请在旧项目的主工作副本里**先预览**。

```text
$gemini-with-astra 对当前 v0.1.1 或 v0.2.x 项目运行只读升级预览，报告规则漂移、旧信箱、备份位置和计划更新的文件。
先停在预览。等我确认旧版会话已停止写入并批准后，再应用升级并核对静态诊断。
保留旧任务和两份 to-*.md 原文。未确定去向的消息留在 Legacy Pending。
```

升级工具为包内 `python -B scripts/upgrade.py --root <主目录>`。默认预览，加 `--apply` 才写入。应用前先停旧会话和 Worker，核对受管理文件差异。保留项目材料、已有任务和信箱。v0.1.1 的旧消息若只知道任务编号，先归类，等确认具体会话或授权任务广播后再投递。缺少本机清单的克隆要先核对来源。

```text
请用 gemini-with-astra 的 upgrade.py --root <主目录> --rollback 只读预览回退。
核对原始备份、当前文件和升级后新增的协作记录。有漂移先停下，保留新数据。
等我批准且所有写入已暂停后，才用 --rollback --apply 恢复并核对原始哈希。
```

升级或回退中断后，先查明所处阶段，再按原方向继续。代码仓库的 Git 回退与目标项目的备份恢复分别处理。[迁移与故障处理](COLLABORATION-GUIDE.md#maintenance)

## 初始化与正式运行后的文件

刚初始化时会有项目规则入口、协议索引与分主题说明、运行脚本、本机清单、锁及 Git 排除项。下图把两种模式放在一起。其余文件在用到相关功能后才出现。

```text
主工作副本/
├── AGENTS.md                         两端的常驻规则；local 桥接时入口正文在 .ai/AGENTS.md
├── AGENTS.override.md                private 遇到已有非空覆盖文件时也补充规则
├── .gitignore                        private 在这里排除 /.ai/；local 使用 Git 的 info/exclude
├── docs/                             local 模式下这些文件位于 .ai/docs/
│   ├── DUAL-COLLAB.md                协议索引
│   ├── protocols/                    只读所需主题
│   │   ├── project.md / runtime.md    项目证据、上下文范围和协调器调用
│   │   ├── handoff.md / review.md     双向派单与验收
│   │   ├── delivery.md / mailbox.md   定向投递、主会话信箱和回执
│   │   ├── exploration.md             独立提案、封存与揭示
│   │   ├── worker.md / steer.md       后台作业、文件交付与纠偏
│   │   └── fork.md / recovery.md      分叉、恢复、接管与旧消息处理
│   ├── dual-collab.py                协调工具，负责按范围读取与受控写入
│   ├── project_context.py             概览、标题选取与分页
│   ├── main_mailbox.py                主地址、同步策略、增量投递与历史
│   ├── astra_worker.py                异步作业提交、进度、取消与原文回传
│   ├── worker_explorer.py             按授权检索、取证和检查来源变化
│   ├── worker_control.py             Worker 协议连接、轮次校验与纠偏回执
│   ├── worker_fork.py                保存可分叉节点，核对继承范围及原生历史
│   ├── worker_artifacts.py           隔离运行生成脚本、回传图像预览、校验交付文件
│   ├── dual-collab-snapshot.py       计算未提交 Git 工作状态指纹
│   ├── PROJECT.md                    可选研究概览或证据索引
│   ├── SPEC.md                       已确认、当前有效的长期规格（按需）
│   └── DECISIONS.md                  已批准的取舍、理由和依据（按需）
└── .ai/
    ├── dual-collab.json              初始化模式、代码根、激活码及静态校验清单
    ├── runtime-v2.lock               本地协作进程锁
    ├── worker-reviews/               按发起会话、任务及工作流保存作业、纠偏回执和原文
    ├── worker-runs/C-G001/W-…/       按发起会话和作业分开，旧作业保留原路径
    │   ├── inputs/                   指定输入与自主选取的只读快照
    │   ├── work/                     Worker 的 generate.py 和中间文件
    │   ├── outputs/                  约定的成品，待作业成功后取用
    │   └── manifest.json             成品文件名、大小、SHA256 及最终图像预览记录
    ├── runtime-v2.transaction        正在提交或等待恢复的写入批次
    ├── sessions/C-A001/
    │   ├── SESSION.md                宿主、开放状态、前任和私有句柄哈希
    │   ├── checkpoints/              PROJECT.md、T001.md、T001~WS-UI.md 等独立切片
    │   ├── explorations/             当前封存范围和已揭示的探索编号
    │   └── transfers/                接管的范围、版本及移交投递记录
    ├── tasks/
    │   ├── T001.md                   主契约、直接成员、Owner、Reviewer、结果及评审
    │   └── T001/
    │       ├── workstreams/WS-UI.md  子工作流的契约、成员、版本与交付
    │       └── history/              契约修订前的版本
    ├── sync/
    │   ├── main/
    │   │   ├── sessions.json         双方主地址
    │   │   ├── outboxes/             各发送方策略、待发草稿和成功投递的基线
    │   │   ├── operations/           暂存和推送的幂等记录
    │   │   ├── topics/               消息主题与摘要
    │   │   ├── replacements/         明确取代旧状态的更新
    │   │   ├── seen/                 每位收件人已展示的投递
    │   │   └── archive/              处理后可回看的原件
    │   ├── sends/M-….json            发件快照，关联逻辑消息与逐人投递 ID
    │   ├── inboxes/C-A001/           当前地址的待办，按 PROJECT、T001、T001~WS-UI 等分目录
    │   └── receipts/C-A001/D-….json  单个投递的处理证据或转交去向
    ├── workspaces/                   已附着代码目录；writers/ 记录正在写入的会话
    ├── explore/E001/                 共同 brief.md 和独立的 gemini.md、astra.md
    ├── upgrades/to-0.3.0/            升级计划、original/ 原始备份与阶段记录
    └── legacy/                       pending/ 冻结旧邮箱；classified/ 归类；resolved/ 已处理区间；
                                      task-backups/ 保存正式接纳的旧任务原文
```

升级过的项目还可能有 `.ai/sync/to-astra.md` 和 `to-gemini.md` 作为迁移来源。工作中的正文按接收者分别确认；一位处理完不会清空另一位的待办。`private` 模式下已提交的规则与设计文档可以跨机器携带，活动 Session 和未处理投递仍在原机器。严格只读约束适用于协调工具，工作区文件仍受本地账户权限控制。

## 开发与验证

[Skill 入口](skills/gemini-with-astra/SKILL.md) · [运行协议](skills/gemini-with-astra/assets/PROTOCOL.md) · [使用场景手册](COLLABORATION-GUIDE.md) · [MIT 许可证](LICENSE)

在仓库根目录运行 `python -B -X utf8 -m unittest discover -s tests -v`。要实测文件隔离，在具备所需后端的环境下先设置 PowerShell 的 `$env:ASTRA_TEST_SANDBOX='1'`。覆盖[日常范围与盲评](tests/test_blind.py)、[项目概览](tests/test_project_context.py)、[主会话收发](tests/test_mailbox_v3.py)、[自主取证](tests/test_explorer.py)以及[升级与回退](tests/test_upgrade.py)。

单元测试包含模拟 CLI 和 worktree。另用 `python -B tests/live_artifact_figures.py <全新临时目录> --explore` 可在本机登录的 Codex 上实际运行调查和五图交付，会消耗模型额度并保留测试产物。CLI 的登录、规则加载与实际工作区权限仍需分别验证。
