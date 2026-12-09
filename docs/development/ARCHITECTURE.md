# byteworker 架构总览

系统流程、模块职责和依赖方向以本页为准。Agent 的行为和工作流见 [`SKILL.md`](../../SKILL.md)，
持久化 schema、目录和数据不变量见 [`DESIGN.md`](DESIGN.md)。
用代码和测试核对实际行为。发现与规范不一致时，在同一变更中修正代码或文档。

## 0. 一眼看懂

Byteworker 由 Agent、确定性命令和独立的本地 Markdown 知识库组成。宿主接收用户请求或触发定时任务，工具负责读取和写入。

```mermaid
flowchart LR
    U["用户<br/>自然语言或子命令"]
    H["宿主本地定时任务<br/>Codex / Claude"]
    A["Agent 语义层<br/>分类、依赖判断、冲突裁决、实体消解、写候选"]
    C["确定性工具层<br/>Python / Shell CLI"]
    K["私有知识库目录<br/>Markdown + JSON + 本地 Git"]
    E["外部来源<br/>飞书、Meego、Base、风神、Web、本地文件"]
    V["只读 Viewer<br/>浏览实体图"]

    U --> A
    H --> A
    A -->|"auth / inspect / capture"| E
    E -->|"原文、快照、locator"| A
    A -->|"机器协议调用"| C
    C -->|"校验、事务写入、查询、维护"| K
    K -->|"候选、证据、状态"| C
    C -->|"JSON receipt / 查询结果"| A
    A --> U
    K --> V

    classDef semantic fill:#ede9fe,stroke:#7c3aed,color:#2e1065
    classDef deterministic fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef private fill:#dcfce7,stroke:#16a34a,color:#052e16
    class A semantic
    class C deterministic
    class K private
```

| 层 | 负责 | 不负责 |
|---|---|---|
| Agent 语义层 | 按 policy 理解内容并给出带 reason/evidence 的决定，生成完整候选，为库内节点生成可消歧标题，解释结果 | 不手算 hash，不自定冲突或晋升阈值，不绕过事务写入，不改写 raw 原始标题 |
| Python / Shell 工具层 | 授权检查、抓取、规范化、hash、幂等、schema 校验、原子写入、回滚、查询、修复 | 不理解业务语义，不决定“这是什么项目/决策” |
| 私有知识库 | 保存原文、出处、知识节点、用户状态、报告和本地回滚历史 | 不进入本 skill 仓库，不配置 remote |

## 1. 系统边界

### 1.1 三个物理区域

```mermaid
flowchart TB
    subgraph R["A. byteworker skill 仓库：可提交"]
        R1["策略文档<br/>SKILL / ARCHITECTURE / DESIGN / references"]
        R2["确定性代码<br/>bin / lib / tests"]
        R3["无业务内容模板<br/>templates / viewer"]
    end

    subgraph T["B. 系统临时目录：任务期间存在"]
        T1["capture / SourceBundle"]
        T2["DigestPlan / MutationPlan / 语义结果 / 候选内容"]
        T3["diff / 临时预览"]
    end

    subgraph K["C. 用户知识库目录：私有、持久、仅本地 Git"]
        K1["sources / raw_data / provenance"]
        K2["knowledge / reports / journal"]
        K3["context / settings / INDEX"]
    end

    R1 -->|"指导 Agent"| T
    R2 -->|"读取和校验"| T
    T -->|"只有事务成功后写入"| K
    R2 -->|"查询和确定性维护"| K

    X["禁止：业务数据进入 skill 仓库"]:::danger
    T -.-> X
    K -.-> X

    classDef danger fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
```

- skill 仓库只保存通用逻辑、文档、测试和无业务内容模板。
- capture、bundle、plan、候选节点可能含机密，必须放系统临时目录或知识库目录。
- 知识库目录是独立本地 Git 仓库，禁止配置 remote，禁止 push。
- 外部凭据只能来自环境变量、宿主授权存储或仓库外权限受限文件，不得进入任何 bundle、raw、
  provenance、日志或命令参数。

### 1.2 文档职责

```mermaid
flowchart LR
    S["SKILL.md<br/>Agent 应该怎样行动"]
    A["docs/development/ARCHITECTURE.md<br/>系统怎样流动、模块怎样依赖"]
    D["docs/development/DESIGN.md<br/>数据怎样持久化、schema 是什么"]
    G["docs/development/governance/<br/>文档权威与生命周期"]
    K["docs/development/catalog.json<br/>机器可读文档目录"]
    R["references/<br/>分场景执行细则"]
    T["templates/<br/>产物结构骨架"]
    C["bin/ + lib/<br/>确定性实现"]
    Q["tests/<br/>实现证据与防漂移契约"]

    S --> R
    S --> A
    G --> K
    K --> A
    K --> D
    A --> C
    A --> Q
    D --> T
    D --> C
    R --> C
    C --> Q
```

`plans/` 记录待办，`evidence/` 保存带日期的测量和审查，`archive/` 用于追溯历史。
当前契约仍以本页、`DESIGN.md`、`SKILL.md` 和 `references/` 为准。
开发文档都要登记到 `catalog.json`。目录和生命周期规则见 [`governance/documentation.md`](governance/documentation.md)。

## 2. 整个 skill 的信息处理流程

### 2.1 每次调用的公共前置流程

每个新 session 第一次调用 Byteworker 时共享同一个确定性准备阶段。Agent 只调用一个入口；
健康路径没有输出，也不需要理解内部检查分支：

```mermaid
flowchart TD
    I["用户调用 byteworker<br/>interactive / unattended"]
    B["bin/byteworker shell bootstrap<br/>解析 Python"]
    U["加载任何 Python 模块前<br/>静默运行 update-check"]
    G{"代码是否真实 fast-forward？"}
    P["运行 post-update doctor<br/>只修白名单内确定性问题"]
    X["exec 当前版本 launcher<br/>加载单一版本模块"]
    K["读取 .kbconfig<br/>定位私有知识库"]
    C["验证 context.md"]
    T["report status<br/>低频能力建议资格"]
    N{"有 notice 或 blocking？"}
    Z["健康静默退出"]
    R{"意图路由"}

    I --> B --> U --> G
    G -->|"是"| P --> X
    G -->|"否"| X
    X --> K
    K --> C --> T --> N
    N -->|"否"| Z --> R
    N -->|"是"| R

    R -->|"digest / routine"| D["摄取流程"]
    R -->|"search / update / brief / dashboard"| Q["知识查询与派生流程"]
    R -->|"自动报告 / 自然语言补跑"| W["报告流程"]
    R -->|"用户显式启停 / 宿主 tick"| DR["可选 Dreaming 控制面"]
    R -->|"context"| L["本地用户状态流程"]
    R -->|"能力地图 / 推荐下一步"| E["能力发现流程"]
    R -->|"doctor / maintenance"| M["维护与恢复流程"]
    R -->|"help"| H["只读帮助文档"]
```

`bin/update-check.sh` 在更新、状态写入或 postflight 前检查当前分支：仅允许 `master`，
其它分支和 detached HEAD 输出错误并退出 `1`，`--force` 不绕过检查。脚本不切换或修复分支；
bootstrap 仍将错误转为 preflight notice。显式停用自动更新时不检查分支。

`bin/byteworker` 在 shell 中完成更新检查，再用 `exec` 启动当前工作树的 launcher。此时才加载
仓库的 Python 模块，一次调用只用同一个代码版本。

首次找到可用 Python 后，入口将绝对路径存入本机缓存。缓存没有 TTL，每次只检查路径、执行权限和版本。
路径被删除、失去执行权限或解释器不再兼容时才重新扫描。
库层也缓存已解析的核心命令和来源 runtime，不随时间、PATH 或虚拟环境变化自动刷新。
显式 override、`deps --refresh` 和 `runtime-reset` 可以重建缓存。`lib/runtime_deps.py` 从显式
override、PATH、常见本地目录和已安装的 NVM 版本中查找可执行文件，由 `bin/byteworker` 注入同一组环境。

`lib/session_preflight.py` 汇总知识库路径、依赖、自动报告设置和功能建议资格，并接收 shell 传入的更新
notice。只有交互会话显式使用 `preflight --interactive` 才计算并返回功能建议。省略参数或使用
`--unattended` 时都跳过这一步，旧定时任务也适用。建议只读取本地有界计数和状态。遇到 blocking 或没有
到期建议时保持静默，报告升级或更新 notice 不抑制候选。

语义任务在路由后用 `context view --intent` 读取 `context.md` 的固定章节。预检、help 和纯维护任务
无需读取正文。

个人待办已从命令、意图路由和 Viewer 退役。已有 `todo.md` 留在原知识库目录，
启动检查、Doctor、看板和报告都不再依赖它。会议行动项仍随 event 保存。历史 Dreaming
待办动作只保留对账能力，不能新建、claim 或通过执行前校验；旧语义 shard 的待办候选通过
原结构校验后在合并时丢弃。历史报告文件继续按原内容浏览。

Dreaming 不属于公共 preflight。状态缺失等同关闭；普通 session、安装、升级和
digest/search/update 等既有入口不读取 Dreaming 状态，也不提示启用。能力目录把 Dreaming 标为
`explicit_only`，通用推荐同样不能绕过该边界。

### 2.2 单来源 digest 主流程

单来源的新标准是 `SourceBundle v2 + DigestPlan v2`：

```mermaid
sequenceDiagram
    actor User as 用户
    participant Agent as Agent 语义层
    participant Source as 外部来源适配
    participant Bundle as SourceBundle v2
    participant Prep as digest analysis preprocessing
    participant Workers as bounded semantic workers
    participant Txn as digest transaction
    participant KB as 私有知识库

    User->>Agent: digest URL / 文件 / 会议 / 视图
    Agent->>Agent: 分类 source_type，读取对应 references
    Agent->>Source: auth-status / inspect
    Source-->>Agent: 授权、坐标、字段、规模
    Agent->>Source: 有界并发 capture 独立组件；顺序分页保持串行
    Source-->>Agent: provider 原始材料
    Agent->>Source: source bundle 或 capture --bundle-out
    Source->>Bundle: adapter 构造并严格校验
    Bundle->>Txn: preflight
    Txn->>Source: provider conformance 复验
    Source-->>Txn: Bundle 与所指 capture 一致
    Txn->>KB: 扫描同源 raw 和 digest_key

    alt 完全相同 payload 且匹配已提交的 digested raw
        Txn-->>Agent: state=noop + 既有 raw/targets
        Agent-->>User: 已摄取，不重复写入
    else 相同 payload 只匹配未完成或未经提交核验的 raw
        Txn-->>Agent: state=resume_failed
        Agent-->>User: 保留工作树并说明需要核查的 raw
    else 新来源或新版本
        Txn-->>Agent: new_source / new_version
        Agent->>Prep: 一次生成 analysis packet
        Prep-->>Agent: 依赖候选、语义文本、参与者、anchor 索引
        Agent->>Workers: 按输入规模与容量限制 fan-out shards
        Workers-->>Agent: 完整 worker results；单一 reducer 归并
        Agent->>Agent: 依赖闸门、语义分析、冲突 query
        Agent->>Prep: 单次 KB 扫描批量召回冲突候选
        Prep-->>Agent: 同源节点、有限候选与 snippet
        Agent->>Workers: 达阈值时 fan-out conflict shards
        Workers-->>Agent: 完整 results；单一 reducer 冲突分类
        Agent->>Agent: 标题消歧、实体消解
        Agent->>Agent: 生成完整候选节点和 evidence 映射
        Agent->>Txn: DigestPlan v2 execute
        Txn->>KB: 获取共享写锁
        Txn->>Txn: 一次读取、preflight 与 schema / links / baseline / provenance 校验
        Txn->>KB: 原子写 raw + provenance + nodes
        Txn->>KB: 重建 INDEX + 追加 journal + 本地 Git commit
        Txn-->>Agent: status=committed receipt
        Agent-->>User: 汇报 receipt、节点、warning、重要发现
    end
```

`digest-flow start` 生成稳定 `run_id` 并自动记录确定性阶段；语义阶段的成对耗时打点可选。
失败和恢复由 `digest-flow fail/resume` 统一关闭阶段、保存重试位置并同步运行日志。
旧调用直接关闭日志后，flow status 会显示恢复入口；成功和取消的运行不能重新打开。

`digest-analysis.py --run-id` 自动记录 analysis prepare，`bin/digest-txn.py --run-id` 自动记录
preflight、诊断 validate 和 execute。最终
committed/noop/failed/cancelled 都写终态，`list/show` 从事件流派生总耗时、当前阶段和最慢阶段。
该旁路只观察既有信息流，不读取 component/candidate 正文，不参与语义判断，也不改变 transaction
receipt 的成功真相源。

Agent 仅在用户请求 Digest 反馈时解析 `digest_feedback` 工作流。反馈经 `doctor feedback/bundle`
进入 `lib/digest_feedback.py`，按指定 `run_id` 只读运行日志。
导出层先重建白名单时间线，再从同一投影派生邮件草稿或 ZIP。它不依赖 doctor 扫描、flow checkpoint、
provider、SourceBundle 或知识库内容。缺失或部分损坏的日志仍可生成有限结果，并明确标出缺口。
邮件草稿返回正文及邮件链接，由用户自行发送。

其它前台请求由 Agent 创建 `BW-…`，仅显式携带 `BYTEWORKER_TRACE_ID` 的公共命令将技术回执写入
`lib/operation_trace.py`。Agent 最终结果单独记录，查询成功不代表回答正确。Viewer 在业务 API 失败时
生成编号；交互 preflight 阻塞时也能生成安装编号。旧自动报告可将该编号与租约和完成回执关联。
技术记录退化不改写既有业务结果。反馈导出统一经 `feedback_export.py` 生成邮件及私有 ZIP；
各类型的字段投影仍由对应适配层负责，通用导出层不读取命令业务结果或 KB。

标准路径由 `digest-flow` 把 start/classify、多波 capture、Bundle、preflight、analysis prepare、
dependency/semantic planner 和 transaction 组织为可恢复状态机。flow 只调用确定性库并返回固定
`next_action`，不判断依赖重要性、不抽取事实、不裁决冲突、不生成节点候选。私有 checkpoint 位于
`state/digest/flows/<run_id>/`；Agent 只在语义闸门运行，最终仍由 digest transaction 决定成功。
标准 flow 只提交已准备的 Bundle。checkpoint 绑定 Bundle 路径、结构哈希和预检 digest key，
事务在写锁内重算校验。旧 checkpoint 缺少绑定时重新准备，历史独立事务接口仍由自身契约校验。
Wiki 批次领取为每页签发新的凭据，完成时验证当前租约及 Git 中与该页对应的 raw；reconcile
仅采用可核验且足够新的已提交 raw，并保留活跃领取。

宿主获得模型 usage 后通过 `digest-run usage` 写入同一事件流。usage 只允许固定 stage/worker role、
`measured|estimated` 和非负 token 计数；原始 call id 只用于 SHA-256 幂等，不持久化。终态后的最终
调用可以补报 usage，但 lifecycle 终态和 duration 仍由最后一个非 usage 事件决定。`list/show` 聚合
run 与逐 stage usage，reasoning 是 output 的细分，不重复进入 total。

并发阶段只由 coordinator 记录一对外层事件，`duration_ms` 是 fan-out 到 fan-in 的墙钟时间；worker
不持有 run id。`worker_count/shard_count` 只记录非负数量，job/shard 细节留在权限 `0600` 的临时
receipt，避免运行日志泄露正文或把多个分支耗时错误相加。

其中只有 Agent 做语义判断；事务层只接受完整、显式的结果：

```mermaid
flowchart LR
    subgraph Semantic["Agent 决策"]
        S1["重要依赖是否纳入"]
        S2["是否存在事实冲突"]
        S3["创建或更新哪些节点"]
        S3a["节点库内标题如何消歧"]
        S4["哪条事实绑定哪个 anchor"]
    end

    subgraph Contract["交接契约"]
        B["SourceBundle v2<br/>来源事实"]
        P["DigestPlan v2<br/>节点写入决策"]
    end

    subgraph Deterministic["确定性执行"]
        H["hash 与幂等"]
        V["schema / links / baseline 校验"]
        X["原子写入、回滚、Git receipt"]
    end

    Semantic --> P
    B --> H
    P --> V
    H --> V --> X
```

### 2.3 结构化来源的更新流程

