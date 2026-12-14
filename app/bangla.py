"""Conservative normalization for the demo's structured fields."""
import re
import unicodedata
from datetime import date, datetime
from typing import Literal

_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_CARDINALS = """
শূন্য এক দুই তিন চার পাঁচ ছয় সাত আট নয়
দশ এগারো বারো তেরো চৌদ্দ পনেরো ষোলো সতেরো আঠারো উনিশ
বিশ একুশ বাইশ তেইশ চব্বিশ পঁচিশ ছাব্বিশ সাতাশ আটাশ ঊনত্রিশ
ত্রিশ একত্রিশ বত্রিশ তেত্রিশ চৌত্রিশ পঁয়ত্রিশ ছত্রিশ সাঁইত্রিশ আটত্রিশ ঊনচল্লিশ
চল্লিশ একচল্লিশ বিয়াল্লিশ তেতাল্লিশ চুয়াল্লিশ পঁয়তাল্লিশ ছেচল্লিশ সাতচল্লিশ আটচল্লিশ ঊনপঞ্চাশ
পঞ্চাশ একান্ন বাহান্ন তিপ্পান্ন চুয়ান্ন পঞ্চান্ন ছাপ্পান্ন সাতান্ন আটান্ন ঊনষাট
ষাট একষট্টি বাষট্টি তেষট্টি চৌষট্টি পঁয়ষট্টি ছেষট্টি সাতষট্টি আটষট্টি ঊনসত্তর
সত্তর একাত্তর বাহাত্তর তিয়াত্তর চুয়াত্তর পঁচাত্তর ছিয়াত্তর সাতাত্তর আটাত্তর ঊনআশি
আশি একাশি বিরাশি তিরাশি চুরাশি পঁচাশি ছিয়াশি সাতাশি আটাশি ঊননব্বই
নব্বই একানব্বই বিরানব্বই তিরানব্বই চুরানব্বই পঁচানব্বই ছিয়ানব্বই সাতানব্বই আটানব্বই নিরানব্বই
"""
_NUMBER_WORDS = unicodedata.normalize("NFC", _CARDINALS).split()
_NUMBERS = {word: i for i, word in enumerate(_NUMBER_WORDS)}
_NUMBERS.update({"জিরো": 0, "দুই": 2, "একশ": 100, "একশো": 100, "শত": 100})
_MONTHS = "জানুয়ারি ফেব্রুয়ারি মার্চ এপ্রিল মে জুন জুলাই আগস্ট সেপ্টেম্বর অক্টোবর নভেম্বর ডিসেম্বর"
_MONTH_NAMES = unicodedata.normalize("NFC", _MONTHS).split()
_MONTH_PATTERN = "|".join(_MONTH_NAMES)
_YES = {"হ্যাঁ", "হ্যা", "জি", "yes", "confirm", "নিশ্চিত"}
_NO = {"না", "no", "cancel", "বাতিল"}


def spoken_number(number: int) -> str:
    if 0 <= number < 100:
        return _NUMBER_WORDS[number]
    if 100 <= number < 1000:
        hundreds, remainder = divmod(number, 100)
        prefix = f"{_NUMBER_WORDS[hundreds]}শো"
    elif 1000 <= number < 10000:
        thousands, remainder = divmod(number, 1000)
        prefix = f"{_NUMBER_WORDS[thousands]} হাজার"
    else:
        return str(number)
    return f"{prefix} {spoken_number(remainder)}" if remainder else prefix


def spoken_appointment(iso_date: str, arrival: str) -> str:
    when = datetime.fromisoformat(f"{iso_date}T{arrival}")
    period = next(label for end, label in (
        (5, "রাত"), (6, "ভোর"), (12, "সকাল"), (15, "দুপুর"),
        (18, "বিকেল"), (20, "সন্ধ্যা"), (24, "রাত"),
    ) if when.hour < end)
    clock = f"{period} {spoken_number(when.hour % 12 or 12)}টা"
    if when.minute:
        clock += f" {spoken_number(when.minute)} মিনিট"
    return f"{spoken_number(when.day)} {_MONTH_NAMES[when.month - 1]} {spoken_number(when.year)}, {clock}"


def normalize_digits(text: str) -> str:
    return unicodedata.normalize("NFC", text).translate(_DIGITS).strip()


def field_text(text: str) -> str:
    value = normalize_digits(text)
    return value[:-1].rstrip() if value.endswith((".", "।")) else value


def normalize_number(text: str) -> int | None:
    value = field_text(text)
    if re.fullmatch(r"[0-9]{1,4}", value):
        return int(value)
    if value in _NUMBERS:
        return _NUMBERS[value]
    for marker, unit in ((" হাজার", 1000), ("শো", 100), ("শত", 100), ("শ", 100)):
        match = re.fullmatch(rf"(.+?){marker}(?: (.+))?", value)
        if match:
            left, right = match.groups()
            multiplier = _NUMBERS.get(left.strip())
            remainder = normalize_number(right) if right else 0
            if multiplier in range(1, 10) and remainder is not None and remainder < unit:
                return multiplier * unit + remainder
    return None


def normalize_menu_number(text: str) -> int | None:
    value = field_text(text).casefold().rstrip("?!।.").strip().removeprefix("তালিকার ")
    value = re.sub(r"^(?:নম্বর(?:টা|টি)?|নাম্বার|number|option)(?: (?:হল|হলো|হচ্ছে|is))?[ :]+", "", value)
    value = re.sub(r" (?:নম্বর|নাম্বার)$", "", value)
    return normalize_number(value)


def normalize_phone(text: str) -> str | None:
    parts = re.split(r"[\s-]+", field_text(text))
    digits = []
    for part in parts:
        if re.fullmatch(r"[0-9]+", part):
            digits.append(part)
        elif _NUMBERS.get(part) in range(10):
            digits.append(str(_NUMBERS[part]))
        else:
            return None
    number = "".join(digits)
    return number if re.fullmatch(r"01[0-9]{9}", number) else None


def normalize_date(text: str) -> date | None:
    value = field_text(text).casefold()
    iso = re.fullmatch(r"([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})", value)
    local = re.fullmatch(r"([0-9]{1,2})([/.-])([0-9]{1,2})\2([0-9]{4})", value)
    spoken = re.fullmatch(rf"(.+?) ({_MONTH_PATTERN}) (.+?)(?: সাল)?", value)
    if iso:
        year, month, day = map(int, iso.groups())
    elif local:
        day, _, month, year = local.groups()
        day, month, year = int(day), int(month), int(year)
    elif spoken:
        day_text, month_text, year_text = spoken.groups()
        day = 1 if day_text in {"পহেলা", "প্রথম"} else normalize_number(day_text.removesuffix("ই"))
        month = _MONTH_NAMES.index(month_text) + 1
        year = normalize_number(year_text)
        if day is None or year is None or year < 1000:
            return None
    else:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def recognize_confirmation(text: str) -> Literal["yes", "no", "uncertain"]:
    token = field_text(text).casefold()
    if token in _YES:
        return "yes"
    if token in _NO:
        return "no"
    return "uncertain"
