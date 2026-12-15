import os
import sys

def generate_pdf():
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.lib import colors
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    except ImportError:
        print("reportlab is not installed. Installing it now...")
        import subprocess
        subprocess.check_call([sys.executable, "-m", "pip", "install", "reportlab"])
        from reportlab.lib.pagesizes import letter
        from reportlab.lib import colors
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

    pdf_path = "sample_invoice.pdf"
    doc = SimpleDocTemplate(pdf_path, pagesize=letter, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    story = []

    styles = getSampleStyleSheet()
    
    # Custom Styles
    title_style = ParagraphStyle(
        'InvoiceTitle',
        parent=styles['Heading1'],
        fontSize=20,
        leading=24,
        textColor=colors.HexColor('#1e293b'),
        alignment=0
    )
    normal_style = ParagraphStyle(
        'InvoiceNormal',
        parent=styles['Normal'],
        fontSize=9,
        leading=13,
        textColor=colors.HexColor('#334155')
    )
    header_style = ParagraphStyle(
        'InvoiceHeader',
        parent=styles['Normal'],
        fontSize=9,
        leading=13,
        textColor=colors.HexColor('#ffffff'),
        fontName='Helvetica-Bold'
    )
    bold_style = ParagraphStyle(
        'InvoiceBold',
        parent=styles['Normal'],
        fontSize=9,
        leading=13,
        fontName='Helvetica-Bold',
        textColor=colors.HexColor('#0f172a')
    )

    story.append(Paragraph("TAX INVOICE", title_style))
    story.append(Spacer(1, 15))

    # Header section: Supplier vs Invoice Info
    header_data = [
        [
            Paragraph("<b>Supplier:</b><br/>TATA STEEL LTD<br/>Bombay House, Homi Mody Street<br/>Mumbai, Maharashtra - 400001<br/><b>GSTIN: 27AAACR5055K1Z5</b>", normal_style),
            Paragraph("<b>Invoice No:</b> GST/2026/0042<br/><b>Date:</b> 2026-07-06<br/><b>Place of Supply:</b> Maharashtra (27)<br/><b>Currency:</b> INR", normal_style)
        ]
    ]
    header_table = Table(header_data, colWidths=[270, 270])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 10),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 15))

    # Recipient details
    bill_data = [
        [
            Paragraph("<b>Bill To (Recipient):</b><br/>RECIPIENT INDUSTRIAL PVT LTD<br/>Plot No 12, Industrial Area<br/>Pune, Maharashtra - 411001<br/><b>GSTIN: 27BBBCR9087H1Z4</b>", normal_style)
        ]
    ]
    bill_table = Table(bill_data, colWidths=[540])
    bill_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f8fafc')),
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor('#cbd5e1')),
        ('PADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(bill_table)
    story.append(Spacer(1, 20))

    # Table columns: Sl, Description, HSN/SAC, Qty, Rate, Taxable, CGST, SGST, IGST, Total
    table_data = [
        [
            Paragraph("Sl No", header_style),
            Paragraph("Description", header_style),
            Paragraph("HSN/SAC", header_style),
            Paragraph("Qty", header_style),
            Paragraph("Rate", header_style),
            Paragraph("Taxable Val", header_style),
            Paragraph("CGST", header_style),
            Paragraph("SGST", header_style),
            Paragraph("Total Amt", header_style)
        ],
        [
            Paragraph("1", normal_style),
            Paragraph("Hot Rolled Steel Sheet", normal_style),
            Paragraph("7208", normal_style),
            Paragraph("2", normal_style),
            Paragraph("2000.00", normal_style),
            Paragraph("4000.00", normal_style),
            Paragraph("9% (360.00)", normal_style),
            Paragraph("9% (360.00)", normal_style),
            Paragraph("4720.00", normal_style)
        ],
        [
            Paragraph("2", normal_style),
            Paragraph("Steel Wire Rod", normal_style),
            Paragraph("7213", normal_style),
            Paragraph("10", normal_style),
            Paragraph("100.00", normal_style),
            Paragraph("1000.00", normal_style),
            Paragraph("9% (90.00)", normal_style),
            Paragraph("9% (90.00)", normal_style),
            Paragraph("1180.00", normal_style)
        ],
        [
            "", Paragraph("<b>Total</b>", bold_style), "", "", "",
            Paragraph("<b>5000.00</b>", bold_style),
            Paragraph("<b>450.00</b>", bold_style),
            Paragraph("<b>450.00</b>", bold_style),
            Paragraph("<b>5900.00</b>", bold_style)
        ]
    ]

    col_widths = [35, 135, 55, 35, 55, 65, 55, 55, 55]
    item_table = Table(table_data, colWidths=col_widths)
    item_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1e293b')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('GRID', (0,0), (-1,-2), 0.5, colors.HexColor('#e2e8f0')),
        ('PADDING', (0,0), (-1,-1), 6),
        ('LINEABOVE', (0,-1), (-1,-1), 1.5, colors.HexColor('#0f172a')),
        ('BOTTOMPADDING', (0,-1), (-1,-1), 8),
    ]))
    story.append(item_table)
    story.append(Spacer(1, 20))

    # Summary box
    summary_data = [
        [Paragraph("Total Taxable Value:", normal_style), Paragraph("INR 5,000.00", bold_style)],
        [Paragraph("Total CGST (9%):", normal_style), Paragraph("INR 450.00", bold_style)],
        [Paragraph("Total SGST (9%):", normal_style), Paragraph("INR 450.00", bold_style)],
        [Paragraph("Total IGST:", normal_style), Paragraph("INR 0.00", bold_style)],
        [Paragraph("Grand Total:", bold_style), Paragraph("INR 5,900.00", bold_style)]
    ]
    summary_table = Table(summary_data, colWidths=[150, 100])
    summary_table.setStyle(TableStyle([
        ('ALIGN', (0,0), (-1,-1), 'RIGHT'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('LINEBELOW', (0,3), (1,3), 1, colors.HexColor('#94a3b8')),
        ('PADDING', (0,0), (-1,-1), 4),
    ]))
    
    wrapper_data = [
        ["", summary_table]
    ]
    wrapper_table = Table(wrapper_data, colWidths=[290, 250])
    wrapper_table.setStyle(TableStyle([
        ('ALIGN', (0,0), (-1,-1), 'RIGHT'),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
    ]))
    story.append(wrapper_table)

    doc.build(story)
    print("Realistic tax invoice PDF generated at sample_invoice.pdf")

if __name__ == '__main__':
    generate_pdf()
