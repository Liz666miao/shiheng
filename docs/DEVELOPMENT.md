# 食衡 —— 基于大语言模型的个性化菜谱推荐与营养分析微信小程序

## 开发文档

> 广州航海学院 软件工程 毕业设计  
> 学生：李梓豪 ｜ 指导教师：刘海英 教授  
> 现状更新：2026-11-21。本文区分真实实现与目标设计；产品任务要求仍见 `PRD.html`，不能用当前缺口缩减验收要求。

## 一、项目概述

面向日常烹饪与健康饮食：用户通过小程序维护档案、输入条件、获取菜谱与营养分析、记录饮食；管理员通过 Web 后台维护数据、审核草稿和查看调用记录。

### 核心原则

- **确定性优先**：营养、BMR/TDEE、硬过滤、排序与数值校验由程序完成，LLM 仅理解、抽取与表达。
- **身份由服务端绑定**：user_id、过敏原、忌口与目标不由模型或确认卡随意改写。
- **最小权限**：模型只可调用 allowlist 内的读工具；对话写入由服务端在 HC-3 确认后执行，收藏/反馈/档案由 REST 操作。
- **诚实降级**：结构、调用或校验失败返回规则/模板结果；无模型仍支持规则推荐及显式数量抽取，闲聊固定提示，不伪装 AI。
- **来源与安全提示**：推荐理由返回 `ai_generated` / `reason_source`；营养内容不作医疗建议。

