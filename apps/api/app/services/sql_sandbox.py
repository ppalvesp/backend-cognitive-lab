"""
Safe In-Memory SQLite Sandbox for SQL Learning Units (Phases 2.1–2.3).

Adapts PostgreSQL teaching constructs (`UUID`, `TIMESTAMPTZ`, `DEFAULT NOW()`,
`FOR UPDATE`) to an ephemeral `:memory:` SQLite database pre-populated with
realistic educational sample rows so learners can execute `CREATE TABLE`,
`SELECT ... JOIN`, `UPDATE ... WHERE`, and `BEGIN ... COMMIT` live.
"""

from __future__ import annotations

import re
import sqlite3
import time
from typing import Any

MAX_SQL_CHARS = 4000

BANNED_SQL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bATTACH\s+DATABASE\b", re.IGNORECASE), "Comando `ATTACH DATABASE` bloqueado no sandbox."),
    (re.compile(r"\bDETACH\s+DATABASE\b", re.IGNORECASE), "Comando `DETACH DATABASE` bloqueado no sandbox."),
    (re.compile(r"\bLOAD_EXTENSION\b", re.IGNORECASE), "Carregamento de extensões nativas bloqueado no sandbox."),
    (re.compile(r"\bPRAGMA\b", re.IGNORECASE), "Comandos `PRAGMA` diretos estão desativados no sandbox educativo."),
)

PGVECTOR_PATTERN = re.compile(
    r"(\bCREATE\s+EXTENSION\b.*\bvector\b|<=>|\bUSING\s+hnsw\b)",
    re.IGNORECASE | re.DOTALL,
)

SAMPLE_TABLES_DDL: dict[str, tuple[str, list[str]]] = {
    "usuarios": (
        """
        CREATE TABLE usuarios (
            id INTEGER PRIMARY KEY,
            nome TEXT NOT NULL,
            email TEXT NOT NULL
        );
        """,
        [
            "INSERT INTO usuarios (id, nome, email) VALUES (1, 'Ana Souza', 'ana@loja.com');",
            "INSERT INTO usuarios (id, nome, email) VALUES (2, 'Bruno Lima', 'bruno@loja.com');",
        ],
    ),
    "produtos": (
        """
        CREATE TABLE produtos (
            id INTEGER PRIMARY KEY,
            nome TEXT NOT NULL,
            preco_centavos INTEGER NOT NULL CHECK (preco_centavos >= 0),
            criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """,
        [
            "INSERT INTO produtos (id, nome, preco_centavos) VALUES (10, 'Teclado Mecanico', 25000);",
            "INSERT INTO produtos (id, nome, preco_centavos) VALUES (11, 'Mouse Sem Fio', 12000);",
            "INSERT INTO produtos (id, nome, preco_centavos) VALUES (12, 'Monitor 24 Pol', 89000);",
        ],
    ),
    "pedidos": (
        """
        CREATE TABLE pedidos (
            id INTEGER PRIMARY KEY,
            usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
            valor_centavos INTEGER NOT NULL,
            pago BOOLEAN NOT NULL,
            criado_em TEXT NOT NULL
        );
        """,
        [
            "INSERT INTO pedidos (id, usuario_id, valor_centavos, pago, criado_em) VALUES (101, 1, 25000, 1, '2026-11-01 10:00:00');",
            "INSERT INTO pedidos (id, usuario_id, valor_centavos, pago, criado_em) VALUES (102, 2, 12000, 0, '2026-11-01 11:30:00');",
            "INSERT INTO pedidos (id, usuario_id, valor_centavos, pago, criado_em) VALUES (103, 1, 89000, 1, '2026-11-02 09:15:00');",
        ],
    ),
    "alunos": (
        """
        CREATE TABLE alunos (
            id TEXT PRIMARY KEY,
            nome TEXT NOT NULL
        );
        """,
        [
            "INSERT INTO alunos (id, nome) VALUES ('a1', 'Carla Mendes');",
            "INSERT INTO alunos (id, nome) VALUES ('a2', 'Diego Rocha');",
        ],
    ),
    "cursos": (
        """
        CREATE TABLE cursos (
            id TEXT PRIMARY KEY,
            titulo TEXT NOT NULL
        );
        """,
        [
            "INSERT INTO cursos (id, titulo) VALUES ('c1', 'Python Backend');",
            "INSERT INTO cursos (id, titulo) VALUES ('c2', 'SQL e Modelagem');",
        ],
    ),
    "fornecedores": (
        """
        CREATE TABLE fornecedores (
            id TEXT PRIMARY KEY,
            nome TEXT NOT NULL
        );
        """,
        [
            "INSERT INTO fornecedores (id, nome) VALUES ('f1', ' Distribuidora Sul');",
        ],
    ),
    "eventos": (
        """
        CREATE TABLE eventos (
            id INTEGER PRIMARY KEY,
            titulo TEXT NOT NULL,
            disponiveis INTEGER NOT NULL CHECK (disponiveis >= 0)
        );
        """,
        [
            "INSERT INTO eventos (id, titulo, disponiveis) VALUES (42, 'Show Final de Semana', 1);",
        ],
    ),
    "contas": (
        """
        CREATE TABLE contas (
            id INTEGER PRIMARY KEY,
            titular TEXT NOT NULL,
            saldo_centavos INTEGER NOT NULL CHECK (saldo_centavos >= 0)
        );
        """,
        [
            "INSERT INTO contas (id, titular, saldo_centavos) VALUES (7, 'Ana Souza', 5000);",
        ],
    ),
}


