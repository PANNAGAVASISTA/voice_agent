"""Pure-Python valid PDF 1.4 generator for Investigation Reports (FR-07, UC-04)."""

from datetime import datetime, timezone
import textwrap
from typing import Dict, List


def _pdf_escape(text: str) -> str:
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class _PDFCanvas:
    """Minimal multi-page A4 PDF writer using built-in Helvetica & Courier fonts."""

    PAGE_W = 595
    PAGE_H = 842
    MARGIN_X = 46
    TOP_Y = 790
    BOTTOM_Y = 52

    def __init__(self):
        self.pages: List[List[str]] = []
        self.y = self.TOP_Y
        self._new_page()

    def _new_page(self):
        self.pages.append([])
        self.y = self.TOP_Y
        # Top accent banner bar
        self._cmd("0.043 0.067 0.125 rg 0 812 595 30 re f")
        self._cmd("0.024 0.714 0.831 rg 0 810 595 2 re f")
        self._text(self.MARGIN_X, 822, "CYBERGUARD AI  |  FORENSIC INVESTIGATION REPORT", size=9, font="F2", rgb=(0.94, 0.97, 1.0))
        self._text(425, 822, f"Page {len(self.pages)}", size=8, font="F1", rgb=(0.65, 0.75, 0.85))

    def _cmd(self, line: str):
        self.pages[-1].append(line)

    def _ensure_space(self, needed_height: float):
        if self.y - needed_height < self.BOTTOM_Y:
            self._new_page()

    def _text(self, x: float, y: float, text: str, size: int = 10, font: str = "F1", rgb=(0.12, 0.16, 0.22)):
        r, g, b = rgb
        self._cmd(f"BT /{font} {size} Tf {r:.3f} {g:.3f} {b:.3f} rg 1 0 0 1 {x:.1f} {y:.1f} Tm ({_pdf_escape(text)}) Tj ET")

    def add_heading(self, title: str):
        self._ensure_space(28)
        self.y -= 8
        self._cmd(f"0.024 0.714 0.831 rg {self.MARGIN_X} {self.y - 3:.1f} 4 14 re f")
        self._text(self.MARGIN_X + 10, self.y, title, size=12, font="F2", rgb=(0.06, 0.10, 0.18))
        self.y -= 18

    def add_title_block(self, title: str, subtitle: str):
        self._ensure_space(60)
        self._text(self.MARGIN_X, self.y, title, size=16, font="F2", rgb=(0.04, 0.08, 0.16))
        self.y -= 18
        self._text(self.MARGIN_X, self.y, subtitle, size=9, font="F1", rgb=(0.32, 0.39, 0.48))
        self.y -= 14
        self._cmd(f"0.82 0.86 0.91 RG 0.8 w {self.MARGIN_X} {self.y:.1f} m {self.PAGE_W - self.MARGIN_X} {self.y:.1f} l S")
        self.y -= 16

    def add_paragraph(self, text: str, width: int = 92, size: int = 9.5, mono: bool = False):
        font = "F3" if mono else "F1"
        for raw_line in text.splitlines() or [""]:
            wrapped = textwrap.wrap(raw_line, width=width) or [""]
            for line in wrapped:
                self._ensure_space(14)
                self._text(self.MARGIN_X, self.y, line, size=size, font=font, rgb=(0.16, 0.21, 0.28))
                self.y -= 13
        self.y -= 4

    def add_kv_row(self, key: str, value: str, mono: bool = False):
        self._ensure_space(15)
        self._text(self.MARGIN_X, self.y, f"{key}:", size=9, font="F2", rgb=(0.18, 0.24, 0.32))
        self._text(self.MARGIN_X + 135, self.y, value[:85], size=9, font="F3" if mono else "F1", rgb=(0.08, 0.12, 0.18))
        self.y -= 14

    def build_pdf_bytes(self) -> bytes:
        objects: List[bytes] = []

        def add_obj(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        font_helvetica = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
        font_bold = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
        font_courier = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")

        pages_id_placeholder = len(objects) + 1
        objects.append(b"")  # placeholder for /Pages

        page_ids: List[int] = []
        for cmds in self.pages:
            stream_data = "\n".join(cmds).encode("latin-1", "replace")
            content_id = add_obj(
                f"<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
                + stream_data
                + b"\nendstream"
            )
            page_id = add_obj(
                (
                    f"<< /Type /Page /Parent {pages_id_placeholder} 0 R "
                    f"/MediaBox [0 0 {self.PAGE_W} {self.PAGE_H}] "
                    f"/Resources << /Font << /F1 {font_helvetica} 0 R /F2 {font_bold} 0 R /F3 {font_courier} 0 R >> >> "
                    f"/Contents {content_id} 0 R >>"
                ).encode("ascii")
            )
            page_ids.append(page_id)

        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[pages_id_placeholder - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
        catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_id_placeholder} 0 R >>".encode("ascii"))

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for idx, obj in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{idx} 0 obj\n".encode("ascii"))
            out.extend(obj)
            out.extend(b"\nendobj\n")

        xref_offset = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

        out.extend(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
                f"startxref\n{xref_offset}\n%%EOF\n"
            ).encode("ascii")
        )
        return bytes(out)


def build_investigation_pdf(report_data: Dict) -> bytes:
    """Compile an investigation report PDF containing summary, timeline, flagged events, metrics, and recommendations."""
    inv = report_data["investigation"]
    metrics = report_data["evaluation_metrics"]
    events = report_data["flagged_events"]
    evidences = report_data["evidence_items"]
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    canvas = _PDFCanvas()
    canvas.add_title_block(
        f"Case #{inv['id']}: {inv['title']}",
        f"Severity: {inv['severity']}   |   Status: {inv['status']}   |   Generated: {generated_at}",
    )

    canvas.add_heading("1. Incident Executive Summary")
    canvas.add_paragraph(inv["summary"])

    canvas.add_heading("2. Detection Pipeline Evaluation Metrics (NFR-02)")
    canvas.add_kv_row("Accuracy", f"{metrics['accuracy']}%")
    canvas.add_kv_row("Precision", f"{metrics['precision']}%")
    canvas.add_kv_row("Recall", f"{metrics['recall']}%")
    canvas.add_kv_row("F1-Score", f"{metrics['f1_score']}%")
    canvas.add_kv_row("False Positive Rate", f"{metrics['false_positive_rate']}%")

    canvas.add_heading("3. Chronological Timeline & Flagged Events")
    if not events:
        canvas.add_paragraph("No flagged security events associated with this case.")
    else:
        for ev in events[:18]:
            line = (
                f"[{ev['timestamp']}] EVT-{ev['id']:04d} | {ev['username']} | "
                f"{ev['source_ip']} -> {ev['destination_ip']} | {ev['event_type']} ({ev['status']}) "
                f"| Score: {ev['anomaly_score']:.2f}"
            )
            canvas.add_paragraph(line, width=90, size=8.5, mono=True)
            canvas.add_paragraph(f"Reason: {ev['detection_reason']}", width=94, size=8.5)

    canvas.add_heading("4. Digital Evidence Vault & SHA-256 Verification")
    for item in evidences:
        canvas.add_kv_row(f"{item['evidence_code']} ({item['integrity_status']})", item["filename"])
        canvas.add_kv_row("SHA-256 Digest", item["sha256_hash"], mono=True)

    canvas.add_heading("5. Actionable Security Recommendations")
    canvas.add_paragraph(inv["recommendations"])

    return canvas.build_pdf_bytes()
