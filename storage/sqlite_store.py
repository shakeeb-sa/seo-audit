
"""
SQLite persistence layer for the SEO Auditor.

Responsibilities:
- Open and configure SQLite database connections.
- Enforce foreign-key constraints.
- Support safe transactions and nested savepoints.
- Apply versioned SQL migrations.
- Track the current schema version.
- Create consistent database backups.
- Provide basic query helpers for repository classes.

Uses Python's standard-library sqlite3 module.
"""

from __future__ import annotations

import sqlite3
import threading

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Sequence, Any


# ============================================================
# EXCEPTIONS
# ============================================================


class SQLiteStoreError(Exception):
    """Base exception for SQLite storage errors."""


class SQLiteMigrationError(SQLiteStoreError):
    """Raised when a database migration fails."""


class SQLiteStoreClosedError(SQLiteStoreError):
    """Raised when an operation uses a closed database."""


# ============================================================
# SQLITE STORE
# ============================================================


class SQLiteStore:
    """
    Manages one SQLite database.

    Each audit should have its own SQLite database.

    Example:

        store = SQLiteStore(
            "audits/example/ audit.db"
        )

        with store.transaction():
            store.execute(
                "CREATE TABLE IF NOT EXISTS example "
                "(id INTEGER PRIMARY KEY)"
            )

        store.close()
    """

    VALID_TRANSACTION_MODES = {
        "DEFERRED",
        "IMMEDIATE",
        "EXCLUSIVE",
    }

    def __init__(
        self,
        database_path: str | Path,
        *,
        migrations_dir: str | Path | None = None,
        timeout: float = 30.0,
        readonly: bool = False,
    ) -> None:

        if timeout <= 0:
            raise ValueError(
                "SQLite timeout must be greater than zero."
            )

        self.database_path = Path(database_path)

        self.migrations_dir = (
            Path(migrations_dir)
            if migrations_dir is not None
            else Path(__file__).parent / "migrations"
        )

        self.timeout = timeout
        self.readonly = readonly

        self._lock = threading.RLock()
        self._local = threading.local()
        self._closed = False

        if not readonly and str(database_path) != ":memory:":
            self.database_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

        if readonly and not self.database_path.exists():
            raise FileNotFoundError(
                f"SQLite database does not exist: "
                f"{self.database_path}"
            )

        self._connection = self._connect()

    # ========================================================
    # CONNECTION
    # ========================================================

    def _connect(self) -> sqlite3.Connection:
        """Create and configure the SQLite connection."""

        database_value = str(self.database_path)

        if database_value == ":memory:":
            connection_target = database_value
            use_uri = False

        elif self.readonly:
            connection_target = (
                f"file:{self.database_path.resolve().as_posix()}"
                "?mode=ro"
            )
            use_uri = True

        else:
            connection_target = database_value
            use_uri = False

        try:
            connection = sqlite3.connect(
                connection_target,
                timeout=self.timeout,
                isolation_level=None,
                check_same_thread=False,
                uri=use_uri,
            )

            connection.row_factory = sqlite3.Row

            connection.execute(
                "PRAGMA foreign_keys = ON"
            )

            connection.execute(
                f"PRAGMA busy_timeout = "
                f"{int(self.timeout * 1000)}"
            )

            if not self.readonly:
                if database_value != ":memory:":
                    connection.execute(
                        "PRAGMA journal_mode = WAL"
                    )

                connection.execute(
                    "PRAGMA synchronous = NORMAL"
                )

            return connection

        except sqlite3.Error as exc:
            raise SQLiteStoreError(
                f"Unable to open SQLite database: {exc}"
            ) from exc

    @property
    def connection(self) -> sqlite3.Connection:
        """Return the active database connection."""

        self._ensure_open()
        return self._connection

    def _ensure_open(self) -> None:
        """Ensure the connection is available."""

        if self._closed:
            raise SQLiteStoreClosedError(
                "The SQLite database connection is closed."
            )

    def _ensure_writable(self) -> None:
        """Prevent writes to read-only databases."""

        self._ensure_open()

        if self.readonly:
            raise SQLiteStoreError(
                "This SQLite database is read-only."
            )

    # ========================================================
    # QUERY HELPERS
    # ========================================================

    def execute(
        self,
        sql: str,
        parameters: Sequence[Any] | dict[str, Any] = (),
    ) -> sqlite3.Cursor:
        """Execute one SQL statement."""

        with self._lock:
            self._ensure_open()

            try:
                return self._connection.execute(
                    sql,
                    parameters,
                )

            except sqlite3.Error as exc:
                raise SQLiteStoreError(
                    f"SQLite query failed: {exc}"
                ) from exc

    def executemany(
        self,
        sql: str,
        parameters: Sequence[Sequence[Any]],
    ) -> sqlite3.Cursor:
        """Execute a SQL statement against multiple records."""

        with self._lock:
            self._ensure_open()

            try:
                return self._connection.executemany(
                    sql,
                    parameters,
                )

            except sqlite3.Error as exc:
                raise SQLiteStoreError(
                    f"SQLite batch query failed: {exc}"
                ) from exc

    def fetchone(
        self,
        sql: str,
        parameters: Sequence[Any] | dict[str, Any] = (),
    ) -> sqlite3.Row | None:
        """Fetch one database record."""

        cursor = self.execute(
            sql,
            parameters,
        )

        return cursor.fetchone()

    def fetchall(
        self,
        sql: str,
        parameters: Sequence[Any] | dict[str, Any] = (),
    ) -> list[sqlite3.Row]:
        """Fetch all matching database records."""

        cursor = self.execute(
            sql,
            parameters,
        )

        return cursor.fetchall()

    # ========================================================
    # TRANSACTIONS
    # ========================================================

    @contextmanager
    def transaction(
        self,
        mode: str = "IMMEDIATE",
    ) -> Iterator[sqlite3.Connection]:
        """
        Provide a transaction with automatic rollback.

        Nested transactions use SQLite savepoints.
        """

        self._ensure_writable()

        transaction_mode = mode.upper()

        if transaction_mode not in self.VALID_TRANSACTION_MODES:
            raise ValueError(
                f"Unsupported transaction mode: {mode}"
            )

        with self._lock:

            self._ensure_writable()

            depth = getattr(
                self._local,
                "transaction_depth",
                0,
            )

            savepoint_name = (
                f"nested_transaction_{depth}"
            )

            try:

                if depth == 0:
                    self._connection.execute(
                        f"BEGIN {transaction_mode}"
                    )

                else:
                    self._connection.execute(
                        f"SAVEPOINT {savepoint_name}"
                    )

                self._local.transaction_depth = depth + 1

                yield self._connection

                if depth == 0:
                    self._connection.commit()

                else:
                    self._connection.execute(
                        f"RELEASE SAVEPOINT {savepoint_name}"
                    )

            except Exception:

                if self._connection.in_transaction:

                    if depth == 0:
                        self._connection.rollback()

                    else:
                        self._connection.execute(
                            f"ROLLBACK TO SAVEPOINT "
                            f"{savepoint_name}"
                        )

                        self._connection.execute(
                            f"RELEASE SAVEPOINT "
                            f"{savepoint_name}"
                        )

                raise

            finally:
                self._local.transaction_depth = depth

    # ========================================================
    # SCHEMA VERSION
    # ========================================================

    @property
    def schema_version(self) -> int:
        """Return the current SQLite schema version."""

        self._ensure_open()

        row = self.fetchone(
            "PRAGMA user_version"
        )

        return int(row[0]) if row else 0

    # ========================================================
    # DATABASE MIGRATIONS
    # ========================================================

    def apply_migrations(self) -> int:
        """
        Apply pending versioned SQL migrations.

        Migration filenames must follow:

            001_initial_schema.sql
            002_additional_schema.sql

        Returns the latest applied schema version.
        """

        self._ensure_writable()

        if not self.migrations_dir.exists():
            raise SQLiteMigrationError(
                f"Migration directory does not exist: "
                f"{self.migrations_dir}"
            )

        migration_files = sorted(
            self.migrations_dir.glob(
                "[0-9][0-9][0-9]_*.sql"
            )
        )

        self.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                migration_name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """
        )

        applied_rows = self.fetchall(
            """
            SELECT version
            FROM schema_migrations
            """
        )

        applied_versions = {
            int(row["version"])
            for row in applied_rows
        }

        discovered_versions: set[int] = set()

        for migration_file in migration_files:

            version = int(
                migration_file.name[:3]
            )

            if version in discovered_versions:
                raise SQLiteMigrationError(
                    f"Duplicate migration version: {version}"
                )

            discovered_versions.add(version)

            if version in applied_versions:
                continue

            migration_sql = migration_file.read_text(
                encoding="utf-8"
            )

            if not migration_sql.strip():
                raise SQLiteMigrationError(
                    f"Migration file is empty: "
                    f"{migration_file.name}"
                )

            applied_at = datetime.now(
                timezone.utc
            ).isoformat()

            migration_script = f"""