def _normalize_pg_to_sqlite(sql: str) -> str:
    adapted = re.sub(r"\bDEFAULT\s+NOW\(\)", "DEFAULT CURRENT_TIMESTAMP", sql, flags=re.IGNORECASE)
    adapted = re.sub(r"\bFOR\s+UPDATE\b", "", adapted, flags=re.IGNORECASE)
    return adapted


def _split_sql_statements(sql: str) -> list[str]:
    cleaned_lines: list[str] = []
    for line in sql.splitlines():
        if line.strip().startswith("--"):
            continue
        cleaned_lines.append(line)
    cleaned = "\n".join(cleaned_lines).strip()
    if not cleaned:
        return []

    parts: list[str] = []
    buf: list[str] = []
    for ch in cleaned:
        buf.append(ch)
        candidate = "".join(buf)
        if sqlite3.complete_statement(candidate):
            stmt = candidate.strip()
            if stmt and stmt != ";":
                parts.append(stmt)
            buf = []
    remainder = "".join(buf).strip()
    if remainder:
        parts.append(remainder)
    return parts


def run_sql_in_sandbox(sql: str, *, timeout_seconds: float = 1.5) -> dict[str, Any]:
    """Execute learner SQL safely inside an isolated `:memory:` SQLite instance."""
    started = time.perf_counter()

    if not sql or not sql.strip():
        return {
            "ok": False,
            "columns": [],
            "rows": [],
            "rows_affected": 0,
            "statements_executed": 0,
            "summary": "",
            "error": "O comando SQL está vazio.",
            "duration_ms": 0.0,
        }

    if len(sql) > MAX_SQL_CHARS:
        return {
            "ok": False,
            "columns": [],
            "rows": [],
            "rows_affected": 0,
            "statements_executed": 0,
            "summary": "",
            "error": f"SQL excede o limite de {MAX_SQL_CHARS} caracteres.",
            "duration_ms": 0.0,
        }

    if "___BLANK_" in sql:
        return {
            "ok": False,
            "columns": [],
            "rows": [],
            "rows_affected": 0,
            "statements_executed": 0,
            "summary": "",
            "error": "Ainda há lacunas não preenchidas no SQL. Complete todas as caixas antes de executar!",
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }

    for pattern, reason in BANNED_SQL_PATTERNS:
        if pattern.search(sql):
            return {
                "ok": False,
                "columns": [],
                "rows": [],
                "rows_affected": 0,
                "statements_executed": 0,
                "summary": "",
                "error": reason,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            }

    if PGVECTOR_PATTERN.search(sql):
        return {
            "ok": False,
            "columns": [],
            "rows": [],
            "rows_affected": 0,
            "statements_executed": 0,
            "summary": "",
            "error": (
                "Esta query usa a extensão vetorial `pgvector` (`<=>` / `HNSW`), específica do servidor PostgreSQL. "
                "No sandbox local em memória executamos tabelas relacionais, constraints, JOINs e transações SQL padrão!"
            ),
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }

    adapted_sql = _normalize_pg_to_sqlite(sql)
    user_created_tables = {
        m.group(1).lower()
        for m in re.finditer(
            r"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][A-Za-z0-9_]*)",
            adapted_sql,
            flags=re.IGNORECASE,
        )
    }

    deadline = started + timeout_seconds
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")

        def _check_deadline() -> int:
            return 1 if time.perf_counter() > deadline else 0

        conn.set_progress_handler(_check_deadline, 2000)

        for tbl_name, (ddl, inserts) in SAMPLE_TABLES_DDL.items():
            if tbl_name not in user_created_tables:
                conn.execute(ddl)
                for ins in inserts:
                    conn.execute(ins)

        statements = _split_sql_statements(adapted_sql)
        if not statements:
            return {
                "ok": False,
                "columns": [],
                "rows": [],
                "rows_affected": 0,
                "statements_executed": 0,
                "summary": "",
                "error": "Nenhum comando SQL executável encontrado (apenas comentários).",
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            }

        last_columns: list[str] = []
        last_rows: list[list[Any]] = []
        total_affected = 0
        pending_mutation_table: str | None = None
        last_created_table: str | None = None

        for stmt in statements:
            cur = conn.execute(stmt)
            if cur.description is not None:
                last_columns = [str(col[0]) for col in cur.description]
                fetched = cur.fetchmany(25)
                last_rows = [list(r) for r in fetched]
                pending_mutation_table = None
            else:
                if cur.rowcount and cur.rowcount > 0:
                    total_affected += cur.rowcount
                mut_match = re.match(
                    r"^\s*(?:UPDATE|INSERT\s+INTO|DELETE\s+FROM)\s+([A-Za-z_][A-Za-z0-9_]*)",
                    stmt,
                    flags=re.IGNORECASE,
                )
                if mut_match:
                    pending_mutation_table = mut_match.group(1)
                create_match = re.match(
                    r"^\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][A-Za-z0-9_]*)",
                    stmt,
                    flags=re.IGNORECASE,
                )
                if create_match:
                    last_created_table = create_match.group(1)

        # Preview the mutated table if a write occurred after any SELECT, or preview created schema
        preview_note = ""
        if pending_mutation_table:
            p_cur = conn.execute(f"SELECT * FROM {pending_mutation_table} LIMIT 10;")  # noqa: S608
            if p_cur.description:
                last_columns = [str(c[0]) for c in p_cur.description]
                last_rows = [list(r) for r in p_cur.fetchall()]
                preview_note = f" · Prévia atualizada de `{pending_mutation_table}`"
        elif not last_columns and last_created_table:
            p_cur = conn.execute(f"PRAGMA table_info({last_created_table});")
            cols_meta = p_cur.fetchall()
            if cols_meta:
                last_columns = ["coluna", "tipo", "obrigatoria", "pk"]
                last_rows = [
                    [r[1], r[2], "NOT NULL" if r[3] else "NULL", "SIM" if r[5] else ""]
                    for r in cols_meta
                ]
                preview_note = f" · Estrutura criada em `{last_created_table}`"

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        summary_parts = [f"{len(statements)} comando(s) executado(s)"]
        if total_affected:
            summary_parts.append(f"{total_affected} linha(s) afetada(s)")
        elif last_columns:
            summary_parts.append(f"{len(last_rows)} linha(s) exibida(s)")

        return {
            "ok": True,
            "columns": last_columns,
            "rows": last_rows,
            "rows_affected": total_affected,
            "statements_executed": len(statements),
            "summary": " · ".join(summary_parts) + preview_note,
            "error": None,
            "duration_ms": duration_ms,
        }
    except sqlite3.OperationalError as exc:
        msg = str(exc)
        if "interrupted" in msg.lower():
            msg = "Tempo limite excedido na consulta SQL."
        return {
            "ok": False,
            "columns": [],
            "rows": [],
            "rows_affected": 0,
            "statements_executed": 0,
            "summary": "",
            "error": f"Erro SQL: {msg}",
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }
    except sqlite3.IntegrityError as exc:
        return {
            "ok": False,
            "columns": [],
            "rows": [],
            "rows_affected": 0,
            "statements_executed": 0,
            "summary": "",
            "error": f"Violação de Constraint (Integridade do Banco): {exc}",
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }
    finally:
        conn.close()
