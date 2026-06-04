import json
import uuid
from datetime import date, datetime
from typing import Any

import aiosqlite

from app.config import settings
from app.services.normalize import KNOWLEDGE_CATEGORIES
from app.services.storage_layout import retention_pool


SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  company TEXT NOT NULL DEFAULT '',
  job_title TEXT NOT NULL DEFAULT '',
  industry TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  day TEXT NOT NULL,
  created_at TEXT NOT NULL,
  company TEXT,
  job_title TEXT,
  user_message_preview TEXT NOT NULL,
  result_json TEXT NOT NULL,
  export_dir TEXT NOT NULL,
  file1 TEXT,
  file2 TEXT
);

CREATE TABLE IF NOT EXISTS knowledge_items (
  id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  day TEXT NOT NULL,
  category TEXT NOT NULL,
  text TEXT NOT NULL,
  source_index INTEGER,
  source_quote TEXT,
  knowledge_type TEXT,
  industry TEXT,
  job_role TEXT,
  topic_tags_json TEXT NOT NULL DEFAULT '[]',
  company TEXT
);

CREATE TABLE IF NOT EXISTS rag_threads (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rag_messages (
  id TEXT PRIMARY KEY,
  thread_id TEXT NOT NULL,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  created_at TEXT NOT NULL
);

INSERT OR IGNORE INTO profile (id, company, job_title, industry, updated_at)
VALUES (1, '', '', '', datetime('now'));
"""


async def _migrate(db: aiosqlite.Connection) -> None:
    cur = await db.execute("PRAGMA table_info(sessions)")
    cols = {row[1] for row in await cur.fetchall()}
    if "source_text" not in cols:
        await db.execute("ALTER TABLE sessions ADD COLUMN source_text TEXT NOT NULL DEFAULT ''")
    if "source_segments_json" not in cols:
        await db.execute("ALTER TABLE sessions ADD COLUMN source_segments_json TEXT NOT NULL DEFAULT '[]'")
    if "industry" not in cols:
        await db.execute("ALTER TABLE sessions ADD COLUMN industry TEXT NOT NULL DEFAULT ''")

    cur = await db.execute("PRAGMA table_info(profile)")
    pcols = {row[1] for row in await cur.fetchall()}
    if "industry" not in pcols:
        await db.execute("ALTER TABLE profile ADD COLUMN industry TEXT NOT NULL DEFAULT ''")

    cur = await db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='knowledge_items'"
    )
    if not await cur.fetchone():
        await db.execute(
            """
            CREATE TABLE knowledge_items (
              id TEXT PRIMARY KEY,
              session_id TEXT NOT NULL,
              day TEXT NOT NULL,
              category TEXT NOT NULL,
              text TEXT NOT NULL,
              source_index INTEGER,
              source_quote TEXT,
              knowledge_type TEXT,
              industry TEXT,
              job_role TEXT,
              topic_tags_json TEXT NOT NULL DEFAULT '[]',
              company TEXT,
              retention TEXT NOT NULL DEFAULT 'long'
            )
            """
        )
    cur = await db.execute("PRAGMA table_info(knowledge_items)")
    kcols = {row[1] for row in await cur.fetchall()}
    if "retention" not in kcols:
        await db.execute(
            "ALTER TABLE knowledge_items ADD COLUMN retention TEXT NOT NULL DEFAULT 'long'"
        )
    for tbl, ddl in (
        ("rag_threads", "CREATE TABLE IF NOT EXISTS rag_threads (id TEXT PRIMARY KEY, created_at TEXT NOT NULL)"),
        (
            "rag_messages",
            "CREATE TABLE IF NOT EXISTS rag_messages (id TEXT PRIMARY KEY, thread_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL)",
        ),
    ):
        cur = await db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
        )
        if not await cur.fetchone():
            await db.execute(ddl)

    for tbl, ddl in (
        (
            "agent_lessons",
            """CREATE TABLE agent_lessons (
              id TEXT PRIMARY KEY,
              rule_text TEXT NOT NULL,
              rule_json TEXT NOT NULL DEFAULT '{}',
              source_thread_id TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL
            )""",
        ),
        (
            "refinement_threads",
            """CREATE TABLE refinement_threads (
              id TEXT PRIMARY KEY,
              session_id TEXT NOT NULL,
              item_ids_json TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'active',
              context_snapshot TEXT NOT NULL,
              proposed_json TEXT NOT NULL DEFAULT '{}',
              created_at TEXT NOT NULL
            )""",
        ),
        (
            "refinement_messages",
            """CREATE TABLE refinement_messages (
              id TEXT PRIMARY KEY,
              thread_id TEXT NOT NULL,
              role TEXT NOT NULL,
              content TEXT NOT NULL,
              created_at TEXT NOT NULL
            )""",
        ),
    ):
        cur = await db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
        )
        if not await cur.fetchone():
            await db.execute(ddl)

    cur = await db.execute("PRAGMA table_info(agent_lessons)")
    lcols = {row[1] for row in await cur.fetchall()}
    if lcols and "rule_json" not in lcols:
        await db.execute("ALTER TABLE agent_lessons ADD COLUMN rule_json TEXT NOT NULL DEFAULT '{}'")


async def init_db() -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await db.executescript(SCHEMA)
        await _migrate(db)
        await db.commit()
    await backfill_knowledge_items()


async def get_profile() -> dict[str, str]:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT company, job_title, industry FROM profile WHERE id = 1")
        row = await cur.fetchone()
        return {
            "company": row["company"],
            "job_title": row["job_title"],
            "industry": row["industry"] if "industry" in row.keys() else "",
        }


async def set_profile(company: str, job_title: str, industry: str = "") -> None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "UPDATE profile SET company = ?, job_title = ?, industry = ?, updated_at = ? WHERE id = 1",
            (company, job_title, industry, datetime.utcnow().isoformat()),
        )
        await db.commit()


async def insert_session_with_id(
    session_id: str,
    day: str,
    company: str,
    job_title: str,
    preview: str,
    result: dict[str, Any],
    export_dir: str,
    file1: str,
    file2: str,
    source_text: str = "",
    source_segments: list[dict[str, Any]] | None = None,
    industry: str = "",
) -> None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        await db.execute(
            """
            INSERT INTO sessions (id, day, created_at, company, job_title, user_message_preview, result_json, export_dir, file1, file2, source_text, source_segments_json, industry)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                day,
                datetime.utcnow().isoformat(),
                company,
                job_title,
                preview[:500],
                json.dumps(result, ensure_ascii=False),
                export_dir,
                file1,
                file2,
                source_text,
                json.dumps(source_segments or [], ensure_ascii=False),
                industry,
            ),
        )
        await db.commit()


