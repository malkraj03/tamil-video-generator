"""Original scene-timed stereo score. Keep cues on one sample clock until final encode."""
import math
import wave

import numpy as np

RATE = 48000
# Pulse, attack, decay, and a recurring phrase. None leaves a beat open for speech.
VOICES = {
    "instagram": (.73, .014, 2.1, (0, None, 2, 1, None, None, 0, None)),
    "shorts": (.38, .005, 5.2, (0, 1, None, 3, 2, None, None, None)),
    "youtube": (.97, .06, 1.25, (0, None, 1, None, 3, 2, None, None)),
}
MODES = {
    "playful": (50, (0, 4, 7, 9)),
    "cinematic": (48, (0, 7, 12, 16)),
    "heritage": (50, (0, 5, 7, 12)),
    "cosmic": (46, (0, 7, 14, 19)),
    "mystery": (45, (0, 7, 10, 13)),
    "tension": (47, (0, 3, 7, 8)),
}


def _note(buf, index, hz, attack, decay, pan, level):
    count = min(len(buf)-index, round(RATE*6/decay))
    if count <= 0:
        return
    t = np.arange(count)/RATE
    phase = 2*np.pi*hz*t
    tone = np.sin(phase) + .28*np.sin(2.003*phase)*np.exp(-4*t) + .11*np.sin(3*phase)
    envelope = np.minimum(1, t/attack)*np.exp(-decay*t)*np.minimum(1, (count/RATE-t)*60)
    buf[index:index+count] += (tone*envelope*level)[:, None]*[1-pan, 1+pan]


def _atmosphere(buf, effect, first, count, seed):
    """Render the overlapping slice of a cue, even across a score bar."""
    t = (first + np.arange(len(buf))) / RATE
    span = count / RATE
    edge = np.clip(np.minimum(t, span-t) * 5, 0, 1)
    rng = np.random.default_rng(seed)
    if effect == "heartbeat":
        for delay, gain in ((0, .18), (.19, .1)):
            age = (t-delay) % .88
            pulse = np.sin(2*np.pi*64*age) * np.exp(-age*20)
            buf += (pulse*edge*gain)[:, None]
        return
    # Interpolated, band-limited noise with independent stereo detail.
    for side in range(2):
        rate = {"surf": 1800, "rain": 6000, "wind": 540}[effect]
        knots = np.arange(math.ceil(span*rate)+2)
        noise = np.interp(t*rate, knots, rng.standard_normal(len(knots)))
        swell = .57 + .33*np.sin(t*(1.6 if effect == "surf" else .74)+side*.24)
        buf[:, side] += noise * edge * swell * (.055 if effect == "rain" else .09)


def write_score(path, duration, cues, accents=(), destination="youtube"):
    pulse, attack, decay, motif = VOICES[destination]
    frames = round(duration*RATE)
    if frames <= 0:
        raise ValueError("Empty mix")
    with wave.open(str(path), "wb") as out:
        out.setparams((2, 2, RATE, 0, "NONE", ""))
        cursor, elapsed = 0, 0.
        bar = 0
        for seconds, mood in cues:
            if not math.isfinite(seconds) or seconds <= 0:
                raise ValueError("Invalid music cue length")
            elapsed += seconds
            end = min(frames, round(elapsed*RATE))
            if end <= cursor:
                continue
            root, scale = MODES.get(mood, MODES["cinematic"])
            # Stream in phrase-sized blocks, even if a documentary has one continuous cue.
            while cursor < end:
                n = min(end-cursor, round(len(motif)*pulse*RATE))
                audio = np.zeros((n, 2), dtype=np.float32)
                if mood != "silence":
                    bass = 440*2**((root+(0, -5, -3, -5)[bar%4]-69)/12)
                    if bar%8 != 7:
                        _note(audio, 0, bass/2, .11, .78, 0, .105)
                    for beat, degree in enumerate(motif):
                        if degree is None or (bar%4 == 3 and beat > 1):
                            continue
                        at = round((beat*pulse+.04)*RATE)
                        step = scale[degree if bar%2==0 else (degree+1)%4]
                        _note(audio, at, bass*2**(step/12), attack, decay, .22*(-1)**beat, .17)
                    for at, hz in accents:
                        index = round(at*RATE)-cursor
                        if isinstance(hz, tuple):
                            effect, length = hz
                            count = round(length*RATE)
                            start, stop = max(0, index), min(n, index+count)
                            if stop > start:
                                _atmosphere(audio[start:stop], effect, start-index, count, round(at*RATE))
                        elif 0 <= index < n:
                            _note(audio, index, hz, .002, 12, 0, .22)
                    fade = min(n//2, round(.032*RATE))
                    if fade:
                        audio[-fade:] *= np.linspace(1, 0, fade)[:, None]
                    bar += 1
                out.writeframesraw((np.clip(audio, -1, 1)*32767).astype("<i2").tobytes())
                cursor += n
        # Any non-narrated outro is quiet, not a loop of the final bar.
        if cursor < frames:
            out.writeframesraw(bytes((frames-cursor)*4))
