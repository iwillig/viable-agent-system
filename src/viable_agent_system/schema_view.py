"""Schema reflection over an engine (issue #119).

One source of truth for "what is in the database", shared by the TUI's
schema panel and the MCP schema tool, so the two cannot drift. Pure
SQLAlchemy inspection: no hand-written schema description lives here.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import MetaData, Table, func, inspect, select
from sqlalchemy.engine import Engine


def list_tables(engine: Engine) -> list[str]:
    """Every table in the database, alphabetically."""
    return sorted(inspect(engine).get_table_names())


def table_stats(engine: Engine) -> dict[str, dict[str, int]]:
    """Per-table column and row counts, reflected at call time."""
    insp = inspect(engine)
    metadata = MetaData()
    stats: dict[str, dict[str, int]] = {}
    with engine.connect() as conn:
        for name in list_tables(engine):
            reflected = Table(name, metadata, autoload_with=engine)
            rows = conn.execute(select(func.count()).select_from(reflected)).scalar_one()
            stats[name] = {"columns": len(insp.get_columns(name)), "rows": int(rows)}
    return stats


def describe(engine: Engine, name: str) -> dict[str, Any]:
    """Columns (with pk / not-null / default flags) and foreign keys."""
    insp = inspect(engine)
    pk = set(insp.get_pk_constraint(name).get("constrained_columns") or [])
    columns = [
        {
            "name": col["name"],
            "type": str(col["type"]),
            "nullable": bool(col["nullable"]),
            "default": col.get("default"),
            "pk": col["name"] in pk,
        }
        for col in insp.get_columns(name)
    ]
    foreign_keys = [
        {
            "constrained_columns": list(fk["constrained_columns"]),
            "referred_table": fk["referred_table"],
            "referred_columns": list(fk["referred_columns"]),
        }
        for fk in insp.get_foreign_keys(name)
    ]
    return {"table": name, "columns": columns, "foreign_keys": foreign_keys}


def describe_text(engine: Engine, name: str) -> str:
    """Human-readable column/key listing, for the detail-modal pattern."""
    info = describe(engine, name)
    lines = []
    for col in info["columns"]:
        flags = []
        if col["pk"]:
            flags.append("pk")
        if not col["nullable"]:
            flags.append("not null")
        if col["default"] is not None:
            flags.append(f"default {col['default']}")
        line = f"  {col['name']}  {col['type']}"
        lines.append(line + ("  " + " ".join(flags) if flags else ""))
    for fk in info["foreign_keys"]:
        lines.append(
            f"  fk {'+'.join(fk['constrained_columns'])}"
            f" -> {fk['referred_table']}({'+'.join(fk['referred_columns'])})"
        )
    return "\n".join(lines)