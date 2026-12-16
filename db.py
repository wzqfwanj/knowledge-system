"""SQLite 存储层：知识节点树。

表结构：nodes(id, parent_id, name, summary, content, images, files, links, level,
              source, deleted_at, created_at, updated_at)
- parent_id 为 NULL 的是根节点（知识体系）
- images / files / links 是 JSON 数组
- content 是旧版「知识点」文本（已不再生成/渲染，历史数据可能仍在）
- deleted_at 为空表示正常；非空表示软删除（可恢复），列表/接口默认过滤
- pending_deletions：AI 删除确认流程的待确认状态（按会话 cookie 隔离）
"""

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("KNOWLEDGE_DATA", os.path.join(BASE_DIR, "data"))
DB_PATH = os.path.join(DATA_DIR, "knowledge.db")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")

ROOT_NAME = "知识体系"
DEFAULT_CATEGORIES = ["量化分析", "ai infra"]
MAX_NAME = 40

# 领域内知识的分级（从浅到深）
LEVELS = ("初级", "中级", "高级", "顶级")

CN_TZ = timezone(timedelta(hours=8))


def now_text():
    return datetime.now(CN_TZ).strftime("%Y-%m-%d %H:%M")


def connect():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS nodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                parent_id INTEGER,
                name TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                terms TEXT NOT NULL DEFAULT '',
                transcript TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL DEFAULT '',
                images TEXT NOT NULL DEFAULT '[]',
                files TEXT NOT NULL DEFAULT '[]',
                links TEXT NOT NULL DEFAULT '[]',
                level TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'ai',
                deleted_at TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (parent_id) REFERENCES nodes(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS pending_deletions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                stage TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pending_organize (
                session_id TEXT PRIMARY KEY,
                payload TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            """
        )
        # 老库补列（server/local 已有数据时也能平滑升级；gunicorn 多 worker 并发时忽略重复列）
        columns = {row[1] for row in conn.execute("PRAGMA table_info(nodes)")}
        for column, ddl in (
            ("level", "ALTER TABLE nodes ADD COLUMN level TEXT NOT NULL DEFAULT ''"),
            ("files", "ALTER TABLE nodes ADD COLUMN files TEXT NOT NULL DEFAULT '[]'"),
            ("links", "ALTER TABLE nodes ADD COLUMN links TEXT NOT NULL DEFAULT '[]'"),
            ("deleted_at", "ALTER TABLE nodes ADD COLUMN deleted_at TEXT NOT NULL DEFAULT ''"),
            ("terms", "ALTER TABLE nodes ADD COLUMN terms TEXT NOT NULL DEFAULT ''"),
            ("transcript", "ALTER TABLE nodes ADD COLUMN transcript TEXT NOT NULL DEFAULT ''"),
        ):
            if column in columns:
                continue
            try:
                conn.execute(ddl)
            except sqlite3.OperationalError as error:
                if "duplicate column" not in str(error).lower():
                    raise
        root = conn.execute(
            "SELECT id FROM nodes WHERE parent_id IS NULL ORDER BY id LIMIT 1"
        ).fetchone()
        if root is None:
            ts = now_text()
            cur = conn.execute(
                "INSERT INTO nodes(parent_id, name, summary, content, images, source, created_at, updated_at)"
                " VALUES(NULL, ?, '', '', '[]', 'seed', ?, ?)",
                (ROOT_NAME, ts, ts),
            )
            root_id = cur.lastrowid
            for category in DEFAULT_CATEGORIES:
                conn.execute(
                    "INSERT INTO nodes(parent_id, name, summary, content, images, source, created_at, updated_at)"
                    " VALUES(?, ?, '', '', '[]', 'seed', ?, ?)",
                    (root_id, category, ts, ts),
                )
        conn.commit()


def rows(conn, sql, args=()):
    return conn.execute(sql, args).fetchall()


def row_to_node(row):
    return {
        "id": row["id"],
        "parent_id": row["parent_id"],
        "name": row["name"],
        "summary": row["summary"],
        "terms": row["terms"] or "",
        "transcript": row["transcript"] or "",
        "content": row["content"],
        "images": json.loads(row["images"] or "[]"),
        "files": json.loads(row["files"] or "[]"),
        "links": json.loads(row["links"] or "[]"),
        "level": row["level"] or "",
        "source": row["source"],
        "deleted_at": row["deleted_at"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def append_links(conn, node_id, links):
    """把来源链接挂到节点上（同 URL 只挂一次）。"""
    node = get_node(conn, node_id)
    if node is None or not links:
        return
    current = list(node["links"])
    known = {item.get("url") for item in current if isinstance(item, dict)}
    for item in links:
        url = (item or {}).get("url")
        if url and url not in known:
            current.append({"url": url, "title": item.get("title") or ""})
            known.add(url)
    update_node(conn, node_id, links=json.dumps(current, ensure_ascii=False))


def normalize_level(value):
    text = " ".join(str(value or "").split())
    if text in LEVELS:
        return text
    for level in LEVELS:
        if level in text:
            return level
    return "中级"


def get_root(conn):
    row = conn.execute(
        "SELECT * FROM nodes WHERE parent_id IS NULL ORDER BY id LIMIT 1"
    ).fetchone()
    return row_to_node(row) if row else None


def get_node(conn, node_id):
    row = conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()
    return row_to_node(row) if row else None


def children(conn, node_id, include_deleted=False):
    sql = "SELECT * FROM nodes WHERE parent_id = ?"
    if not include_deleted:
        sql += " AND deleted_at = ''"
    sql += " ORDER BY id"
    return rows(conn, sql, (node_id,))


def find_child(conn, parent_id, name):
    """按名称在同级里查找（忽略首尾空格，只找未删除的）。"""
    row = conn.execute(
        "SELECT * FROM nodes WHERE parent_id = ? AND trim(name) = ? AND deleted_at = ''"
        " ORDER BY id LIMIT 1",
        (parent_id, name.strip()),
    ).fetchone()
    return row_to_node(row) if row else None


def create_node(conn, parent_id, name, summary="", terms="", transcript="", content="", images=None,
                files=None, links=None, level="", source="ai"):
    ts = now_text()
    cur = conn.execute(
        "INSERT INTO nodes(parent_id, name, summary, terms, transcript, content, images, files, links, level, source, created_at, updated_at)"
        " VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            parent_id,
            clean_name(name),
            summary.strip(),
            terms.strip(),
            transcript.strip(),
            content.strip(),
            json.dumps(images or [], ensure_ascii=False),
            json.dumps(files or [], ensure_ascii=False),
            json.dumps(links or [], ensure_ascii=False),
            normalize_level(level) if level else "",
            source,
            ts,
            ts,
        ),
    )
    return cur.lastrowid


def clean_name(name):
    value = " ".join(str(name or "").split())
    return value[:MAX_NAME] or "未命名"


def update_node(conn, node_id, **fields):
    if not fields:
        return
    fields["updated_at"] = now_text()
    keys = ", ".join(f"{key} = ?" for key in fields)
    conn.execute(
        f"UPDATE nodes SET {keys} WHERE id = ?",
        (*fields.values(), node_id),
    )


def append_image(conn, node, rel_path):
    images = node["images"]
    if rel_path and rel_path not in images:
        images.append(rel_path)
        update_node(conn, node["id"], images=json.dumps(images, ensure_ascii=False))


def append_media(conn, node_id, attachments):
    """把来源图片/文件挂到节点上（同路径只挂一次）。"""
    node = get_node(conn, node_id)
    if node is None or not attachments:
        return
    images = list(node["images"])
    files = list(node["files"])
    known_files = {item.get("path") for item in files if isinstance(item, dict)}
    for item in attachments:
        path = item.get("path")
        if not path:
            continue
        if item.get("kind") == "image":
            if path not in images:
                images.append(path)
        elif path not in known_files:
            files.append({"path": path, "name": item.get("name") or path.split("/")[-1],
                          "kind": item.get("kind") or "file"})
            known_files.add(path)
    update_node(conn, node_id, images=json.dumps(images, ensure_ascii=False),
                files=json.dumps(files, ensure_ascii=False))


def similar_point(left, right):
    """忽略空格、大小写后做相似度比较，避免「与/和」这类近重复进库。"""
    a = "".join(str(left).split()).lower()
    b = "".join(str(right).split()).lower()
    if not a or not b:
        return False
    if a == b:
        return True
    return SequenceMatcher(None, a, b).ratio() >= 0.9


def merge_points(content, points):
    existing = [line.strip() for line in (content or "").splitlines() if line.strip()]
    added = 0
    for point in points:
        text = " ".join(str(point or "").split())
        if not text:
            continue
        if any(similar_point(text, old) for old in existing):
            continue
        existing.append(text)
        added += 1
    return "\n".join(existing), added


def path_of(conn, node_id):
    """从根节点到当前节点的路径。"""
    chain = []
    current = node_id
    guard = 0
    while current and guard < 20:
        row = conn.execute(
            "SELECT id, parent_id, name FROM nodes WHERE id = ?", (current,)
        ).fetchone()
        if row is None:
            break
        chain.append({"id": row["id"], "name": row["name"]})
        current = row["parent_id"]
        guard += 1
    return list(reversed(chain))


def tree(conn):
    root = get_root(conn)
    if root is None:
        return None

    def build(node):
        kids = children(conn, node["id"])
        return {
            "id": node["id"],
            "name": node["name"],
            "summary": node["summary"],
            "count": len(kids),
            "children": [build(kid) for kid in kids],
        }

    return build(root)


def node_detail(conn, node_id):
    node = get_node(conn, node_id)
    if node is None or node["deleted_at"]:
        return None
    root = get_root(conn)
    root_id = root["id"] if root else -1
    kids = children(conn, node["id"])
    node["path"] = path_of(conn, node["id"])
    node["children"] = [
        {
            "id": kid["id"],
            "name": kid["name"],
            "summary": kid["summary"],
            "level": kid["level"],
            "count": len(children(conn, kid["id"])),
        }
        for kid in kids
    ]
    node["deletable"] = bool(node["parent_id"]) and not kids
    node["is_root"] = node["id"] == root_id
    node["is_domain"] = node["parent_id"] == root_id
    return node


def soft_delete(conn, node_id, cascade=False):
    """软删除节点（可恢复）。有子节点时默认不级联，返回需要确认的信息。

    返回 (ok, message, deleted_ids, child_count)：
    - 有子节点且 cascade=False：ok=False，message 提示子节点数，不删除任何东西
    - cascade=True：节点 + 全部子孙一起软删除
    """
    node = get_node(conn, node_id)
    if node is None or node["deleted_at"]:
        return False, "节点不存在或已删除", [], 0
    if node["parent_id"] is None:
        return False, "根节点不能删除", [], 0
    active_kids = children(conn, node_id)
    if active_kids and not cascade:
        return False, f"其下有 {len(active_kids)} 个子节点，未删除", [], len(active_kids)

    ids = [node_id]

    def collect(parent_id):
        for kid in children(conn, parent_id):
            ids.append(kid["id"])
            collect(kid["id"])

    if cascade:
        collect(node_id)

    ts = now_text()
    placeholders = ",".join("?" for _ in ids)
    conn.execute(
        f"UPDATE nodes SET deleted_at = ? WHERE id IN ({placeholders})",
        (ts, *ids),
    )
    return True, "", ids, len(active_kids)


def restore_node(conn, node_id, cascade=False):
    """恢复软删除的节点；返回 (ok, message, restored_ids, parent_deleted)。"""
    node = get_node(conn, node_id)
    if node is None:
        return False, "节点不存在", [], False
    if not node["deleted_at"]:
        return False, "该节点没有被删除", [], False

    ids = [node_id]

    def collect(parent_id):
        for kid in children(conn, parent_id, include_deleted=True):
            ids.append(kid["id"])
            collect(kid["id"])

    if cascade:
        collect(node_id)

    placeholders = ",".join("?" for _ in ids)
    conn.execute(
        f"UPDATE nodes SET deleted_at = '' WHERE id IN ({placeholders})",
        tuple(ids),
    )
    parent_deleted = False
    if node["parent_id"]:
        parent = get_node(conn, node["parent_id"])
        parent_deleted = bool(parent and parent["deleted_at"])
    return True, "", ids, parent_deleted


def list_deleted(conn):
    """回收站：按删除时间倒序列出软删除的节点。"""
    result = []
    for row in rows(
        conn,
        "SELECT n.*, p.name AS parent_name FROM nodes n"
        " LEFT JOIN nodes p ON n.parent_id = p.id"
        " WHERE n.deleted_at != '' ORDER BY n.deleted_at DESC, n.id",
    ):
        node = row_to_node(row)
        node["parent_name"] = row["parent_name"] or ""
        node["deleted_children"] = len(children(conn, node["id"], include_deleted=True))
        result.append(node)
    return result


def active_nodes(conn):
    """所有未删除节点（含领域），供 AI 删除匹配用。"""
    result = []
    root = get_root(conn)
    if root is None:
        return result
    for category in children(conn, root["id"]):
        result.append(
            {"id": category["id"], "name": category["name"], "level": "",
             "domain": "", "parent_id": root["id"], "children": len(children(conn, category["id"]))}
        )
        for leaf in children(conn, category["id"]):
            result.append(
                {"id": leaf["id"], "name": leaf["name"], "level": leaf["level"],
                 "domain": category["name"], "parent_id": category["id"], "children": 0}
            )
    return result


# ---------- AI 删除确认流程的待确认状态 ----------


def save_pending(conn, session_id, stage, payload):
    conn.execute("DELETE FROM pending_deletions WHERE session_id = ?", (session_id,))
    conn.execute(
        "INSERT INTO pending_deletions(session_id, stage, payload, created_at) VALUES(?, ?, ?, ?)",
        (session_id, stage, json.dumps(payload, ensure_ascii=False), now_text()),
    )


def get_pending(conn, session_id):
    row = conn.execute(
        "SELECT * FROM pending_deletions WHERE session_id = ? ORDER BY id DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    if row is None:
        return None
    return {"id": row["id"], "stage": row["stage"],
            "payload": json.loads(row["payload"] or "{}"),
            "created_at": row["created_at"]}


def clear_pending(conn, session_id):
    conn.execute("DELETE FROM pending_deletions WHERE session_id = ?", (session_id,))


# ---------- 整理流程「等待用户选等级」的暂存状态 ----------


def save_pending_organize(conn, session_id, payload):
    conn.execute("DELETE FROM pending_organize WHERE session_id = ?", (session_id,))
    conn.execute(
        "INSERT INTO pending_organize(session_id, payload, created_at) VALUES(?, ?, ?)",
        (session_id, json.dumps(payload, ensure_ascii=False), now_text()),
    )


def get_pending_organize(conn, session_id):
    row = conn.execute(
        "SELECT * FROM pending_organize WHERE session_id = ?", (session_id,)
    ).fetchone()
    if row is None:
        return None
    return {"payload": json.loads(row["payload"] or "{}"), "created_at": row["created_at"]}


def clear_pending_organize(conn, session_id):
    conn.execute("DELETE FROM pending_organize WHERE session_id = ?", (session_id,))


def store_knowledge(conn, info, attachments=None, links=None, force_level=""):
    """把 AI 整理结果写入知识树；同一领域下同名节点会被合并。"""
    root = get_root(conn)
    root_id = root["id"]

    category_name = " ".join(str(info.get("category") or "").split())[:MAX_NAME]
    if not category_name or category_name == root["name"]:
        category_name = "其他"
    category = find_child(conn, root_id, category_name)
    if category is None:
        category_id = create_node(conn, root_id, category_name, source="ai")
        category = get_node(conn, category_id)

    title = clean_name(info.get("title"))
    summary = " ".join(str(info.get("summary") or "").split())[:300]
    terms = " ".join(str(info.get("terms") or "").split())[:300]
    transcript = str(info.get("transcript") or "").strip()[:8000]
    level = normalize_level(force_level or info.get("level"))

    images = [item["path"] for item in (attachments or []) if item.get("kind") == "image"]
    files = [
        {"path": item["path"], "name": item.get("name") or "", "kind": item.get("kind") or "file"}
        for item in (attachments or [])
        if item.get("kind") not in (None, "image")
    ]
    link_items = [
        {"url": item["url"], "title": item.get("title") or ""}
        for item in (links or [])
        if item.get("url")
    ]

    node = find_child(conn, category["id"], title)
    if node is None:
        # 新节点保留 标题 / 摘要 / 专业术语 / 等级 / 来源附件；不再写入要点列表（content 留空）
        node_id = create_node(
            conn,
            category["id"],
            title,
            summary=summary,
            terms=terms,
            transcript=transcript,
            content="",
            images=images,
            files=files,
            links=link_items,
            level=level,
            source="ai",
        )
        action = "created"
    else:
        fields = {}
        if summary:
            fields["summary"] = summary
        if terms:
            fields["terms"] = terms
        if transcript:
            fields["transcript"] = transcript
        if force_level or not node["level"]:
            fields["level"] = level
        if fields:
            update_node(conn, node["id"], **fields)
        append_media(conn, node["id"], attachments)
        append_links(conn, node["id"], link_items)
        node_id = node["id"]
        action = "merged"

    final = get_node(conn, node_id)
    if final and final["level"]:
        level = final["level"]

    return {
        "node_id": node_id,
        "category": category["name"],
        "title": title,
        "level": level,
        "action": action,
    }


def knowledge_text(conn, limit=9000):
    """给文本问答用的知识库概览：领域/等级/标题/摘要 + 术语 + 字幕摘录。"""
    root = get_root(conn)
    if root is None:
        return ""
    lines = []
    for category in children(conn, root["id"]):
        lines.append(f"- {category['name']}")
        for leaf in children(conn, category["id"]):
            level = f"[{leaf['level']}] " if leaf["level"] else ""
            summary = f"：{leaf['summary']}" if leaf["summary"] else ""
            line = f"  - {level}{leaf['name']}{summary}"
            terms = leaf["terms"] if "terms" in leaf.keys() else ""
            transcript = leaf["transcript"] if "transcript" in leaf.keys() else ""
            if terms:
                line += f"｜术语：{terms}"
            if transcript:
                excerpt = " ".join(str(transcript).split())[:3000]
                line += f"\n    字幕/转写摘录：{excerpt}"
            lines.append(line)
            if len("\n".join(lines)) > limit:
                break
        if len("\n".join(lines)) > limit:
            break
    return "\n".join(lines)[:limit]


def stats(conn):
    root = get_root(conn)
    if root is None:
        return {"categories": 0, "items": 0}
    total = 0
    for category in children(conn, root["id"]):
        total += len(children(conn, category["id"]))
    return {"categories": len(children(conn, root["id"])), "items": total}
