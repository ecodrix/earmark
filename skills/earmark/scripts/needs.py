#!/usr/bin/env python3
"""What is right depends on what the file is for. This part holds the rules for each purpose, reads a project's own earmark.json, and
turns the readings into a list: what is wrong, worst first, and what to do about it. No numpy, no ffmpeg, only judgement."""
import json, os

# loudness  lowest, aim, highest, in LUFS              peak   highest true peak, dBTP
# pause     longest silence inside, seconds            start, end   longest silence before the first and after the last sound, seconds
# still     longest held picture, seconds              over   how far the voice sits over the music, dB: at least, and on a phone at most
# noise     dB the noise must sit under the voice      line   dB one spoken line may stand off from the others
# length    shortest, longest, seconds                 frame  "1080x1920"
# leave     fixes that make no sense here              None   never mind
BASE = dict(loudness=None, peak=-1, pause=None, start=1, end=5, still=None, over=[10, None], noise=20, line=6, length=None, frame=None, join=False, rms=None, floor=None, leave=[])
CUTS = ["off_beat", "missed_moment", "bass_moment"]
KINDS = {
    "short": dict(about="reel, short, story, ad: anything up to 3 minutes", loudness=[-16, -14, -12], pause=.8, start=.5, end=1.5, still=3, over=[10, 28]),
    "video": dict(about="longer video: YouTube, course, film, screen recording", loudness=[-16, -14, -12], pause=2, start=2, still=10, over=[10, 28]),
    "podcast": dict(about="talk to listen to: podcast, interview, lecture", loudness=[-17, -16, -14], pause=3, start=2, leave=CUTS),
    "audiobook": dict(about="a read chapter (ACX rules)", rms=[-23, -18], floor=-60, peak=-3, pause=4, start=5, end=5, noise=None, length=[0, 7200], leave=CUTS),
    "tv": dict(about="European television (EBU R 128)", loudness=[-23.5, -23, -22.5], pause=3, start=3, still=10, line=None, leave=CUTS),
    "tv-us": dict(about="American television (ATSC A/85)", loudness=[-26, -24, -22], peak=-2, pause=3, start=3, still=10, line=None, leave=CUTS),
    "song": dict(about="a finished song or music track", end=6),
    "take": dict(about="a raw voice recording, or a line from a voice app", pause=1.2, end=2),
    "loop": dict(about="music that repeats: game, app, waiting line", start=.05, end=.05, join=True),
    "sound": dict(about="a sound effect, jingle or notification", start=.05, end=1),
    "study": dict(about="somebody else's file to learn from: nothing to repair", peak=None, start=None, end=None, over=[None, None], noise=None, line=None, leave=["*"]),
}
ALSO = {"reel": "short", "story": "short", "ad": "short", "youtube": "video", "course": "video", "film": "video", "screen": "video", "interview": "podcast", "lecture": "podcast", "acx": "audiobook",
        "tv-eu": "tv", "ebu": "tv", "atsc": "tv-us", "music": "song", "track": "song", "voice": "take", "vo": "take", "sfx": "sound", "effect": "sound", "jingle": "sound", "reference": "study"}
SIZES = dict(loudness=(1, 2, 3), over=(1, 2), length=(1, 2), rms=(2,))           # how many numbers a setting may hold. All others hold one
FILE = "earmark.json"


class Wrong(Exception):
    """A setting that cannot be used, and why."""


