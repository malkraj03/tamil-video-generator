import json
import unittest
from unittest.mock import Mock, patch

import editorial_qualification as eq


class EditorialQualificationTests(unittest.TestCase):
    def setUp(self):
        self.reader = Mock(model="test", digest="fixture", timings={})
        self.perfect = {case: dict.fromkeys(eq.VARIANTS, [10, 3]) for case in eq.PAIRS}

    def test_prompt_changes_only_one_variable_and_never_reveals_label(self):
        prompt, schema, reverse = eq.trial(0, "story", "base")
        self.assertEqual((prompt, schema, reverse), eq.trial(0, "story", "repeat"))
        data = json.loads(prompt.split("DATA:\n")[1])
        self.assertEqual(set(data), {"A", "B"})
        swapped, same, flipped = eq.trial(0, "story", "swap")
        self.assertEqual(json.loads(swapped.split("DATA:\n")[1]), {"A": data["B"], "B": data["A"]})
        self.assertEqual(same, schema)
        self.assertNotEqual(flipped, reverse)
        formatted, _, _ = eq.trial(0, "story", "format")
        self.assertNotEqual(prompt, formatted)
        self.assertEqual(json.loads(formatted.split("DATA:\n")[1]), data)
        ordered, other, _ = eq.trial(0, "story", "score_order")
        self.assertEqual(list(other["properties"]), ["B", "A"])
        self.assertEqual(ordered.split("DATA:\n")[1], prompt.split("DATA:\n")[1])

    def test_malformed_and_duplicate_scores_cannot_pass(self):
        for raw in ('{"A":true,"B":1}', '{"A":10,"B":0,"A":9}', '{"A":11,"B":0}',
                    '{"B":0}', '{"A":9,"B":0,"C":3}', '[]', '{"A":9.0,"B":1}'):
            with self.assertRaises(ValueError):
                eq.grade(raw, False)
        self.assertEqual(eq.grade('{"B":9,"A":3}', True), [9, 3])

    def test_position_bias_and_failures_cannot_be_averaged_away(self):
        self.reader.generate.return_value = '{"A":10,"B":1}'
        errors = eq.diagnostics(eq.contrast(self.reader))
        self.assertEqual(set(errors["swap"]), set(eq.PAIRS))
        self.assertTrue(errors["ranking"])
        self.assertTrue(errors["threshold"])
        self.assertFalse(any(eq.diagnostics(self.perfect).values()))
        self.perfect["story"].update(repeat=[9, 3], format=[8, 3], score_order=[9, 9])
        del self.perfect["spoken"]["base"]
        errors = eq.diagnostics(self.perfect)
        for key in ("repeat", "format", "score_order"):
            self.assertEqual(errors[key], ["story"])
        self.assertIn("spoken:base", errors["invalid"])

    def test_failed_early_response_does_not_skip_later_controls(self):
        calls = len(eq.PAIRS) * (len(eq.VARIANTS)-1)
        self.reader.generate.side_effect = ([eq.IncompleteGeneration("held")] + ['{"A":8,"B":2}'] * (calls-1)
                                            + ['{"score":8}'] * (2*len(eq.PAIRS)))
        result = eq.contrast(self.reader)
        self.assertEqual(eq.diagnostics(result)["invalid"], ["story:base"])
        self.assertEqual(self.reader.generate.call_count, calls + 2*len(eq.PAIRS))

    def test_standalone_scoring_hides_counterpart_and_detects_reversals(self):
        criterion, preferred, flawed = eq.PAIRS["ownership"]
        self.reader.generate.return_value = '{"score":9}'
        self.assertEqual(eq.solo(self.reader, preferred, criterion), 9)
        prompt = self.reader.generate.call_args.args[0]
        self.assertIn(preferred, prompt)
        self.assertNotIn(flawed, prompt)
        self.perfect["ownership"]["solo"] = [8, 9]
        self.assertEqual(eq.diagnostics(self.perfect)["solo"], ["ownership"])
        for raw in ('{"score":9,"score":1}', '{"score":true}', '{"score":11}', '{"A":9,"B":6}'):
            self.reader.generate.return_value = raw
            with self.assertRaises(ValueError):
                eq.solo(self.reader, preferred, criterion)

    def test_evidence_failure_overrides_perfect_scores_and_no_text_leaks(self):
        def controls(reader, folder):
            folder.mkdir()
            (folder / "report.json").write_text(json.dumps(dict(
                missed=[2], false_alarms=[], prompt_sha256="test", checks=["private text"])))
            raise SystemExit("held")

        with patch.object(eq, "contrast", return_value=self.perfect), patch.object(eq, "evidence_trial", controls):
            report = eq.qualify(self.reader)
        self.assertFalse(report["diagnostic_pass"])
        self.assertFalse(report["release_eligible"])
        self.assertEqual(report["evidence"]["missed"], [2])
        self.assertFalse(report["specialties"]["factual"])
        self.assertTrue(report["specialties"]["storytelling"])
        self.assertNotIn("private text", json.dumps(report))

    def test_even_perfect_results_do_not_grant_release(self):
        def controls(reader, folder):
            folder.mkdir()
            (folder / "report.json").write_text('{"missed":[],"false_alarms":[],"prompt_sha256":"test"}')

        with patch.object(eq, "contrast", return_value=self.perfect), patch.object(eq, "evidence_trial", controls):
            report = eq.qualify(self.reader)
        self.assertTrue(report["diagnostic_pass"])
        self.assertEqual(set(eq.PAIRS), set().union(*eq.SPECIALTIES.values()))
        self.assertTrue(all(report["specialties"].values()))
        self.assertFalse(report["release_eligible"])