async def backfill_knowledge_items() -> int:
    """把已有 sessions 里的知识点写入 knowledge_items（缺表或历史未索引时）。"""
    db_path = settings.data_dir / "app.db"
    added = 0
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        cur = await db.execute(
            """
            SELECT s.id, s.day, s.company, s.result_json
            FROM sessions s
            WHERE NOT EXISTS (SELECT 1 FROM knowledge_items k WHERE k.session_id = s.id)
            ORDER BY s.created_at DESC
            """
        )
        rows = await cur.fetchall()
    for row in rows:
        sid, day, company, result_json = row[0], row[1], row[2] or "", row[3]
        try:
            result = json.loads(result_json) if isinstance(result_json, str) else result_json
        except json.JSONDecodeError:
            continue
        if not isinstance(result, dict):
            continue
        await save_knowledge_items(sid, day, company, result)
        added += 1
    return added


async def save_knowledge_items(
    session_id: str,
    day: str,
    company: str,
    result: dict[str, Any],
) -> None:
    db_path = settings.data_dir / "app.db"
    k = result.get("knowledge") or {}
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        for cat_key in KNOWLEDGE_CATEGORIES:
            for item in k.get(cat_key) or []:
                if isinstance(item, str):
                    item = {"text": item}
                if not isinstance(item, dict) or not item.get("text"):
                    continue
                kid = str(uuid.uuid4())
                pool = retention_pool(day)
                await db.execute(
                    """
                    INSERT INTO knowledge_items (id, session_id, day, category, text, source_index, source_quote, knowledge_type, industry, job_role, topic_tags_json, company, retention)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        kid,
                        session_id,
                        day,
                        cat_key,
                        item.get("text"),
                        item.get("source_index"),
                        item.get("source_quote"),
                        item.get("knowledge_type"),
                        item.get("industry"),
                        item.get("job_role"),
                        json.dumps(item.get("topic_tags") or [], ensure_ascii=False),
                        company,
                        pool,
                    ),
                )
        await db.commit()


async def list_input_suggestions() -> dict[str, list[str]]:
    """历史出现过的公司、岗位，供下拉选择。"""
    db_path = settings.data_dir / "app.db"
    companies: list[str] = []
    jobs: list[str] = []
    seen_c: set[str] = set()
    seen_j: set[str] = set()

    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        prof = await db.execute("SELECT company, job_title FROM profile WHERE id = 1")
        p = await prof.fetchone()
        if p:
            for val, bucket, seen in [
                (p["company"], companies, seen_c),
                (p["job_title"], jobs, seen_j),
            ]:
                v = (val or "").strip()
                if v and v not in seen:
                    seen.add(v)
                    bucket.append(v)
        cur = await db.execute(
            """
            SELECT company, job_title FROM sessions
            WHERE (company IS NOT NULL AND company != '') OR (job_title IS NOT NULL AND job_title != '')
            ORDER BY created_at DESC LIMIT 80
            """
        )
        for row in await cur.fetchall():
            c = (row["company"] or "").strip()
            j = (row["job_title"] or "").strip()
            if c and c not in seen_c:
                seen_c.add(c)
                companies.append(c)
            if j and j not in seen_j:
                seen_j.add(j)
                jobs.append(j)
    return {"companies": companies[:30], "job_titles": jobs[:30]}


async def count_knowledge_items() -> int:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        cur = await db.execute("SELECT COUNT(*) FROM knowledge_items")
        row = await cur.fetchone()
        return int(row[0]) if row else 0


async def update_session_files(session_id: str, file1: str, file2: str) -> None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "UPDATE sessions SET file1 = ?, file2 = ? WHERE id = ?",
            (file1, file2, session_id),
        )
        await db.commit()


async def browse_knowledge(
    keyword: str = "",
    day_from: str | None = None,
    day_to: str | None = None,
    category: str | None = None,
    pool: str | None = None,
    company: str | None = None,
    job_role: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    db_path = settings.data_dir / "app.db"
    sql = "SELECT *, ROW_NUMBER() OVER (ORDER BY day DESC, category, rowid) AS seq_no FROM knowledge_items WHERE 1=1"
    params: list[Any] = []
    if keyword.strip():
        sql += " AND (text LIKE ? OR source_quote LIKE ? OR knowledge_type LIKE ?)"
        kw = f"%{keyword.strip()}%"
        params.extend([kw, kw, kw])
    if day_from:
        sql += " AND day >= ?"
        params.append(day_from)
    if day_to:
        sql += " AND day <= ?"
        params.append(day_to)
    if category:
        sql += " AND category = ?"
        params.append(category)
    if pool in ("short", "long"):
        sql += " AND retention = ?"
        params.append(pool)
    if company and company.strip():
        sql += " AND company LIKE ?"
        params.append(f"%{company.strip()}%")
    if job_role and job_role.strip():
        sql += " AND job_role LIKE ?"
        params.append(f"%{job_role.strip()}%")
    sql += " ORDER BY day DESC, category LIMIT ?"
    params.append(limit)

    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(sql, params)
        rows = await cur.fetchall()
        out = []
        for i, r in enumerate(rows, 1):
            d = dict(r)
            d["topic_tags"] = json.loads(d.pop("topic_tags_json", "[]") or "[]")
            if d.get("seq_no") is None:
                d["seq_no"] = i
            out.append(d)
        return out


async def filter_knowledge_items(
    filters: dict[str, list[str]],
    logic: str = "AND",
    category: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    db_path = settings.data_dir / "app.db"
    logic = (logic or "AND").upper()
    if logic not in ("AND", "OR"):
        logic = "AND"

    clauses: list[str] = []
    params: list[Any] = []
    field_map = {
        "industry": "industry",
        "job_role": "job_role",
        "knowledge_type": "knowledge_type",
        "company": "company",
        "category": "category",
    }

    for key, values in filters.items():
        if not values:
            continue
        col = field_map.get(key)
        if not col:
            continue
        sub = []
        for v in values:
            sub.append(f"{col} LIKE ?")
            params.append(f"%{v}%")
        if sub:
            joiner = " OR " if logic == "OR" else " AND "
            clauses.append("(" + joiner.join(sub) + ")")

    sql = "SELECT * FROM knowledge_items"
    where: list[str] = []
    if category:
        where.append("category = ?")
        params.append(category)
    if clauses:
        joiner = " OR " if logic == "OR" else " AND "
        where.append(joiner.join(clauses))
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY day DESC LIMIT ?"
    params.append(limit)

    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(sql, params)
        rows = await cur.fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["topic_tags"] = json.loads(d.pop("topic_tags_json", "[]") or "[]")
            out.append(d)
        return out


async def list_sessions(limit: int = 200) -> list[dict[str, Any]]:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT id, day, created_at, company, job_title, user_message_preview, export_dir, file1, file2
            FROM sessions ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def list_sessions_with_growth(limit: int = 200) -> list[dict[str, Any]]:
    """列表用：附带复盘摘要字段，避免前端逐条拉完整 history。"""
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT id, day, created_at, company, job_title, user_message_preview, export_dir, file1, file2,
              json_extract(result_json, '$.growth_review.module1_today_refine') AS g_m1,
              json_extract(result_json, '$.growth_review.module2_summary') AS g_m2,
              json_extract(result_json, '$.growth_review.module3_shortage') AS g_m3,
              json_extract(result_json, '$.growth_review.module5_tags') AS g_m5,
              json_extract(result_json, '$.growth_review.structured_json') AS g_struct
            FROM sessions ORDER BY created_at DESC LIMIT ?
            """,
            (limit,),
        )
        rows = await cur.fetchall()
        out = []
        for r in rows:
            d = dict(r)
            struct = {}
            try:
                raw = d.pop("g_struct", None)
                if raw:
                    struct = json.loads(raw) if isinstance(raw, str) else raw
            except json.JSONDecodeError:
                struct = {}
            d["growth_preview"] = {
                "module1_today_refine": d.pop("g_m1", None) or "",
                "module2_summary": d.pop("g_m2", None) or "",
                "module3_shortage": d.pop("g_m3", None) or "",
                "module5_tags": d.pop("g_m5", None) or "",
                "structured_json": struct if isinstance(struct, dict) else {},
            }
            out.append(d)
        return out


