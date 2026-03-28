KEYWORDS = [
    "india",
    "modi",
    "india china",
    "india pakistan",
    "indian economy",
    "kashmir",
    "china",
    "pakistan"
]


def is_relevant(text):

    if text is None:
        return False

    text = text.lower()

    for keyword in KEYWORDS:

        if keyword in text:
            return True

    return False