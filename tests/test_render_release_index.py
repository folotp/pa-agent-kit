import unittest

from tools.workshop.render_release_index import render


def release(tag, date, *, draft=False):
    return {
        "tag_name": tag,
        "published_at": f"{date}T00:00:00Z",
        "html_url": f"https://example.com/releases/tag/{tag}",
        "draft": draft,
    }


class ReleaseIndexTest(unittest.TestCase):
    def test_published_releases_use_exact_families_and_publication_order(self):
        pages = [
            [
                release("organon/v1.5.6", "2026-11-24"),
                release("organon-addon/v1.0.0", "2026-11-25"),
            ],
            [
                release("organon/v1.5.7", "2026-11-25"),
                release("organon/v1.5.8", "2026-11-26", draft=True),
                release("harness-v1.6", "2026-12-03"),
                release("stable", "2026-12-03"),
            ],
        ]
        index = render(pages, ["organon", "projectionlab"])
        harness, rest = index.split("## organon")
        organon, projectionlab = rest.split("## projectionlab")

        self.assertIn("[`harness-v1.6`](https://example.com/releases/tag/harness-v1.6)", harness)
        self.assertIn("[`organon/v1.5.7`](https://example.com/releases/tag/organon/v1.5.7)", organon)
        self.assertLess(organon.index("organon/v1.5.7"), organon.index("organon/v1.5.6"))
        self.assertNotIn("organon/v1.5.8", index)
        self.assertNotIn("organon-addon", index)
        self.assertNotIn("stable", index)
        self.assertIn("No published releases yet.", projectionlab)
