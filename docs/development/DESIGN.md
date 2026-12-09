# byteworker 知识库 — 存储结构与字段设计

知识库目录、持久化格式和字段以本文为准。`SKILL.md` 与 `templates/` 遵循这些约定。
实体图模型源自 2026-05-20 的 CEO 评审（SCOPE EXPANSION）。

---

## 0. 核心模型:实体图

知识库用 8 类节点组织资料。关于同一对象的知识会补到对应节点，相关节点用链接连接。主题按资料需要创建。

### 实体

实体节点随新资料持续更新。

| 类型 | id 前缀 | 节点上累积什么 |
|------|---------|----------------|
| 人员 `person` | `person-` | 角色、负责什么、协作历史、偏好、关键交互 |
| 项目 `project` | `project-` | 状态、范围、里程碑、风险、关联决策。**广义=有生命周期的专项/事项**(大促、事故等持续事项也归这里) |
| 主题领域 `area` | `area-` | 常青参考知识、规范、how-to、踩坑 |
| 组织 `org` | `org-` | 团队/供应商的职责、成员、对接方式、协作历史 |

### 记录和思考

| 类型 | id 前缀 | 内容 |
|------|---------|------|
| 事件 `event` | `event-` | 一次会议/评审/发布的 digest 快照,定型;链接到人/项目/组织 |
| 决策 `decision` | `decision-` | 一个决策及理由/相关方/影响;可被新决策 supersede;链接到项目/事件/人 |
| 读物 / 资料卡 `reading` | `reading-` | 外部 blog/论文/wiki,以及内部路线思考/方法论/调研/技术白皮书的 digest:核心观点 + 方法框架 + 可借鉴点 |
| 思考 `thinking` | `thinking-` | 用户自己的认知、直觉、假设、推演和方案草稿；按稳定主题持续更新，以自然语言承载语义 |

event 链接涉及的 person、project 和 org。decision 链接相关 project、event 和决策人。
project 链接成员、所属 area 和 org。reading 链接它支撑或影响的 project、area、decision 和 event。
thinking 链接它讨论的 person、project、area、org、decision 和 reading。
例如查一个人时，可以从 person 节点找到链接回该人的事件、决策和项目。

---

## 1. 目录职责 — 逻辑与数据严格分离

byteworker 由**两个物理隔离**的部分组成。

### A. skill 仓库(纯 agent 逻辑,可进 git / GitHub)

| 文件/目录 | 存什么 |
|-----------|--------|
| `SKILL.md` | skill 行为定义(digest/search/update/brief/dashboard/context/thinking/dreaming/doctor/help + 自动日报/周报) |
| `docs/development/ARCHITECTURE.md` | 信息处理流程、代码分层、模块边界、依赖方向与演进约束 |
| `docs/development/DESIGN.md` | 本文档:存储 schema |
| `templates/` | 8 类节点骨架模板 |
| `bin/digest-txn.py` + `lib/digest_txn.py` | digest 确定性 hash / 幂等 / 校验 / 写入事务;不含业务语义 |
| `lib/sources/` | 来源适配器注册表、`SourceBundle` 契约及 provider → transaction 兼容边界；provider payload 保持异构 |
| `bin/source.py` + `lib/source_profiles.py` + `lib/snapshot_store.py` | 统一来源 capability、Profile、capture、Bundle 构造及历史完整快照选择/差异；实例参数只在用户 KB |
| `bin/wiki.py` + `lib/wiki_explorer.py` | 按需解析飞书 Wiki 空间、完整扫描目录或选定子树、生成有限主题/页面候选；不读取页面正文、不生成 Bundle |
| `bin/digest-job.py` + `lib/digest_jobs.py` | 已确认 Wiki 页面列表的持久批次、租约、逐页 receipt 状态与崩溃恢复；不参与单页 digest transaction |
| `bin/digest-run.py` + `lib/digest_run_log.py` | 单个 digest 输入的阶段、waiting/stale、active duration、有限计数和模型 usage 日志；不读取或保存业务正文 |
| `bin/digest-flow.py` + `lib/digest_flow.py` | 无语义 digest 阶段的可恢复编排；不做依赖、事实或冲突判断 |
| `bin/kb-query.py` + `lib/kb_query.py` | 无持久索引的确定性候选召回、一跳图扩展与 evidence 解析 |
| `bin/kb-mutate.py` + `lib/kb_mutation.py` + `lib/kb_write_txn.py` | 非 digest 候选的版本化事务、所有 durable writer 的共享锁与回滚原语 |
| `bin/context.py` + `lib/context_view.py` | 按 intent 读取固定章节的有限 context 投影 |
| `bin/semantic.py` + `lib/semantic_policy.py` | 校验 IM 分数/阈值/reason/evidence，不保存模型输出 |
| `bin/provenance-backfill.py` + `lib/provenance*.py` | 出处 sidecar、节点证据物化及历史 raw 保守回填 |
| `bin/doctor.py` + `lib/doctor.py` + `lib/doctor_sources.py` | 按当前 DESIGN/模板/代码契约只读扫描知识库兼容性；来源契约审计独立覆盖 Profile、routine 迁移、raw/Profile 绑定、持久化 payload/record index；主 doctor 覆盖报告引用、Dreaming state v2 schema，并编排 INDEX/links 的确定性修复 |
| `bin/byteworker` + `bin/byteworker-launcher.py` + `lib/runtime_deps.py` | 无需 Agent 猜路径的稳定启动入口；解析 Python >=3.10、Node、lark-cli、meegle 并向子进程注入同一 runtime |
| `bin/session-preflight.py` + `lib/session_preflight.py` | shell 更新完成后，每个新 session 一次合并 KB、依赖与自动报告设置检查；健康路径静默 |
| `bin/byteworker-cli.py` + `lib/command_registry.py` + `lib/machine_protocol.py` | 以单一命令 registry 驱动分发、发现、runtime/副作用元数据，并为确定性 CLI 提供 `byteworker-cli/v1` 单行 JSON envelope；不改变底层参数、业务语义或退出码 |
| `bin/update-check.sh` + `bin/update-state.py` + `lib/update_state.py` | fast-forward 自动更新、并发锁、成功/失败退避状态和独立 postflight 重试 |
| `bin/update-postflight.py` + `lib/update_postflight.py` | 代码实际更新后运行 doctor auto_fix、复扫并创建知识库本地回滚提交 |
| `bin/report-automation.py` + `lib/report_automation.py` | 自动报告首次设置状态、prompt 版本、跨日报/周报执行租约与真实运行回执；不创建宿主任务 |
| `bin/viewer-server.py` + `lib/settings.py` | 本地 viewer SQLite 索引/全文检索 API、结构化看板读取与受控手动项更新 API、设置 API、健康扫描与只读 Dreaming 日志调试 API；汇总现有 truth source，不把业务数据复制进 skill 仓库 |
| `docs/development/plans/backlog.md` / `AGENTS.md` | 延后项 / 仓库须知 |
| `.kbconfig` | 知识库数据目录的绝对路径(**已 gitignore,不提交**) |

launcher 只解决本机 runtime 发现与一致执行，不下载依赖、不切换登录身份，也不构成远程工具
注册表。`byteworker-session-preflight/v1` 与 `byteworker-runtime-check/v1` 都是瞬时只读回执，
不新增知识库持久化 schema；可调用工具由 `lib/command_registry.py` 的声明式白名单唯一列出。协议细则见
`references/machine-protocol.md`。

### B. 知识库数据目录(业务数据,用户指定,**绝不进 skill 仓库的 git**)

| 目录/文件 | 存什么 | 谁写 | 可变性 |
|-----------|--------|------|--------|
| `sources/` | 每个可重放来源一份独立 operational profile；保存 selector、capture policy 与 routine，不含凭据和抓取结果 | `source register` / `source profile-save` 事务写入 | 显式重配时更新 |
| `raw_data/` | 摄取的**逐字原文** + 溯源元数据,一次摄取一文件 | skill 写入;正文永不改写,运维 frontmatter 可更新 | 正文只增不改 |
| `provenance/` | 每个 raw 的原始定位 sidecar:文档 block / 评论 / 消息 / 妙记片段等 | digest 事务写入;受控回填可补充 | 只随对应 raw 增补/升级 |
| `knowledge/{people,projects,areas,orgs,events,decisions,readings,thinkings}/` | 8 类节点笔记,按类型分子目录 | skill 写入/更新 | 实体和 thinking 可更新；来源记录定型 |
| `journal/` | 摄取/更新/扫描事件的**时间线日志** | skill 追加 | 只追加 |
| `reports/daily/`, `reports/weekly/`, `reports/morning/` | 日报 / 周报 / Dreaming 晨报归档快照 | legacy report automation 或 Dreaming report action 写入,用户可手改 | 可覆盖同周期 |
| `reports/im/`（仅历史 KB 可存在） | 已移除 Inbox writer 留下的历史 IM 摘要 | 当前 skill 只读,用户可手改 | 禁止新建或改写 |
| `INDEX.md` | 主索引:8 类节点登记表 + 定期摄取清单 + 群聊高水位 | skill 维护,可全量重建 | 高频更新 |
| `settings.md` | 用户维护的长期关注与看板提醒 | 仅显式维护时写入 | 随知识库 Git 回滚 |
| `context.md` | 格式化全局工作上下文 —— 身份 / 职责 / 重点 / 约束 / 提醒偏好 / 背景 | 用户通过 agent 维护 | 手维护 |
| `todo.md`（仅历史 KB 可存在） | 已退役的个人待办记录 | 仅保留已有文件 | 不初始化、迁移或删除 |
| `.last-routine-digest` | 退役的历史标记，保留已有文件 | 无 writer | 不再读取或更新 |
| `state/wiki/` | 可重新扫描得到的 Wiki baseline / 子树目录状态；完整 JSON 不进入 Agent context | `wiki scan` 按需原子写入 | 无 TTL；仅显式扫描替换 |
| `state/viewer.json` | 本地 viewer 偏好，例如是否要求本次访问口令 | 设置页通过 `lib/settings.py` 写入 | 显式重配时更新 |
| `state/digest_jobs/` | 用户已确认页面的批量 digest 运行 checkpoint、租约与逐页 receipt 定位 | `digest-job` 按需原子写入 | 跨 session 更新；可由 raw 部分 reconcile |
| `state/digest/run-logs/` | 每个 digest 输入的私密结构化阶段/usage 时间线；只含白名单枚举、计数、耗时和 call id 哈希 | `digest-run` 及带 `--run-id` 的 `digest-txn` | 30 天保留、5 MiB 轮转；不进入 KB Git |
| `state/digest/flows/` | 每个标准 digest 的私有 phase、source ref hash 和 artifact 路径 checkpoint | `digest-flow` | 跨 session 恢复；终态保留；不进入 KB Git |
| `state/report_automation.json` | 自动报告的一次性设置选择、宿主线索、prompt 版本、跨任务租约和最近真实运行回执 | `report-automation` 按需原子写入 | 本机运行状态；宿主任务系统仍是真相源 |
| `state/capability_discovery.json` | 能力使用次数、提示展示/拒绝/延后和全局开关；不含用户正文或来源身份 | `discover` 按成功任务或用户反馈原子写入 | 本机交互状态；可删除重建 |
| `state/dreaming/` | Dreaming 权限、运行计划、日志配置、定期来源覆盖 checkpoint、报告 outbox 和私密中间状态 | `dreaming` / `settings` façade 委派写入 | 本机后台状态；不进入 KB Git |

数据目录路径由用户首次使用时指定(默认目录名 `byteworker_kb`,路径可配置),
记于 skill 仓库的 `.kbconfig`(已 gitignore)。数据目录是**它自己的独立本地 git 仓库**
(作误删/错改的回滚网,**永不配 remote**),与 skill 仓库的 git 互不相干。
数据目录含**公司机密内容**,绝不外传、绝不纳入 skill 仓库的 git。
`state/` 是本地运行状态：首次使用 Wiki 功能时才创建，并加入知识库 Git 的本地
`.git/info/exclude`；首次检查自动报告设置时也可创建。普通知识检索不扫描该目录。

配置目前分布在不同 truth source：`.kbconfig` 只定位知识库；`context.md` 保存用户可读的长期偏好；
`sources/*.json` 保存各来源的可重放 profile 和 routine；`state/report_automation.json` 保存旧自动报告
本机状态；`state/dreaming/state.json` 保存 Dreaming 的权限、频率、日志与摘要投递配置；viewer 的
主题/密度/阅读宽度仅保存在浏览器 `localStorage`。`byteworker-settings/v1` 是这些配置的聚合视图，
不是新的持久化文件。设置页写入时必须调用既有 writer：Dreaming 走 `dreaming_scheduler` /
`dreaming_grants`，来源 routine 走 `source_profiles.save_profile`；旧自动报告在 viewer 中只读展示，
不得由网页创建或伪造宿主定时任务。

### C. 真相源 vs 派生 —— 数据不变量

知识库区分必须保留的原始状态和可以重建的派生内容。

**必须保留的原始状态**

- `sources/` —— 可重放数据源下一次如何抓取的唯一 operational truth。一个风神
  dashboard sheet 是一个独立来源，和一份飞书文档处于同等粒度；不同 sheet、report 选择、
  filter 口径和 cadence 不得共享隐式全局参数。
- `raw_data/` 逐字保存原文。skill 可以更新 frontmatter 中的 `digest_status`、`digest_targets`、
  `routine` 等运维元数据，禁止改写原文正文。
- `provenance/` 保存与 raw 内容 hash 绑定的出处。单凭 raw 正文可能无法恢复精确的 block、comment
  或 message locator，所以要与 raw 一起保护。修订时必须保留 `derived_from.content_hash`。
- `knowledge/` 节点可以更新。节点出错时可以用对应的 `raw_data` 重新摄取，模型生成的结果可能不同。
- `reports/` —— 日报 / 周报 / 晨报是用户可手改的归档快照;同周期可重新生成,但需保留手动备注。
  历史 `reports/im/` 同样是真相源，但 I7 后只读兼容，不得由 skill 新建、改写或删除。
- `settings.md` 的长期关注和看板提醒 —— 用户状态,只此一处保存。
- 活动中的 `state/digest_jobs/` —— 保存用户已确认的多页处理范围与未完成状态。它是本机
  session 恢复 checkpoint，不进入实体图或 Git；已成功页面仍以 committed raw/transaction
  receipt 为最终事实，任务可据此 reconcile。

### D. `sources/` — 可重放来源配置

`sources/<source_type>-<sha256(source_uid)>.json` 是用户 KB 的 operational truth，不得写进
skill 仓库。profile 有两个兼容 schema：

- `byteworker-source-profile/v2` 是通用结构：顶层固定为
  `source_type/source_uid/source_url/title/selector/capture_policy/routine`。当前支持
  `meego`、`feishu_base`、`feishu_chat`、`feishu_doc` 与 `feishu_wiki`；selector 必须与
  `source_uid` 相互校验，capture policy 只保存可重放的字段投影、上限、窗口/高水位策略、
  评论/白板策略和周期，不保存抓取结果。
- `byteworker-source-profile/v1` 仅作为现有 `aeolus` profile 的兼容 schema，保留其
  `coordinates/capture/routine` 结构；不得把 v1 当成新增来源的通用模板。

所有 profile 共同遵守：

- profile 不得含 JWT、token、cookie、密码等凭据，也不得含任何抓取结果；source URL 同时拒绝
  userinfo，以及 query/fragment 中大小写、编码和分隔符变体的认证字段；
- `profile_revision` 是规范化 profile JSON 的 canonical SHA-256；
- Meego/Base/群聊/飞书文档 profile 可由 `source profile-save --kb ... --file ...`
  校验并写入；风神仍由
  `source register` 在实时 inspect 后写入；Wiki 子树由 `wiki profile-create` 在
  `node-get` 解析真实坐标后写入；
- `source capture --kb ... --source-uid ...` 必须原样加载 profile，不接受同次 CLI 覆盖；
  变更口径必须显式保存新 profile revision 并创建 KB 本地 Git 回滚点。
- Wiki 没有 `source capture` / Bundle；其 Profile 由
  `wiki scan --kb ... --source-uid ...` 原样重放，结果只更新目录状态。
- 群聊显式 `start/end` Profile 只用于一次性窗口；`routine.enabled=true` 时必须使用
  `since_last=true`，高水位由已提交 raw 推导，可配置非负 overlap 防边界漏读。

