# 知识体系 · 开发与部署流程（DEV-WORKFLOW）

> 适用仓库：`C:\Users\26876\Desktop\知识体系`
> 线上地址：https://wkeeli.cn/know/ （部署在 aliyun，`/opt/knowledge`）
> 本文快照：2026-12-16 23:36 CST，对应 `main` 提交 `744ecaf`（远端已同步）
> 现场基线：tree = **4 个领域 / 21 个知识点**；active nodes = 26（根 1 + 领域 4 + 知识点 21）；回收站 = `[22, 42, 43, 44, 41]`；`knowledge.db` ≈ 56KB；前端 bundle `index-DWMVI1tq.js`（每次构建 hash 会变）
> 本文只描述现状与流程，不含任何密钥；`.env` 里的值不要写进仓库/文档/回报。

---

## 1. 本地仓库

| 项 | 值 |
| --- | --- |
| 路径 | `C:\Users\26876\Desktop\知识体系` |
| remote（origin） | `https://github.com/wzqfwanj/knowledge-system.git`（owner `wzqfwanj` / repo `knowledge-system`） |
| 分支 | `main`（唯一长期分支） |
| 当前提交 | `744ecaf`；本地 `origin/main` 与远端一致 |
| git 身份 | `wkeeli` / `wzqfwanj@users.noreply.github.com` |
| 部署脚本 | `deploy/deploy.sh`（一键发布）、`deploy/setup-server.sh`（一次性初始化）、`deploy/knowledge.service`、`deploy/Caddyfile.snippet`、`deploy/insert_caddy_route.py` |

### 推送方式（每次 commit + push）

`AGENTS.md` 规则：**每次开发完毕都要 push GitHub，并确认远端已同步、无遗留未提交改动**。

```powershell
cd "C:\Users\26876\Desktop\知识体系"
git status --short
git add -A
git commit -m "fix: 简洁中文说明改了什么"
$env:HTTPS_PROXY = "http://127.0.0.1:7897"   # 直连 GitHub 不通，必须走本地代理
$env:HTTP_PROXY  = "http://127.0.0.1:7897"
git push
```

- 当前 Windows 环境下走代理时 `schannel` 可能报 `SEC_E_UNTRUSTED_ROOT`（证书校验失败）；此时用**仅本次命令**的临时绕过（不要改全局 `http.sslVerify`）：

```powershell
git -c http.sslVerify=false push
git -c http.sslVerify=false ls-remote origin main   # 偶发 502 时重试；或查 GitHub API
```

- 确认远端同步（任选其一）：
  - `git -c http.sslVerify=false ls-remote origin main` → 与本地 `git rev-parse HEAD` 一致；
  - GitHub API：`curl.exe -s -x http://127.0.0.1:7897 https://api.github.com/repos/wzqfwanj/knowledge-system/commits/main`。
- 提交信息风格（沿用历史）：`feat: …` / `fix: …` / `style: …` / `docs: …`，中文一句话说明。

### 入库 / 忽略

- 入库：`app.py`、`db.py`、`ai.py`、`requirements.txt`、`frontend/src/**`、`frontend/package*.json`、`frontend/vite.config.js`、`deploy/**`、`README.md`、`docs/**`、`AGENTS.md`、`.env.example`、`preview.png`。
- 不入库（`.gitignore`）：`.env`、`data/`、`dist/`、`frontend/dist/`、`frontend/node_modules/`、`__pycache__/`、`*.pyc`、`.venv/`。
- 本地 `data/` 是**本地测试库**，与线上 `/opt/knowledge/data/` 无关，不要上传。

---

## 2. 云端仓库（GitHub）

- 仓库：**`wzqfwanj/knowledge-system`**（public，默认分支 `main`）。
- **没有 CI / 没有自动部署**：仓库无 `.github/`；GitHub Actions workflows = 0；`has_pages=false`；没有 webhook 自动拉取。
- 服务器 `/opt/knowledge` **没有 `.git`**，不是 `git pull` 部署；线上代码由本地 `scp` 推送。
- 因此：**push 只代表代码进 GitHub，不等于上线**；上线必须再做第 3 节的部署步骤。

---

## 3. 部署链路

### 3.1 结构