Meego、Base 和风神的大视图先保存完整快照。Agent 只复核变化的记录，再判断哪些需要写入知识节点。
Meego 差异比较忽略角色及角色成员数组的顺序。Digest flow（包括 Dreaming）复用 SnapshotStore 和
ChangeSet，在分析准备时只投影新增和变更记录及其引用；无历史时分析基线。离开视图只保留计数，
没有待分析记录时跳过分片，进入 snapshot_only 归档路径。Bundle 和 raw 仍保存完整快照。
所有入口的候选生成均由 Agent 按 `references/write-rules.md`「信息增量门槛」区分采集变化和
业务变化，主记录也不承载运行流水。工具只校验确定性契约，不用关键词判断内容是否有价值。
digest-plan/v2 增加可选 knowledge_effect=snapshot_only，要求 nodes=[]。
已有来源无业务增量时只写新 raw/provenance，digest_targets 从干净且已提交的同源 raw 继承并核验节点存在；
不写任何知识节点或刷新验证日期。首次摄取仍须完成实质摘要。默认 update 行为和依赖方向保持不变。

```mermaid
flowchart TD
    P["CaptureProfile<br/>稳定 selector + capture policy + routine"]
    C["完整分页 capture"]
    B["SourceBundle<br/>完整 snapshot + anchors + coverage"]
    S["SnapshotStore<br/>读取最新已提交且干净的历史 raw"]
    D["ChangeSet<br/>baseline / added / changed / left_view"]
    A["Agent 只复核变化记录"]
    G{"是否达到知识晋升门槛？"}
    R["保存 raw + provenance<br/>沿用既有节点关联，知识节点不变"]
    N["更新 reading 主记录<br/>必要时晋升 project / decision / event / area"]

    P --> C --> B
    B --> S --> D --> A --> G
    G -->|"否"| R
    G -->|"是"| N
    B --> R
    B --> N

    L["left_view 只表示离开当前视图<br/>不等于删除或取消"]:::warn
    D -.-> L

    classDef warn fill:#fef3c7,stroke:#d97706,color:#78350f
```

Meego 空间主页不是可持久化来源。operation adapter 只执行 `url decode` 判断 URL 类型，确认
`project_home / project_overview` 后立即以 `SOURCE_SELECTION_REQUIRED` fail closed，提示用户
提供包含 `/storyView/<view_id>` 的具体 Story View URL。该路径不触发 Auth Guard，不调用
`project search / view search / view get`，也不使用页面自动化。收到明确保存视图后，流程才进入
上图的 Profile / capture / Bundle。

### 2.4 查询与引用流程

查询工具先返回有限候选和对应的原始证据。Agent 用这些结果组织答案。

```mermaid
flowchart LR
    U["用户问题"]
    A["Agent 解析查询意图"]
    Q["kb-query search<br/>节点全文 + INDEX + 一跳 links"]
    SR["kb-query source-record<br/>结构化记录有限召回"]
    E["kb-query evidence<br/>解析节点 E 标记"]
    N["knowledge 节点"]
    P["provenance sidecar"]
    R["raw_data 原始内容"]
    C["Agent 组织答案<br/>区分事实、主张、推断"]
    S["S1/S2 引用<br/>原始来源 + 原文时间 + 收录时间 + 版本"]

    U --> A --> Q --> N
    A -->|"具体工作项或报表"| SR
    N --> E --> P --> R
    SR --> P
    R --> C
    N --> C
    SR --> C
    C --> S --> U
```

`record_index` 存在时，`source-record` 优先读取 provider-neutral 的
`byteworker-record-index/v1`；旧 raw 才通过兼容投影解析 Meego/Base/Aeolus 原始结构。

### 2.5 自动报告、用户状态与维护流程

```mermaid
flowchart TB
    subgraph Reports["自动日报 / 周报"]
        H1["宿主本地定时任务<br/>或自然语言补跑"]
        R0["获取跨日报 / 周报单租约"]
        R1["确定时间范围"]
        R2["完整运行全部启用的<br/>routine digest"]
        R3["完整枚举 accepted 日程<br/>best-effort 发现会议产物"]
        R4["会议产物先 digest<br/>再查询 nodes / raw / journal"]
        R5["生成带出处候选<br/>KB mutation 原子写入"]
        R6["记录成功 / 失败并释放租约"]
        H1 --> R0 --> R1 --> R2 --> R3 --> R4 --> R5 --> R6
    end

    subgraph State["用户状态"]
        S1["自然语言 Context 请求"]
        S2["Agent 解析意图并生成候选"]
        S3["KB mutation"]
        S1 --> S2 --> S3
    end

    subgraph Maintenance["诊断与恢复"]
        M1["doctor scan"]
        M2["扫描 Profile / routine 覆盖<br/>raw 绑定与持久化契约"]
        M3{"确定性 auto_fix？"}
        M4["重建 INDEX / 修复明确 links"]
        M5["报告 schema / provenance / graph<br/>Profile 迁移问题"]
        M1 --> M2 --> M3
        M3 -->|"是"| M4
        M3 -->|"否"| M5
    end
```

自动日报和周报的调度归宿主管理，byteworker 不另起常驻服务，也不把系统 cron 当兼容兜底。
任务必须在知识库目录、宿主 `local` 环境中运行；云端 routine 和隔离 worktree 无法可靠访问或
写回私有知识库。两类自动报告每次都完整运行已登记且启用来源的 routine digest，不按历史检查日期跳过；随后完整枚举报告周期内用户主日历中
`self_rsvp_status=accept` 的日程，best-effort 发现纪要、妙记转写和直接关联文档，并把可读取
产物先经标准 digest transaction 落库再召回。日历发现是报告周期限定的上层编排，不创建
CaptureProfile、不搜索即时会议、不递归文档依赖。`report_automation` 记录
`last_attempt/last_run/last_success` 并确定性判断指定 period 是否缺口；单租约只防止同一知识库
重叠运行。周期性补偿仍由第三个宿主原生任务唤醒，应用服务不承担任务唤醒、不常驻、不使用
系统 cron。

Dreaming 是新增的可选旁路控制面，默认关闭。用户明确确认额外网络/模型/存储开销以及机器需
保持开机、唤醒、联网前，还必须先完成独立能力导览，讲清它与 digest 的差异、全部 job、授权、
Finding/Action 生命周期、维护和退出边界，并配置确认完整运行计划。三项确认都记录后，宿主 local task 才可调用
`dreaming run-due`。每次 process 都快照并重放所有已登记且启用的普通 routine digest 来源；
来源仍走原有公开 capture、Agent 语义和 DigestTxn。定期检查先使用 adapter manifest 找到可自动
抓取的 Profile，并发复查最多 3 路，限流后串行。其余来源先用各自的采集规则检查变化。
Digest 检查阶段复用 Bundle 和事务预检，直接返回 `committed/noop` 可回查的未变化证据或完整
群聊 `empty_window`，有变化时才生成分析包。Wiki 子树保留完整 scan + 变化展示的既有语义。
飞书文档适配层按 Profile 周期或最近的已摄取历史确定滚动范围。Dreaming 用目录和
`digest-flow document-scope` 定位正文的 block 范围，再按正文窗口抓白板。prepare 按同一规则
切出正文并筛选组件后预检。自动选择最新周期时，完整正文若找不到有效周期，适配层以
`rolling` 作为稳定标识使用整篇快照，沿用组件判重、语义分析与事务。快照成功复查后推进覆盖，
业务事实的日期以原始证据为准。区间节选须回退到完整抓取，显式指定的日期或周次须精确匹配。
白板预检兼容旧归档中顺序不同的等值节点数组，由适配层核验归档组件哈希及节点字段。
来源进度和下游 run 关联写入批次。单源失败后继续其它独立来源，部分收尾只更新有完成证据的
source checkpoint。自动日报和周报允许带覆盖缺口出报。全量完成才允许 process 成功。初始启用不
接管上述自动报告；`daily/weekly` job 默认关闭。后续迁移必须先
释放旧 scheduler owner，并由 `migration_epoch` 保证同一 period 只有一个 owner。

配置入口属于 Agent 交互层，不新增另一套状态或配置 writer。自然语言中的“自动分析、定时摘要、
紧急提醒、调整频率/范围、继续设置”路由到 `references/dreaming-setup-guide.md`；Agent 先读取
公开 `dreaming status`，使用宿主结构化选项逐步收集选择，按依赖复验后再调用既有
`configure/grant/enable/harness` facade。用户界面保留 Dreaming 名称，使用「自动检查」「待关注事项」
「定时摘要」「紧急提醒」「本地定时任务」等说法。内部字段和原始 status JSON 只用于确定性映射和
显式排障，不能成为用户理解或完成配置的前置条件。

飞书摘要收件人同样遵守配置层与运行层分离：用户可输入日常字母用户名，`lark_recipient.py`
在配置时通过 user 身份通讯录唯一解析为 open_id；state 同时保存展示 key 与 open_id。报告完成和
投递阶段只消费已复验的 open_id，不查询通讯录，也不在歧义时选择第一条。
全局 configure 只影响后续入队；已有 pending 飞书摘要通过 report repair-recipient 按 outbox ID
单独修正，复用同一用户名解析器，不猜当前登录用户。domain outbox writer 使用现有状态锁，保留
原 ID、归档与回执语义。发送 adapter 从读取收件人、最长 60 秒的外部发送到成功回执或失败码保存
始终持有同一状态锁，修正与并发发送不能穿插；回执函数提供供该事务使用的 unlocked 入口。
adapter 将 99992361 映射为固定 recipient-app-mismatch 错误，只保存数值 provider code，不保存
provider 原文。条目仍为 pending，收件人改变前不再调用 provider。delivery-check 只读分离
retryable IDs 与需修正项，恢复 runner 跳过后者继续其它项。修正为同一 ID 不解除阻断。

宿主差异由 Agent/harness 层处理，scheduler 接收通用租约和任务登记。Trae 的 `trae_schedule`
按需路由在交互层生成调用同一 runner 的任务 prompt。用户要求创建时，Agent 可调用当前会话的
原生本地定时任务工具，也可交给用户在表单中创建。后台任务须能访问本地 KB、Byteworker 和所需的
用户态工具。创建并首次触发验证前保持 `harness.status=pending`；不得用私有 API、系统 cron 或
launchd 代替宿主任务。

```text
宿主独立日报触发 / 普通 local tick 的预检前步骤
  → dreaming report publish-due → 已验收快照 → Markdown 发布凭证
普通 local tick
  → dreaming run-due
  → process（全部普通 routine digest + 可选 IM 分析）/ morning / maintenance / recovery（初始启用）
  → daily / weekly（显式迁移后）
  → process / maintenance / recovery：dreaming complete
  → morning / daily / weekly 成功：dreaming report complete（内部完成 lease）
  → 报告生成前 partial / failed：dreaming complete
  → 自动日报到期优先生成，普通覆盖缺口写入报告限制。process 继续独立推进来源覆盖
```

调度器优先核验本地今天、昨天的到期日报、当日晨报和到期的定期摄取，再选历史报告与旧消息缺口。
晨报使用知识库时区，当地 12:00 起跳过当天晨报并清除其补采依赖。领取、续期与归档共用这个截止时间；飞书投递也在发送前检查。之后仍优先处理近期 digest 和到期日报。
普通定期摄取失败待重试时，可发布的到期周报在近期日报和晨报之后、采集重试之前领取。
日报、周报各自记录已发现和待完成的周期，正式报告成功收尾后移除对应周期。
普通 digest 和报告补采分别记录成功与重试时间。普通 digest 以领取时为截止时间，已有日报补采租约兼容原固定窗口。collection 按已提交的游标和剩余缺口选下一段，scheduler 收尾时复用同一计算并复核定期来源。报告按所引消息的发生时间选取发现。
开放式增量群聊由 source adapter 按批次窗口抓取。Digest 回执核验完整起止，分段检查点供报告复核历史缺口。
消息游标落后于昨天零点时，租约和暂缓的历史缺口在同一状态锁内落盘。报告依赖按所选周期派生。普通领取和补采后的续跑都在状态锁内核对当前覆盖，替换同类报告的旧周期依赖。
新缺口的补采优先；同一缺口的重复尝试遵守 process 退避并参与普通排序，让其它到期任务有机会运行。
日报准备阶段复用领取时的窗口。当日领取时覆盖至计划出报时间，跨日补跑时覆盖完整自然日。

Dreaming 只通过 `bin/byteworker` 公开入口调用 source、query、mutation 或 DigestTxn，不 import
这些模块的内部实现。Dreaming 禁用、状态损坏或 job 失败均不得改变 digest/search/update 等
既有命令和未迁移的旧自动报告行为。

普通 Digest 的授权与裁决规则由原工作流负责。无人值守时 runner 在现有授权内选择可验证的路径，
把仍受阻的来源和动作登记为缺口或待办，并继续其它独立工作。普通来源、预算和冲突问题释放租约
并按调度自动重试。仅任务级授权或数据安全严重错误能阻断相关 job。DigestTxn 回滚失败向
flow 与 Dreaming 传播固定错误码，防止被当成可重复写入的普通故障。
旧 `SOURCE_REVIEW_REQUIRED` 结果的私有复核结构仍可读取，诊断和反馈只投影固定原因码。
Dreaming 在批次收尾时从关联 Digest flow 恢复遗漏的持久成功回执，复用来源校验后推进检查点。
受管摄取提交通过 `process digest-commit` 关联活跃租约和下游回执，来源验收后立即推进其检查点。
process 心跳延长租约，过期后新尝试接手原窗口，复用已验收的来源、未完成的 Digest 关联和 IM 批次。
IM 提交标记可以重放完整验收状态；报告只投影已验收事件。
仍待处理的来源须登记成功或明确失败，已准备分析的来源失败须有对应日志证据。通用收尾拒绝绕过打开的批次，严重状态错误和用户主动停止仍可结束租约。定期群聊完整窗口已分析且无可入库事实时，Digest flow 可归档原文与定位，生成实际事务回执。独立日志命令不能把托管 Digest 标为成功。

自动 IM 采集使用 14 天时间上限。collection 负责恢复窗口选择并在访问 provider 前再次核验时间。
recovery 租约只提供最新的近期 IM 缺口，超龄部分保留为未覆盖历史。调度器淘汰超龄报告依赖，
让当前周期重新评估覆盖。IM 批次提交与提交标记重放均保持时间游标单调；补跑只结清实际覆盖。

I7 后独立 Inbox 已彻底移除：旧 scanner、writer、模板、context intent、route manifest
以及原 `bin/inbox.py` tombstone 均已删除。明确的单次 IM 分析进入 Dreaming
foreground `process once`，持续处理进入显式 IM grant。新 KB 不创建 `reports/im/`；历史目录
由 doctor 只读识别，`kb_mutation` 显式拒绝该路径；任何升级、扫描或 Dreaming 流程都不得改写
或删除其内容。

`maintenance` 同样只调用公开 `doctor scan/fix` facade。doctor 仍是修复白名单和 KB 写事务的
唯一 owner；Dreaming 不复制 finding 分类或 repair 实现。Doctor 预演、执行共用动作选择和阻断检查，
按动作隔离结构阻断，默认自动补齐正文提及的现存节点链接（可用 `--no-autolink` 显式跳过）。维护完成时以完整扫描的稳定问题
标识替换待办，回执只汇总新增、变化和消失的项。旧 `DOCTOR_USER_DECISION_REQUIRED` 的整任务
`waiting_for_user` 在加载时解除。待办不影响下次扫描，技术失败按现有退避；其它 job 可继续运行。

写入入口复用 Doctor 的 frontmatter 结构检查和报告引用校验。DigestTxn 在候选校验时拒绝新增
重复字段和空正文 raw，节点更新与报告写入仅拦新增的受检缺陷。校验以当前事务候选及目标
基线为范围，不因其它历史记录的异常阻断无关写入。

### 2.6 Agent 文档路由与语义收敛

