"""Email wording for patient notifications (RT-008).

`patient_email` turns a notification into (subject, body), or None when that kind of
notification is not emailed. Only `doctor_unavailable` is emailed: the doctor became unavailable
(RT-008) or was called to an emergency (GFR-013), and the patient has to choose what happens next.
"""

from datetime import datetime
from typing import Any

from app.core.config import get_settings

EMAIL_KINDS = frozenset({"doctor_unavailable"})


def _when(value: Any) -> str | None:
    """'Fri 11 Dec 2026, 09:00' in the application time zone; None when there is no time."""
    if value is None:
        return None
    moment = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    return moment.astimezone(get_settings().tz).strftime("%a %d %b %Y, %H:%M")


def patient_email(kind: str, payload: dict[str, Any]) -> tuple[str, str] | None:
    if kind not in EMAIL_KINDS:
        return None
    link = f"{get_settings().app_public_url.rstrip('/')}/notifications"
    if payload.get("reason") == "urgent_case":   # GFR-013: the system already moved or cancelled the visit
        old, new = _when(payload.get("old_start")), _when(payload.get("new_start"))
        if new:
            subject = "Your home visit has a new time"
            text = [f"Your doctor was called to an emergency, so your visit on {old} was moved to {new}.",
                    f"Accept the new time, choose another one, or cancel here: {link}",
                    "If you do nothing, the new time stays."]
        else:
            subject = "Your home visit was cancelled"
            text = [f"Your doctor was called to an emergency and no other time was free, "
                    f"so your visit on {old} was cancelled.",
                    f"Please send a new request here: {link}"]
    else:                                         # RT-008: the doctor marked the time as unavailable
        subject = "Your doctor is unavailable for your home visit"
        text = [f"Your doctor is unavailable for your visit on {_when(payload.get('scheduled_start'))}."]
        option = payload.get("proposed_option")
        if option:
            text[0] += f" We propose {option.get('doctor_name') or 'another doctor'} on {_when(option.get('starts_at'))}."
            text.append(f"Accept this time, choose another one, or cancel here: {link}")
        else:
            text.append(f"Please choose another time or cancel here: {link}")
        text.append("Your visit stays booked until you answer.")
    return subject, "\n\n".join(["Dear patient,", *text, "Mobile Healthcare"])
