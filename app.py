"""知识体系 · 后端（Flask）

- /api/tree            领域/知识点（默认过滤软删除）
- /api/node/<id>       节点详情（软删除的 404）
- DELETE /api/node/<id> 软删除知识点（?cascade=1 才级联删子节点）
- GET /api/trash       回收站（软删除节点列表）
- POST /api/node/<id>/restore 恢复软删除节点（?cascade=1 恢复子节点）
- /api/ai/chat         AI 对话：
                       mode=organize（默认带附件/链接）：把 图片 / 文件 / 链接 / 文本 / 音频 / 视频
                       按 初级/中级/高级/顶级 分级整理入库
                       mode=ask：基于知识库回答
                       另外支持「删除 XX」的 AI 删除流程（候选确认 → 级联确认 → 软删除）
- /uploads/<file>      原始附件
- /static/<file>       前端构建产物
"""

import hashlib
import json
import logging
import os
import re
import uuid
from contextlib import contextmanager

from flask import Flask, g, jsonify, request, send_from_directory

import ai
import db

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(BASE_DIR, "dist")

logger = logging.getLogger("knowledge")
if not logging.getLogger().handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

ai.load_env()
db.init_db()

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024 * 1024

MAX_ATTACHMENTS = 6
MAX_IMAGE = 10 * 1024 * 1024
MAX_AUDIO = 30 * 1024 * 1024
MAX_VIDEO = 30 * 1024 * 1024
MAX_DOC = 20 * 1024 * 1024

IMAGE_EXTS = {"png", "jpg", "jpeg", "gif", "webp", "bmp"}
AUDIO_EXTS = {"mp3", "wav", "m4a", "ogg", "aac", "flac", "opus"}
VIDEO_EXTS = {"mp4", "mov", "webm", "mkv", "m4v"}
DOC_EXTS = {"pdf", "docx", "txt", "md", "markdown"}

EXT_MIME = {
    "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
    "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp",
    "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4",
    "ogg": "audio/ogg", "aac": "audio/aac", "flac": "audio/flac", "opus": "audio/opus",
    "mp4": "video/mp4", "mov": "video/quicktime", "webm": "video/webm",
    "mkv": "video/x-matroska", "m4v": "video/x-m4v",
}


@contextmanager
def open_db():
    conn = db.connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def fail(message, status=400):
    return jsonify({"error": message}), status


@app.after_request
def ensure_chat_session(response):
    """AI 删除确认流程要靠会话 cookie 记住待确认状态。"""
    session_id = getattr(g, "chat_session_id", "")
    if session_id:
        response.set_cookie(
            "knowledge_chat_sid",
            session_id,
            max_age=30 * 24 * 3600,
            httponly=True,
            samesite="Lax",
            path="/",
        )
    return response


def chat_session_id():
    session_id = request.cookies.get("knowledge_chat_sid") or getattr(g, "chat_session_id", "")
    if not session_id:
        session_id = uuid.uuid4().hex
    g.chat_session_id = session_id
    return session_id


@app.errorhandler(413)
def too_large(_error):
    return fail("附件太大了（单次合计不能超过 64MB）。", 413)


@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return fail("接口不存在。", 404)
    return error


@app.errorhandler(500)
def server_error(_error):
    return fail("服务器开小差了，请稍后再试。", 500)


# ---------- 页面与静态资源 ----------


@app.get("/healthz")
def healthz():
    return jsonify({"ok": True})


@app.get("/")
def index():
    return send_from_directory(DIST_DIR, "index.html")


@app.get("/static/<path:filename>")
def static_files(filename):
    return send_from_directory(os.path.join(DIST_DIR, "static"), filename)


@app.get("/uploads/<path:filename>")
def uploaded_files(filename):
    return send_from_directory(db.UPLOAD_DIR, filename)


# ---------- 知识接口 ----------


@app.get("/api/tree")
def api_tree():
    with open_db() as conn:
        return jsonify({"tree": db.tree(conn), "stats": db.stats(conn)})


