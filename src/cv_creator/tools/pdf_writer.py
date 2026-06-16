"""PDF generation tool using WeasyPrint."""

import re
from pathlib import Path
from typing import Annotated

from agent_framework import ai_function
from pydantic import Field
from weasyprint import HTML

_BARE_URL_RE = re.compile(r'(?<!["\'>=/])(?<!["\'>=/])(https?://[^\s<>,;]+)')


def _linkify_html(html_content: str) -> str:
    """Wrap bare URLs (not already inside href or <a> tags) in <a> tags."""
    return _BARE_URL_RE.sub(r'<a href="\1">\1</a>', html_content)


@ai_function(name="generate_pdf", description="Generate a PDF file from HTML content")
def generate_pdf(
    html_content: Annotated[str, Field(description="The HTML content to convert to PDF")],
    output_path: Annotated[str, Field(description="The file path where the PDF should be saved")],
) -> str:
    """
    Generate a PDF file from HTML content.

    Returns a message indicating success and the output path.
    """
    path = Path(output_path)

    # Ensure the parent directory exists
    path.parent.mkdir(parents=True, exist_ok=True)

    # Linkify bare URLs before rendering
    html_content = _linkify_html(html_content)

    # Generate PDF from HTML
    html = HTML(string=html_content)
    html.write_pdf(path)

    return f"PDF successfully generated at: {output_path}"
