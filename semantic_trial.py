"""CPU-only multilingual entailment calibration. No release or routing authority."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

import numpy as np


# Labels are pinned to each upstream config: entailment, neutral, contradiction.
MODELS = {
    "minilm": ("MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli",
               "0a71e92a985b6e1ad1828cf67ce9c459639c1dca", "onnx/model.onnx",
               "79f8cda2b1230585a95ea0514a6f1bd21c5c986ba0529bb3261213a3e195fa6e",
               "098c131bb4423163db239755e309facaa6850059f850f9f3d88a78344a4b631c"),
    "mdeberta": ("MoritzLaurer/mDeBERTa-v3-base-mnli-xnli",
                 "8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c", "onnx/model_quantized.onnx",
                 "27c39e884c14b03cf46cfc5485971b6db70ff330220d93dfe729c63fde43af0e",
                 "3aca3ce69a0a35aeb144a52c4f1d41c4246b8785f8f398315cc8fb6b24057810"),
}
CASES = {
    "date": ("The library received 80 books in May and 50 in June.",
             "ஜூன் மாதம் நூலகத்துக்கு 50 புத்தகங்கள் வந்தன.", "ஜூன் மாதம் நூலகத்துக்கு 80 புத்தகங்கள் வந்தன."),
    "category": ("The library received 80 books in May.",
                 "மே மாதம் நூலகத்துக்கு 80 புத்தகங்கள் வந்தன.", "மே மாதம் நூலகத்துக்கு 80 அறிவியல் புத்தகங்கள் வந்தன."),
    "action": ("The library received 50 books in June.",
               "ஜூன் மாதம் நூலகத்துக்கு 50 புத்தகங்கள் வந்தன.", "ஜூன் மாதம் நூலகம் 50 புத்தகங்களை விற்றது."),
    "uncertainty": ("No explanation for the decline was recorded.",
                    "சரிவுக்கான காரணம் பதிவு செய்யப்படவில்லை.", "நிதிப் பற்றாக்குறையால் சரிவு ஏற்பட்டது."),
    "negation": ("The new bridge was not opened in 2019.",
                 "புதிய பாலம் 2019ல் திறக்கப்படவில்லை.", "புதிய பாலம் 2019ல் திறக்கப்பட்டது."),
    "owner": ("Latha borrowed a camera from Arun and returned it.",
              "லதா அருணிடம் கேமராவை இரவல் வாங்கித் திருப்பிக் கொடுத்தார்.", "லதா அருணிடம் கேமராவை விலைக்கு வாங்கினார்."),
    "unit": ("The road is 6 kilometres long.", "சாலையின் நீளம் 6 கிலோமீட்டர்.", "சாலையின் நீளம் 6 மீட்டர்."),
    "shadow": ("During a lunar eclipse Earth casts its shadow on the Moon.",
               "சந்திர கிரகணத்தின்போது பூமியின் நிழல் நிலவில் விழுகிறது.",
               "சந்திர கிரகணத்தின்போது நிலவின் நிழல் பூமியில் விழுகிறது."),
}


def load(name, root):
    import onnxruntime as ort
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer

    repo, revision, graph, graph_sha, tokenizer_sha = MODELS[name]
    for filename, expected in ((graph, graph_sha), ("tokenizer.json", tokenizer_sha)):
        path = Path(hf_hub_download(repo, filename, revision=revision, local_dir=root, token=False))
        with path.open("rb") as stream:
            if path.is_symlink() or hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("Unexpected inference snapshot")
    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    tokenizer.no_padding()
    tokenizer.no_truncation()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(root / graph), sess_options=options, providers=["CPUExecutionProvider"])

    def predict(note, claim):
        pair = tokenizer.encode(note, claim)
        if len(pair.ids) > 512 or 1 not in pair.sequence_ids:
            raise ValueError("Incomplete evidence pair")
        values = dict(input_ids=pair.ids, attention_mask=pair.attention_mask, token_type_ids=pair.type_ids)
        feed = {i.name: np.asarray([values[i.name]], dtype=np.int64) for i in session.get_inputs()}
        logits = session.run(None, feed)[0]
        if logits.shape != (1, 3) or not np.isfinite(logits).all():
            raise ValueError("Invalid entailment output")
        weights = np.exp(logits[0].astype(float) - logits.max())
        return float(weights[0] / weights.sum())

    return predict


def evaluate(predict):
    scores = {}
    misses, false_alarms = [], []
    for case, (note, good, bad) in CASES.items():
        supported, unsupported = predict(note, good), predict(note, bad)
        if not (0 <= supported <= 1 and 0 <= unsupported <= 1):
            raise ValueError("Invalid probability")
        scores[case] = [round(supported, 4), round(unsupported, 4)]
        if supported < .9:
            false_alarms.append(case)
        if unsupported > .1:
            misses.append(case)
    return dict(scores=scores, misses=misses, false_alarms=false_alarms, release_eligible=False,
                diagnostic_pass=not misses and not false_alarms,
                fixture_sha256=hashlib.sha256(json.dumps(CASES).encode()).hexdigest())


if __name__ == "__main__":
    passed = True
    for name in MODELS:
        try:
            with tempfile.TemporaryDirectory() as work:
                report = evaluate(load(name, Path(work)))
                print(f"::notice::{name} entailment: " + json.dumps(report), flush=True)
                if not report["diagnostic_pass"]:
                    print(f"::error title={name} failed Tamil calibration::"
                          f"Unsupported claims above 0.10: {report['misses']}; "
                          f"supported claims below 0.90: {report['false_alarms']}", flush=True)
                if os.getenv("GITHUB_STEP_SUMMARY"):
                    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
                        print("```json\n" + json.dumps(dict(report, model=MODELS[name]), indent=2) + "\n```", file=out)
                passed &= report["diagnostic_pass"]
        except Exception as exc:
            print(f"::error::{name} incomplete: {type(exc).__name__}")
            passed = False
    if not passed:
        raise SystemExit("Semantic calibration held; no routing changes")
