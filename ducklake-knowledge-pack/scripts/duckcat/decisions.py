from __future__ import annotations

from pathlib import Path

from .utils import frontmatter, slugify


def decision_id(operation: str, name: str) -> str:
    return slugify(f"{operation}-{name}")


def decision_markdown(
    operation: str,
    name: str,
    sql: str,
    snapshot_id: int | None,
    evidence: list[Path],
    status: str = "applied",
) -> str:
    did = decision_id(operation, name)
    body = frontmatter(
        {
            "id": did,
            "asset_id": f"main_{name}",
            "operation": operation,
            "snapshot_id": snapshot_id,
            "status": status,
        }
    )
    body += f"# Decision: {operation.replace('_', ' ')} {name}\n\n"
    body += "## Why\nThis decision was generated from the build inputs and should be reviewed by a human.\n\n"
    body += "## SQL Applied\n```sql\n" + sql.strip() + "\n```\n\n"
    body += "## Assumptions\n- Business meaning is an assumption unless supported by source evidence.\n\n"
    body += "## Evidence\n"
    body += "\n".join(f"- `{path.as_posix()}`" for path in evidence) if evidence else "- No source evidence recorded."
    body += "\n"
    return body