其中 `source_type=aeolus` 的既有不变量：

- 一份 profile 精确对应一个 `region + app_id + dashboard_id + sheet_id`，稳定 ID 为
  `aeolus:<region>:<app_id>:<dashboard_id>:<sheet_id>`；
- `capture.report_selector` 显式记录动态选择全部报表或固定 report ID 子集；
- `capture.filters` 显式记录 `dashboard / explicit / merge` 和 canonical `where[]`；
- `capture.max_items_per_report`、`routine.enabled/cadence` 都属于该来源自身配置；
- profile 只能由 `source register` 在实时 inspect 校验后写入。之后
  `source capture --kb ... --source-uid ...` 原样加载，不接受 CLI 覆盖；变更口径必须重新
  register 并产生新的 `profile_revision` 和 KB 本地 Git 回滚点。

`raw_data/` 记录“这一次实际读了什么”：实际 report ID、effective filters、完整 snapshot 和
profile path/revision。它是历史证据，不反向充当下一次调度配置。旧 KB 尚无 profile 时，
非结构化来源仍可暂由最近 raw 的 `routine` 兼容运行；风神 routine 必须先迁移为 profile。
doctor 对 `sources/*.json` 逐文件复用当前 Profile validator，并按唯一 `source_uid` 检查
定期来源覆盖；它只报告迁移需要，不从 raw 自动生成 selector/capture policy，也不修改历史 raw。
历史 raw 中记录的 Profile revision 可以与当前 revision 不同，但 path/revision 必须成对存在，
且 source identity 必须与所引用的当前 Profile 一致。
- `context.md` —— 使用者主动维护的全局工作上下文;手维护、不可派生,只此一处保存。

**纯派生(derived —— 可随时丢弃,必须 100% 可重建,不必单独备份):**
- `INDEX.md` —— 可从全部节点的 frontmatter + body 首行 TL;DR、加 `raw_data/` frontmatter **确定性**全量重建(见 §6)。
- 工作看板 —— 关注项当前状态、手动看板提醒和今日进展，每次查看时生成。

**推论(SKILL.md「重建与恢复」据此实现):**
- 派生物永远服从真相源 —— 两者不一致时,**以真相源为准、重建派生物**,绝不反向改真相源。
- 「重建 `INDEX.md`」是一等操作,不是兜底:任何时候怀疑 INDEX 不对 → 直接全量重建。
- 灾难恢复:数据目录有独立本地 git。误删/错改 → `git restore` / `git checkout` 回滚;
  仅 `INDEX.md` 损坏/丢失 → 重建即可,无需动 git。

### E. Wiki 探索状态与 digest job

`state/wiki/<space_id>/baseline.json` 与
`state/wiki/<space_id>/subtrees/<sha256(root_node_token)>.json` 使用
`byteworker-wiki-tree-state/v1`：

- 保存 `space/scope/captured_at/coverage/tree_hash/nodes`；
- `coverage.complete=true` 才可替换旧状态；达到 `max_nodes`、被 `max_depth` 截断或任一 API
  请求失败均不覆盖；
- baseline 必须从 `space_id` 根节点列表开始，不能相信首页节点的 `has_child`；
- `added/changed/left_subtree` 是状态间可重算差异，`left_subtree` 不等于删除；
- 状态无 `expires_at`，routine 只能重扫用户保存为 Profile 的具体子树。

`state/digest_jobs/WJ-YYYYMMDD-NNN.json` 使用 `byteworker-digest-job/v1`。一个任务保存：

- 来源空间、根节点、确认时的 `tree_hash/selection_hash`；
- 页面稳定 `document_id/node_token/url/title`，不保存正文或凭据；
- 页面状态、attempt、有限时租约、`raw_id/commit/error`；
- 批大小与输入 token 粗估范围。

页面状态为 `pending/in_progress/noop/committed/blocked_dependency/blocked_conflict/
retryable_error/permanent_error/skipped`。只有 `digest-txn execute` 的 committed receipt 才能标记
`committed`；相同版本 preflight 命中才标记 `noop`。租约过期可重新领取；事务提交后、任务标记
前崩溃时，`reconcile` 只读 `raw_data` 中相同 `source_uid` 且
`digest_status=digested` 的记录恢复任务状态。

Wiki 树和 job 都不是新的正文 provider：树探索不生成 SourceBundle，被选择的页面继续逐个使用
`feishu_doc`。因此不得给 `lib/digest_txn.py` 或 `lib/kb_query.py` 增加 Wiki 私有格式。

### E.1 Digest 运行耗时日志

`state/digest/run-logs/<UTC-date>[-NNNN].jsonl` 使用
`byteworker-digest-run-event/v1`。一个用户输入只创建一个 `DG-<UTC>-<random>` run id；事件按
`started → stage_started/stage_completed|stage_failed → completed|failed|cancelled` 追加，宿主还可
追加 `waiting_user/resumed/heartbeat/usage_recorded`。阶段固定为
classify、capture、bundle、preflight、analysis_prepare、dependency_review、semantic_analysis、conflict_review、
candidate_generation、transaction_validate、transaction 和 finalize；终态为 committed/noop/failed/
cancelled。等待只接受固定 reason code，waiting 区间不计 active duration；非终态 run 超过 6 小时
无 lifecycle heartbeat 显示 stale，active duration 截止最后 lifecycle event，usage 补报不能续活。
完成事件根据同阶段最近未关闭的 start 自动计算 `duration_ms`，run summary 从 lifecycle
事件派生活跃耗时和最慢阶段，不另存可漂移索引。usage 固定记录 stage、worker role、
`measured|estimated` 与 input/cached/output/reasoning 非负计数；call id 仅保存 SHA-256 并在同一 run
幂等。终态后可以补报 usage，但不能改变 lifecycle 终态或 duration；reasoning 是 output 的细分。
新运行的 started 事件在可读取 skill Git HEAD 时记录 `skill_revision`，旧事件缺失此字段仍可读。
标准 flow 的 transaction 完成事件以固定原因码区分 committed 与 noop，旧完成事件仍可读。

目录权限 `0700`，日志与独立锁 `0600`，单文件 5 MiB 轮转，append 时清理 30 天前日志。只允许
source type、source ref SHA-256、固定 action/stage/status/detail code/worker role/usage source、时间
和非负计数；并发阶段可加
`worker_count/shard_count`，但仍只由 coordinator 写一对外层事件。禁止业务正文、
标题、人员/群名、URL、凭据、完整 argv、stdout/stderr 或自由文本错误。该状态不是知识证据，不参与
raw/provenance/节点/INDEX/journal/Git transaction，也不能覆盖 transaction receipt 的成功语义。

Digest 反馈不新增 KB 文件。邮件使用宿主环境的 `BYTEWORKER_FEEDBACK_EMAIL` 覆盖默认收件地址。
按需导出的 `byteworker-digest-feedback/v1` ZIP 是私有系统临时文件，包含 `summary.json` 与
`timeline.jsonl`。两者从所选 run 重新投影，仅含运行编号、版本、环境类型、阶段、状态、时间、耗时、
固定原因码和缺口，排除来源类型、标识及哈希、业务计数、用量、知识库或对话内容。

普通操作与宿主唤醒的技术记录位于 `${XDG_STATE_HOME:-~/.local/state}/byteworker/diagnostics/`，
独立于知识库。每个 `BW-<uuid>` 或 `DT-<uuid>` 使用 `0600` JSON，由独立锁串行原子替换，
最多保留 4096 条、30 天，每条最多 200 个事件。知识库目录的 scope 哈希仅用于本机隔离。
技术事件只允许时间、阶段、状态、固定错误码、耗时、固定任务名和运行编号。scope 不导出。
导出 `byteworker-support-feedback/v1` 沿用两份 ZIP 条目，亦可接受 Dreaming `DR-<uuid>`。
Dreaming heartbeat 可选 `digest_run_id` 显式关联子运行，outbox 可选 `last_error_code`、
`last_attempt_at` 区分待投递与已失败待重试，可选 `last_provider_error_code` 仅保存数值错误码。
99992361 或 `DREAMING_DELIVERY_RECIPIENT_APP_MISMATCH` 表示 pending 条目须修正收件人，
恢复检查分离该条目；改变收件人后清除两类错误码，同一 ID 修正不解除阻断。
旧自动报告租约/回执可选 `trace_id`。
所有字段均向后兼容，诊断读取旧状态不做持久化迁移。

`state/digest/flows/<run_id>/state.json` 使用 `byteworker-digest-flow/v1`，只保存 source type、source
ref hash、固定 phase、capture 次数和私有 artifact 路径。phase 为 classified/captured、可恢复的
capture_failed/prepare_failed/commit_failed、checked/prepared，失败暂停 failed 和终态 committed/noop/cancelled。
failed 保存 resume_phase；flow fail 关闭未结束阶段，flow resume 恢复阶段及日志，复用原产物。
旧调用只将日志关闭为 failed 时，flow status 同样给出 resume；成功和取消不可恢复。request、Bundle、packet、
shard、result 和 DigestPlan 与 state 同目录且权限为 `0600`；目录为 `0700`。flow 不保存业务标题、
正文、URL、凭据或语义候选，不替代 SourceBundle、DigestPlan 或 transaction receipt。

### E.2 Digest 临时分析协议

`byteworker-digest-analysis-packet/v1` 是系统临时目录或 KB 内的私有工作产物，不建立持久目录，
不得进入 skill 仓库、raw/provenance、运行日志或 Git transaction。`digest_analysis.py` 一次读取
SourceBundle 指向的 components，保存 bundle/component hash、来源类型与 uid、正文 outline、去重的
显式依赖候选、按 component + JSON pointer 定位的语义文本、参与者 ID 和既有 anchor 索引；不保存
provider 坐标/样式噪声，也不判断依赖重要性、事实含义或冲突 disposition。文件原子写入且权限
`0600`；相同 input hash 和输出路径可直接复用。
Meego 经 Digest flow 准备时，input hash 同时绑定相邻完整快照的 diff。可选 `meego_changes` 只记录
ChangeSet 分类计数。分析包的记录、依赖、参与者和记录 anchor 限于 baseline / added / changed，
记录路径仍指向完整快照的原位置。角色和角色成员数组顺序只在 diff 比较时忽略。
定期文档正文按日期 H1 切出目标段落，保留其原始文本，Bundle 用 `digest_period` 标记周期。
自动选择最新周期时，找不到可用标题的完整非空正文作为本轮快照，沿用 `digest_period: rolling`
的兼容标识和内容哈希判重。该标识只用于快照身份，会议日期须有原文证据。
白板以节点数组参与新快照哈希。旧白板仅在组件名匹配、归档字节通过哈希校验、节点 ID 唯一
且各节点字段相等时按等值处理。兼容 noop 回执引用实际命中的归档键。
正文兼容比对在完整评论快照一致时可忽略 `comment-refs` 和图表预览链接的临时授权码。
同一正文 revision 的人员引用若只更换 Open ID 命名空间，按首次出现顺序的一对一关系核验。
Digest flow checkpoint 保存私有 `prepared_bundle_hash` 和 `prepared_digest_key`，提交只接受
准备阶段的 Bundle 路径、结构和组件内容。Wiki 领取回执的 `lease_token` 每次领取重发，仅由
当前持有者提交页面结果。历史领取缺少 token 时，按原到期时间重新领取。
定期飞书文档分析触发外链范围限制时，packet 和 flow 回执带可选 `dependency_scope`，
其中 `mode=source_only`、`reason_code=DIGEST_DEPENDENCY_SCOPE_LIMITED` 和 `skipped_count`
描述本轮范围。此时依赖候选为空，flow 只生成语义计划。语义分片保留范围说明，阶段日志
记录固定原因码和跳过数量。

`byteworker-conflict-query/v1` 由 Agent 在语义分析后写入系统临时目录，包含可选 `source_uid` 和最多
32 条稳定 id + 短 query，不复制全文。`kb_query.py conflict-search` 一次扫描 KB 节点，先经
`source_uid → raw_id → sources/primary_source` 定位同源节点，再返回
`byteworker-conflict-candidates/v1` 的有限候选、TL;DR 和最多两段短 snippet。该结果是召回证据，
不是 `no_conflict/revision/supersede` 裁决，也不得自动触发写入。

### E.3 Digest 有界并发协议

`byteworker-digest-capture-plan/v1` 只存在于系统临时目录或 KB 私密 state，包含 `max_workers<=4` 和
最多 16 个唯一只读 job。每个 job 只能选择 allowlist 中的 `lark` 或 `comments` runner、字符串 argv、
显式输出路径、`max_attempts<=3` 和有限 timeout。`digest_capture.py` 在 provider adapter 边界构造
真实命令，将 stdout 原子写成 `0600` artifact；receipt 只保存 job id/status/attempt/duration/bytes，
任一失败则整体 coverage failed。顺序 page token/offset 不因该协议变成可并发。

`byteworker-digest-parallel-plan/v1` 保存 stage、输入 hash、inline/parallel 决定、稳定 reason code、
私密 shard 路径及 item/weight 计数。可选并行按阶段项数和 token 阈值选择；
不再产生预测墙钟或输出 token 的字段。旧计划仍可读取，结果身份与覆盖校验不变。
配置了宿主容量的计划增加 `host_capacity`（宿主配置名和按 workflow 保存的 `input_tokens`）与
`inline_route`（预算核算用的来源类型及 features）。这些字段可选，旧计划继续按 manifest 和已有的
手动上限核算。宿主容量文件位于 KB 和仓库之外；计划快照不含路径、凭据或业务内容。
超限时 `budget_required=true`，可生成超过 4 个分片，同时最多执行 4 个。回执包含分片累计
输入估算。语义条目切分保留原 path 与 `text_range`，延后使用的 anchor 索引留在原私有包。

final reducer 加载 `digest-final-reducer.md` 与 semantic/provenance/conflict/write/transaction
必要规则，消费已验证完整 coverage 的 reduce packet。整包超限时回执返回 `reduction_batches`。
`byteworker-digest-parallel-shard/v1` 只含本 shard 的候选或语义文本，以及必要的 identity/outline/
anchor/source-match 投影。

worker 写 `byteworker-digest-parallel-result/v1`，必须匹配 stage/input hash/shard id。dependency 和
conflict 要逐项完整覆盖；semantic record 必须带稳定 id/type/dedupe key、属于本 shard 的
component/path source refs 和 payload。merge 缺任何 shard 都 fail closed，只把已验证结果写入
`byteworker-digest-reduce-packet/v1`；重复 semantic dedupe key 仅作为 reducer 待处理集合，不由工具
宣称语义相同。所有 plan/shard/result/reduce 文件均为 `0600` 私密临时产物，不进入 raw、节点、日志
或 Git transaction。单一 coordinator/reducer 独占用户交互与最终 `digest-txn execute`。

### F. 自动报告设置状态与执行租约

`state/report_automation.json` 使用 `byteworker-report-automation/v1`，由
`lib/report_automation.py` 原子维护，用于保存 Byteworker 的设置流程与真实运行结果。
任务是否存在、是否启用及下次执行时间以宿主任务列表为准。

- `onboarding_version` 与 `decision` 共同保证首次安装和既有安装升级后只询问一次。
  `decision` 为 `unasked/prompted/configured/declined/deferred`；展示问题前先写 `prompted`，
  拒绝或稍后再覆盖为对应选择，避免每轮打扰。
- `owner_harness/environment/timezone` 记录已核验的运行宿主。`environment` 只能为 `local`；
  本地知识库不得交给 Web、云端沙箱或隔离 worktree 运行。
- `prompt_version` 表示任务 prompt 所遵循的当前执行契约。只有宿主任务已真实创建、立即试跑
  成功且报告、journal、本地 Git 回滚点均完成，才可把 `decision` 记为 `configured`。
- `daily/weekly` 分别记录用户确认的 schedule、宿主可提供时的 opaque task id、
  `last_attempt/last_run/last_success`。task id 可以为空，不得为没有公开管理 API 的宿主伪造。
- `recovery` 记录周期性缺口检查任务的 enabled、schedule 和 opaque task id；它不持有报告
  内容，也不自行唤醒，只描述已核验的宿主补偿任务。
- `active_lease` 是日报、周报和人工补跑共享的单租约，保存随机 token、kind、period、owner、
  获取时间和过期时间。未过期租约阻止同一知识库并发生成两份报告；过期后允许恢复。
