# 知识体系 · 个人知识收纳 + AI 分级归纳

把截图、文件、链接、文字、音频、视频发给 AI，它会判断领域、提炼知识点，并按
**初级 / 中级 / 高级 / 顶级** 分级收进你的知识体系；也可以直接问它知识库里有什么。

- 线上地址：<https://wkeeli.cn/know/>（沿用 wkeeli.cn 站点登录）
- 视觉：灰色单主题，按 `开发约束/前端约束` 的模板实现；AI 对话框复用 `组件_交互框` 的
  `AiChatPanel`（在其基础上扩展了多附件与「整理 / 提问」模式）
- 后端：Python（`后端约束：技术栈 python`）

![预览](preview.png)

## 功能

- **领域标签**：左侧竖排列出领域（量化分析 / ai infra / Python…），点标签看该领域下的知识点
- **领域先判断、没有就新建**：先判断内容真正属于哪个领域；已有同名或更具体的领域就归入。
  多个领域都能沾边时优先归入最贴切的具体领域（比如讲推理 / 延迟吞吐 / GPU 的内容归 ai infra，
  不要因为有「AI」这个更上位领域就归过去）；只有内容本身是上位领域通识、已有领域都不匹配时
  才新建上位领域（比如左侧只有 ai infra，内容是「AI / 机器学习基础」才新建「AI」）
- **四级分级**：领域内按 `初级 / 中级 / 高级 / 顶级` 分组展示，知识点标题旁带等级标记
- **等级按来源权威性**：官方 / 最权威源头（官方网站、官方文档、官方仓库、标准、教材或论文原文）
  → **高级**；第三方（个人博客、教程站、新闻、论坛、二手整理）→ **中级**；
  用户明确指定等级（「按初级整理」「这条算顶级」）时一律按用户指定
- **多格式整理**：图片、PDF、Word(docx)、txt/md、网页链接、音频、视频，一次最多 6 个附件
- **视频专项（YouTube / B 站）**：识别 `youtube.com`、`youtu.be`、`bilibili.com/video` 及 B 站短链 `b23.tv` / `bili2233.cn` / `bili22.cn`（短链先跟随 302 解析出 BV 号），
  优先调用平台字幕接口 `/yt/api/transcript`（带 `lang=zh`，只取 `{title, text}` **原文**，不调用 summarize 类接口）
  取字幕 / 转写文本；B 站再叠加官方公开接口的
  标题 / UP 主 / 简介 / 数据（字幕优先、元数据补充）。取不到字幕时 B 站降级「标题 + 简介」，
  其它视频降级页面标题 / 简介，仍失败则给出友好提示
- **一个资源 = 一条知识点**：一个链接 / 文件 / 音视频 / 截图 / 文本只生成 1 条知识点，不把它内部
  的内容拆成多条；节点只保留**标题 / 摘要 / 等级 / 来源链接**，不再生成「知识点」要点列表
  （只有你明确说「拆开整理」时才拆成多条）
- **合并去重**：同领域下同名知识点会合并，近似重复的知识点不再入库
- **同视频合并**：B 站同 BV（含 b23.tv / bili2233.cn 短链与规范链接）或 YouTube 同视频再次整理时，会合并更新已有节点（摘要 / 术语 / 等级 / 链接），不重复建节点；新视频仍按新节点入库
- **字幕原文 & 问答**：视频/小红书视频笔记整理时会取平台字幕原文（`/yt/api/transcript`；小红书视频还会补充自带 zh-CN 翻译字幕轨），存为节点 `transcript`（接口返回），Ask 模式会把术语与字幕摘录（≤3000 字/条，总 9000 字）带入上下文，便于回答视频细节问题
- **来源保留**：原图可点开大图；文档 / 音频 / 视频保留原文件下载链接；链接会作为「链接」挂在知识点上，
  点开可回到原网页
- **提问模式**：基于知识库回答（回答里会带等级信息），不编造知识库外的内容
- **AI 删除**：在对话里说「删除 XX」→ AI 先返回命中的候选节点（ID / 标题 / 领域）请你确认；
  父节点会提示「其下有 N 个子节点」，回复「一并删除」才级联；批量删除需二次确认。
  删除为**软删除**，可在回收站恢复