`SKILL.md` 承担意图路由和全局不变量。`references/workflow-routes.json` 是机器可检查的
workflow 闭包：每个入口声明 `required/on_error`，digest 再按 `source_type/features` 条件加载。
Agent 通过 `workflow-budget resolve` 获取 `byteworker-workflow-route/v1`，不把全部路由/预算读入
上下文。resolve 复用 `lib/workflow_budget.py.resolve_route`，只展开路径，不读规则正文、不计 token、
resolver 本身不访问 KB、runtime 或 provider；公开调用仍经过既有 launcher/runtime 缓存与 facade。
inspect 继续基于同一 resolver 计完整预算，并返回超限分项和可确认的最小预算增量。
确认只覆盖同一规则和输入，受宿主可用容量限制。Dreaming 无人值守用既定预算、角色投影、分片
和复用处理超限；仍超限时记录单源缺口并继续。

搜索路由包含检索、引用、交互收尾和前台 trace。Dreaming runner 在 tick 返回租约后按 job 解析 feature；
maintenance 只需入口、机器协议和 Doctor 维护规则。process 续领报告时重新解析报告规则。

普通 digest 的必读执行层是 `digest-core.md`、`digest-flow.md` 和 `digest-inline.md`，同时完整
加载 machine-protocol、digest-dependencies、provenance、write-rules、conflict-policy、semantic-policy
和所选来源规则。inline 承载标准抓取 request、packet/plan 交接、冲突召回、候选契约与日常语义
日志，不复制事务实现或省略证据、范围、冲突和组织身份闸门。完整并发/分析手册只在 planner 选择
parallel 时加 parallel_execution；恢复/usage 上报加 recovery，加载日志与事务细则；多来源原子提交加 batch。
preflight_state=resume_failed 必须核查历史 pending/failed raw 并人工恢复，不能按新版本继续生成候选或提交。
失败的 on_error 加载诊断/事务/日志细则。条件触发时保留已选 feature 重新 resolve，只补读未读路径。
解释性链接不等于额外必读，不允许普通来源沿链接重新加载整个旧闭包。
flow prepare 已产生 packet 和 dependency/semantic plan，Agent 直接消费。`digest_capacity.py` 在机器配置层
解析宿主身份和可用输入额度，规划器只消费按 workflow 分配的容量。prepare/analyze 为本次计划读取一次配置，
conflict planner 对新召回结果读取配置并规划一次。coordinator、worker 和 reducer 各有独立额度。
配置角色的规则和动态 context 预留从可用输入中扣除，资料包上限可比 manifest 默认值大或小，
角色缺配置时沿用 manifest。计划保留容量快照供 attempt、replan、merge 复用。重分未完成片时保留
已核验结果和原始输入标识。语义 owner、coverage、可选并行门槛及成功判定不变。
大型 worker 和 Wiki resume 保留完整执行手册。Dreaming routine 只预读变化检查与分派规则；
变化来源再解析其普通 digest 闭包，保留原有权限、依赖、冲突与事务行为。
定期分析沿用预检保存的 routine 模式启用外链范围限制。旧调用仍可显式传 `analyze --routine`。分析准备按去重候选数和依赖
资料包预算决定是否跳过飞书文档的依赖计划。当前文档仍按语义计划和事务规则完成，已登记来源各自核验覆盖。
独立语义任务共用最多 4 个隔离 worker，按宿主和预算降并发；针对当前 KB 的冲突和写入串行。
分片回执复用同一校验器，即时保存。跨轮只复用内容指纹、分片和 worker 规则完全匹配的来源内语义结果。
Digest 分片执行前核算单片预算并登记 attempt_id。失败可由所有宿主报告；可用的本地轨迹仅增强
核验，不是停止失败尝试的前提。reported/verified 分开保存，失败均不推进该来源覆盖。
有已核验上下文错误时可自动缩小未完成片，也允许直接保留缺口并 partial 收尾；不要求穷尽重试。
可选并行只用阶段项数和来源 token 阈值，不预测墙钟收益。单片及 reducer 容量仍严格核验。
Dreaming 的授权、宿主与运行细则只在 dreaming feature 中加载；area/org/person 治理统一由
`write-rules.md` 承载，并同时属于 digest 与 update 的 required 闭包，不复制进常驻路由器。
子 Agent、无人值守报告和 Wiki resume 都必须从 manifest 递归展开闭包，不依赖上一 session
或主 Agent 的隐式记忆。

大型输入采用单一语义 owner：主 Agent 只做抓取、规模/依赖确认与 receipt 收尾；worker 必须用
宿主提供的全新隔离上下文启动，只接收自足 prompt 和系统临时 artifact 路径。`fork_turns` 仅是
Codex adapter 参数，`fork_turns="all"` 表示继承全部历史，不能作为跨宿主协议，也不得用于该
worker。worker 从 SourceBundle 生成一次临时 semantic work packet，正文、评论与白板结构 JSON
各只进入一次，后续仅按 anchor 定点回读。主 Agent 不同时读取 component、生成候选或轮询临时
文件；worker 只在有限阶段或需要用户裁决时回报，最终返回紧凑 receipt 摘要。该约束避免主/子
双重语义分析和历史对话重放。

search/update/brief/dashboard/context 分别使用独立 reference；公共机器协议只定义 envelope 和
成功判定，工具参数从对应 workflow 或 `--help` 发现。`lib/workflow_budget.py` 展开 router、required、
source type、features、on_error 和 worker prompt；CI 与运行时分别核对静态规则、动态 context、来源
packet、总输入和输出 token 预算。固定 tokenizer 不可用时回执明确给出保守估算方法版本；超预算只
返回 manifest 固定的路由/压缩 action，不截断 evidence。

`context.md` 仍是真相源，但 `lib/context_view.py` 按 intent 返回固定章节投影，并设置 12k
软预算、24k 硬预算；mutation 另限制完整 context 不超过 32 KiB。`preferences` intent 只暴露
「我的身份」和「交互与提醒偏好」，供 session 启动和上手引导确定语言，不加载业务职责；所有 intent
都从完整文件解析 `interaction_language`，避免因投影不含身份表而丢失语言。语言选择遵循用户当前
明确要求、已保存交互语言、当前对话语言的顺序，命令名和资料原文不改变回复语言。语义决定使用唯一 policy：
冲突动作由 `conflict-policy.md` 定义，知识晋升/参与方推断/IM 评分由 `semantic-policy.md`
定义。IM 结果必须先通过 `lib/semantic_policy.py` 校验分数、阈值、reason code 和消息证据，
再允许写报告或触发 digest。

能力发现使用独立的 `references/capabilities.json` 表达用户目标、自然语言例句、设置边界和可推荐
规则；它不复用面向工具执行的 command registry。`lib/capability_discovery.py` 只根据 Agent 传入的
有限成功事件/语义枚举与本地可计数里程碑做选择、限频和反馈持久化，不解析用户正文。Agent 仍是
语义 owner，只在主任务成功结束后展示最多一条建议。发现状态失败、关闭或损坏不影响任何核心
workflow。

交互业务 workflow 的 required 闭包包含 `references/discovery-completion.md`；主 Agent 在成功
请求的最终回复前必须执行一次 `discover complete --interactive --after ...`，不预判是否需要建议。
complete 先记成功使用，再按上下文规则优先、里程碑规则兜底选择最多一条，原子记展示。
preflight 仅提供候选，收尾重新选择并替代候选，避免两处各展示一条或推荐本轮已用能力。
worker、失败/待裁决请求和无人值守不执行公共收尾；complete/recommend CLI 无参数交互标记或
显式 unattended 均不读写发现状态。recommend 保留为 complete 的兼容 CLI 名称。
`discover diagnose` 只读当前状态和有界计数，以与选择器相同的规则返回逐项原因；不创建锁、
不记成功/展示，不模拟未来成功。state 缺失与损坏显式可见；诊断也不访问外部来源。

## 3. 数据生命周期

### 3.1 真相源与派生物

```mermaid
flowchart TD
    EXT["外部原始来源"]
    PROF["sources/<br/>下次怎样抓取"]
    RAW["raw_data/<br/>本次实际读取内容"]
    PROV["provenance/<br/>精确 locator"]
    NODE["knowledge/<br/>可演进知识节点"]
    USER["context<br/>settings.md 手动项"]
    REPORT["reports/<br/>用户可编辑归档快照"]
    INDEX["INDEX.md<br/>可重建索引"]
    DASH["工作看板<br/>按需生成"]

    EXT --> PROF
    EXT --> RAW
    RAW --> PROV
    RAW --> NODE
    PROV --> NODE
    NODE --> REPORT
    RAW --> REPORT
    USER --> REPORT
    PROF --> INDEX
    RAW --> INDEX
    NODE --> INDEX
    NODE -->|绑定节点摘要| DASH
    USER --> DASH

    classDef truth fill:#dcfce7,stroke:#16a34a,color:#052e16
    classDef derived fill:#e0f2fe,stroke:#0284c7,color:#082f49
    class PROF,RAW,PROV,NODE,USER,REPORT truth
    class INDEX,DASH derived
```

INDEX 出错时从真相源重建。禁止用 INDEX 反推并修写真相源。工作看板每次用本地数据生成。

### 3.2 八类知识节点

```mermaid
flowchart LR
    subgraph Entity["持续更新的实体"]
        Person["person 人员"]
        Project["project 项目"]
        Area["area 领域"]
        Org["org 组织"]
    end

    subgraph Record["产生后定型或被取代的记录"]
        Event["event 事件"]
        Decision["decision 决策"]
        Reading["reading 资料卡"]
    end

    subgraph Thought["用户持续更新的思考"]
        Thinking["thinking 自然语言认知"]
    end

    Person <-->|"成员 / 相关方"| Project
    Org <-->|"归属 / 协作"| Project
    Project <-->|"发生于 / 衍生"| Event
    Event <-->|"形成 / 执行"| Decision
    Reading -->|"提供依据"| Area
    Reading -->|"影响"| Decision
    Thinking -->|"讨论 / 推演"| Project
    Thinking -->|"参考"| Reading
    Thinking -->|"收敛为"| Decision
```

`thinking` 不走来源摄取事务：它由用户明确触发，按稳定主题创建或语义重写，使用最小
frontmatter 和自由正文；写入通过通用 KB mutation 原子维护双向 links、INDEX、journal 与
知识库本地 Git 回滚点。
`effective` thinking 可作为用户当前视角参与综合，`inactive` 只在明确查询历史时使用。

`person` 的实体消解与通讯录画像在 Agent 策略层和只读外部 helper 的边界完成：
`bin/resolve-users.sh --format json --jobs 4` 以来源中的精确 `open_id` 最多 4 路查询 lark-contact，
按排序后的 ID 确定性归并并返回版本化的
`byteworker-resolved-users/v1`；Agent 按 `feishu_id` 选择 person，并把同次查询的企业邮箱、
当前部门路径和核验时间写入完整候选。事务层只校验候选契约，不调用通讯录。部门路径是可变属性，
不是 provider-neutral org id；空结果不清除旧值，只有明确匹配已有 org 时才连边。

## 4. 代码层面的模块架构

### 4.1 分层与依赖方向

代码只允许从上层调用下层；底层不得反向依赖 Agent 策略：

```mermaid
flowchart TB
    subgraph L0["L0 · Agent 策略层"]
        SK["SKILL.md"]
        RF["references/*.md"]
        TM["templates/*"]
    end

    subgraph L1["L1 · 稳定入口层"]
        CLI["bin/byteworker-cli.py"]
        CR["lib/command_registry.py<br/>命令事实、发现与分发元数据"]
        MP["lib/machine_protocol.py"]
        BP["lib/bounded_process.py<br/>有界流式子进程输出"]
        DIRECT["bin/*.py / bin/*.sh<br/>人工排障与兼容入口"]
    end

    subgraph L2["L2 · 应用服务层"]
        DT["lib/digest_txn.py"]
        DPREP["lib/digest_analysis.py<br/>Bundle 单次去噪与临时分析包"]
        DCAP["lib/digest_capture.py<br/>只读 provider job 有界调度"]
        DPAR["lib/digest_parallel.py<br/>语义分片、coverage 与归并"]
        KQ["lib/kb_query.py"]
        SO["lib/source_operations.py"]
        SCO["lib/source_chat_operations.py"]
        WX["lib/wiki_explorer.py<br/>惰性 Wiki 树探索"]
        DJ["lib/digest_jobs.py<br/>持久批次与租约"]
        DLOG["lib/digest_run_log.py<br/>digest 阶段耗时、轮转与查询"]
        RA["lib/report_automation.py<br/>自动报告状态、单租约与缺口判定"]
        DR["lib/dreaming_scheduler.py<br/>可选 Dreaming 启停、调度与回执"]
        DST["lib/dreaming_state.py<br/>v2 local state、权限、锁与迁移"]
        DRL["lib/dreaming_run_log.py<br/>结构化运行日志、轮转与查询"]
        DM["lib/dreaming_models.py<br/>跨阶段结构契约校验"]
        DG["lib/dreaming_grants.py<br/>IM grant 与撤销清理"]
        DC["lib/dreaming_collection.py<br/>窗口、coverage、gap 与去重"]
        DB["lib/dreaming_batch.py<br/>manifest、receipt、commit 与 cursor"]
        DFI["lib/dreaming_collectors/feishu_im.py<br/>lark-cli user adapter"]
        DA["lib/dreaming_analysis.py<br/>Finding/evidence/grant 校验"]
        DCO["lib/dreaming_consolidation.py<br/>history、投影与幂等 revision"]
        DPR["lib/dreaming_process.py<br/>process commit 编排"]
        DSC["lib/dreaming_schedule.py<br/>到期时间与待补报告周期"]
        DFIN["lib/dreaming_digest_completion.py<br/>来源登记与批次收尾"]
        DVER["lib/dreaming_digest_receipts.py<br/>下游回执核验"]
        DRD["lib/dreaming_digest.py<br/>routine 来源快照与 checkpoint"]
        DAP["lib/dreaming_action_policy.py<br/>有限动作与确定性门禁"]
        DAL["lib/dreaming_action_ledger.py<br/>claim fencing 与 receipt reconcile"]
        DREP["lib/dreaming_reports.py<br/>窗口、coverage、packet、outbox"]
        DRB["lib/dreaming_report_bundle.py<br/>结构化报告校验与通用产物渲染"]
        DRC["lib/dreaming_report_completion.py<br/>报告完成、lease 回执与配置化投递编排"]
        DDL["lib/dreaming_delivery_lark.py<br/>飞书机器人摘要投递 adapter"]
        ROWN["lib/report_owner.py<br/>跨 scheduler owner migration lock"]
        DEV["lib/dreaming_evaluation.py<br/>私有 shadow 指标与产品门槛"]
        DOC["lib/doctor.py"]
        DS["lib/doctor_sources.py<br/>来源契约只读审计"]
        PB["lib/provenance_backfill.py"]
        UP["lib/update_postflight.py"]
        KM["lib/kb_mutation.py<br/>非 digest 内容事务"]
        CV["lib/context_view.py<br/>按意图投影"]
    end

    subgraph L3["L3 · 领域契约层"]
        SRC["lib/sources/<br/>Bundle / Adapter / Registry / Projection"]
        PR["lib/provenance.py"]
        SP["lib/source_profiles.py"]
        SPP["lib/source_profile_providers.py"]
        SPC["lib/source_profile_contract.py"]
        SEM["lib/semantic_policy.py"]
        CRED["lib/credential_safety.py"]
        SS["lib/snapshot_store.py"]
        FM["lib/frontmatter.py"]
        CO["lib/constants.py"]
    end

    subgraph L4["L4 · Provider 与系统基础设施"]
        SC["lib/source_capture.py<br/>兼容 capture 实现"]
        AE["lib/aeolus_client.py"]
        KWT["lib/kb_write_txn.py<br/>共享写锁/回滚原语"]
        EXT["lark-cli / meegle / HTTP / Git / filesystem"]
    end

    subgraph L5["L5 · 私有持久化"]
        KB["知识库 Markdown / JSON / 本地 Git"]
    end

    SK --> CLI
    RF --> DIRECT
    TM --> DIRECT
    CLI --> DIRECT
    CLI --> CR
    CLI --> MP
    CLI --> BP
    DIRECT --> DT
    DIRECT --> DPREP
    DIRECT --> DCAP
    DIRECT --> DPAR
    DIRECT --> KQ
    DIRECT --> SO
    DIRECT --> WX
    DIRECT --> DJ
    DIRECT --> DLOG
    DIRECT --> RA
    DIRECT --> DR
    DR --> DST
    DR --> DRL
    DRL --> DST
    DIRECT --> DG
    DIRECT --> DC
    DIRECT --> DB
    DIRECT --> DPR
    DIRECT --> DRD
    DIRECT --> DAP
    DIRECT --> DAL
    DIRECT --> DREP
    DIRECT --> DRB
    DIRECT --> DDL
    DIRECT --> DEV
    DC --> DB
    DC --> DFI
    DG --> DST
    DB --> DST
    DPR --> DA
    DPR --> DCO
    DPR --> DB
    DR --> DSC
    DSC --> DREP
    DIRECT --> DFIN
    DFIN --> DVER
    DFIN --> DRD
    DFIN --> DREP
    DRD --> DVER
    DRD --> DST
    DRD --> SP
    DA --> DM
    DCO --> DST
    DAP --> DCO
    DAP --> DA
    DAL --> DST
    DREP --> DCO
    DREP --> DST
    DRB --> DST
    DDL --> DREP
    DDL --> DST
    DDL --> EXT
    DR --> ROWN
    RA --> ROWN
    DFI --> EXT
    SO --> SCO
    DIRECT --> DOC
    DIRECT --> PB
    DIRECT --> KM
    DIRECT --> CV
    DIRECT --> SEM
    DT --> SRC
    DPREP --> SRC
    DCAP --> EXT
    DT --> PR
    DT --> SS
    KQ --> SRC
    KQ --> PR
    SO --> SP
    WX --> SP
    WX --> EXT
    WX --> KB
    DJ --> FM
    DJ --> KB
    RA --> KB
    DR --> KB
    SP --> SPP
    SP --> SPC
    SPP --> SPC
    SP --> CRED
    SRC --> CRED
    SO --> SC
    SS --> SC
    SC --> AE
    SC --> EXT
    DT --> KB
    DT --> KWT
    PB --> KWT
    SP --> KWT
    UP --> KWT
    KM --> KWT
    KWT --> KB
    KQ --> KB
    DOC --> KB
    PB --> KB
    UP --> DOC
    PR --> KB
    SP --> KB
    SS --> KB
```

