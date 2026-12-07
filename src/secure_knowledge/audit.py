import sqlite3
from datetime import UTC, datetime

from secure_knowledge.config import Settings


class AuditLogger:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def log(self, team: str, tool: str, query: str, outcome: str) -> None:
        safe_query = query[:2_000] if self.settings.audit_log_queries else "[redacted]"
        with sqlite3.connect(self.settings.database_path) as connection:
            connection.execute(
                """
                INSERT INTO audit_events(timestamp, team, tool, query, outcome)
                VALUES (?, ?, ?, ?, ?)
                """,
                (datetime.now(UTC).isoformat(), team, tool, safe_query, outcome),
            )
