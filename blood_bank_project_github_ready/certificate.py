"""Donor appreciation certificate (PDF) for Rakta Setu."""
import io
import datetime
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.colors import HexColor
from reportlab.pdfgen import canvas

RED = HexColor('#8B0000')
RED_LIGHT = HexColor('#C0392B')
GOLD = HexColor('#B8860B')
INK = HexColor('#2B2B2B')
MUTED = HexColor('#666666')


def certificate_no(donation_id):
    return f"RS-CERT-{int(donation_id):05d}"


def _drop(c, cx, cy, size):
    """Blood-drop icon centred at (cx, cy)."""
    p = c.beginPath()
    p.moveTo(cx, cy + size)
    p.curveTo(cx + size * 0.2, cy + size * 0.55, cx + size * 0.75, cy + size * 0.2, cx + size * 0.75, cy - size * 0.25)
    p.curveTo(cx + size * 0.75, cy - size * 0.8, cx - size * 0.75, cy - size * 0.8, cx - size * 0.75, cy - size * 0.25)
    p.curveTo(cx - size * 0.75, cy + size * 0.2, cx - size * 0.2, cy + size * 0.55, cx, cy + size)
    c.setFillColor(RED_LIGHT)
    c.drawPath(p, fill=1, stroke=0)


def _fmt_date(value):
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.strftime('%d %B %Y')
    try:
        return datetime.date.fromisoformat(str(value)[:10]).strftime('%d %B %Y')
    except ValueError:
        return str(value)


def build_certificate_pdf(donation, total_donations=None):
    """Return PDF bytes for one donation row (dict with id, donor_name, blood_group, units, donation_date)."""
    buf = io.BytesIO()
    w, h = landscape(A4)
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.setTitle(f"Donor Certificate - {donation['donor_name']}")
    c.setAuthor('Rakta Setu Blood Bank System')

    # Double border
    c.setStrokeColor(RED)
    c.setLineWidth(4)
    c.rect(20, 20, w - 40, h - 40)
    c.setStrokeColor(GOLD)
    c.setLineWidth(1.2)
    c.rect(32, 32, w - 64, h - 64)

    # Header
    _drop(c, w / 2, h - 105, 22)
    c.setFillColor(RED)
    c.setFont('Helvetica-Bold', 13)
    c.drawCentredString(w / 2, h - 135, 'RAKTA SETU  |  BLOOD BANK SYSTEM')
    c.setFillColor(INK)
    c.setFont('Times-Bold', 38)
    c.drawCentredString(w / 2, h - 185, 'Certificate of Appreciation')
    c.setStrokeColor(GOLD)
    c.setLineWidth(1.5)
    c.line(w / 2 - 110, h - 198, w / 2 + 110, h - 198)

    # Body
    c.setFillColor(MUTED)
    c.setFont('Times-Italic', 15)
    c.drawCentredString(w / 2, h - 235, 'This certificate is proudly presented to')

    name = str(donation['donor_name']).strip()
    size = 40
    while size > 20 and c.stringWidth(name, 'Times-BoldItalic', size) > w - 160:
        size -= 2
    c.setFillColor(RED)
    c.setFont('Times-BoldItalic', size)
    c.drawCentredString(w / 2, h - 285, name)
    c.setStrokeColor(INK)
    c.setLineWidth(0.6)
    c.line(w / 2 - 190, h - 297, w / 2 + 190, h - 297)

    units = int(donation.get('units') or 1)
    unit_word = 'unit' if units == 1 else 'units'
    c.setFillColor(INK)
    c.setFont('Times-Roman', 16)
    c.drawCentredString(w / 2, h - 332,
                        f"for voluntarily donating {units} {unit_word} of blood (group {donation['blood_group']})")
    c.drawCentredString(w / 2, h - 355, f"on {_fmt_date(donation['donation_date'])}.")
    c.setFillColor(MUTED)
    c.setFont('Times-Italic', 14)
    c.drawCentredString(w / 2, h - 392, 'Your generosity helps save lives. Thank you for being a blood hero.')
    if total_donations and int(total_donations) > 1:
        c.setFont('Helvetica', 10)
        c.drawCentredString(w / 2, h - 412, f"Total donations recorded with Rakta Setu: {int(total_donations)}")

    # Footer: signatures + certificate number
    y = 95
    c.setStrokeColor(INK)
    c.setLineWidth(0.8)
    c.line(90, y, 270, y)
    c.line(w - 270, y, w - 90, y)
    c.setFillColor(INK)
    c.setFont('Helvetica', 10)
    c.drawCentredString(180, y - 14, 'Medical Officer')
    c.drawCentredString(w - 180, y - 14, 'Authorized Signatory')
    c.setFillColor(MUTED)
    c.setFont('Helvetica', 9)
    c.drawCentredString(w / 2, 62, f"Certificate No: {certificate_no(donation['id'])}   |   "
                                   f"Issued: {datetime.date.today().strftime('%d %B %Y')}")

    c.showPage()
    c.save()
    return buf.getvalue()