BEGIN IMMEDIATE;

{migration_sql}

INSERT INTO schema_migrations (
    version,
    migration_name,
    applied_at
)
VALUES (
    {version},
    '{migration_file.name}',
    '{applied_at}'
);

PRAGMA user_version = {version};

COMMIT;
"""

            with self._lock:

                self._ensure_writable()

                try:
                    self._connection.executescript(
                        migration_script
                    )

                except sqlite3.Error as exc:

                    if self._connection.in_transaction:
                        self._connection.rollback()

                    raise SQLiteMigrationError(
                        f"Migration failed: "
                        f"{migration_file.name}: {exc}"
                    ) from exc

        return self.schema_version

    # ========================================================
    # DATABASE BACKUP
    # ========================================================

    def backup(
        self,
        destination: str | Path,
    ) -> Path:
        """
        Create a consistent SQLite backup.

        Uses SQLite's backup API rather than copying the
        database file directly, so WAL data is included.
        """

        self._ensure_open()

        destination_path = Path(destination)

        if str(destination) == ":memory:":
            raise ValueError(
                "Backup destination must be a file path."
            )

        if destination_path.resolve() == self.database_path.resolve():
            raise ValueError(
                "Backup destination cannot be the source database."
            )

        destination_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        with self._lock:

            self._ensure_open()

            if self._connection.in_transaction:
                raise SQLiteStoreError(
                    "Cannot back up while a transaction is active."
                )

            backup_connection = None

            try:

                backup_connection = sqlite3.connect(
                    str(destination_path),
                    timeout=self.timeout,
                )

                self._connection.backup(
                    backup_connection
                )

                backup_connection.commit()

            except sqlite3.Error as exc:

                raise SQLiteStoreError(
                    f"Database backup failed: {exc}"
                ) from exc

            finally:

                if backup_connection is not None:
                    backup_connection.close()

        return destination_path

    # ========================================================
    # CONNECTION LIFECYCLE
    # ========================================================

    def close(self) -> None:
        """Close the database connection safely."""

        with self._lock:

            if self._closed:
                return

            if self._connection.in_transaction:
                self._connection.rollback()

            self._connection.close()

            self._closed = True

    def __enter__(self) -> SQLiteStore:
        """Support context-manager usage."""

        self._ensure_open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: Any,
    ) -> None:
        """Close the connection when leaving a context."""

        self.close()
