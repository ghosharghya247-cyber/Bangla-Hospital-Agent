"""Resolve a voice turn against the doctors and menu numbers offered by the hospital."""
import re

from sqlalchemy import select

from app import db as legacy
from app.bangla import normalize_menu_number, normalize_number
from app.foundation.facts import phrase

_TITLE = re.compile(r"^(?:ডাক্তার |ডক্টর |ডা[.ঃ:] *|ডা |doctor |dr\.[ ]*|dr )")
_BOOKING_REQUEST = re.compile(
    r" (?:সিরিয়াল(?:টা|টি)?|অ্যাপয়েন্টমেন্ট|appointment) "
    r"(?:নিতে চাই|বুক করতে চাই|চাই|দিন)$"
)
_PUNCTUATION = str.maketrans({character: " " for character in ".,।!?;:()–—"})
_UNCLEAR = {"না", "নয়", "বাদ", "অথবা", "কিংবা", "নাকি", "or", "not", "don't", "except"}
_INFO_QUESTIONS = {"ফি", "fee", "কত", "কখন", "কোথায়", "সম্পর্কে"}


def list_doctors(connection, tenant, storage):
    doctors = storage.doctors
    listing = select(doctors)
    if storage is not legacy:
        departments = storage.departments
        listing = listing.join(departments, (departments.c.hospital_id == doctors.c.hospital_id)
                               & (departments.c.id == doctors.c.department_id)).add_columns(
            departments.c.name_bn.label("department")
        ).where(doctors.c.active.is_(True))
    return connection.execute(listing.where(doctors.c.hospital_id == tenant).order_by(doctors.c.id)).mappings().all()


def doctor_options(doctors, choice_ids):
    by_id = {doctor["id"]: doctor for doctor in doctors}
    return {number: by_id[doctor_id] for number, doctor_id in enumerate(choice_ids, 1) if doctor_id in by_id}


def aliases(doctor):
    return {_TITLE.sub("", phrase(name)) for name in (doctor["name"], doctor.get("name_en")) if name} - {""}


def voice_doctor(text, options, *, allow_number):
    """Match a complete configured name, optionally followed by its own menu number."""
    query = phrase(text).rstrip("!,").removeprefix("আমি ")
    request = _BOOKING_REQUEST.search(query)
    if request:
        query = query[:request.start()].removesuffix(" এর")
    if allow_number and (number := normalize_menu_number(query)) is not None:
        return options.get(number)
    query = _TITLE.sub("", query)
    matches = []
    for number, doctor in options.items():
        for alias in aliases(doctor):
            if query == alias or (request and query == alias + "ের"):
                matches.append(doctor)
                break
            if query.startswith((alias + " ", alias + ",")):
                suffix = query[len(alias):].lstrip(" ,")
                if normalize_menu_number(suffix) == number:
                    matches.append(doctor)
                    break
    return matches[0] if len(matches) == 1 else None


def allowed_model_choices(text, options, *, menu_offered):
    """Keep explicit negation and conflicting choices on the clarification path."""
    words = phrase(text).translate(_PUNCTUATION).split()
    if _UNCLEAR.intersection(words) or _INFO_QUESTIONS.intersection(words):
        return set()
    numbers = {number for word in words if (number := normalize_number(word)) is not None}
    if numbers and not menu_offered:
        return set()
    utterance = " " + " ".join(words) + " "
    mentioned = numbers
    for number, doctor in options.items():
        names = (" ".join(alias.translate(_PUNCTUATION).split()) for alias in aliases(doctor))
        if any(f" {name} " in utterance or f" {name}ের " in utterance for name in names if name):
            mentioned.add(number)
    if len(mentioned) > 1:
        return set()
    return set(options).intersection(mentioned) if mentioned else set(options)
