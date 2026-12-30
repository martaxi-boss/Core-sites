import copy
import unittest
from growth_engine.catalog_review import bind_review
from growth_engine.catalog_translation import pair_hash


class ReviewGate(unittest.TestCase):
    def setUp(self):
        row = dict(id="sample", language="en", sourceHash="a"*64, candidateHash="b"*64)
        self.pending = [dict(row, status="structural_review"), dict(row, language="fr", status="missing")]
        text = {"title": "Sample"}
        self.receipt = dict(snapshot="c"*64, reviewedBy="fixture", decisions=[
            dict(row, targetHash=pair_hash(text), text=text, decision="approved",
                 reviewedFields=["title"], checks=["meaning", "language", "facts"])])
        self.policy = dict(snapshot="c"*64, reviewer="fixture", fields=["title"],
                           target_hash=pair_hash, accept=lambda key, text: key == ("sample", "en"))

    def bind(self):
        return bind_review(self.pending, self.receipt, **self.policy)

    def test_partial_review_corrected_final_only(self):
        result = self.bind()
        self.assertEqual(len(result), 1)
        result[0]["text"].clear()
        self.assertEqual(self.receipt["decisions"][0]["text"]["title"], "Sample")

    def test_pending_alone_is_never_an_approval(self):
        self.receipt["decisions"] = []
        self.assertRaises(ValueError, self.bind)

    def test_stale_untrusted_or_unchecked(self):
        for k, v in (("snapshot", "d"*64), ("reviewedBy", "unknown")):
            original = self.receipt[k]
            self.receipt[k] = v
            self.assertRaises(ValueError, self.bind)
            self.receipt[k] = original
        original = self.receipt["decisions"][0]
        for k, v in (("sourceHash", "e"*64), ("candidateHash", "f"*64), ("decision", "hold"),
                     ("text", {"title": "changed"}), ("checks", []), ("reviewedFields", []),
                     ("language", "fr"), ("id", "external"), ("extra", True)):
            self.receipt["decisions"][0] = dict(original, **{k: v})
            self.assertRaises(ValueError, self.bind)

    def test_duplicates_and_consumer_veto(self):
        self.pending.append(copy.deepcopy(self.pending[0]))
        self.assertRaises(ValueError, self.bind)
        self.pending.pop()
        self.receipt["decisions"] *= 2
        self.assertRaises(ValueError, self.bind)
        self.receipt["decisions"].pop()
        self.policy["accept"] = lambda *_: False
        self.assertRaises(ValueError, self.bind)
