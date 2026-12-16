"""Tables are stored as Markdown: readable for people, LLMs and full-text search alike."""


def table_to_markdown(rows: list[list[str]]) -> str:
    """Render rows (header first) as a Markdown table. Pipes in cells are escaped."""
    width = max(len(row) for row in rows)
    cells = [[cell.replace("|", "\\|") for cell in row] + [""] * (width - len(row)) for row in rows]
    lines = ["| " + " | ".join(row) + " |" for row in cells]
    lines.insert(1, "|" + "---|" * width)
    return "\n".join(lines)
