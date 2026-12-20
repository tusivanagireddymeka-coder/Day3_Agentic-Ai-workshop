"""ReportLab PDF generator for complete downloadable AI travel reports."""

from io import BytesIO
from typing import List

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from models.schemas import FinalTravelReport


def _inr(amount: float) -> str:
    return f"Rs. {amount:,.0f}"


def generate_pdf_bytes(report: FinalTravelReport) -> bytes:
    """Render a FinalTravelReport into a clean, print-ready PDF byte stream."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=report.title,
        author="VoyageMind AI Multi-Agent Travel Planner",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=19,
        leading=23,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    section_style = ParagraphStyle(
        "SectionHeading",
        parent=styles["Heading2"],
        fontSize=13,
        leading=17,
        textColor=colors.HexColor("#0D9488"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=4,
    )
    small_style = ParagraphStyle(
        "Small",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#475569"),
    )

    story: List[object] = []
    req = report.user_request
    dest = report.selected_destination
    b = report.budget_output.breakdown

    # Title
    story.append(Paragraph(f"VoyageMind AI Travel Report: {report.title}", title_style))
    story.append(
        Paragraph(
            f"Plan ID: {report.plan_id} | Generated: {report.created_at} | Model: {report.destination_output.model_used}",
            subtitle_style,
        )
    )

    # Trip Overview Table
    overview_data = [
        ["Starting Location", req.starting_location, "Selected Destination", f"{dest.destination_name} ({dest.state_or_region})"],
        ["Travel Dates", f"{req.start_date} ({req.duration_days} days)", "Travelers", f"{req.num_travelers} ({req.travel_style})"],
        ["Target Budget", _inr(req.budget_inr), "Estimated Total", f"{_inr(b.total_estimated_inr)} ({_inr(b.per_person_inr)}/person)"],
        ["Preferred Transport", req.preferred_transportation, "Stay Preference", req.accommodation_preference],
    ]
    overview_table = Table(overview_data, colWidths=[34 * mm, 54 * mm, 36 * mm, 54 * mm])
    overview_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#F1F5F9")),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(overview_table)
    story.append(Spacer(1, 6))

    # 1. Destination Overview
    story.append(Paragraph("1. Destination Specialist Recommendation", section_style))
    story.append(Paragraph(dest.description, body_style))
    story.append(
        Paragraph(
            f"<b>Distance:</b> {dest.estimated_travel_distance_text} | "
            f"<b>Suitability Score:</b> {dest.suitability_score}/100 | "
            f"<b>Weather Guidance:</b> {dest.seasonal_weather_note}",
            body_style,
        )
    )
    story.append(
        Paragraph(
            f"<b>Main Attractions:</b> {', '.join(dest.main_attractions)}",
            body_style,
        )
    )
    if dest.hidden_gems:
        story.append(
            Paragraph(f"<b>Hidden Gems:</b> {', '.join(dest.hidden_gems)}", body_style)
        )

    # 2. Budget Breakdown
    story.append(Paragraph("2. Budget Breakdown (AI Estimate)", section_style))
    budget_rows = [
        ["Expense Category", "Group Total", "Per Person"],
        ["Intercity Transportation", _inr(b.transportation_inr), _inr(b.transportation_inr / max(1, req.num_travelers))],
        [f"Accommodation ({b.accommodation_nights} nights)", _inr(b.accommodation_inr), _inr(b.accommodation_inr / max(1, req.num_travelers))],
        ["Food & Dining", _inr(b.food_inr), _inr(b.food_inr / max(1, req.num_travelers))],
        ["Activities & Sightseeing", _inr(b.activities_sightseeing_inr), _inr(b.activities_sightseeing_inr / max(1, req.num_travelers))],
        ["Local Transportation", _inr(b.local_transportation_inr), _inr(b.local_transportation_inr / max(1, req.num_travelers))],
        ["Miscellaneous", _inr(b.miscellaneous_inr), _inr(b.miscellaneous_inr / max(1, req.num_travelers))],
        ["Emergency Reserve", _inr(b.emergency_reserve_inr), _inr(b.emergency_reserve_inr / max(1, req.num_travelers))],
        ["Total Estimated Expenditure", _inr(b.total_estimated_inr), _inr(b.per_person_inr)],
        ["Remaining Budget", _inr(b.remaining_budget_inr), "Within Budget" if b.within_budget else "Over Budget"],
    ]
    budget_table = Table(budget_rows, colWidths=[88 * mm, 45 * mm, 45 * mm])
    budget_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("BACKGROUND", (0, -2), (-1, -1), colors.HexColor("#F0FDFA")),
                ("FONTNAME", (0, -2), (-1, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(budget_table)
    story.append(Paragraph(b.price_label, small_style))

    # 3. Accommodation & Transport Guidance
    story.append(Paragraph("3. Stay & Transportation Guidance", section_style))
    for item in report.accommodation_suggestions + report.transportation_recommendations:
        story.append(Paragraph(f"• {item}", body_style))

    # 4. Day-by-Day Itinerary
    story.append(Paragraph("4. Day-by-Day Travel Itinerary", section_style))
    for day in report.itinerary_output.days:
        story.append(
            Paragraph(
                f"<b>Day {day.day_number} ({day.date}) — {day.theme}</b> | Est. Daily Spend: {_inr(day.daily_expenditure_inr)}",
                body_style,
            )
        )
        for label, slots in [
            ("Morning", day.morning_activities),
            ("Afternoon", day.afternoon_activities),
            ("Evening", day.evening_activities),
        ]:
            for slot in slots:
                story.append(
                    Paragraph(
                        f"&nbsp;&nbsp;<b>{label} ({slot.time_range}):</b> {slot.title} — {slot.description} "
                        f"[{slot.location}, Est: {_inr(slot.estimated_cost_inr)}]",
                        small_style,
                    )
                )
        meals_str = " | ".join(
            f"{m.meal_type}: {m.suggestion} ({_inr(m.estimated_cost_inr)})"
            for m in day.food_suggestions
        )
        story.append(Paragraph(f"&nbsp;&nbsp;<b>Meals:</b> {meals_str}", small_style))
        story.append(
            Paragraph(
                f"&nbsp;&nbsp;<b>Transit:</b> {day.transportation_requirements} | <b>Rest:</b> {day.rest_and_flex_time}",
                small_style,
            )
        )
        story.append(Spacer(1, 5))

    # 5. Travel Tips & Disclaimer
    story.append(Paragraph("5. Travel Tips & Packing", section_style))
    for tip in report.itinerary_output.travel_tips:
        story.append(Paragraph(f"• {tip}", body_style))
    if report.itinerary_output.packing_suggestions:
        story.append(
            Paragraph(
                f"<b>Packing Checklist:</b> {', '.join(report.itinerary_output.packing_suggestions)}",
                body_style,
            )
        )

    story.append(Spacer(1, 8))
    story.append(Paragraph(f"<b>Disclaimer:</b> {report.disclaimer}", small_style))

    doc.build(story)
    return buffer.getvalue()
