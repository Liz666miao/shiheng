# HANDOFF 交接文档

> 更新时间：2026-12-04
> 用途：换对话 / 换电脑后，先读本文再动手。

---

## 1. 当前状态

老师的反馈是「Vant Weapp 与 uni-app（Vue 3 + TS）不搭，建议换 uni-ui / wot-design-uni / uview-plus」。

实际处理结果：

- 原工程是 **Taro 4 + React 18 + TS**（不是 uni-app），Vant 只用了 `van-empty`、`van-progress` 两个组件。
- 用户拍板：**整体迁移到 uni-app + Vue 3 + TS**。
- **迁移已完成**：新工程 `miniprogram-uniapp/`，12 个页面全部迁移，H5 与微信小程序均构建通过，H5 已在浏览器实测（登录 → 推荐首页 16 道菜谱 → 餐盘 → AI 对话收到真实回复）。
- 旧 Taro 工程 `miniprogram/` 原样保留，作为回滚基线。

---

## 2. 新工程速览

| 项 | 内容 |
| --- | --- |
| 目录 | `miniprogram-uniapp/` |
| 技术栈 | uni-app `3.0.0-5030420261029002` + Vue 3 + TypeScript + Sass + Vite 5 |
| 组件库 | `wot-design-uni@1.14.0`（easycom 已配置 `^wd-`）；Vant 已完全移除 |
| H5 端口 | 10086（`src/manifest.json` 的 `h5.devServer.port`，与后端 CORS 一致） |
| 微信产物 | `dist/build/mp-weixin/` |
| 入口页 | `pages/login/index`（登录与隐私授权） |
| tabBar | 推荐 / AI 选菜 / 餐盘 / 我的 |

常用命令：

```powershell
cd D:\shiheng\miniprogram-uniapp
npm install            # 首次
npm run dev:h5         # http://127.0.0.1:10086
npm run dev:mp-weixin  # 微信开发者工具打开 dist/dev/mp-weixin
npm run build:mp-weixin
npm run type-check     # vue-tsc，当前无报错
```

根目录 `启动.bat` 已改为优先启动 `miniprogram-uniapp`，找不到时才回退旧 Taro 工程。

---

## 3. 已完成内容

### 3.1 骨架与基础设施

- `package.json` / `vite.config.ts` / `tsconfig.json` / `index.html`
- `src/main.ts`、`src/App.vue`（全局登录事件、全局样式、H5 居中容器）
- `src/pages.json`（12 页 + tabBar + easycom）、`src/manifest.json`、`src/uni.scss`
- `src/styles/`：variables / theme / compat 原样迁移
- `src/static/tab/`：复制原 tabBar 图标

### 3.2 服务层（Taro API → uni API）

- `services/api.ts`：`uni.request` 传输；H5 用 `fetch` 流式、微信端用 `uni.request` + `enableChunked` + `onChunkReceived`，通过条件编译 `// #ifdef H5 / #ifndef H5` 分流
- `services/auth.ts`：`uni.getStorageSync`、`uni.$emit`、`uni.getPrivacySetting`、`uni.openPrivacyContract`
- `services/chat-cache.ts`：存储 API 替换
- `utils/nav.ts`、`utils/preferences.ts`（改为 Vue composable）、`utils/events.ts`（统一取 `event.detail.value`）、`utils/dish.ts`

### 3.3 组件与页面

- `components/AuthGate.vue`：未登录不挂载页面主体
- `components/TrendChart.vue`：纯 view 柱状图，替代 uCharts/canvas，避免 DPR 与节点查询差异
- 12 个页面全部为 `<script setup lang="ts">`：login、index、chat、diary、mine、recipe、profile、pantry、analyze、plan、favorites、settings
- Vant 替换：`van-progress` → `<wd-progress>`；`van-empty` → 内联空态；`miniprogram_npm` 复制逻辑与 `@vant/weapp` 依赖已删除

### 3.4 文档与启动