约束含义：

- `digest_txn.py` 和 `kb_query.py` 是 provider-neutral core，不得新增
  `if source_type == "..."`。
- provider 特例只能进入 source adapter、operation adapter 或明确标注的 legacy compatibility
  模块。
- 飞书群聊的外部凭据兼容只存在于 operation/collection adapter：`auth status` 被宿主禁用时
  显式调用 `whoami --as user`；当前 CLI 明确返回 `unknown command "auth"` 时，使用
  `contact +get-user --as user` 的成功只读响应校验 `ok=true`、`identity=user` 和用户 open_id。
  只把 user runtime readiness 前移，scope 与资源权限仍在 capture-time fail closed；
  其它认证、权限或网络错误不得触发此兼容分支，不静默选择 bot 或建议不可用的本地登录。
- `bin/source.py` 只组合公共命令和 operation contract；provider 参数、runtime 与 handler
  由 operation adapter 声明，不在入口重复枚举。
- CLI 不承载业务语义；Agent 不复制确定性实现。

### 4.2 入口层

| 模块 | 职责 | 输出 |
|---|---|---|
| `bin/byteworker` + `bin/byteworker-launcher.py` | shell 先定位 Python 并完成 update-check，再 exec 当前版本 launcher；统一执行 preflight、机器 CLI 或外部工具 | 单一版本模块、静默健康路径、机器 envelope 或下游输出 |
| `bin/session-preflight.py` + `lib/session_preflight.py` | 每 session 一次编排 KB、runtime、自动报告设置与低频能力建议资格；区分 interactive / unattended，消费有限更新 notice。TRAE IDE 以 `--skip-report-automation` 跳过自动报告状态和提示写入 | `byteworker-session-preflight/v1`；无人值守不输出能力建议，交互模式默认仅异常或到期建议输出 |
| `lib/runtime_deps.py` | 解析/探测 Python、Node、lark-cli、meegle 与核心命令，构造子进程环境 | `byteworker-runtime-check/v1` |
| `lib/command_registry.py` | 命令名、入口、operation、逻辑 namespace、兼容 alias、使用者、可见性、stability、副作用、runtime、协议与文档的唯一真相源 | `byteworker-command-manifest/v1` / `byteworker-command-description/v1`；推荐 namespace 和兼容入口帮助 |
| `lib/command_parser.py` | 从实际 argparse parser 读取嵌套路径及参数；只在命令发现和契约校验时加载 | 注册表补充入口与操作元数据，`commands describe` 验证完整路径 |
| `bin/byteworker-cli.py` | registry 中确定性工具的统一 facade；子进程调用直接 CLI；任意层级 `-h/--help` 原样透传到底层 argparse | 普通调用返回 `byteworker-cli/v1` envelope；help 返回底层文本和退出码 |
| `lib/bounded_process.py` | 并行排空工具 stdout/stderr；小 stdout 有界 inline，越界时才落 `0600` 系统临时文件 | `byteworker-cli-artifact/v1` receipt；stderr 有界摘要输入 |
| `lib/machine_protocol.py` | 构造 `status/data/error/context`，稳定 error code 和上下文 | 单行或 pretty JSON |
| `bin/discover.py` + `lib/capability_discovery.py` | 展示用户能力地图；记录有限成功事件、提示展示/拒绝/延后；按本地里程碑确定性推荐 | `byteworker-capability-status/v1` / `byteworker-capability-recommendation/v1`；不含用户正文 |
| `bin/digest-txn.py` | digest 的 preflight / validate / execute / snapshot-node | transaction report/receipt |
| `bin/digest-flow.py` + `lib/digest_flow.py` | start/capture/prepare/commit/status；自动记录无语义阶段并保存可恢复 checkpoint | `byteworker-digest-flow/v1`、唯一 next action、私有 artifact 路径或 transaction receipt |
| `bin/workflow-budget.py` + `lib/workflow_budget.py` | resolve 只展开选中路径；inspect 用同一 resolver 核算静态规则与显式动态输入 token | `byteworker-workflow-route/v1` 路径回执；`byteworker-workflow-budget-receipt/v1` 预算、方法与固定 overflow action |
| `bin/digest-run.py` | 单输入 start/stage/wait/resume/heartbeat/usage/complete/list/show；固定 6 小时 stale 窗口 | 时间线、active duration、waiting/stale 状态、最慢阶段与 token 汇总 |
| `bin/digest-analysis.py` | SourceBundle components 单次读取、结构去噪、依赖候选/语义文本/参与者/anchor 索引整理；不做语义判断 | 系统临时 `byteworker-digest-analysis-packet/v1` 和无正文 receipt |
| `lib/digest_capacity.py` | 从本机声明解析活跃宿主的各角色可用输入；宿主身份解析集中在配置层 | 宿主配置名称和角色 token 额度；无匹配配置时回退 manifest |
| `bin/digest-capture.py` | 执行最多 4 个显式、独立、只读的 lark/comments capture job；provider 命令构造留在该 adapter，不进入事务 core | `byteworker-digest-capture-receipt/v1` 和显式 `0600` artifact |
| `bin/digest-parallel.py` | 按阶段投影估算输入 token，超限时生成逐片核算的有界分片，最多 4 路并发。校验完整覆盖并归并，超限归并结果可分批 | 带选择 reason、容量限制与可执行分批路径的 plan / shard / result / reduce packet |
| `bin/source.py` + `lib/source_cli_service.py` + `lib/source_operation_contract.py` | 入口只组合 parser、服务和错误编码；服务处理通用结果持久化，provider 参数由 operation adapter 声明并生成 | request/operation 契约、capture、SourceBundle、profile receipt、ChangeSet |
| `bin/wiki.py` | 按需 Wiki user-auth / inspect / tree scan / topics / candidates / subtree profile | 有限摘要、树状态、候选文件、profile receipt |
| `bin/digest-job.py` | 已确认多页 digest 的 create/list/status/lease/mark/reconcile/cancel | 有限批次与进度回执 |
| `bin/report-automation.py` | 自动报告 status/decision/configure/check/lease/complete；不创建宿主任务 | 设置状态、缺口判定、租约与真实运行回执 |
| `bin/dreaming.py` + `lib/dreaming_cli_*.py` | 主入口只校验 KB、组合 parser 和编码错误；schedule/process/review/report/action 子域各自注册 leaf handler | 原有 job/grant/report/action 回执与不含正文的 batch 摘要 |
| `bin/viewer-server.py` | 127.0.0.1 本地 viewer 静态服务、会话鉴权、SQLite 索引/全文检索（`/api/index`、`/api/search`）、健康度（`/api/health`）、设置（`/api/settings`）、实时看板读取与受控手动项更新（`/api/dashboard`）及只读 Dreaming 日志 | 结构化索引/检索投影、看板视图、设置与看板提交回执、运行日志白名单元数据 |
| `bin/index.py` | INDEX rebuild dry-run/apply 的机器协议入口；不承担 journal/Git 收尾 | 变化/hash/副作用回执 |
| `bin/kb-mutate.py` | validate/execute 非 digest mutation plan | validation report / committed receipt |
| `bin/context.py` | 按 intent 读取有限 context 投影 | `byteworker-context-view/v1` |
| `bin/semantic.py` | 校验 IM 等结构化语义结果 | validation report / 稳定 error code |
| `bin/kb-query.py` | search / conflict-search / evidence / source-record；conflict-search 对多 query 只扫描节点一次 | 有覆盖信息的有限候选、同源定位与短 snippet |
| `bin/doctor.py` | scan / fix 检查兼容性；feedback / bundle 路由运行反馈 | finding、修复回执、邮件草稿或本地 ZIP 回执 |
| `lib/digest_feedback.py` | 按 run id 从已有日志重建可对外分享的技术时间线 | 白名单投影，无知识库内容或来源标识 |
| `bin/resolve-users.sh` | 按 open_id 最多 4 路只读解析 person 身份与当前通讯录画像，按 ID 确定性归并；默认 TSV 兼容旧调用 | `byteworker-resolved-users/v1` JSON 或兼容三列 TSV |
| 其它 `bin/*.sh` | 外部拉取、索引/links 重建、viewer、安装与更新辅助 | 明确的文件或 JSON/文本回执 |

机器协议只统一执行边界，不做插件发现，也不改变底层业务语义。普通工具调用的成功或失败由
`byteworker-cli/v1` envelope 表达，并从 registry 附加 `command_path/stability/side_effect`。
`bin/byteworker <command path> --help` 是只读发现路径，必须在 update、cache 写入、optional runtime
探测和业务 handler 之前返回；已注册底层工具原样继承 argparse 文本与退出码，launcher 原生命令
由 registry 渲染帮助，成功时退出码均为 0。Agent 通过 `commands list/describe/search --json` 读取
结构化命令事实，不解析人类帮助文本，也不加载完整 `bin/README.md`。

对外命令路径分为两个名字层：`system/source/digest/kb/automation/external/maintainer` 是推荐的逻辑
namespace，原有 `digest-flow`、`kb-query` 等扁平路径是稳定兼容入口。二者只在
`lib/command_registry.py` 中建立 alias 关系；launcher 在依赖探测和 facade 调用前把推荐路径解析到
同一个既有 handler，不复制 parser 或业务实现。manifest 为直接命令返回 `preferred_path`，并单列
`aliases/namespaces`；description 接受两种路径并在使用 alias 时返回 `alias_target`。仓库调用方尚未
完成迁移前，不隐藏或删除扁平入口，也不物理移动 `bin/` 执行器。
需要在 Python import 前运行的 preflight 和 deps 刷新同时识别 system 路径。doctor 的扫描问题回执
与参数错误在 facade 层分别编码。定期抓取使用统一 Bundle 输出，旧的来源输出参数继续兼容。
Dreaming 手动来源通过 `process digest-source` 创建或恢复子运行、预检及登记无变化回执。

facade 子进程隔离保留 update-before-import、runtime 环境和异常边界。stdout 由
`lib/bounded_process.py` 流式收集：1 MiB 内维持既有 inline 语义，超过后不再进入 envelope 内存，
而是保留为 `0600` 临时 artifact；stderr 持续排空但只保留 64 KiB。receipt 带 size、SHA-256、
content type 和临时文件标记，调用方消费后删除。真实 workflow metadata 显示当前固定进程成本通常
低于 active duration 的 1%，因此不以微基准引入单进程 fast path；决策基线见
[`2026-09-command-performance.md`](evidence/benchmarks/2026-09-command-performance.md)。

### 4.3 Source 子系统

Source 子系统允许 provider 内部异构，但交给事务层的边界必须统一：

```mermaid
flowchart LR
    CLI["bin/source.py"]
    CLISVC["lib/source_cli_service.py<br/>通用应用操作与输出回执"]
    OPC["lib/source_operation_contract.py<br/>声明式参数 schema"]
    OPS["lib/source_operations.py<br/>结构化 operation registry"]
    CHATOPS["lib/source_chat_operations.py<br/>群聊 Profile + transport 编排"]
    CAP["lib/source_capture.py<br/>结构化 auth / inspect / capture 兼容实现"]
    HOST["宿主抓取 / pull-chat.sh<br/>文档、妙记、Web、本地、群聊"]
    PROF["lib/source_profiles.py<br/>CaptureProfile 生命周期"]
    PROFV["lib/source_profile_providers.py<br/>provider v2 validator"]
    ADP["lib/sources/adapters/*<br/>Provider -> Bundle"]
    SPEC["lib/sources/request_specs.py<br/>机器可读 request 契约"]
    CONF["adapters/conformance.py<br/>重载后的 provider 一致性复验"]
    MODEL["lib/sources/models.py<br/>严格 SourceBundle schema"]
    REG["lib/sources/registry.py<br/>Bundle adapter registry"]
    BRIDGE["lib/sources/transaction_bridge.py<br/>迁移期 legacy source 物化"]
    SNAP["lib/snapshot_store.py<br/>已提交历史快照"]
    PROJ["lib/sources/record_projection.py<br/>旧 raw 查询兼容"]
    TXN["lib/digest_txn.py"]
    QUERY["lib/kb_query.py"]

    CLI --> OPC
    CLI --> CLISVC
    CLISVC --> OPS
    CLISVC --> REG
    CLISVC --> PROF
    OPS --> OPC
    OPS --> CHATOPS
    OPS --> CAP
    OPS --> PROF
    CHATOPS --> HOST
    PROF --> CAP
    PROF --> PROFV
    CAP -->|"capture envelope"| ADP
    HOST -->|"已抓取 artifacts"| ADP
    CLI -->|"bundle request / bundle-out"| REG
    REG --> ADP
    REG --> SPEC
    ADP --> MODEL
    REG --> CONF
    CONF --> ADP
    TXN --> MODEL
    TXN --> REG
    TXN --> BRIDGE
    SNAP --> CAP
    SNAP --> TXN
    QUERY --> PROJ
```

当前真实能力按三个正交集合声明，调用方通过 `source capabilities` 查询，不能把“已支持
Bundle”误认为“也必须有同形态网络 capture”：

| 能力 | 当前来源 | 边界 |
|---|---|---|
| operation | `meego`、`feishu_base`、`aeolus`、`feishu_chat` | 前三类提供结构化 auth/inspect/capture；群聊用 Profile 包装 `pull-chat.sh` 完整分页 |
| Profile | `aeolus`、`meego`、`feishu_base`、`feishu_chat`、`feishu_doc`、`feishu_wiki` | 全部统一为 `byteworker-source-profile/v2`；历史 Aeolus v1 Profile 通过 `doctor migrate` 一次性迁移 |
| Bundle adapter | `meego`、`feishu_base`、`aeolus`、`feishu_chat`、`feishu_doc`、`feishu_minutes`、`web`、`local_md` | 所有单来源统一输出 `SourceBundle v2` |

- 风神 adapter 从本机地址配置读取看板根地址与 Passport 交换端点；看板校验和全部 HTTP 请求复用同一配置。
- Meego/Base/Aeolus 可用 `capture --bundle-out` 从完整 capture 同步产生 Bundle。
- Meego `inspect / capture` 对空间主页返回 `SOURCE_SELECTION_REQUIRED`，不生成 Bundle 或
  Profile，也不发起网络业务读取；用户提供具体 Story View URL 后才进入标准 inspect / capture。
- `capture --bundle-out` 必须先在内存中完成 Bundle 校验，再预检并暂存两个不同的输出路径；
  第二个替换失败时恢复第一个文件，且拒绝 `--out` 与 `--bundle-out` 指向同一路径。通用
  `bundle request` 只接受 `capture_path`，拒绝同时存在的内联 capture，避免两份内容真相。
