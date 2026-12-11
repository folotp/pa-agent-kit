"""The fixed phrases of the summary, the stub and the notification, in English and French (ADR D10, D13, D17).

They cost no model. A template names its fields in braces; `render` fills them. No phrase shows a state
name, a reason code, a V#, a D# or a W# (the reason's own plain text stands in for the code).
"""

LANGUAGES = ("en", "fr")
DEFAULT_LANGUAGE = "en"

# Headline per state (D3) and per next actor inside `in-review` (D17). `in-review.owner` serves the
# owner and an approver.
HEADLINES = {
    "en": {
        "closed": "CLOSED: {reason}",
        "unmanaged": "Not triaged here",
        "waiting-pa": "YOUR MOVE: {reason}",
        "needs-triage": "Triage is pending",
        "waiting-reporter": "Waiting for the reporter: {question}",
        "blocked": "Waiting for: {blockers} ({done} of {total} done)",
        "ready-to-schedule": "YOUR MOVE: schedule it, or close it",
        "ready-for-implementation": "Scheduled: nobody has started",
        "in-progress": "In progress: {claimant} since {date}",
        "in-review.owner": "YOUR REVIEW: {what} (#{pr})",
        "in-review.implementer": "In review: fixing findings (#{pr})",
        "in-review.automated-reviewer": "In review: automated review pending (#{pr})",
        "in-review.unknown": "YOUR REVIEW: readiness unknown (#{pr})",
    },
    "fr": {
        "closed": "FERMÉ : {reason}",
        "unmanaged": "Non trié ici",
        "waiting-pa": "À VOUS DE JOUER : {reason}",
        "needs-triage": "Tri en attente",
        "waiting-reporter": "En attente de l’auteur : {question}",
        "blocked": "En attente de : {blockers} ({done} sur {total} terminés)",
        "ready-to-schedule": "À VOUS DE JOUER : planifiez-la, ou fermez-la",
        "ready-for-implementation": "Planifié : personne n’a commencé",
        "in-progress": "En cours : {claimant} depuis le {date}",
        "in-review.owner": "À VOUS DE RÉVISER : {what} (#{pr})",
        "in-review.implementer": "En révision : correction des constats (#{pr})",
        "in-review.automated-reviewer": "En révision : revue automatisée en attente (#{pr})",
        "in-review.unknown": "À VOUS DE RÉVISER : état de la revue inconnu (#{pr})",
    },
}

# What the owner reviews, by deliverable (the `{what}` of the in-review headline).
REVIEW_WHAT = {
    "en": {"design": "design", "implementation": "pull request", "verification": "verification result"},
    "fr": {"design": "conception", "implementation": "pull request", "verification": "résultat de vérification"},
}

# The labels of the summary's first lines (D10), and its fixed sentences.
SUMMARY_LABELS = {
    "en": {"why": "Why", "do_next": "Do next", "since": "Since", "proposed": "Proposed", "history": "History",
           "stale": "flagged as stale after {days} days", "details": "Details for tools"},
    "fr": {"why": "Pourquoi", "do_next": "À faire", "since": "Depuis", "proposed": "Proposé", "history": "Historique",
           "stale": "signalé comme périmé après {days} jours", "details": "Détails pour les outils"},
}

# The stub of an outsider's issue (D8): no model, no untrusted text.
STUB_SUMMARY = {
    "en": "Outsider's issue. Moving it to Todo approves its text for triage and schedules it. "
          "To refuse, close it.",
    "fr": "Issue d’une personne extérieure. La passer à Todo approuve son texte pour le tri et la planifie. "
          "Pour la refuser, fermez-la.",
}

# The one @mention the writer ever posts (D10).
NOTIFICATION = {
    "en": "@{owner} Your move: {headline}. Details in the triage summary above.",
    "fr": "@{owner} À vous de jouer : {headline}. Détails dans le résumé du tri ci-dessus.",
}


def render(template_group, key, language=DEFAULT_LANGUAGE, **fields):
    """Fill the phrase `key` of `template_group` (one of the tables above) for `language`.

    An unknown language is an error, never a silent English fallback: a repository that asked for
    French must not get mixed output because a table lacks a phrase.
    """
    if language not in LANGUAGES:
        raise ValueError("unsupported language %r (expected one of %s)" % (language, ", ".join(LANGUAGES)))
    return template_group[language][key].format(**fields)
