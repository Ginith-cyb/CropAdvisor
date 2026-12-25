from io import BytesIO
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer
)

from report_schema import AgriculturalReport
from report_context import weather_lines, source_lines

GREEN = colors.HexColor("#235B36")
DARK = colors.HexColor("#263238")
GRAY = colors.HexColor("#666666")

LANGUAGES = {
    "en": "English",
    "ta": "Tamil",
    "kn": "Kannada"
}



def report_created_at(value=None):

    if value is None:
        return datetime.now(timezone.utc)

    if isinstance(value, str):
        value = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

    if not isinstance(value, datetime):
        raise ValueError("Invalid report timestamp")

    # SQLite CURRENT_TIMESTAMP stores UTC.
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def render_pdf(report, original_language="en", *, weather=None, sources=None, created_at=None):

    report = AgriculturalReport.model_validate(report)

    if original_language not in LANGUAGES:
        raise ValueError("Unsupported original language")

    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=42,
        leftMargin=42,
        topMargin=85,
        bottomMargin=65,
        title="CropAdvisor Agricultural Advisory Report",
        author="CropAdvisor",
        allowSplitting=1
    )

    styles = {
        "title": ParagraphStyle(
            "ReportTitle",
            fontName="Helvetica-Bold",
            fontSize=23,
            leading=28,
            textColor=GREEN,
            spaceAfter=14
        ),
        "heading": ParagraphStyle(
            "SectionHeading",
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=18,
            textColor=GREEN,
            spaceBefore=14,
            spaceAfter=7,
            keepWithNext=True
        ),
        "body": ParagraphStyle(
            "ReportBody",
            fontName="Helvetica",
            fontSize=11,
            leading=16,
            textColor=DARK,
            spaceAfter=7,
            splitLongWords=1
        ),
        "meta": ParagraphStyle(
            "ReportMetadata",
            fontName="Helvetica",
            fontSize=9,
            leading=14,
            textColor=GRAY,
            spaceAfter=5
        )
    }

    story = []

    def paragraph(text, style="body"):
        return Paragraph(
            escape(str(text)),
            styles[style]
        )

    def section(title, content):

        story.append(paragraph(title, "heading"))

        if isinstance(content, list):

            if not content:
                story.append(paragraph(
                    "Additional information not available."
                ))
            else:
                for number, item in enumerate(content, 1):
                    story.append(paragraph(
                        f"{number}. {item}"
                    ))

        elif content:
            story.append(paragraph(content))

        else:
            story.append(paragraph(
                "Additional information not available."
            ))

    story.append(paragraph(
        "Agricultural Advisory Report", "title"
    ))

    story.append(paragraph(
        "Crop: " + (report.crop or "Not identified"),
        "meta"
    ))

    story.append(paragraph(
        "Original language: "
        + LANGUAGES[original_language],
        "meta"
    ))

    story.append(paragraph(
        "Report language: English", "meta"
    ))

    story.append(paragraph(
        "Generated: " + report_created_at(created_at)
        .strftime("%d %B %Y, %H:%M UTC"),
        "meta"
    ))

    story.append(Spacer(1, 8))

    section(
        "01 - Problem description",
        report.problem_description
    )

    section(
        "02 - Possible causes",
        report.possible_causes
    )

    section(
        "03 - Recommended solutions",
        report.recommended_solutions
    )

    section(
        "04 - Maintenance and prevention",
        report.maintenance_and_prevention
    )

    section(
        "05 - Safety precautions",
        report.precautions
    )

    section(
        "06 - Follow-up question",
        report.follow_up_question
    )

    section("07 - Weather information", weather_lines(weather))

    section("08 - Agricultural references", source_lines(sources))

    def decorate_page(canvas, doc):

        width, height = A4

        canvas.saveState()

        canvas.setFillColor(GREEN)

        canvas.rect(
            0, height - 60,
            width, 60,
            fill=1, stroke=0
        )

        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 20)

        canvas.drawString(
            42, height - 36, "CropAdvisor"
        )

        canvas.setStrokeColor(GREEN)
        canvas.line(42, 50, width - 42, 50)

        canvas.setFillColor(GRAY)
        canvas.setFont("Helvetica", 8)

        canvas.drawString(
            42, 36,
            "AI-assisted guidance. Not a confirmed diagnosis."
        )

        canvas.drawRightString(
            width - 42, 22,
            f"Page {doc.page}"
        )

        canvas.restoreState()

    document.build(
        story,
        onFirstPage=decorate_page,
        onLaterPages=decorate_page
    )

    pdf_bytes = buffer.getvalue()
    buffer.close()

    return pdf_bytes