- **删除（按钮）**：知识点可删除，与 AI 删除共用同一套软删除逻辑；领域删除需先处理子节点
  （按钮在界面上只对叶子节点显示，避免误删整域）

## 支持的内容

| 类型 | 格式 | 单条上限 | 处理方式 |
| --- | --- | --- | --- |
| 图片 | png / jpg / gif / webp / bmp | 10MB | 视觉模型直接看图整理 |
| 文档 | pdf / docx / txt / md | 20MB | 本地抽取文字后整理（扫描版 PDF 无文字层不支持） |
| 链接 | http / https | — | 服务端先抓静态 HTML，正文太短 / 空壳（SPA）时用 `/pw/` 无头浏览器渲染兜底；小红书走移动端 SSR 专路径（视频笔记再从页面状态 JSON 取标题/文案）；视频链接优先走字幕接口 `/yt/api/transcript`；需登录的页面仍抓不到 |
| 音频 | mp3 / wav / m4a / ogg / aac / flac | 30MB | 多模态模型听音频后整理 |
| 视频 | mp4 / mov / webm / mkv | 30MB | 多模态模型看视频后整理 |

## 技术栈

| 层 | 选型 |
| --- | --- |
| 前端 | Vue 3（`<script setup>`）+ Vite 8 + Element Plus 2.14，灰色单主题 |
| 后端 | Python 3 + Flask + SQLite |
| 模型 | 百炼 OpenAI 兼容网关：`qwen3.5-omni-plus` 处理图/音/视频，`qwen-plus` 处理纯文本 |
| 文档解析 | `pypdf`（PDF）、`python-docx`（Word） |
| 部署 | aliyun `/opt/knowledge` + systemd + Caddy 子路径 `/know/` |

## 目录结构

```text
app.py                 Flask 应用：知识接口、AI 对话（整理 / 提问）、静态托管
db.py                  SQLite 存储：领域/知识点、分级、合并去重、来源附件
ai.py                  百炼模型调用：多模态整理、文档解析、链接抓取、问答
requirements.txt       后端依赖（flask / gunicorn / pypdf / python-docx）
.env                   本地密钥（不入库，见 .env.example）
data/                  运行时数据：knowledge.db + uploads/（不入库）
frontend/              Vue 前端源码
  src/App.vue          页面骨架：页头 + 领域标签 + 知识点 + AI 助手
  src/components/      AiChatPanel.vue（模板扩展版）/ DomainTags.vue / NodeDetail.vue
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
| `KNOWLEDGE_MM_MODEL` | 图 / 音频 / 视频整理模型，默认 `qwen3.5-omni-plus` |
| `KNOWLEDGE_TEXT_MODEL` | 纯文本整理 / 问答模型，默认 `qwen-plus` |
| `KNOWLEDGE_PW_RENDER` | 是否用无头浏览器兜底渲染 SPA 页面，默认 `1` 开 |
| `KNOWLEDGE_PW_URL` | `/pw/` 渲染服务地址，默认 `http://127.0.0.1:18003` |
| `KNOWLEDGE_TRANSCRIPT_URL` | 可选；留空自动按序尝试 `http://127.0.0.1:8002/api/transcript` → `https://wkeeli.cn/yt/api/transcript`（SSO 白名单）→ dev 上游 |
| `KNOWLEDGE_TRANSCRIPT_LANG` | 字幕接口 `lang` 参数，默认 `zh`（中文视频）；英文视频可设 `en`，置空则不传 |
| `KNOWLEDGE_TRANSCRIPT_TIMEOUT` | 字幕接口超时（秒），默认 `60`；超时/失败自动降级 |

