import re

_PHONE_PATTERN = re.compile(r"\+?[0-9().\-\s]+")


def is_valid_phone(phone):
    if not phone:
        return True
    digits = re.sub(r"\D", "", phone)
    return len(phone) <= 30 and 7 <= len(digits) <= 15 and _PHONE_PATTERN.fullmatch(phone) is not None