- 领取 lease 时立即写 `last_attempt.status=running`；完整结束后 `last_run.status` 为
  `success/failed`，并覆盖 `last_attempt`。失败也必须清租约并保留 error code，但不得覆盖
  `last_success`；成功回执不是 digest 或报告事务本身，只记录上层流程已经检查过其真实产物。
- 补偿检查以 `kind + period` 对比 `last_success`，返回
  `due/complete/busy/disabled + should_run`。旧状态没有 `last_success` 时，最近成功
  `last_run` 作为兼容值；不得仅凭报告文件存在推断成功。
- 自动日报和自动周报每次都必须先完整执行所有已登记且启用来源的 routine digest，再生成报告；
  每次运行均检查全部已登记且启用来源。
- routine 完成后必须按报告时区完整枚举目标 period 的主日历，只选择
  `self_rsvp_status=accept` 的日程实例。Calendar 枚举是报告固定发现通道，不写 Profile / raw；
  其直接会议纪要 / 共享文档按 `feishu_doc`、妙记 transcript 按 `feishu_minutes` 进入标准
  SourceBundle 和 digest transaction。Calendar 授权、分页或范围不完整时报告失败；单场会议
  没有产物或单个产物不可访问时记录覆盖缺口，不发起 OAuth / 权限申请、不切身份、不递归依赖。
- 只有 committed 的会议 raw / event / provenance 能作为报告事实输入；`noop` 复用既有证据，
  临时 Calendar / VC / Note / Minutes 响应不直接写入报告。报告回执另记录 accepted 日程、发现
  产物、committed / noop 与不可用原因计数，但不保存会议正文。
- owner 迁移时，`release-owner` 保存 daily/weekly/recovery 的 enabled/schedule/native_task_id
  snapshot，确认无有效租约后禁用 legacy owner；`restore-owner` 只有在 Dreaming report jobs 已
  关闭时才能按 snapshot 恢复。历史 last_success 保留并导入 Dreaming，避免重复 period。

状态目录继续遵守 §1.B 的本地排除规则：写入前把 `/state/` 加到知识库
`.git/info/exclude`，不得提交、push 或进入报告事实来源。

### F.1 能力发现状态

`state/capability_discovery.json` 使用 `byteworker-capability-discovery/v1`，由
`lib/capability_discovery.py` 在独立文件锁内原子维护。它是可删除重建的本地交互状态，不是知识、
来源、报告或用户偏好的真相源。

- 只保存 `tips_enabled`、成功使用计数、能力 ID、展示/使用次数、最后时间、拒绝和延后状态；禁止
  保存用户正文、prompt、来源 URL、凭据或外部响应。
- `references/capabilities.json` 使用 `byteworker-capability-catalog/v1`，是用户能力名称、目标、例句、
  设置边界与推荐规则的事实源；底层命令事实仍只属于 `lib/command_registry.py`。
- 推荐资格只读取 `knowledge/`、`reports/`、`sources/` 的文件数量和自动报告 enabled 状态，不读取
  文件正文，不访问网络，不探测授权，也不改变任何业务状态。
- 通用建议至少间隔 7 天或 5 次成功使用，同一能力最多展示两次；首次 digest 后的 search 建议只
  展示一次且可绕过全局间隔。`dismissed` 单项不再展示，`snoozed_until` 到期后才恢复，全局开关优先。
- 只有 `preflight --interactive` 才 peek 到期建议且不记录展示；无参数或 `--unattended` 禁止建议。
  主 Agent 在交互业务请求成功后统一调用 `complete --interactive`，重新选择一条并替代启动候选，
  原子记成功和展示，不另记 shown。update/context 作为额外成功事件 ID，仍兼容 v1 schema。
  无人值守流程不调用 complete/recommend；两者 CLI 默认及 --unattended 均不读写发现状态。
- `diagnose` 返回 `byteworker-capability-diagnostic/v1` 当前快照，含 state_exists、成功次数、最后
  提示时间、全局 gates、有界 observations 和逐规则 reasons；无锁只读原子状态，不模拟成功。
  诊断不新增持久字段，损坏状态仍返回 CAPABILITY_DISCOVERY_STATE_INVALID。
- 能力发现错误不阻塞其它 workflow。Dreaming 固定为 `explicit_only`，不得进入通用推荐候选。

状态文件和锁为 `0600`，父目录为 `0700`，继续遵守 §1.B 的 `/state/` Git 排除规则。

### F.2 Dreaming 设置与 Job 状态

`state/dreaming/state.json` 使用 `byteworker-dreaming/v2`。`lib/dreaming_state.py` 负责安全
路径、权限、共享 state lock、原子 JSON 和 schema migration；`lib/dreaming_scheduler.py` 只
负责当前启停、due job、租约和回执语义。Dreaming 是可选后台控制面，不是业务知识真相源，也不
替代宿主本地任务列表。

- 状态文件缺失等同 `enabled=false`；只读 `status` 不创建状态文件。
- `state/dreaming/` 固定为 `0700`，状态、锁和 migration backup 固定为 `0600`；路径必须位于
  KB 的 `state/dreaming/` 内，拒绝绝对路径和 `..` 逃逸。
- 读取 v1 时先把原 JSON 原子写入 `state/dreaming/migrations/state-v1-<UTC>.json`，再原子替换为
  v2。未知 schema、v1 缺字段或替换失败均 fail closed；替换失败不得覆盖原 v1。
- `enable` 必须记录 `capability_tour_version/capability_tour_acknowledged_at`、
  `schedule_acknowledged_at` 和
  `runtime_notice_acknowledged_at`：前者证明已完整介绍 Dreaming 与 digest 的差异、能力、授权、
  生命周期和退出边界，后者证明用户已看到额外网络/模型/存储开销及机器需保持开机、唤醒、联网
  的提示。三项确认缺一不可；安装、升级和普通 preflight 不得自动启用或代填。
- `environment` 只能为 `local`；`owner_harness/timezone/enabled_at/disabled_at` 记录已确认设置。
  `harness.status` 为 `pending|installed|error`，并保存真实 `task_id/registered_at/last_tick_at`；
  `enabled=true` 只表示控制面允许运行，只有 harness installed 时派生 `operational=true`。
- `harness_preferences` 保存本地任务期望配置：`wake_interval_minutes` 默认 120、最小 5；`model`
  是短模型名提示，可为空。viewer 可修改期望值，但不能伪造宿主 Schedule 已同步。
- `jobs` 固定包含 `process/morning/daily/weekly/maintenance/recovery`，分别维护 enabled、schedule、
  `configured_enabled`、`lease_epoch`、`last_attempt/last_run/last_success`、
  `next_attempt_at/consecutive_failures/deadline_at/blocked_by/ready_since/waiting_for_user`。
  scheduler 按 deadline、ready age 和稳定 job name 公平选择；瞬时错误 5 分钟起指数退避至
  4 小时，授权类错误等待显式 `retry-job`，不能压住其它 job。
- process schedule 支持 `interval.minutes`、`daily_time.time` 和
  `every_n_days.{days,time,anchor_date}`。`status` 为启用 job 派生 `next_due_at/due`；修改 schedule
  清除旧 ready/deadline，但保留 last success。用户可把频率配置为每小时、每天夜间或每 N 天，
  不允许启用流程静默决定 quota 消耗。
- 总开关 disable 只把运行态 `enabled` 置 false，不清除 `configured_enabled`；再次 enable 按用户
  原偏好恢复。process/morning/maintenance/recovery 可独立配置，避免附带启用用户不需要的 job。
- `grants` 初始化 `revision=0`、`im.mode=off`、`persist_finding=false`。IM 模式或
  `persist_finding` 改变时递增 revision，重复保存同值保留原版本。启用 `all_visible` 必须确认会读取
  P2P/免打扰。降级会清理被撤销范围内未晋升 spool/batch。
- `grants.actions` 分别保存 `persist_report/archive/instant_alert`，默认全部关闭。
  `grant set-actions` 是整组替换；任何 grant revision 变化会取消未 claim action，并把 claimed
  action 转入 reconcile。
- `report_delivery.host.enabled` 默认开启，表示 runner 在宿主任务结果中返回摘要和 HTML 本地路径；
  `report_delivery.lark_bot` 保存 `enabled`、实际投递使用的 `recipient_id` 和用户侧展示用的
  `recipient_key`，默认关闭。配置入口接受字母用户名或 `ou_`，字母用户名必须经 user 身份通讯录
  唯一解析；持久化和 outbox 仍只使用 `ou_` 开头的 open_id。旧 v2 state 缺 `recipient_key` 时
  从 `recipient_id` 补值，不因升级自动发送。
- `runs/cursors/gaps/receipt_index` 由 IM Batch Commit Protocol 维护。queryless discovery 只能标
  `best_effort`；预算截断保存时间切片 gap，不持久化 provider page token。
- `source_checkpoints` 按 `sha256(source_type + NUL + source_uid)` 索引，保存当前来源配置 revision、
  process 覆盖到的 UTC `through`、run id 和已核验下游结果摘要。它只证明对应普通 digest/
  Wiki scan 已完成，不是业务事实证据。
- 初次启用只开启 `process/morning/maintenance/recovery`；`daily/weekly` 默认关闭，避免与现有
  `report_automation` 重复运行。
- `maintenance` 默认工作日 03:30，通过公开 doctor facade 扫描并执行允许的 INDEX/links 修复。
  `state/dreaming/state.json` 可选 `maintenance_issues` 记录当前待办，每项仅含稳定摘要 id、问题码、
  KB 相对路径和严重程度。完整扫描成功后替换列表，失败保留上次结果。旧整任务等待状态在读取时
  解除，待办按问题跟踪。
- 旧 v2 state 缺少 `maintenance` 或 capability tour 字段时，只在内存补成 disabled/未确认；
  `status` 不写回，也不因代码升级自动开启维护。下一次用户显式 enable 才记录新导览并开启该 job。
- `manage_reports=true` 前必须确认旧 scheduler owner 已释放；如果
  `state/report_automation.json` 仍声明日报或周报 enabled，迁移必须 fail closed，且不得修改
  旧状态文件。
- `active_lease` 保存随机 token、稳定 `run_id`、job、period、owner、fencing epoch、stage、
  `last_heartbeat_at` 和过期时间。首版串行领取一个 job，但每个 job 的成功历史相互独立；
  长任务通过 token 匹配的 `renew` 延长有效租约，并在真实阶段变化或单阶段超过 60 秒时 heartbeat。
- `partial/failed` 必须带稳定 error code，且不得覆盖 `last_success`；过期 lease 记录为
  `DREAMING_LEASE_EXPIRED`。
- `waiting_for_user` 只用于任务级授权或严重状态、回滚错误。读取旧 v1/v2 时解除历史来源与预算等待，
  不修改历史终态。普通来源缺口按最短退避后继续调度。
- 禁用只关闭后续 job，不删除历史 receipt、报告或 findings，也不修改现有自动报告设置。

运行日志使用 `byteworker-dreaming-run-event/v1`，位于
`state/dreaming/run-logs/<UTC-date>[-NNNN].jsonl`：

- 目录 `0700`、文件与独立日志锁 `0600`；单文件 5 MiB 轮转。
- `logging.retention_days` 可配置 1..365，默认 30；append 时确定性清理过期日文件。
- 事件只允许 leased/heartbeat/renewed/completed/lease_expired，stage 和 metrics 使用固定白名单。
- 允许保存 run/job/period/owner/epoch、时间、status、error code、KB 相对 artifact path、终态摘要路径，以及
  process 完成时的 EvidenceBatch id、duration/item/finding/gap/progress 非负计数。
- 禁止保存 IM/Finding 正文、人员或群名、URL、凭据、完整 argv、stdout/stderr；日志不是知识证据。

Dreaming 运行正文、checkpoint 和后续 findings 均位于 `state/dreaming/` 或系统临时目录，继续
受 `/state/` Git 排除规则保护。任何长期知识仍必须通过现有 SourceBundle + DigestTxn；Dreaming
状态不能作为事实证据或绕过事务。

本地 Dreaming 调试页通过只读聚合层把 run id 关联到 EvidenceBatch、FindingBundle、report
artifacts 和 evidence spool；正文只在用户主动打开本机调试页时按需读取，不复制进 run log。
历史 run 没有显式 batch id 时允许按 run 时间窗口保守关联，并必须在界面标明推断关系。
任务终态使用 `byteworker-dreaming-run-result/v1` 保存本轮 summary、可选来源说明、有限
`pass/warning/fail/noop` 检查项和 `repairs[]` 修复明细到
`state/dreaming/run-results/<run_id>.json`。新增可选 `accounting`，含租约耗时、来源结果、
已核验的提交和文件/节点变更、持久化动作回执数、IM 会话消息数或报告条目引用分布。未核验的来源单列，
维护修复数来自结果回执。终态事件只保存相对路径，`runs show` 和 Viewer 关联同一份私有摘要。
完成回执和本地查询的 `summary.brief` 按来源类型、状态及业务说明展示结果。可选的 `accounting.changed_nodes` 记录经 Digest 提交核验的动作、相对路径和该版本的节点标题。恢复任务可关联匹配时段的 `accounting.message_batch`；旧记录仅在明确引用唯一批次并核对本轮提交时间后读取当时的发现。查询不改写历史文件。
process 的 `accounting.performance` 可记录租约内关联 Digest 的阶段累计时长、分来源阶段、
未覆盖墙钟、缺失日志数及上报的调用间隔、耗时和 token。未上报的模型实际用量字段缺省。
Digest usage 事件可带 `call_timing_ms`，只保存宿主提供的非负耗时和间隔。
为兼容旧 runner，`SOURCE_REVIEW_REQUIRED` process 结果仍校验 `review`，并按普通缺口调度。
字段包括阶段 `stage`
（`dependency_review` 或 `conflict_review`）、具体问题 `problem`、待决定事项 `question` 和
2 至 5 项 `options[{action,effect}]`。旧回执可继续读取。
技术诊断和反馈投影不加载该正文。修复明细只含 KB 相对路径、问题码、动作和摘要。
历史任务没有该文档时调试页必须明确提示证据不足，不能从成功状态推断结果正确。

`lib/dreaming_models.py` 定义并结构校验以下瞬时契约，不负责语义正确性，也不自行持久化：

- `byteworker-evidence-batch/v1`
- `byteworker-dreaming-batch/v1`
- `byteworker-finding-bundle/v1`
- `byteworker-action-plan/v1`
- `byteworker-action-claim/v1`

这些契约的正文实例可能包含业务信息，只能位于系统临时目录或 KB 的私密 `state/dreaming/`；
仓库内只允许无业务内容的模板和测试 fixture。

I2 状态布局：

```text
state/dreaming/
  state.json
  digest-batches/<run_id>.json
  run-logs/<UTC-date>[-NNNN].jsonl
  run-results/<run_id>.json
  spool/<batch_id>/<message_hash>.json
  batches/<batch_id>/
    manifest.json
    batch.json
    analysis.receipt.json          # I3 写入
    consolidation.receipt.json     # I3 写入
    batch.commit.json
```