@app.get("/api/node/<int:node_id>")
def api_node(node_id):
    with open_db() as conn:
        detail = db.node_detail(conn, node_id)
    if detail is None:
        return fail("节点不存在。", 404)
    return jsonify(detail)


@app.delete("/api/node/<int:node_id>")
def api_delete_node(node_id):
    cascade = (request.args.get("cascade") or "").lower() in ("1", "true", "yes")
    with open_db() as conn:
        ok, message, deleted, child_count = db.soft_delete(conn, node_id, cascade=cascade)
    if not ok:
        if child_count:
            return fail(f"其下有 {child_count} 个子节点，默认不级联删除；确认级联请传 cascade=1。", 400)
        return fail(message or "删除失败。", 400)
    return jsonify({"ok": True, "deleted": deleted, "count": len(deleted), "cascade": cascade})


@app.get("/api/trash")
def api_trash():
    with open_db() as conn:
        items = db.list_deleted(conn)
    return jsonify(
        {
            "items": [
                {
                    "id": item["id"],
                    "name": item["name"],
                    "level": item["level"],
                    "domain": item["parent_name"],
                    "deleted_at": item["deleted_at"],
                    "children": item["deleted_children"],
                }
                for item in items
            ]
        }
    )


@app.post("/api/node/<int:node_id>/restore")
def api_restore_node(node_id):
    cascade = (request.args.get("cascade") or "").lower() in ("1", "true", "yes")
    with open_db() as conn:
        ok, message, restored, parent_deleted = db.restore_node(conn, node_id, cascade=cascade)
    if not ok:
        return fail(message or "恢复失败。", 400)
    payload = {"ok": True, "restored": restored, "count": len(restored), "cascade": cascade}
    if parent_deleted:
        payload["note"] = "上级节点仍在回收站，恢复上级后才会重新出现在列表里。"
    return jsonify(payload)


# ---------- AI ----------


