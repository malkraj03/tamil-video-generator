import json
import unittest
from unittest.mock import Mock, patch

from creative_rehearsal import CRITERIA, evaluate, screen


class CreativeChecks(unittest.TestCase):
    def test_swapped_quantities_are_not_valid_even_with_all_digits(self):
        good = "1990ல் இந்த ஊரில் 12 கிணறுகள் இருந்தன. 2020ல் 7 கிணறுகள் மட்டுமே இருந்தன. ஏன் என்று தெரியவில்லை."
        self.assertEqual(screen("wells", good), [])
        swapped = good.replace("12 கிணறுகள்", "7 கிணறுகள்").replace("2020ல் 7", "2020ல் 12")
        self.assertIn("ambiguous or swapped year and quantity", screen("wells", swapped))

    def test_editor_cannot_override_failed_screen_or_hide_a_veto(self):
        card = dict(scores=dict.fromkeys(CRITERIA, 10), fixes=[], warnings=[], unsupported_claims=[])
        editor = Mock()
        editor.generate.side_effect = [json.dumps(dict(card, fixes=["unearned ending"])),
                                       json.dumps(card), json.dumps(card)]
        with patch("builtins.print"):
            held = evaluate({"key": "பித்தளை சாவி எங்கே? காணவில்லை என்று அவன் சொன்னான். கதவை அவளே திறந்தாள்.",
                             "wells": "fabricated", "eclipse": "missing negation"}, editor)
        self.assertIn("fixes", held["key"])
        self.assertIn("missing Tamil", held["wells"])
        self.assertIn("missing Tamil", held["eclipse"])
