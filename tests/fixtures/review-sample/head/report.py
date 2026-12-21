import re


def make_slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def report_name(title):
    return "report-" + make_slug(title)