`digest-batches/<run_id>.json` 使用 `byteworker-dreaming-digest-batch/v1`，保存 process 开始时
全部启用 Profile 和未被 Profile 取代的兼容历史 raw 来源快照、配置 revision、目标覆盖时间及
有限下游 receipt。来源可记录 `work.digest_run_id`，以及 `failed/blocked` 和固定错误码。
普通来源成功须接受能回查 `digest_status=digested` raw 的 DigestTxn
`committed/noop`。群聊还接受 `empty_window`，来源结果引用确定性准备回执的 `digest_run_id`，
据此核验私有 Bundle 并记录 UTC 窗口起止。空窗口 checkpoint 保存 `digest_run_id`，不需要
`digest_key` 或 raw。Wiki 子树只接受 coverage complete 且 tree hash 可复验的 scan `observed`。
收尾时恢复关联 Digest flow 中遗漏的持久成功回执。来源仍为 pending 时拒绝关闭批次。清单或 revision 漂移拒绝更新 `source_checkpoints`。partial 只推进有
核验回执的来源，同版本已覆盖到更晚时间的 checkpoint 不回退。完整批次才允许 process 成功。
同一来源配置的 checkpoint 已覆盖本次目标时，补跑批次可记 `covered`，保留原检查点。
Digest flow 增加 `checked`，保存已预检的 Bundle。分片结果保存在各计划目录 `results/`，
来源内语义结果还可按内容、分片和规则指纹缓存在 `state/digest/shard-results/` 30 天。
缓存是私有可重建产物。依赖、冲突和提交回执仍在当前运行生成。
Digest 运行日志的 `shard_budget_checked` 和 `shard_execution_failed` 记录分片阶段、编号、
计划校验值、执行角色、预算计数和限额。执行尝试用 `attempt_id` 关联同片预算检查和宿主轨迹；
宿主证据保存工具名、调用编号、固定错误码及明确返回的 `available_input_tokens`（若有）。
failure_verification=reported/verified 区分自报与轨迹核验。没有宿主轨迹也可结束失败尝试；
只有成功来源可推进覆盖。flow fail 的固定错误事件也可形成 flow_reported_failure 收尾记录。分片计划可带 `host_input_limit` 和
`effective_source_limit`；重分片时 `host_input_limit_source` 区分外部提供、宿主回执和本地试算。
缩小时保留完成片的编号与结果，给拆开的片分配新编号，最后原子更新计划。无法继续缩片时
用 `shard_context_retry_exhausted` 关联当前计划、分片和已核验失败编号，记录固定原因码。
分析包只按 `(path, text)` 去重，结构化记录中相同
枚举值即使重复出现，也必须保留各自记录的语义路径，避免状态变化因全局文本去重丢失。
Dreaming 来源回执和私有摘要可带 `failure_evidence`，保存关联阶段、分片与验证类别；
host_reported_failure 明确未获轨迹核验，host_verified_failure 表示已核验，均不是成功证据。
提前收尾被拒绝时写入关联 Digest 编号的 `source_completion_rejected` 事件。旧批次和日志仍可读。

- `process prepare` 采集并提交 `collected` manifest，只向机器输出 batch id、相对 manifest path、
  数量和 coverage，不输出消息正文。
- 自动 IM 采集只看最近 14 天。跨界部分在回执 `skipped_window` 和缺口记录中保留，
  与 collected 状态一起写入。recovery 租约的 `im_recovery` 提供最新近期窗口和超龄窗口数。
  旧缺口仍代表未覆盖。
- 当前飞书 CLI 明确不提供 `auth` 命令时，群聊 operation 和 Dreaming IM collector 以
  `contact +get-user --as user` 校验当前用户身份；必须成功且具有 `identity=user` 和用户 open_id，
  不把身份校验成功当成消息 scope 或资源权限通过。保留旧 `auth status` / 外部 `whoami` 分支，
  非命令缺失的认证、权限、网络错误保持 fail closed，不切换 bot。
- monitored lane 从已登记 `feishu_chat` Profile 获取 chat_id，并用逐 chat 分页形成
  complete/partial coverage；all_visible 使用 queryless search，永远是 best_effort。
- message 去重键为 `message_id + update_time/create_time`；spool 文件保存规范消息 JSON，权限
  `0600`，manifest 只保存 anchor、hash 和 `spool://` 引用。
- commit 必须已有 consolidation receipt。先 fsync `batch.commit.json`，再结清同一通道实际
  覆盖的缺口并单调更新时间游标。marker 重放只采用较新的时间游标。
- 默认 spool TTL：all_visible 24 小时、monitored 72 小时。GC 和 grant 撤销不得跟随符号链接。

I3 Finding 状态：

```text
state/dreaming/
  finding-history.jsonl   # byteworker-finding-event/v1，fsync 追加
  findings.json           # byteworker-findings/v1，可由 history 重建
```

- `process commit --input <FindingBundle>` 复验 manifest hash、batch id、grant revision 和所有
  evidence refs；FindingBundle 必须位于系统临时目录或 KB，拒绝 skill 仓库路径和超过 2 MiB 输入。
- Finding 必须有稳定 id、kind、summary、why_it_matters、confidence、uncertainties 和非空 evidence。
- `persist_finding=false` 时只写不含正文的 analysis/consolidation receipt 并 commit cursor；
  不创建 history/projection。
- `persist_finding=true` 时，事件键为 `batch_id + finding_id`；先 fsync history，再原子替换
  projection。history 保存每批 proposal delta，不保存累计快照；相同 batch 重放幂等，不同
  bundle hash 拒绝；跨 batch 同 finding id revision 递增。撤销任一 batch 后从剩余 delta 重算，
  不得残留被撤销 evidence。
- grant 降级/关闭会删除撤销 batch 的未晋升 Finding 事件并重建投影。Finding 是运行状态，不是
  knowledge/provenance，也不能作为报告或长期知识的原始证据。
- `context view --intent dreaming` 提供身份、职责、重点、主管方向、约束、提醒偏好和背景；
  I7 后不再提供独立 `inbox` intent。

I4 Action Ledger：

```text
state/dreaming/
  actions/<action_id>.json   # byteworker-action-ledger/v1，0600
  state.json.actions         # 有限状态索引，不复制正文
```

- Action kind 固定为 suppress/wait/include_report/instant_alert/source_candidate/
  conflict_review/knowledge_candidate。模型提供的 `policy_result` 不可信，由 Python 重算。
- include_report、instant_alert、knowledge_candidate 分别要求对应 grant；来源和冲突必须
  用户确认；knowledge 还要求 complete monitored evidence，并强制 recapture。
- plan 必须绑定当前 lease token；claim 绑定 run/job/period/lease epoch/grant revision，返回随机
  claim token 和稳定 dedupe key。下游调用前必须 `validate-claim`。
- Ledger 不执行下游写入。Agent 使用现有公开 mutation/DigestTxn，并把 dedupe key 传为下游
  idempotency key。报告和知识要求 KB Git 中真实存在且路径匹配的 committed receipt；即时提醒
  要求 delivery id；无写动作才接受 noop。所有 receipt 的 key 必须匹配。
- 租约过期或 grant 变化后，claimed action 不重新认领，只进入 reconcile。无真实 receipt 时保持
  reconcile；找到 receipt 后可对账 committed。committed 重放相同 receipt 幂等，不同 receipt 拒绝。
- Ledger 只保存 receipt hash、status、commit 和 idempotency key，不复制下游业务正文。

I5 报告消费者：

```text
state/dreaming/
  reports/<kind>-<period>/packet.json
  reports/<kind>-<period>/artifacts/
    report.json
    summary.txt
    report.md
    report.html
    manifest.json
  state.json.report_dependencies
  state.json.report_owner
  state.json.outbox
reports/<kind>/<period>.md
```

- 受管 process 租约有稳定的 `work_id`、尝试 run ID、有效期与续租时长。过期时保存
  `interrupted_process`，接手保留目标窗口并复用匹配的来源关联。IM 批次关联 `process_work_id`，
  采集完成后先保存临时索引凭证于 `im-work/<work-id>/<batch-id>.json`，索引写入成功后清除。
  已验收状态由 commit marker 重放。旧数据没有字段时保留既有入口。
- 独立日报在 `reports/daily-<period>/deadline/` 保存私有 Markdown 版本和
  `byteworker-deadline-daily/v1` 发布凭证，含截止时间、首版发布时间、版本、校验值和发布状态。
  日报 job 保存最后一次基础版发布及按周期记录的事故。`pending_periods` 记录仍待完成正式报告的周期。
  基础版归档后保留该期，正式完成后再清除；旧版只生成基础版的周期按发布凭证恢复调度。
- 报告窗口：morning 为前一日 20:30 至当日 10:00；当日领取的自动 daily 从 00:00 覆盖至配置的出报时间，
  跨日补跑 daily 覆盖完整自然日。prepare 按租约领取时确定的窗口复核。weekly 为完整 ISO 周。均按 Dreaming timezone 计算后保存 UTC。
- 消息游标落后、gap 与窗口重叠或定期来源缺少覆盖时，自动日报将缺口记录为
  `partial_reasons[].kind=daily_coverage_gap`，按现有材料归档并从 `pending_periods` 移除。
  日报租约使用 `report_target` 保存 period、scheduled_at 和 through。报告准备及发布使用同一窗口。
  自动周报的 `weekly_coverage_gap` 携带定期来源标识、名称（消息采集缺口使用 lane）和裁剪到本周的 `missing_windows`。每个区间均有 UTC 的 start、end，正式归档按知识库时区逐段写入 `coverage.notes`，保留所有缺口。晨报保留 `blocked_by` 与独立补采。已有日报补采租约仍使用原窗口。
- 新消息 Finding 按本次引用消息中最晚的发生时间保存 `occurred_at`，报告据此选期；旧记录缺该字段时沿用 updated_at。
- daily/weekly job 以 `scheduled_through` 记录已枚举周期，`pending_periods` 保存待完成正式报告的周期及计划时间。
  从启用或接管时起枚举，已有正式报告或用户归档的周期跳过，仅发布基础版的日报仍待完成。近期 process 租约新增 `im_window`，
  `recent_start` 也是增量群聊的近期下界。群聊 checkpoint 的 `covered_windows` 合并已核验区间，
  `legacy_through` 继承原版本已确认的进度；历史回补只填对应区间。
  `im_window` 是领取时的第一段。每次 prepare 和成功收尾都复算目标时段的剩余缺口。
  `jobs.process.last_recent_success` 保存普通 digest 的周期与完成时间，`catchup_retry` 保存补采退避。
  升级时复用可辨认的普通成功记录；若仅剩补采回执，按启用时间计算普通任务是否到期。跳过的消息区间进入原有 lane 的 gaps，消费近期窗口时保留历史缺口。
- 每次调度都复核所选报告的覆盖，替换同类报告过往周期的依赖。相同缺口的重试按普通到期顺序竞争。
- all_visible discovery 即使追平也只能标 partial/best_effort。所有合法定期 Profile 和普通
  digest 兼容历史来源都必须进入 process；Profile 无效时迁移和报告 fail closed，不允许按
  provider 类型静默忽略。
- report packet 只包含 committed Finding 投影、coverage 和 durable KB 查询指针，不读取 spool；
  文件 `0600`。报告事实仍必须通过 citations 回到原始 evidence。
- Agent 只生成一次 `byteworker-report-document/v1` 语义结果；`dreaming_report_completion.py`
  是报告 job 的唯一成功出口，调用 `dreaming_report_bundle.py` 校验并确定性派生
  `summary.txt`（日报最多 500 字，晨报和周报为 300–500 字）、内部审计用 `report.md`、面向用户的 `report.html`、用户可编辑的
  `reports/<kind>/<period>.md` 归档快照和 `byteworker-report-artifacts/v1` manifest。私密产物
  为 `0600`，归档快照为普通用户文件；manifest 记录相对/绝对路径、media type、audience 与
  SHA-256。
- HTML 是单文件自包含页面，业务文本必须转义，禁止外部 JS/CSS/字体/图片和网络请求。宿主按
  manifest 回显摘要，并自行选择直接预览 HTML
  或返回本地文件链接。
- `report complete` 在完成 lease 时写入 `artifact_path=reports/<kind>/<period>.md`，并在同一次
  状态保存中登记已配置的投递。归档重跑保留“手动补充 / 备注”。随后在独立状态锁事务内发送并按回执更新 outbox 的
  pending/delivered/skipped 状态。
- 显式补报 lease 及完成回执可附加 `manual_report`，含 `accepted_source_gaps`（逐项来源键）、
  `gap_note`（用户授权的限制说明）与 `deliver`（默认 false）。缺口说明加入正式报告
  `coverage.notes`，未覆盖来源保留 checkpoint 原值；不改变 report document / packet schema 版本。
- outbox 每项保存 `channel/artifact/recipient_id`。飞书通道只接受 summary 和明确的用户 open ID，
  使用 outbox id 作为幂等键；仅应用机器人返回真实 `message_id` 后标记 delivered。投递失败保持
  pending。晨报到本地 12:00 后再次投递时转为 skipped，reason 为 morning_cutoff，保留已有归档。
  按 ID 修正只允许 pending 的 lark_bot/summary，不更新全局配置、不重建条目或生成新幂等键。
  发送、失败码保存、成功回执和收件人修正使用同一状态锁，避免并发读到旧收件人或重复发送。
- legacy owner 迁移先由 `report-automation release-owner` 保存 schedule/task/history snapshot 并
  禁用旧状态，再由 Dreaming 写 `report_owner.owner=dreaming` 和 migration epoch。回滚顺序相反：
  先关闭 Dreaming report jobs，宿主恢复旧任务后再 `restore-owner`。
- release/restore/manage-reports 共同持有 `state/report-owner.lock`，再按固定顺序获取各自 state
  lock；避免 restore 与 migrate 并发形成双 owner。

I6 foreground/review/shadow：

- `process once` 创建最长 2 小时的 `foreground_sessions` 单次 authorization，mode 仅为
  monitored/all_visible；后者仍需显式确认。session token 不进入 status/机器输出，commit/abort
  后关闭。foreground 不修改 enabled/jobs/persistent IM grant，也始终 `persist_finding=false`。
- foreground batch 的 source lane 为 `foreground`，另存 `collection_mode`；采集、spool、
  EvidenceBatch、gap、cursor 和 commit 与后台共用同一实现，不恢复旧 Inbox scanner。
- Finding feedback 作为 `byteworker-finding-event/v1 operation=feedback` 追加，稳定键为
  `finding_id + request_id`。生命周期为 open/snoozed/resolved/dismissed/promoted；snoozed 要求
  未来绝对时间。projection 从 proposal + feedback history 重建。
- `review` 只返回有限 Finding 摘要；`explain` 返回 Finding 和 evidence locator/coverage，不返回
  spool 正文。
- shadow 评估目录必须在 KB 和 skill 仓库之外；输入只允许 sample id、priority、slice、expected/
  selected，不接受业务文本。输出只含指标和 sample IDs，history 同样保留在私有评估目录。
- 单日数据门槛：至少 200 样本，决定/责任/风险/短回复/P2P/免打扰/低活跃/附件不可读/
  partial coverage 九个切片各至少 20 个正样本。Inbox 删除产品门槛：最近 10 个工作日均通过且
  首尾跨度至少 11 天；该状态仅作为 I7 必要条件，不自动切换路由或删除文件。

### G. 瞬时 Mutation 与语义结果契约

以下 JSON 只存在系统临时目录或 KB 工作目录，不是新的持久目录：

**`byteworker-kb-mutation/v1`**

- 顶层为 `operation/conflict_disposition/conflict_evidence/writes/journal/commit`，
  仅旧看板迁移可附 `retire_dashboard_sha256` 以保护待退役的基线。
- `operation` 为 `update/context/dashboard/report`，分别只允许
  `knowledge/**/*.md`、`context.md`、`settings.md`、`reports/**/*.md`。
- write 目标只允许 `context.md`、`settings.md`、`knowledge/**/*.md`、`reports/**/*.md`；
  其中历史 `reports/im/**` 显式拒绝；raw/provenance/sources 不走此契约。
- 已有目标必须带当前 `base_sha256`；新建目标的 baseline 为空。
- mode 为 `replace`、`replace_section` 或 `replace_preserving_sections`。固定章节/可保留章节由
  validator 白名单控制，Agent 不能任意匹配标题；顶层和 write 未知字段一律拒绝。
- knowledge write 必须声明 `no_conflict/user_confirmed/revision/supersede`；后三者必须带
  `conflict_evidence`。时间较新本身不构成 revision。
- execute 在共享 KB 写锁内重新验证，按需重建 INDEX，并把目标、journal 和本地 commit 作为
  一个回滚单元。plan/candidate 禁止放入 skill 仓库。

**`byteworker-im-semantic/v1`**

- 顶层是 `schema_version + threads[]`。
- 每个 thread 的 `importance/relevance_to_user` 为 0..4 整数，必须带 `reason_codes` 和至少一组
  非空 `chat_id/window/message_ids`。
- `should_include_report` 固定为 `importance >= 3 and relevance_to_user >= 2`。
- `should_digest_kb` 还要求 reason 属于明确决策、项目状态变化、关键风险或跨团队对齐。
- validator 通过前不得写报告或触发标准 digest。

**`byteworker-context-view/v1`**

- 根据 search/digest/update/brief/dashboard/report/dreaming 选择固定章节，不返回无关章节。
- 投影 12k 字符以上返回 warning，24k 以上 fail closed；完整 `context.md` 写入上限为 32 KiB。
- 不静默截断。超预算时由用户归档过期条目。

