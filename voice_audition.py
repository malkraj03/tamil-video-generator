"""Audition expressive Tamil-English narration without publishing.

Run: python voice_audition.py
Produces audio auditions only. Never publishes or advances series state.
"""

import argparse

from caption_engine import write_srt
from config import AUDIO_DIR
from tts_engine import TTSEngine

AUDITION = [
    ("ஒரு second யோசிச்சு பாருங்க. நம்ம தினமும் பாக்குற நிலாவோட ஒரே பக்கம் தான் ஏன் தெரியுது?",
     "Think for a second. Why do we always see the same side of the Moon?"),
    ("நிலா சுத்தவே சுத்தாதுன்னு நினைக்கிறீங்களா? Actually, அது தான் இந்த கதையோட twist.",
     "Do you think the Moon never rotates? Actually, that is the twist."),
    ("நிலா தன்னைத்தானே ஒரு முறை சுத்துற நேரமும், பூமியை ஒரு முறை சுத்தி வர்ற நேரமும் கிட்டத்தட்ட ஒண்ணு.",
     "The Moon takes roughly the same time to rotate once as it takes to orbit Earth."),
    ("அதனால தான் நமக்கு அதோட ஒரே பக்கம் தெரியுது. Simple idea, ஆனா pretty amazing இல்ல?",
     "That is why we see the same side. A simple idea, but pretty amazing, right?"),
]

STORY = [
    ("அம்மா அந்த பழைய டப்பாவை இறுக்கமா பிடிச்சிருந்தாங்க. அருண் மெதுவா கேட்டான், அம்மா, இது என்ன?",
     "His mother held the old tin tightly. Arun quietly asked, Mum, what is that?"),
    ("உன் college fees பா. அருண் சிரிச்சான். Really? இவ்வளவு பணம் எப்படி?",
     "Your college fees, son. Arun smiled. Really? How did you find so much money?"),
    ("அம்மா பதில் சொல்லல. அப்போதான் அவன் கவனிச்சான். அவங்க கையில் வழக்கமா இருக்கிற வளையலை காணோம்.",
     "She did not answer. Then he noticed her usual bangles were missing."),
    ("அவன் சிரிப்பு அப்படியே நின்னுச்சு. Amma, you sold them? அவங்க மெதுவா சொன்னாங்க, இல்ல பா. அடகு தான்.",
     "His smile faded. Mum, you sold them? She quietly said, No, son. Only pawned them."),
    ("அதே நேரம் டப்பாவுக்குள்ள ஒரு கடிதம் இருந்துச்சு. அதுல இருந்த கையெழுத்து, அவன் அப்பாவோடது.",
     "Then he found a letter inside the tin. The handwriting was his father's."),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=["gemini", "edge"], default="gemini")
    args = parser.parse_args()
    candidates = (
        [("sulafat_facts", "Sulafat", "facts", AUDITION),
         ("charon_facts", "Charon", "facts", AUDITION),
         ("sulafat_story", "Sulafat", "story", STORY)]
        if args.provider == "gemini" else
        [("valluvar", "ta-IN-ValluvarNeural", "facts", AUDITION),
         ("pallavi", "ta-IN-PallaviNeural", "facts", AUDITION)]
    )
    for name, voice, purpose, script in candidates:
        run_id = f"natural_audition_{name}"
        engine = TTSEngine(provider=args.provider, voice=voice,
                           expressive_voice=voice, purpose=purpose)
        audios = engine.generate_scene_audio([{
            "section": "Introduction", "sentences": [" ".join(spoken for spoken, _ in script)],
        }], run_id)
        audios[0].subtitle = " ".join(english for _, english in script)
        output = engine.combine_audio(audios, run_id)
        write_srt(audios, AUDIO_DIR / f"{run_id}.en.srt")
        print(f"{voice}: {sum(a.clip_duration_s for a in audios):.1f}s — {output}")
        engine.cleanup(run_id)


if __name__ == "__main__":
    main()
