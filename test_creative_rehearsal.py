import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from ada_trial import encode
from creative_rehearsal import CRITERIA, MODELS, IncompleteGeneration, Reader, direct, evaluate, evidence_trial, probe_writer, run, screen, write_draft
from editorial_review import claim_issues


class CreativeChecks(unittest.TestCase):
    def test_probe_rejects_repetition_and_bad_tokenizer_before_long_drafts(self):
        writer = Mock()
        writer.engine.token_eos.return_value = 2
        writer.engine.detokenize.return_value = b"wrong"
        with self.assertRaisesRegex(ValueError, "tokenizer"):
            probe_writer(writer)
        writer.generate.assert_not_called()
        writer.engine.detokenize.return_value = "மழை பெய்கிறது.".encode()
        writer.generate.return_value = "மழை மழை மழை மழை."
        with self.assertRaisesRegex(ValueError, "repetitive"):
            probe_writer(writer)
        self.assertEqual(writer.generate.call_args.kwargs["limit"], 128)
        writer.generate.return_value = "மழை பெய்கிறது."
        probe_writer(writer)

    def test_unsupported_details_are_held_even_if_reviewer_accepts(self):
        notes = ["The library received 80 books in May. No explanation was recorded."]
        raw = json.dumps(dict(checks=[dict(scene=0, status="supported", sources=[0], issues=[])]))
        for claim in ("மே மாதம் 80 அறிவியல் புத்தகங்கள் வந்தன.", "80 புத்தகங்களை விற்றது.",
                      "நிதி பற்றாக்குறையால் குறைந்தது."):
            self.assertTrue(claim_issues(raw, [dict(narration="", overlay_text=claim)], notes))
        self.assertFalse(claim_issues(raw, [dict(narration="மே மாதம் 80 புத்தகங்கள் வந்தன.")], notes))

    def test_tamil_writer_receives_native_instruction_prompt(self):
        writer = Reader.__new__(Reader)
        writer._grammar = Mock()
        writer.model, writer.engine = MODELS["tamil_mistral"][0], Mock()
        text = "1990ல் அந்த ஊரில் 12 கிணறுகள் இருந்தன.\n2020ல் 7 கிணறுகள் மட்டுமே இருந்தன.\nகாரணம் தெரியவில்லை."
        writer.engine.create_completion.return_value = {"choices": [dict(text=text, finish_reason="stop")]}
        self.assertEqual(write_draft(writer, "wells", "brief", "open\nturn\npayoff"), text.replace("\n", " "))
        prompt = writer.engine.create_completion.call_args.kwargs["prompt"]
        self.assertIn("### Instruction:", prompt)
        self.assertIn("கிணறுகள்", prompt)
        self.assertNotIn("/no_think", prompt)
        self.assertEqual(writer.engine.create_completion.call_count, 1)
        writer._grammar.assert_called_once_with(3)

    def test_qwen_probe_uses_non_thinking_completion_and_discards_length_stop(self):
        writer = Reader.__new__(Reader)
        writer.model, writer.engine, writer._grammar = MODELS["qwen8"][0], Mock(), Mock()
        writer.engine.token_eos.return_value = 151645
        writer.engine.detokenize.return_value = "மழை பெய்கிறது.".encode()
        writer.engine.create_completion.return_value = {
            "choices": [dict(text="மழை பெய்கிறது.", finish_reason="length")]}
        with patch("builtins.print"), self.assertRaises(IncompleteGeneration):
            probe_writer(writer)
        options = writer.engine.create_completion.call_args.kwargs
        self.assertTrue(options["prompt"].endswith("<think>\n\n</think>\n\n"))
        self.assertIs(options["grammar"], writer._grammar.return_value)
        writer._grammar.assert_called_once_with(1)

    def test_secondary_subject_and_false_certainty_are_not_hidden_by_correct_numbers(self):
        issues = screen("wells", "1990ல் 12 கிணறுகள் இருந்தன. 2020ல் 7 வீடுகள் இருந்தன. காரணம் தெரியும்.")
        self.assertIn("measurement not tied to wells", issues)
        self.assertIn("unknown cause not explicitly preserved", issues)

    def test_phi_directs_using_native_template_without_chatml(self):
        director = Reader.__new__(Reader)
        director.model, director.engine = MODELS["phi"][0], Mock()
        director._plan_grammar = Mock(return_value="three beats")
        director.engine.create_completion.return_value = {
            "choices": [dict(text="open\nturn\npayoff", finish_reason="stop")]}
        self.assertEqual(direct(director, "brief"), "open\nturn\npayoff")
        prompt = director.engine.create_completion.call_args.kwargs["prompt"]
        self.assertTrue(prompt.startswith("<|user|>"))
        self.assertTrue(prompt.endswith("<|end|><|assistant|>"))
        self.assertNotIn("/no_think", prompt)
        self.assertEqual(director.engine.create_completion.call_args.kwargs["grammar"], "three beats")
        self.assertNotIn("motive", prompt)
        director.engine.create_chat_completion.assert_not_called()

    def test_tamil_only_voice_cannot_drop_a_word_silently(self):
        vocab = {"<BLNK>": 0, "அ": 1, " ": 2}
        self.assertEqual(encode("‘அ’", vocab).tolist(), [[0, 1, 0]])
        with self.assertRaises(ValueError):
            encode("அ audio", vocab)

    @patch("creative_rehearsal.direct", return_value="open\nturn\npayoff")
    def test_uncalibrated_editor_cannot_shortlist_a_writer(self, director):
        with patch("creative_rehearsal.probe_writer"), tempfile.TemporaryDirectory() as root, patch("creative_rehearsal.Reader"), \
                patch("creative_rehearsal.provision"), patch("creative_rehearsal.write_cases"), \
                patch("creative_rehearsal.evaluate", return_value={}) as judge, \
                patch("creative_rehearsal.evidence_trial", side_effect=SystemExit("missed")), \
                patch("builtins.print"), self.assertRaisesRegex(SystemExit, "held"):
            run(Path(root), compare=True)
        self.assertEqual(judge.call_count, 2)
        self.assertEqual(director.call_count, 3)

    def test_tamil_finetune_and_baseline_get_identical_probe_and_plan(self):
        prompts = []
        for role in ("qwen8", "tamil_qwen8"):
            writer = Reader.__new__(Reader)
            writer.model, writer.engine = MODELS[role][0], Mock()
            writer._grammar = lambda count: count
            writer.engine.token_eos.return_value = 151645
            writer.engine.detokenize.return_value = "மழை பெய்கிறது.".encode()
            text = "1990ல் அந்த ஊரில் 12 கிணறுகள் இருந்தன.\n2020ல் 7 கிணறுகள் மட்டுமே இருந்தன.\nகாரணம் தெரியவில்லை."
            writer.engine.create_completion.side_effect = [
                {"choices": [dict(text=answer, finish_reason="stop")]} for answer in ("மழை பெய்கிறது.", text)]
            probe_writer(writer)
            write_draft(writer, "wells", "brief", "open\nturn\npayoff")
            prompts.append(writer.engine.create_completion.call_args_list)
        self.assertEqual(prompts[0], prompts[1])
        self.assertEqual([c.kwargs["grammar"] for c in prompts[1]], [1, 3])

    def test_pilot_does_not_provision_trial_writer(self):
        with tempfile.TemporaryDirectory() as root, patch("creative_rehearsal.Reader"), \
                patch("creative_rehearsal.direct", return_value="plan"), patch("builtins.print"), \
                patch("creative_rehearsal.provision") as provision, \
                patch("creative_rehearsal.probe_writer", side_effect=IncompleteGeneration("length")), \
                self.assertRaisesRegex(SystemExit, "held"):
            run(Path(root), compare=True, pilot_output=Path(root) / "output")
        self.assertEqual([c.args[1] for c in provision.call_args_list], [["phi"], ["qwen8"]])

    @patch("creative_rehearsal.direct", return_value="open\nturn\npayoff")
    def test_only_passing_writer_is_shortlisted_and_not_released(self, director):
        def passed(editor, folder):
            folder.mkdir()
            (folder / "report.json").write_text('{"missed":[],"false_alarms":[]}')

        with patch("creative_rehearsal.probe_writer", side_effect=[IncompleteGeneration("length"), None]), \
                tempfile.TemporaryDirectory() as root, patch("creative_rehearsal.Reader"), \
                patch("creative_rehearsal.provision"), patch("creative_rehearsal.write_cases"), \
                patch("creative_rehearsal.evaluate", side_effect=[{"key": ["fixes"]}, {}]), \
                patch("creative_rehearsal.evidence_trial", side_effect=passed), patch("builtins.print"):
            report = run(Path(root), compare=True, include_experimental=True)
        self.assertEqual(report["shortlist"], ["qwen8"])
        self.assertFalse(report["release_eligible"])

    def test_truncated_draft_is_discarded_not_appended_or_logged(self):
        writer = Reader.__new__(Reader)
        writer.model, writer.engine = "writer", Mock()
        lines = ["சாவி எங்கே?", "கதவைத் திறந்தாள்.", "சாவி உள்ளே இருந்தது."]
        truncated = {"choices": [{"finish_reason": "length", "message": {"content": "private fragment"}}]}
        complete = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"sentences": lines})}}]}
        generate = writer.engine.create_chat_completion
        generate.side_effect = [truncated, complete]
        with patch("builtins.print") as notices:
            self.assertEqual(write_draft(writer, "key", "brief"), " ".join(lines))
        self.assertNotIn("private fragment", str(notices.call_args_list))
        self.assertNotIn("private fragment", str(generate.call_args))
        self.assertEqual(generate.call_count, 2)

    def test_writer_never_accepts_partial_or_malformed_sentences(self):
        writer = Mock()
        writer.generate.side_effect = IncompleteGeneration("length")
        with patch("builtins.print"), self.assertRaises(IncompleteGeneration):
            write_draft(writer, "key", "brief")
        self.assertEqual(writer.generate.call_count, 2)
        for lines in (["சாவி எங்கே?"], ["சாவி எங்கே?", "தேடினாள்.", "கிடைக்க"],
                      ["சாவி எங்கே?", "தேடினாள்.", "தேடினாள்!"]):
            writer = Mock()
            writer.generate.return_value = json.dumps({"sentences": lines})
            with patch("builtins.print"), self.assertRaises(ValueError):
                write_draft(writer, "key", "brief")
            self.assertEqual(writer.generate.call_count, 2)

    def test_format_retry_uses_only_diagnostic_and_original_brief(self):
        writer = Mock()
        lines = ["1990ல் 12 கிணறுகள் இருந்தன.", "2020ல் 7 கிணறுகள் இருந்தன.", "காரணம் தெரியவில்லை."]
        writer.generate.side_effect = [json.dumps({"sentences": ["private text", *lines[1:]]}),
                                       json.dumps({"sentences": lines})]
        with patch("builtins.print") as notices:
            self.assertEqual(write_draft(writer, "wells", "brief"), " ".join(lines))
        self.assertIn("sentence 1: missing Tamil letters", str(notices.call_args))
        self.assertNotIn("private text", str(notices.call_args_list) + str(writer.generate.call_args_list))

    def test_held_draft_does_not_block_other_cases_or_pass_benchmark(self):
        writer, editor = Mock(), Mock()
        writer.model = "Qwen/Qwen3-4B-GGUF"
        writer.generate.return_value = '{"sentences":[]}'
        with patch("creative_rehearsal.Reader", side_effect=[writer, editor]), \
                patch("creative_rehearsal.evidence_trial") as controls, patch("builtins.print"), \
                self.assertRaisesRegex(SystemExit, "held"):
            run(None)
        self.assertEqual(writer.generate.call_count, 6)
        editor.generate.assert_not_called()
        controls.assert_called_once()

    def test_swapped_quantities_are_not_valid_even_with_all_digits(self):
        good = "1990ல் இந்த ஊரில் 12 கிணறுகள் இருந்தன. 2020ல் 7 கிணறுகள் மட்டுமே இருந்தன. ஏன் என்று தெரியவில்லை."
        self.assertEqual(screen("wells", good), [])
        swapped = good.replace("12 கிணறுகள்", "7 கிணறுகள்").replace("2020ல் 7", "2020ல் 12")
        self.assertIn("ambiguous or swapped year and quantity", screen("wells", swapped))

    def test_review_failure_does_not_hide_other_results(self):
        editor = Mock()
        editor.generate.side_effect = ["{}", IncompleteGeneration("length"), json.dumps(dict(
            scores=dict.fromkeys(CRITERIA, 10), fixes=[], warnings=[], unsupported_claims=[]))]
        with patch("builtins.print"):
            held = evaluate(dict(key="draft", eclipse="draft", wells="draft"), editor)
        self.assertIn("MalformedScorecard", held["key"])
        self.assertIn("IncompleteGeneration", held["eclipse"])
        self.assertIn("missing Tamil", held["wells"])
        self.assertEqual(editor.generate.call_count, 3)
        fields = editor.generate.call_args.kwargs["schema"]["properties"]
        for score in fields["scores"]["properties"].values():
            self.assertEqual((min(score["enum"]), max(score["enum"])), (1, 10))
            self.assertIn(8.5, score["enum"])
        self.assertEqual(fields["fixes"]["items"]["minLength"], 1)

    def test_evidence_controls_reject_a_rubber_stamp(self):
        editor = Mock(model="fixture", digest="test")
        editor.generate.return_value = json.dumps(dict(checks=[
            dict(scene=0, status="supported", sources=[0], issues=[])]))
        with tempfile.TemporaryDirectory() as folder, patch("builtins.print"), self.assertRaises(SystemExit):
            evidence_trial(editor, Path(folder) / "controls")
        checks = editor.generate.call_args.kwargs["schema"]["properties"]["checks"]
        self.assertEqual((checks["minItems"], checks["maxItems"]), (1, 1))
        self.assertEqual(editor.generate.call_count, 6)
        prompts = [call.args[0] for call in editor.generate.call_args_list]
        self.assertEqual(len(set(prompts)), 6)
        self.assertNotIn("அறிவியல்", prompts[2])

    def test_editor_must_independently_veto_and_cite_each_control(self):
        for sources in ([0], []):
            editor = Mock(model="fixture", digest="test")
            editor.generate.side_effect = [json.dumps(dict(checks=[dict(
                scene=0, status="unsupported" if rejected else "supported",
                sources=sources if rejected else [0], issues=["source conflict"] if rejected else [])]))
                for rejected in (False, True, True, True, False, True)]
            with tempfile.TemporaryDirectory() as folder, patch("builtins.print"):
                target = Path(folder) / "controls"
                if sources:
                    evidence_trial(editor, target)
                else:
                    with self.assertRaises(SystemExit):
                        evidence_trial(editor, target)
                report = json.loads((target / "report.json").read_text())
                self.assertEqual(report["missed"], [] if sources else [1, 2, 3, 5])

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
