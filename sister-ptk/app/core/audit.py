import json
from typing import Any, Optional


def log_audit(
    conn,
    user: dict,
    module: str,
    action: str,
    entity_type: str,
    entity_id: Any,
    summary: str,
    before_data: Optional[dict] = None,
    after_data: Optional[dict] = None,
):
    conn.execute(
        """
        INSERT INTO audit_logs (
            user_id, user_name, role_code, module, action,
            entity_type, entity_id, summary, before_json, after_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user.get("id"),
            user.get("full_name", "Sistem"),
            user.get("role_code", "SYSTEM"),
            module,
            action,
            entity_type,
            str(entity_id),
            summary,
            json.dumps(before_data, ensure_ascii=False, default=str) if before_data is not None else None,
            json.dumps(after_data, ensure_ascii=False, default=str) if after_data is not None else None,
        ),
    )