def parse_history(raw):
    try:
        value = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(value, list):
        return []
    cleaned = []
    for item in value[-12:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            cleaned.append({"role": role, "content": content.strip()})
    return cleaned


def classify_upload(upload):
    """按 mimetype / 扩展名判断附件类型。"""
    filename = upload.filename or ""
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    mime = (upload.mimetype or "").lower()
    if mime.startswith("image/") or ext in IMAGE_EXTS:
        kind = "image"
    elif mime.startswith("audio/") or ext in AUDIO_EXTS:
        kind = "audio"
    elif mime.startswith("video/") or ext in VIDEO_EXTS:
        kind = "video"
    elif ext in DOC_EXTS:
        kind = "doc"
    else:
        kind = "unknown"
    if not mime or mime == "application/octet-stream":
        mime = EXT_MIME.get(ext, "")
    return kind, mime, ext


def save_upload(data, ext):
    digest = hashlib.sha256(data).hexdigest()[:20]
    filename = f"{digest}.{ext}" if ext else digest
    os.makedirs(db.UPLOAD_DIR, exist_ok=True)
    path = os.path.join(db.UPLOAD_DIR, filename)
    if not os.path.exists(path):
        with open(path, "wb") as handle:
            handle.write(data)
    return f"uploads/{filename}"


def ask_mode(message, history):
    if not message:
        return fail("提问模式请直接输入问题。", 400)
    try:
        with open_db() as conn:
            context = db.knowledge_text(conn)
        reply = ai.answer_question(message, history, context)
    except ai.AIError as error:
        logger.warning("ask failed: %s", error)
        return fail(str(error), 502)
    except Exception:
        logger.exception("ask crashed")
        return fail("回答时出错了，请稍后重试。", 500)
    return jsonify({"reply": reply, "changes": []})


def level_hint(message):
    """识别用户指定的等级，返回 (level, 原始短语)。

    - 与链接紧邻的等级词（连写「URL顶级」/ 空格「URL 顶级」/ 级别在前「顶级 URL」）→ 作为等级；
    - 没有链接时，只认「按/算/记为/定为/作为/都是/全部/分级为/级别为」这类明确指令；
    - 纯文字里随便出现的「顶级」不当成等级指定，避免误判。
    """
    text = message or ""
    for match in ai.URL_TOKEN_RE.finditer(text):
        token = match.group(0)
        cleaned = ai.extract_urls(token)
        if not cleaned:
            continue
        rest = token[len(cleaned[0]):].strip()
        before = text[: match.start()].rstrip()
        after = text[match.end():].lstrip()
        for level in ai.LEVEL_WORDS:
            if rest.startswith(level) or before.endswith(level) or after.startswith(level):
                return level, level
    marker = re.search(
        r"(?:按|按照|算|记为|定为|作为|都是|全部|分级为|级别为)\s*(初级|中级|高级|顶级)",
        text,
    )
    if marker:
        return marker.group(1), marker.group(0).strip()
    return "", ""


LEVEL_BY_DIGIT = {"1": "初级", "2": "中级", "3": "高级", "4": "顶级"}


def level_from_reply(text):
    """从用户回复里识别等级：数字 1-4 或 初级/中级/高级/顶级。"""
    value = (text or "").strip()
    if not value:
        return ""
    for level in ai.LEVEL_WORDS:
        if level in value:
            return level
    match = re.match(r"^(?:选|要|第|就)?\s*([1-4])\s*[。.!！]?$", value)
    if match:
        return LEVEL_BY_DIGIT[match.group(1)]
    return ""


def level_question():
    return (
        "内容已经整理好了，请选择等级：1 初级 / 2 中级 / 3 高级 / 4 顶级"
        "（回复数字或等级名；回复「取消」放弃，不会入库）。"
    )


def store_reply(results, links_meta):
    """整理入库后的统一回复（等级由用户指定/确认，不再有模型判级理由）。"""
    domains = []
    level_counts = {}
    merged = 0
    for result in results:
        if result["category"] not in domains:
            domains.append(result["category"])
        level_counts[result["level"]] = level_counts.get(result["level"], 0) + 1
        if result["action"] != "created":
            merged += 1

    if len(results) == 1:
        result = results[0]
        if result["action"] == "created":
            reply = f"已整理进「{result['category']}」→「{result['title']}」（{result['level']}）。"
        else:
            reply = (
                f"「{result['category']}」下已有「{result['title']}」（{result['level']}），"
                "已更新摘要 / 来源，没有重复入库。"
            )
        if links_meta:
            reply += " 原链接已附在这条知识点上。"
    else:
        level_text = "、".join(f"{level} {count} 条" for level, count in level_counts.items())
        reply = f"已按分级整理 {len(results)} 条（{level_text}），归入「{'、'.join(domains)}」。"
        if merged:
            reply += f"其中 {merged} 条合并到了已有知识点。"

    changes = [
        {"label": f"{result['level']} · {result['title']}", "href": f"#/n/{result['node_id']}"}
        for result in results[:6]
    ]
    return jsonify({"reply": reply, "changes": changes})


# ---------- 同视频去重（B 站同 BV / YouTube 同视频） ----------


def _canonical_identity_url(identity):
    """视频类身份 → 规范链接；小红书/普通链接返回空（保留原链接）。"""
    if not identity:
        return ""
    kind, value = identity
    if kind == "bilibili":
        return "https://www.bilibili.com/video/" + value
    if kind == "youtube":
        return "https://www.youtube.com/watch?v=" + value
    return ""


def _build_merged_links(node, identities, links_meta, title):
    """合并后的链接：同视频旧链接规范成 canonical，保留其它链接，再补短链与规范链接。"""
    result = []
    seen = set()
    seen_ids = set()
    for link in node.get("links") or []:
        url = str((link or {}).get("url") or "").strip()
        if not url:
            continue
        identity = ai.link_identity(url)
        if identity in identities:
            clean = _canonical_identity_url(identity) or url
            if clean and clean not in seen:
                result.append({"url": clean, "title": (link or {}).get("title") or title})
                seen.add(clean)
                seen_ids.add(identity)
        elif url not in seen:
            result.append({"url": url, "title": (link or {}).get("title") or ""})
            seen.add(url)
    for link in links_meta or []:
        url = str((link or {}).get("url") or "").strip()
        if not url:
            continue
        identity = ai.link_identity(url)
        canonical = _canonical_identity_url(identity)
        if identity in identities and identity in seen_ids and not canonical:
            continue  # 同小红书 / 普通链接已存在，避免重复
        if url not in seen:
            result.append({"url": url, "title": (link or {}).get("title") or title})
            seen.add(url)
            if identity:
                seen_ids.add(identity)
    for identity in identities:
        canonical = _canonical_identity_url(identity)
        if canonical and canonical not in seen:
            result.append({"url": canonical, "title": title})
            seen.add(canonical)
    return result


def _prepare_video_merge(conn, items, links_meta, urls):
    """整理出 1 条时：同 BV / 同视频 / 同小红书笔记 / 同 URL 已有节点 → 改写成合并目标（不改 title/domain/层级）。"""
    if len(items) != 1 or not urls:
        return items, None
    identities = []
    for url in urls:
        identity = ai.link_identity(url)
        if identity and identity not in identities:
            identities.append(identity)
    if not identities:
        return items, None
    root = db.get_root(conn)
    root_id = root["id"] if root else -1
    rows = conn.execute(
        "SELECT * FROM nodes WHERE deleted_at = '' AND links != '[]' ORDER BY id"
    ).fetchall()
    target = None
    for row in rows:
        node = db.row_to_node(row)
        if not node["parent_id"] or node["parent_id"] == root_id:
            continue
        if db.children(conn, node["id"]):
            continue
        for link in node["links"]:
            identity = ai.link_identity((link or {}).get("url") or "")
            if identity in identities:
                target = node
                break
        if target:
            break
    if target is None:
        return items, None
    parent = db.get_node(conn, target["parent_id"])
    domain = parent["name"] if parent else "其他"
    item = dict(items[0])
    item["title"] = target["name"]
    item["category"] = domain
    item["domain"] = domain
    merged_links = _build_merged_links(target, identities, links_meta, target["name"])
    logger.info(
        "link dedupe hit node=%s identities=%s title=%s", target["id"], identities, target["name"]
    )
    return [item], {"node_id": target["id"], "links": merged_links}


def _store_with_video_dedupe(conn, items, attachments, links_meta, urls, level):
    """同视频去重后入库（新建或合并更新），并写回整理后的链接。"""
    items, merge_info = _prepare_video_merge(conn, items, links_meta, urls)
    results = [
        db.store_knowledge(conn, item, attachments, links=links_meta, force_level=level)
        for item in items
    ]
    if merge_info:
        db.update_node(
            conn,
            merge_info["node_id"],
            links=json.dumps(merge_info["links"], ensure_ascii=False),
        )
    return results


def pending_organize_dialog(session_id, message):
    """整理完成但用户还没指定等级时：等用户选等级再入库；支持取消。"""
    with open_db() as conn:
        pending = db.get_pending_organize(conn, session_id)
    if not pending:
        return None
    text = (message or "").strip()
    if text and (CANCEL_RE.match(text) or "取消" in text):
        with open_db() as conn:
            db.clear_pending_organize(conn, session_id)
        return jsonify({"reply": "已取消，这次内容没有入库。", "changes": []})

    level = level_from_reply(text)
    if not level:
        # 用户改发新的整理请求（带链接/「整理」）→ 放弃旧的暂存，走新流程
        if text and (ai.extract_urls(text) or "整理" in text):
            with open_db() as conn:
                db.clear_pending_organize(conn, session_id)
            return None
        return jsonify({"reply": level_question(), "changes": []})

    payload = pending["payload"] or {}
    items = payload.get("items") or []
    attachments = payload.get("attachments") or []
    links_meta = payload.get("links") or []
    urls = payload.get("urls") or []
    if not items:
        with open_db() as conn:
            db.clear_pending_organize(conn, session_id)
        return jsonify({"reply": "暂存内容丢了，请重新发一次要整理的内容。", "changes": []})
    try:
        with open_db() as conn:
            results = _store_with_video_dedupe(
                conn, items, attachments, links_meta, urls, level
            )
            db.clear_pending_organize(conn, session_id)
    except Exception:
        logger.exception("pending store crashed")
        return fail("入库时出错了，请稍后重试。", 500)
    return store_reply(results, links_meta)


def organize_mode(message, uploads):
    urls = ai.extract_urls(message)
    requested_level, requested_phrase = level_hint(message)
    instruction = " ".join(ai.URL_TOKEN_RE.sub(" ", message).split()) if urls else message.strip()
    media_parts = []
    texts = []
    transcripts = []
    attachments = []
    links_meta = []

    try:
        for upload in uploads[:MAX_ATTACHMENTS]:
            name = upload.filename or "附件"
            kind, mime, ext = classify_upload(upload)
            data = upload.read()
            if not data:
                continue
            if kind == "unknown":
                raise ai.AIError(f"暂不支持「{name}」这种文件，支持图片 / PDF / Word / 文本 / 音频 / 视频。")
            limit = {"image": MAX_IMAGE, "audio": MAX_AUDIO, "video": MAX_VIDEO, "doc": MAX_DOC}[kind]
            if len(data) > limit:
                raise ai.AIError(f"「{name}」太大了，单条不能超过 {limit // (1024 * 1024)}MB。")
            path = save_upload(data, ext or "bin")
            attachments.append({"path": path, "name": name, "kind": kind})
            if kind == "image":
                media_parts.append(ai.image_part(mime, data))
            elif kind == "audio":
                media_parts.append(ai.audio_part(mime, data, ext or "mp3"))
            elif kind == "video":
                media_parts.append(ai.video_part(mime, data))
            elif kind == "doc":
                text = ai.extract_document_text(name, data)
                texts.append((name, text))

        for url in urls[: ai.MAX_URLS]:
            title, text = ai.fetch_url_text(url)
            links_meta.append({"url": url, "title": title})
            texts.append((f"链接 {url}" + (f"（{title}）" if title else ""), text))
            transcript = ai.extract_transcript(text)
            if transcript:
                transcripts.append(transcript)

        if not media_parts and not texts:
            if not message:
                return fail("发点内容给我：图片、文件、链接、文本、音频、视频都行。", 400)
            # 纯文本：整段当内容整理，顺带识别「按高级 / 都是中级」这类要求
            texts.append(("用户输入", message))
            instruction = requested_phrase

        with open_db() as conn:
            categories = [item["name"] for item in db.children(conn, db.get_root(conn)["id"])]
        sources = [f"文件：{item['name']}（{item['kind']}）" for item in attachments]
        sources += [f"链接：{url}" for url in urls[: ai.MAX_URLS]]
        items = ai.organize(media_parts, texts, instruction, categories, sources)
        if transcripts:
            combined = "\n\n".join(transcripts)[:8000]
            for item in items:
                item["transcript"] = combined
    except ai.AIError as error:
        logger.warning("organize failed: %s", error)
        return fail(str(error), 400 if "暂不支持" in str(error) or "太大" in str(error) else 502)
    except Exception:
        logger.exception("organize crashed")
        return fail("整理时出错了，请稍后重试。", 500)

    if not items:
        return jsonify(
            {
                "reply": "没从这份内容里识别出可整理的知识点。可以补充一点文字说明，或换一份更具体的材料。",
                "changes": [],
            }
        )

    if not requested_level:
        session_id = chat_session_id()
        with open_db() as conn:
            db.save_pending_organize(
                conn,
                session_id,
                {
                    "items": items,
                    "attachments": attachments,
                    "links": links_meta,
                    "urls": urls[: ai.MAX_URLS],
                },
            )
        preview = "、".join(f"「{item['domain']}」→「{item['title']}」" for item in items[:3])
        return jsonify(
            {
                "reply": f"已整理出 {len(items)} 条：{preview}。\n{level_question()}",
                "changes": [],
            }
        )

    try:
        with open_db() as conn:
            results = _store_with_video_dedupe(
                conn,
                items,
                attachments,
                links_meta,
                urls[: ai.MAX_URLS],
                requested_level,
            )
    except Exception:
        logger.exception("store crashed")
        return fail("入库时出错了，请稍后重试。", 500)
    return store_reply(results, links_meta)


# ---------- AI 删除确认流程 ----------

DELETE_WORDS = re.compile(r"(删除|删掉|移除|删了|删一下|清除|去掉)")
CONFIRM_RE = re.compile(r"^(确认删除|确认|确定|执行删除|执行|删吧|删除吧|是的|好的|ok|OK)$")
CANCEL_RE = re.compile(r"^(取消|算了|不删|不用了|撤销|放弃)$")
CASCADE_RE = re.compile(r"(一并删除|级联删除|级联|连同子节点|全部删除|都删|一起删)")


def _target_line(node):
    domain = node.get("domain") or "领域"
    level = node.get("level") or ""
    suffix = f"（{level}）" if level else ""
    return f"{node['id']} | {domain} | {node['name']}{suffix}"


def _execute_delete(conn, session_id, targets, cascade):
    deleted = []
    for target in targets:
        ok, message, ids, _child_count = db.soft_delete(conn, target["id"], cascade=cascade)
        if ok:
            deleted.extend(ids)
        else:
            logger.info("delete skipped id=%s reason=%s", target["id"], message)
    db.clear_pending(conn, session_id)
    seen = set()
    unique = [nid for nid in deleted if not (nid in seen or seen.add(nid))]
    if not unique:
        return jsonify({"reply": "没有删除任何节点（可能已经不存在了）。", "changes": []})
    lines = ["已删除（软删除，可在回收站恢复）："]
    lines.extend(f"- {_target_line(target)}" for target in targets)
    extra = len(unique) - len(targets)
    if extra > 0:
        lines.append(f"（另含 {extra} 个子节点）")
    lines.append("恢复方式：GET /api/trash 查看回收站，POST /api/node/<id>/restore 恢复。")
    return jsonify({"reply": "\n".join(lines), "changes": []})


def _save_stage(conn, session_id, stage, targets, batch):
    db.save_pending(
        conn,
        session_id,
        stage,
        {"ids": [target["id"] for target in targets], "batch": batch},
    )


def _handle_pending(conn, session_id, pending, is_cascade):
    payload = pending.get("payload") or {}
    stage = pending.get("stage") or "confirm"
    ids = []
    for value in payload.get("ids") or []:
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            continue
    active = {node["id"]: node for node in db.active_nodes(conn)}
    targets = [active[i] for i in ids if i in active]
    if not targets:
        db.clear_pending(conn, session_id)
        return jsonify({"reply": "这些节点已经不存在了，已取消本次删除。", "changes": []})
    batch = bool(payload.get("batch")) or len(targets) > 1
    with_children = [t for t in targets if (t.get("children") or 0)]

    if stage == "confirm":
        if is_cascade:
            return jsonify({"reply": "请先回复「确认删除」确认要删的节点；需要级联时我会再单独问。", "changes": []})
        if batch:
            _save_stage(conn, session_id, "batch2", targets, True)
            lines = [f"将删除以下 {len(targets)} 个节点（批量操作，需二次确认）："]
            lines.extend(f"- {_target_line(target)}" for target in targets)
            lines.append("再次回复「确认删除」执行；回复「取消」放弃。")
            return jsonify({"reply": "\n".join(lines), "changes": []})
        if with_children:
            _save_stage(conn, session_id, "cascade", targets, False)
            target = targets[0]
            lines = [
                f"「{target['name']}」其下有 {target.get('children') or 0} 个子节点。",
                "默认不级联删除。回复「一并删除」确认连同子节点一起软删除；回复「取消」放弃。",
            ]
            return jsonify({"reply": "\n".join(lines), "changes": []})
        return _execute_delete(conn, session_id, targets, cascade=False)

    if stage == "batch2":
        if is_cascade:
            return jsonify({"reply": "批量删除请回复「确认删除」执行；需要级联时我会再单独问。", "changes": []})
        if with_children:
            _save_stage(conn, session_id, "cascade_batch", targets, True)
            lines = ["其中这些节点还有子节点："]
            lines.extend(
                f"- {_target_line(target)}（{target.get('children')} 个子节点）"
                for target in with_children
            )
            lines.append("回复「一并删除」确认级联删除全部；回复「取消」放弃。")
            return jsonify({"reply": "\n".join(lines), "changes": []})
        return _execute_delete(conn, session_id, targets, cascade=False)

    if stage in ("cascade", "cascade_batch"):
        if not is_cascade:
            return jsonify({"reply": "请回复「一并删除」确认级联删除，或回复「取消」放弃。", "changes": []})
        return _execute_delete(conn, session_id, targets, cascade=True)

    db.clear_pending(conn, session_id)
    return jsonify({"reply": "删除状态异常，已重置，请重新说一次要删除什么。", "changes": []})


def delete_dialog(session_id, message):
    """AI 删除流程；不是删除相关对话时返回 None（继续走普通问答/整理）。"""
    text = (message or "").strip()
    if not text:
        return None
    is_confirm = bool(CONFIRM_RE.match(text))
    is_cancel = bool(CANCEL_RE.match(text))
    is_cascade = bool(CASCADE_RE.search(text))
    with open_db() as conn:
        pending = db.get_pending(conn, session_id)
        if pending:
            if is_cancel:
                db.clear_pending(conn, session_id)
                return jsonify({"reply": "已取消删除，没有删除任何节点。", "changes": []})
            if is_confirm or is_cascade:
                return _handle_pending(conn, session_id, pending, is_cascade)
            db.clear_pending(conn, session_id)
        if not DELETE_WORDS.search(text) or len(text) > 200:
            return None
        nodes = db.active_nodes(conn)
    if not nodes:
        return jsonify({"reply": "知识库里目前没有可删除的节点。", "changes": []})
    try:
        parsed = ai.parse_delete_targets(text, nodes)
    except ai.AIError as error:
        logger.warning("delete parse failed: %s", error)
        return fail(str(error), 502)
    if not parsed.get("delete"):
        return None
    by_id = {node["id"]: node for node in nodes}
    targets = [by_id[i] for i in parsed.get("ids") or [] if i in by_id]
    if not targets:
        return jsonify(
            {"reply": "没找到与标题 / 领域匹配的节点，可以说得更具体一点。", "changes": []}
        )
    with open_db() as conn:
        _save_stage(conn, session_id, "confirm", targets, len(targets) > 1)
    lines = ["找到这些节点："]
    lines.extend(
        f"- {_target_line(target)}"
        + (f"（其下有 {target['children']} 个子节点）" if target.get("children") else "")
        for target in targets
    )
    lines.append("")
    lines.append("确认删除请回复「确认删除」；取消请回复「取消」。")
    if len(targets) > 1:
        lines.append("这次命中多个节点，会再确认一次。")
    changes = [
        {"label": f"{target['id']} · {target['name']}", "href": f"#/n/{target['id']}"}
        for target in targets[:6]
    ]
    return jsonify({"reply": "\n".join(lines), "changes": changes})


@app.post("/api/ai/chat")
def api_ai_chat():
    message = (request.form.get("message") or "").strip()[:6000]
    history = parse_history(request.form.get("history"))
    mode = (request.form.get("mode") or "").strip()

    uploads = [item for item in request.files.getlist("files") if item and item.filename]
    legacy = request.files.get("image")
    if legacy is not None and legacy.filename:
        uploads.append(legacy)

    if uploads:
        # 新的带附件整理请求优先，丢弃旧的「待选等级」暂存
        with open_db() as conn:
            db.clear_pending_organize(conn, chat_session_id())
    else:
        pending = pending_organize_dialog(chat_session_id(), message)
        if pending is not None:
            return pending
        dialog = delete_dialog(chat_session_id(), message)
        if dialog is not None:
            return dialog

    urls = ai.extract_urls(message)
    if not mode:
        mode = "organize" if (uploads or urls) else "ask"
    if mode == "ask":
        return ask_mode(message, history)
    return organize_mode(message, uploads)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8340"))
    app.run(host="127.0.0.1", port=port, debug=False)