def clock(t): return "%d:%04.1f" % (int(round(t, 1)) // 60, round(t, 1) % 60)


def kind_of(name):
    k = str(name).strip().lower()
    k = ALSO.get(k, k)
    if k not in KINDS:
        raise Wrong('no such purpose: "%s". Known: %s' % (name, ", ".join(KINDS)))
    return k


def check(own, where):
    """The settings as they will be used. Says what is wrong instead of guessing."""
    if not isinstance(own, dict):
        raise Wrong("%s must hold settings like {\"for\": \"podcast\", \"pause\": 2}" % where)
    out = {}
    for k, v in own.items():
        if k.startswith("_") or k == "$schema":       # a note to oneself
            continue
        if k == "for":
            out[k] = kind_of(v)
        elif k in ("ignore", "leave"):
            out["ignore"] = [q.strip() for q in (v.split(",") if isinstance(v, str) else v)]
        elif k == "frame":
            out[k] = v and str(v).lower().replace(" ", "")
        elif k == "join":
            out[k] = bool(v)
        elif k not in BASE or k == "leave":
            raise Wrong('%s: no setting called "%s". Known: for, ignore, %s' % (where, k, ", ".join(q for q in BASE if q != "leave")))
        elif v is None:
            out[k] = None
        else:
            q = v if isinstance(v, list) else [v]
            if len(q) not in SIZES.get(k, (1,)) or any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in q if n is not None):
                raise Wrong("%s: %s wants %s, not %s" % (where, k, " or ".join("%d number%s" % (n, "s" * (n > 1)) for n in SIZES.get(k, (1,))), json.dumps(v)))
            if k == "loudness":
                q = [q[0] - 2, q[0], q[0] + 2] if len(q) == 1 else [q[0], sum(q) / 2, q[1]] if len(q) == 2 else q
            elif k == "over":
                q = q + ["as before"] * (2 - len(q))
            elif k == "length":
                q = [0] * (2 - len(q)) + q
            out[k] = q if k in SIZES else q[0]
    return out


def find(f):
    """The nearest earmark.json: in the folder of the file or above it, else in the current folder or above it."""
    for d in (os.path.dirname(os.path.abspath(f)), os.getcwd()):
        for _ in range(12):
            if os.path.isfile(os.path.join(d, FILE)):
                return os.path.join(d, FILE)
            up = os.path.dirname(d)
            if up == d:
                break
            d = up
    return None


def settings(f, config=None, **more):
    """A project's own rules. config: a path, a JSON text, a dict, or nothing to look for earmark.json. more: what was said on the command line, which wins."""
    own, src = {}, None
    if isinstance(config, dict):
        own, src = check(config, "settings"), "given"
    elif config and config.lstrip().startswith("{"):
        try:
            own, src = check(json.loads(config), "--config"), "given"
        except ValueError as e:
            raise Wrong("--config is not JSON: %s" % e)
    else:
        p = config or find(f)
        if p:
            try:
                with open(p, encoding="utf-8-sig") as fh:
                    own, src = check(json.load(fh), os.path.basename(p)), p
            except OSError:
                raise Wrong("cannot read the settings file %s" % p)
            except ValueError as e:
                raise Wrong("%s is not valid JSON: %s" % (p, e))
    env = {}
    for name, key in (("LUFS", "loudness"), ("HOLD_S", "still")):
        v = os.environ.get("EARMARK_" + name) or os.environ.get("SENSES_" + name)
        try:
            env.update({key: float(v)} if v else {})
        except ValueError:
            raise Wrong("EARMARK_%s wants a number, not %s" % (name, v))
    for k, v in check(env, "the environment").items():
        own["~" + k] = v                              # only where the purpose cares about it at all
    own.update(check({k: v for k, v in more.items() if v}, "the command line"))
    return dict(own, _from=src)


def guess(R):
    """What is this file for? Only from what is in it."""
    v, d = R.get("voice"), R["dur"]
    if "picture" in R:
        return "short" if d <= 180 else "video"
    if v:
        return "podcast" if d > (180 if R["music"] else 300) else "short" if R["music"] else "take"
    return "song" if R["music"] else "sound"


