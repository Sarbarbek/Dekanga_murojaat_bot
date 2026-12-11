from __future__ import annotations

import asyncpg
from typing import Optional, Tuple, List, Any, Dict
from datetime import datetime
from app.time_sync import now_utc5


class Database:
    def __init__(
        self, host: str, user: str, password: str, db: str,
        port: int = 5432, dsn: Optional[str] = None
    ) -> None:
        self._host     = host
        self._user     = user
        self._password = password
        self._db       = db
        self._port     = port
        self._dsn      = dsn
        self.pool: Optional[asyncpg.Pool] = None

    async def init(self) -> None:
        if self._dsn:
            self.pool = await asyncpg.create_pool(dsn=self._dsn)
        else:
            self.pool = await asyncpg.create_pool(
                host=self._host, user=self._user, password=self._password,
                database=self._db, port=self._port
            )

        async with self.pool.acquire() as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS murojaatlar (
                    id            SERIAL PRIMARY KEY,
                    user_id       BIGINT NOT NULL,
                    full_name     VARCHAR(255) NOT NULL,
                    passport      VARCHAR(50),
                    phone         VARCHAR(50),
                    group_name    VARCHAR(255) NOT NULL,
                    recipient_key VARCHAR(50) DEFAULT 'dekan',
                    body_text     TEXT,
                    file_id       VARCHAR(255),
                    file_type     VARCHAR(50) NOT NULL DEFAULT 'text',
                    status        VARCHAR(50) NOT NULL DEFAULT 'new',
                    answer_text   TEXT,
                    answered_by   BIGINT,
                    created_at    TIMESTAMP NOT NULL,
                    answered_at   TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS users (
                    user_id    BIGINT PRIMARY KEY,
                    full_name  VARCHAR(255),
                    username   VARCHAR(255),
                    created_at TIMESTAMP NOT NULL
                );
            """)

            # Mavjud bazaga recipient_key ustunini qo'shish (agar yo'q bo'lsa)
            col_exists = await conn.fetchval(
                "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
                "WHERE table_name='murojaatlar' AND column_name='recipient_key')"
            )
            if not col_exists:
                await conn.execute(
                    "ALTER TABLE murojaatlar ADD COLUMN recipient_key VARCHAR(50) DEFAULT 'dekan'"
                )

            await conn.execute("""
                CREATE TABLE IF NOT EXISTS appeal_admin_messages (
                    appeal_id  INTEGER NOT NULL REFERENCES murojaatlar(id) ON UPDATE CASCADE ON DELETE CASCADE,
                    chat_id    BIGINT NOT NULL,
                    message_id BIGINT NOT NULL,
                    PRIMARY KEY (appeal_id, chat_id, message_id)
                );

                CREATE TABLE IF NOT EXISTS admin_activity_logs (
                    id          SERIAL PRIMARY KEY,
                    admin_id    BIGINT NOT NULL,
                    admin_name  VARCHAR(255),
                    username    VARCHAR(255),
                    admin_role  VARCHAR(50),
                    action      VARCHAR(100) NOT NULL,
                    target_id   BIGINT,
                    details     TEXT,
                    created_at  TIMESTAMP NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tolov_chek_files (
                    appeal_id  INTEGER PRIMARY KEY REFERENCES murojaatlar(id) ON UPDATE CASCADE ON DELETE CASCADE,
                    file_name  VARCHAR(255),
                    file_data  BYTEA NOT NULL,
                    created_at TIMESTAMP NOT NULL
                );
            """)

            # Mavjud FK larni ON UPDATE CASCADE ga yangilash (ketma-ket ID qayta raqamlash uchun)
            for tbl in ("appeal_admin_messages", "tolov_chek_files"):
                await conn.execute(f"""
                    DO $$
                    DECLARE
                        cname text;
                    BEGIN
                        SELECT conname INTO cname
                        FROM pg_constraint
                        WHERE conrelid = '{tbl}'::regclass AND contype = 'f'
                        LIMIT 1;
                        IF cname IS NOT NULL THEN
                            EXECUTE format('ALTER TABLE {tbl} DROP CONSTRAINT %I', cname);
                        END IF;
                        EXECUTE 'ALTER TABLE {tbl} ADD CONSTRAINT ' || '{tbl}_appeal_id_fkey' ||
                                ' FOREIGN KEY (appeal_id) REFERENCES murojaatlar(id) ON UPDATE CASCADE ON DELETE CASCADE';
                    END $$;
                """)

    async def close(self) -> None:
        if self.pool:
            await self.pool.close()

    def _get_pool(self) -> asyncpg.Pool:
        if self.pool is None:
            raise RuntimeError("Database pool is not initialized. Call init() first.")
        return self.pool

    # ── CRUD ────────────────────────────────────────────────────────────────

    async def create_murojaat(
        self, *,
        user_id: int,
        full_name: str,
        passport: str,
        phone: str,
        group_name: str,
        recipient_key: str,
        body_text: Optional[str],
        file_id: Optional[str],
        file_type: str,
    ) -> int:
        now  = now_utc5().replace(tzinfo=None)
        pool = self._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO murojaatlar
                    (user_id, full_name, passport, phone, group_name,
                     recipient_key, body_text, file_id, file_type, created_at)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                RETURNING id
                """,
                user_id, full_name, passport, phone, group_name,
                recipient_key, body_text, file_id, file_type, now,
            )
            return row['id']

    async def get_murojaat_owner(self, appeal_id: int) -> Optional[int]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            return await conn.fetchval(
                "SELECT user_id FROM murojaatlar WHERE id = $1", appeal_id
            )

    async def get_murojaat_info(self, appeal_id: int) -> Optional[dict]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT user_id, recipient_key, status FROM murojaatlar WHERE id = $1",
                appeal_id
            )
            return dict(row) if row else None

    async def save_admin_message(
        self, appeal_id: int, chat_id: int, message_id: int
    ) -> None:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO appeal_admin_messages (appeal_id, chat_id, message_id)
                VALUES ($1, $2, $3)
                ON CONFLICT DO NOTHING
                """,
                appeal_id, chat_id, message_id,
            )

    async def get_admin_messages(self, appeal_id: int) -> List[Tuple[int, int]]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT chat_id, message_id FROM appeal_admin_messages WHERE appeal_id = $1",
                appeal_id,
            )
            return [(r["chat_id"], r["message_id"]) for r in rows]

    async def save_chek_file(
        self, appeal_id: int, file_name: str, file_data: bytes
    ) -> None:
        now = now_utc5().replace(tzinfo=None)
        pool = self._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO tolov_chek_files (appeal_id, file_name, file_data, created_at)
                VALUES ($1, $2, $3, $4)
                ON CONFLICT (appeal_id) DO UPDATE
                SET file_name = EXCLUDED.file_name, file_data = EXCLUDED.file_data
                """,
                appeal_id, file_name, file_data, now,
            )

    async def get_chek_file(self, appeal_id: int) -> Optional[Tuple[str, bytes]]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT file_name, file_data FROM tolov_chek_files WHERE appeal_id = $1",
                appeal_id,
            )
            if not row:
                return None
            return (row["file_name"] or "", bytes(row["file_data"]))

    async def delete_murojaat(self, appeal_id: int) -> bool:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                "DELETE FROM murojaatlar WHERE id = $1", appeal_id
            )
            return status == "DELETE 1"

    async def resequence_murojaatlar(self) -> int:
        """Murojaatlar ID larini 1, 2, 3... qilib uzluksiz tartiblash."""
        pool = self._get_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("UPDATE murojaatlar SET id = id + 10000000")
                await conn.execute(
                    """
                    UPDATE murojaatlar m
                    SET id = sub.new_id
                    FROM (
                        SELECT id, ROW_NUMBER() OVER (ORDER BY id ASC) AS new_id
                        FROM murojaatlar
                    ) sub
                    WHERE m.id = sub.id
                    """
                )
                max_id = await conn.fetchval("SELECT COALESCE(MAX(id), 0) FROM murojaatlar")
                await conn.execute(
                    "SELECT setval(pg_get_serial_sequence('murojaatlar', 'id'), $1, false)",
                    int(max_id) + 1,
                )
                return int(max_id)

    async def get_unanswered_appeals_older_than(self, min_hours: int = 24) -> List[dict]:
        """Kamida `min_hours` soatdan beri javob berilmagan murojaatlarni olish."""
        now = now_utc5().replace(tzinfo=None)
        pool = self._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT id, full_name, group_name, recipient_key,
                       COALESCE(body_text, '') AS body_text, created_at
                FROM murojaatlar
                WHERE status = 'new'
                  AND recipient_key != 'tolov_cheki'
                  AND created_at <= $1 - ($2 * INTERVAL '1 hour')
                ORDER BY id ASC
                """,
                now, min_hours,
            )
            return [dict(r) for r in rows]

    async def log_admin_activity(
        self,
        *,
        admin_id: int,
        admin_name: str,
        username: Optional[str],
        admin_role: str,
        action: str,
        target_id: Optional[int] = None,
        details: Optional[str] = None,
    ) -> None:
        now = now_utc5().replace(tzinfo=None)
        pool = self._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO admin_activity_logs
                    (admin_id, admin_name, username, admin_role, action, target_id, details, created_at)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                """,
                admin_id, admin_name, username, admin_role, action, target_id, details, now,
            )

    async def list_admin_activities(
        self,
        *,
        admin_id: Optional[int] = None,
        limit: int = 10,
        offset: int = 0,
    ) -> List[dict]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            if admin_id is not None:
                rows = await conn.fetch(
                    """
                    SELECT id, admin_id, admin_name, username, admin_role,
                           action, target_id, details,
                           TO_CHAR(created_at, 'YYYY-MM-DD HH24:MI:SS') AS created_at
                    FROM admin_activity_logs
                    WHERE admin_id = $1
                    ORDER BY id DESC
                    LIMIT $2 OFFSET $3
                    """,
                    admin_id, limit, offset,
                )
            else:
                rows = await conn.fetch(
                    """
                    SELECT id, admin_id, admin_name, username, admin_role,
                           action, target_id, details,
                           TO_CHAR(created_at, 'YYYY-MM-DD HH24:MI:SS') AS created_at
                    FROM admin_activity_logs
                    ORDER BY id DESC
                    LIMIT $1 OFFSET $2
                    """,
                    limit, offset,
                )
            return [dict(r) for r in rows]

    async def set_answer(
        self, *, appeal_id: int, answer_text: str, answered_by: int
    ) -> bool:
        now  = now_utc5().replace(tzinfo=None)
        pool = self._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(
                """
                UPDATE murojaatlar
                SET status='answered', answer_text=$1, answered_by=$2, answered_at=$3
                WHERE id=$4 AND status='new'
                """,
                answer_text, answered_by, now, appeal_id,
            )
            return status == "UPDATE 1"

    # ── Ro'yxat ─────────────────────────────────────────────────────────────

    async def list_murojaatlar_by_status(
        self, *,
        status: str,
        role: Optional[str] = None,
        limit: int = 10,
        offset: int = 0,
    ) -> List[Tuple]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            args: List[Any] = [status]
            query = (
                "SELECT m.id, m.user_id, m.full_name, m.group_name, m.created_at, "
                "COALESCE(m.body_text,'') AS body_text, u.username, m.recipient_key "
                "FROM murojaatlar m "
                "LEFT JOIN users u ON m.user_id=u.user_id "
                "WHERE m.status=$1"
            )
            # Rol filtri: to'lov cheklari alohida bo'limda ko'riladi
            if role == "dekan":
                query += " AND m.recipient_key = 'dekan'"
            elif role == "ayol_hodim":
                args.append(role)
                query += f" AND m.recipient_key=${len(args)}"
            elif role == "super":
                query += " AND m.recipient_key != 'tolov_cheki'"

            query += f" ORDER BY m.id DESC LIMIT ${len(args)+1} OFFSET ${len(args)+2}"
            args.extend([limit, offset])

            rows = await conn.fetch(query, *args)
            return [
                (
                    r['id'], r['user_id'], r['full_name'], r['group_name'],
                    r['created_at'].strftime("%Y-%m-%d %H:%M"),
                    r['body_text'], r['username'] or "", r['recipient_key'] or "dekan"
                )
                for r in rows
            ]

    async def export_murojaatlar(
        self, *, status: str, role: Optional[str] = None, limit: int = 5000
    ) -> List[Tuple]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            args: List[Any] = []
            conditions = []

            if status != "all":
                args.append(status)
                conditions.append(f"m.status=${len(args)}")
            if role == "dekan":
                conditions.append("m.recipient_key IN ('dekan', 'tolov_cheki')")
            elif role == "ayol_hodim":
                args.append(role)
                conditions.append(f"m.recipient_key=${len(args)}")
            elif role == "super":
                conditions.append("m.recipient_key != 'tolov_cheki'")

            where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
            args.append(limit)
            query = f"""
                SELECT m.id, m.user_id, u.username, m.full_name, m.passport, m.phone,
                       m.group_name, m.recipient_key, m.created_at, m.answered_at,
                       m.status, COALESCE(m.body_text,'') AS body_text,
                       COALESCE(m.answer_text,'') AS answer_text
                FROM murojaatlar m
                LEFT JOIN users u ON m.user_id=u.user_id
                {where}
                ORDER BY m.id ASC
                LIMIT ${len(args)}
            """
            rows = await conn.fetch(query, *args)
            return [
                (
                    r['id'], r['user_id'], r['username'] or "", r['full_name'],
                    r['passport'] or "", r['phone'] or "", r['group_name'],
                    r['recipient_key'] or "dekan",
                    r['created_at'].strftime("%Y-%m-%d %H:%M:%S") if r['created_at'] else "",
                    r['answered_at'].strftime("%Y-%m-%d %H:%M:%S") if r['answered_at'] else "",
                    r['status'],
                    r['body_text'], r['answer_text']
                )
                for r in rows
            ]

    async def export_tolov_cheklari(self, limit: int = 5000) -> List[Tuple]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT m.id, m.user_id, u.username, m.full_name, m.passport,
                       m.group_name, m.created_at, m.answered_at,
                       m.status, COALESCE(m.body_text,'') AS body_text,
                       COALESCE(m.answer_text,'') AS answer_text,
                       m.file_id, m.file_type
                FROM murojaatlar m
                LEFT JOIN users u ON m.user_id = u.user_id
                WHERE m.recipient_key = 'tolov_cheki'
                ORDER BY m.id ASC
                LIMIT $1
                """,
                limit,
            )
            return [
                (
                    r['id'], r['user_id'], r['username'] or "", r['full_name'],
                    r['passport'] or "",
                    r['group_name'],
                    r['created_at'].strftime("%Y-%m-%d %H:%M:%S") if r['created_at'] else "",
                    r['answered_at'].strftime("%Y-%m-%d %H:%M:%S") if r['answered_at'] else "",
                    r['status'],
                    r['body_text'], r['answer_text'],
                    r['file_id'] or "", r['file_type'] or "photo",
                )
                for r in rows
            ]

    async def get_statistics(self) -> dict:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow("""
                SELECT
                    COUNT(*),
                    SUM(CASE WHEN status='new'      THEN 1 ELSE 0 END),
                    SUM(CASE WHEN status='answered' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN created_at::DATE=CURRENT_DATE THEN 1 ELSE 0 END),
                    SUM(CASE WHEN created_at::DATE=CURRENT_DATE AND status='new' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN recipient_key='dekan' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN recipient_key='dekan' AND status='new' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN recipient_key='ayol_hodim' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN recipient_key='ayol_hodim' AND status='new' THEN 1 ELSE 0 END)
                FROM murojaatlar
            """)
            if not row:
                return {}
            return {
                "total":        int(row[0] or 0),
                "new_count":    int(row[1] or 0),
                "answered_count": int(row[2] or 0),
                "today_total":  int(row[3] or 0),
                "today_new":    int(row[4] or 0),
                "dekan_total":  int(row[5] or 0),
                "dekan_new":    int(row[6] or 0),
                "ayol_total":   int(row[7] or 0),
                "ayol_new":     int(row[8] or 0),
            }

    async def search_murojaatlar(
        self, *, query: str, limit: int = 20
    ) -> List[Tuple]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            like = f"%{query}%"
            rows = await conn.fetch(
                """
                SELECT id, user_id, full_name, group_name, created_at, status,
                       COALESCE(body_text,'') AS body_text, recipient_key
                FROM murojaatlar
                WHERE (full_name ILIKE $1 OR group_name ILIKE $1 OR body_text ILIKE $1)
                ORDER BY id DESC LIMIT $2
                """,
                like, limit,
            )
            return [
                (
                    r['id'], r['user_id'], r['full_name'], r['group_name'],
                    r['created_at'].strftime("%Y-%m-%d %H:%M"),
                    r['status'], r['body_text'], r['recipient_key'] or "dekan"
                )
                for r in rows
            ]

    # ── Users ────────────────────────────────────────────────────────────────

    async def update_user(
        self, user_id: int,
        full_name: Optional[str] = None,
        username: Optional[str] = None
    ) -> None:
        now  = now_utc5().replace(tzinfo=None)
        pool = self._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO users (user_id, full_name, created_at, username)
                VALUES ($1,$2,$3,$4)
                ON CONFLICT (user_id) DO UPDATE
                    SET full_name=EXCLUDED.full_name, username=EXCLUDED.username
                """,
                user_id, full_name, now, username
            )

    async def get_users_list(
        self, offset: int = 0, limit: int = 30, role: Optional[str] = None
    ) -> Tuple[List[dict], int, int]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            if role == "ayol_hodim":
                total_count = await conn.fetchval(
                    "SELECT COUNT(DISTINCT user_id) FROM murojaatlar "
                    "WHERE recipient_key = 'ayol_hodim' AND full_name != 'Anonim'"
                )
                phone_count = await conn.fetchval(
                    "SELECT COUNT(DISTINCT user_id) FROM murojaatlar "
                    "WHERE recipient_key = 'ayol_hodim' AND full_name != 'Anonim' "
                    "AND phone IS NOT NULL AND phone != ''"
                )
                rows = await conn.fetch(
                    """
                    SELECT u.user_id, u.full_name, u.username, u.created_at,
                           (SELECT m.phone FROM murojaatlar m
                            WHERE m.user_id = u.user_id
                              AND m.recipient_key = 'ayol_hodim'
                              AND m.full_name != 'Anonim'
                              AND m.phone IS NOT NULL AND m.phone != ''
                            ORDER BY m.id DESC LIMIT 1) as phone
                    FROM users u
                    WHERE EXISTS (
                        SELECT 1 FROM murojaatlar m2
                        WHERE m2.user_id = u.user_id
                          AND m2.recipient_key = 'ayol_hodim'
                          AND m2.full_name != 'Anonim'
                    )
                    ORDER BY u.created_at DESC
                    LIMIT $1 OFFSET $2
                    """,
                    limit, offset
                )
            elif role == "dekan":
                total_count = await conn.fetchval(
                    """
                    SELECT COUNT(*) FROM users u
                    WHERE NOT EXISTS (
                        SELECT 1 FROM murojaatlar m WHERE m.user_id = u.user_id
                    ) OR EXISTS (
                        SELECT 1 FROM murojaatlar m2
                        WHERE m2.user_id = u.user_id AND m2.full_name != 'Anonim'
                    )
                    """
                )
                phone_count = await conn.fetchval(
                    "SELECT COUNT(DISTINCT user_id) FROM murojaatlar "
                    "WHERE full_name != 'Anonim' AND phone IS NOT NULL AND phone != ''"
                )
                rows = await conn.fetch(
                    """
                    SELECT u.user_id, u.full_name, u.username, u.created_at,
                           (SELECT m.phone FROM murojaatlar m
                            WHERE m.user_id = u.user_id
                              AND m.full_name != 'Anonim'
                              AND m.phone IS NOT NULL AND m.phone != ''
                            ORDER BY m.id DESC LIMIT 1) as phone
                    FROM users u
                    WHERE NOT EXISTS (
                        SELECT 1 FROM murojaatlar m WHERE m.user_id = u.user_id
                    ) OR EXISTS (
                        SELECT 1 FROM murojaatlar m2
                        WHERE m2.user_id = u.user_id AND m2.full_name != 'Anonim'
                    )
                    ORDER BY u.created_at DESC
                    LIMIT $1 OFFSET $2
                    """,
                    limit, offset
                )
            else:
                total_count = await conn.fetchval("SELECT COUNT(*) FROM users")
                phone_count = await conn.fetchval(
                    "SELECT COUNT(DISTINCT user_id) FROM murojaatlar "
                    "WHERE phone IS NOT NULL AND phone != ''"
                )
                rows = await conn.fetch(
                    """
                    SELECT u.user_id, u.full_name, u.username, u.created_at,
                           (SELECT m.phone FROM murojaatlar m
                            WHERE m.user_id=u.user_id
                              AND m.phone IS NOT NULL AND m.phone!=''
                            ORDER BY m.id DESC LIMIT 1) as phone
                    FROM users u
                    ORDER BY u.created_at DESC
                    LIMIT $1 OFFSET $2
                    """,
                    limit, offset
                )
            return [dict(r) for r in rows], total_count, phone_count

    async def get_all_users_count(self) -> int:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            return await conn.fetchval("SELECT COUNT(*) FROM users")

    async def get_all_user_ids(self) -> List[int]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch("SELECT user_id FROM users")
            return [r['user_id'] for r in rows]

    # ── Backup / Restore ─────────────────────────────────────────────────────

    async def get_full_backup(self) -> Dict[str, List[Dict[str, Any]]]:
        pool = self._get_pool()
        async with pool.acquire() as conn:
            users_rows      = await conn.fetch("SELECT * FROM users")
            murojaat_rows   = await conn.fetch("SELECT * FROM murojaatlar")

            users = []
            for r in users_rows:
                d = dict(r)
                if d.get('created_at'):
                    d['created_at'] = d['created_at'].isoformat()
                users.append(d)

            murojaatlar = []
            for r in murojaat_rows:
                d = dict(r)
                if d.get('created_at'):
                    d['created_at'] = d['created_at'].isoformat()
                if d.get('answered_at'):
                    d['answered_at'] = d['answered_at'].isoformat()
                murojaatlar.append(d)

            return {"users": users, "murojaatlar": murojaatlar}

    async def restore_full_backup(
        self, data: Dict[str, List[Dict[str, Any]]]
    ) -> Dict[str, int]:
        pool = self._get_pool()
        users_count = 0
        murojaatlar_count = 0

        async with pool.acquire() as conn:
            async with conn.transaction():
                for u in data.get("users", []):
                    created_at = (
                        datetime.fromisoformat(u['created_at'])
                        if u.get('created_at') else now_utc5().replace(tzinfo=None)
                    )
                    await conn.execute(
                        """
                        INSERT INTO users (user_id, full_name, username, created_at)
                        VALUES ($1,$2,$3,$4)
                        ON CONFLICT (user_id) DO UPDATE
                            SET full_name=EXCLUDED.full_name,
                                username=EXCLUDED.username,
                                created_at=EXCLUDED.created_at
                        """,
                        u['user_id'], u['full_name'], u.get('username'), created_at
                    )
                    users_count += 1

                for m in data.get("murojaatlar", []):
                    created_at = (
                        datetime.fromisoformat(m['created_at'])
                        if m.get('created_at') else now_utc5().replace(tzinfo=None)
                    )
                    answered_at = (
                        datetime.fromisoformat(m['answered_at'])
                        if m.get('answered_at') else None
                    )
                    # Eski backup'larda department_key bo'lishi mumkin — recipient_key sifatida ishlatamiz
                    rec_key = m.get('recipient_key') or m.get('department_key') or 'dekan'

                    await conn.execute(
                        """
                        INSERT INTO murojaatlar
                            (id, user_id, full_name, passport, phone, group_name,
                             recipient_key, body_text, file_id, file_type,
                             status, answer_text, answered_by, created_at, answered_at)
                        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
                        ON CONFLICT (id) DO UPDATE SET
                            user_id=EXCLUDED.user_id,
                            full_name=EXCLUDED.full_name,
                            passport=EXCLUDED.passport,
                            phone=EXCLUDED.phone,
                            group_name=EXCLUDED.group_name,
                            recipient_key=EXCLUDED.recipient_key,
                            body_text=EXCLUDED.body_text,
                            file_id=EXCLUDED.file_id,
                            file_type=EXCLUDED.file_type,
                            status=EXCLUDED.status,
                            answer_text=EXCLUDED.answer_text,
                            answered_by=EXCLUDED.answered_by,
                            created_at=EXCLUDED.created_at,
                            answered_at=EXCLUDED.answered_at
                        """,
                        m['id'], m['user_id'], m['full_name'],
                        m.get('passport'), m.get('phone'), m['group_name'],
                        rec_key, m.get('body_text'), m.get('file_id'), m.get('file_type', 'text'),
                        m.get('status', 'new'), m.get('answer_text'), m.get('answered_by'),
                        created_at, answered_at
                    )
                    murojaatlar_count += 1

        return {"users": users_count, "murojaatlar": murojaatlar_count}