---

## 2. 命名规范

- **slug**:取标题核心关键词 → 英文/拼音 kebab-case,≤40 字符;碰撞追加 `-2`/`-3`。
- **raw 文件**:`raw_data/<YYYY-MM-DD>-<slug>.md`,`raw_id` = `raw-<YYYY-MM-DD>-<slug>`。
  若目标文件或 `raw_id` 已存在,**不得覆盖**;追加 `-2`/`-3`,或在 slug 中加入规范化周期 / revision / hash
  短后缀,直到文件名与 `raw_id` 唯一。
- **来源标题与库内标题分离**:`raw_data` frontmatter 的 `source_title` / SourceBundle
  `identity.title` 保存来源原始标题，不做消歧改写；`knowledge` 节点 `title` 是面向检索和浏览的
  库内标题。Agent 生成候选节点时，若原题缺少作者、团队、业务、项目、周期或会议场景等限定语
  (如“个人工作总结”“复盘”“算法方案”“直播模型算法方案”)，必须用来源中可证实的信息补成更具体
  的标题；无法确认限定范围时保留原题并在正文披露“归属待确认”，不得臆造归属。
- **节点文件 / id**:
  - 实体:`knowledge/<类型复数>/<前缀><slug>.md`,如 `project-q2-roadmap`、`area-rec-system`、`org-data-platform-team`。
    - `person` 与其它实体同规则:slug 取姓名核心关键词(英文 / 拼音 kebab-case),id `person-<slug>`、文件名同名。**id 一经生成永不改**(仅同名碰撞才追 `-2`/`-3`)。同名 / 同人消歧不靠 id,靠 frontmatter 的 `feishu_id` 字段(见 §4.1、§4.3);**新建 person 前必须解析出 `feishu_id`**,解析不到就暂不建 person。历史遗留 `feishu_id: ?` 日后解析到了**回填该字段**即可 —— 纯字段编辑,不动 id、不改名、不级联。
  - 事件含日期:`event-<YYYY-MM-DD>-<slug>`,如 `event-2026-05-20-q2-review`。
  - 决策:`decision-<slug>`;读物:`reading-<slug>`。
- **journal**:`journal/<YYYY-MM>/<YYYY-MM-DD>.md`。
- **reports**:`reports/daily/<YYYY-MM-DD>.md`;`reports/weekly/<YYYY>-W<WW>.md`(ISO 周);
  `reports/morning/<YYYY-MM-DD>.md`。历史 `reports/im/*` 文件名保持原样，不再生成新文件。
- 单类节点 > 200 时再分子目录（见 `plans/backlog.md`）。

### 2.1 时间格式规范

知识库里所有**结构化时间**统一使用下面几种格式。原始正文(raw body)必须逐字保留,不因本规范改写;但 raw frontmatter、knowledge 节点、INDEX、journal、reports、dashboard 等由 skill 生成的内容必须规范化。

| 场景 | 格式 | 示例 | 说明 |
|------|------|------|------|
| 日期 | `YYYY-MM-DD` | `2026-05-21` | 默认格式;节点 frontmatter 的 `created` / `updated` / `last_verified`、正文条目日期均用它 |
| 带本地时间 | `YYYY-MM-DD HH:MM` | `2026-05-21 19:00` | 面向人读的正文 / journal / report 生成时间;默认 Asia/Shanghai,不写秒 |
| 完整时间戳 | `YYYY-MM-DDTHH:MM:SS+08:00` | `2026-05-21T19:00:41+08:00` | 机器边界字段,如 `raw_data.ingested`、`source_window`、群聊高水位;必须带时区 |
| 时间范围(人读) | `<start> .. <end>` | `2026-05-21 19:00 .. 20:31` | 同日范围可省略结束日期;跨日写完整日期 |
| 时间范围(机器) | `<ISO8601> .. <ISO8601>` | `2026-05-21T00:00:00+08:00 .. 2026-05-25T00:07:30+08:00` | `source_window` 等可续拉字段 |
| ISO 周 | `YYYY-Www` | `2026-W21` | 周报文件名、周报标题 |
| 月 | `YYYY-MM` | `2026-05` | journal 子目录名 |

规范化规则:
- 禁止在 skill 生成内容中写 `YYYYMMDD`、`M.D`、`5-21`、`05/21` 等裸格式;输入里出现这类周期时,消化后统一转成 `YYYY-MM-DD`。例如 `20260520` → `2026-05-20`,`5-21` 在已知年份为 2026 时 → `2026-05-21`。
- `digest_period` 若表示日期周期,统一写 `YYYY-MM-DD`;若表示 ISO 周,写 `YYYY-Www`;确实不是日期(如版本号 / 阶段名)才保留原样并在正文说明。
- `INDEX.md` 的 `last_verified`、定期摄取清单「上次摄取」、群聊摄取进度「已摄取至」必须使用上表格式:日期源用 `YYYY-MM-DD`,群聊高水位用完整时间戳。
- 节点 body 中带时间的条目开头优先使用 `- YYYY-MM-DD ...`;若需要具体时间,写 `- YYYY-MM-DD HH:MM ...`。`思路与视角` 固定为 `- 【主张|意图】<作者> · YYYY-MM-DD —— <内容>`。
- journal 行以 `- HH:MM ...` 开头,文件路径已提供日期;若引用外部事件发生时间,正文里仍写完整 `YYYY-MM-DD` 或 `YYYY-MM-DD HH:MM`。
- 报告顶部 `生成时间` 用 `YYYY-MM-DD HH:MM`;`范围` 用人读时间范围。

---

## 3. raw_data/ — 原始输入

每次摄取写一个文件,正文逐字保留,**不做任何改写/删减**。frontmatter 是该 raw 的运维元数据,允许在 digest 完成、失败重试、纳入 routine 时更新 `digest_status` / `digest_targets` / `routine` 等字段;这不改变 raw 正文。

```markdown
---
raw_id: raw-2026-05-20-q2-roadmap-review
ingested: 2026-05-20T14:30:00+08:00
source_type: feishu_doc | feishu_minutes | feishu_meeting | feishu_chat | meego | feishu_base | aeolus | web | local_md
source_uid: doxcnxxx / wiki_token / minute_token / URL / 本地绝对路径
source_revision: "12"                       # 可选:飞书文档 revision_id / 外部 etag / git commit 等来源版本
source_profile_path: sources/aeolus-<sha256>.json # 由 profile 抓取时记录
source_profile_revision: sha256:<hex>       # 本次使用的 canonical profile hash
source_project_key: proj_xxx                # meego:空间 project_key
source_base_token: bascnxxx                 # feishu_base:真实 base token,不使用 wiki token
source_table_id: tblxxx                     # feishu_base:明确数据表
source_view_id: vewxxx                      # meego / feishu_base:保存视图
source_fields:                              # meego 字段 key / Base field ID 或精确名称
  - status
  - owner
source_region: <region>                     # aeolus:本次实际坐标
source_app_id: <app_id>                     # aeolus
source_dashboard_id: <dashboard_id>         # aeolus
source_sheet_id: <sheet_id>                 # aeolus
source_report_ids:                          # aeolus:固定读取的 report 子集
  - <report_id>
source_filter_mode: dashboard               # aeolus:dashboard | explicit | merge
source_where_filters:                       # aeolus:explicit / merge 的 canonical JSON
  - '{"dimMetId":<dim_met_id>,"name":"<field_name>","op":"in","val":["<value>"]}'
digest_period: 2026-05-20                   # 可选:滚动文档的周期;日期 / ISO 周需规范化
payload_schema: byteworker-payload-v1       # 新事务写入的组件组合 hash 规范
payload_components:                        # 本次实际摄取组件:name|kind|sha256
  - body|body|sha256:<hex>
  - comments|comments|sha256:<hex>
  - whiteboard:doxxx|whiteboard|sha256:<hex>
body_hash: sha256:<hex>                     # feishu_doc:本次实际摄取正文的 hash
comment_hash: sha256:<hex>                  # feishu_doc:canonical comments 的 hash
comments_status: complete | partial | unavailable  # feishu_doc:评论覆盖状态
comment_count: 8                            # feishu_doc:本次完整快照中的评论卡片数
comments_latest_at: 2026-05-20T14:25:00+08:00 # feishu_doc:最近评论/回复时间
whiteboard_hash: sha256:<hex>               # 可选:全部已摄取白板 component 的组合 hash
embedded_whiteboards: 2                     # 可选:实际纳入 payload 的内嵌白板数
whiteboards_status: complete | partial      # 有白板时必填
content_hash: sha256:<hex>                  # 本次实际摄取 payload(正文 + 评论等)的 hash
digest_key: feishu_doc:doxcnxxx:2026-05-20:sha256:<content>
source_url: https://<feishu-url>           # 用户可打开的原始链接;本地 md 则填原路径
source_title: Q2 路线图评审会
digest_status: pending | digested | failed
routine: weekly                            # 可选:会定期更新的源(滚动周报/群聊)纳入定期摄取后才有
digest_targets:                            # 本次摄取触达的所有节点 id
  - event-2026-05-20-q2-review
  - decision-q2-scope
  - project-q2-roadmap
related_source_urls:                       # 可选:同一会议簇 / 资料簇中已确认相关的其它原始链接
  - https://<meeting-doc-url>
  - https://<minutes-url>
---

# Q2 路线图评审会

<逐字原文 / lark-minutes 纪要+逐字稿 / lark-doc 文档正文,原样粘贴;
feishu_doc 随后附 canonical 文档评论原始快照>
```

**幂等键与重复摄取**:
- `source_uid` 是规范化来源主键:飞书文档优先用 `document_id` / wiki token,妙记用 minute token,
  群聊用 `source_chat_id`,Meego 保存视图用 `meego:<project_key>:<view_id>`,多维表格视图用
  `feishu_base:<base_token>:<table_id>:<view_id>`,风神看板用
  `aeolus:<region>:<app_id>:<dashboard_id>:<sheet_id>`,外部网页用规范化 URL,本地文件用绝对路径。
- `source_revision` 记录来源版本:飞书文档用 `revision_id`;无明确版本时可为空,以 `content_hash`
  判重。
- `source_url` 是**用户可点击回原始资料的链接**。飞书文档 / 妙记 / 日历会议 / 外部网页必须尽量
  保留;新摄取中只要来源本身可打开就是必填。可以去掉无意义的 `from=` 等跟踪 query,但不得丢失
  能打开该资源的主链接。本地文件填绝对路径。`source_title` 对有标题的来源必填;
  群聊使用 `source_chat_name`。
- `related_source_urls` 只放已确认与本次 raw 同属一场会议 / 一组资料的其它原始链接,例如会议妙记
  对应的投屏文档、日历日程链接,或会议文档对应的妙记。找不到就不写,不得臆造。
- `content_hash` 取**本次实际摄取 payload**的 SHA-256。普通来源的 payload 就是正文;飞书文档
  payload 是本次选定正文 + 纳入 raw 的 canonical 评论快照 + 实际读取的白板 / 表格等组件。
  新事务写入使用 `byteworker-payload-v1`:每个 component 先按自己的 mode 得到 bytes,再按稳定
  `name` 排序,用 component name 与内容长度作边界后组合 SHA-256,避免简单字符串拼接歧义。
  `mode=verbatim` 逐 byte hash;`mode=canonical-json` 使用 UTF-8、key 排序、紧凑 JSON且不含抓取
  时间。滚动周会的 `body_hash` 只 hash 被选中的周期正文,不是整篇文档;会议簇按合并后的实际
  component 计算。
- `feishu_doc` 必须额外写 `body_hash`、`comments_status`;评论完整时写 `comment_hash` /
  `comment_count` / `comments_latest_at`。canonical 评论快照包含全部评论(包括已解决)、完整回复链、
  作者 / 时间 / 解决状态及可取得的 relation 锚点,放在 raw 正文的独立章节。`comment_hash`
  不包含抓取时间。评论接口不可用 / 分页不完整时分别写 `unavailable` / `partial`,不得伪造空
  评论 hash;历史 raw 缺这些字段只表示当时未记录评论覆盖。
- 正文中的内嵌 whiteboard 随当前文档摄取:只读取结构化节点 JSON 作为 raw 证据 component，
  不抓取或分析预览图片。全部 token 的结构 JSON 成功读取才写 `whiteboards_status: complete`;
  任何缺失写 `partial`。仅靠渲染外观才能成立的语义不持久化；白板画出架构不证明系统已上线。
- `digest_key` 由 `source_type + source_uid + digest_period/source_window + content_hash` 组成,用于
  判断完全重复摄取。新格式固定为
  `source_type:source_uid:digest_period-or-window-or--:content_hash`;评论或白板任一 component
  变化都可独立触发新版本。普通非滚动文档用 `-` 占周期位;群聊使用 `source_window`。
- 完全相同 `digest_key` 已存在且 `digest_status: digested` → 本次 digest 必须 no-op,只向用户说明
  已摄取过,不得重复写 raw / 节点 / journal。
- 同一 `source_uid + digest_period/source_window` 但 `content_hash` 不同 → 视为同源新版本,新写一个
  raw(唯一 `raw_id`,不覆盖旧 raw),并按 digest 流程更新已有主记录与实体节点。
- 同源同内容但历史 raw 缺少 `digest_key` 字段时,用 `source_uid/source_url + digest_period +
  content_hash` 近似比对;新事务还兼容比较旧 `body_hash` / `comment_hash` /
  `whiteboard_hash` 以及历史“组件末尾补换行后直接拼接”的组合 hash。命中则按已摄取处理,可只
  补运维 frontmatter 字段,不得改 raw 正文。旧 raw
  缺少 `payload_schema` / `payload_components` 是合法历史状态,不做启动时全库迁移。

**标准 digest 写入事务**:`bin/digest-txn.py` 在 Agent完成依赖判断、冲突裁决和完整候选节点后,
一次性校验并写入 raw/节点/INDEX/journal,成功时 raw 可直接落为 `digest_status: digested`;
因为任何文件在全部候选校验通过前都不可见,失败会恢复事务前快照。手工/旧流程若先落 raw 再
消化,仍使用 `pending → digested|failed`;两种状态语义兼容。
新增单来源优先使用 `byteworker-source-bundle/v2` + `digest-plan/v2`：plan 只引用 bundle，
不得复制 `source` 或 `provenance.anchors`；bundle 是来源身份、外部 component、覆盖度、锚点、
provider metadata 和可选 record index 的唯一交接契约。`digest-plan/v1` 保持只读兼容；
新增多来源使用 `digest-batch-plan/v2`，每个 input 只引用一个 Bundle，不复制 source 或
anchors；`digest-batch-plan/v1` 保持只读兼容。batch
不引入事务数据库：仍用 `base_sha256` 乐观基线 + Git 内短时写锁，拿锁后复验，一次重建 INDEX
并生成一个本地 commit。标准事务强制 provenance；update 默认保留既有来源、证据和正文语义，
有意删除必须在临时 plan 中显式授权并说明理由。新 raw 禁止重复 frontmatter 字段和空正文。
单来源 digest-plan/v2 可设置 knowledge_effect=snapshot_only 和 nodes=[]；默认值 update。
该模式只用于已有知识的同源新版本：工具验证历史 raw 已提交且干净、关联节点存在，继承 digest_targets，
写新 raw/provenance/INDEX/journal 并提交，知识节点逐字保持。新 raw 记录 knowledge_effect=snapshot_only。
节点 sources、evidence、primary_source 和日期不更新，不能将新快照当作旧事实的新证据。
首次摄取通常要求实质节点候选。定期群聊经已准备的 Digest flow 验证完整采集窗口、分页和来源定位后，分析确认无可入库事实，可仅保存 raw 与 provenance。批量合并仍要求实质节点候选。
节点写入拒绝新引入的 frontmatter 结构错误，报告写入拒绝新引入的缺失引用条目。

