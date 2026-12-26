import unittest
from unittest.mock import Mock

from src.manuals.corpus import load_chunks
from src.manuals.search import Index, fuse
from src.manuals.vectors import fingerprint


class ManualSearchTest(unittest.TestCase):
    chunks = load_chunks()

    def test_fusion_rewards_agreement(self):
        self.assertEqual(fuse([0, 1, 2], [3, 1, 2])[0], 1)
        self.assertEqual(fuse([4, 2, 9]), [4, 2, 9])

    def test_index_identity_includes_order(self):
        self.assertNotEqual(fingerprint(self.chunks), fingerprint(self.chunks[::-1]))

    def test_sparse_and_scope(self):
        index = Index(self.chunks)
        hit = index.search("cong suat toi da sac nhanh dc", "vf8plus")
        self.assertEqual(hit.mode, "bm25")
        self.assertEqual(hit.ranked[0].id, "vf8-plus-peak")
        self.assertTrue(all("*" in c.cars or "vf8plus" in c.cars for c in hit.ranked))
        self.assertEqual(index.search("bảo quản pin thuê", None).ranked[0].id, "faq-storage")

    def test_dense_outage_is_explicit(self):
        vectors = Mock()
        vectors.search.side_effect = RuntimeError("cannot encode")
        hit = Index(self.chunks, vectors).search("bộ sạc báo lỗi đèn nháy đỏ", None)
        self.assertEqual(hit.mode, "bm25")
        self.assertEqual(hit.ranked[0].id, "batt-red")