架构参考 [zhishan-ai-cooking-agent](https://github.com/Wangdake00/zhishan-ai-cooking-agent)，具体实现以本仓库实际文件为准，不把参考项目能力视为本项目已完成。

## 二、技术栈与部署现状

| 层 | 当前实现 | 目标或限制 |
| --- | --- | --- |
| 后端 | Python 3.11+、FastAPI、Pydantic 2 | 依赖范围见 `backend/requirements.txt`，无 `uv.lock` |
| ORM/数据库 | SQLAlchemy 2 async + asyncpg；默认 PostgreSQL，Alembic 两版迁移 | 显式 SQLite/aiosqlite 仅旧预览及离线测试；真实 PG 迁移未验收 |
| 智能体 | LangGraph StateGraph 嵌套子图、interrupt/Command、InMemorySaver | 检查点仅内存；会话锁仅单进程 |
| 检索 | bge-m3 HTTP（1024 维）、pgvector 持久化/余弦 SQL、标签/规则、RRF | 无内存向量缓存；真实查询/模型效果未验收，无本地模型或独立 reranker |
| LLM | 豆包 OpenAI 兼容 HTTP 接口 | 模型名由配置指定；本轮未做真实模型效果验收 |
| 用户认证 | HMAC 签名自定义令牌、微信 code 换 openid | 非标准 JWT，`JWT_*` 仅沿用配置命名 |
| 内容安全 | 本地规则与微信接口适配 | openid → msgSecCheck 链路未完整，不能宣称微信安全验收完成 |
| 小程序 | Taro 4、React 18、TypeScript、SCSS | H5/微信构建脚本已存在；SSE/微信流式未完成 |
| 后台 | `admin/index.html` 原生 HTML/JS 单页 | 非 Vue 管理后台；无构建步骤 |
| 日志/依赖 | loguru、pip + requirements.txt | 日志隐私保留与依赖锁定待完善 |
| 部署/缓存 | 本机三进程预览；新增仅 PG 的 Compose、Alembic | Compose 尚未运行，非全套部署；Redis 未接入 |

认证边界：仅微信未配置且缺少 Authorization 时允许共享 `local` 开发身份。配置微信后无效 code 返回 401，微信服务异常返回 502，不回退 local；无效、失效或格式错误的 Authorization 返回 401。共享开发身份不是生产多用户方案。

## 三、实际目录结构

以下只列真实路径，不以规划目录冒充实现：

```text
shiheng/
├── backend/
│   ├── app/
│   │   ├── main.py                  入口、生命周期与路由
│   │   ├── core/config.py           Pydantic Settings
│   │   ├── common/logger.py
│   │   ├── api/deps.py              公共用户鉴权
│   │   ├── api/v1/
│   │   │   ├── agent.py             chat/resume/sessions
│   │   │   ├── auth.py
│   │   │   ├── recipes.py / recommend.py / energy.py
│   │   │   ├── profile.py / diary.py / favorites.py
│   │   │   ├── kitchen.py           食材找菜、文本分析与确认
│   │   │   └── admin.py             后台接口
│   │   ├── agents/
│   │   │   ├── orchestrator.py      编排、校验、会话边界
│   │   │   ├── flows.py             推荐/食材/营养/记录流程
│   │   │   ├── tools.py             工具注册与调用
│   │   │   ├── generate.py          需求/食谱抽取、理由与解读
│   │   │   ├── state.py / errors.py 状态与边界异常
│   │   │   └── recipe_agent.py      旧推荐流程
│   │   ├── services/
│   │   │   ├── recipe.py / embedding.py   检索、排序、嵌入
│   │   │   ├── nutrition.py / energy.py / targets.py
│   │   │   ├── normalize.py / matcher.py / cookware.py / hard_filter.py
│   │   │   ├── auth.py / profile.py / diary.py
│   │   │   ├── safety.py / verify.py / content_security.py
│   │   │   └── config_store.py / trace.py / evaluation.py
│   │   ├── schemas/                 请求响应模型；含 admin.py、kitchen.py
│   │   ├── db/database.py           PG 启动只读检查；显式 SQLite 兼容初始化
│   │   ├── db/models.py             12 张 ORM 表，含 RecipeEmbedding
│   │   ├── external/llm.py          豆包 HTTP 客户端
│   │   └── data/                    静态食材/菜谱种子（不是运行知识库）
│   ├── tests/                      离线回归、显式启用的 PG 集成测试
│   ├── scripts/seed_data.py         增量导入，不自动 embedding
│   ├── scripts/index_recipes.py     --status 只读；正常批量回填
│   ├── alembic.ini
│   ├── migrations/env.py
│   ├── migrations/versions/        0001_initial.py / 0002_recipe_vectors.py
│   └── requirements.txt
├── compose.yaml                    仅独立 pgvector PostgreSQL 服务
├── miniprogram/src/                pages、styles、services、utils、assets
├── admin/index.html
├── docs/DEVELOPMENT.md
├── docs/PRD.html
├── PROJECT_BRIEF.md
└── README.md
```

不存在 `agents/nodes/`、`agents/tools/`、`app/rag/` 或独立 external 微信/嵌入模块；Alembic 实际位于 `backend/migrations/`。后台 schema 在 `schemas/admin.py`（含补建请求），文本确认模型在 `schemas/kitchen.py`。

## 四、当前架构与目标设计

### 4.1 当前源码调用链（非部署证明）

```text
Taro 小程序 / HTML 后台
  → FastAPI REST：用户/管理员鉴权、Pydantic 校验
  → 确定性业务服务 ↔ LangGraph 编排器与嵌套子图
  → PostgreSQL 业务表 + recipe_embeddings / pgvector
  → 按需调用豆包、bge-m3 HTTP；失败返回规则/模板结果
  执行检查点仍在内存，会话锁仍为单进程
```

- 检索逻辑在 `recipe.py` 与 `embedding.py`；硬过滤允许集合内按 pgvector 余弦 SQL 召回，再与标签/规则 RRF 融合；不在读取时补建向量，无内存向量缓存。
- `ChatSession` 持久化会话索引，不等于持久化 LangGraph 消息和中断状态；服务重启会失去 `InMemorySaver` 中的执行检查点。
- LLM 客户端延迟创建、退出关闭；嵌入 HTTP 调用校验响应并处理失败。显式 SQLite 路径仅规则预览/离线兼容。
- **运行现状**：本机未发现 Docker/PG 命令或服务环境。8000/10086/10087 仍是旧版后端临时 SQLite（185 食材/139 菜谱），未热重启或切库；新版隔离测试 8020/10088 也接独立临时 SQLite，ready=0、pending=139、configured=false，不是 PG 预览。真实 PG/模型未验收。

### 4.2 目标架构（未全部实现）

PG/pgvector、Alembic 与数据库 Compose 已有代码；还需真实迁移、查询与模型效果验收，不能称任务书全部完成。Redis 限流缓存、持久化 checkpointer、多进程并发、微信完整内容安全、流式输出、提示词版本及全套 Docker/Nginx/HTTPS 生产部署仍待办。

## 五、数据库现状与迁移边界

### 5.1 实际 ORM 表（`app/db/models.py`）

| 表 | 用途/关键字段 |
| --- | --- |
| recipes | 名称、分类、菜系、tags、steps、servings、cookware、image_url、description、knowledge_version |
| recipe_embeddings | recipe_id 主键/级联外键；recipe_version、model_key、content_hash、document、embedding Vector(1024)、updated_at；PG HNSW 余弦索引 |
| ingredients | 名称/别名、每 100 g 营养、可食部、过敏原、来源；未知营养可为空 |
| recipe_ingredients | recipe_id、ingredient_id、amount、unit |
| user_profiles | user_id、身体参数、目标、过敏忌口、厨具、安全标记、HC-4 状态 |
| meal_logs | user_id、log_date、餐次、recipe_id/food_name、克数/份数、nutrition_json、idem_key |
| recipe_feedback | user_id + recipe_id 唯一；收藏、不喜欢、做过、评分 |
| call_logs | user_id、session_id、trace_id、意图/工具、耗时/token、输入输出、详情与错误 |
| review_items | kind/action、target_id、payload、warnings、审核状态 |
| audit_logs | 操作者、动作、目标、详情、时间 |
| system_configs | 配置键值与更新时间 |
| chat_sessions | user_id、session_id、标题、摘要与时间；仅会话索引 |

共 12 张 ORM 表；PG 另有 Alembic 维护的 `alembic_version`。没有独立 `users`、`admin_users`、`prompts`、`user_preferences` 表；向量在 `recipe_embeddings.embedding`，不是 `recipes.embedding`。新日记写入营养快照和原菜名，旧记录不代表已批量回填；幂等键由服务层按用户隔离。

### 5.2 迁移与向量存储（代码已实现，真实环境待验收）

- `alembic.ini` + `migrations/env.py` 使用 asyncpg，仅允许 `postgresql+asyncpg`。`0001_initial` 固定原 11 张表，不导入未来 ORM；`0002_recipe_vectors` 安装 `vector` 扩展、添加 `recipes.knowledge_version`、独立向量表与 HNSW `vector_cosine_ops` 索引。迁移须显式执行。
- PG `init_db()` **只读检查** Alembic 版本恰为 `0002_recipe_vectors` 且存在 `vector` 扩展，不在启动时 `create_all`、迁移或安装扩展。只有显式 SQLite 保留 `create_all`/轻量补列，其向量列是离线兼容 JSON，不能据此宣称 pgvector 已运行。
- 新增 asyncpg、pgvector、alembic 依赖；首次档案创建按 PG/SQLite 方言使用冲突忽略并重查，不提交/回滚调用方其他修改。驱动与兼容代码已落地，不等于真实 PG 验收。
- 本次未迁移原业务库或自动搬用户档案。切库前仍须独立备份、制定数据迁移与 ID/关联映射、逐项校验档案/日记等并验证恢复；**修改 DATABASE_URL、跑 Alembic/seed 都不能替代数据迁移**。

### 5.3 知识如何保存，是否属于 RAG

RAG 是“检索外部知识，再把检索结果作为生成依据”的流程，不是文件格式或某种数据库，也不是把数据训练进模型。任务书要求 bge-m3、PostgreSQL + pgvector，营养、安全过滤与排序仍由程序完成；本轮补齐相关知识库代码，不能据此宣称全部任务书或真实效果验收完成。

- **种子与运行知识分开**：`app/data/ingredients.json`、`recipes.json` 只是初始化/增量导入来源。运行时读取数据库 `ingredients`、`recipes`、`recipe_ingredients` 及 `recipe_embeddings`，后台审核也维护数据库；改 JSON 不会自动更新运行库，重复 seed 不覆盖同名旧条目，也不自动调用 embedding。
- **文档与向量**：`document_for()` 将菜名、分类、菜系、标签、描述、时长、份数、厨具、食材名称/别名/用量/单位及步骤序列化为稳定文档；不把营养计算交给向量或 LLM。远程 bge-m3 返回须通过数量、index 唯一/范围、1024 维、有限值与非零有限范数校验，再归一化。独立表保存 document/content_hash/model_key/recipe_version；model_key 纳入模型名、服务地址、文档版本和维度，无内存向量缓存。
- **只读召回**：`search_scored` 先硬过滤，再把允许菜谱 ID 与当前文档哈希交给 pgvector SQL；同时限定当前模型与 `Recipe.knowledge_version`，按余弦距离排序后与标签/规则做 RRF 融合。读取不即时索引；未配置、无有效向量或失败走规则。SQL 使用 savepoint，向量查询失败回退时不破坏外层事务。
- **审核一致性**：菜谱审核落库与旧向量删除、版本递增在同一事务；食材审核更新会影响全部引用菜谱，菜谱删除同事务删除向量。审核提交后仅 PG 且嵌入已配置时尝试回填最多 16 条，失败不撤销已批准内容，保留规则可读与待索引状态；写回前加锁复核版本，防止旧请求覆盖新版。草稿/驳回不索引，模型不得触发审核、补建等管理写操作。
- **补建入口**：后台“向量知识库”显示 backend/configured/total/ready/pending 与模型维度，按钮确认发送内容及调用费用后每次最多补建 16 条；`GET /api/v1/admin/knowledge`、`POST /api/v1/admin/knowledge/reindex` 均需管理员令牌。CLI `--status` 只读、正常模式批量回填，仅允许 PG；API/CLI 批量上限 32，默认 16。
- **生成链**：`agents/flows.py` 的 `a1_search → a1_nutrition → a1_reasons` 将召回菜谱及程序营养交给 `generate_reasons`，只基于结构化字段表达理由并校验数值/单位。这是结构化菜谱 RAG，不要求必须先做 PDF 分块。
- **实现与运行分开**：之前的内存向量/SQLite 是历史架构（第七节保留原记录）。新 PG 实现尚未在真实数据库运行；当前旧预览及新版隔离 SQLite 测试均无真实向量/模型调用。PG 迁移、余弦查询、审核回填事务的真实验收、真实 bge/LLM 对照与消融仍待完成。

## 六、智能体设计编号与实现边界

以下编号保留任务分工，不代表每个编号都对应独立文件或已实现的 Agent。

| 编号 | 设计职责 | 当前落点/边界 |
| --- | --- | --- |
| A0 | 编排、意图、安全、汇总 | orchestrator.py |
| A1 | 推荐理解、召回、理由 | flows.py + generate.py + 确定性服务 |
| A2 | 食材标准化、覆盖度、缺料 | flows.py + normalize/matcher |
| A3 | 营养抽取、计算、对比、解读 | flows.py + 营养服务；模型不负责计算 |
| A4 | 对话与上下文 | 编排器内实现，不是独立目录 |
| A5 | 数值、单位与安全复核 | 编排器、generate.py、verify.py |
| A6 | 管理员标准化/标签建议 | 目标功能，未实现独立助手 |

### 6.1 工具职责（任务编号对照）

| 编号 | 设计工具 | 边界 |
| --- | --- | --- |
| T-01 | get_profile_tags | 服务端脱敏档案 |
| T-02 | parse_requirement | 结构校验，规则兜底 |
| T-03 | search_recipes | 硬过滤、pgvector 只读召回与规则/RRF 排序；真实 PG 待验收 |
| T-04 | match_by_ingredients | 食材覆盖度匹配 |
| T-05 | normalize_ingredients | 服务器名称/别名映射、单位换算 |
| T-06 | calc_recipe_nutrition | 确定性菜谱营养 |
| T-07 | calc_meal_nutrition | 一餐/一日汇总 |
| T-08 | compare_with_targets | 与可用目标对比 |
| T-09 | get_diary | 本人日记 |
| T-10 | log_meal | 仅服务端确认后执行，模型不能直接调用 |
| T-11 | verify_numbers | 工具数值白名单；另核对单位混淆 |
| T-12 | suggest_substitutes | 仅有规则建议，不等于完整替换规划 |
| T-13 | health_check | 确定性健康规则 |
| T-14 | ask_user | 中断交互 |
| T-15 | REST 收藏/反馈/档案 | 前端明确操作，不交给模型写 |
| T-16 | content_security_check | 本地规则/微信适配，微信链路待补 |
| T-17 | recognize_food_image | 可选目标，未实现 |

注册表不等于模型暴露工具全集；模型调用还受 allowlist 与步数上限限制。

### 6.2 人在回路

| 编号 | 当前行为/目标 |
| --- | --- |
| HC-1 | 澄清可跳过，保留约束继续 |
| HC-2 | 可改名称、克数、份数或取消；服务器重新映射、确认后计算 |
| HC-3 | 仅能改已授权条目的数量/餐次，不能换食物；确认才写入，取消不写 |
| HC-4 | 安全目标下限确认或通用浏览，不提供绕过 |
| HC-5 | 数据草稿审核；通过前重验目标及引用，非阻断告警显式确认 |
| HC-6 | 用户投稿审核，可选目标 |
| HC-7 | 标准化映射建议审核，可选目标 |
| HC-8 | 提示词/阈值 diff + 回归确认是目标；现有配置审计不等于版本回滚 |

### 6.3 本轮会话、校验与写入加固

- 每轮清理工具轨迹、营养、卡片、校验和安全状态；仅保留有限对话历史及条件，避免跨轮残留。
- 服务端验证会话归属；同会话由单进程锁串行，不能声称多进程安全。
- 每轮新 `trace_id`，中断恢复保留；以其生成记餐幂等键，写入按用户隔离。对话记餐固定在该轮服务器日期，客户端不能改日期。
- Pydantic 校验模型需求/食谱结构；数值只引用本轮工具白名单，禁止单位偷换。失败走确定性模板改写后再校验，**不是再次调用模型**。
- 注销删除当前用户数据库数据与内存 checkpoints；生产日志的脱敏、保留时限与清理仍需制定和验证。

## 七、2026-11-21 开发记录与验证

### PostgreSQL / pgvector 知识库补记

- 修改前备份 `D:/shiheng-before-pgvector-20261121-161018.zip`：144 个源码/文档文件 + 3 个一致性数据库快照，共 147 项 SHA-256/ZIP CRC 通过；是当时当前版本而非最初原版。不含 .env，含数据库数据，仅本机保管。
- 本轮实现范围为第五节的知识库代码、管理员状态/补建、asyncpg 默认配置、Alembic 与仅数据库 Compose。未声称 Redis、持久化检查点、微信/SSE、全套生产部署或全部任务书完成。
- **已确认**：离线生成并检查 PG 迁移 SQL、ORM DDL、密码 URL 编码通过；原有 **372 项再次通过，13 条 LangSmith 警告，32.85 s**。这些不需要真实 PG，不是数据库迁移或向量查询实测。
- **待补**：新增知识库专项测试及浏览器仍在进行，最终总数/走查范围待主流程完成后补记；真实 PG 集成测试缺少显式专用 URL 时 skip，不能算通过。真实 PG 迁移、pgvector 查询和 bge-m3/LLM 均未实际验收。
- 本机未发现 Docker/PG 命令或服务环境，未安装/运行 Docker；新依赖仅安装在临时测试目录，未更新用户全局 Python。旧预览未热重启/切库；新版隔离 SQLite 状态见 §4.1。未改原业务库、原 .env 或模型密钥，未自动搬迁用户档案。

以下条目为此前各批次历史记录，保留 311/348/372 与原耗时、SQLite/内存架构描述，不作为本轮 PG 验收。

### 已确认功能变更

- 对话状态/归属/锁、trace 幂等、HC-1/2/3、日期与注销边界见上节；LLM 延迟连接/关闭与异常降级已补。
- 推荐与反馈按 user_id 隔离；理由经过校验并返回 `ai_generated` / `reason_source`。
- 食材只信服务器名称/别名映射，未识别或忽略质量仍在覆盖率分母；未知营养为 None，不当 0；低覆盖率不参与营养贴合评分，零值比率正确计算。
- 新日记保存营养快照与原菜名；厨具过滤要求用户厨具完整包含菜谱所需集合，而非仅有交集。
- HTML 后台可完整编辑步骤、图片、描述、厨具；当前值/待审草稿并列对比，批准前重验目标和食材引用。非阻断告警需 `ack_warnings`，能量与 `4P+4C+9F` 偏差超过 15% 告警。
- 后台、文本确认 schema 与公共用户鉴权已拆分；没有把管理后台改成 Vue。新增注释集中在权限、事务、幂等、覆盖率等不易直观理解的约束，不重复描述代码。
- 口语记餐保留明确克数/份数，服务端按名称和别名精确查找，未知菜名不误用旧卡片；无数量食材的默认克数明确标注估算。
- 首次档案创建用 SQLite `ON CONFLICT DO NOTHING` 后重查；不擅自提交/回滚调用方事务，双独立连接覆盖并发唯一行、用户隔离、已有修改保留。
- 首页/聊天统一视觉与加载、错误、空态，聊天缓存/草稿和显示偏好抽为独立模块；请求互斥、防旧响应覆盖、失败重试、HC-2 修改/取消、HC-3 食物只读。本机聊天历史不等于服务端检查点持久化。
- 修复手机输入框被按钮挤窄、空餐盘显示及每份/当日标签；未知营养不显示成零，热量隐藏跨页同步。规则/模型输出按来源标识，隐私页说明实际服务端与模型数据流。

### 验证口径

2026-11-21 食材与菜谱扩充前，在 Python 3.14 下完整执行 `python -m pytest tests/ -q`：**311 passed**，另有 13 条 LangSmith 弃用警告。验收与厨具测试使用 `tmp_path` SQLite、静态 157 食材/55 菜谱，禁止外网、`.env` 和业务数据库，不需先初始化本地业务库。

`npm run typecheck`、`build:h5`、`build:weapp` 通过；构建使用临时输出路径，不覆盖 dev server 产物。H5 包体积超过 Webpack 建议阈值，并有 `[hash]` 弃用提示，未把告警视为构建失败，也未宣称性能优化完成。

浏览器连接临时 SQLite、关闭模型密钥的独立后端，以手机宽度检查十个页面。实际操作覆盖推荐、菜谱规则解读、食材匹配/未知食材空态、文本分析错误克数与修正计算、跨页隐藏热量、HC-1 跳过、HC-2 编辑计算/取消、HC-3 取消；未出现横向溢出、未捕获异常或失败接口。首次走查发现的并发建档 500 与聊天输入框宽度问题已修复复测。

后台浏览器仅验证概览、列表及步骤/描述/厨具等完整编辑表单；“提交审核”被工具权限拦截后未重试或换工具绕过，审核/写入由隔离接口回归覆盖。没有宣称全部写入按钮通过浏览器验收。规则/模拟模型回归不能代替真实 LLM 独立评测，微信真机/合法域名也未验证；本轮未动用户业务数据库。

2026-11-15、2026-11-20 的开发日志与当时验证结果保留在 README，作为历史，不作为本轮完整验收依据。

### 预览故障恢复补记（2026-11-21）

用户浏览器报日记分块 `ChunkLoadError` 时，10086 已因测试收尾被停止；恢复服务并强刷后正常，不将测试通过当作交付可访问保证。修复前保存 `D:\shiheng-current-source-20261121-151554.zip`，143 个源码/文档文件逐项 SHA-256 校验通过；这是当前状态快照，不是最初修改前版本，不含密钥、依赖、构建产物或业务数据库。

仅调整启动与 H5 开发配置：开发输出独立、JS 分块稳定命名、禁缓存；启动脚本识别真实 Python、只读依赖检查、端口保护、等待 HTTP 就绪。`--check` 在本机通过；未为测试启动脚本访问原业务库。复跑后端 311 项、前端类型/H5/微信构建、手机宽度十页面和确认取消流程通过，原有告警保留。

本次交付不再主动关闭预览，但运行中的后端使用独立临时库且外部模型关闭，不能把演示记录当成原业务数据；原库未改动。切回正常配置前应确认并关闭测试服务，再运行启动脚本；脚本不会替换已占用端口的进程。

### 地方食材扩充与数据口径（2026-11-21）

扩充前备份为 `D:\shiheng-before-catalog-20261121-152813.zip`：143 个源码/文档文件和 3 个 SQLite 一致性快照（两个原数据库及当前临时预览库），共 146 项文件逐项 SHA-256 与 ZIP CRC 通过；数据库快照 `integrity_check` 为 ok。原数据库通过 `mode=ro` 在线备份，原文件 SHA-256 未变。备份不含 `.env`、密钥、依赖或构建产物；含数据库数据，应仅本机保管。这是本次扩库前状态，不是最初修改前原版。

食材种子从 157 增至 **185**，新增 28 种、77 个别名；保留前 157 条原数据。新增范围为甘蔗、茨菇、荸荠、茭白、菱角、沙葛、粉葛、佛手瓜、藕带、芥蓝、儿菜、红菜苔、菜心、鱼腥草、木耳菜、豌豆苗、冰菜、鲜百合、芡实、莲子、姬松茸、茶树菇、海鲜菇、杏鲍菇、芥菜、荠菜、香椿、紫苏。

菜谱种子从 55 增至 **91**，新增 **36** 道完整家庭做法，包含食材克数、份数、步骤和耗时；全部 28 种新食材各有对应主料菜。甘蔗有羊肉汤、马蹄水、排骨汤，茨菇有烧肉、清炒、焖鸡；另补白萝卜炖羊肉、洋葱炒羊肉等。原 55 道菜内容保持不变；新增做法是家庭烹饪示例，未做成菜称重/实验室测定，也不宣称正宗地域配方。实际预览仅增量导入已备份的临时 SQLite，原业务库未写入。

- 茨菇支持慈姑/慈菇/茨菰，荸荠支持马蹄，鱼腥草支持折耳根，沙葛支持豆薯/凉薯；不把药用山慈菇当作食用茨菇，不把沙葛与粉葛、藕带与莲藕、干货与鲜品混为一项。未收录名称仍显示未识别，不让模型猜配料。
- 新食材按去皮、去壳或去老根后的**投料净重**录入，`edible_rate=1` 仅表示无需再次扣皮；干芡实、莲子、姬松茸、茶树菇记录泡发前干重。甘蔗段是投料重量，不代表喝汤时吞入整个蔗段。
- 24 种新食材的六项营养暂空，来源写明待核验；4 种仅填入本次从中国疾控营养与健康所公开查询平台核对的字段（下表），缺失的纤维仍为 `null`。不是直接查阅《第6版》，也不冒称全部营养完整；已有 157 条来源标记不代表本次重新核验。

| 食材 / 公开来源（2026-11-21 核对） | 原能量 kJ → kcal | 蛋白/脂肪/碳水 g | 钠 mg | 纤维 |
| --- | --- | --- | --- | --- |
| [慈菇（鲜）](https://nlc.chinanutri.cn/fq/foodinfo/513.html) | 411 → 98.2 | 4.6 / 0.2 / 19.9 | 39.1 | 未提供 |
| [荸荠（鲜）](https://nlc.chinanutri.cn/fq/foodinfo/520.html) | 259 → 61.9 | 1.2 / 0.2 / 14.2 | 15.7 | 未提供 |
| [茭白（鲜）](https://nlc.chinanutri.cn/fq/foodinfo/519.html) | 111 → 26.5 | 1.2 / 0.2 / 5.9 | 5.8 | 未提供 |
| [菱角（老、鲜）](https://nlc.chinanutri.cn/fq/foodinfo/515.html) | 429 → 102.5 | 4.5 / 0.1 / 21.4 | 5.8 | 未提供 |

表中均为每 100 g 可食部，kcal = kJ ÷ 4.184 后保留一位小数；页面的食部率用于整料毛重，本批已用净重，不能再重复乘一次。公开平台声明未经许可不得商用，本项目仅作毕业设计非商用引用；商业发布前须取得许可或换为合规授权数据。

甘蔗汤/水做法明确去渣、不食用蔗渣，霉变、红芯、异味的甘蔗整根弃用；**没有可靠家庭浸出率，不能拿甘蔗汁数据替代煮汤，也不能把未知溶出糖当零热量**。营养界面沿用缺失警告和覆盖率，数值仅为已知成分小计，不是完整成菜实测结果；新菜不凭不完整小计贴低糖/低热量标签。

导入脚本取消对已有菜谱厨具的重算，保留同名条目的内容与 ID；本批食材和菜谱同一事务提交，任何缺失引用都报错回滚，不再跳过配料偷偷导入。重复执行只补新名称，**不自动覆盖旧别名或旧营养**；后续补全已导入的待核验数据需走明确审核更新，不能靠重复 seed 或 `--force` 更新业务库。

扩充后验证：新增 `tests/test_catalog_regressions.py` 的 37 项回归，覆盖 28 种名称及全部别名、每种新食材有配套菜、未知/近名拒绝、营养缺失与 kJ 换算、过敏原/纯素/厨具/耗时过滤、重复增量导入保留管理员编辑及档案/日记/收藏、缺失引用整批回滚。最终完整后端 **348 passed，13 warnings，18.08 s**；警告仍为 LangSmith 的 Python 3.14 弃用提示，测试不读取 `.env`、不调用外部模型、不连接业务库。

手机宽度浏览器实测 `羊肉、牛肉、甘蔗` 首条为甘蔗羊肉汤，详情含去渣/糖分未知和营养缺失提示；茨菇/慈姑/慈菇/茨菰均能找菜，竹蔗/马蹄匹配甘蔗马蹄水。山慈菇保持未识别，真实与未知食材混合时仍保留可匹配菜及警告；慈姑 100 g、1 份确认得到 98.2 kcal，部分营养仍显示覆盖不足。未捕获异常或失败接口；实际导入前后临时库用户表内容一致，原业务库文件哈希一致。此次未修改前端源码或重跑前端构建，之前构建结果仅属前次验证；外部模型及微信真机仍未验收。8000/10086/10087 预览保留运行，不切换原业务库。

### 原有食材菜谱补充（2026-11-21）

修改前保存 `D:\shiheng-before-more-recipes-20261121-154919.zip`，包含 144 个源码/文档文件及 3 个 SQLite 一致性快照；147 项 SHA-256/ZIP CRC 校验通过，原业务库只读备份后哈希未变，不含 `.env`，数据库备份仅本机保管。临时快照首次清理遇到 Windows 文件占用，修正为显式关闭 SQLite 连接后重新完成备份；没有删除或强制解锁业务数据库。

仅追加 **48 道**原有食材菜谱，当前静态种子 **185 食材 / 139 菜谱**。新增使用前 157 种中的 88 种，原食材在菜谱中的覆盖从 72 增至 120，48 种原先零引用条目首次有菜谱（含调料八角，不把它们都称为主料）；原 91 道菜对象/内容和完整食材文件保持不变。家庭做法为本次整理编写的示例，不宣称来自权威菜谱出版物、经过试做或成菜实验室测定。

- 常见搭配补充鸡胸肉炒西葫芦、香菇蒸鸡胸肉、西兰花炒鸡胸肉、番茄/芹菜炒牛肉、荷兰豆炒虾仁、番茄炖豆腐。
- 零覆盖食材新增草鱼、鳕鱼、大黄花鱼、鱿鱼、扇贝、蛤蜊、河蟹、鸭肉、猪肝、猪蹄、鸡爪、四季豆、丝瓜、竹笋、秋葵、腐竹、豆腐皮等配套菜；增加杂粮粥、米粉、年糕、馒头、三明治和水果酸奶搭配。
- 干面/米粉/黑米/豆类/腐竹/豆腐皮/木耳/银耳/粉丝按干重，干制豆腐皮不当鲜千张；浸泡放冷藏、总耗时计入筛选，不把需数小时泡豆的菜标成快手。禽肉和猪肝注明充分熟透，豆类和竹笋先充分煮熟，木耳/银耳变质弃用。
- 本批沿用旧食材食部率：例如鸡蛋带壳计重、草鱼处理前整重；食部率为 1 的带骨/壳食材限定去骨去壳可食净料。营养是原料估算，卤汁弃去、熟蟹肉与原料状态差异、烹调损耗仍有误差；没有重新核实所有旧营养数据。旧库毛豆缺少 soy 标记仍待修正，本批不新增毛豆菜，不能宣称全部过敏原元数据已核验。
- 新菜显式填写实际厨具，不依赖菜名推断；番茄炖豆腐用炒锅、银耳雪梨羹用炖锅、蒸鱼用蒸锅，焯水与炒菜共用同一锅时说明顺序。

增量导入只连接已备份的临时预览库，不加载 `.env`、不调用外部模型；导入前后旧食材/菜谱/关联行 ID 和内容逐行一致，档案/日记/收藏/会话/审核/配置表内容不变，两个原业务库文件哈希未变。任务书/RAG 核对见 §5.3，本批扩充的是结构化知识内容，不是完成 PostgreSQL/pgvector 迁移。

本批新增 24 项回归（目录测试共 61 项），完整后端 **372 passed，13 warnings，31.68 s**；警告仍为 LangSmith 在 Python 3.14 的弃用提示。手机宽度浏览器验证鸡胸肉/西葫芦、牛肉/芹菜、鳕鱼、四季豆、腐竹/木耳、馒头/鸡蛋、银耳/梨匹配，查看银耳雪梨羹详情，确认 60 分钟排除长时间泡豆菜、未知项与已知项可同时展示，并复测甘蔗与茨菇别名和营养缺失边界；无横向溢出、未捕获异常或失败接口。本批未改前端源码或重跑构建；未调用真实模型或验证微信真机，预览继续运行。

## 八、后续路线（尚未完成）

1. SSE/微信流式输出、真机联调、合法域名与隐私授权；补齐 openid → msgSecCheck 链路及失败验证。
2. 持久化 checkpointer、多进程会话锁；PG/pgvector 真实迁移/查询验收及原库数据迁移校验；真正 Redis 限流/缓存。
3. 提示词版本/diff/回滚、真实 LLM 独立评测、检索消融与人工抽检；CSV 导入等后台缺口。
4. 照片识别为可选项；A6/HC-6/HC-7 等按任务优先级推进。
5. 生产部署、HTTPS、默认/已暴露密钥更换、日志隐私与保留清理策略、备份恢复。后台技术栈与任务书条件的差异需在论文中说明。

## 九、环境配置与可用命令

### 9.1 配置定义

以 `backend/app/core/config.py` 和 `.env.example` 为配置入口；不要在文档、截图或前端中写真实密钥。本文未读取运行中的 `.env`。

| 配置 | 说明 |
| --- | --- |
| DATABASE_URL | 默认 `postgresql+asyncpg://shiheng@127.0.0.1:55432/shiheng`，无默认密码；已有 .env 可覆盖，运行前确认目标 |
| POSTGRES_PASSWORD | 根目录 Compose 必需的调用方环境变量，无默认值；不是后端自动拼接 URL 的配置 |
| DOUBAO_API_KEY / DOUBAO_BASE_URL / DOUBAO_MODEL | 豆包接口与模型 |
| SILICONFLOW_API_KEY / EMBEDDING_MODEL / EMBEDDING_BASE_URL | 远程嵌入默认 BAAI/bge-m3（1024 维）；模型/地址变化使旧 model_key 失效，需显式回填 |
| WECHAT_APPID / WECHAT_SECRET | 微信换码；完整内容安全仍需 openid 链路 |
| JWT_SECRET_KEY / JWT_EXPIRE_DAYS | 自定义 HMAC 令牌签名与期限，非标准 JWT |
| ADMIN_TOKEN / CORS_ORIGINS | 后台令牌、允许来源 |
| REDIS_HOST / REDIS_PORT | 预留字段，不代表已集成 Redis |

### 9.2 本机启动（PowerShell）

以下是尚未在本机执行的 PG 启动指引。先准备**独立** PostgreSQL；若需安装/启用 Docker，先取得用户批准。根目录 Compose 仅使用 `pgvector/pgvector:0.8.2-pg17` 数据库服务，绑定 `127.0.0.1:55432`，卷为 `shiheng_knowledge_local_pg17_data`，不是生产全套部署。

```powershell
Set-Location D:\shiheng
$credential = Get-Credential -UserName shiheng -Message '设置独立开发库密码，用户名保持 shiheng'
$env:POSTGRES_PASSWORD = $credential.GetNetworkCredential().Password
docker compose up -d postgres
docker compose ps postgres
```

确认 healthy 后在**同一终端**继续，每步成功后再执行下一步；失败先排查。密码勿输出或粘贴日志，已有卷须用原密码，改环境变量不会重设密码，不通过删卷解决问题。首次迁移账号须有安装 vector 扩展权限。

```powershell
Set-Location D:\shiheng\backend
python -m pip install -r requirements.txt
# 仅首次复制；已有 .env 不覆盖
if (!(Test-Path .env)) { Copy-Item .env.example .env }
$env:DATABASE_URL = "postgresql+asyncpg://shiheng:$([uri]::EscapeDataString($env:POSTGRES_PASSWORD))@127.0.0.1:55432/shiheng"
python -m alembic upgrade head
python -m scripts.seed_data
python -m scripts.index_recipes --status
# 先配好后端 SILICONFLOW_API_KEY，确认发送菜谱内容及调用费用
python -m scripts.index_recipes
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`--status` 只读、不调用模型；正常回填默认每批 16 条，循环至完成或遇失败/版本变化，`--batch-size` 支持 1..32；索引命令拒绝 SQLite。未配置嵌入也可先运行规则服务，不应执行回填或声称向量已就绪。种子只增量新名称、不覆盖 ID/营养/别名/后台编辑，缺失引用整批回滚，**不自动 embedding**。PG 禁用 `--force`；该选项仅允许明确可废弃的 SQLite 测试库，会删除全部业务表，正常启动/扩容禁止使用。

本轮未安装用户全局依赖，实际 Python 环境仍需安装 requirements。原业务库切换须另行备份迁移和关联/用户数据校验；以上只初始化独立库，不搬档案、日记或旧审核内容。不要覆盖原 .env，也不要把改 URL 当成完成迁移。确认目标进程/端口后再启动，不能把旧预览当成新版 PG。

以下前端/后台命令分别从项目根目录新开终端执行：

```powershell
cd miniprogram
npm install --legacy-peer-deps
npm run dev:h5
# 按需执行：npm run typecheck / npm run build:h5 / npm run build:weapp
```

```powershell
python -m http.server 10087 --bind 127.0.0.1 --directory admin
```

H5 为 `http://127.0.0.1:10086`，后台为 `http://127.0.0.1:10087`，API 文档为 `http://127.0.0.1:8000/docs`。`启动.bat` 检查 Python/uvicorn 与 Node/Taro 依赖，跳过 WindowsApps 占位程序及已占用端口，等待三个 HTTP 服务就绪后再打开页面；`--check` 只做依赖检查，不启动或连接业务库。默认后台令牌只供本机开发，对外部署必须更换。

H5 开发输出默认 `miniprogram/dist-h5-dev/`，避免与微信/生产构建共用 `dist/`。开发 JS 分块使用稳定文件名、响应 `Cache-Control: no-store`，生产仍使用哈希文件名；`TARO_OUTPUT_DIR` 可以覆盖输出路径。开发服务关闭时页面无法继续加载，即使旧界面仍留在浏览器中；重启后应硬刷新旧标签页。

### 9.3 隔离回归测试命令

```powershell
cd backend
python -m pip install pytest
$env:PYTHONPATH='.'
python -m pytest tests/ -q
# 单独运行验收/厨具用例：
python -m pytest tests/test_acceptance.py tests/test_hard_filter_regressions.py -v
```

已确认结果及待补专项结果见第七节；离线回归不代表真实 PG、外部模型或微信真机验收。`tests/test_pgvector_integration.py` 仅在显式提供 `SHIHENG_TEST_POSTGRES_URL` 时连接本机 `postgresql+asyncpg` 的专用 `*_test` 数据库（拒绝远程地址、业务库和 URL 查询参数）；目标须预装 vector，每例只创建/删除自身随机 schema，不安装扩展或运行 Alembic。未设置时真实连接用例显式 skip；其中嵌入仍为模拟值，即使以后通过也不等于真实 bge 效果验收。不要将业务库 URL 用于测试。

## 十、多机与生产准备

当前使用 requirements.txt、前端 package-lock.json 与 Alembic 两版迁移，尚无后端锁文件。Compose 只有独立数据库，未在本机运行，不含后端/Nginx/Redis；换机先准备独立库与本机密钥，不复制用户数据跑测试。上线前须真实验证迁移/回滚、向量回填及版本事务、备份恢复，并补持久化会话、限流、日志脱敏/限期删除和全套部署，不把代码存在或离线测试通过写成生产可用。
