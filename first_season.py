"""Original series bible and one shootable pilot. No provider calls on import."""
import json

TITLE = "மூன்றாவது மணி"
BIBLE = {
    "genre": "Family mystery with a folk-horror atmosphere; original fiction, no gore.",
    "premise": "Before her late mother's touring cinema is dismantled, Meena hears its interval bell answer from an empty balcony.",
    "locations": "Rain-dark tiled cinema in a fictional delta town. Ticket grille faces east; balcony stair left; amber projection booth behind balcony.",
    "cast": {
        "Meena": "29, projectionist, oval face, left eyebrow notch, black braid, mustard cotton shirt, silver watch. Dry low voice; counts on her fingers when afraid.",
        "Ravi": "56, carpenter and Meena's uncle; square jaw, grey moustache, faded indigo shirt, pencil behind right ear. Clipped phrases; straightens things instead of answering.",
        "Valli": "Meena's late mother, seen only in older memories. Round face, wavy bob, rust sari, green glass bangles. Warm level voice; taps brass twice before speaking.",
    },
    "relationships": "Valli and Ravi were siblings. Meena thinks Ravi sold the cinema; he actually paid to keep the booth dry.",
    "secret": "The bell cord reaches a shutter in the next building. Former patrons are returning letters Valli kept for them. The last envelope was left by Meena, not for her.",
    "arc": "A bell sounds in a sealed room. A child-sized knot leads Meena to the patrons and the letters. She must choose whether to read her mother's last envelope in public.",
    "palette": "Wet teal exteriors, sodium amber inside. Darkness conceals distances, not monsters. Sound motif: two brass strikes, then the delayed third.",
}
ARCS = [
    ("மின்சாரம் இல்லாத மணி", "A third ring after the breaker opens.", "Meena finds the cord under the ticket grille.", "Who is pulling from the far end?"),
    ("கதவுக்கு அப்பால்", "The cord slips under a locked shutter.", "An old patron passes a cinema ticket through the gap.", "Why is the date tomorrow's?"),
    ("நாளைய டிக்கெட்", "A queue forms before dawn.", "The date was an annual appointment, not a screening.", "Everyone in line carries an envelope except Ravi."),
    ("நனைந்த ரசீது", "Ravi hides a damp receipt.", "He repaired the booth rather than selling it.", "The receipt bears Meena's childhood nickname."),
    ("இடது கை முடிச்சு", "The knot fits a child's left hand.", "Meena recognises the knot she tied for her mother.", "A patron says the last letter belongs to neither sibling."),
    ("கடைசி வரிசை", "A woman asks for a seat, not her letter.", "Valli kept the letters so patrons could retrieve them in person.", "Meena recognises her own spelling on the last envelope."),
    ("யாருக்கு எழுதியது?", "The envelope is in Meena's childhood hand.", "She wrote it to her future self on the cinema's last full night.", "Will she open it in front of the queue?"),
    ("இடைவேளை", "Ravi starts to clear the chairs.", "Meena keeps the letter private and opens the shutter for one final interval together.", "She rings twice; the queue answers once. End."),
]


def outline():
    return dict(series_title="The Third Bell", series_tamil_title=TITLE, theme="Family mystery",
                genre=BIBLE["genre"], overall_summary=BIBLE["arc"], one_line_hook=ARCS[0][1],
                main_characters=list(BIBLE["cast"]), series_bible=BIBLE,
                parts=[dict(part_number=i, title=t, hook=h, summary=s, cliffhanger=c)
                       for i, (t, h, s, c) in enumerate(ARCS, 1)])


def staging_pilot(state):
    """Preflight and generation must select the same source, never reset a published cursor."""
    if state.get("series_id") != "third-bell-s1" or state.get("next_part_index", 0) != 0:
        return None
    parts = state.get("parts")
    if (state.get("published") or not isinstance(parts, list) or not parts
            or not isinstance(parts[0], dict) or parts[0].get("part_number") != 1):
        raise ValueError("Pilot cursor requires reconciliation")
    return pilot()


