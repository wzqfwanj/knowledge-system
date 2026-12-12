"""知识体系 · 后端（Flask）

- /api/tree            领域/知识点
- /api/node/<id>       节点详情
- DELETE /api/node/<id> 删除知识点
- /api/ai/chat         AI 对话：
                       mode=organize（默认带附件/链接）：把 图片 / 文件 / 链接 / 文本 / 音频 / 视频
                       按 初级/中级/高级/顶级 分级整理入库
                       mode=ask：基于知识库回答
- /uploads/<file>      原始附件
- /static/<file>       前端构建产物
"""

import hashlib
import json
import logging
import os
import re
from contextlib import contextmanager

from flask import Flask, jsonify, request, send_from_directory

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
    with open_db() as conn:
        ok, message = db.delete_leaf(conn, node_id)
    if not ok:
        return fail(message, 400)
    return jsonify({"ok": True})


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
    """从用户消息里识别明确指定的等级，如「按高级整理」「这些都是初级」。"""
    match = re.search(r"(?:按|按照|归到|定为|作为|都是|全部)?\s*(初级|中级|高级|顶级)", message or "")
    if not match:
        return "", ""
    return match.group(1), match.group(0).strip()


def organize_mode(message, uploads):
    urls = ai.extract_urls(message)
    requested_level, requested_phrase = level_hint(message)
    instruction = " ".join(re.sub(r"https?://[^\s<>\"'）)】]+", " ", message).split()) if urls else message.strip()
    media_parts = []
    texts = []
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
        # 等级兜底：没有用户明确指定时，只按来源权威性落成「高级（官方）/中级（第三方）」，
        # 避免模型自由发挥出「顶级 / 初级」。
        if not requested_level:
            for item in items:
                level = str(item.get("level") or "")
                item["level"] = "高级" if level in ("高级", "顶级") else "中级"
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

    try:
        with open_db() as conn:
            results = [
                db.store_knowledge(
                    conn, item, attachments, links=links_meta, force_level=requested_level
                )
                for item in items
            ]
            point_counts = {}
            for result in results:
                node = db.get_node(conn, result["node_id"])
                point_counts[result["node_id"]] = len(
                    [line for line in node["content"].splitlines() if line.strip()]
                )
    except Exception:
        logger.exception("store crashed")
        return fail("入库时出错了，请稍后重试。", 500)

    domains = []
    level_counts = {}
    created = 0
    merged = 0
    for result in results:
        if result["category"] not in domains:
            domains.append(result["category"])
        level_counts[result["level"]] = level_counts.get(result["level"], 0) + 1
        if result["action"] == "created":
            created += 1
        else:
            merged += 1

    if len(results) == 1:
        result = results[0]
        count = point_counts.get(result["node_id"], len(result["points"]))
        reason = (items[0].get("level_reason") or "").strip()
        level_text = f"{result['level']}·{reason}" if reason else result["level"]
        if result["action"] == "created":
            reply = (
                f"已整理进「{result['category']}」→「{result['title']}」"
                f"（{level_text}），共 {count} 个知识点。"
            )
        elif result["added"]:
            reply = (
                f"「{result['category']}」下已有「{result['title']}」（{level_text}），"
                f"补充了 {result['added']} 个新知识点（现在共 {count} 个）。"
            )
        else:
            reply = (
                f"「{result['category']}」下已有「{result['title']}」（{level_text}），"
                "这份内容之前都收录过了，没有重复入库。"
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


@app.post("/api/ai/chat")
def api_ai_chat():
    message = (request.form.get("message") or "").strip()[:6000]
    history = parse_history(request.form.get("history"))
    mode = (request.form.get("mode") or "").strip()

    uploads = [item for item in request.files.getlist("files") if item and item.filename]
    legacy = request.files.get("image")
    if legacy is not None and legacy.filename:
        uploads.append(legacy)

    urls = ai.extract_urls(message)
    if not mode:
        mode = "organize" if (uploads or urls) else "ask"
    if mode == "ask":
        return ask_mode(message, history)
    return organize_mode(message, uploads)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8340"))
    app.run(host="127.0.0.1", port=port, debug=False)
