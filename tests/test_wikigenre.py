import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import letterboxd_wikigenre as wg


class English(unittest.TestCase):
    def test_capitals(self):
        self.assertEqual(wg.english("psychological thriller"), "Psychological thriller")
        self.assertEqual(wg.english("pre-code drama"), "Pre-Code drama")
        self.assertEqual(wg.english("neo-western crime drama"), "Neo-Western crime drama")
        self.assertEqual(wg.english("3d slasher"), "3D slasher")

    def test_noun_restored(self):
        self.assertEqual(wg.english("road"), "Road film")
        self.assertEqual(wg.english("experimental"), "Experimental film")
        self.assertEqual(wg.english("drama"), "Drama")

    def test_scrap_endings_are_dropped(self):
        for bad in ("language", "experimental canadian", "historical black comedy drama italian",
                    "theatrical cartoon short in the mickey mouse", "ii action and aviation", "fifty-minute"):
            self.assertIsNone(wg.english(bad), bad)

    def test_sentence_scraps_are_dropped(self):
        for bad in ("melodrama and", "bros. musical", "11-minute", "and hardy comedy short. the",
                    "extant 1922 american silent drama", "sound (all-talking) drama",
                    "romantic drama remake of the same-titled 1936 swedish", "romantic drama, a"):
            self.assertIsNone(wg.english(bad), bad)


if __name__ == "__main__":
    unittest.main()