- 群聊的 Profile capture 直接输出 Bundle，并把逐字稿和 locator artifact 保存在 Bundle
  旁的业务临时目录。
- 群聊 operation 单独位于 `lib/source_chat_operations.py`；它复用 `pull-chat.sh`，避免把
  高水位、transcript/locator 编排继续堆进结构化 `source_operations.py`。
- 飞书文档、妙记、Web 和本地文件由宿主能力先抓取原始 artifact，再用
  `source bundle --source-type ... --request ... --out ...` 进入同一边界。
- `source bundle-spec --source-type ...` 从 adapter builder 实际签名生成顶层必填/可选字段
  （排除仅供内部 capture 直传的 `capture/skill_root`），并附 adapter 层维护的
  artifact/component/source UID 规则；调用方不得靠猜测构造 request。
  `--request` 只接受临时或 KB 内 JSON 文件路径，内联 JSON 和不存在路径使用不同稳定错误码。
- `feishu_meeting` 是日历、妙记、投屏文档组成的复合编排，不注册伪造的单来源 adapter；
  各物件先各自产生 Bundle，再由 meeting/batch 流程组合。
- 报告周期日历发现复用上述复合编排：Calendar 只负责完整枚举 accepted event 和提供 event
  元信息，纪要 / 共享文档分别进入 `feishu_doc` Bundle，妙记 transcript 进入
  `feishu_minutes` Bundle。该通道没有 Profile，也不能把 Calendar 响应伪造成 raw / Bundle。
- `source_capture.py` 已按 provider 拆分为 `source_capture_common.py`、`source_capture_meego.py`、`source_capture_base.py`、`source_capture_aeolus.py`，主文件仅保留 diff/IO 与兼容 re-export，不应继续吸收新 provider 逻辑。
  transaction/query/CLI 分支。

#### 4.3.1 最终领域模型

Source 子系统统一的是交接契约，不是 provider 的内容结构：

| 术语 | 最终定义 | 关键边界 |
|---|---|---|
| `SourceRef` | `source_type/source_uid/source_url/title/revision` 组成的稳定来源身份 | revision 可空；UID 不随一次抓取变化 |
| `CaptureProfile` | `selector/capture_policy/routine` 描述“下次怎样读” | 不保存凭据和抓取结果；显式修改产生新 revision |
| `SourceCapabilities` | adapter 对 component kind、coverage、稳定记录 ID、record index 和 diff 能力的真实声明 | `record_index` 或 incremental diff 必须以稳定记录 ID 为前提 |
| `SourceBundle` | 本次实际读到的 identity、components、coverage、anchors、provider metadata 和可选 record index | 是进入 digest 的唯一来源交接；不定义统一正文 AST |
| `SnapshotStore` | 从不可变 raw 中定位最新或显式历史的、已提交且完整的 snapshot | 返回 raw/path/ingested/source 等出处；坏 raw、身份不符、未提交 raw 均 fail closed |
| `ChangeSet` | baseline、added、changed、left_view 等有限变化集合 | `left_view` 只表示离开当前视图，不等于删除或取消 |
| `DigestPlan` | Agent 对节点、evidence、journal 和 commit 的完整写入决策 | v2 只引用 Bundle，不复制 source identity 或 anchors |

`SourceBundle.components` 保留 provider 自身形态：文档可以是 body/comments/whiteboard，
群聊和妙记是 transcript，Web/本地资料是 body，结构化来源是 canonical records snapshot。
component 使用 `verbatim` 或 `canonical-json` 模式；两者都可用 JSON Pointer 选择 wrapper
内值，但 verbatim 目标必须是字符串，canonical-json 则规范序列化选中值。不为了“统一”而把
飞书文档、Meego、Base、风神压成同一个内容 AST。

飞书 whiteboard component 只包含结构化节点 JSON。抓取和语义层都不生成、读取或分析预览图片；
坐标、尺寸、父子关系和 connector 可作为结构证据，只有渲染后才能观察到的外观语义保持未知。
这不改变 whiteboard component/hash schema，因此历史 raw 无需迁移。

通用 schema 校验只证明 envelope 合法，不证明字段仍然忠于 provider。Bundle 从磁盘重载并
进入事务前，registry 必须调用 adapter 的 `validate_bundle`：结构化来源从唯一的
`snapshot` component 重新构造期望 Bundle，并复验 identity、coordinates、coverage、
anchors、record index 和 `snapshot_hash`。事务派生的 `payload_hash` 单独由事务复算，不参与
provider 一致性比较。任何差异都必须在写 raw 之前 fail closed。

Hash 语义必须区分：

| Hash | 表示什么 | 用途 |
|---|---|---|
| component digest | 单个 component 规范字节的 SHA-256 | 独立判断正文、评论、白板或 records 是否变化 |
| `snapshot_hash` | 结构化 records snapshot 自身 | 结构化来源快速比较完整视图 |
| `payload_hash` / raw `content_hash` | 事务对全部 components 重算后的组合 hash | 同源版本判重与 Bundle 完整性复验 |
| `digest_key` | 来源身份与实际 payload 组合后的幂等键 | `noop/new_version/resume_failed` 判定 |

#### 4.3.2 Profile、快照与查询的最终规则

- v2 Profile 的公共生命周期由 `lib/source_profiles.py` 管理，当前覆盖 Meego、Base、
  群聊、飞书文档和 Wiki 子树；provider validator 严格校验
  selector 和 capture policy；未知字段、未知 provider、凭据字段全部拒绝。
- `sources/` 历史上还可能含不属于 CaptureProfile 的日历/调度配置；枚举时只忽略“无 Profile
  schema 且 source_type 不受 Profile 支持”的明确异类文件。任何声称为受支持 source type 的
  畸形 Profile 仍 fail closed，不能借兼容过滤隐藏。
- Base/群聊等新增 provider 规则放在 `lib/source_profile_providers.py`，避免 Profile 的
  持久化、revision 和 Git 生命周期继续吸收 provider 分支。provider validator 只依赖
  `source_profile_contract.py` 的中立错误类型，不反向 import 生命周期模块。
- `credential_safety.py` 对 Profile 与 Bundle 统一拒绝 URL userinfo、query/fragment 中编码或
  分隔符变体的认证字段，同时允许 `app_token/root_node_token` 等明确资源标识。
- 群聊的一次性显式窗口与 routine 增量 Profile 分开：启用 routine 必须使用
  `since_last=true`；高水位来自已提交 raw，Profile 只保存策略和 overlap。
- routine 优先且只按已注册 Profile 重放配置；没有 Profile 的历史来源才允许兼容读取 raw 上的
  routine。已有 Profile 时禁止从最近 raw 猜测或拼接抓取参数。
- `SnapshotStore` 默认选择同一 `source_type + source_uid` 最新的已提交完整 raw，也支持
  `raw_id` 或历史序号显式选择；current capture 与 previous snapshot 必须身份一致。
- collection adapter 可生成
  `record_id/title/source_time/locator/fields` 的 `byteworker-record-index/v1`。
  查询优先使用这个 provider-neutral 投影，完整 provider payload 继续作为 raw component 保留。
- 旧 raw 没有 record index 时，仅由 `lib/sources/record_projection.py` 做 Meego/Base/Aeolus
  兼容投影；新增 provider 不得因此修改 `lib/kb_query.py`。
- 迁移期 legacy frontmatter/source 字段仅由 `lib/sources/transaction_bridge.py` 物化；
  provider 规则不得重新散回 transaction core。

### 4.4 Wiki 探索与批量任务

Wiki 空间探索是独立应用服务，不是假装成正文 capture provider：

```mermaid
flowchart LR
    USER["用户提供 Wiki 空间 URL"]
    WCLI["bin/wiki.py"]
    AUTH["lark-cli --as user"]
    TREE["lib/wiki_explorer.py<br/>完整树 / 选定子树"]
    STATE["KB state/wiki/<br/>无 TTL、完整才替换"]
    TOPIC["有限 topics / candidates"]
    CONFIRM["用户确认具体页面"]
    JOB["lib/digest_jobs.py<br/>租约批次 checkpoint"]
    DOC["逐页 feishu_doc Bundle"]
    TXN["provider-neutral digest transaction"]

    USER --> WCLI --> AUTH --> TREE --> STATE
    TREE --> TOPIC --> CONFIRM --> JOB
    JOB --> DOC --> TXN
```

职责与边界：

- `lib/wiki_explorer.py` 负责 lark-cli user adapter、真实 `space_id/node_token` 解析、BFS、
  coverage/tree hash、原子状态替换、有限主题汇总和候选页元数据筛选。
- 全空间必须列 `space_id` 根节点，不能用首页 `has_child` 决定是否有树；子树根则至少尝试一次
  child list。分页或任一节点请求失败、超过 `max_nodes`、被 `max_depth` 截断都不替换完整状态。
- baseline 没有 TTL，普通启动与 routine 都不自动刷新整空间。`feishu_wiki` Profile 只监控用户
  确认的 `space_id + root_node_token` 子树；默认只比较结构。
- `lib/digest_jobs.py` 只保存用户确认的页面身份、状态、租约和事务 receipt 定位。它不读取 Wiki
  正文、不写知识节点；事务提交和任务标记之间的崩溃窗口由 committed raw reconcile。
- 页面仍逐个进入既有 `feishu_doc` adapter 与事务。因此 Wiki 不进入 operation/Bundle 集合，
  也不允许修改 `lib/digest_txn.py` 或 `lib/kb_query.py` 解析树/job 私有格式。
- `bin/byteworker-cli.py` 仅通过子进程映射暴露 `wiki` / `digest-job`。普通路径不 import 这两个
  模块，不检查 auth、不扫描状态、不创建目录；这是冷路径兼容契约。

### 4.5 写事务

```mermaid
flowchart TD
    LOAD["加载单来源 plan v1/v2<br/>或 batch plan v1/v2 + Bundles"]
    PAY["逐 component 读取<br/>verbatim 或 canonical JSON"]
    HASH["重算 component hash / content_hash / digest_key"]
    PREF["扫描同源 raw<br/>new_source / new_version / noop / resume_failed"]
    VAL["校验节点 schema、sources、links、evidence、base_sha256"]
    LOCK["获取共享 KB 写锁<br/>.git/byteworker-write.lock"]
    WRITE["原子写 raw / provenance / nodes"]
    DERIVE["重建 INDEX + journal"]
    GIT["精确 git add + 本地 commit"]
    REC["receipt"]
    ROLLBACK["恢复文件和 Git index"]

    LOAD --> LOCK --> PAY --> HASH --> PREF --> VAL --> WRITE --> DERIVE --> GIT --> REC
    WRITE -->|"任一步失败"| ROLLBACK
    DERIVE -->|"任一步失败"| ROLLBACK
    GIT -->|"提交结果待核实"| CHECK{"核对 HEAD 和暂存树"}
    CHECK -->|"确认提交成功"| REC
    CHECK -->|"确认尚未提交"| ROLLBACK
    CHECK -->|"无法判定"| STOP["保留现场，报告对账失败"]
```

digest、Profile、provenance backfill、postflight 和通用 mutation 全部使用
`lib/kb_write_txn.py` 的同一个 advisory lock；不能再为不同 writer 创建互不相见的锁。

digest 之外的 update/context/dashboard/report 使用 `byteworker-kb-mutation/v1`；thinking 复用
`update` operation。`digest-txn` 与 `kb-mutation` 均通过 `lib/node_patch.py` 支持对既有节点的
结构化 `patch`（`frontmatter_set/add/remove`、`append_sections/replace_sections`）和可选
`auto_sync_backlinks: true`，由工具层在事务内自动维护对端已有节点的双向 `links`，避免 Agent 全量重写。
`update` operation：
Agent 提供候选、目标 `base_sha256`、章节模式、冲突处置、journal 摘要和 commit message；
`lib/kb_mutation.py` 在锁内重新校验，执行完整替换/固定章节替换/保留手动章节替换，按需重建
INDEX，并统一完成 journal、精确暂存、commit 和 rollback。它不允许写 raw/provenance/sources。

工作看板的 Python 读模型由 `lib/dashboard_view.py` 提供。对话使用 `dashboard view`，Viewer 使用
带会话访问控制的 `GET /api/dashboard`，两者调用同一生成器。它读取 `settings.md` 的长期关注
和看板提醒、已绑定节点的摘要、context 时区及当日 journal。没有绑定项时跳过节点扫描。
「需要关注」来自手动看板提醒。同时输出结构化字段（供 Viewer 工作台卡片与引用浮卡消费）和兼容的 `markdown` 文本，
读路径无文件、外部来源或 Git 副作用。日志只作操作记录，不得为了填充“今日进展”创建业务事实。
日报和周报使用 `dashboard inputs` 读取同一手动项解析器，不生成完整视图。

`lib/dashboard_settings.py` 拥有手动项格式和旧看板的只读兼容解析。dashboard mutation（含对话侧 `kb-mutate` 与 Viewer 侧 `PATCH /api/dashboard` 调用的 `lib/kb_mutation.py:update_dashboard_settings`）统一只写
`settings.md`，已有文件只允许修改固定章节，并在共享写锁内执行校验、journal 记录与原子本地 Git commit；若存在未迁移的旧 `dashboard.md` 则拒绝网页覆写并提示先执行迁移。迁移命令复用共享锁、baseline 校验、文件与
Git index 快照及回滚。事务逐项比较手动内容，写后复读，才移除 `dashboard.md`，并在同一
本地 commit 提交两者和迁移审计日志。内容歧义、不一致或提交失败时保留旧看板。

postflight 在共享锁内扫描和修复；repair、路径检查、暂存、commit 或 receipt 失败时恢复目标文件、
Git index 和必要的 HEAD ref。事务成功的唯一证明是 `status=committed` 和 commit hash。Agent
已生成候选、validate 成功或文件看起来存在，都不等于事务完成。

标准 digest 在 plan 完成后调用 `digest-flow commit`，由 flow 委托 execute。单来源和批量 execute
在共享写锁内一次读取和完整校验，复用该次 payload 与候选，避免锁前、锁内重复全量扫描和物化。
同内容的 raw 必须按 Git 对该路径的规则核验为 HEAD 中已完成的版本，才可用于幂等判定。
提交回执丢失时，以提交前 HEAD、预期暂存树及当前提交父节点核对结果。确认未提交才回滚；
无法核对则报 `DIGEST_TXN_ROLLBACK_FAILED`，保留文件、暂存区与提交供恢复。
基线、暂存区、脏路径、来源绑定和证据均在锁内检查；期间不执行网络抓取或模型调用。独立 validate 保留为失败诊断入口，不是标准成功路径。receipt 之后只允许一次紧凑的
HEAD/INDEX/工作区核验，不把 raw、provenance、候选、节点正文或完整 diff 重新送回 Agent。

### 4.6 查询、语义校验与维护

