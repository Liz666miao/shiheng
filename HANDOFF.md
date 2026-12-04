# HANDOFF 交接文档

> 更新时间：2026-12-04
> 用途：换对话 / 换电脑后，先读本文再动手。

---

## 1. 当前任务

老师反馈：

> Vant Weapp 是原生小程序组件库，与 uni-app（Vue 3 + TS）搭配兼容性不佳，建议换 uni-ui、wot-design-uni、uview-plus 等 uni-app 生态组件。

要求：替换掉小程序的 Vant 组件，保证能跑，并做好备份。

**当前结论：用户已拍板「整个项目迁到 uni-app（Vue 3 + TS）」，迁移尚未开始。**

---

## 2. 已完成内容

### 2.1 事实核查（重要，先看）

| 项目 | 实际情况 |
| --- | --- |
| 小程序技术栈 | **Taro 4.1.9 + React 18 + TypeScript + Sass + webpack5**，不是 uni-app + Vue |
| 判断依据 | `miniprogram/package.json`（`framework: "React"`、全部 `@tarojs/*` 依赖）；没有 `pages.json` / `manifest.json` |
| 老师建议的库 | `uni-ui`、`wot-design-uni`、`uview-plus` 均为 **Vue 组件库**，不能直接用于 React |
| Vant 实际用量 | 仅 2 个组件：`van-empty`、`van-progress`，只在餐盘页使用 |
| 代码规模 | 12 个页面、54 个源码文件、约 8782 行；最大文件 `pages/chat/index.tsx`（691 行） |

Vant 相关位置（迁移时要处理）：

- `miniprogram/src/components/Van/index.tsx`：包装组件 `VanEmpty` / `VanProgress`，weapp 端渲染原生 `van-*`，H5 端自绘
- `miniprogram/src/components/Van/index.module.scss`：H5 自绘样式
- `miniprogram/src/pages/diary/index.tsx`：第 8 行导入，第 234、275 行使用
- `miniprogram/src/pages/diary/index.config.ts`：`usingComponents` 注册 `van-empty` / `van-progress`
- `miniprogram/config/index.ts`：第 26–38 行把 `node_modules/@vant/weapp/dist/` 复制到 `dist/miniprogram_npm/`
- `miniprogram/package.json`：`@vant/weapp: ^1.11.7`

页面清单（迁移范围）：`login`、`index`、`chat`、`diary`、`mine`、`recipe`、`profile`、`pantry`、`analyze`、`plan`、`favorites`、`settings`。

### 2.2 组件库调研（find-skills 已真正执行）

- `npx skills find "taro react"` 命中 **`jdf2e/nutui-react@nutui-react-taro`**（京东官方，GitHub 1.2K stars），替代品是 `@nutui/nutui-react-taro` v4.0.0（已用 npm 核实版本）。
- 该方案属「React 替换 React」，与用户选定的 uni-app 迁移方向不同，**未采用**；如后续放弃整体迁移，可回退到此方案。
- 迁移到 uni-app 后的组件库候选：`wot-design-uni`（Vue3 + TS，推荐）、`uni-ui`（官方，组件偏少）、`uview-plus`（Vue3 可用）。**尚未定**，属下一步第一个决策点。

### 2.3 备份（已完成）

| 备份 | 位置 | 说明 |
| --- | --- | --- |
| Git 分支 | `backup/before-vant-removal` | 指向改动前提交 `9f4c31b` |
| 源码快照 | `d:\shiheng-backup\miniprogram-20261204-before-vant` | 137 个文件，排除 `node_modules` / `dist` |

回滚方式：

```powershell
cd d:\shiheng
git checkout backup/before-vant-removal -- miniprogram
# 或从快照覆盖
robocopy "d:\shiheng-backup\miniprogram-20261204-before-vant" "d:\shiheng\miniprogram" /MIR /XD node_modules dist dist-h5-dev
```

### 2.4 其他已完成（与本任务相邻）

- `README.md` 部署章节已按实际 `compose.yaml` 校正（全栈：postgres/pgvector、redis、api、admin-web、nginx），并推送 Gitee。
- `笔记本部署.md` 已提交，换电脑按它部署。
- Docker Desktop 4.101.0 与 WSL 已安装，**但 WSL 提示需重启才生效**，`docker compose` 尚未实机验证。

---

## 3. 下一步计划（uni-app 迁移）

> 原则：新建目录并行迁移，原 `miniprogram/` 保持可运行，验收后再切换，任何阶段都可回滚。