```
本地仓库 ──(scp 指定文件)──▶ aliyun:/opt/knowledge ──▶ systemd knowledge.service (gunicorn 127.0.0.1:8350)
                                                          ▲
浏览器 ──▶ https://wkeeli.cn/know/ ──▶ Caddy handle_path /know/* ──┘（全站 SSO forward_auth）
```

- 服务器：`ssh aliyun`（root）。
- 应用目录：`/opt/knowledge/`
  - 代码：`app.py`、`db.py`、`ai.py`、`requirements.txt`、`README.md`
  - 运行环境：`/opt/knowledge/.venv`（Python 3.12.3）
  - 前端构建产物：`/opt/knowledge/dist/`（`index.html` + `static/index-<hash>.js|css`）
  - 数据：`/opt/knowledge/data/knowledge.db`（SQLite）、`/opt/knowledge/data/uploads/`（附件）
  - 配置：`/opt/knowledge/.env`（权限 600）
  - 备份：`/opt/knowledge/data/knowledge.db.bak-YYYYmmdd-HHMMSS`
  - 无 `.git`、无部署脚本（脚本在本地仓库 `deploy/`）
- systemd：`/etc/systemd/system/knowledge.service`（与 `deploy/knowledge.service` 一致）

```ini
[Unit]
Description=Knowledge system (wkeeli.cn/know)
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/knowledge
Environment=PYTHONUNBUFFERED=1
Environment=KNOWLEDGE_DATA=/opt/knowledge/data
EnvironmentFile=/opt/knowledge/.env
ExecStart=/opt/knowledge/.venv/bin/gunicorn --workers 2 --threads 4 --timeout 240 --bind 127.0.0.1:8350 app:app
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

- 只监听 `127.0.0.1:8350`，不暴露公网端口；`Restart=always`。
- `KNOWLEDGE_DATA=/opt/knowledge/data` 决定 DB 与 uploads 位置（`db.py` 读取）。

### 3.2 Caddy / SSO

- `/etc/caddy/Caddyfile` 的 `wkeeli.cn { ... }` 块内（约 340–343 行，兜底 `reverse_proxy localhost:5000` 之前）：

```caddyfile
redir /know /know/ 308
handle_path /know/* {
    reverse_proxy 127.0.0.1:8350
}
```

- `handle_path` 会**剥掉 `/know` 前缀**：后端收到 `/`、`/static/…`、`/api/…`、`/uploads/…`；前端 `base: "./"` 因此能挂在子路径下。
- 全站 SSO：`forward_auth @sso_protected 127.0.0.1:8340`（`wkeeli-sso` 服务）覆盖 `/know/*`；浏览器从外网访问会 303 到 `https://wkeeli.cn/login?next=%2Fknow%2F`。
- SSO 白名单：`remote_ip` 为 `127.0.0.1 / ::1 / 8.133.209.25（服务器公网 IP）/ 内网段` 时绕过 SSO——所以：
  - **在 aliyun 上** `curl --resolve wkeeli.cn:443:127.0.0.1 https://wkeeli.cn/know/` 或直接 `https://wkeeli.cn/know/` → 200（测试/脚本可用，无需登录）；
  - **从普通客户端**（本机浏览器/curl）→ 303 到 SSO 登录页，这是正常现象，不是故障。
- 改 Caddy 后必须：

```bash
caddy validate --config /etc/caddy/Caddyfile && systemctl reload caddy
```

- 坑：`/know/*` 必须放在 `wkeeli.cn` 块内、`reverse_proxy localhost:5000` 之前；历史上有一次插进了 `attu.wkeeli.cn` 块导致路由不对，改前先 `cp -a /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-$(date +%Y%m%d-%H%M%S)`。

### 3.3 数据与环境变量

- SQLite：`/opt/knowledge/data/knowledge.db`；附件：`/opt/knowledge/data/uploads/`。
- **迁移自动执行**：`db.init_db()` 在 `app.py` import 时运行（`CREATE TABLE IF NOT EXISTS` + 缺列 `ALTER TABLE`）；新增字段/表后**重启服务即自动迁移**；迁移前建议先备份 DB。
- 备份（手动，当前无自动 DB 备份 cron）：

```bash
cp -a /opt/knowledge/data/knowledge.db /opt/knowledge/data/knowledge.db.bak-$(date +%Y%m%d-%H%M%S)
ls -l /opt/knowledge/data/knowledge.db*
```

- `/opt/knowledge/.env` 当前键（值保密）：`BAILIAN_API_KEY`、`BAILIAN_BASE_URL`、`KNOWLEDGE_VL_MODEL`（旧，代码已不用）、`KNOWLEDGE_TEXT_MODEL`、`KNOWLEDGE_PW_RENDER`、`KNOWLEDGE_PW_URL`；字幕相关变量未显式配置，走代码默认值。
- 代码支持的环境变量（默认值见 `ai.py`/`app.py`/`db.py`）：

| 变量 | 用途 / 默认 |
| --- | --- |
| `BAILIAN_API_KEY` | 必填；百炼工作空间 API Key |
| `BAILIAN_BASE_URL` | 必填；百炼 OpenAI 兼容网关地址 |
| `BAILIAN_TIMEOUT` | 模型请求超时，默认 `180` 秒 |
| `KNOWLEDGE_DATA` | 数据目录（systemd 设为 `/opt/knowledge/data`；本地默认 `./data`） |
| `KNOWLEDGE_TEXT_MODEL` | 纯文本整理/问答模型，默认 `qwen-plus` |
| `KNOWLEDGE_MM_MODEL` | 多模态整理模型，默认 `qwen3.5-omni-plus` |
| `KNOWLEDGE_VL_MODEL` | 旧变量，已不再使用 |
| `KNOWLEDGE_PW_RENDER` | SPA 兜底渲染开关，默认 `1` |
| `KNOWLEDGE_PW_URL` | `/pw/` 渲染服务地址，默认 `http://127.0.0.1:18003`（frp 到 dev 机） |
| `KNOWLEDGE_PW_TIMEOUT` / `KNOWLEDGE_PW_STATIC_MIN` | 渲染超时（默认 45s）/ 静态文本阈值（默认 400 字） |
| `KNOWLEDGE_TRANSCRIPT_URL` | 字幕接口（可逗号分隔多地址）；留空自动按 `127.0.0.1:8002 → https://wkeeli.cn/yt/api/transcript → 180.76.180.249:8002` 回退 |
| `KNOWLEDGE_TRANSCRIPT_LANG` | 字幕接口 `lang`，默认 `zh`；置空不传 |
| `KNOWLEDGE_TRANSCRIPT_TIMEOUT` | 字幕接口超时，默认 `60` 秒 |
| `KNOWLEDGE_VIDEO_CHARS` | 视频/字幕文本参与整理的上限，默认 `10000` 字符 |

- 改环境变量：改本地 `.env`（或直接改服务器 `.env`）→ 同步到 `/opt/knowledge/.env` → `chmod 600` → **重启 knowledge** 生效。
- `.env.example` 是模板（含 `KNOWLEDGE_TRANSCRIPT_LANG=zh` / `KNOWLEDGE_TRANSCRIPT_TIMEOUT=60` 等）；本地 `.env` 与服务器 `.env` 键集合可能不同，部署前先核对，别用一份覆盖掉另一份。
- 外部依赖（不在本仓库部署）：
  - 百炼模型网关（`BAILIAN_BASE_URL`）；
  - `/pw/` 无头浏览器渲染服务（`127.0.0.1:18003`，frp 到 dev 机）；
  - 字幕接口 `/yt/api/transcript`（wkeeli-tools get_transcript，跑在 dev 机 `180.76.180.249:8002`，由 Caddy `/yt/*` 暴露）；
  - SSO（`wkeeli-sso`）、Caddy。

### 3.4 部署命令（手工等价流程，当前实际使用）

> 仓库里的 `deploy/deploy.sh` 是一键版：`npm install && npm run build` → scp `app.py db.py ai.py requirements.txt`（若本地有 `.env` 也 scp）→ 替换 `/opt/knowledge/dist` → `systemctl restart knowledge`。**它不装依赖、不备份 DB、不跑测试/验证、不清理测试节点**；日常按改动最小化手工 scp + 验证更稳。

**只改后端（`app.py` / `db.py` / `ai.py`）**：

```powershell
cd "C:\Users\26876\Desktop\知识体系"
python -c "import ast; [ast.parse(open(f,encoding='utf-8').read()) for f in ('ai.py','app.py','db.py')]; print('syntax ok')"
scp ai.py app.py db.py aliyun:/opt/knowledge/
ssh aliyun "systemctl restart knowledge; sleep 2; systemctl is-active knowledge; curl -s http://127.0.0.1:8350/healthz"
```

- 只传改动过的 `.py` 即可；有 DB 迁移（新列/新表）时重启会自动迁移，**迁移前先备份 DB**。

**只改前端（`frontend/src/**`）**：

```powershell
cd "C:\Users\26876\Desktop\知识体系\frontend"
npm run build            # 或 npx vite build；产物 frontend/dist/
ssh aliyun "rm -rf /opt/knowledge/dist && mkdir -p /opt/knowledge/dist"
scp -r dist/* aliyun:/opt/knowledge/dist/
```

- 纯静态产物，**不需要重启 knowledge**；但必须**整目录替换**（见坑 5.2）。
- 若同时改前后端：先前端构建上传，再 scp 后端 + 重启，一次验证。

**改 `.env` / 新增环境变量**：

```powershell
scp .env aliyun:/opt/knowledge/.env
ssh aliyun "chmod 600 /opt/knowledge/.env; systemctl restart knowledge; sleep 2; systemctl is-active knowledge"
```

**改 Caddy 路由**：

```bash
ssh aliyun
cp -a /etc/caddy/Caddyfile /etc/caddy/Caddyfile.bak-$(date +%Y%m%d-%H%M%S)
# 编辑：wkeeli.cn { ... } 块内、reverse_proxy localhost:5000 之前
caddy validate --config /etc/caddy/Caddyfile && systemctl reload caddy
```

**依赖变更（`requirements.txt`）**：

```powershell
scp requirements.txt aliyun:/opt/knowledge/
ssh aliyun "/opt/knowledge/.venv/bin/pip install -r /opt/knowledge/requirements.txt && systemctl restart knowledge"
```

**一次性初始化（新服务器才用）**：`bash deploy/setup-server.sh`（建目录 / venv / 装依赖 / 装 systemd unit）→ 手动加 Caddy 路由 → 上传 `.env` → `bash deploy/deploy.sh`。

### 3.5 部署后验证清单

```bash
# 1) 服务与健康
ssh aliyun "systemctl is-active knowledge; curl -s http://127.0.0.1:8350/healthz"

# 2) 接口
ssh aliyun "curl -s http://127.0.0.1:8350/api/tree | head -c 200"
ssh aliyun "curl -s http://127.0.0.1:8350/api/node/1 | head -c 200"

# 3) 页面（服务器本机绕过 SSO）
ssh aliyun "curl -sk -o /dev/null -w 'page:%{http_code}\n' --resolve wkeeli.cn:443:127.0.0.1 https://wkeeli.cn/know/"
ssh aliyun "curl -sk --resolve wkeeli.cn:443:127.0.0.1 https://wkeeli.cn/know/ | grep -o 'index-[A-Za-z0-9_-]*\.js'"

# 4) 外网入口（从本机执行；返回 303 到 /login 是 SSO 正常行为）
curl.exe -sI https://wkeeli.cn/know/ | Select-String -Pattern 'HTTP/|Location'

# 5) 日志（近期错误、抓取/整理/字幕/删除等）
ssh aliyun "journalctl -u knowledge -n 100 --no-pager | tail -40"

# 6) 关键功能（按本次改动选做，测试后清理测试节点）
#    例：POST /api/ai/chat、/api/trash、/api/node/<id> 等（见 README 接口表）
```

- 前端绑定检查：`/know/` 的 `index.html` 引用的 `static/index-<hash>.js|css` 必须存在（`curl -sk .../static/<file> -o /dev/null -w '%{http_code}'`）。
- 浏览器级验证（无头 Chrome + SSH 隧道）：本地建隧道 `ssh -N -L 18350:127.0.0.1:8350 aliyun`，用 CDP 脚本打开 `http://127.0.0.1:18350/`（或 `#/n/<id>`）检查标题/摘要/术语/链接/JS 错误。本次会话即用此方式；临时脚本放 `%TEMP%`。
- 改动涉及 DB/清理时：`sqlite3 /opt/knowledge/data/knowledge.db 'PRAGMA integrity_check;'` 并核对 tree 统计。

---

## 4. 平时一次改动的标准流程

> 原则：**先记录基线 → 小步改 → 本地验证 → commit+push → 只传改动文件 → 重启/构建 → 线上验证 → 清理测试数据 → 确认远端同步**。

1. **记录基线**
   - 记录当前 tree 统计与相关节点（例：`curl -s .../api/tree`、`/api/node/<id>`、`/api/trash`），避免测试后误删/漏删。
   - 涉及 DB 结构或批量数据：先备份 DB（`cp -a knowledge.db knowledge.db.bak-...`）。
2. **本地改代码**
   - 后端：`ai.py`（抓取/模型/提示词）、`app.py`（接口/对话状态机/去重）、`db.py`（表结构/存储/知识上下文），前端：`frontend/src/**`，文档：`README.md`/`docs/**`。
   - 改提示词/规则时同步看 `README.md` 的「功能/已知取舍」。
3. **本地验证**
   - 语法：`python -c "import ast; ..."`；后端本地起 `python app.py`（http://127.0.0.1:8340，注意先杀掉旧的 `python.exe app.py` 进程）；前端 `cd frontend && npm run dev`（5173，代理 `/api`、`/uploads` 到 8340）。
   - 单元/抓取测试：在服务器用 `/opt/knowledge/.venv/bin/python` 直接 import `ai`/`db` 调函数（如 `ai.fetch_url_text`、`db.knowledge_text`），比反复调 API 快。
   - UI：本地看或构建后经隧道无头浏览器验证。
   - 不碰生产数据的测试：用临时数据目录+端口起临时实例，例如：
     ```bash
     cd /opt/knowledge && setsid env KNOWLEDGE_DATA=/tmp/know-test \
       KNOWLEDGE_TRANSCRIPT_URL=http://127.0.0.1:9/transcript \
       /opt/knowledge/.venv/bin/gunicorn --workers 1 --timeout 240 --bind 127.0.0.1:8353 app:app \
       >/tmp/know-test.log 2>&1 </dev/null &
     # 测完：pkill -f 'bind 127.0.0.1:8353'; rm -rf /tmp/know-test /tmp/know-test.log
     ```
4. **commit + push（AGENTS.md）**
   - `git add -A; git commit -m "...";` 用代理 push；确认远端与本地一致、`git status` 干净。
   - 仅改数据/线上 DB 的操作不会进 git；只改文档也要 commit+push（本次即如此）。
5. **部署**（按改动类型选 3.4 命令；后端/环境变量/Caddy 变更需要重启或 reload，纯前端不需要重启）。
6. **线上验证**（按 3.5 清单；跑一次本次改动的关键路径：整理/提问/删除/字幕/抓取等）。
7. **清理测试数据**
   - 优先用临时库/临时实例；若必须在生产测：
     - 测前记录 tree 统计与目标节点 id；
     - 测后删除本次创建的测试节点/空领域；删除接口是**软删除**（进回收站，可用 `POST /api/node/<id>/restore` 恢复）；要彻底消失再 SQL 处理；
     - **绝不删除用户已有节点**（历史上曾误删 #62、对重复 #22 做软删，教训：删除前先确认是否用户数据）；
     - 复核 `GET /api/tree` 统计恢复基线、`/api/trash` 仅保留已知旧条目；`PRAGMA integrity_check`=ok。
8. **收尾**
   - `git status --short` 为空；远端 main 已含本次提交；若测试中有临时文件/隧道/临时实例，全部清理（`job_kill`/`pkill`、`rm -rf /tmp/...`）。
   - 向任务来源回报：改动文件/行为变化/测试结果/节点状态/提交 hash。

### 改动类型 → 需要做什么（速查）

| 改动 | 本地构建 | 上传 | 重启服务 | 其它 |
| --- | --- | --- | --- | --- |
| `app.py`/`db.py`/`ai.py` | 语法/功能测试 | scp 对应 `.py` | **必须** `systemctl restart knowledge` | 新列/表重启自动迁移；先备份 DB |
| `frontend/src/**` | `npm run build` | 整目录替换 `/opt/knowledge/dist` | 不需要 | 强刷浏览器；检查新 hash 资源 |
| `.env` / 新环境变量 | 更新 `.env.example` | scp `.env`，chmod 600 | **必须**重启（读 env） | 本地/服务器键集合核对 |
| DB 数据（节点/摘要/术语等） | 先备份 | — | 不需要（写库直接生效） | 合并/去重/软删/恢复用 API；直改 SQL 前备份 |
| Caddy 路由 | — | 编辑 `/etc/caddy/Caddyfile` | 不需要 | `caddy validate` + `systemctl reload caddy`；改前备份 |
| `requirements.txt` | — | scp | **必须**重启 | 服务器 `.venv/bin/pip install -r` |
| 文档/README | — | — | 不需要 | commit+push 即可 |

---

## 5. 常见坑（血泪清单）

1. **后端改动必须重启**：gunicorn 不热重载；只 scp 不 restart 等于没上线（`db.init_db()` 迁移也不会跑）。
2. **前端必须整目录替换**：每次构建 hash 变化且旧 bundle 会被清掉；只拷新 js 不换 `index.html` 会 404。`index.html`/js 已是 `cache-control: no-cache`，浏览器一般会自动更新，但看到旧页面就 `Ctrl+F5`。
3. **push ≠ 上线**：GitHub 没有 CI/自动部署；服务器无 `.git`，不会拉代码。别以为 push 完事。
4. **别把本地 `.env` 盲目覆盖服务器**：`deploy/deploy.sh` 会用本地 `.env` 覆盖 `/opt/knowledge/.env`；本地/服务器键集合可能不同（如字幕变量、旧 `KNOWLEDGE_VL_MODEL`）。改 env 前先 diff 键名；`.env` 权限 600；不要把 key 写进文档/回报。
5. **本地测试数据/文件别带上线**：只 scp 指定代码/前端产物/.env；绝不 scp `data/`（本地库与线上库不同）；`deploy.sh` 也不传 `data/`。
6. **测试节点要清、别误删用户节点**：测试前记录基线；生产测试后核对 tree 统计；删除前确认不是用户数据（历史教训：#62 被当测试节点硬删、#22 与 #78 同视频重复软删）。软删除可在 `/api/trash` 恢复；硬删不可恢复。
7. **去重逻辑别绕开**：B 站同 BV / YouTube 同视频 / 小红书同 noteId / 同 URL 再整理会合并更新（`app._prepare_video_merge`）；新视频才新建。测试时注意别制造同视频重复节点；合并会更新摘要/术语/等级/链接但保留原标题/领域。
8. **PowerShell 引号陷阱**：在 Windows 上把复杂 `ssh aliyun "…sqlite3…"`、内嵌 python/JSON 直接写在命令行很容易 `unexpected EOF`/解析错；**把脚本写成临时 .sh/.py 文件，scp 过去再执行**，用完 `rm`（本会话多次踩坑）。
9. **Windows 本地旧进程**：本地 8340 若被旧 `python.exe app.py` 占着，改代码后测试看到的还是旧逻辑；重启本地服务前先结束旧的 `app.py` 进程。
10. **git 推送环境**：直连 GitHub 不通，必须 `HTTPS_PROXY=http://127.0.0.1:7897`；证书报错时用 `git -c http.sslVerify=false push`（临时，不改全局）；`ls-remote`/API 偶发 502，重试；push 后确认远端 commit。
11. **Caddy 路由位置**：`/know/*` 必须在 `wkeeli.cn { ... }` 块内、兜底 `reverse_proxy localhost:5000` 之前；放错块（如 attu）会 404；改前备份 Caddyfile，改后 `caddy validate` + `reload`。
12. **外网 303 不是故障**：浏览器/普通客户端访问 `/know/` 会 303 到 SSO 登录；服务器本机/白名单位置访问 200。测试页面/接口用服务器本机或 `--resolve`。
13. **别死等外部接口**：`/yt/api/transcript` 对 B 站长视频可能 40–90s（≥2h 直接降级元数据）；YouTube 可能人机校验；`/pw/` 渲染慢（~6–20s）；Bailian 欠费会 400 Arrearage。看 `journalctl -u knowledge` 的 `transcript`/`video`/`xhs`/`url fetch`/`organize failed` 日志定位；必要时用临时实例把外部依赖指向死端口验证降级。
14. **DB 备份与恢复**：当前无自动备份；批量 SQL/迁移前手动 `cp -a` 带时间戳备份；恢复需先停服务再覆盖。旧备份（`knowledge.db.bak-*`）可定期清理，别误删当前库。
15. **SQLite 直改后要提交/commit？** 数据改动不属于 git；只改代码/文档才 commit。直改前 `PRAGMA integrity_check`，改后核对 tree/节点；避免与线上请求并发写（短事务）。
16. **`/api/tree` 只有域/节点计数，不含 level/terms/transcript**：要验证节点详情用 `/api/node/<id>` 或浏览器。
17. **测试清理的“回收站”**：`DELETE /api/node/<id>` 是软删，会留在 `/api/trash`；要求“彻底清理测试数据”时用 SQL 硬删（`DELETE FROM nodes WHERE id IN (...)`）并确认 `deleted_at` 状态、tree 基线；同时清 `pending_organize`/`pending_deletions` 残留（如测试过等级询问/删除确认）。
18. **服务重启/启动失败排查**：`systemctl status knowledge`、`journalctl -u knowledge -n 100`；常见为语法错误、缺列（未重启跑迁移）、环境变量缺失、端口占用（`ss -lntp | grep 8350`）。
19. **`.env` 读入时机**：`ai.load_env()` 在 import 时读；改 `.env` 后必须重启进程才生效。
20. **前端 Node 版本**：本地 Node v24、服务器不需要 Node（只托管构建产物）；Vite 8 构建注意 `base: "./"`、`assetsDir: "static"`。

---

## 6. 快速命令卡片

```powershell
# ── 本地 ──
cd "C:\Users\26876\Desktop\知识体系"
git status --short
python -c "import ast; [ast.parse(open(f,encoding='utf-8').read()) for f in ('ai.py','app.py','db.py')]; print('syntax ok')"

# ── push（含代理/证书绕过） ──
$env:HTTPS_PROXY="http://127.0.0.1:7897"; $env:HTTP_PROXY="http://127.0.0.1:7897"
git add -A; git commit -m "fix: ..."; git -c http.sslVerify=false push

# ── 后端部署 ──
scp ai.py app.py db.py aliyun:/opt/knowledge/
ssh aliyun "systemctl restart knowledge; sleep 2; systemctl is-active knowledge; curl -s http://127.0.0.1:8350/healthz"

# ── 前端部署 ──
cd frontend; npm run build; cd ..
ssh aliyun "rm -rf /opt/knowledge/dist && mkdir -p /opt/knowledge/dist"
scp -r frontend/dist/* aliyun:/opt/knowledge/dist/

# ── 验证 ──
ssh aliyun "curl -s http://127.0.0.1:8350/api/tree | head -c 120; echo"
ssh aliyun "curl -sk -o /dev/null -w 'page:%{http_code}\n' --resolve wkeeli.cn:443:127.0.0.1 https://wkeeli.cn/know/"
ssh aliyun "journalctl -u knowledge -n 80 --no-pager | tail -30"
```

```bash
# ── 服务器 ──
ssh aliyun
systemctl status knowledge --no-pager
sqlite3 /opt/knowledge/data/knowledge.db 'PRAGMA integrity_check;'
sqlite3 -separator ' | ' /opt/knowledge/data/knowledge.db "SELECT id,parent_id,name,level,deleted_at FROM nodes ORDER BY id;"
cp -a /opt/knowledge/data/knowledge.db /opt/knowledge/data/knowledge.db.bak-$(date +%Y%m%d-%H%M%S)
```

```bash
# ── 无头浏览器验证（本地） ──
# 终端 A：
ssh -N -L 18350:127.0.0.1:8350 aliyun
# 终端 B：用 CDP 脚本打开 http://127.0.0.1:18350/ 或 #/n/<id>（Chrome: C:/Program Files/Google/Chrome/Application/chrome.exe）
```

---

## 7. 相关文件索引

| 文件 | 作用 |
| --- | --- |
| `AGENTS.md` | 开发后必须 push GitHub、确认远端同步 |
| `README.md` | 功能/接口/配置/部署/常见问题（面向使用与运维的总说明） |
| `deploy/deploy.sh` | 一键构建+scp+重启（注意其覆盖 `.env`、不装依赖、不验证） |
| `deploy/setup-server.sh` | 新服务器一次性初始化（目录/venv/依赖/systemd unit） |
| `deploy/knowledge.service` | systemd unit 原件（服务器 `/etc/systemd/system/knowledge.service`） |
| `deploy/Caddyfile.snippet` | `/know/*` Caddy 片段 |
| `deploy/insert_caddy_route.py` | 把 Caddy 片段插到 fallback 前的辅助脚本 |
| `docs/DEV-WORKFLOW.md` | 本文（开发/部署流程） |

> 备注：本文写于 2026-12-16，仅记录流程与现状；代码/配置变更后请同步更新本文件与 `README.md`。
