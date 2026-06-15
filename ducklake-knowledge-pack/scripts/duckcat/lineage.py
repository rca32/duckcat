from __future__ import annotations

from pathlib import Path


OUTPUT_KEYWORDS = {"table", "view"}
INPUT_KEYWORDS = {"from", "join", "using"}
WRITE_INPUT_KEYWORDS = {"update"}
STOP_TOKENS = {
    "",
    ";",
    ",",
    ")",
    "(",
    "as",
    "select",
    "where",
    "group",
    "order",
    "having",
    "qualify",
    "limit",
    "union",
    "left",
    "right",
    "full",
    "inner",
    "outer",
    "cross",
    "on",
    "with",
}


def _strip_comments(sql: str) -> str:
    output: list[str] = []
    i = 0
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False
    while i < len(sql):
        char = sql[i]
        nxt = sql[i + 1] if i + 1 < len(sql) else ""
        if in_line_comment:
            if char == "\n":
                in_line_comment = False
                output.append(char)
            i += 1
            continue
        if in_block_comment:
            if char == "*" and nxt == "/":
                in_block_comment = False
                i += 2
            else:
                i += 1
            continue
        if not in_single and not in_double and char == "-" and nxt == "-":
            in_line_comment = True
            i += 2
            continue
        if not in_single and not in_double and char == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        output.append(char)
        if char == "'" and not in_double:
            in_single = not in_single
        elif char == '"' and not in_single:
            in_double = not in_double
        i += 1
    return "".join(output)


def _tokens(sql: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    while i < len(sql):
        char = sql[i]
        if char.isspace():
            i += 1
            continue
        if char in "(),;.":
            tokens.append(char)
            i += 1
            continue
        if char in {"'", '"', "`"}:
            quote = char
            i += 1
            value: list[str] = []
            while i < len(sql):
                if sql[i] == quote:
                    if i + 1 < len(sql) and sql[i + 1] == quote:
                        value.append(quote)
                        i += 2
                        continue
                    i += 1
                    break
                value.append(sql[i])
                i += 1
            tokens.append("".join(value))
            continue
        value = []
        while i < len(sql) and not sql[i].isspace() and sql[i] not in "(),;." and sql[i] not in {"'", '"', "`"}:
            value.append(sql[i])
            i += 1
        tokens.append("".join(value))
    return tokens


def _norm(token: str) -> str:
    return token.lower()


def _clean_relation(token: str) -> str:
    relation = token.strip().strip('"').strip("`")
    while relation.endswith("."):
        relation = relation[:-1]
    return relation


def _is_relation_token(token: str) -> bool:
    if not token:
        return False
    lowered = _norm(token)
    if lowered in STOP_TOKENS:
        return False
    if token.startswith("$"):
        return False
    return any(char.isalpha() or char == "_" for char in token)


def _next_relation(tokens: list[str], start: int) -> tuple[str | None, int]:
    i = start
    while i < len(tokens) and _norm(tokens[i]) in {"if", "not", "exists", "only"}:
        i += 1
    if i >= len(tokens) or tokens[i] == "(":
        return None, i
    if not _is_relation_token(tokens[i]):
        return None, i
    parts = [_clean_relation(tokens[i])]
    i += 1
    while i + 1 < len(tokens) and tokens[i] == "." and _is_relation_token(tokens[i + 1]):
        parts.append(_clean_relation(tokens[i + 1]))
        i += 2
    return ".".join(parts), i


def _cte_names(tokens: list[str]) -> set[str]:
    names: set[str] = set()
    for i, token in enumerate(tokens):
        if _norm(token) != "with":
            continue
        j = i + 1
        if j < len(tokens) and _norm(tokens[j]) == "recursive":
            j += 1
        depth = 0
        expect_name = True
        while j < len(tokens):
            lowered = _norm(tokens[j])
            if tokens[j] == "(":
                depth += 1
            elif tokens[j] == ")":
                depth = max(0, depth - 1)
            elif depth == 0 and expect_name and _is_relation_token(tokens[j]) and lowered not in {"select"}:
                names.add(_clean_relation(tokens[j]).split(".")[-1])
                expect_name = False
            elif depth == 0 and tokens[j] == ",":
                expect_name = True
            elif depth == 0 and lowered in {"select", "insert", "create", "update", "delete"}:
                break
            j += 1
    return names


def extract_sql_lineage(sql_text: str) -> dict[str, list[str]]:
    tokens = _tokens(_strip_comments(sql_text))
    inputs: set[str] = set()
    outputs: set[str] = set()
    ctes = _cte_names(tokens)
    i = 0
    while i < len(tokens):
        lowered = _norm(tokens[i])
        if lowered == "create":
            j = i + 1
            while j < len(tokens) and _norm(tokens[j]) in {"or", "replace", "temporary", "temp", "transient", "materialized"}:
                j += 1
            if j < len(tokens) and _norm(tokens[j]) in OUTPUT_KEYWORDS:
                relation, next_i = _next_relation(tokens, j + 1)
                if relation:
                    outputs.add(relation)
                i = next_i
                continue
        if lowered == "insert" and i + 1 < len(tokens) and _norm(tokens[i + 1]) in {"into", "overwrite"}:
            relation, next_i = _next_relation(tokens, i + 2)
            if relation:
                outputs.add(relation)
            i = next_i
            continue
        if lowered == "delete":
            j = i + 1
            if j < len(tokens) and _norm(tokens[j]) == "from":
                relation, next_i = _next_relation(tokens, j + 1)
                if relation:
                    outputs.add(relation)
                    inputs.add(relation)
                i = next_i
                continue
        if lowered in INPUT_KEYWORDS:
            relation, next_i = _next_relation(tokens, i + 1)
            if relation and relation not in ctes:
                inputs.add(relation)
            i = next_i
            continue
        if lowered in WRITE_INPUT_KEYWORDS:
            relation, next_i = _next_relation(tokens, i + 1)
            if relation:
                outputs.add(relation)
                inputs.add(relation)
            i = next_i
            continue
        i += 1
    inputs -= outputs
    return {"inputs": sorted(inputs), "outputs": sorted(outputs)}


def lineage_for_file(path: Path) -> dict[str, list[str]]:
    return extract_sql_lineage(path.read_text(encoding="utf-8", errors="replace"))
