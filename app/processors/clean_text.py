import re

def normalize_text(text):

    if text is None:
        return ""

    text = text.lower()

    # remove urls
    text = re.sub(r"http\S+", "", text)

    # remove punctuation
    text = re.sub(r"[^\w\s]", "", text)

    # remove extra whitespace
    text = re.sub(r"\s+", " ", text).strip()

    return text