`SourceBundle` 不定义统一正文 AST，也不要求飞书文档、群聊、妙记、Web、本地资料、
Meego、Base、风神共享抓取代码结构。
component 使用 `verbatim` 或 `canonical-json`：`verbatim + json_pointer` 只能选择 JSON
字符串并把其 UTF-8 bytes 逐字写入 raw；`canonical-json + json_pointer` 对选中值做规范 JSON
序列化。这样 lark-cli 等 wrapper 可以原样留在临时 artifact，而不要求 Agent 手工提取正文。
operation adapter 或宿主工具负责 transport；Bundle adapter 负责 provider 输入、覆盖度和
identity 校验，只需输出同一 bundle envelope。事务核心只处理 component bytes、hash、幂等和写入；旧 transaction source 的
provider 特例集中在 `lib/sources/transaction_bridge.py`，不得重新散回 `digest_txn.py`。
Bundle 从文件重载后还必须经 registry 调用 provider adapter 的 `validate_bundle`；Meego、
Base、风神从唯一 records snapshot 重新派生并比较 identity、坐标、anchor、record index 与
`snapshot_hash`，不能把通用 schema 通过当作 provider 一致。通用 bundle request 对结构化
capture 只接受 `capture_path`，不接受与路径并存的内联副本。
最终 Source 模块边界、领域模型和兼容删除条件见 `docs/development/ARCHITECTURE.md` §4.3、§8.3。

**`feishu_chat` 变体**:群聊摄取按「群 + 时间窗」进行,**同一群可多次增量摄取**。
frontmatter 不用 `source_url` / `source_title`,改用 `source_chat_id`(oc_xxx)、
`source_chat_name`(群名)、`source_window`(本次摄取的消息时间窗,**完整 ISO8601 起止**,
如 `2026-05-15T00:00:00+08:00 .. 2026-05-21T18:00:00+08:00`)。`source_window` 的结束点
即该群「上次处理到哪」的**高水位** —— `bin/pull-chat.sh --since-last` 扫 `raw_data/` 取该
`chat_id` 最近一次 `source_window` 的结束时间,据此续拉下一窗口。`raw_id` 的 slug 取群名 +
窗口标识。正文为该窗口的逐字消息(发送人 + open_id · 时间 · 内容,原样)。

**`web` 变体**:外部读物(blog / 论文 / wiki)。`source_url` 填文章链接(本地 PDF 则填路径),
`source_title` 填文章标题。正文为宿主 agent 抓取/读取到的文章正文。

**回答引用读取约定**:`raw_data` 是用户可见知识库回答的引用真相源。任何来自节点 / 报告 /
journal / dashboard 派生内容的事实,回答时都要沿 `sources` / 来源索引回到 raw,读取
`source_title` / `source_url` / `source_type` / `ingested` 以及 `digest_period` /
`source_window` / `source_revision`,按 `references/citations.md` 输出论文式引用。
`ingested` 是 byteworker 的收录时间,不得拿节点 `created` / `updated` / `last_verified`、
raw 文件名或 git 时间替代。历史 raw 缺字段时必须明确披露,不能猜测;关键结论缺原始出处或
收录时间时置信度最高为中。

### 3.1 结构化保存视图的大规模摄取

Meego / Base 保存视图及风神 dashboard sheet 含大量记录/报表结果时,采用
“**一份全量快照、逐稳定单元差异、少量知识晋升**”模型:

风神的运行边界固定为 byteworker 自带的最小只读 HTTP 客户端：只允许 dashboard/sheet
发现、dataset 字段读取、report 保存态配置读取和 VizQuery 查询，不接入创建、修改、发布或
权限申请接口，也不依赖其它 CLI。看板根地址和可选的 JWT 交换地址来自仓库外私有配置的 `dashboard_origin` 和 `passport_endpoint`，看板 URL 必须与配置的 HTTPS 源匹配。用户态 Titan Passport、ByteCloud JWT、Bearer token 或
服务态 client credentials 只从进程环境 / secret manager / 仓库外 `0600` 私密文件读取；
只在内存中交换和缓存，不得进入 skill 仓库、知识库、raw、diff、provenance、日志或命令参数。
定时任务优先使用单独授权、可轮换的服务态凭据；服务身份与个人身份的资源权限必须分别验证，
不能因为个人能打开看板就推断服务身份也能读取。

- 每次摄取必须完整分页并把规范化 `snapshot` 作为一个 raw component；它是本次看板事实的
  原始证据,不能只保存摘要、变更行或单页结果。
- 结构化字段中的 URL 必须在 snapshot/hash 之前剥离一次性登录 token、access token、签名等
  敏感 query 参数；脱敏计数进入 capture 诊断，但凭据值不得进入 raw、diff、provenance 或日志。
- Meego / Base 每条记录、风神每个 report 用稳定 ID 建 exact provenance anchor。相邻完整
  快照可用 `source diff` 按 ID 生成
  `baseline / added / changed / left_view`；差异是可重算的派生物,不是新的权威真相源。
- `left_view` 只表示记录不再出现在当前保存视图中,**不等于工作项被删除或取消**。需要删除语义
  时必须回权威来源另行确认。
- Meego / Base 对状态、负责人、优先级、排期等结构化字段具有优先权；风神对其明确口径下的
  报表结果具有优先权，但 query 时间不等于底层数据更新时间；文档、会议、群聊对理由、
  讨论过程和生效决策具有优先权。两者冲突时保留各自出处,不让摘要覆盖来源状态。
- 普通需求及日常状态变化只留在 raw + provenance；满足下列门槛才进入实体图:
  长期持续且需跨来源追踪 → `project`，明确生效选择 → `decision`，评审/发布/事故等时间事实 →
  `event`，跨多条需求反复出现且稳定的能力/风险主题 → `area`。**禁止一条需求一个节点或一个
  person**；人员只在其身份/观点/协作关系本身具有长期知识价值时创建或更新。
- 首次快照建立一张代表保存视图的 `reading` 主记录；后续同源快照更新同一主记录，并只检查
  差异记录/报表是否达到晋升门槛。Meego / Base 字段投影写入 `source_fields`；风神把 report
  子集和筛选策略写入 `source_report_ids / source_filter_mode`。后续例行摄取保持一致；投影、
  report 子集或筛选策略调整视为显式的新口径版本并在主记录中说明。
- 普通记录虽不进入实体图，仍必须可确定性查询。`kb-query source-record` 先按 raw frontmatter
  的 `source_type / source_uid / ingested` 选每个来源的最新完整快照。新 Bundle 若提供
  `record_index`，事务会把它作为 `byteworker-record-index/v1` 派生 JSON 段随 raw 保存，
  query 优先使用该 provider-neutral projection；旧 raw 再回退解析 provider snapshot。
  按 Meego `work_item_id` / Base `record_id` / 风神 `report:<report_id>` 精确查找，或在
  Python 内对标题做归一化和有分数的模糊匹配。输出只包含有限条完整记录及 raw / exact anchor
  溯源，不把整个大 raw 交给 Agent。
  历史快照只能显式请求，并必须标明不是当前最新版本；该查询是无持久索引的可重算派生能力。

### 3.2 provenance/ — 原始位置 sidecar

`provenance/<raw_id>.json` 使用 `byteworker-provenance/v1`。它不改写历史 raw,而是在旁路保存
“这条事实在原系统的哪个位置”,至少包含:

- `raw_id` / `raw_path` / `derived_from.content_hash` / `generated_at` / `enrichment`;
- `source` 的类型、标题、可打开 URL 和 `ingested`;
- `anchors[]`:稳定 `anchor_id`、`kind`、`precision`、`locator`、可选 `open_url` /
  `fallback_url`、`source_time`、作者和短 quote。

`kind` 可表示 `source`、`doc_block`、`doc_comment`、`doc_reply`、`chat_message`、
`chat_thread`、`minutes_segment`、`meeting`、`meego_workitem`、`base_record`、`aeolus_report`、
`web_section`、`whiteboard_node` 或
`local_span`。`precision` 只有四级:

- `exact`:本次抓取保留了原系统稳定 id,可精确打开;
- `refetched`:为历史 raw 受控重拉同版本 / 同窗口后补得;
- `source_only`:只能回到整份原始资料;
- `unresolved`:已知有来源但尚不能可靠定位。

sidecar 的 `source` anchor 必须存在。正文、评论和聊天抓取器应尽量在抓取当下保留 block id、
comment/reply id、message/thread id;不得靠标题、文件名或模糊文本伪造 `exact`。来源变化导致
无法证明仍是同版本时,只能标 `source_only` / `unresolved`。

**`routine` 字段(兼容字段)**:滚动文档、群聊等没有独立 profile 的来源，经用户确认后仍可在
raw frontmatter 加 `routine: weekly`。有 `sources/` profile 的结构化来源以
`profile.routine` 为唯一真相源；raw 中旧 `routine` 不得覆盖 profile。INDEX 优先扫描
profiles，再为没有 profile 的旧来源兼容扫描 raw。详见 SKILL「定期摄取」。

---

## 4. knowledge/ — 节点笔记

### 4.1 通用 frontmatter

```yaml
---
id: project-q2-roadmap
title: Q2 产品路线图
type: person | project | area | org | event | decision | reading | thinking
tags: [roadmap, q2]
status: current | stale | superseded         # 实体常为 current/stale;记录可 superseded
created: 2026-05-20
updated: 2026-05-20
last_verified: 2026-05-20                     # 最近一次核实日期
superseded_by: decision-xxx                   # 仅 status=superseded
sources:                                      # 溯源:raw_id 或飞书原链接,≥1 条
  - raw-2026-05-20-q2-roadmap-review
primary_source: raw-2026-05-20-q2-roadmap-review # 主记录必填;实体节点有明确主资料时填写
primary_source_url: https://<feishu-url>       # 由事务从 primary raw 物化
links:                                        # 图的边,双向维护(写 A→B 同时在 B 写回 A)
  - person-zhang-san
  - area-product-planning
  - event-2026-05-20-q2-review
---
```

| 字段 | 必填 | 说明 |
|------|------|------|
| `id` | ✓ | `<前缀><slug>`,全局唯一 |
| `title` | ✓ | 面向知识库检索 / 浏览的库内标题，可不同于 raw `source_title`。当来源原题不够具体时，必须包含可证实的作者、团队、业务、项目、周期或会议场景限定语；正文 H1 必须与它一致 |
| `type` | ✓ | 8 类之一,决定子目录与 body 结构 |
| `tags` | ✓ | 自由二级标签,承载角色特异性(数据集名、渠道、技术栈…);优先复用已有 tag |
| `status` | ✓ | `current` / `stale` 已标为疑似过期 / `superseded` 已被取代。状态来自节点记录 |
| `created`/`updated`/`last_verified` | ✓ | 创建 / 最后修改 / 最后被新输入或人工确认的日期，格式为 `YYYY-MM-DD`。仅作为元数据 |
| `superseded_by` | ✗ | 退役时指向取代它的节点 |
| `sources` | ✓ | 溯源根,指回 raw_data 或飞书链接 |
| `primary_source` | 主记录 ✓ / 实体可选 | 节点最主要的 raw_id,必须同时位于 `sources` |
| `primary_source_url` | 有可打开来源时 ✓ | 由 `primary_source` 对应 raw 的 `source_url` 物化 |
| `links` | ✗ | 关联节点 id,**双向维护**;id 前缀即对端类型;body 中提及的已存在节点 id 自动纳入(auto-link,见 SKILL.md 写入规范) |
| `feishu_id` | △ | **仅 `person`**:该人飞书英文 id(企业邮箱 `@` 前缀),全局唯一 —— person 实体消解的主键、用于消歧同名。**只是一个字段,不参与 id / slug**(id 规则见 §2)。新建 person 前必须由 `bin/resolve-users.sh` / lark-contact 解析;解析不到就先不建 person,只在事件正文保留姓名 / open_id 并报告待解析。历史遗留的 `?` 允许后续回填,但不得再新增 |
| `enterprise_email` | ✗ | **仅 `person`**:本次用户态通讯录查询返回的企业邮箱；不可见或为空时省略，不用个人邮箱冒充 |
| `department_path` | ✗ | **仅 `person`**:飞书通讯录返回的当前部门路径字符串。它是可变的当前目录属性，不是稳定 org id；为空时省略，不据姓名或正文猜写 |
| `directory_verified_at` | 新建/更新 `person` ✓ / 未触达历史节点兼容 ✗ | **仅 `person`**:本次 `lark-contact` 核验时间，使用带时区 ISO8601。person 候选每次写入都必填；未被本次事务触达的历史节点可缺失，等后续真实查询再回填 |

`thinking` 使用更轻的 frontmatter 契约：只强制 `id/title/type/status/created/updated`；
`status` 仅为 `effective|inactive`。`tags/sources/links/last_verified` 均可选，且不要求
`primary_source`。`effective` 只表示这是用户当前认可的思考，不表示其中命题是客观事实。

> 不再有 `topic` 字段——领域结构由 `area`/`org` 节点 + `links` 承载,topic 治理问题消解。

### 4.2 body 结构(按 type)

所有类型 body 首行统一 TL;DR(查询先返回它):
```markdown
# <title>

> **TL;DR:** <一句话摘要>
```

**主记录来源链接要求**:`event` / `reading` 这类由 digest 直接生成的主记录,正文里必须给出
用户可点击的原始来源链接,不能只在 frontmatter `sources` 里放 `raw_id`。优先写在:
- `event` 的「事件信息」:列出原始文档 / 妙记 / 日历日程 / 会议文档链接;会议文档未找到时只写
  “会议文档:未找到”或省略,不得臆造。
- `reading` 的「来源」:列出原文链接、作者、发布日期、类型。
实体节点(`project`/`org`/`person`/`area`)被本次 digest 更新时,若有「关联文档与会议」等来源章节,
也应追加标题 + 日期 / 周期 + 节点 id / raw_id + 原始链接,按事件发生时间倒序去重。

**节点内事实证据要求**:

- 由原始资料抽取的关键事实、状态、数字、日期、决定、风险、负责人、行动项和第一方观点,
  在对应句子末尾用 `[E1]`、`[E2]` 逐条绑定;同一证据可复用。
- `[E<n>]` 是**节点内持久证据编号**,映射到 `raw_id + anchor_id`;digest 事务确定性生成末尾
  `## 证据` 表,展示原始链接、定位、原文时间、raw 收录时间和精度。不得手工伪造表格。
- `[S<n>]` 是回答 / 报告在当次输出中按首次出现顺序生成的动态引用,不写回节点。
  查询时优先沿节点 `[E]` 精确取证;历史节点无 `[E]` 时仍沿 `sources` 回 raw,但要降低定位精度。
- 纯结构标题、链接关系、明确标注的 Agent 建议不强制 `[E]`;推断仍需引用其事实依据并保留
  【推断】标签。

**`person`(实体)** —— 在 §4.1 通用 frontmatter 之外额外带 `feishu_id`，并保存可选的
`enterprise_email`、`department_path` 与每次通讯录核验时间 `directory_verified_at`。
```markdown
## 基本信息        <!-- 角色 / 当前所属团队 / 对接方式；注明通讯录核验日期 -->
## 负责什么
## 协作历史与关键交互  <!-- 带时间条目按事件发生时间倒序；组织变化保留旧归属 -->
## 立场 / 利益 / 动机   <!-- 跨讨论沉淀的立场倾向 / 核心诉求 / 行为逻辑;须有证据,见 §4.5 -->
## 偏好 / 风格 / 注意点
## 关联节点
```

`department_path` 表示“查询时的当前通讯录部门”，不是永恒事实。重复 digest 再次解析到同一人时：

- 查询结果不为空且与节点一致 → 只刷新 `directory_verified_at`；
- 查询结果不为空且发生变化 → 更新当前 `department_path`，在「协作历史与关键交互」追加一条
  带变更日期的旧部门 → 新部门记录；
- 查询结果为空或跨租户字段不可见 → 不清空已有非空值，不把空值解释为离职或调动；
- 只有 `department_path` 能明确映射到已有 `org` 节点时才建立 link；不得按路径片段自动批量
  创建组织树。

**`project`(实体,广义专项/事项)**
```markdown
## 关联文档与会议   <!-- 该项目被讨论/提及的主要文档/会议/群聊(标题+日期+链接);按事件发生时间倒序、持续追加去重 -->
## 目标
## 关键策略
## 关键进展         <!-- 带日期,按事件发生时间倒序;含里程碑、关键决策、状态变化 -->
## 问题            <!-- 当前待解决的问题/阻塞 -->
## 风险            <!-- 潜在风险 -->
## 成员 / 相关方     <!-- person 链接 -->
## 思路与视角        <!-- 各方对本项目的主观思路/想法/打法/意图;第一方陈述,带日期带作者,标【主张】/【意图】,见 §4.6 -->
## 历史             <!-- 目标/策略被推翻时旧值移入,标来源+日期;按事件发生时间倒序 -->
```
> 一个项目会被多个文档/会议反复讨论:每次 digest 涉及该项目,都要把新来源追加进
> 「关联文档与会议」,并刷新 目标/关键策略/关键进展/问题/风险。**无信息的章节留空。**

