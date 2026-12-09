"""知识体系 · 后端（Flask）

- /api/tree            知识树
- /api/node/<id>       节点详情
- DELETE /api/node/<id> 删除叶子节点
- /api/ai/chat         AI 对话（带图 = 自动整理入库；纯文字 = 基于知识库问答）
- /uploads/<file>      原图
- /static/<file>       前端构建产物
"""

import hashlib
import json
import os
import traceback
from contextlib import contextmanager

from flask import Flask, jsonify, request, send_from_directory

import ai
import db

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(BASE_DIR, "dist")

ai.load_env()
db.init_db()

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024

IMAGE_TYPES = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/gif": "gif",
    "image/webp": "webp",
}
EXT_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
             "gif": "image/gif", "webp": "image/webp"}
MAX_IMAGE = 10 * 1024 * 1024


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
    return fail("图片不能超过 10MB。", 413)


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


# ---------- 知识树接口 ----------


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


def save_image(upload):
    mime = (upload.mimetype or "").lower()
    if mime not in IMAGE_TYPES:
        ext = os.path.splitext(upload.filename or "")[1].lower().lstrip(".")
        mime = EXT_TYPES.get(ext, "")
    if not mime:
        raise ai.AIError("只支持 PNG / JPG / GIF / WebP 图片。")
    data = upload.read()
    if not data:
        raise ai.AIError("图片是空的，换一张试试。")
    if len(data) > MAX_IMAGE:
        raise ai.AIError("图片不能超过 10MB。")
    ext = IMAGE_TYPES[mime]
    digest = hashlib.sha256(data).hexdigest()[:20]
    filename = f"{digest}.{ext}"
    os.makedirs(db.UPLOAD_DIR, exist_ok=True)
    full_path = os.path.join(db.UPLOAD_DIR, filename)
    if not os.path.exists(full_path):
        with open(full_path, "wb") as handle:
            handle.write(data)
    return data, mime, f"uploads/{filename}"


@app.post("/api/ai/chat")
def api_ai_chat():
    message = (request.form.get("message") or "").strip()[:2000]
    upload = request.files.get("image")
    history = parse_history(request.form.get("history"))

    if upload is not None and upload.filename is not None:
        try:
            data, mime, rel_path = save_image(upload)
        except ai.AIError as error:
            return fail(str(error), 400)

        try:
            with open_db() as conn:
                categories = [item["name"] for item in db.children(conn, db.get_root(conn)["id"])]
            info = ai.organize_image(data, mime, categories, user_note=message)
            with open_db() as conn:
                result = db.store_knowledge(conn, info, rel_path)
                node = db.get_node(conn, result["node_id"])
                point_count = len([line for line in node["content"].splitlines() if line.strip()])
        except ai.AIError as error:
            return fail(str(error), 502)
        except Exception:
            traceback.print_exc()
            return fail("整理这张图时出错了，请稍后重试。", 500)

        category = result["category"]
        title = result["title"]
        if result["action"] == "created":
            reply = f"已整理进「{category}」→「{title}」，共 {point_count} 个知识点。"
        elif result["added"]:
            reply = f"「{category}」下已有「{title}」，补充了 {result['added']} 个新知识点（现在共 {point_count} 个）。"
        else:
            reply = f"「{category}」下已有「{title}」，这张图里的知识点之前都收录过了，没有重复入库。"
        changes = [
            {"label": f"查看「{category} / {title}」", "href": f"#/n/{result['node_id']}"},
            {"label": "查看原图", "href": "./" + rel_path},
        ]
        return jsonify({"reply": reply, "changes": changes})

    if not message:
        return fail("发一句文字，或者拖一张图片给我。", 400)

    try:
        with open_db() as conn:
            context = db.knowledge_text(conn)
        reply = ai.answer_question(message, history, context)
    except ai.AIError as error:
        return fail(str(error), 502)
    except Exception:
        traceback.print_exc()
        return fail("回答时出错了，请稍后重试。", 500)
    return jsonify({"reply": reply, "changes": []})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8340"))
    app.run(host="127.0.0.1", port=port, debug=False)