def need_for(R, own):
    """The rules that hold for this file."""
    kind = own.get("for") or guess(R)
    n = dict(BASE, **KINDS[kind])
    if kind == "sound" and "for" not in own and R["dur"] > 10:                                 # rain, a street, a room: a recording, not a button click
        n.update(start=BASE["start"], end=BASE["end"])
    mine = "loudness" in own or "~loudness" in own
    if n["loudness"] and (R.get("sound") or {}).get("channels") == 1 and not mine:              # two speakers play one channel 3 dB louder than a meter shows: -19 is the -16 of stereo
        n["loudness"] = [q - 3 for q in n["loudness"]]
    n.update({k[1:]: v for k, v in own.items() if k[0] == "~" and n.get(k[1:]) is not None})
    n.update({k: v for k, v in own.items() if k in BASE})
    if n["over"]:
        n["over"] = [KINDS[kind].get("over", BASE["over"])[1] if q == "as before" else q for q in n["over"]]
    n["leave"] = sorted(set(KINDS[kind].get("leave", [])) | set(own.get("ignore", [])))
    return dict({k: v for k, v in n.items() if k != "about"}, **{"for": kind, "guessed": "for" not in own, "settings": own.get("_from"), "own_loudness": mine})


def judge(R, own=None):
    """What to repair, worst first, each with what to do. And at most four places where a person has to listen. Every fix has an id, so that a program can
    act on it or say it in another language."""
    N = R["need"] = need_for(R, own or {})
    s, v, pic, ph, big, fix, ear = R.get("sound") or {}, R.get("voice"), R.get("picture") or {}, R.get("phone") or {}, R.get("big"), [], []
    lufs, peak, under, room, dur, note = s.get("lufs"), s.get("true_peak_db"), (v or {}).get("under") or {}, (v or {}).get("room") or {}, R["dur"], R.get("note") or ""
    gone = lambda id: id in N["leave"] or "*" in N["leave"]
    if s:
        s["target"] = N["loudness"] and N["loudness"][1]
    lim = -1.5 if N["peak"] is None else N["peak"] - .5

    def add(id, what, do, at=None, **more):
        if not gone(id):
            fix.append(dict(dict(id=id, at=at, what=what, do=do), **{k: q for k, q in more.items() if q is not None}))

    def spots(id, what, where, do):                   # one line per kind of fault, however often it happens
        where = [[round(float(a), 2), round(float(b), 2)] for a, b in where]
        if len(where) <= 2:
            for a, b in where:
                add(id, "%s %.1f s at %s" % (what, b - a, clock(a)), do, a, spots=[[a, b]])
        else:
            add(id, "%s %d times, up to %.1f s, at %s" % (what, len(where), max(b - a for a, b in where), ", ".join(clock(a) for a, _ in where[:6]) + (" ..." if len(where) > 6 else "")), do, where[0][0], spots=where)
    if "silent" in note or "no sound" in note:
        add("no_sound", "THE SOUND TRACK IS SILENT" if "silent" in note else "NO SOUND TRACK", "If it is meant to have sound, the export lost it")
    if R.get("cancels"):
        add("cancels", "LEFT AND RIGHT CANCEL OUT", "Parts vanish on a mono phone speaker. Flip the phase of one side, or export in mono")
    if R.get("one_side"):
        add("one_side", "SOUND ONLY ON THE %s" % R["one_side"].upper(), "One ear hears nothing on headphones. Copy it to both sides, or export in mono")
    if peak is not None and N["peak"] is not None and peak > N["peak"]:
        add("peak", "PEAK TOO HIGH, %.1f dBTP" % peak + ("" if N["peak"] == -1 else ", limit %g" % N["peak"]), ("It can crackle after upload. " if N["peak"] == -1 else "") + "Set the limiter to %g" % lim, limit_db=lim)
    if R.get("cut_off"):
        add("cut_off", "SPEECH RUNS RIGHT INTO THE END OF THE FILE", "The last word may be cut off. Leave 0.3 s after it", R["cut_off"])
    # silence: inside, before, after
    first, last = R.get("edges") or [0, dur]
    if v and not R["music"] and v["phrases"]:         # room noise before the first word is silence too, waves or a street are not
        a, b, curve = v["phrases"][0][0], v["phrases"][-1][1], s.get("curve") or []
        said = sorted(curve[i] for p, q in v["phrases"] for i in range(int(p) + 1, min(int(q), len(curve)))) or [0]
        calm = lambda part: all(q < said[len(said) // 2] - 20 for q in part)
        first, last = max(first, a) if calm(curve[:int(a)]) else first, min(last, b) if calm(curve[int(b) + 1:]) else last
    breath = (2 if v else 4) * 60 / ((R.get("pulse") or {}).get("bpm") or 100) + .1                # a stop is an effect for a bar, under a voice for half of one. What lasts longer is a hole
    stops = [m["t"] for m in R.get("moments", []) if m["kind"] == "stop"]
    dead = [[a, b] for a, b in s.get("silences", []) if a > max(.5, first) and b < min(dur - .5, last) and not (b - a <= breath and any(abs(t - a) < .5 for t in stops))]
    dead += [[a, a + g] for a, g, q in (v or {}).get("pauses", []) if q <= (-20 if "picture" in R else -8) and not any(a < d + .3 and a + g > c - .3 for c, d in dead)]
    dead = sorted([a, b] for a, b in dead if N["pause"] and b - a >= N["pause"])
    spots("dead_air", "DEAD AIR", dead, "Close the gap, or let the music carry it")
    if not gone("dead_air"):
        ear += [[a, "dead air, or a pause on purpose?"] for a, _ in dead[:2]]
    if not note or "silent" not in note and "no sound" not in note:
        swells = R.get("effect") and N["for"] == "sound" and (R["effect"]["hits_at"] or 0) - first > .5           # a riser or a long whoosh: nobody waits for its start
        if N["start"] is not None and first > N["start"] and not swells:
            add("late_start", "NOTHING TO HEAR FOR THE FIRST %.*f s" % (1 if first >= .3 else 2, first), "Trim it" + (", a button or a hit would feel late" if N["for"] == "sound" else ", start on the first word or note"), 0.0, cut_s=round(first, 2))
        if N["end"] is not None and dur - last > N["end"]:
            add("silent_end", "%.*f s OF NOTHING AT THE END" % (1 if dur - last >= .3 else 2, dur - last), "Trim it" + (", a loop must join at once" if N["join"] else ", or let the music carry to the end" if "picture" in R else ""), round(last, 2), cut_s=round(dur - last, 2))
    if N["length"] and not N["length"][0] <= dur <= N["length"][1]:
        long = dur > N["length"][1]
        add("length", "TOO %s, %s, %s %s" % ("LONG" if long else "SHORT", clock(dur), "at most" if long else "at least", clock(N["length"][1 if long else 0])), "Cut %.1f s" % (dur - N["length"][1]) if long else "Add %.1f s" % (N["length"][0] - dur))
    if N["frame"] and pic.get("frame") and pic["frame"] != N["frame"]:
        add("frame", "PICTURE IS %s, wanted %s" % (pic["frame"], N["frame"]), "Export again at %s" % N["frame"])
    spots("black", "BLACK PICTURE", [[a, b] for a, b in pic.get("black", []) if a > .3 and b < dur - .3 or b - a >= 1.5], "If it is not planned, something did not load there")
    # voice and music
    least, most = N["over"] or [None, None]
    gap = (v or {}).get("voice_minus_music_db")
    if gap is not None and least is not None and gap < least:
        near = (v.get("weakest") or [None])[0]
        add("music_loud", "MUSIC CROWDS THE VOICE, %.0f dB apart%s" % (gap, ", most at " + clock(near) if near is not None and (R.get("long") or R.get("plays")) else ""), "Take the music down about %d dB%s. 15 to 20 apart is comfortable" % (round(15 - gap), " there" if R.get("plays") else ""), near, gain_db=-round(15 - gap))
    lv = sorted(q for _, q in (v or {}).get("levels") or [])
    soft = [t for t, q in v["levels"] if N["line"] is not None and len(lv) >= 4 and q <= lv[len(lv) // 2] - N["line"]] if lv else []               # there the voice is at fault, and lines() says so
    known = (v or {}).get("over") or []               # measured with the music file itself. What could not be told there stays an estimate
    k = sorted([q for q in known if least is not None and q[2] < least - 1] + [q for q in (v or {}).get("crowded", []) if not any(abs(q[0] - p[0]) < .1 for p in known)])
    k = [q for q in k if q[0] not in soft]
    if k and least is not None and not (gap is not None and gap < least):                        # fine on the whole, but a sentence or two drown
        close = max(0, min(g for *_, g in k))
        add("music_loud", "MUSIC CROWDS THE VOICE at %s, about %d dB apart there" % (", ".join(clock(a) for a, _, _ in k[:6]) + (" ..." if len(k) > 6 else ""), close),
            "Take the music down about %d dB under %s. 15 to 20 apart is comfortable" % (15 - close, "that sentence" if len(k) == 1 else "those sentences"), k[0][0], gain_db=close - 15, spots=[[a, b] for a, b, _ in k])
        if not gone("music_loud"):
            ear.append([k[0][0], "is every word clear over the music?"])
    far = under.get("under_db_phone", 0) if R["music"] else 0
    if most is not None and far >= most and under.get("kind") == "music":
        low = far - under["under_db"] >= 6
        add("music_lost", "MUSIC LIKELY LOST ON A PHONE, %.0f dB under the voice there, %.0f on good speakers" % (far, under["under_db"]),
            "It is mostly low notes, which a phone cannot play. Louder would only muddy the voice: pick a bed with higher notes" if low else "Raise the music about %d dB" % round(far - 18), gain_db=None if low else round(far - 18))
        if v["longest_pause"] and v["longest_pause"][1] >= .2 and not gone("music_lost"):
            ear.append([v["longest_pause"][0], "on your phone: do you hear any music in this pause?"])
    back = room or under                              # where no music plays, what is behind the voice
    some = back.get("where") and sum(b - a for a, b in back["where"]) < .9 * dur and back["where"] or []                       # a long file is read in pieces, and only some may have it
    here = " between %s and %s" % (clock(some[0][0]), clock(some[-1][1])) if some else ""
    if back.get("kind") == "hum" and N["noise"] is not None and back.get("under_db", 0) < 40:    # below that nobody hears it
        add("hum", "HUM%s, %d Hz mains%s" % (here, back["hum_hz"], ", %.0f dB under the voice" % back["under_db"] if "under_db" in back else ""), "Record away from the charger, or notch it out", some[0][0] if some else None, hz=back["hum_hz"])
    elif back.get("kind") == "noise" and N["noise"] is not None and back.get("under_db", 99) < N["noise"]:
        add("noise", "NOISE BEHIND THE VOICE%s, only %.0f dB under it" % (here, back["under_db"]), "Clean the take before anything else goes on top", some[0][0] if some else None)
    if N["floor"] is not None and s.get("floor_db") is not None and s["floor_db"] > N["floor"]:
        add("noise", "NOISE FLOOR %.0f dB RMS, must be %g or lower" % (s["floor_db"], N["floor"]), "Use a quieter room or light noise reduction, then measure again")
    lines(v, N, add)
    # music against picture
    if "moment_full_db" in ph and ph["moment_full_db"] >= 4 and ph["moment_phone_db"] < .4 * ph["moment_full_db"]:
        add("bass_moment", "BIG MOMENT IS MOSTLY BASS, %+.0f dB on speakers, %+.0f dB on a phone" % (ph["moment_full_db"], ph["moment_phone_db"]), "Add a clap, hit or higher layer", big["t"])
    miss = [m for m in pic.get("moments", []) if m[3] != "together" and m[1] in ("drop", "lift")]
    slide = "Move the music %.2f s %s: then %s" % (abs(pic["slide_music_s"]), "later" if pic["slide_music_s"] > 0 else "earlier", pic["then"]) if "slide_music_s" in pic else None
    if miss and not gone("missed_moment"):
        m = max(miss, key=lambda q: (q[1] == "drop", -q[0]))
        add("missed_moment", "PICTURE MISSES THE %s at %s" % (m[1].upper(), clock(m[0])), slide or ("Cut %d ms %s" % (abs(m[2]), "earlier" if m[2] > 0 else "later") if m[3] == "close miss" else "Change something on screen there"), m[0],
            move_s=pic["slide_music_s"] if slide else None)
        ear.append([m[0], "music peaks here, does the picture answer?"])
    elif slide:
        add("off_beat", "CUTS SIT OFF THE BEAT, usually by %+d ms" % pic["usual_offset_ms"], slide, move_s=pic["slide_music_s"])
    if N["still"] and pic.get("still_share", 0) <= .6:  # a picture that stands still most of the time is meant to: slides, a cover
        spots("still", "PICTURE STANDS STILL", [q for q in pic.get("still", []) if q[1] - q[0] >= N["still"] and not any(a < q[0] + .5 and b > q[1] - .5 for a, b in pic.get("black", []))], "If it is not planned, add movement or cut")
    # loop and loudness
    join = R.get("seam") or {}
    if N["join"] and join.get("how", "clean") != "clean":
        add("join", "THE LOOP DOES NOT JOIN, %s" % join["how"], "Cut it to %.3f s, %d whole bars" % (join["whole_s"], join["bars"]) if join.get("whole_s") else "Cross-fade the last 50 ms into the start", cut_to_s=join.get("whole_s"))
    if N["rms"] and s.get("rms_db") is not None:
        if not N["rms"][0] <= s["rms_db"] <= N["rms"][1]:
            up = sum(N["rms"]) / 2 - s["rms_db"]
            add("loudness", "LOUDNESS %.1f dB RMS, wanted %g to %g" % (s["rms_db"], *N["rms"]), "%s it %.0f dB, limiter at %g" % ("Raise" if up > 0 else "Lower", abs(up), lim), gain_db=round(up, 1))
    elif lufs is not None and lufs < -40 and not fix:
        add("quiet", "VERY QUIET, %.0f LUFS" % lufs, "Too quiet to use. Check the recording or the export")
    elif lufs is not None and N["loudness"] and not N["loudness"][0] <= lufs <= N["loudness"][2]:
        up = N["loudness"][1] - lufs
        add("loudness", "LOUDNESS %.1f LUFS, target %g" % (lufs, N["loudness"][1]), "%s the whole mix %.0f dB, limiter at %g" % ("Raise" if up > 0 else "Lower", abs(up), lim), gain_db=round(up, 1))
    # where a person has to listen
    if big:
        ear.append([big["t"], "does the %s hit as hard as it should?" % big["kind"]])
    if (v or {}).get("weakest") and v["weakest"][1] < 15:
        ear.append([v["weakest"][0], "voice is closest to the music here, is every word clear?"])
    if R["music"] and "ending" in R:
        if not R["key"]["clear"] and R["sections"] and not v:
            ear.append([R["sections"][len(R["sections"]) // 2]["t0"], "harmony is hard to read here, trust your ear on mood"])
        if not R.get("part") or R["part"][1] > dur - 2:
            ear.append([max(0.0, round(R["ending"]["at"] - 3, 1)), "does the ending feel finished?"])
    if v and v["phrases"] and (not R["music"] or "ending" not in R or R.get("part")):
        ear.append([v["phrases"][0][0], "does the first line grab you?"])
    seen = []
    for q, why in ear if N["for"] != "study" else ():
        if all(abs(q - p[0]) > 1.5 for p in seen):
            seen.append([round(float(q), 2), why])
    R["fix"], R["your_ear"] = fix, sorted(seen[:4])
    for q in fix if R.get("_words") else ():
        quote(q, R)
    return R


def quote(q, R, most=9):
    """Puts the words next to a fault: said, what is heard there, or between, the words before and after a hole."""
    say, w, some = lambda p: " ".join(x[2] for x in p), R["_words"], lambda p, last=False: p[-4:] if last else p[:4]
    a = q["spots"][0][0] if q.get("spots") else q["at"]
    if a is None:
        return
    ends = {s: e for s, e in (R.get("voice") or {}).get("phrases", [])}
    b = q["spots"][0][1] if q.get("spots") and q["spots"][0][1] else ends.get(a, a + .5)
    there = [x for x in w if a - .1 <= (x[0] + x[1]) / 2 <= b + .1]
    if there and q["id"] not in ("dead_air", "late_start", "silent_end"):
        q["said"] = say(there[:most]) + (" ..." if len(there) > most else "")
    else:
        before, after = [x for x in w if x[1] <= a + .25 and x[1] > a - 8], [x for x in w if x[0] >= b - .25 and x[0] < b + 8]
        if before or after:
            q["between"] = [say(some(before, True)), say(some(after))]


def places(q):
    return len(q.get("spots") or [0])


def compare(R, old):
    """What a repair did. Faults are matched by kind, for a repair moves everything behind it to another second."""
    was, now, rows = {}, {}, {"repaired": [], "left": [], "new": []}
    for q in old["fix"]:
        was.setdefault(q["id"], []).append(q)
    for q in R["fix"]:
        now.setdefault(q["id"], []).append(q)
    for id in list(was) + [k for k in now if k not in was]:
        a, b = sum(map(places, was.get(id, []))), sum(map(places, now.get(id, [])))
        for key, n, src in (("repaired", a - b, was), ("left", min(a, b), now), ("new", b - a, now)):
            if n > 0:
                rows[key].append(dict(id=id, n=n, what=src[id][0]["what"]))
    R["since"] = dict(rows, file=old["file"], dur=[old["dur"], R["dur"]], lufs=[(old.get("sound") or {}).get("lufs"), (R.get("sound") or {}).get("lufs")])
    R["_old"] = old
    return R


def lines(v, N, add):
    """Spoken lines that stand out in level, and two people at two levels."""
    lv = (v or {}).get("levels") or []
    if N["line"] is None or len(lv) < 4:
        return
    two = halves([q for _, q in lv]) if len(lv) >= 8 else None
    if two and two[1] - two[0] >= N["line"]:
        quiet = [t for t, q in lv if q < sum(two) / 2]
        add("two_levels", "TWO LEVELS OF VOICE, %.0f dB apart. Quieter from %s in %d of %d lines" % (two[1] - two[0], clock(quiet[0]), len(quiet), len(lv)),
            "Probably two people or two takes. Raise the quieter one before the mix", quiet[0], gain_db=round(two[1] - two[0], 1), spots=[[t, None] for t in quiet[:400]])
        return
    mid = sorted(q for _, q in lv)[len(lv) // 2]
    odd = sorted(([t, q - mid] for t, q in lv if abs(q - mid) >= N["line"]), key=lambda p: -abs(p[1]))
    for side, word in ((1, "LOUDER"), (-1, "QUIETER")):
        o = [q for q in odd if q[1] * side > 0]
        if len(o) > 2:
            add("line_level", "%d LINES %s than the others, by up to %.0f dB, at %s" % (len(o), word, abs(o[0][1]), ", ".join(clock(t) for t in sorted(t for t, _ in o)[:6]) + (" ..." if len(o) > 6 else "")),
                "Level the lines before the music goes under", min(t for t, _ in o), spots=[[t, None] for t, _ in o[:400]])
        else:
            for t, q in o:
                add("line_level", "VOICE %s by %.0f dB at %s than in the other lines" % (word, abs(q), clock(t)), "Level the lines before the music goes under", t, gain_db=-round(q, 1))


def halves(q):
    """Two clear groups of levels, or nothing: (quiet middle, loud middle). Tries every place to part the sorted list."""
    q, sums, best = sorted(q), [(0, 0)], None
    for v in q:
        sums.append((sums[-1][0] + v, sums[-1][1] + v * v))
    n, (every, squares) = len(q), sums[-1]
    few = max(3, int(.2 * n + .5))                    # a group is at least three lines, and one in five
    for k in range(few, n - few + 1):
        a, b = sums[k][0] / k, (every - sums[k][0]) / (n - k)
        inside = (squares - k * a * a - (n - k) * b * b) / n
        if best is None or inside < best[0]:
            best = (inside, a, b, k)
    if best is None:
        return None
    inside, a, b, k = best
    return (a, b) if b - a > 2.7 * max(max(inside, 0) ** .5, .8) and q[k] - q[k - 1] > .5 else None