**`area`(实体,主题领域常青知识)**
```markdown
## 概述 / 定义
## 关键知识点
## 规范 / 流程 / how-to
## 踩坑 / 注意事项
## 思路与视角        <!-- 各方对本领域的主观思路/想法/判断;第一方陈述,带日期带作者,标【主张】/【意图】,见 §4.6 -->
## 相关节点与外部链接
```

**`org`(实体,组织/团队/供应商)**
```markdown
## 基本信息        <!-- 内部团队 / 外部供应商;职责 -->
## 关键成员         <!-- person 链接 -->
## 对接方式 / 流程
## 协作历史         <!-- 带时间条目按事件发生时间倒序 -->
## 关联项目
```

**`event`(记录,产生即定型)**
```markdown
## 事件信息        <!-- 时间 / 类型:会议|评审|发布|群聊讨论窗口 / 参会人 -->
                   <!-- 来源链接:原始文档 / 妙记 / 日历日程 / 会议文档 URL;若会议文档找不到,不要编造 -->
## 议程与讨论
## 结论
## 参与方立场分析   <!-- 各关键参与方的立场/动机/对决策态度;须基于证据,标【观察】/【推断】,见 §4.5 -->
## 重点事项        <!-- 和用户本人相关、重点关注项目、重要人物观点，以及其他在context.md里面要求关注的重点事项 -->
## 待办事项        <!-- 责任人 + 截止日期 -->
## 衍生与关联       <!-- 产生/更新的 decision、涉及的 project/person/org -->
```

**`decision`(记录,可被 supersede)**
```markdown
## 决定了什么
## 理由 / 背景
## 决策人 / 相关方
## 影响范围
## 当前状态        <!-- 生效中 / 待执行 / 已被取代 -->
## 关联节点         <!-- project / event / person -->
## 历史             <!-- 带时间条目按事件发生时间倒序 -->
```

**`reading`(记录,读物 / 资料卡 / 思路)**
```markdown
## 来源            <!-- 链接 / 作者 / 发布日期 / 类型:blog|论文|wiki|内部路线思考|方法论|调研|技术白皮书|复盘 -->
## 核心观点         <!-- 逐条提炼资料的关键观点、论点、方法、证据 -->
## 可借鉴点         <!-- 对工作的潜在启发(「思路」角度);无则留空 -->
## 相关节点         <!-- links;内部资料通常连到影响的 project/area/decision/event -->
```
> `reading` 是资料本身的 digest:外部读物通常弱相关于工作,默认**一篇文章一个 `reading` 节点**,
> 不走 event/decision 扇出;内部路线思考 / 方法论 / 调研 / 技术白皮书则以 `reading`
> 作为主记录,同时可按内容扇出明确 decision、更新相关 project/area/person/org。
> `reading` 记录来源当时的观点，`status` 通常为 `current`。

**`thinking`(持续更新的自然语言思考)**

正文只要求标题和非空自然语言，不要求 TL;DR 或固定章节。它可以承载用户自己的认知、直觉、
假设、推演、方案和问题；推荐用【事实】/【用户判断】/【推断】/【建议】区分语义，但不把这些
标记固化成字段。同一稳定主题更新同一节点，当前正文可直接重写，本地 Git 保存历史版本。
整篇不再认可时设为 `inactive`；正式拍板另建 `decision`。

### 4.3 一次摄取的产出(digest 扇出)

1. 生成一个记录节点。会议和群聊窗口用 `event`，外部读物、内部路线思考、方法论、调研和技术白皮书用 `reading`。
2. 每个明确决策抽成独立的 `decision`。外部读物默认跳过。内部资料有明确生效的选择、原则或边界时，可以抽取。
3. 为资料实质涉及的 person、project、org 和 area 创建或更新节点。先用 INDEX 比对是否已有对应节点。
   `person` 优先按 `feishu_id` 匹配，见 §4.1。
4. 用 `links` 双向连接这些节点，并把它们登记进 raw 的 `digest_targets`。

> Meego / Base / 风神保存视图的“必产 1 个记录节点”是代表整个视图/看板口径的同源 `reading`,不是每条记录/报表各产
> 一个节点。首次快照的数百条 baseline 记录也不自动变成数百个 `project` / `event`；后续按
> §3.1 的差异和 `references/semantic-policy.md` reason/evidence 门槛选择性更新实体图。

> 各来源的处理、群聊过滤和增量、会议簇合并、同名消歧、立场与思路记录，见 `SKILL.md`「Digest」
> 与 `references/digest-*.md`。

### 4.4 什么该进知识库

保存决策和理由、项目状态、长期有用的参考资料、会议结论与待办、协作关系，以及资料中的观点和方法。
跳过纯寒暄和一周后失效且无留存价值的琐事。边界不清时，明确列出疑问，请用户决定。

大型数据表或明细表的节点只存结论、趋势和统计口径。明细保留在原文档或原表格，用「关联文档与会议」
或 `sources` 链接回去。

### 4.5 参与方立场分析(书写准则见 references)

§4.2 已定义 `event` 的「参与方立场分析」章节:只对明确影响决策、承担责任/风险或拥有审批权的
关键参与方分析立场,
结论同步沉淀进相关 `person` 的「立场 / 利益 / 动机」章节。它从会议发言**推断**而来(observed)。

**怎么写**以 `references/semantic-policy.md` 为门槛：立场绑定 anchor；动机/利益默认不持久化，
只有直接自述或至少两条独立观察才可标【推断】。细则收在 `references/digest-analysis.md`。

### 4.6 思路与视角:第一方观点(书写准则见 references)

§4.2 已定义 `project` / `area` 的「思路与视角」章节:承载使用者 / 主管 / 同事**直接陈述**的
第一方观点(stated)—— 与 §4.5 的「推断」互补。带日期、带作者、只追加。

**怎么写**(【主张】/【意图】标记、作者标注、绝不硬化为事实、思路老化更快的处理)是 digest
行为准则,见 `references/digest-analysis.md`。与 `context.md`(§10)的分工:本章节挂在具体
`project`/`area` 上,`context.md` 是跨主题的工作底色。

---

## 5. journal/ — 时间线日志

`journal/<YYYY-MM>/<YYYY-MM-DD>.md`,按天追加,一事件一行:

```markdown
# 2026-05-20

- 14:30 摄取 [feishu_minutes] "Q2 路线图评审会" → 新建 event-2026-05-20-q2-review
  | 衍生 decision-q2-scope(新) | 更新 project-q2-roadmap、person-zhang-san
  | raw-2026-05-20-q2-roadmap-review
- 15:10 更新 decision-auth-approach ← raw-2026-05-20-auth-doc
  | 冲突:旧"方案A" vs 新"方案B" → 用户裁决"方案B",旧决策标 superseded
- 16:00 看板:记今日进展「已核对示例表格格式」
```

每行含:时刻、动作、输入源、触达节点 id、raw_id、是否冲突。这是审计日志。

---

## 6. INDEX.md — 主索引

skill 自动维护,可从全部节点的 frontmatter + body 首行 TL;DR、加 `raw_data/` frontmatter 全量重建。
按 8 类分节,一行一节点:

```markdown
# 知识库索引

## 人员 (person)
| id | 标题 | feishu_id | department_path | TL;DR | status | last_verified |
|----|------|-----------|-----------------|-------|--------|----------------|

## 项目 (project)
| id | 标题 | TL;DR | status | last_verified |

## 主题领域 (area) / 组织 (org) / 事件 (event) / 决策 (decision) / 读物 (reading) / 思考 (thinking)
| …同上… |

## 定期摄取清单 (routine digest — 会定期更新、需周期性复查的源)
| 源 | 类型 | cadence | 上次摄取 | 关联节点 |

## 群聊摄取进度 (feishu_chat 增量高水位)
| 群名 | chat_id | 已摄取至 | 最近 raw_id |
```

- **「定期摄取清单」表** = 会定期更新、需周期性复查的源(滚动周会文档、群聊、Meego / Base / 风神
  保存视图等)。结构化来源由 `sources/*.json` 中启用的 `routine` 派生；没有 profile 的旧来源
  才兼容扫描带 `routine` 的 raw。飞书文档按已记录的 UID 与文档链接归并别名，
  INDEX 和 Dreaming 共用该规则。一个来源只对应一行索引和一个执行条目。
  Profile 的启用、禁用与 cadence 优先于同一来源的历史 raw。
  Dreaming 在多个历史 UID 间优先比较明确设为定期的记录，再按带时区的 `ingested`
  选唯一最新 UID。归并只影响派生清单，历史 raw 的字段和内容原样保留。
  `上次摄取` = 该源最近 raw 的规范化周期 / 窗口;没有周期的完整
  视图快照使用 `ingested` 日期。日期周期用 `YYYY-MM-DD`,ISO 周用 `YYYY-Www`,群聊窗口用完整
  高水位时间戳。「定期摄取」例程逐源 re-digest(见 SKILL「定期摄取」)。*替代了旧的「待消化」
  表 —— 后者无机制主动入列、形同虚设;`digest_status: pending/failed` 的中断 raw 改由扫
  `raw_data/` 兜底发现。*
- **「群聊摄取进度」表** = 每个摄取过的群一行,记 `chat_id` 与「已摄取至」(该群最近一次 `source_window` 的结束点 = 增量高水位,格式固定为完整 ISO8601,如 `2026-05-25T00:07:30+08:00`)。digest 群聊前查此表判断首次 / 增量,摄取后更新对应行;从 `raw_data/` 的 `feishu_chat` raw frontmatter 派生、可重建。**这是 agent「这个群摄过没、摄到哪」的唯一可见入口。**
- **`TL;DR` 列** = 节点 body 首行的一句话摘要(§4.2)。让查询时的语义匹配作用在
  「标题 + 摘要」而非仅标题上,大幅提升语义召回 —— 这是 byteworker 不引入向量库
  也能做语义检索的关键:检索器是当前 agent/模型本身,只需把语义面在 INDEX 里铺够。
  摘要过长则截断到一行。
- **人员表的 `feishu_id` / `department_path` 列** —— 前者支持按飞书邮箱英文 id 直接检索到
  对应的人，后者支持按当前通讯录部门路由人员。二者都从 person frontmatter 确定性重建；
  历史节点没有 `department_path` 时显示 `?`，不得从 TL;DR 或正文猜填。
- 普通查询先运行无状态 `bin/kb-query.py search`，得到字面/全文候选、覆盖回执和预算内一跳 links；
  Agent 再按语义补召回并定向读取。节点有 `[E]` 时用 `kb-query.py evidence` 解析精确 sidecar。
- digest 冲突召回使用 `kb-query.py conflict-search`，多条事实共享一次节点扫描；先看同源节点和短
  snippet，只有语义裁决信息不足时才读取完整节点。
- 一致性兜底:某类 `knowledge/<类型>/` 文件数 ≠ INDEX 该节行数 → 触发全量重建。
  (纯内容编辑不改行数,无法靠计数发现 → 故增量更新是主路径。)
- 单类节点行数 > 200 → skill 必须提示该类按子目录分片（见 `plans/backlog.md`）。

---

## 7. templates/ — 节点骨架

```
templates/
  README.md            模板使用说明
  digest-plan-v1.json  单来源 digest 临时 manifest 结构参考(填业务内容后只能放系统临时目录)
  digest-plan-v2.json  新单来源 plan；只引用 source bundle，不复制来源/锚点
  digest-batch-plan-v2.json  新多来源原子 plan；每个 input 只引用 source bundle
  digest-batch-plan-v1.json  旧多来源原子 digest 兼容模板
  source-bundle-v2.json  来源适配器输出契约结构参考
  node-person.md       \
  node-project.md       \
  node-area.md           \  各 = §4.1 通用 frontmatter
  node-org.md            >  + §4.2 对应 type 的 body 章节
  node-event.md         /   + 章节内 <!-- 指引 --> 注释(填什么、从哪提取)
  node-decision.md     /
  node-reading.md
  node-thinking.md       thinking 的低结构自然语言骨架
  context.md             context.md 文件骨架(全局上下文,§10;首次使用整份复制为初始 context.md)
  report-daily.md        日报骨架(daily 输出到 reports/daily/)
  report-weekly.md       周报骨架(weekly 输出到 reports/weekly/)
  report-morning.md      Dreaming 晨报骨架(输出到 reports/morning/)
  report-template.html   Dreaming HTML 模板(渲染为私密 artifact)
  report-template.md     Dreaming HTML 模板渲染契约(设计/开发参考)
```
无法判定 type 时不得写入；按 `references/semantic-policy.md` 给出最多 3 个候选类型、reason
code 与证据，请用户确认。

---

## 8. 已锁定的决策

1. **领域分类** — 不预设 topic 清单;area/org 节点按需生长(实体图模型)。
2. **会议待办不接飞书任务** — `event` 的"待办事项"仅以 md 形式存在节点内;
   skill **不调用 lark-task 创建真实任务**。
3. **raw_data 永久保留** — v1 原始输入文件永久保留,不自动删除/归档;
   归档策略见 docs/development/plans/backlog.md(P2,规模触发后再做)。
4. **逻辑与数据严格分离** — skill 仓库只含 agent 逻辑(可进 git/GitHub);所有业务数据
   (`knowledge/`、`raw_data/`、`provenance/`、`journal/`、`INDEX.md`)存在用户指定的独立目录(默认名
   `byteworker_kb`),**绝不进 skill 仓库的 git**。数据目录路径记于 `.kbconfig`(gitignore)。
   数据目录有自己的**独立本地 git**(回滚用,永不 push),首次使用时由 skill 询问并初始化。
5. **新增并扩展 `reading` 节点类型** — 外部读物(blog/论文/wiki)与内部路线思考 / 方法论 /
   调研 / 技术白皮书的资料卡,与工作知识同图、独立成类(`knowledge/readings/`);
   外部来源新增 `source_type: web`,内部资料仍使用 `source_type: feishu_doc`。见 §0、§3、§4.2。
6. **真相源/派生不变量 + auto-link + 重建一等化** — 显式锁定数据不变量(§1.C);写节点时
   自动从 body 提及的节点 id 连边(auto-link);「重建 INDEX」提为一等操作并补灾难恢复。
   源:gbrain 架构借鉴(公开设计资料)。
7. **检索栈:INDEX 路由 + grep 全文 + agent 语义** — INDEX 增 `TL;DR` 列扩大语义面(§6);
   `search` 双路召回(扫 INDEX 做语义召回 + `grep` 做全文召回)再图遍历;**不引入向量库/DB**
   —— 个人库尺度下检索器即当前 agent/模型本身。源:gbrain 混合检索借鉴。
8. **群聊增量摄取** — 群聊是持续消息流,同一群反复摄取;`feishu_chat` raw 的 `source_window`
   结束点 = 高水位,在 INDEX「群聊摄取进度」表登记(agent 据此查首次/增量),
   `bin/pull-chat.sh --since-last` 据此自动续拉下一窗口。每窗口一个 event,实体节点跨窗口
   累积更新。见 §3、§4.3、§6、SKILL「群聊摄取补充」。
9. **定期摄取(routine digest)** — 会定期更新的源(滚动周会文档、群聊、Meego / Base / 风神保存视图)
   经用户确认后，结构化来源写各自 `sources/` profile 的 routine；无 profile 的旧来源兼容
   raw `routine` 标记。INDEX「定期摄取清单」由 profile 优先派生。「定期摄取」例程
   逐源增量 re-digest,支持手动触发与 skill-use 到期提醒。见 §3、§6、SKILL「定期摄取」。
10. **第一方观点:思路与视角章节 + 全局 context.md** — 使用者/主管/同事的主观工作思路、想法、
   意图作为第一方输入纳入考量。挂在具体 project/area 上的观点 → 节点新增「思路与视角」章节
   (带日期、带作者、只追加日志,标【主张】/【意图】,§4.6);跨主题的工作底色 → 数据目录顶层
   新增 `context.md`(使用者手维护、按 intent 加载相关章节为「透镜」,§10)。出处严标、绝不硬化为事实。
