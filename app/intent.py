from typing import Literal

from app.bangla import normalize_digits

Intent = Literal["book", "info", "escalate", "unknown"]


def safety_reason(text: str) -> str | None:
    """Match the starter's limited safety vocabulary before intent classification."""
    text = normalize_digits(text).casefold()
    if any(word in text for word in ("জরুরি", "শ্বাসকষ্ট", "বুকে ব্যথা", "অজ্ঞান", "emergency", "chest pain")):
        return "emergency"
    if any(word in text for word in ("ওষুধ", "ঔষধ", "চিকিৎসা পরামর্শ", "রোগ নির্ণয়", "diagnose", "medicine dose", "prescription")):
        return "medical advice"
    if any(word in text for word in ("অভিযোগ", "মানুষের সাথে", "কর্মচারী", "human", "complaint")):
        return "human or complaint"
    return None


class RuleIntent:
    def classify(self, text: str) -> Intent:
        text = normalize_digits(text).casefold()
        if safety_reason(text) or "মানুষ" in text:
            return "escalate"
        if any(word in text for word in ("সিরিয়াল", "বুক", "appointment", "booking", "serial")):
            return "book"
        if any(word in text for word in ("ডাক্তার", "doctor", "ফি", "fee", "বিভাগ")):
            return "info"
        return "unknown"
