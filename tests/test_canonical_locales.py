import unittest

from seo_growth_core import reciprocal_language_groups


class CanonicalLocales(unittest.TestCase):
    def setUp(self):
        self.host = "example.org"
        self.en, self.fr = ["https://example.org/" + k for k in ("en", "fr")]
        self.labels = [("x-default", self.en), ("en", self.en), ("fr", self.fr)]
        self.rows = [dict(url=url, canonical=url, html_lang=lang, alternates=self.labels)
                     for lang, url in self.labels[1:]]

    def test_default_can_share_a_language(self):
        self.assertEqual(len(reciprocal_language_groups(self.rows, self.host)), 2)

    def test_default_does_not_hide_wrong_language(self):
        self.rows[0]["html_lang"] = "fr"
        self.assertFalse(reciprocal_language_groups(self.rows, self.host))

    def test_real_languages_must_be_distinct(self):
        self.labels.append(("de", self.fr))
        self.assertFalse(reciprocal_language_groups(self.rows, self.host))

    def test_reciprocity_required(self):
        self.rows[1]["alternates"] = self.labels[1:]
        self.assertFalse(reciprocal_language_groups(self.rows, self.host))