async def list_sessions_in_range(
    day_from: str,
    day_to: str,
    limit: int = 120,
) -> list[dict[str, Any]]:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT id, day, created_at, company, job_title, user_message_preview,
                   result_json, export_dir, file1, file2
            FROM sessions
            WHERE day >= ? AND day <= ?
            ORDER BY day ASC
            LIMIT ?
            """,
            (day_from, day_to, limit),
        )
        return [dict(r) for r in await cur.fetchall()]


async def get_session(session_id: str) -> dict[str, Any] | None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_knowledge_item(item_id: str) -> dict[str, Any] | None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM knowledge_items WHERE id = ?", (item_id,))
        row = await cur.fetchone()
        if not row:
            return None
        d = dict(row)
        d["topic_tags"] = json.loads(d.pop("topic_tags_json", "[]") or "[]")
        return d


async def list_knowledge_items_for_session(session_id: str) -> list[dict[str, Any]]:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT *, ROW_NUMBER() OVER (ORDER BY category, source_index, rowid) AS seq_no
            FROM knowledge_items WHERE session_id = ?
            ORDER BY category, source_index, rowid
            """,
            (session_id,),
        )
        rows = await cur.fetchall()
        out = []
        for i, r in enumerate(rows, 1):
            d = dict(r)
            d["topic_tags"] = json.loads(d.pop("topic_tags_json", "[]") or "[]")
            if d.get("seq_no") is None:
                d["seq_no"] = i
            out.append(d)
        return out