| 模块 | 核心职责 | 允许写入 |
|---|---|---|
| `lib/kb_query.py` | 无持久数据库的节点召回、一跳扩展、evidence 和结构化记录查询 | 否 |
| `lib/context_view.py` | 解析固定 context 章节并按 intent 返回有预算投影 | 否 |
| `lib/semantic_policy.py` | 校验 IM 分数、阈值、reason code 和 message evidence | 否 |
| `lib/kb_mutation.py` | 非 digest plan 校验、章节处理和统一事务提交 | 仅显式 execute |
| `lib/provenance.py` | anchor schema、sidecar、节点 `[E]` 物化、raw 扫描 | 仅由事务调用 |
| `lib/provenance_backfill.py` | 历史出处 audit → plan → validate → apply | 仅显式 apply |
| `lib/doctor.py` | 编排布局、节点、raw、provenance、links、报告、Dreaming state、INDEX 与来源契约扫描 | scan 否；fix 受白名单限制 |
| `lib/doctor_sources.py` | 只读检测 Profile/routine 覆盖、raw/Profile 绑定、payload component/digest key 与 record index 漂移 | 否 |
| `bin/rebuild_index.py` | 从真相源重建 INDEX | 是，可确定重建 |
| `bin/index.py` | INDEX 预演/执行 facade；apply 复用 postflight 事务 | INDEX、journal、本地 commit |
| `bin/repair_links.py` | links 修复底层执行器；Agent 通过 `doctor fix` 调用 | 仅由受保护事务调用 |
| `lib/update_postflight.py` | Doctor 预演、执行和更新后修复共用动作白名单及按动作阻断 | 执行时只写获准的确定性修复 |
| `lib/report_automation.py` | 自动报告一次性引导、local-only 配置、运行轨迹、缺口判定与跨报告租约 | 仅写 Git 排除的 `state/report_automation.json` |
| `lib/settings.py` | 面向用户和 viewer 的统一配置 façade；汇总 `.kbconfig`、`sources/`、`context.md`、自动报告和 Dreaming 状态 | 不自建新 truth source；更新只委派给既有 writer |
| `lib/lark_recipient.py` | 配置期把字母用户名通过 user 身份通讯录唯一解析为 open_id；open_id 直填兼容 | 否；失败或歧义时拒绝配置 |
| `lib/dreaming_state.py` | `byteworker-dreaming/v2` 安全路径、`0700/0600`、共享 state lock、原子 JSON 与 v1→v2 迁移 | 仅写 Git 排除的 `state/dreaming/` |
| `lib/dreaming_models.py` | EvidenceBatch、batch、FindingBundle、ActionPlan、ActionClaim 的结构校验 | 否 |
| `lib/dreaming_schedule.py` | 计算各任务到期时间、待补报告周期及报告候选的覆盖要求 | 独立日报发布与租约调度共享同一个待补周期计算。租约发放、退避与优先级由 scheduler 决定 |
| `lib/dreaming_scheduler.py` | 能力导览/运行计划/机器条件三启用闸门、harness truth、fairness、退避、lease/heartbeat、process catch-up 后受限报告 follow-up、maintenance 与报告 owner 冲突 | 通过 `dreaming_state.py` 写 local state |
| `lib/dreaming_run_log.py` | 每个 run 的 leased/heartbeat/renewed/completed/expired 事件、白名单 metrics、终态关联私有摘要、轮转与查询 | `state/dreaming/run-logs/*.jsonl`，仅 `0600` 元数据 |
| `lib/dreaming_diagnostics.py` | `tick` 先记宿主唤醒，再运行无人值守 preflight 和当前版本的调度器；`diagnose` 只读关联唤醒、实际调度决定、租约、run 日志和投递 | 唤醒记录使用共用技术存储；诊断读取不迁移、不领取、不重试 |
| `lib/operation_trace.py` | 本机技术回执，字段与取值白名单、独立锁、有界保留 | 用户私有状态目录；与 KB 写锁和 Git 事务分离 |
| `lib/support_feedback.py` | 从一个 BW、DT 或 DR 编号重建白名单摘要；不使用本地业务调试详情 | 草稿或本地 ZIP，复用 Digest 的呈现层 |
| `lib/dreaming_debug.py` | 本地调试页按 run 关联 batch/report 产物，校验 Finding/evidence 一致性并按需投影原文片段 | 只读 `state/dreaming/`，不复制正文到日志 |
| `lib/dreaming_run_result.py`、`lib/dreaming_run_brief.py` | 校验私有结果，按来源回执与已核验的节点改动生成读者简报；恢复任务可从本轮已提交消息对应的发现还原具体结论 | `state/dreaming/run-results/<run_id>.json`，终态日志按 run id 关联，完成回执与本地查询共用 |
| `lib/dreaming_grants.py` | IM off/monitored/all_visible、persist_finding revision 与降级清理 | grant state、撤销范围内 spool/batch |
| `lib/dreaming_collectors/feishu_im.py` | user identity 的 queryless discovery 和逐 chat 分页。出站时间序列化为整秒，返回规范化消息 | 否 |
| `lib/dreaming_collection.py` | 时间窗口、Profile 选择、message revision 去重、coverage 与时间切片 gap | collected batch |
| `lib/dreaming_batch.py` | 私密 spool、immutable manifest、stage receipt、commit marker、cursor/recovery、TTL GC | `state/dreaming/{spool,batches}` 与 v2 索引 |
| `lib/dreaming_analysis.py` | FindingBundle schema、batch/hash、evidence ref 和 grant revision 复验 | 否 |
| `lib/dreaming_consolidation.py` | Finding event history、当前投影、跨 batch revision、重建和 grant purge | 私密 Finding state |
| `lib/dreaming_process.py` | analysis receipt、可选 consolidation、batch commit/cursor 的幂等编排 | 仅通过 analysis/consolidation/batch owner |
| `lib/routine_identity.py` | 为 INDEX 与 Dreaming 归并飞书文档的历史 UID 和文档链接，确认每个归并来源的 Profile 唯一 | 否 |
| `lib/dreaming_digest.py` | 快照来源与配置版本、关联子运行、在接手旧批次时恢复回执、维护覆盖检查点 | 批次与状态写入使用同一把 Dreaming 状态锁 |
| `lib/dreaming_digest_receipts.py` | 从下游事务、Wiki、聊天窗口和分片日志核验来源结果；登记与恢复复用相同核验 | 只读下游证据 |
| `lib/dreaming_digest_completion.py` | 登记来源结果、核对整批清单与窗口、汇总实际变更 | 成功来源先登记回执再推进检查点，批次收尾在释放状态锁后刷新报告依赖 |
| `lib/dreaming_digest_scan.py` | 通过公开 source 与 Digest facade 有界并发复查已登记来源，直接登记空窗口和无变化，隔离单源失败 | 通过既有 flow、run log 和批次 owner 写入 |
| `lib/dreaming_action_policy.py` | 有限 action kind、Finding/evidence/coverage、确认与 report/archive/alert grant 门禁 | 否 |
| `lib/dreaming_action_ledger.py` | planned/confirm/claimed/committed/cancelled/reconcile、lease epoch fencing、下游 receipt 对账 | 私密 action state 与 v2 索引 |
| `lib/dreaming_reports.py` | morning/daily/weekly 窗口、coverage dependency、私密 packet、owner readiness、delivery outbox 的收件人修正与恢复分类 | 私密 report packet、dependency、outbox |
| `lib/dreaming_report_bundle.py` | 校验单一结构化报告并确定性渲染 summary、内部 Markdown、自包含 HTML、归档快照和宿主无关 manifest | `state/dreaming/reports/<kind>-<period>/artifacts/` 私密产物；`reports/<kind>/<period>.md` |
| `lib/dreaming_report_completion.py` | 报告 job 的唯一成功出口：渲染产物、写 run artifact、完成 lease，并按 `report_delivery` 自动入队/投递 | 更新 run 状态和 outbox；不吞掉本地产物 |
| `lib/dreaming_delivery_lark.py` | 在状态锁内读取收件人并发送已渲染摘要，以真实 `message_id` 完成 outbox；99992361 保存固定原因并停止该条目重试 | 仅更新 delivery receipt 与数值失败码 |
| `lib/report_owner.py` | legacy/Dreaming owner migration 的共同 advisory lock | 仅 `state/report-owner.lock` |
| `lib/dreaming_evaluation.py` | KB/仓库外 Golden/legacy/Dreaming ID 对比、分层 recall 与两周门槛 | 私有评估目录 metrics/history |

## 5. 跨层契约

INDEX 和 Dreaming 在定期摄取的只读兼容层共用飞书文档身份归并。通过已存档的
UID 和 HTTPS 文档链接建立别名关系，链接保留主机和 `/wiki/` 或 `/docx/` 路径，忽略查询参数和锚点。
同名不足以建立关系，其他来源类型仍按各自标识分组。唯一的 Profile 决定归并来源的启停与 cadence，
多个 Profile 对应同一文档时报告冲突。
Dreaming 优先在显式登记为定期的历史记录中选择执行 UID，无此类 UID 时从同源归档恢复。
候选 UID 一致时直接使用；否则要求所有候选的 `ingested` 均为带时区的 ISO8601 时间，
归一为 UTC 后选择最新时间唯一对应的 UID。证据不足时仍以
`DREAMING_ROUTINE_SOURCE_INVALID` 停止，历史文件保留原始身份。多个历史 UID 归并后的运行 revision
根据执行 UID、来源 URL 和 cadence 计算，不随同配置的新 raw 文件名变化。
runner 重放仍使用普通 digest 的 capture 与大输入 planner 契约：群聊 capture 直接用 `--out`
产出 Bundle；预算超限进入既有 `large_digest_worker` 闭包，按 inline/parallel 计划执行。
宿主能力不足或执行失败保持 process 失败，不截断来源、不推进 checkpoint。宿主后台可用性
以真实本地定时任务和 harness 登记为准，不能根据产品名称或配置写入推断已接通。

```mermaid
flowchart LR
    CP["CaptureProfile<br/>怎样读取"]
    SB["SourceBundle v2<br/>本次读到了什么"]
    DP["DigestPlan v2<br/>Agent 决定怎样写知识"]
    BP["DigestBatchPlan v2<br/>多个 Bundle 原子写入"]
    KM["KB Mutation v1<br/>非 digest 候选与基线"]
    IM["IM Semantic v1<br/>分数/reason/证据"]
    PV["Provenance v1<br/>事实在哪里"]
    RAW["Raw + payload metadata<br/>实际保存了什么"]
    RC["Receipt<br/>事务实际完成了什么"]

    CP --> SB --> DP --> PV --> RAW --> RC
    SB --> BP --> PV
    IM --> KM --> RC
```

| 契约 | 所有者 | 关键不变量 |
|---|---|---|
| `byteworker-source-profile/v2` | `source_profiles.py` + 对应 adapter | 无凭据；selector 与 source UID 一致；revision 可重算 |
| `byteworker-source-bundle/v2` | `sources/models.py` | identity、components、coverage、anchors 唯一交接；业务路径不在 skill 仓库 |
| `digest-plan/v2` | Agent + `digest_txn.py` | 只引用 Bundle，不复制 source/anchors；节点候选必须完整 |
| `digest-batch-plan/v2` | Agent + `digest_txn.py` | `inputs[]` 各引用一个 Bundle；禁止复制 source/anchors；全部输入同成同败 |
| `byteworker-kb-mutation/v1` | Agent + `kb_mutation.py` | 路径白名单、base hash、冲突处置、章节保留、journal/commit 同成同败 |
| `byteworker-im-semantic/v1` | Agent + `semantic_policy.py` | 0..4 分数、固定阈值、reason code、message evidence；验证后才能写 |
| `byteworker-context-view/v1` | `context_view.py` | 固定 intent/章节、显式字符预算，不静默截断 |
| `byteworker-workflow-routes/v2` | `SKILL.md` + `workflow_budget.py` + route contract tests | 独立入口闭包可递归展开；静态规则/worker prompt/context/source/总输入/输出预算分离；超限 action 固定 |
| `byteworker-workflow-route/v1` | `workflow-budget resolve` + `resolve_route` | 只返回所选闭包和 prompt 路径；与 inspect 同一 resolver；无 KB/runtime/provider 副作用 |
| `byteworker-workflow-budget-receipt/v1` | `workflow_budget.py` | 显式计量方法与超限分项；可选确认绑定规则和动态输入；动态内容不回显、不静默截断 |
| `byteworker-digest-feedback/v1` | `digest_feedback.py` | 单次运行；草稿只返回邮件字段；ZIP 回执返回文件清单和摘要；不会把原始日志作为附件 |
| `byteworker-provenance/v1` | `provenance.py` | anchor 可解析；绑定 raw content hash；关键事实 `[E]` 可回原文 |
| `byteworker-record-index/v1` | `sources/models.py` + collection adapter + transaction | provider-neutral 有限查询投影；原 provider snapshot 仍保留 |
| `byteworker-wiki-tree-state/v1` | `wiki_explorer.py` | 完整 coverage 才替换；无 TTL；不进入 raw/实体图/LLM 输出 |
| `byteworker-digest-job/v1` | `digest_jobs.py` | 用户确认页面；小批租约；committed/noop 以事务事实为准 |
| `byteworker-digest-run-event/v1` | `digest_run_log.py` + Agent/宿主 stage/usage protocol | 固定阶段/metrics/usage/wait reason；waiting 不计 active duration；6 小时无 lifecycle heartbeat 显示 stale；usage 不续活；无业务正文 |
| `byteworker-digest-flow/v1` | `digest_flow.py` + SourceBundle/analysis/planner/transaction | 私有 phase/artifact checkpoint；确定性阶段自动打点；失败可恢复；只返回固定 next action，不承担语义 |
| `byteworker-digest-analysis-packet/v1` | `digest_analysis.py` | 私有临时产物；一次读取 Bundle；去除结构噪声但保留 component/path/anchor；结构化枚举按 path+text 去重，重复记录状态不得被全局文本去重丢弃；不得进入 skill/运行日志 |
| `byteworker-digest-capture-plan/v1` / `byteworker-digest-capture-receipt/v1` | `digest_capture.py` | 最多 4 个 allowlisted 只读 provider job；输出原子写入；任一失败则 coverage failed |
| `byteworker-digest-parallel-plan/v1` / `byteworker-digest-parallel-shard/v1` | `digest_parallel.py` | 按阶段计量、最多 4 路并发。超限时核验实际分片大小，原始证据保留供定点回查 |
| `byteworker-digest-parallel-result/v1` / `byteworker-digest-reduce-packet/v1` | Agent workers + `digest_parallel.py` | 完整 shard coverage 和边界校验；单一 reducer 处理语义重复、跨分片关系和用户闸门 |
| `byteworker-conflict-query/v1` / `byteworker-conflict-candidates/v1` | Agent + `kb_query.py` | 最多 32 条短 query；同源精确定位；单次节点扫描；工具只召回不裁决 |
| `byteworker-report-automation/v1` | `report_automation.py` | 宿主任务是真相源；local-only；last attempt/run/success 可恢复；check 只对未成功 period 返回 due；单租约防重叠 |
| `byteworker-settings/v1` | `settings.py` + viewer API | 配置聚合视图，不替代底层 truth source；Viewer 可修改访问保护、Dreaming 安全开关/频率/日志/摘要/本地任务偏好和 Source Profile routine；API 保留旧自动报告的只读兼容字段 |
| `byteworker-dreaming/v2` | `dreaming_state.py` + `dreaming_scheduler.py` | 缺失即关闭；v1 原子备份后迁移；`0700/0600`；schedule/harness/harness_preferences/logging/grant/job/run/cursor/gap/receipt/source checkpoint；enabled 与 operational 分离；默认不接管报告 |
| `byteworker-dreaming-digest-batch/v1` / `byteworker-dreaming-digest-result/v1` | `dreaming_digest.py` + `dreaming_digest_completion.py` + Agent runner | 批次固定来源清单与 Profile revision，记录子运行、成功回执或失败码。清单漂移拒绝更新；部分完成只推进成功来源 |
| `byteworker-dreaming-run-event/v1` | `dreaming_run_log.py` | 稳定 run_id；事件/stage/metrics 白名单；无业务正文；独立日志锁、5 MiB 轮转与 1..365 天保留 |
| `byteworker-dreaming-run-result/v1` | Agent / 报告完成入口 + `dreaming_run_result.py` | 私有语义摘要和可选来源说明。耗时按租约核算，来源状态与库变更按下游回执核验，未知单列。诊断反馈不读取此正文 |
| Dreaming 跨阶段结构契约 | `dreaming_models.py` | schema 白名单、必填结构、枚举和 evidence ref 形状；不复刻业务语义 |
| `byteworker-evidence-batch/v1` | `dreaming_collection.py` + `dreaming_batch.py` | principal/grant revision、窗口、coverage、message anchors、私密 spool refs |
| `byteworker-dreaming-batch/v1` | `dreaming_batch.py` | collected→analyzed→consolidated→committed/aborted；commit marker 先于 cursor |
| `byteworker-finding-bundle/v1` | Agent + `dreaming_analysis.py` | 当前 batch id、合法 kind/confidence、非空 evidence refs 且全部来自 manifest |
| `byteworker-findings/v1` | `dreaming_consolidation.py` | history 是恢复源、projection 可重建；事件键 `batch_id+finding_id` 幂等 |
| `byteworker-action-plan/v1` | Agent + `dreaming_action_policy.py` | action kind 白名单；policy_result、确认、recapture 和 coverage 由 Python 重算 |
| `byteworker-action-claim/v1` | `dreaming_action_ledger.py` | run/lease epoch/grant revision 绑定；dedupe key；真实下游 receipt 后才 committed |
| `byteworker-report-document/v1` | Agent + `dreaming_report_bundle.py` | 单一语义结果；日报摘要最多 500 字，晨报和周报为 300–500 字；章节引用只能指向已声明来源 |
| `byteworker-report-artifacts/v1` | `dreaming_report_bundle.py` | 四类私密产物路径、归档快照路径、media type、audience 与 hash；HTML 预览不要求宿主私有 API |
| `byteworker-finding-event/v1` | `dreaming_consolidation.py` | proposal/feedback 事件；request-id 幂等；projection 可重建 |
| `byteworker-shadow-evaluation/v1` | `dreaming_evaluation.py` | 只含指标与 sample IDs；评估输入拒绝业务文本字段 |
| `byteworker-resolved-users/v1` | `bin/resolve-users.sh` | 精确 open_id 输入；身份失败不创建 person；部门为空不表示调动；`resolved_at` 带时区 |
| `byteworker-runtime-check/v1` | `runtime_deps.py` | 绝对 executable、可执行探测与同源 PATH；显式 override 无效时不静默 fallback |
| `byteworker-session-preflight/v1` | `session_preflight.py` | 健康无 notice；blocking 阻止依赖业务；报告迁移和更新只返回有限行动项 |
| `byteworker-cli/v1` | `machine_protocol.py` | 稳定 `status/data/error/context`，不泄漏完整 argv 或正文 |
| transaction receipt | `digest_txn.py` / `kb_mutation.py` | `committed/noop` 语义明确；写入和 commit 同成同败 |

