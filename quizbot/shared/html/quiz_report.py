import html
from typing import Any


def render_quiz_html(report_data: Any = None, *args: Any, **kwargs: Any) -> str:
    data = report_data if isinstance(report_data, dict) else {}
    title = html.escape(
        str(
            data.get("title")
            or kwargs.get("title")
            or "Sanskari Gyanshal Quiz Report"
        )
    )
    subtitle = html.escape(
        str(
            data.get("subtitle")
            or kwargs.get("subtitle")
            or "Quiz Summary & Results"
        )
    )

    items = data.get("results") or data.get("items") or kwargs.get("results") or []
    rows_html = ""
    if isinstance(items, list) and items:
        for idx, row in enumerate(items, start=1):
            if isinstance(row, dict):
                name = html.escape(str(row.get("name") or row.get("user") or f"User {idx}"))
                score = html.escape(str(row.get("score") if row.get("score") is not None else "-"))
                status = html.escape(str(row.get("status") or ""))
            else:
                name = html.escape(str(row))
                score = "-"
                status = ""
            rows_html += (
                f"<tr><td>{idx}</td><td>{name}</td>"
                f"<td>{score}</td><td>{status}</td></tr>\n"
            )
    else:
        rows_html = (
            '<tr><td colspan="4">No detailed entries available.</td></tr>\n'
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{title}</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 24px; color: #1f2937; }}
    h1 {{ margin-bottom: 4px; }}
    p.sub {{ color: #6b7280; margin-top: 0; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 16px; }}
    th, td {{ border: 1px solid #d1d5db; padding: 8px 12px; text-align: left; }}
    th {{ background: #f3f4f6; }}
  </style>
</head>
<body>
  <h1>{title}</h1>
  <p class="sub">{subtitle}</p>
  <table>
    <thead>
      <tr><th>#</th><th>Participant</th><th>Score</th><th>Details</th></tr>
    </thead>
    <tbody>
      {rows_html}
    </tbody>
  </table>
</body>
</html>
"""