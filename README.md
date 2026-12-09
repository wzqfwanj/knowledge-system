# 知识体系 · 个人知识收纳 + AI 自动整理

把截图喂给 AI：拖一张笔记 / 图表 / 截图进右侧的「AI 整理助手」，它会自动提炼知识点、判断领域，
并归到左侧对应的领域标签下。也可以直接问它知识库里已经收录了什么。

- 线上地址：<https://wkeeli.cn/know/>（沿用 wkeeli.cn 站点登录）
- 视觉：灰色单主题，按 `开发约束/前端约束` 的模板实现；AI 对话框直接复用 `组件_交互框` 的 `AiChatPanel`

![预览](preview.png)

## 功能

- **领域标签**：左侧直接列出领域（量化分析 / ai infra…），点标签看该领域下的知识点；不再做多层树
- **拖图整理**：拖拽 / 粘贴截图（PNG / JPG / GIF / WebP，≤ 10MB），视觉模型提取
  `标题 + 摘要 + 分类 + 知识点`，后端自动建分类、建节点
- **合并去重**：同一分类下同名知识点会合并；近似重复的知识点不再入库
- **原图保留**：每个知识点可点开来源截图（`el-image` 全屏预览）
- **AI 问答**：纯文字提问时，模型只依据知识库里已收录的内容回答，不编造
- **删除**：知识点可删除；分类需先删空子节点
- 无外链资源、无 CDN、无网络字体，`npm run build` 后由 Flask 同源托管

## 技术栈

| 层 | 选型 |
| --- | --- |
| 前端 | Vue 3（`<script setup>`）+ Vite 8 + Element Plus 2.14，灰色单主题 |
| 后端 | Python 3 + Flask + SQLite（`后端约束：技术栈 python`） |
| 模型 | 百炼 OpenAI 兼容网关：`qwen3-vl-plus` 看图整理、`qwen-plus` 问答 |
| 部署 | aliyun 8.133.209.25 `/opt/knowledge` + systemd + Caddy 子路径 `/know/` |

## 目录结构

```text
app.py                 Flask 应用：领域/知识点 API、AI 对话、静态托管
db.py                  SQLite 存储：节点树、合并去重、种子数据
ai.py                  百炼模型调用：看图整理 JSON、知识库问答
requirements.txt       后端依赖（flask / gunicorn）
.env                   本地密钥（不入库，见 .env.example）
data/                  运行时数据：knowledge.db + uploads/（不入库）
frontend/              Vue 前端源码
  src/App.vue          页面骨架：页头 + 领域标签 + 知识点 + AI 助手
  src/components/      AiChatPanel.vue（模板原样复制）/ DomainTags.vue / NodeDetail.vue
  src/style.css        模板自带：灰色变量 + Element Plus 变量映射
deploy/                服务器部署文件（systemd 单元、Caddy 片段、初始化 / 发布脚本）
```

## 本地运行

```bash
# 1) 后端：http://127.0.0.1:8340
cp .env.example .env            # 首次：填入 BAILIAN_API_KEY 和 BAILIAN_BASE_URL
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python app.py

# 2) 前端：http://localhost:5173（/api、/uploads 已代理到 8340）
cd frontend
npm install
npm run dev
```

生产构建：`cd frontend && npm run build`，产物在 `frontend/dist/`（部署时 `deploy/deploy.sh`
会把它传到服务器 `/opt/knowledge/dist/`；本地想直接跑构建产物的话，把它复制到根目录
`dist/` 再访问 `http://127.0.0.1:8340/`）。

## AI 配置

模型走用户百炼工作空间的 OpenAI 兼容网关，运行时从环境变量读取：

| 变量 | 说明 |
| --- | --- |
| `BAILIAN_API_KEY` | 必填，百炼工作空间 API Key |
| `BAILIAN_BASE_URL` | 兼容网关地址，形如 `https://llm-xxx.cn-beijing.maas.aliyuncs.com/compatible-mode/v1` |
| `KNOWLEDGE_VL_MODEL` | 看图模型，默认 `qwen3-vl-plus` |
| `KNOWLEDGE_TEXT_MODEL` | 问答模型，默认 `qwen-plus` |

本地放 `.env`；服务器放 `/opt/knowledge/.env`（systemd `EnvironmentFile` 注入，权限 600）。
`.env`、`data/` 都在 `.gitignore` 里，不会提交。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/tree` | 领域/知识点树 + 统计 |
| GET | `/api/node/<id>` | 节点详情（路径 / 内容 / 图片 / 子节点） |
| DELETE | `/api/node/<id>` | 删除叶子节点 |
| POST | `/api/ai/chat` | `FormData`：`message`、`history`、`image`（可选）。带图 = 整理入库，纯文字 = 知识库问答 |

`/api/ai/chat` 响应：`{ "reply": "...", "changes": [{ "label": "...", "href": "#/n/12" }] }`，
与 `AiChatPanel` 的契约一致；`AiChatPanel` 额外 emit 一个 `replied` 事件，供宿主页面刷新领域/知识点。

## 部署

一次性（服务器初始化）：

```bash
bash deploy/setup-server.sh
```

在 aliyun 的 `/etc/caddy/Caddyfile` 的 `wkeeli.cn { ... }` 块内、兜底
`reverse_proxy localhost:5000` 之前加入 `deploy/Caddyfile.snippet` 的内容（也可以用
`deploy/insert_caddy_route.py` 自动插入），然后：

```bash
caddy validate --config /etc/caddy/Caddyfile && systemctl reload caddy
```

发布更新：

```bash
bash deploy/deploy.sh     # 构建前端 → scp 后端/dist/.env → systemctl restart knowledge
```

访问控制：`wkeeli.cn` 全站 SSO（`forward_auth`）自动覆盖 `/know/*`，后端只监听 `127.0.0.1:8350`，
不暴露公网端口。

## 已知取舍（最小实现）

- 领域（标签）目前只能由 AI 建；要手动增删领域，后续再加
- 单个知识点只存纯文本知识点列表 + 摘要，不做富文本 / Markdown 渲染
- 问答不索引全文，只把「分类 + 知识点标题 + 摘要」放进上下文（控制在 3000 字内）
- Element Plus 全量引入（约 1 MB JS / 373 KB CSS），与模板保持一致，未做按需拆分

## 常见问题

- **AI 回复「百炼账户欠费了（Arrearage）」**：百炼账号余额不足 / 欠费，充值恢复后即可正常
  调用；`.env` 里的 Key 不用改。
- **AI 回复「百炼 API Key 无效或已过期」**：检查 `BAILIAN_API_KEY` 是否复制完整、工作空间是否一致。
- **改了 Caddyfile 之后 404**：注意 `/know/*` 必须加在 `wkeeli.cn { ... }` 块内、兜底
  `reverse_proxy localhost:5000` 之前；改完 `caddy validate` 再 `systemctl reload caddy`。