doctor 不要求临时 `SourceBundle` 或 `DigestPlan` 在事务完成后继续存在，而是检查其落盘结果：
Profile schema/path、raw component 元数据和 digest key、Profile 绑定、record index、provenance
闭环。历史 routine 缺 Profile 按来源能力分级：Meego/Base/Aeolus/群聊缺失为 error，
飞书文档兼容 raw 但提示 warning；尚无 Profile schema 的来源才记兼容 info。任何 Profile 创建或迁移都
包含 selector/capture policy 的语义判断，因此不属于 `doctor fix` 或 post-update auto-fix。
Dreaming state 是本地后台控制面的配置真相源；doctor 只读校验 v2 schema 和飞书投递等关键
配置，不调用会写入迁移备份的 state loader，也不修复 `state/dreaming/`。

## 6. 失败边界与安全策略

```mermaid
flowchart TD
    START["开始一次写操作"]
    AUTH{"授权和分页完整？"}
    PATH{"业务文件均在允许目录？"}
    HASH{"Bundle / payload hash 一致？"}
    CONFLICT{"存在未裁决冲突？"}
    DIRTY{"目标路径、Git index、remote 安全？"}
    WRITE["事务写入"]
    OK["返回 committed receipt"]
    STOP["Fail closed<br/>不写 KB，不声称成功"]
    ASK["交还用户裁决"]

    START --> AUTH
    AUTH -->|"否"| STOP
    AUTH -->|"是"| PATH
    PATH -->|"否"| STOP
    PATH -->|"是"| HASH
    HASH -->|"否"| STOP
    HASH -->|"是"| CONFLICT
    CONFLICT -->|"是"| ASK
    CONFLICT -->|"否"| DIRTY
    DIRTY -->|"否"| STOP
    DIRTY -->|"是"| WRITE --> OK
```

任何“不确定但继续写”的实现都违反本架构。权限不足、分页不完整、身份不一致、凭据污染、
hash 不一致、重复 ID、目标文件并发变化和 KB remote 都必须 fail closed。

INDEX 重建继续阻断涉及索引输入的重复字段。仅当 raw 的重复字段全是索引不读取的
`comment_count`、`comments_status` 或 `whiteboards_status` 时，索引事务可继续。
doctor 仍报告这些结构错误，重建只写 INDEX 和 journal。

URL 凭据污染包括 userinfo，以及 query/fragment 中大小写、百分号编码、连字符/下划线变体的认证
字段。所有 durable writer 先竞争同一个 KB 写锁；锁内必须重新检查 staged/dirty/baseline。
IM 阈值不一致、未知 reason code、缺 message evidence 和 context 超硬预算也必须 fail closed，
不能让 Agent 用自由文本解释绕过。

digest 运行日志位于 KB 私有 `state/digest/`，不竞争 durable content 写锁，也不进入 KB Git。
日志只允许 run/source type/source identity hash、固定 action/stage/status/detail code、版本、时间与非负计数；
禁止正文、标题、人员或群名、URL、凭据、argv、stdout/stderr 和自由文本错误。日志开始失败时不得
继续一个“不可观测”的新 digest；transaction 已 committed 后的结束日志失败只能在 receipt 中标记
degraded，不能把已完成写入伪装成事务失败或触发无条件重写。

反馈出口使用比本地日志更窄的字段与取值白名单。来源类型、哈希、业务计数、usage、路径、对话和
未知原因码均不导出。事务结果只采用已记录的终态或明确的事务阶段回执；缺少这些证据时保持
unknown，事务失败也不推断回滚成功。ZIP 仅在明确要求时生成到两个仓库之外的系统临时目录。

Dreaming 的宿主唤醒与任务运行分别使用 `DT-…` 和 `DR-…`。调度器原样执行真实规则并提供
固定任务决定。已持久化租约但运行日志追加失败时，诊断保留已知关联及缺口；既有 fail-closed
执行边界保持有效。没有唤醒证据只表示未观察到启动。报告成功和投递状态独立取证，pending
保留可重试语义。Viewer 诊断 GET 与本机同源 POST 遵守会话口令；导出不调用业务调试 API。
宿主 runner 在实际执行或启动失败时将已知编号放在可见任务结果首行。诊断默认从最近唤醒开始，
沿调度记录关联具体运行，保留白名单内的固定失败码。诊断编号和固定原因码可显示在 Viewer 调试页。
本地 process 摘要汇总租约窗口内关联 Digest 的阶段耗时、阶段外间隔和宿主上报调用耗时、间隔与
用量，按实测或估算分组。并发子运行墙钟按区间并集核算；阶段耗时仍为累计工作量。反馈出口不加载这些数据。

自动报告另有四条失败边界：任务只能在宿主本地环境中运行；任一 routine 来源的授权、分页或
digest 事务失败时不得继续生成“看似完整”的报告；报告周期 Calendar 枚举必须使用 user 身份且
覆盖完整范围，失败 / 截断时不得把结果降级成“没有会议”；单会议产物允许 best-effort，但已抓取
产物必须 digest committed 后才能进入报告；报告、journal 或本地 Git 回滚点未完成时不得记录
成功。获取到其他运行中的有效租约时应安静退出并保留现有租约，不能并发写同一 KB。
Dreaming 报告核心生成本地 summary、Markdown、HTML、manifest 和 `reports/<kind>/<period>.md`
归档快照，宿主按 manifest 选择预览方式。HTML 必须自包含且不加载
外部脚本、样式、字体、图片或网络资源；宿主可自行预览，不能预览时返回本地文件链接。飞书发送失败只影响对应 outbox，
不能删除本地产物或声称已经送达。
报告完成在 Dreaming 状态锁内验证活跃租约、类型、周期和覆盖后发布归档；独立 render 仅写私有临时预览。
自动日报和周报的普通消息和定期来源缺口在准备和发布时均转换为报告限制，不推进来源检查点。周报用来源名称或消息采集范围标识缺口，按知识库时区列出周内未覆盖的各段时间。发布时锁内复核结果写入 Markdown 和 HTML。非法来源配置和未解决的知识库回滚失败仍阻断发布。
独立基础日报不使用摄取租约，只用已验收的 Finding 和可按原始时间归期的 Git 归档事件。
私有 Markdown 版本和待发布凭证先落盘，再原子替换用户归档。中断后重放发布凭证。
事故与补充版本按周期记录。基础版的发布凭证只确认 Markdown 到点可读。
同一期正式报告保留调度资格，由报告完成入口生成 HTML。已启用投递时，成功收尾和摘要入队
共用一次状态写入，随后在独立状态锁事务内发送并保存回执。普通投递失败可以用原 outbox id
重试；99992361 需先确认收件人并按原 ID 修正，恢复检查跳过该项。
手动补报由 `dreaming report start` 经 scheduler 领取指定日报或周报周期，不修改时间安排。
用户逐项明确接受的定期来源缺口与说明保存在私有 lease；reports 层只对这些缺口提供 partial
packet，不推进来源 checkpoint，不放行消息缺口或非法 Profile。completion 强制披露限制；
scheduler 在发布锁内重查未接受的缺口。报告生成成功独立于来源处理成功，正式完成清除该周期
欠账并保留原始来源失败记录。手动补报默认不投递，只有显式 `--deliver` 才使用已有投递配置。
宿主确认只能更新 host outbox，飞书条目由机器人 adapter 用实际 message_id 确认。

Dreaming 另有九条边界：缺失状态必须等同关闭；未记录当前版本能力导览、完整运行计划或机器
运行要求确认时拒绝启用；`enabled=true` 但 harness 未登记时 `operational=false`，不能声称会
自动运行；宿主须有真实本地任务与首次触发证据才可 register；旧自动报告仍声明 enabled
时拒绝接管 daily/weekly；maintenance 只能调用 doctor
公开 facade 和 `auto_fix` 白名单，重要未决项按问题保留；Dreaming 状态损坏、租约过期或 job 失败只影响
Dreaming，不得阻塞、回滚或改变 digest/search/update 和旧自动报告。`partial/failed` 不覆盖
job 的 `last_success`。v1→v2 迁移必须先写本地私密备份，再原子替换 state；未知 schema 或迁移
失败保持 Dreaming fail closed，不能猜写或影响其它能力。运行日志只能保存白名单元数据和计数，
不得保存 IM/Finding 正文、人员群名、URL、凭据、argv 或 stderr；日志失败不得被伪装为可审计成功。
process 只有在全部启用 routine 来源按普通 digest 成功标准完成、来源清单和 Profile revision 未
漂移后才能成功；任一来源失败不得推进报告覆盖 checkpoint。
交互向导不得把推荐值当作用户确认，不得因修改单项设置而清空其它已授权项，也不得把
`operational/persist_report/instant_alert/harness` 等内部名字作为面向用户的必答概念。

## 7. 怎样扩展而不让架构失控

### 7.1 新增一种来源

```mermaid
flowchart TD
    N["新增 provider"]
    P["定义 SourceRef、selector 和 capture policy"]
    RPT{"是否确定性、可重放或定期读取？"}
    O["实现 auth / inspect / capture operation adapter<br/>并定义 Profile"]
    H["声明宿主抓取边界<br/>输入已抓取 artifact"]
    B["实现 Bundle adapter + capabilities"]
    C["输出 components / coverage / anchors<br/>collection 可输出 record_index"]
    T["增加 adapter / bundle / profile / E2E 测试"]
    D["更新 ARCHITECTURE / DESIGN / 来源 reference"]
    X{"是否修改了 digest_txn 或 kb_query 的 provider 分支？"}
    R["架构错误：退回 adapter / compatibility 层"]
    OK["允许合入"]

    N --> P --> RPT
    RPT -->|"是"| O --> B
    RPT -->|"否"| H --> B
    B --> C --> T --> D --> X
    X -->|"是"| R
    X -->|"否"| OK
```

新增来源通常允许修改：

- `lib/source_operations.py` 或拆出的 provider operation adapter；
- `lib/sources/adapters/<provider>.py` 与 registry；
- `lib/source_profiles.py` 的 provider validator；
- 对应 `references/digest-<provider>.md`；
- tests 和本文件。

“统一”要求所有单来源最终进入 Bundle registry，但不要求所有来源拥有相同 transport：
结构化保存视图、群聊等确定性例行来源进入 operation/Profile；浏览器正文、妙记宿主产物等
先由宿主能力抓取，再由薄 adapter 校验。只有真实可重放的 selector/capture policy 才能写
Profile，不能为了矩阵好看而保存不可执行配置。

通常不允许修改：

- `lib/digest_txn.py` 来加入 provider 名称判断；
- `lib/kb_query.py` 来解析新的 provider 私有结构；
- `bin/source.py` 加一串新的 provider 条件分支。

新增 operation provider 时，在 adapter 的 `operation_arguments`、`runtime_requirements` 和
`run()` 中声明参数、runtime 与 handler；`source capabilities`、argparse 和 launcher runtime
解析复用这份声明。共享 operation 上同名参数的定义若不一致，registry 必须 fail closed。

### 7.2 新增命令或写流程

1. 先判断它属于 Agent 语义、确定性应用服务还是纯维护工具。
2. 在 `lib/command_registry.py` 增加唯一 CommandSpec，声明入口、使用者、可见性、stability、
   副作用、runtime、输出协议和按需文档；帮助、manifest、facade 和测试不得再维护平行名单。
3. 确定性命令通过 `bin/byteworker-cli.py` 暴露统一 envelope；通用 facade/launcher 不得按新工具名
   增加协议或 runtime 特例。
4. 外部来源写 raw/节点必须复用 digest transaction；无新来源的节点更新和
   context/dashboard/report 写入必须复用 KB mutation；可重建且不提交的派生预览可使用独立工具。
5. 新的真相源字段或目录必须先修改 `docs/development/DESIGN.md`。
6. 新的主流程或模块依赖必须同时修改本文件。

### 7.3 禁止的演进方式

- 在 skill 仓库生成带业务内容的一次性脚本、plan、capture 或候选节点。
- 因为某个 provider 特殊，就把特殊字段一路泄漏到 transaction、query 和 viewer。
- 绕过 Bundle，把多个不同 source manifest 结构直接交给 Agent 猜。
- 绕过 transaction 手工改 raw、provenance、知识节点、INDEX 和 journal，却仍声称原子完成。
- 为新的 KB writer 创建私有 lock，或让 Agent 手工执行 journal/git 收尾。
- 在多个 reference 重复定义冲突、晋升或评分动作，而不是引用唯一 policy。
- 用文档或最近 raw 猜一个已经有 profile 的结构化来源配置。
- 默认把结构化视图每一行变成实体节点。
- 查询时把整个大型 raw 交给 Agent，而不是使用 `source-record` 有限召回。
- 只修改代码不更新架构文档和契约测试。

## 8. 架构治理：每次开发必须执行

### 8.1 变更判断

以下任一项发生变化，都必须在同一个 commit 中更新本文件：

- 用户信息处理流程、失败路径或成功判定发生变化；
- 新增、删除、重命名 `bin/` 或 `lib/` 的核心模块；
- 模块职责、依赖方向或 provider 边界发生变化；
- SourceBundle、Profile、DigestPlan、Provenance、record index 或机器协议发生变化；
- 真相源、派生物、知识库目录或写入事务发生变化；
- 新增一种来源、新命令或新的持久化流程。

文案、CSS 或单个模板的展示有改动时，先核对是否影响上述边界。边界不变时，架构图可以沿用。

### 8.2 Definition of Done

```mermaid
flowchart LR
    C["代码或行为变更"]
    I{"有架构影响？"}
    A["同步 docs/development/ARCHITECTURE.md"]
    D["若 schema 改变，同步 docs/development/DESIGN.md"]
    S["若 Agent 行为改变，同步 SKILL / references"]
    T["增加或更新契约测试"]
    V["compileall + shell syntax + targeted tests + full tests + branch coverage gate + git diff --check"]
    M{"文档、代码、测试一致？"}
    F["完成"]
    B["继续修正，不得带漂移交付"]

    C --> I
    I -->|"是"| A --> D --> S --> T --> V --> M
    I -->|"否"| T --> V --> M
    M -->|"是"| F
    M -->|"否"| B --> C
```

coding agent 在修改代码前应先阅读本文件相关章节；完成后必须在交付说明中明确：

- 是否改变架构；
- 更新了哪些架构图或为何不需要更新；
- 哪些测试证明实现与文档一致；
- 是否保留兼容层或新增技术债务。

覆盖率由根目录 `.coveragerc` 统一定义：统计 `bin/`、`lib/` 的 Python line/branch coverage，
并通过 coverage.py 的 `subprocess` patch 合并 CLI 子进程数据。CI 固定安装 Node.js 与 `jq`，
执行 viewer runtime、shell 行为与 Python 测试，最后用 `coverage report` 应用最低门禁；
测试不得仅靠 mock 覆盖入口而跳过真实命令形态和退出码。

### 8.3 当前兼容边界和已知债务

这些是**有意保留的真实实现**，不能误删，也不能伪装成已经完成迁移：