**阶段 0：定技术选型**
1. 与老师确认：迁移到 uni-app + Vue 3 + TS 是否为其本意（他已按 uni-app 评估）。
2. 定组件库（建议 `wot-design-uni`）与包管理器（建议 npm，避免 pnpm 锁文件差异）。
3. 定目录名：建议 `miniprogram-uniapp`，避免覆盖旧工程。

**阶段 1：搭骨架**
1. 用 Vite + Vue3 + TS 的 uni-app 模板初始化。
2. 迁移全局配置：`app.config.ts` 的 12 个页面 + tabBar → `pages.json`；全局样式变量 `src/styles/variables.scss` → `uni.scss`。
3. 迁移 `src/services/`（`api.ts`、`auth.ts`、`chat-cache.ts`）：`Taro.request` → `uni.request`，`Taro.getStorageSync` → `uni.getStorageSync`，统一封装 Promise。
4. 先跑通一个空页面 + 一次 API 请求。

**阶段 2：迁移页面（按优先级）**
1. `login` → `index` → `diary`（含 Vant 两组件替换）→ `chat`（最大，单独排期）。
2. 其余页面按依赖顺序补齐。
3. 样式：CSS Modules 改 `<style scoped lang="scss">`，类名引用方式从 `styles.xxx` 改为普通 `class`。
4. 组件：`TrendChart`、`Van` 两个自建组件重写为 Vue 组件。

**阶段 3：验证**
1. `npm run dev:mp-weixin` 用微信开发者工具打开，逐页检查。
2. `npm run dev:h5` 检查 H5。
3. 对比旧版界面与交互（尤其澄清卡、组合菜卡片、餐盘进度条）。

**阶段 4：收尾**
1. 全量替换通过后，删除旧 Taro 工程或移到 `archive/`。
2. 更新 `README.md`、`笔记本部署.md` 中的小程序启动命令。
3. 提交并推送 Gitee。

---

## 4. 遇到的问题

| 问题 | 处理 / 结论 |
| --- | --- |
| 老师建议与本项目框架不符 | 老师按 uni-app + Vue 提建议，项目实为 Taro + React；已向用户说明，用户选择整体迁移 |
| `npx skills find` 卡住 | 它是交互式 TUI，直接跑会挂起；用 `echo "" \| npx -y skills find "关键词"` 可拿到结果 |
| `npx skills use ...` 卡住 | 同样交互式，已停止；改用 WebFetch 读取 `https://skills.sh/<owner>/<repo>/<skill>` 获取技能内容 |
| PowerShell 读取统计报错 | `Get-Content -Raw` 与 `-TotalCount` 不能同时用，改成分开取 |
| Docker 未验证 | WSL 安装后提示必须重启；重启后再执行 `docker compose up -d --build` 与 `alembic upgrade head` |

---

## 5. 注意事项

1. **别照抄老师的 Vue 库清单到现有 Taro 工程**，会直接编译失败；必须先完成迁移。
2. **后端不要动**。本次只涉及前端小程序；`backend/`、`admin/` 与迁移无关。
3. **H5 端口会变**：Taro dev server 现在是 10086，uni-app Vite 默认 5173。新端口要加进 `backend/app/core/config.py` 的 CORS 白名单，否则 H5 调接口会 `Failed to fetch`。
4. **微信端注意**：`@vant/weapp` 的 copy 配置只在 weapp 生效；迁移后不再需要 `miniprogram_npm` 复制逻辑。
5. **备份不要删**：`backup/before-vant-removal` 分支与 `d:\shiheng-backup\` 快照保留到迁移验收通过。
6. **`.env`、`*.db` 不入库**；模型 Key 只在 `backend/.env`，换电脑走微信传输。
7. **Docker 与 compose**：编排文件虽已是全栈，但本机从未构建成功；对外不要说“已部署”。
8. **Git 未跟踪项**：`.agents/`、`.claude/`、`.trae/skills/`、`agent/`、`skills-lock.json`、`.tmp_*.py/txt` 未纳入版本管理，提交时注意不要误加。
9. 代码注释沿用项目现有中文风格；小程序源码使用 2 空格缩进、单引号、无分号。

---

## 6. 快速恢复上下文

```powershell
cd d:\shiheng
git log --oneline -3          # 9f4c31b 为迁移前基线
git branch -a                 # 找 backup/before-vant-removal
cd miniprogram; npm run dev:h5   # 旧版仍可运行（端口 10086）
```
