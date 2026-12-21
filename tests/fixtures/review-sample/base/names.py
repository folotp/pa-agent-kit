import re


def slugify(text):
    """Lowercase text with runs of non-alphanumerics replaced by one dash."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