| 兼容项 | 当前原因 | 删除条件 |
|---|---|---|
| `digest-plan/v1` | 旧单来源调用仍需读取 | 连续版本无 v1-only 调用且用户结束兼容窗口 |
| `digest-batch-plan/v1` | 旧多来源调用仍内联 legacy source | 连续版本无 v1-only 调用且用户结束兼容窗口 |
| Aeolus Profile v1 | 已部署 profile 使用旧结构 | doctor 可识别且真实旧 KB 验证通过 |
| `lib/source_capture.py` 单文件 | 保持旧 import 和成熟 capture 测试 | provider operation/transport 拆分完成且旧入口有兼容 facade |
| `transaction_bridge.py` | 为旧 raw/frontmatter 物化 provider 字段 | 新 raw/query 不再依赖 legacy 字段 |
| `record_projection.py` | 查询旧 Meego/Base/Aeolus snapshot | 兼容窗口结束或旧 raw 不再需要查询 |
| `resolve-users.sh` 默认三列 TSV | 已有人工/Agent 调用可能按 `open_id/姓名/feishu_id` 消费 | 调用方全部切到 `--format json` 且用户同意结束兼容窗口 |
| `update_postflight.py` 同时承载显式 doctor/index 维护事务 | 保留既有 post-update import/CLI，同时复用已验证 rollback 边界 | 后续有第二类维护 action 时再抽 `kb_maintenance.py`，不得复制事务 |
| `rebuild_index.py` / `repair_links.py` 直接入口 | doctor/index 事务内部执行器与人工底层排障兼容 | 所有 Agent/自动化调用稳定 facade 后，仍可作为内部执行器保留 |
| `lib/report_automation.py` 与 Dreaming 并存 | 既有用户仍由旧宿主任务生成日报/周报；Dreaming 默认不接管 | 显式 owner migration 完成、旧任务停用且兼容期结束 |

任何兼容项的删除还必须同时满足：

1. 连续发布版本中没有只支持旧契约的调用；
2. doctor 能识别旧 raw/profile，且不要求破坏性全库迁移；
3. 旧格式 fixture 和真实旧 KB 的只读验证都通过；
4. 用户明确同意结束兼容窗口。

### 8.4 架构验证矩阵

架构修改不能只验证“新路径能跑”，还要证明 provider 隔离、旧数据读取和失败边界没有退化：

| 层 | 最低验证范围 |
|---|---|
| Adapter / operation | auth、inspect、capture、完整分页、顺序稳定、URL 脱敏、稳定 ID |
| Bundle | schema、credential/path 防护、component、anchor、coverage、canonical hash、重载后的 provider 派生一致性 |
| Profile | v1/v2 兼容、revision、unknown field、URL/userinfo/编码凭据拒绝、非 Profile legacy 配置共存、validator 无反向 import |
| SnapshotStore | latest/history、坏 raw fail closed、source mismatch、baseline/diff |
| Transaction | digest/mutation、batch、no-op、新版本、共享跨进程锁、文件/index/HEAD rollback、章节保留、provenance |
| Query | canonical record index、legacy fallback、latest/history、exact anchor |
| Doctor | Profile v1/v2、routine 覆盖、raw/Profile identity、record index、legacy severity、postflight blocker |
| Digest 反馈 | 单 run 隔离、失败与成功、无终态和缺失或损坏日志、草稿/ZIP 白名单、收件地址覆盖、写入成功后的日志退化 |
| 通用反馈与 Dreaming 诊断 | 前台多命令关联、宿主未观察到与启动失败、无任务领取、显式子运行关联、租约中断、状态与日志不一致、生成与投递独立、Viewer 权限和导出白名单 |
| Session preflight | 更新先于 Python import、健康静默、blocking、更新 notice、报告迁移、PATH/NVM/显式 override |
| Command discovery | registry 唯一性、入口/文档存在、顶层完整分组、嵌套 help 只读且不探测 optional runtime、tombstone 默认隐藏、manifest/description schema |
| Agent route / semantic | workflow 闭包、独立入口自足、context 字符预算、冲突唯一 owner、IM 阈值/reason/evidence |
| 自动报告 | 首次/升级只询问一次、local-only 配置、宿主真相源、跨日报/周报租约、过期恢复、成功/失败回执、每次完整 routine digest |
| Dreaming | 默认关闭无状态写、三启用确认、三类 process schedule、next due、enabled/operational 分离、harness tick、run_id/heartbeat/log retention、due/idle/busy、fencing、旧报告 owner 冲突 |
| End-to-end | 结构化 capture → Bundle、群聊 Profile → Bundle、宿主 artifact → Bundle、会议妙记 + 文档 Bundles → batch 单 commit，以及 Bundle → commit → query/diff 闭环 |

`tests/test_architecture_contract.py` 检查模块依赖方向，不绑定文档措辞或图表数量；
`tests/test_documentation_catalog.py` 固化开发文档目录、生命周期、链接和运行时/归档边界；
`tests/test_source_architecture.py` 固化 core 不含 provider 分支以及本节最终契约。

## 9. 目录导航

```text
byteworker/
├── SKILL.md              # Agent 行为入口
├── AGENTS.md             # coding agent 仓库铁律
├── docs/
│   └── development/
│       ├── README.md      # 开发文档导航
│       ├── catalog.json   # 机器可读文档目录
│       ├── ARCHITECTURE.md # 本文件：流程和模块边界
│       ├── DESIGN.md      # 持久化 schema 与数据不变量
│       ├── governance/    # 文档权威、生命周期与维护门禁
│       ├── decisions/     # 长期架构决策索引与 ADR
│       ├── plans/         # 活跃计划与有启动条件的 backlog
│       ├── evidence/      # 带日期的 review 与 benchmark
│       └── archive/       # 历史设计与已完成计划，非当前权威
├── references/           # 按场景加载的执行细则
├── templates/            # 节点、报告、plan、bundle 骨架；含 Dreaming 自包含 HTML 基础模板
├── bin/                  # CLI facade、直接入口和 shell 集成
├── lib/                  # 确定性 Python 实现
│   ├── runtime_deps.py   # Python/Node/内部 CLI 发现、探测与运行环境
│   ├── command_registry.py # 命令事实、帮助、runtime/副作用元数据与机器清单
│   ├── source_operation_contract.py # provider operation 的 argparse 声明
│   ├── source_cli_service.py # Source 通用应用操作、持久化与紧凑回执
│   ├── session_preflight.py # 每 session 一次的静默公共准备
│   ├── kb_write_txn.py   # durable writer 共享锁和回滚原语
│   ├── kb_mutation.py    # 非 digest 内容事务
│   ├── context_view.py   # 按意图裁剪 context
│   ├── semantic_policy.py # 可校验语义阈值
│   ├── lark_recipient.py # 配置期字母用户名 → open_id
│   ├── doctor_sources.py # Profile/routine/raw 来源契约只读审计
│   ├── source_chat_operations.py # 群聊 Profile capture 与高水位 transport 编排
│   ├── source_profile_providers.py # v2 provider selector/capture-policy 校验
│   ├── wiki_explorer.py # 按需 Wiki 树状态、主题与页面候选
│   ├── digest_jobs.py # 已确认多页 digest 的租约 checkpoint
│   ├── report_automation.py # 自动报告设置状态与跨任务租约
│   ├── settings.py # 统一配置 façade；不替代底层 truth source
│   ├── dreaming_state.py # Dreaming v2 local state、权限、锁与迁移
│   ├── dreaming_models.py # Dreaming 跨阶段结构契约校验
│   ├── dreaming_cli_*.py # Dreaming schedule/process/review/report/action parser + handler
│   ├── dreaming_grants.py # IM grant revision 与撤销清理
│   ├── dreaming_collection.py # 窗口、coverage、gap 与去重
│   ├── dreaming_batch.py # spool、manifest、receipt、commit/cursor
│   ├── dreaming_collectors/ # provider adapter；首个为 Feishu IM
│   ├── dreaming_analysis.py # FindingBundle 与 evidence/grant 校验
│   ├── dreaming_consolidation.py # Finding history、投影与重建
│   ├── dreaming_process.py # process commit 幂等编排
│   ├── dreaming_action_policy.py # ActionPlan 确定性门禁
│   ├── dreaming_action_ledger.py # claim fencing 与 receipt reconcile
│   ├── dreaming_reports.py # 报告窗口、coverage、packet 与 outbox
│   ├── dreaming_report_bundle.py # 结构化报告、归档快照与宿主无关 TXT/MD/HTML 产物
│   ├── dreaming_report_completion.py # 报告完成、lease 回执与配置化投递编排
│   ├── dreaming_delivery_lark.py # 飞书机器人摘要投递 adapter
│   ├── report_owner.py # legacy/Dreaming 跨 scheduler owner lock
│   ├── dreaming_evaluation.py # 私有 shadow 指标与产品门槛
│   ├── dreaming_run_log.py # 白名单运行事件、轮转、保留期与查询
│   ├── dreaming_scheduler.py # 默认关闭的 Dreaming 启停、due job、租约与回执
│   └── sources/          # SourceBundle、adapter、provider conformance、registry、兼容投影
├── viewer/               # 前端知识库浏览器；系统设置页经本机 token API 修改受控配置
└── tests/                # 单元、集成和架构防漂移契约
```

阅读建议：

1. 第一次理解项目：先读本文件第 0、2、4 节。
2. 修改 Agent 行为：再读 `SKILL.md` 和对应 `references/`。
3. 修改数据结构：再读 `docs/development/DESIGN.md`。
4. 修改 Source：再读本文件第 4.3、7.1 节和 Source 重构账本。
5. 修改事务或查询：先确认没有把 provider 特例带回 core。
6. 查计划、证据或历史：从 `docs/development/README.md` 路由，不遍历整个目录。

### Viewer 配置与访问边界

Viewer HTTP 服务按监听端口将访问状态和运行错误写入本机状态目录的轮转日志。访问记录只含方法、预定义路由类别和状态码，省略查询参数、知识库文件名和请求内容。终端保留启动提示和服务端故障。

节点浏览按存储的状态显示节点，创建、更新及核实日期作为元数据。对话搜索按原始证据的
相关性、支持程度和时效判断置信度。节点年龄不触发看板告警、状态推断或搜索降级。

本地 viewer 的页面代码公开；浏览器默认请求的 `/favicon.ico` 通过现有静态检查读取
`/app/favicon.ico`。启用会话口令时，KB 静态 GET/HEAD、`/api/index`、`/api/search`、`/api/health`、Dreaming 日志、设置 API
与实时看板读写均要求同一 token；前端启动后立即将会话口令收纳至本机 `sessionStorage` 并通过 `history.replaceState` 擦除地址栏 URL 中的 `api_token` 参数，API 请求通过 `X-Byteworker-Token` 请求头鉴权。KB 静态内容仅开放 knowledge/raw_data/reports、INDEX.md 和 context.md；
隐藏路径、内部 state/sources/provenance/journal 和越出 app/KB 根的符号链接
始终拒绝；唯一的 state 静态例外是调试页与报告中心链接的 reports/<id>/artifacts/report.html，
同样要求 token 且禁止符号链接改道。`PATCH /api/dashboard` 与 `/api/dreaming/feedback` 额外校验本机 `Host`/`Origin` 以阻断跨站请求。
Viewer 渲染 Markdown 正文时，仅向解析后指向同源 `/kb/` 的归档链接写入当前会话口令，并保留其他查询参数和锚点。

Digest 设置按 Source Profile 的 `routine.enabled` 展示定期清单。移除来源通过设置事务关闭其 routine 并重建 INDEX，保留采集配置、历史归档和重新添加入口。

浏览器的 `viewer/settings-save.js` 跟踪系统设置表单与基线的差量（dirty 状态），通过底部显式「保存更改 / 放弃修改」操作栏提交 `PATCH /api/settings`，避免文本拼写与中文输入法过程中提前触发外部接收人解析或写锁竞争；切页和关闭时对未保存修改执行确认保护。

settings façade 持有共享 KB 写锁和 Dreaming 状态锁，先预校验 `sources` patch，
再在权限受限的系统临时目录上准备本地偏好（`state/viewer.json`、`state/dreaming/*`，不进 Git）。
校验全部通过后，先原子落盘本地偏好文件，再对有变更的 `sources/*.json` 直接调用
`source_profiles.save_profiles` 执行原生单次 Git 原子提交；任一环节失败时逆序回滚本地偏好文件，
不再构造或回写影子 `.git` 目录。符号链接检查仅针对暂存/发布的路径及其祖先，
不遍历或拒绝 KB 其它位置的链接。
设置服务重复收到相同的 IM 模式与 Finding 持久化选项时保留授权版本和在途批次。实际变更仍由授权 writer 处理。
首次保存 Dreaming 偏好时，前端补入全局设置显示的时区。已有时区时，Dreaming 页的保存请求不携带时区。
Dreaming 页提供后台总开关、运行状态、检查范围与频率（`all_visible` 敏感确认框仅在选中“所有可见会话”时动态展开）、晨报和飞书、高级选项分组。

## Viewer 模块化工作台与中文候选召回边界

Viewer 采用零构建依赖的原生 CSS（共享设计 Token `viewer/tokens.css` + `viewer/viewer.css`）与原生 ES Modules（`viewer/js/{constants,api,structured-doc,inspector,views,modals,app}.js` + `viewer/settings-save.js`），与独立调试页 `viewer/dreaming-debug.html` 共享统一配色与本地主题偏好。
前端已彻底移除客户端正则解析 `INDEX.md` 及全库并发拉取 `.md` 扫描（`scanAll` / 目录 HTML 爬取）：启动时通过 `GET /api/index` 一次性获取基于 `lib/kb_index_db.py`（`byteworker-index-db/v2`）的节点元数据、日期、人物通讯录摘要、预计算 `backlinks`/`supersedes`、原始来源字典与报告目录，并通过 `GET /api/search` 提供 FTS5 + 中文 bigram 全文检索与命中片段预览。
所有工作区视图（默认聚合工作台 `#dashboard`、节点阅读 `#node/<id>`、全库多维目录 `#catalog`、统一报告中心 `#reports`、健康度治理 `#health`、Dreaming 观测 `#dreaming`）统一由浏览器标准 Hash 路由驱动，支持原生前进/后退与刷新保活。
节点阅读区按实体类型渲染专属头部态势档案卡（如决策演进链横幅、人物通讯录名片、项目问题/风险概览），默认隐藏空白模板章节与面向 Agent 的 HTML 写入注释（支持按需切换展开），并为 `[E1]`/`[S1]` 引用提供悬浮证据预览卡与右侧检查器内的归档快照分屏对照。正文字体切换严格限定在正文阅读作用域（`.prose-scope`），不影响界面导航与表单控件。

`doctor` 与 `update-postflight` 将悬空死链清理（`NODE_DANGLING_LINK`）、raw 重复 frontmatter key 去重、漏记 `sources` 回填和残留 `.tmp` 清理纳入确定性 `hygiene/links/index` 自动修复；历史不可补全的只读快照（`RAW_EMPTY_BODY`、`RAW_CURRENT_SCHEMA_MISSING_FIELDS`）降级为 `warning`，`error` 严格保留给无法自主修复的严重问题。
Dreaming 控制面配置/启停/harness 与报告接管逻辑已从 `lib/dreaming_scheduler.py` 拆入 `lib/dreaming_control.py`；旧库历史数据（Aeolus v1 Profile、旧 `dashboard.md`、旧 `report_automation.json` 时区）可通过 `doctor migrate`（`lib/kb_migrate.py`）一次性幂等迁移。

`kb_query` 通过 `lib/kb_index_db.py` 使用 Git 忽略的极简派生 SQLite 索引（`state/index.db`，含 FTS5 与中文 bigram 索引）。
Markdown 与 JSON 真相源保持唯一权威；每次查询打开索引时按 `(mtime_ns, size)` 轻量增量同步，schema 变更或损坏时直接删除重建，不做就地迁移；只读目录优雅降级为内存库。
检索时完整词匹配优先；未命中时依次用标题/标签及正文中文 2-gram 补召回；单节点 `evidence` 查询按 `raw_id` 精确索引读取对应 sidecar，避免全库扫描。
核心写锁（`kb_write_lock`、`state_lock`、`report_owner_lock`）统一通过 `kb_write_txn.acquire_flock` 带超时获取，防止重入或并发竞争造成永久死锁。