- `README.md`：小程序技术栈、结构、启动命令已改为 uni-app
- `笔记本部署.md`：前端依赖安装改为 `miniprogram-uniapp`
- `启动.bat`：优先 `miniprogram-uniapp`

### 3.5 备份

| 备份 | 位置 |
| --- | --- |
| Git 分支 | `backup/before-vant-removal`（迁移前 `9f4c31b`） |
| 源码快照 | `d:\shiheng-backup\miniprogram-20261204-before-vant` |
| 旧工程 | `d:\shiheng\miniprogram`（未删除） |

---

## 4. 验证记录

- `npm run build:h5`：通过
- `npm run build:mp-weixin`：通过
- `npx vue-tsc --noEmit`：0 错误
- 浏览器实测（http://localhost:10086）：
  - 登录页 + 隐私指引弹窗正常，`wx-login` 返回 200
  - 推荐页加载 16 张菜谱卡片与营养目标
  - 餐盘页正常显示汇总、四餐、趋势图，无白屏
  - AI 选菜页输入「推荐点低脂的菜」后收到助手回复与菜谱卡片

**未验证**：微信开发者工具中逐页人工验收（构建已通过，但没有在 IDE 里点一遍）。

---

## 5. 下一步

1. 用微信开发者工具打开 `miniprogram-uniapp/dist/build/mp-weixin`（或 `npm run dev:mp-weixin` 的 dev 产物），逐页检查弹窗、输入框、tabBar 与流式对话。
2. 如微信端流式异常，重点看 `services/api.ts` 的 `enableChunked` 分支与真机基础库版本。
3. 全部验收后再决定是否把 `miniprogram/` 移到 `archive/` 或删除；在此之前不要删备份分支与快照。
4. 更新老师要求的项目文档（组件库说明、迁移记录），可用本文第 2、3 节。

---

## 6. 遇到的问题与处理

| 问题 | 处理 |
| --- | --- |
| 老师建议的 uni-ui/uview-plus 是 Vue 库，原项目是 React | 先向用户说明，确认后才整体迁移 |
| `npm install` 走默认源极慢 | 改用 `--registry=https://registry.npmmirror.com`，559 包 23 秒完成 |
| npm 提示 esbuild 等 install scripts 未批准 | 二进制实际可用，构建正常；如遇 esbuild 报错执行 `npm rebuild esbuild` |
| `uni.scss` 用 `@import` 时 Sass 报 `@use rules must be written before any other rules` | 改为 `@use '@/styles/variables.scss' as *;`，页面不再重复 `@use` 变量文件 |
| 页面事件处理函数类型过窄（`{ detail: { value } }`）导致 vue-tsc 报错 | 新增 `utils/events.ts::eventValue`，处理器统一接收 `Event` |
| 后端启动报 `No module named 'pgvector'` | 重新安装到 `%TEMP%\shiheng-preview-deps` 后再启动 |
| H5 dev server 只监听 `::1` | 用 `http://localhost:10086`，不要用 `127.0.0.1` |

---

## 7. 注意事项

1. `miniprogram-uniapp` 的 H5 端口固定 10086；改端口要同步 `backend/app/core/config.py` 的 CORS 白名单。
2. 不要在新工程里重新引入 `@vant/weapp`、`@tarojs/*`、`classnames`；样式用普通类名 + `scoped`。
3. `uni.scss` 已全局注入主题变量，页面样式不要重复 `@use` 变量文件，否则 Sass 报错。
4. 微信端流式输出依赖基础库支持 `onChunkReceived`；低版本会提示「当前微信版本不支持流式输出」。
5. 后端、管理端本次未改动；`backend/.env` 与 `*.db` 仍不入库。
6. Docker Compose 仍属未实机验证；对外不要说「已部署」。
7. 旧 Taro 工程可以运行，但与新工程并存时都要占 10086，不要同时启动。

---

## 8. 快速恢复上下文

```powershell
cd d:\shiheng
git log --oneline -3
git branch -a                      # backup/before-vant-removal
cd miniprogram-uniapp
npm run dev:h5                    # http://localhost:10086
```
