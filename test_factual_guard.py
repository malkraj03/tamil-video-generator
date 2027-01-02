import json
import unittest

from editorial_review import claim_issues, verify_facts
from factual_guard import conflict
from resilience import RejectedOutput
from semantic_trial import CASES, evaluate


class FactChecks(unittest.TestCase):
    def test_relation_screen_on_semantic_controls(self):
        for label, (note, good, bad) in CASES.items():
            with self.subTest(label=label):
                self.assertIsNone(conflict(good, [note]))
                self.assertTrue(conflict(bad, [note]))

    def test_loan_return_and_participants_must_match(self):
        note = "Meena borrowed a book from Ravi and returned it."
        text = "மீனா ரவியிடம் புத்தகத்தை இரவல் வாங்கித் திருப்பிக் கொடுத்தார்."
        self.assertIsNone(conflict(text, [note]))
        self.assertTrue(conflict(text, ["Meena borrowed a book from Ravi."]))
        self.assertTrue(conflict(text, ["Ravi borrowed a book from Meena and returned it."]))
        self.assertTrue(conflict("மீனா ரவியிடம் புத்தகத்தை விலைக்கு வாங்கினார்.", [note]))

    def test_visual_question_is_not_a_transfer_of_ownership(self):
        self.assertFalse(conflict("இந்தக் காட்சியில் உங்களுக்கு முதலில் என்ன தெரிகிறது?", ["A dam spans the river."]))
        self.assertTrue(conflict("உங்களுக்கு 12 புத்தகங்கள் கொடுத்தார்கள்.", ["Ravi received 12 books."]))

    def test_entailment_requires_both_sides_and_never_grants_release(self):
        good = {case[1] for case in CASES.values()}
        result = evaluate(lambda note, text: .99 if text in good else .01)
        self.assertTrue(result["diagnostic_pass"])
        self.assertFalse(result["release_eligible"])
        self.assertEqual(set(evaluate(lambda *_: 1)["misses"]), set(CASES))
        self.assertEqual(set(evaluate(lambda *_: 0)["false_alarms"]), set(CASES))
        with self.assertRaises(ValueError):
            evaluate(lambda *_: float("nan"))

    def test_bilingual_contrast_pairs(self):
        cases = [
            ("In 1990 there were 12 wells. In 2020 there were 7 houses.",
             "1990ல் பன்னிரண்டு கிணறுகள்.", "1990ல் 12 வீடுகள்."),
            ("Chennai received 14 books. Madurai received 9 books.",
             "சென்னையில் 14 புத்தகங்கள் வந்தன.", "மதுரையில் 14 புத்தகங்கள் வந்தன."),
            ("The library received 80 books in May and 50 in June.",
             "ஜூன் மாதம் 50 புத்தகங்கள் வந்தன.", "ஜூலை மாதம் 50 புத்தகங்கள் வந்தன."),
            ("The library received 80 books in May. It sold 50 books in June.",
             "மே மாதம் 80 புத்தகங்கள் வந்தன.", "மே மாதம் 80 புத்தகங்களை விற்றது."),
            ("In May 30 science books arrived. In June 15 history books arrived.",
             "ஜூன் மாதம் 15 வரலாற்றுப் புத்தகங்கள்.", "ஜூன் மாதம் 15 அறிவியல் புத்தகங்கள்."),
            ("Meena gave 5 books to Ravi.",
             "மீனா ரவிக்கு 5 புத்தகங்களை கொடுத்தார்.", "ரவி மீனாவுக்கு 5 புத்தகங்களை கொடுத்தார்."),
            ("Ravi's house. Meena's land.", "ரவியின் வீடு.", "மீனாவின் வீடு."),
            ("Ravi owns the house.", "வீடு ரவிக்குச் சொந்தம்.", "வீடு மீனாவுக்குச் சொந்தம்."),
            ("Priya lent her camera to Sanjay.", "Priya lent a camera to Sanjay.",
             "Sanjay lent a camera to Priya."),
            ("கலாவின் வீடு. சுதாவின் நிலம்.", "கலாவின் வீடு.", "சுதாவின் வீடு."),
            ("In 2019 the length was 2.5 km.", "2019ல் ௨.௫ கிலோமீட்டர்.", "2019ல் 2.5 மீட்டர்."),
            ("The bridge is 3.5 km long.", "பாலம் 3.5 கி.மீ.", "பாலம் 3.5 கிலோகிராம்."),
            ("The school opened in 2001.", "2001ல் பள்ளி திறக்கப்பட்டது.", "2001ல் பள்ளி திறக்கப்படவில்லை."),
            ("The school may have opened in 2001.", "2001ல் பள்ளி திறக்கப்பட்டிருக்கலாம்.",
             "2001ல் பள்ளி திறக்கப்பட்டது."),
            ("The water level fell due to drought.", "வறட்சியால் நீர்மட்டம் குறைந்தது.",
             "மழையால் நீர்மட்டம் குறைந்தது."),
            ("Earth casts its shadow on the Moon.", "பூமியின் நிழல் நிலவில் விழுகிறது.",
             "நிலவின் நிழல் பூமியில் விழுகிறது."),
            ("மதுரையில் 12 பள்ளிகள் திறக்கப்பட்டன.", "12 schools opened in Madurai.",
             "12 schools closed in Madurai."),
        ]
        for evidence, valid, invalid in cases:
            with self.subTest(evidence=evidence):
                self.assertIsNone(conflict(valid, [evidence]))
                self.assertTrue(conflict(invalid, [evidence]))

    def test_do_not_pool_attributes_across_cited_notes_or_overlay(self):
        notes = ["In 2001 Chennai opened 8 schools.", "In 2011 Madurai opened 14 schools."]
        scene = dict(narration="2001ல் சென்னையில் 8 பள்ளிகள் திறக்கப்பட்டன.", evidence_ids=[0, 1],
                     overlay_text="2011ல் சென்னையில் 14 பள்ளிகள்")
        raw = json.dumps(dict(checks=[dict(scene=0, status="supported", sources=[0, 1], issues=[])]))
        self.assertTrue(claim_issues(raw, [scene], notes))
        evidence = [dict(note=text, sources=["https://a.org"]) for text in notes]
        with self.assertRaises(RejectedOutput):
            verify_facts([scene], evidence, [[0, 1]])
        scene["overlay_text"] = "2011ல் மதுரையில் 14 பள்ளிகள்"
        with self.assertRaisesRegex(RejectedOutput, "distinct source"):
            verify_facts([scene], evidence, [[0, 1]])
        evidence.append(dict(note="Chennai opened 8 schools in 2001. Madurai opened 14 schools in 2011.",
                             sources=["https://b.org"]))
        verify_facts([scene], evidence, [[0, 1, 2]])
        for invalid in (None, [], [[0]], [[True, 1]], [[0, 0]], [[0, 2]]):
            with self.assertRaises(RejectedOutput):
                verify_facts([scene], evidence, invalid)

    def test_mirrors_and_multiple_links_are_not_corroboration(self):
        scene = dict(narration="2001ல் 8 பள்ளிகள் திறக்கப்பட்டன.")
        first = dict(note="In 2001, 8 schools opened.", sources=["https://en.wikipedia.org/a"])
        second = dict(note="8 schools opened in 2001.", sources=["https://ta.wikipedia.org/b"])
        for records in ([first, second], [first, dict(first, sources=["https://school.org"])],
                        [dict(first, sources=["https://school.org", "https://news.org"])],
                        [first, dict(second, note="In 2001 8 houses opened.", sources=["https://b.org"])]):
            with self.assertRaises(RejectedOutput):
                verify_facts([scene], records, [list(range(len(records)))])

    def test_contradictory_evidence_and_ambiguous_quantities_are_held(self):
        self.assertTrue(conflict("2020ல் 8 பள்ளிகள்.", ["In 2020 there were 8 schools.",
                                                        "In 2020 there were 10 schools."]))
        self.assertTrue(conflict("12 பள்ளிகள் 4 வீடுகள்.", ["12 schools 4 houses."]))
        self.assertIsNone(conflict("1990ல் 12 கிணறுகள். 2020ல் 7 கிணறுகள்.",
                                   ["In 1990 there were 12 wells.", "In 2020 there were 7 wells."]))

    def test_no_claim_does_not_hide_transactions_or_causes(self):
        raw = json.dumps(dict(checks=[dict(scene=0, status="no_claim", sources=[], issues=[])]))
        for line in ("மீனா புத்தகங்களை விற்றார்.", "வறட்சியால் குறைந்தது.", "ரவி வாங்கினார்.", "Unknown assertion."):
            self.assertTrue(claim_issues(raw, [dict(narration=line)], []))
        self.assertFalse(claim_issues(raw, [dict(narration="அடுத்து என்ன நடந்தது?")], []))
