import unittest
from collections import Counter
from eval.phase6_intent import load, payload
from eval.phase6_corpus import FRAMES
from src.assistant_nlu import extract


class FrozenCoverage(unittest.TestCase):
    def test_source_and_holdout_integrity(self):
        rows = load()
        self.assertEqual(len(rows), 1200)
        self.assertEqual(len(set(r["group"] for r in rows)), 120)
        self.assertEqual(set(Counter(r["target"]["intent"] for r in rows).values()), {200})
        for r in rows:
            if r["target"]["place_id"]:
                templates = FRAMES[r["target"]["intent"]].splitlines()
                self.assertIn("{place}", templates[int(r["group"].split("-")[1]) - 1])
        with self.assertRaises(ValueError):
            load(payload() + b" ")

    def test_semantics_beyond_generated_frames(self):
        self.assertEqual(extract("SOC: 62,5, xe còn đi được không?")["soc"], 62.5)
        self.assertEqual(extract("Xe mình 30% pin, sạc nhanh có lâu không?")["intent"], "charge")
        self.assertEqual(extract("Pin chiếc VF 3 cứ tụt nhanh trên đường!")["incident"], "drain")
        self.assertEqual(extract("Chờ trụ gần đây có nhà hàng nào?")["intent"], "amenity")
        self.assertEqual(extract("Nhiệt độ và gió giật trên tuyến tính thế nào?")["intent"], "weather")
