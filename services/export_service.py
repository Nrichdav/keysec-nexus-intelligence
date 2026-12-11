# ============================================================
# KEYSEC Nexus Intelligence — Export Service
# File: services/export_service.py
# ============================================================
# Generates PDF and DOCX exports for narratives and reports.
# All generation is local — no cloud services used.
# ============================================================

import io
import logging
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


class ExportService:
    """
    Generates PDF and DOCX exports for approved narratives.

    Usage:
        svc = ExportService(app.config)
        pdf_bytes = svc.narrative_to_pdf(narrative)
        docx_bytes = svc.narrative_to_docx(narrative)
    """

    def __init__(self, config: dict):
        self.facility_name = config.get("FACILITY_NAME", "KEYSEC Nexus")
        self.facility_id   = config.get("FACILITY_ID", "")
        self.export_dir    = Path(config.get("EXPORT_DIR", "exports"))
        self.export_dir.mkdir(exist_ok=True)

    # ── PDF Export ─────────────────────────────────────────

    def narrative_to_pdf(self, narrative) -> bytes:
        """
        Generate a PDF from an IncidentNarrative object.
        Returns PDF as bytes.
        """
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import inch
        from reportlab.lib import colors
        from reportlab.platypus import (SimpleDocTemplate, Paragraph,
                                         Spacer, HRFlowable, Table, TableStyle)

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            rightMargin=1*inch, leftMargin=1*inch,
            topMargin=1*inch,   bottomMargin=1*inch,
        )

        styles = getSampleStyleSheet()

        # Custom styles
        header_style = ParagraphStyle(
            "Header",
            parent=styles["Normal"],
            fontSize=8,
            textColor=colors.grey,
            fontName="Helvetica",
        )
        title_style = ParagraphStyle(
            "Title",
            parent=styles["Normal"],
            fontSize=14,
            fontName="Helvetica-Bold",
            spaceAfter=4,
        )
        subtitle_style = ParagraphStyle(
            "Subtitle",
            parent=styles["Normal"],
            fontSize=10,
            textColor=colors.grey,
            fontName="Helvetica",
            spaceAfter=12,
        )
        body_style = ParagraphStyle(
            "Body",
            parent=styles["Normal"],
            fontSize=10,
            fontName="Helvetica",
            leading=16,
            spaceAfter=6,
        )
        label_style = ParagraphStyle(
            "Label",
            parent=styles["Normal"],
            fontSize=8,
            fontName="Helvetica-Bold",
            textColor=colors.grey,
            spaceAfter=2,
        )

        story = []

        # Header
        story.append(Paragraph(
            f"{self.facility_name} — CORRECTIONS INTELLIGENCE PLATFORM",
            header_style
        ))
        story.append(Paragraph(
            f"RESTRICTED — LAW ENFORCEMENT SENSITIVE — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            header_style
        ))
        story.append(HRFlowable(width="100%", thickness=1, color=colors.black))
        story.append(Spacer(1, 12))

        # Title
        narrative_type = narrative.narrative_type.replace("_", " ").upper()
        story.append(Paragraph(narrative_type, title_style))

        # Metadata table
        incident_num = narrative.incident.incident_number if narrative.incident else "N/A"
        meta_data = [
            ["Incident #", incident_num,  "Generated", narrative.created_at.strftime('%m/%d/%Y %H:%M') if narrative.created_at else "—"],
            ["AI Model",   narrative.ai_model_used or "—", "Status", narrative.status.upper()],
        ]
        meta_table = Table(meta_data, colWidths=[1.2*inch, 2.3*inch, 1.2*inch, 2.3*inch])
        meta_table.setStyle(TableStyle([
            ("FONTNAME",  (0,0), (-1,-1), "Helvetica"),
            ("FONTSIZE",  (0,0), (-1,-1), 8),
            ("FONTNAME",  (0,0), (0,-1), "Helvetica-Bold"),
            ("FONTNAME",  (2,0), (2,-1), "Helvetica-Bold"),
            ("TEXTCOLOR", (0,0), (0,-1), colors.grey),
            ("TEXTCOLOR", (2,0), (2,-1), colors.grey),
            ("BACKGROUND",(0,0), (-1,-1), colors.Color(0.97, 0.97, 0.97)),
            ("GRID",      (0,0), (-1,-1), 0.5, colors.lightgrey),
            ("PADDING",   (0,0), (-1,-1), 6),
        ]))
        story.append(meta_table)
        story.append(Spacer(1, 16))
        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.lightgrey))
        story.append(Spacer(1, 12))

        # Narrative content
        content = narrative.final_content
        for line in content.split("\n"):
            if line.strip():
                story.append(Paragraph(line.replace("&", "&amp;").replace("<", "&lt;"), body_style))
            else:
                story.append(Spacer(1, 6))

        # Footer
        story.append(Spacer(1, 24))
        story.append(HRFlowable(width="100%", thickness=0.5, color=colors.lightgrey))
        story.append(Paragraph(
            f"Generated by KEYSEC Nexus Intelligence | {self.facility_name} | "
            f"Prompt Hash: {narrative.prompt_hash or 'N/A'} | "
            f"CJIS Compliant Export",
            header_style
        ))

        doc.build(story)
        return buffer.getvalue()

    # ── DOCX Export ────────────────────────────────────────

    def narrative_to_docx(self, narrative) -> bytes:
        """
        Generate a DOCX from an IncidentNarrative object.
        Returns DOCX as bytes.
        """
        from docx import Document
        from docx.shared import Pt, Inches, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        doc = Document()

        # Page margins
        for section in doc.sections:
            section.top_margin    = Inches(1)
            section.bottom_margin = Inches(1)
            section.left_margin   = Inches(1)
            section.right_margin  = Inches(1)

        # Header
        header = doc.add_paragraph()
        header.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = header.add_run(f"{self.facility_name} — CORRECTIONS INTELLIGENCE")
        run.font.size  = Pt(9)
        run.font.color.rgb = RGBColor(0x80, 0x80, 0x80)
        run.font.bold  = False

        restricted = doc.add_paragraph()
        restricted.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r2 = restricted.add_run("RESTRICTED — LAW ENFORCEMENT SENSITIVE")
        r2.font.size  = Pt(8)
        r2.font.color.rgb = RGBColor(0xCC, 0x00, 0x00)
        r2.font.bold  = True

        doc.add_paragraph("─" * 80)

        # Title
        narrative_type = narrative.narrative_type.replace("_", " ").upper()
        title = doc.add_heading(narrative_type, level=1)
        title.alignment = WD_ALIGN_PARAGRAPH.LEFT

        # Metadata
        incident_num = narrative.incident.incident_number if narrative.incident else "N/A"
        meta = doc.add_paragraph()
        meta.add_run("Incident #: ").bold = True
        meta.add_run(f"{incident_num}    ")
        meta.add_run("Generated: ").bold = True
        meta.add_run(f"{narrative.created_at.strftime('%m/%d/%Y %H:%M') if narrative.created_at else '—'}    ")
        meta.add_run("Status: ").bold = True
        meta.add_run(narrative.status.upper())
        meta.style.font.size = Pt(9)

        doc.add_paragraph("─" * 80)
        doc.add_paragraph()

        # Content
        content = narrative.final_content
        for line in content.split("\n"):
            p = doc.add_paragraph(line)
            p.style.font.size = Pt(11)
            p.paragraph_format.space_after = Pt(4)

        # Footer
        doc.add_paragraph()
        doc.add_paragraph("─" * 80)
        footer = doc.add_paragraph()
        f_run = footer.add_run(
            f"KEYSEC Nexus Intelligence | {self.facility_name} | "
            f"Prompt Hash: {narrative.prompt_hash or 'N/A'}"
        )
        f_run.font.size = Pt(8)
        f_run.font.color.rgb = RGBColor(0x80, 0x80, 0x80)

        buffer = io.BytesIO()
        doc.save(buffer)
        return buffer.getvalue()

    # ── Text Export ────────────────────────────────────────

    def narrative_to_txt(self, narrative) -> str:
        """Plain text export for copy-paste into JMS systems."""
        lines = [
            f"{'='*70}",
            f"{self.facility_name}",
            f"CORRECTIONS INTELLIGENCE PLATFORM — RESTRICTED",
            f"{'='*70}",
            f"",
            f"REPORT TYPE : {narrative.narrative_type.replace('_',' ').upper()}",
            f"INCIDENT    : {narrative.incident.incident_number if narrative.incident else 'N/A'}",
            f"GENERATED   : {narrative.created_at.strftime('%Y-%m-%d %H:%M UTC') if narrative.created_at else '—'}",
            f"AI MODEL    : {narrative.ai_model_used or '—'}",
            f"STATUS      : {narrative.status.upper()}",
            f"",
            f"{'─'*70}",
            f"",
            narrative.final_content,
            f"",
            f"{'─'*70}",
            f"Prompt Hash: {narrative.prompt_hash or 'N/A'}",
            f"{'='*70}",
        ]
        return "\n".join(lines)