async def rebuild_knowledge_items_for_session(session_id: str, result: dict[str, Any]) -> None:
    db_path = settings.data_dir / "app.db"
    row = await get_session(session_id)
    if not row:
        return
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        await db.execute("DELETE FROM knowledge_items WHERE session_id = ?", (session_id,))
        await db.commit()
    await save_knowledge_items(session_id, row["day"], row.get("company") or "", result)


async def delete_session_records(session_id: str) -> None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        await db.execute("DELETE FROM knowledge_items WHERE session_id = ?", (session_id,))
        await db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        await db.commit()


async def ensure_rag_thread(thread_id: str) -> None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        cur = await db.execute("SELECT id FROM rag_threads WHERE id = ?", (thread_id,))
        if not await cur.fetchone():
            await db.execute(
                "INSERT INTO rag_threads (id, created_at) VALUES (?, ?)",
                (thread_id, datetime.utcnow().isoformat()),
            )
            await db.commit()


async def add_rag_message(thread_id: str, role: str, content: str) -> None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "INSERT INTO rag_messages (id, thread_id, role, content, created_at) VALUES (?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), thread_id, role, content, datetime.utcnow().isoformat()),
        )
        await db.commit()


async def get_rag_messages(thread_id: str, limit: int = 20) -> list[dict[str, str]]:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT role, content FROM rag_messages WHERE thread_id = ?
            ORDER BY created_at ASC LIMIT ?
            """,
            (thread_id, limit),
        )
        rows = await cur.fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in rows]


def today_str() -> str:
    return date.today().isoformat()


def parse_lesson_struct(rule_json: Any) -> dict[str, Any] | None:
    if not rule_json:
        return None
    try:
        data = json.loads(rule_json) if isinstance(rule_json, str) else rule_json
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    if not any(data.get(k) for k in ("correct_rule", "mistake_pattern", "trigger_scenes")):
        return None
    return data


async def list_agent_lessons(limit: int = 20) -> list[dict[str, Any]]:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, rule_text, rule_json, created_at FROM agent_lessons ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        return [dict(r) for r in await cur.fetchall()]


async def add_agent_lesson(rule_text: str, source_thread_id: str = "", rule_json: str = "{}") -> str:
    kid = str(uuid.uuid4())
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        await db.execute(
            "INSERT INTO agent_lessons (id, rule_text, rule_json, source_thread_id, created_at) VALUES (?, ?, ?, ?, ?)",
            (kid, rule_text.strip(), rule_json or "{}", source_thread_id, datetime.utcnow().isoformat()),
        )
        await db.commit()
    return kid


async def create_refinement_thread(
    thread_id: str, session_id: str, item_ids: list[str], context_snapshot: str
) -> None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        await db.execute(
            """
            INSERT INTO refinement_threads (id, session_id, item_ids_json, status, context_snapshot, proposed_json, created_at)
            VALUES (?, ?, ?, 'active', ?, '{}', ?)
            """,
            (
                thread_id,
                session_id,
                json.dumps(item_ids, ensure_ascii=False),
                context_snapshot,
                datetime.utcnow().isoformat(),
            ),
        )
        await db.commit()


async def get_refinement_thread(thread_id: str) -> dict[str, Any] | None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await _migrate(db)
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM refinement_threads WHERE id = ?", (thread_id,))
        row = await cur.fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["proposed_json"] = json.loads(d.get("proposed_json") or "{}")
        except json.JSONDecodeError:
            d["proposed_json"] = {}
        return d


async def update_refinement_proposed(thread_id: str, data: dict[str, Any]) -> None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "UPDATE refinement_threads SET proposed_json = ? WHERE id = ?",
            (json.dumps(data, ensure_ascii=False), thread_id),
        )
        await db.commit()


async def set_refinement_status(thread_id: str, status: str) -> None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await db.execute("UPDATE refinement_threads SET status = ? WHERE id = ?", (status, thread_id))
        await db.commit()


async def add_refinement_message(thread_id: str, role: str, content: str) -> None:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "INSERT INTO refinement_messages (id, thread_id, role, content, created_at) VALUES (?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), thread_id, role, content, datetime.utcnow().isoformat()),
        )
        await db.commit()


async def get_refinement_messages(thread_id: str, limit: int = 40) -> list[dict[str, str]]:
    db_path = settings.data_dir / "app.db"
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT role, content FROM refinement_messages WHERE thread_id = ? ORDER BY created_at ASC LIMIT ?",
            (thread_id, limit),
        )
        return [{"role": r["role"], "content": r["content"]} for r in await cur.fetchall()]