11. **person 飞书 id + digest 重点关注** — `person` 新增 frontmatter 字段 `feishu_id`(飞书英文
   id = 企业邮箱前缀,全局唯一),作 person 实体消解主键、消歧同名;同名不同 `feishu_id` =
   不同人,须经用户确认(§2、§4.1、§4.3)。digest 时:结合 `context.md` 重点关注使用者本人 /
   其项目 / 团队 / 关注的人及其指令;命中重大事故 / 指标剧变等需高亮的内容,显著记录进节点
   并在 digest 后主动提醒用户(详见 SKILL「digest」)。
12. **person id 与 `feishu_id` 解耦** — person 节点 id = 稳定 slug(同其它 6 类,姓名关键词
   kebab-case),**一经生成永不改名**;`feishu_id` 仅作 frontmatter 字段(实体消解主键、消歧
   同名)+ INDEX 人员表一列。撤销曾短暂采用的「id ≡ feishu_id」方案 —— 后者在 `feishu_id`
   初始不可知、或永久为 `?` 时,被迫走「临时拼音 slug → 改名级联」,易漏错;解耦后全库再无
   任何 node 需要改名。见 §2、§4.1、§6。
13. **定期检查以工具回执为准** — 各源由 flow 的 committed/noop 记录检查结果；Dreaming
   使用 source_checkpoints，报告使用 report-automation 完成记录。Agent 不维护额外日期文件或 journal。
14. **报告归档快照** — 当前 writer 只生成 `reports/daily/`、`reports/weekly/` 与 Dreaming
   `reports/morning/`。报告不进入 INDEX,但每条事实必须回溯到原始 evidence；同周期再次生成
   可覆盖,但保留用户手动备注。I7 已移除 Inbox writer；历史 `reports/im/` 保持只读且不参与
   新知识库初始化。见 §12、SKILL.md。
15. **新增 `thinking` 节点类型** — 用户自己的认知、直觉、假设、推演与方案草稿以自然语言
   持续更新在 `knowledge/thinkings/`；只强制最小 frontmatter，状态仅为
   `effective|inactive`。它不要求 raw、固定章节或 TL;DR，不替代 reading/decision/context。
16. **digest 幂等与 raw 不覆盖** — raw frontmatter 增加 `source_uid` / `source_revision` /
   `content_hash` / `digest_key` 等运维字段;重复摄取同一来源同一正文必须 no-op,同源新版本写
   新 raw 并更新已有主记录节点;任何情况下都不得覆盖旧 raw 正文。见 §2、§3、references/digest-core.md。
17. **个人待办已退役** — 历史 `todo.md` 留在原处。会议行动项继续随 event 保存。见 §11。
18. **飞书文档评论进入证据链** — `feishu_doc` 正文与评论独立拉取、独立 hash;raw 保留全部评论
   (含已解决)、完整回复链、作者 / 时间 / 解决状态和正文锚点。评论变化即使不改变正文 revision
   也可触发同源新版本。直属上司与用户点名特别关注人员只提高抽取 / 提醒优先级,其观点仍按
   【主张】/【意图】/【观察】呈现,不自动升级为客观事实。见 §3、
   `references/digest-comments.md`。
19. **digest 确定性事务 + payload components** — Agent继续负责语义理解、依赖范围、冲突、
   实体消解与候选正文;`bin/digest-txn.py` 固化逐组件 hash、兼容幂等、候选 schema、
   `base_sha256` 并发保护、原子写入/回滚、INDEX/journal 与精确本地 commit。新 raw 用
   `byteworker-payload-v1` 描述正文、评论、白板等实际 payload;旧 raw 只读兼容、不强制迁移。
   飞书正文内嵌白板默认随当前来源只读取结构 JSON，不抓取或分析预览图片。见 §3、
   `references/digest-transaction.md`、`references/digest-whiteboard.md`。
20. **主要来源 + 节点事实证据** — raw 正文继续不可变;精确 block/comment/message 等 locator
   写入 `provenance/<raw_id>.json` sidecar。主记录带 `primary_source` /
   `primary_source_url`;节点关键事实用持久 `[E<n>]` 映射到 anchor,查询回答再生成动态
   `[S<n>]`。历史库通过默认不执行的 audit/plan/validate/apply 流程保守回填,不自动猜测
   多来源节点。见 §3.2、§4、`references/provenance.md`。
21. **轻量批量事务 + 确定性查询入口** — 新的多来源原子 digest 使用
   `digest-batch-plan/v2`，每个 input 只引用 SourceBundle；v1 只兼容历史调用。事务仍以
   乐观基线、短时文件锁和单次本地 commit 实现,不引入数据库。
   `bin/kb-query.py` 每次运行直接扫描节点,统一输出召回覆盖、一跳图扩展和 evidence 解析；
   不保存索引、不承担语义判断。见 §3、§6、`references/digest-transaction.md`。
22. **结构化视图采用快照 + 差异 + 晋升门槛** — Meego / Base / 风神每次保存完整规范快照并为
   记录/报表建 exact anchor；`source diff` 只产可重算的
   `baseline / added / changed / left_view`，
   其中 `left_view` 不代表删除。普通记录不进入实体图，只有满足
   `references/semantic-policy.md` 中 explicit decision、dated status change、time-bounded
   event、cross-record theme 或 long-running project 的最低证据才晋升；同一视图始终更新一张
   `reading` 主记录。见 §3.1、
   `references/digest-meego.md`、`references/digest-base.md`、`references/digest-aeolus.md`。
23. **结构化 raw 记录检索** — Meego / Base / 风神的普通记录/报表由
   `kb-query source-record` 从每个 `source_uid` 的最新完整快照按稳定 ID 或模糊标题有限召回；
   Agent 不直接扫描大 raw。历史查询
   必须显式开启并返回最新性标记；检索结果携带 raw 与 exact anchor 溯源。见 §3.1、
   `references/commands.md`、`references/machine-protocol.md`。
24. **异构来源通过 Bundle/Adapter 解耦** — 新单来源 digest 使用
   `byteworker-source-bundle/v2` + `digest-plan/v2`；来源 adapter 保留 provider 自身
   transport 和 payload，只在 bundle 边界统一身份、component、coverage、anchor 和可选
   record index。plan 不复制来源或 anchors；事务核心不新增 provider 分支。
   `digest-plan/v1`、Aeolus profile v1 和既有 raw/query 解析作为迁移期兼容层保留，达到
   `docs/development/ARCHITECTURE.md` §8.3 的删除条件后再移除。
25. **person 通讯录画像随身份解析补全** — `bin/resolve-users.sh --format json` 除姓名 /
   `feishu_id` 外返回企业邮箱、当前部门路径和核验时间；新建 person 必须记录
   `directory_verified_at`，可见时同步 `enterprise_email` / `department_path`。部门是可变的
   当前目录属性：变化保留历史，空结果不清除旧值；仅明确命中已有 org 时连边。默认三列 TSV
   暂作旧调用兼容。见 §4.1、§4.2、§6 与 `references/digest-core.md`。
26. **全部 durable writer 共用一个 KB 写锁** — digest、Profile、provenance backfill、
   postflight 和非 digest mutation 都竞争 `.git/byteworker-write.lock`，锁内重验 staged/dirty/
   baseline；不同业务入口不得创建互不相见的私有锁。
27. **非 digest 写入使用 MutationPlan** — update/context/dashboard/report 不再让 Agent
   手工修改目标、INDEX、journal 或 Git；统一使用 §1.G 的 `byteworker-kb-mutation/v1`。
   thinking 复用 `update` operation 写 `knowledge/thinkings/`。
28. **冲突与语义阈值单一所有者** — 独立来源冲突默认并列并交用户裁决；只有 revision、
   supersede 或用户确认可改当前值。知识晋升、参与方推断和 IM 评分使用固定 reason/evidence/
   threshold，不以模型自由描述替代。
29. **Agent progressive disclosure 可测试** — `workflow-budget resolve` 的临时回执
   `byteworker-workflow-route/v1` 只包含所选 workflow/source/features 与 static_rule_paths/worker_prompt_paths，
   使用与 inspect 相同的 resolver，不读取业务数据、不新增持久化文件。普通 digest 以 core/flow/inline
   加完整安全语义 policy 为必读，并发、恢复、批量按 feature 补读；已有 Bundle/Plan/KB schema 不变。
   `byteworker-workflow-routes/v2` 声明独立入口的
   required/on_error/source/features/worker prompt 闭包；预算分离静态规则、动态 context、来源 packet、
   总输入与输出 token。`byteworker-workflow-budget-receipt/v1` 标记 tokenizer 或保守估算方法，超限
   返回固定压缩/路由动作而不截断 evidence；子 Agent、自动报告和 Wiki resume 不依赖隐式流程。

**schema 以本文件为准;后续扩展在此节登记。**

---

## 9. settings.md — 工作看板手动设置

`settings.md` 保存用户手动维护的长期关注和看板提醒。它位于知识库根目录，由知识库本地
Git 管理，新库可在首次维护时创建。首版格式：

```markdown
# 知识库设置

## 长期关注

| 关注项 | 绑定节点 | 关注什么 |
| --- | --- | --- |
| <名称> | <节点 id 或留空> | <备注> |

## 看板提醒

- <常驻提示>
```

工作看板由代码按需生成（同时返回结构化 JSON 与兼容 Markdown）。关注状态来自所绑定节点的摘要。「需要关注」来自手动看板提醒。
「今日进展」只读当前时区的
当日 journal，并标明它是知识库操作记录。读取过程不得写 journal 或其它业务事实；Viewer 中的关注项与提醒增删通过 `PATCH /api/dashboard` 委托 `kb_mutation.update_dashboard_settings` 执行版本化本地 Git 提交。
知识库当前没有结构化的未裁决冲突清单。日报、周报通过 `dashboard inputs` 读取关注项。

老库在 `settings.md` 尚未建立时可只读解析旧 `dashboard.md` 中的手动项。
`kb-mutate migrate-dashboard` 先验证旧格式和手动项是否可完整迁移。确认后加
`--apply`，在同一个可回滚事务内保存并复读设置，再退役旧快照。迁移前的文件在本地 Git
历史可查，派生状态不导入设置。

---

## 10. context.md — 全局工作上下文

数据目录顶层文件,与 `INDEX.md` / `settings.md` 并列。**使用者通过对话维护**的
格式化全局工作上下文 —— 语义任务按 intent 加载相关章节投影，作为 digest / search / brief /
dashboard 的「透镜」。

- **性质**:真相源、不可派生。skill 在 digest / search 等流程中**只读、绝不自动改写**;
  用户明确要求时由 agent 代为增删改(SKILL 的 `context` 子命令)—— 完全通过对话式 agent
   (Codex、OpenClaw 等)使用本 skill 的用户无法直接编辑文件,**必须靠 agent 代维护**；实际副作用
   统一由 KB mutation 执行。
- **保持简短**:它是「透镜」不是「档案」。日常通过 `byteworker-context-view/v1` 读取相关章节；
  12k 字符给 warning、24k fail closed，完整文件 mutation 上限 32 KiB，不静默截断。
- **用法**:身份表用于本人识别和交互语言选择;职责 / 重点用于 digest 相关性判断。
  看板和报告使用身份表时区。search / brief 在客观答案旁带出使用者视角,并在事实与陈述意图冲突时提示。
- **交互语言**:`我的身份` 表格使用固定行 `交互语言` 保存用户确认的持久回复语言，规范值使用
  `zh-CN` / `en` / `en-US` 等 BCP-47 标签，中文、简体中文等别名在 context view 中规范化；
  缺失或「待补充」不猜测默认语言，Agent 需用当前对话语言询问。命令名、URL 或资料原文不构成语言切换。
  旧库若在「交互与提醒偏好」写有已确认语言，先兼容遵循，用户要求维护时再迁移到身份表。
- **陈述性质分开**:“我的身份 / 我的职责范围”是用户提供的信息;“我的当前重点 / 主管方向”
  等主观内容呈现时标为“你的视角 / 用户陈述”,不把意图硬化为客观事实。
- **与「思路与视角」章节的分工**:`context.md` 是**跨主题**的工作底色;节点的「思路与视角」
  章节(§4.6)是**挂在具体 project/area 上**的观点。

**结构由模板锁定** —— 骨架见 skill 目录的
[`templates/context.md`](../../templates/context.md):固定七个
章节 `我的身份` / `我的职责范围` / `我的当前重点` / `主管方向` / `当前约束` /
`交互与提醒偏好` / `背景信息`。身份使用固定表格(姓名、别名、`feishu_id`、person 节点、时区、
交互语言);其它章节使用简短条目,变更型信息优先带日期(`- <YYYY-MM-DD> —— <一句话>`)。
首次使用、或数据目录缺 `context.md` 时,由 skill **整份复制**该模板初始化 —— 统一模板,避免各用户
写出五花八门的格式。各章节无内容则留空;`<!-- 指引 -->` 注释保留(持续引导用户、不渲染)。
用户明确维护时使用 mutation 的 `replace_section`，由 validator 保证章节名、baseline、journal、
精确 commit 和失败回滚；Agent 不直接覆盖文件。

## 11. 历史个人待办

已有 `todo.md` 保留在知识库根目录，新库无需创建。当前 CLI、启动检查、Doctor、看板、
Viewer 和报告均无需读取该文件。旧报告仍可浏览；生成新报告时忽略旧结构化输入中的
`sections.todos`。会议行动项继续作为来源事实保存在 event。原 `context.md` 章节名保留，
旧库中的交互语言设置继续兼容。

Dreaming 不再接受新的 `todo_candidate`。旧账本记录保留，可核验已有 Git 回执完成对账，
但不能领取执行。并行 digest 合并旧 shard 时校验并忽略待办候选。

## 12. reports/ — 归档报告快照

报告文件不是知识节点,不进入 `INDEX.md`,但属于用户可手改的真相源快照。当前 writer 用它们
归档某天、某周或晨间窗口的工作总结，回答“这段时间发生了什么重要事，与我和团队有什么关系，
后续该看什么”。

目录与命名:

```text
reports/
  daily/
    2026-05-25.md
  weekly/
    2026-W22.md
  morning/
    2026-06-02.md
```

- **生成来源**:
  - 自动日报 / 周报或自然语言补跑:先完整运行全部已登记且启用来源的 routine digest，再召回
    范围内 `journal/`、`raw_data/` frontmatter、`knowledge/` 节点及其 links。自动运行不受
    历史交互提醒阈值限制。
  - Dreaming morning/daily/weekly：只消费 process 已提交的普通 digest、committed Finding
    projection、coverage 与 durable KB 查询指针，不读取 spool，也不在报告 job 内重跑 digest；
    必须通过 include_report Action claim 提交。
- **展示边界**:Dreaming 的 Markdown 是 Agent 内部记录、引用审计和 KB mutation 输入，不作为
  主要用户界面；用户收到简短消息摘要，并通过自包含 HTML 查看详细版本。宿主不能预览
  HTML 时返回本地文件链接，不依赖任何宿主私有接口。
- **模板**:skill 目录 `templates/report-daily.md`、`templates/report-weekly.md`、
  `templates/report-morning.md`。
- **覆盖规则**:同一日期 / 周 / 晨间窗口再次生成可覆盖报告正文；用 mutation 的
  `replace_preserving_sections` 确定性保留旧 `## 手动补充 / 备注`。
- **排序**:章节内带时间条目按事件发生时间倒序;时间不明放末尾并标注。
- **溯源**:每个事实性条目在正文用 `[S<n>]` 绑定引用;「引用」章节(旧报告为「来源索引」)
  继续沿节点 / 报告 / journal
  追到原始 raw,列具体文档 / 妙记录屏 / 会议 / 群聊窗口、原文时间或覆盖范围、`ingested`
  收录时间、版本与 raw_id。节点 id、raw_id、journal 日期或报告路径不能单独充当原始出处;
  无来源不写事实结论。Dreaming Finding 必须沿 evidence locator 回到消息窗口；需要长期沉淀时
  重新采集并走标准 SourceBundle/DigestTxn。
- **历史兼容**:I7 前生成的 `reports/im/` 可继续存在，doctor 可只读校验其文件名与引用结构；
  当前 skill 不创建、改写、迁移或删除该目录及内容。
- **git**:报告、journal 和本地 commit 由 KB mutation 同成同败，永不 push；Agent 不手工暂存。