def pilot():
    beats = [
        (7, "மணி சத்தம் கேட்டது. மீனா மின்சாரத்தை நிறுத்தியதும் அரங்கம் இருளில் மூழ்கியது. அந்த இருளில் மீண்டும் மணி சத்தம் கேட்டது.", "Again?", "brass bell swinging", "Meena", "startled, testing", "Macro on a swinging brass lip; rack focus to the loose fuse in an open palm.", "two separated brass strikes"),
        (9, "ரவி மாமா திரும்பிப் பார்க்கவே இல்லை. பால்கனியில் ஒரே ஒரு நாற்காலி மட்டும் தனியாக இருந்தது. அது அம்மாவின் வழக்கமான இடம்.", "One empty seat", "empty theater seats", "Ravi", "concealing tenderness", "Slow pan along damp seat backs to one empty chair set apart from the others.", "one wooden scrape"),
        (9, "‘மாமா, வேறு யாராவது உள்ளே இருக்கிறார்களா?’ பதில் இல்லை. ரவி மாமா சொன்னார், ‘மீனா, உன் கடிகாரத்தைப் பார்.’ சரியாக இடைவேளை நேரம்.", "Interval time", "wrist watch hand", "Meena, Ravi", "suspicion", "Over her shoulder drift from the silver watch to his fingers counting two beats.", "rain against tin"),
        (10, "மூன்றாவது மணி. இந்த முறை மீனா மேலே பார்க்கவில்லை. தரையில் சிந்திய தேநீரில் ஒரு கோடு நகர்ந்தது. அது ஒரு மெல்லிய பருத்திக் கயிறு.", "Watch the tea", "rope pulling puddle", "Meena", "curiosity replaces fear", "Ground-level push along a ripple; reveal a wet cotton cord, not a reflection of a person.", "third bell, then silence"),
        (10, "‘மின்சாரம் இல்லாமல் மணி எப்படி ஒலிக்கிறது என்று புரிகிறது. ஆனால் கயிறை இழுப்பது யார்?’ கயிறு டிக்கெட் கவுண்டர் கம்பிக்குக் கீழே சென்றது.", "Not electricity", "ticket booth grille", "Meena", "quiet certainty", "Track the cord to the east grille. Stay on her watch hand rather than cutting to an unknown face.", "cord brushing iron"),
        (12, "மறுபக்கம் யாரோ இழுத்தார்கள். மீனா விடவில்லை. ஒரு முடிச்சு அவள் விரல்களில் சிக்கியது. முதல் முறையாக ரவி மாமா அவள் கண்களைப் பார்த்தார். ‘மீனா, அந்த முடிச்சை அவிழ்க்க வேண்டாம்.’", "Don't untie it", "hands rope knot", "Meena, Ravi", "recognition and restraint", "Tight two-shot through grille; stop on the knot pinched between thumb and forefinger.", "one short inhale; cut to room tone"),
    ]
    scenes = []
    for i, (seconds, line, overlay, query, cast, emotion, camera, sound) in enumerate(beats, 1):
        refs = "; ".join(BIBLE["cast"][name] for name in cast.split(", "))
        scenes.append(dict(scene_number=i, duration_seconds=seconds, location=BIBLE["locations"],
                           characters=cast.split(", "), narration=line, overlay_text=overlay, emotion=emotion,
                           shot_direction=camera, visual_query=query, camera=camera, lighting=BIBLE["palette"],
                           visual_prompt=f"Realistic vertical 9:16. {BIBLE['locations']} {refs} {camera} {BIBLE['palette']} No text or logos.",
                           music="Low sustained strings; leave space for the bell.", sound_effect=sound,
                           transition="Cut on movement" if i < len(beats) else "Cut to black on the held knot"))
    return dict(part_number=1, part_title=ARCS[0][0], scenes=scenes, hook=beats[0][1],
                thumbnail_text="யார் இழுத்தது?", teaser="கம்பிக்கு அப்பால் யார் காத்திருக்காங்க?",
                caption="புனைகதை | மூன்றாவது மணி ①. மின்சாரம் இல்லாமல் மணி எப்படி ஒலித்தது?",
                hashtags=["மூன்றாவதுமணி", "தமிழ்மர்மக்கதை", "TamilMystery", "TouringCinema", "FamilyMystery"],
                continuity_state=dict(characters_introduced=["Meena", "Ravi"], character_status="Together at ticket grille",
                                      events=["Fuse removed", "Third ring heard"], resolved=["Cord rings bell without electricity"],
                                      pending=["Who pulled it?"], clues=["Wet cotton knot", "Interval time"],
                                      next_start="Meena still has the knot between her fingers; no time jump."))


if __name__ == "__main__":
    episode = pilot()
    episode["continuity_state"].update(season_id="third-bell-s1", episode_number=1)
    print(json.dumps({"season_id": "third-bell-s1", "bible": outline(), "episode": episode},
                     ensure_ascii=False, indent=2))
