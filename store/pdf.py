from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_order_pdf(order):
    """Generate a clean A4 PDF invoice for a given Order instance."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Invoice {order.order_number}",
    )

    styles = getSampleStyleSheet()
    brand_style = ParagraphStyle(
        "BrandHeader",
        parent=styles["Heading1"],
        fontSize=18,
        leading=22,
        textColor=colors.white,
        spaceAfter=2,
    )
    brand_sub = ParagraphStyle(
        "BrandSub",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#dbeafe"),
    )
    section_title = ParagraphStyle(
        "SectionTitle",
        parent=styles["Heading3"],
        fontSize=10.5,
        leading=14,
        textColor=colors.HexColor("#1d4ed8"),
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "BodyTextClean",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#111827"),
    )
    muted_style = ParagraphStyle(
        "MutedText",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#6b7280"),
    )

    elements = []

    banner_table = Table(
        [
            [
                Paragraph("<b>AuroraStore</b>", brand_style),
                Paragraph(
                    f"<b>ORDER INVOICE</b><br/>{escape(order.order_number)}",
                    ParagraphStyle(
                        "InvoiceTag",
                        parent=styles["Normal"],
                        alignment=2,
                        fontSize=11,
                        leading=15,
                        textColor=colors.white,
                    ),
                ),
            ],
            [
                Paragraph("Online Shopping &amp; Order Receipt", brand_sub),
                Paragraph(
                    f"Issued: {order.created_at:%b %d, %Y %I:%M %p}",
                    ParagraphStyle("InvoiceDate", parent=brand_sub, alignment=2),
                ),
            ],
        ],
        colWidths=[105 * mm, 73 * mm],
    )
    banner_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#2563eb")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 14),
                ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                ("TOPPADDING", (0, 0), (-1, 0), 12),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
                ("TOPPADDING", (0, 1), (-1, 1), 0),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 12),
            ]
        )
    )
    elements.append(banner_table)
    elements.append(Spacer(1, 12))

    customer = order.customer
    phone_val = order.shipping_phone or customer.phone
    city_val = order.shipping_city or customer.city
    addr_val = order.shipping_address or customer.address

    customer_lines = [
        f"<b>{escape(customer.full_name)}</b>",
        escape(customer.email),
    ]
    if phone_val:
        customer_lines.append(f"Phone: {escape(phone_val)}")
    if city_val or addr_val:
        location = ", ".join(part for part in (addr_val, city_val) if part)
        customer_lines.append(escape(location))

    order_meta_lines = [
        f"<b>Order #:</b> {escape(order.order_number)}",
        f"<b>Status:</b> {escape(order.get_status_display())}",
        f"<b>Payment:</b> {escape(order.get_payment_status_display())}",
        f"<b>Delivery Zone:</b> {escape(order.get_delivery_zone_display())}",
        f"<b>Date:</b> {order.created_at:%Y-%m-%d %H:%M}",
    ]
    if order.coupon_code:
        order_meta_lines.append(f"<b>Coupon:</b> {escape(order.coupon_code)}")

    info_table = Table(
        [
            [
                Paragraph("BILL TO / SHIPPING", section_title),
                Paragraph("ORDER DETAILS", section_title),
            ],
            [
                Paragraph("<br/>".join(customer_lines), body_style),
                Paragraph("<br/>".join(order_meta_lines), body_style),
            ],
        ],
        colWidths=[98 * mm, 80 * mm],
    )
    info_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#cbd5e1")),
                ("LINEBEFORE", (1, 0), (1, -1), 0.75, colors.HexColor("#e2e8f0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 4),
                ("TOPPADDING", (0, 1), (-1, 1), 2),
                ("BOTTOMPADDING", (0, 1), (-1, 1), 10),
            ]
        )
    )
    elements.append(info_table)
    elements.append(Spacer(1, 14))

    table_data = [
        [
            Paragraph("<b>#</b>", body_style),
            Paragraph("<b>Product</b>", body_style),
            Paragraph("<b>SKU</b>", body_style),
            Paragraph("<b>Qty</b>", ParagraphStyle("RightHead", parent=body_style, alignment=2)),
            Paragraph("<b>Unit Price</b>", ParagraphStyle("RightHead", parent=body_style, alignment=2)),
            Paragraph("<b>Line Total</b>", ParagraphStyle("RightHead", parent=body_style, alignment=2)),
        ]
    ]

    for idx, item in enumerate(order.items.select_related("product").all(), start=1):
        product_label = escape(item.product.name)
        if item.selected_size:
            product_label += f"<br/><font size='8' color='#6b7280'>Size: {escape(item.selected_size)}</font>"
        table_data.append(
            [
                Paragraph(str(idx), body_style),
                Paragraph(product_label, body_style),
                Paragraph(escape(item.product.sku), muted_style),
                Paragraph(str(item.quantity), ParagraphStyle("RightCell", parent=body_style, alignment=2)),
                Paragraph(
                    f"${item.unit_price:,.2f}",
                    ParagraphStyle("RightCell", parent=body_style, alignment=2),
                ),
                Paragraph(
                    f"<b>${item.line_total:,.2f}</b>",
                    ParagraphStyle("RightCell", parent=body_style, alignment=2),
                ),
            ]
        )

    subtotal_val = order.subtotal_amount if order.subtotal_amount > Decimal("0.00") else order.total_amount
    summary_rows = [
        (
            "Items Subtotal",
            f"${subtotal_val:,.2f}",
        )
    ]
    if order.discount_amount and order.discount_amount > Decimal("0.00"):
        coupon_tag = f" ({escape(order.coupon_code)})" if order.coupon_code else ""
        summary_rows.append((f"Coupon Discount{coupon_tag}", f"-${order.discount_amount:,.2f}"))
    summary_rows.append(
        (
            f"Courier ({escape(order.get_delivery_zone_display())})",
            f"${order.courier_charge:,.2f}",
        )
    )

    for label, amount_str in summary_rows:
        table_data.append(
            [
                "",
                "",
                "",
                "",
                Paragraph(label, ParagraphStyle("SubLbl", parent=muted_style, alignment=2)),
                Paragraph(amount_str, ParagraphStyle("SubVal", parent=body_style, alignment=2)),
            ]
        )

    table_data.append(
        [
            "",
            "",
            "",
            "",
            Paragraph("<b>Grand Total</b>", ParagraphStyle("TotalLbl", parent=body_style, alignment=2)),
            Paragraph(
                f"<b>${order.total_amount:,.2f}</b>",
                ParagraphStyle(
                    "TotalAmt",
                    parent=body_style,
                    alignment=2,
                    fontSize=11,
                    textColor=colors.HexColor("#1d4ed8"),
                ),
            ),
        ]
    )

    summary_count = len(summary_rows) + 1
    items_table = Table(
        table_data,
        colWidths=[10 * mm, 66 * mm, 26 * mm, 14 * mm, 32 * mm, 30 * mm],
        repeatRows=1,
    )
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eff6ff")),
                ("LINEBELOW", (0, 0), (-1, 0), 1, colors.HexColor("#bfdbfe")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -(summary_count + 1)), [colors.white, colors.HexColor("#f8fafc")]),
                ("LINEBELOW", (0, 1), (-1, -(summary_count + 1)), 0.5, colors.HexColor("#e5e7eb")),
                ("BACKGROUND", (0, -summary_count), (-1, -2), colors.HexColor("#f8fafc")),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#eff6ff")),
                ("LINEABOVE", (0, -1), (-1, -1), 1, colors.HexColor("#60a5fa")),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(items_table)

    if order.notes:
        elements.append(Spacer(1, 14))
        elements.append(Paragraph("ORDER NOTES", section_title))
        elements.append(Paragraph(escape(order.notes).replace("\n", "<br/>"), body_style))

    elements.append(Spacer(1, 20))
    elements.append(
        Paragraph(
            "Thank you for shopping with AuroraStore. Generated directly from your order record.",
            muted_style,
        )
    )

    doc.build(elements)
    return buffer.getvalue()