本地放 `.env`；服务器放 `/opt/knowledge/.env`（systemd `EnvironmentFile` 注入，权限 600）。
`.env`、`data/` 都在 `.gitignore` 里，不会提交。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/tree` | 领域/知识点树 + 统计 |
| GET | `/api/node/<id>` | 节点详情（等级 / 摘要 / 来源附件 / 子节点） |
| DELETE | `/api/node/<id>` | 软删除；有子节点默认拒绝，`?cascade=1` 级联软删除 |
| GET | `/api/trash` | 回收站：软删除节点列表（ID / 标题 / 领域 / 删除时间 / 子节点数） |
| POST | `/api/node/<id>/restore` | 恢复软删除节点，`?cascade=1` 连同子节点一起恢复 |
| POST | `/api/ai/chat` | `FormData`：`message`、`history`、`mode`（`organize` / `ask`）、`files`（可多个） |

`/api/ai/chat` 响应：`{ "reply": "...", "changes": [{ "label": "高级 · 标题", "href": "#/n/12" }] }`，
与 `AiChatPanel` 的契约一致；`AiChatPanel` 额外 emit 一个 `replied` 事件，供宿主页面刷新知识。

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

- 删除是软删除：`nodes.deleted_at` 非空即视为删除，列表/接口默认过滤；回收站目前只有接口
  （`GET /api/trash` / `POST /api/node/<id>/restore`），没有做前端回收站页面
- AI 删除确认为「对话式确认」：回复「确认删除 / 一并删除 / 取消」；批量需要确认两次

- 链接默认只抓静态 HTML 正文；正文太短 / 是 SPA 空壳时用 `/pw/` 无头浏览器渲染兜底
  （超时 45s，失败降级为静态结果并落日志），仍拿不到时会提示改用截图 / 正文。
- 扫描版 PDF 没有文字层，抽不出文字（需要 OCR，后续再加）
- 音视频直接交给多模态模型，大文件会慢，且单条限制 30MB
- 领域（标签）目前只能由 AI 建；要手动增删领域，后续再加
- 问答不索引全文，只把「领域 + 等级 + 知识点标题 + 摘要」放进上下文（控制在 3000 字内）
- 新节点不再生成「知识点」要点列表（只保留标题 / 摘要 / 等级 / 来源）；历史节点数据仍保留在库里，
  前端不再展示，是否清理等用户另外决定
- Element Plus 全量引入（约 1 MB JS / 373 KB CSS），与模板保持一致，未做按需拆分

## 常见问题

- **AI 回复「百炼账户欠费了（Arrearage）」**：百炼账号余额不足 / 欠费，充值恢复后即可正常
  调用；`.env` 里的 Key 不用改。
- **链接提示「没读到正文」**：页面需要登录、或被 JS 渲染，抓不到静态正文。小红书 / 抖音 / 微博 /
  知乎这类站点基本都抓不到（会直接提示换成截图）；把页面截图拖进来最稳，或复制正文文字发给我。
- **视频链接**：优先走平台字幕接口（YouTube 字幕 / B 站字幕或语音转写，只取原文 `{title,text}`，不调用 summarize）；B 站同时叠加官方公开接口元数据；B 站短链先解析到 `/video/BV…` 再走视频路径；≥2 小时长视频直接降级元数据（语音转写易超限）；B 站接口 412 时会清缓存刷新 buvid 重试一次，仍失败给友好提示。
  B 站长视频的语音转写较慢（可能 40~90s），超过 `KNOWLEDGE_TRANSCRIPT_TIMEOUT` 会降级为「标题 + 简介」；
  YouTube 字幕偶尔会触发人机校验（yt-dlp 需要 cookies），此时会降级页面标题/简介或提示改发截图；字幕文本参与整理时会截断到 `KNOWLEDGE_VIDEO_CHARS`（默认 10000 字符）。
  字幕需要登录，未取到时结果里会注明，可把关键截图或字幕文字发我补充。
- **站点返回 412 / 403**：属于反爬 / 需要登录；程序会给出明确提示，建议换截图或复制正文。
- **链接打开失败 / 页面已失效**：检查链接是否公开可访问；需要登录的页面同样建议走截图 / 正文。
- **音视频整理很久**：模型要完整处理音视频，通常几十秒；超过 240 秒会被服务端超时。
- **改了 Caddyfile 之后 404**：注意 `/know/*` 必须加在 `wkeeli.cn { ... }` 块内、兜底
  `reverse_proxy localhost:5000` 之前；改完 `caddy validate` 再 `systemctl reload caddy`。
