"""Does earmark say the right thing about files with a known answer? Run: python -m unittest discover tests

Needs numpy and ffmpeg. Every sound is made from formulas in sounds.py. Takes about a minute."""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skills", "earmark")
SCRIPT = os.path.join(SKILL, "scripts", "earmark.py")
sys.path[:0] = [os.path.join(SKILL, "scripts"), os.path.dirname(os.path.abspath(__file__))]
WORK = tempfile.mkdtemp(prefix="earmark-test-")
os.environ["EARMARK_DIR"] = os.path.join(WORK, "cache")
for name in ("EARMARK_LUFS", "EARMARK_HOLD_S", "SENSES_LUFS", "SENSES_HOLD_S", "SENSES_DIR"):
    os.environ.pop(name, None)

import earmark  # noqa: E402
import sounds as S  # noqa: E402

NEEDS = earmark.part("needs")


def at(name): return os.path.join(WORK, name)
def ids(R): return [q["id"] for q in R["fix"]]


def cli(*a, **env):
    return subprocess.run([sys.executable, "-I", SCRIPT] + list(a), capture_output=True, encoding="utf-8", env=dict(os.environ, **env))


def tearDownModule():
    shutil.rmtree(WORK, ignore_errors=True)


class Hearing(unittest.TestCase):
    """What is in the file."""

    def test_a_song(self):
        R = earmark.review(S.write(at("song.wav"), S.tune(30)))
        self.assertTrue(R["music"])
        self.assertIsNone(R["voice"])
        self.assertAlmostEqual(R["pulse"]["bpm"], 100, delta=.5)
        self.assertEqual(R["chords"]["loop"], "Am | F | C | G")
        self.assertEqual(R["need"]["for"], "song")

    def test_only_talking_gets_no_tempo_and_no_key(self):
        R = earmark.review(S.write(at("take.wav"), S.voice(14)))
        self.assertFalse(R["music"])
        self.assertIsNone(R["pulse"])
        self.assertGreater(R["voice"]["share"], .5)
        self.assertEqual(R["need"]["for"], "take")
        self.assertIn("only talking, no music", earmark.report(R))

    def test_voice_over_music(self):
        R = earmark.review(S.write(at("over.wav"), S.voice(30) + S.gain(S.tune(30), -16)))
        self.assertTrue(R["music"] and R["voice"])
        self.assertNotIn("plays", R)
        self.assertAlmostEqual(R["pulse"]["bpm"], 100, delta=1)
        self.assertNotIn("music_loud", ids(R))

    def test_music_that_crowds_the_voice(self):
        R = earmark.review(S.write(at("crowd.wav"), S.voice(30) + S.gain(S.tune(30), -2)))
        self.assertIn("music_loud", ids(R))

    def test_music_that_drowns_one_sentence(self):
        import numpy as np
        talk, bed = S.voice(40, pause=.6), S.gain(S.tune(40), -22)
        R = earmark.review(S.write(at("even.wav"), talk + bed), {"for": "short", "loudness": None})
        self.assertNotIn("music_loud", ids(R))
        a, b = R["voice"]["phrases"][3]
        t = np.arange(len(bed)) / S.SR
        R = earmark.review(S.write(at("swell.wav"), talk + bed * 10 ** (16 * np.clip(np.minimum(t - a + .3, b + .3 - t) / .2, 0, 1) / 20)), {"for": "short", "loudness": None})
        fix = [q for q in R["fix"] if q["id"] == "music_loud"]
        self.assertEqual(len(fix), 1, ids(R))
        self.assertAlmostEqual(fix[0]["spots"][0][0], a, delta=.3)
        self.assertLess(fix[0]["gain_db"], 0)

    def test_music_in_places(self):
        """A tune at the start and the end, talk alone in between: the shape of most podcasts."""
        x = S.put((0, S.tune(12)), (11, S.voice(40)), (48, S.tune(12)))
        R = earmark.review(S.write(at("places.wav"), x + S.noise(len(x) / S.SR, -75)[:len(x)]))
        self.assertEqual(len(R["plays"]), 2)
        self.assertAlmostEqual(R["plays"][0][1], 12, delta=2.5)
        self.assertAlmostEqual(R["plays"][1][0], 48, delta=2.5)
        self.assertNotIn("noise", ids(R))

    def test_hum_and_noise_behind_a_voice(self):
        v = S.voice(14)
        self.assertIn("hum", ids(earmark.review(S.write(at("hum.wav"), v + S.hum(14, -46)))))
        self.assertIn("noise", ids(earmark.review(S.write(at("noise.wav"), v + S.noise(14, -34)))))

    def test_a_sound_effect(self):
        """Half a second of nothing, then a burst of noise that swells for 0.3 s and rings off."""
        n = S.noise(1.2, -14)
        n *= [min(i / (.3 * S.SR), 1) * .5 ** max(0, (i / S.SR - .3) / .1) for i in range(len(n))]
        R = earmark.review(S.write(at("fx.wav"), S.put((.5, n))), {"for": "sound"})
        self.assertEqual(ids(R), ["late_start"])
        self.assertAlmostEqual(R["effect"]["hits_at"], .8, delta=.06)

    def test_nothing_to_hear(self):
        self.assertIn("no_sound", ids(earmark.review(S.write(at("silent.wav"), S.still(5)))))


class Faults(unittest.TestCase):
    """What is wrong with it."""

    def test_sound_on_one_side(self):
        v = S.voice(10)
        R = earmark.review(S.write(at("left.wav"), v, v * 0))
        self.assertIn("one_side", ids(R))
        self.assertEqual(R["one_side"], "left")

    def test_sides_that_cancel(self):
        v = S.voice(10)
        self.assertIn("cancels", ids(earmark.review(S.write(at("phase.wav"), v, -v))))

    def test_speech_that_runs_into_the_end(self):
        v = S.voice(14)
        whole = earmark.review(S.write(at("whole.wav"), S.put((0, v), (14, S.still(.5)))))
        a, b = max(whole["voice"]["phrases"], key=lambda p: p[1] - p[0])
        self.assertNotIn("cut_off", ids(whole))
        self.assertIn("cut_off", ids(earmark.review(S.write(at("stopped.wav"), v[:int((a + .6 * (b - a)) * S.SR)]))))

    def test_late_start_silent_end_and_dead_air(self):
        x = S.put((3, S.voice(8)), (14, S.voice(8, seed=2)), (26, S.still(1)))
        R = earmark.review(S.write(at("gaps.wav"), x))
        self.assertEqual(ids(R), ["dead_air", "late_start", "silent_end"])
        self.assertAlmostEqual(R["fix"][1]["cut_s"], 3.1, delta=.3)

    def test_waves_before_the_first_word_are_not_silence(self):
        v = S.voice(8)
        room = S.put((0, S.noise(12, -75)), (4, v))
        waves = S.put((0, S.noise(4, -32)), (4, v), (12, S.still(.01)))
        self.assertIn("late_start", ids(earmark.review(S.write(at("room.wav"), room))))
        self.assertNotIn("late_start", ids(earmark.review(S.write(at("waves.wav"), waves))))

    def test_two_people_at_two_levels(self):
        who = [S.voice(4, f0, seed) for seed, f0 in enumerate((110, 210) * 6)]
        x = S.put(*[(4.2 * i, S.gain(v, -9 * (i % 2))) for i, v in enumerate(who)])
        self.assertIn("two_levels", ids(earmark.review(S.write(at("two.wav"), x))))
        y = S.put(*[(4.2 * i, v) for i, v in enumerate(who)])
        self.assertNotIn("two_levels", ids(earmark.review(S.write(at("one.wav"), y))))

    def test_a_loop(self):
        bars = S.tune(4 * 2.4)
        self.assertEqual(ids(earmark.review(S.write(at("loop.wav"), bars), {"for": "loop"})), [])
        R = earmark.review(S.write(at("badloop.wav"), S.tune(4 * 2.4 + .7)), {"for": "loop"})
        self.assertIn("join", ids(R))
        self.assertAlmostEqual(next(q for q in R["fix"] if q["id"] == "join")["cut_to_s"], 9.6, delta=.05)


class Pictures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.song = S.write(at("bed.wav"), S.tune(12))
        cls.cuts = [2.4, 4.8, 7.2, 9.6]
        cls.film = S.film(earmark.tool("ffmpeg"), at("film.mp4"), cls.song, cls.cuts, 12)

    def test_cuts_are_found_and_meet_the_beat(self):
        R = earmark.review(self.film)
        self.assertEqual(R["picture"]["hard"], 4)
        self.assertEqual(R["picture"]["feels_on_beat"], "4/4")
        self.assertEqual(R["picture"]["frame"], "360x640")
        self.assertEqual(R["need"]["for"], "short")

    def test_black_and_a_wrong_frame(self):
        R = earmark.review(S.film(earmark.tool("ffmpeg"), at("black.mp4"), self.song, self.cuts, 12, black=(6, 7)), {"frame": "1080x1920", "length": 10})
        self.assertTrue({"black", "frame", "length"} <= set(ids(R)), ids(R))

    def test_a_picture_that_stands_still(self):
        ff = earmark.tool("ffmpeg")
        self.assertIn("still", ids(earmark.review(S.film(ff, at("still.mp4"), self.song, [2.4], 12, still_from=7))))
        R = earmark.review(S.film(ff, at("cover.mp4"), self.song, [], 12, still_from=.5))           # still nearly all the time: a cover picture, not a fault
        self.assertNotIn("still", ids(R))
        self.assertIn("slides, a screen or a cover", earmark.report(R))

    def test_a_long_video_is_read_by_its_key_frames(self):
        """Long videos skip most frames. Black and held pictures between two key frames have to be found all the same."""
        ff, most = earmark.tool("ffmpeg"), earmark.EVERY
        f = S.film(ff, at("long.mp4"), None, [4, 9, 15], 24, still_from=19, black=(6.0, 6.5))
        try:
            earmark.EVERY = 1                         # as if this one were hours long
            R = earmark.review(f, "{\"for\": \"video\", \"still\": 4}")
        finally:
            earmark.EVERY = most
        pic = R["picture"]
        self.assertIn("key_frame_every_s", pic)
        self.assertEqual(len(pic["black"]), 1)
        self.assertAlmostEqual(pic["black"][0][0], 6.0, delta=.1)
        self.assertAlmostEqual(pic["black"][0][1], 6.5, delta=.1)
        self.assertTrue({"black", "still"} <= set(ids(R)), ids(R))
        self.assertIn("seen by its key frames", earmark.report(R))
        self.assertEqual(earmark.review(f, every=True)["picture"]["hard"], 5)                       # three cuts, and into and out of the black

    def test_every_frame_is_read_when_key_frames_cannot_be_picked_out(self):
        """An ffmpeg before version 5 cannot do it for VP9."""
        f, most, quick = S.film(earmark.tool("ffmpeg"), at("fallback.mp4"), None, [4, 9], 14), earmark.EVERY, earmark.glance

        def cannot(*a, **k):
            raise RuntimeError("no picture in it")
        try:
            earmark.EVERY, earmark.glance = 1, cannot
            pic = earmark.review(f)["picture"]
        finally:
            earmark.EVERY, earmark.glance = most, quick
        self.assertNotIn("key_frame_every_s", pic)
        self.assertEqual(pic["hard"], 2)

    def test_reading_the_file_without_ffprobe_gives_the_same(self):
        for f in (self.film, self.song):
            a, b = earmark.probe(f), earmark.probe_with_ffmpeg(f)
            self.assertEqual({k: v for k, v in a.items() if k not in ("fps", "dur")}, {k: v for k, v in b.items() if k not in ("fps", "dur")})
            self.assertAlmostEqual(a["dur"], b["dur"], delta=.1)


class Context(unittest.TestCase):
    """The words at a fault, what a repair did, and the pages and pictures that show it."""

    @classmethod
    def setUpClass(cls):
        said = S.voice(14, seed=3)
        cls.hole = np.r_[S.still(1.4), said[:int(5.2 * S.SR)], S.still(2.6), said[int(5.2 * S.SR):]]
        cls.old, cls.new = S.write(at("context-old.wav"), cls.hole), S.write(at("context-new.wav"), said)
        cls.film = S.film(earmark.tool("ffmpeg"), at("context.mp4"), cls.old, [4, 10], 18, black=(6.8, 8.6))

    def test_captions_and_transcripts_in_every_dress(self):
        srt = "1\n00:00:01,000 --> 00:00:02,500 align:start\n<i>Hello</i> there,\nfriend\n\n2\n00:00:03,000 --> 00:00:04,000\n{\\an8}Bye\n"
        self.assertEqual(earmark.cues_of(srt), [[1.0, 2.5, "Hello there, friend"], [3.0, 4.0, "Bye"]])
        self.assertEqual(earmark.cues_of("WEBVTT\n\n00:01.000 --> 00:02.000\nHi\n"), [[1.0, 2.0, "Hi"]])
        want = [[1.0, 1.4, "Hi"], [1.5, 2.0, "you"]]
        for spoken in ({"text": "Hi you", "segments": [{"start": 1, "end": 2, "text": "Hi you", "words": [{"word": " Hi", "start": 1.0, "end": 1.4}, {"word": " you", "start": 1.5, "end": 2.0}]}]},
                       {"lines": [{"text": "Hi you", "startMs": 1000, "endMs": 2000, "words": [{"text": "Hi", "startMs": 1000, "endMs": 1400}, {"text": "you", "startMs": 1500, "endMs": 2000}]}]},
                       {"words": [{"punctuated_word": "Hi", "word": "hi", "start": "1.0s", "end": "1.4s"}, {"punctuated_word": "you", "start_time": 1.5, "end_time": 2}], "paragraphs": [{"text": "Hi you", "start": 1, "end": 2}]}):
            self.assertEqual(earmark.timed(spoken), want, spoken)
        self.assertEqual(earmark.timed({"text": "no times"}), [])

    def test_a_fault_names_the_words_around_it(self):
        R = earmark.review(self.old, {"for": "short"})
        hole = next(q for q in R["fix"] if q["id"] == "dead_air")["spots"][0]
        self.assertNotIn("between", R["fix"][0])
        try:
            with open(at("context-old.srt"), "w", encoding="utf-8") as fh:                         # found by its name, next to the sound
                fh.write("1\n%s\none two three four five six\n\n2\n%s\nseven eight nine ten eleven\n" % tuple("00:00:%06.3f --> 00:00:%06.3f" % q for q in ((1.5, hole[0]), (hole[1], 16.0))))
            R = earmark.review(self.old, {"for": "short"})
        finally:
            os.remove(at("context-old.srt"))
        q = next(q for q in R["fix"] if q["id"] == "dead_air")
        self.assertEqual(q["between"], ["three four five six", "seven eight nine ten"])
        self.assertIn('after "three four five six", before "seven eight nine ten"', earmark.report(R))
        with open(at("wrong.srt"), "w", encoding="utf-8") as fh:
            fh.write("1\n00:10:00,000 --> 00:10:02,000\nfrom another film\n")
        with self.assertRaises(earmark.Stop):
            earmark.review(self.old, {"for": "short"}, words=at("wrong.srt"))

    def test_what_a_repair_did(self):
        R = earmark.review(self.new, {"for": "short"}, since=self.old)
        self.assertEqual({q["id"] for q in R["since"]["repaired"]}, {"dead_air", "late_start"}, R["since"])
        self.assertFalse(R["since"]["new"])
        self.assertIn("SINCE context-old.wav  2 of ", earmark.report(R))
        back = earmark.review(self.old, {"for": "short"}, since=self.new)["since"]
        self.assertEqual({q["id"] for q in back["new"]}, {"dead_air", "late_start"}, back)

    def test_a_hole_in_the_music_is_no_stop(self):
        """A stop of a beat or two is an effect. Two seconds of nothing under a voice are a fault."""
        for gap, hole in ((.5, False), (2.4, True)):
            bed, said = S.tune(20, 100), S.voice(20, seed=5)
            x = S.gain(bed, -16) + said
            i = int(9.6 * S.SR)
            x[i:i + int(gap * S.SR)] = 0
            R = earmark.review(S.write(at("stop-%g.wav" % gap), x), {"for": "short"})
            self.assertEqual("dead_air" in ids(R), hole, (gap, R["fix"]))

    def page(self, path):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        return text, json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', text, re.S).group(1))

    def test_the_editor_view(self):
        R = earmark.review(self.film, {"for": "short"})
        text, D = self.page(earmark.view(self.film, R, at("view.html")))
        t = D["takes"][0]
        self.assertTrue("{{" not in text.split("<script>")[0], "a place in the page was not filled")
        self.assertEqual(re.findall(r'(?:src|href)="(https?:[^"]*)', text), ["https://ecodrix.github.io/earmark/"], "nothing is fetched, one link says who made it")
        self.assertTrue(t["media"].startswith("data:video/") and t["strip"]["src"].startswith("data:image/jpeg"))
        self.assertEqual([q["id"] for q in t["faults"]], ids(R))
        black = next(q for q in t["faults"] if q["id"] == "black")
        self.assertEqual(black["title"][:13], "Black picture")
        self.assertAlmostEqual(black["spots"][0][0], 6.8, delta=.15)
        wave = np.frombuffer(base64.b64decode(t["wave"]["rows"][1]), np.uint8)
        self.assertAlmostEqual(len(wave) / t["wave"]["rate"], t["dur"], delta=.2)
        rate = t["wave"]["rate"]
        self.assertLess(wave[int(.2 * rate):int(1.2 * rate)].max(), 12)                              # the silent start is flat
        self.assertGreater(wave.max(), 200)
        if shutil.which("node"):                      # the script in the page is one that runs
            with open(at("view.js"), "w", encoding="utf-8") as fh:
                fh.write(text.split("<script>")[1].split("</script>")[0])
            self.assertEqual(subprocess.run([shutil.which("node"), "--check", at("view.js")], capture_output=True).returncode, 0)

    def test_the_view_as_a_folder_and_with_two_versions(self):
        R = earmark.review(self.new, {"for": "short"}, since=self.old)
        page = earmark.view(self.new, R, at("site") + "/", since=self.old)
        D = self.page(page)[1]
        self.assertEqual([(t["name"], t["media"]) for t in D["takes"]], [("before", "before.m4a"), ("now", "now.m4a")])
        self.assertEqual(sorted(os.listdir(at("site"))), ["before.m4a", "index.html", "now.m4a"])

    def test_the_view_of_a_window_and_of_a_plain_sound(self):
        r = cli(self.film, "--ss", "5", "--t", "6", "--fixes", "--view=" + at("window.html"))                      # numbers from a command line arrive as letters
        self.assertEqual(r.returncode, 0, r.stderr)
        t = self.page(at("window.html"))[1]["takes"][0]
        self.assertAlmostEqual(t["dur"], 6, delta=.2)
        self.assertAlmostEqual(next(q for q in t["faults"] if q["id"] == "black")["spots"][0][0], 1.8, delta=.15)
        tone = S.write(at("tone.wav"), .3 * np.sin(2 * np.pi * 440 * np.arange(2 * S.SR) / S.SR))
        t = self.page(earmark.view(tone, earmark.review(tone, {"for": "sound"}), at("tone.html")))[1]["takes"][0]
        self.assertEqual([q[2] for q in t["tunes"]], ["sound"])                                                    # no music and no voice is still something to see
        self.assertTrue(t["wave"]["rows"][2])

    def test_close_ups_for_an_agent(self):
        R = earmark.review(self.film, {"for": "short"})
        p = earmark.probe(earmark.close(self.film, R))
        self.assertEqual(p["w"], 1400)
        self.assertGreater(p["h"], 150 * len([q for q in R["fix"] if q["at"] is not None][:5]))
        self.assertIsNone(earmark.close(self.new, earmark.review(self.new, {"for": "study"})))

    def test_a_script_cannot_slip_out_of_a_name_or_a_word(self):
        odd = shutil.copyfile(self.new, at("a<b>&.wav")) if os.name != "nt" else self.new
        with open(at("odd.json"), "w") as fh:
            json.dump([{"start": .5, "end": 12, "text": "</script><script>alert(1)</script>"}], fh)
        R = earmark.review(odd, {"for": "short"}, words=at("odd.json"))
        text, D = self.page(earmark.view(odd, R, at("odd.html")))
        self.assertEqual(D["takes"][0]["file"], os.path.basename(odd))
        self.assertIn("alert(1)", json.dumps(D["takes"][0]["said"]))
        self.assertEqual(text.count("</script>"), 2)
        self.assertTrue("<b>" not in text.split("</head>")[0], "the name of a file is written into the page as HTML")


class Sums(unittest.TestCase):
    """Short cuts in the arithmetic must not change an answer."""

    def test_a_tie_between_two_chords_has_one_answer(self):
        bars = dict(starts=[0], bar_of=[0])
        self.assertEqual(earmark.part("listen").loop_text(bars, "C G C G C F C F".split()), (2, "C | G"))

    def test_the_sorting_network_finds_the_same_as_sorting(self):
        import numpy as np
        L, dice = earmark.part("listen"), np.random.default_rng(5)
        for n in (1, 2, 3, 9, 19, 20, 23):
            for r in {0, n // 5, n // 2, n - 1}:
                for X in (dice.random((n, 300)), dice.integers(0, 2, (n, 2000))):
                    self.assertTrue((L.nth(list(X), r) == np.sort(X, 0)[r]).all(), (n, r))

    def test_the_low_curve_follows_a_bass_note(self):
        import numpy as np
        L = earmark.part("listen")
        t = np.arange(40 * L.SR) / L.SR
        x = np.where((t > 20) & (t < 30), .5 * np.sin(2 * np.pi * 55 * t), .5 * np.sin(2 * np.pi * 400 * t)).astype(np.float32)
        c = L.low_curve(x, len(x) // L.HOP + 1)
        on = c[int(21 * L.FPS):int(29 * L.FPS)]
        self.assertAlmostEqual(float(on.mean()), .5, delta=.01)
        self.assertLess(float(c[int(2 * L.FPS):int(19 * L.FPS)].max()), .005)


class Rules(unittest.TestCase):
    """What the file is for, and what a project says about it. No sound needed."""

    def base(self, **more):
        return dict(dict(dur=60.0, music=True, voice=None, note=None, sections=[], moments=[], edges=[0, 60], sound={"lufs": -16.0, "true_peak_db": -2.0, "silences": []}), **more)

    def rule(self, R, **own):
        return ids(NEEDS.judge(R, NEEDS.settings("x.wav", own)))

    def test_loudness_depends_on_the_purpose(self):
        for purpose, good, bad in (("short", -14, -18), ("podcast", -16, -12), ("tv", -23, -20), ("tv-us", -24, -20)):
            self.assertEqual(self.rule(self.base(sound={"lufs": good, "true_peak_db": -3, "silences": []}), **{"for": purpose}), [], purpose)
            self.assertEqual(self.rule(self.base(sound={"lufs": bad, "true_peak_db": -3, "silences": []}), **{"for": purpose}), ["loudness"], purpose)
        self.assertEqual(self.rule(self.base(sound={"lufs": -30, "true_peak_db": -3, "silences": []}), **{"for": "song"}), [])

    def test_audiobook_numbers(self):
        s = {"lufs": -20, "true_peak_db": -3.5, "silences": [], "rms_db": -20.0, "floor_db": -65.0}
        self.assertEqual(self.rule(self.base(music=False, sound=s), **{"for": "audiobook"}), [])
        self.assertEqual(self.rule(self.base(music=False, sound=dict(s, rms_db=-26.0, floor_db=-50.0, true_peak_db=-1.0)), **{"for": "audiobook"}), ["peak", "noise", "loudness"])

    def test_one_channel_reads_its_true_level(self):
        """ffmpeg takes 3 dB off when it spreads one channel over two. And one channel sounds 3 dB louder on two speakers than a meter says."""
        import numpy as np
        x = S.voice(12)
        both, one = S.write(at("two.wav"), x), S.write(at("one.wav"), x, channels=1)
        true = 10 * np.log10((x ** 2).mean())
        for f, channels in ((both, 2), (one, 1)):
            R = earmark.review(f, {"for": "audiobook"})
            self.assertEqual(R["sound"]["channels"], channels)
            self.assertAlmostEqual(R["sound"]["rms_db"], true, delta=.3)
        self.assertEqual([earmark.review(f, {"for": "podcast"})["need"]["loudness"][1] for f in (both, one)], [-16, -19])
        self.assertEqual(earmark.review(one, {"for": "podcast", "loudness": -16})["need"]["loudness"][1], -16)

    def test_study_repairs_nothing(self):
        self.assertEqual(self.rule(self.base(sound={"lufs": -3, "true_peak_db": 2, "silences": [[5, 15]]}), **{"for": "study"}), [])

    def test_a_project_can_change_and_ignore_rules(self):
        R = self.base(sound={"lufs": -14, "true_peak_db": .5, "silences": [[20, 22]]})
        self.assertEqual(self.rule(R, **{"for": "short"}), ["peak", "dead_air"])
        self.assertEqual(self.rule(R, **{"for": "short", "pause": 3}), ["peak"])
        self.assertEqual(self.rule(R, **{"for": "short", "ignore": ["peak", "dead_air"]}), [])
        self.assertEqual(self.rule(R, **{"for": "short", "peak": None, "pause": None, "loudness": -20}), ["loudness"])

    def test_settings_are_found_above_the_file(self):
        d = os.path.join(WORK, "project", "out", "deep")
        os.makedirs(d)
        with open(os.path.join(WORK, "project", "earmark.json"), "w") as fh:
            json.dump({"for": "interview", "loudness": [-18, -15], "_note": "ours"}, fh)
        own = NEEDS.settings(os.path.join(d, "x.wav"))
        self.assertEqual((own["for"], own["loudness"]), ("podcast", [-18, -16.5, -15]))
        self.assertEqual(NEEDS.settings(os.path.join(d, "x.wav"), **{"for": "tv"})["for"], "tv")    # the command line wins

    def test_mistakes_in_settings_are_named(self):
        for bad, word in (({"loudnes": -14}, "loudnes"), ({"pause": "long"}, "pause"), ({"for": "poem"}, "poem"), ({"length": [1, 2, 3]}, "length")):
            with self.assertRaises(earmark.Stop) as e:
                NEEDS.settings("x.wav", bad)
            self.assertIn(word, str(e.exception))

    def test_every_fix_is_in_the_handbook(self):
        with open(os.path.join(SKILL, "scripts", "needs.py"), encoding="utf-8") as fh:
            code = fh.read()
        import re
        known = set(re.findall(r'(?:add|spots)\("([a-z_]+)"', code)) | {"odd_one"}
        with open(os.path.join(SKILL, "references", "purposes.md"), encoding="utf-8") as fh:
            page = fh.read()
        self.assertEqual([k for k in sorted(known) if "`%s`" % k not in page], [])
        self.assertEqual([k for k in NEEDS.KINDS if "`%s`" % k not in page], [])
        self.assertEqual([k for k in NEEDS.BASE if k != "leave" and "`%s`" % k not in page], [])


class Command(unittest.TestCase):
    """The program as people and apps call it."""

    def test_selftest(self):
        r = cli("selftest")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("selftest ok v" + earmark.VERSION, r.stdout)

    def test_only_the_fixes(self):
        f = S.write(at("loud.wav"), S.put((0, S.still(3)), (3, S.voice(6))))
        r = cli(f, "--fixes", "--for", "take").stdout.splitlines()
        self.assertEqual(r[1], "FIX")
        self.assertTrue(all(q[0].isdigit() for q in r[2:]), r)
        self.assertEqual(cli(f, "--fixes", "--for", "study").stdout.count("\n"), 1)

    def test_json_and_strict(self):
        f = S.write(at("quiet.wav"), S.gain(S.voice(10), 0), S.voice(10) * 0)
        r = cli(f, "--json", "--for", "take")
        self.assertEqual(json.loads(r.stdout)["fix"][0]["id"], "one_side")
        self.assertEqual((r.returncode, cli(f, "--strict").returncode, cli(f, "--strict", "--ignore", "one_side,late_start,silent_end").returncode), (0, 3, 0))

    def test_many_files(self):
        d = at("takes")
        os.makedirs(d)
        for i in range(4):
            S.write(os.path.join(d, "line-%d.wav" % i), S.put((0, S.gain(S.voice(7, seed=i), -9 if i == 2 else 0)), (7, S.still(.3))))
        r = cli(d)
        self.assertIn("4 files, 1 to work on", r.stdout)
        self.assertIn("QUIETER THAN THE OTHER FILES", r.stdout)
        self.assertEqual(r.stdout, cli(d, "--fresh", EARMARK_HELPER="1").stdout)                     # several helpers at once say the same as one after the other
        rows = [json.loads(q) for q in cli(d, "--json").stdout.splitlines()]
        self.assertEqual([[q["id"] for q in R["fix"]] for R in rows], [[], [], ["odd_one"], []])

    def test_errors_are_sentences(self):
        for a, word in ((["nowhere.wav"], "not found"), ([SCRIPT], "not a sound or video file"), ([at("x"), "--for"], "wants a value"), ([SCRIPT, "--ss", "soon"], "minutes:seconds"), ([os.path.join(ROOT, "docs", "map.png")], "still picture")):
            r = cli(*a)
            self.assertEqual(r.returncode, 1)
            self.assertIn(word, r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_the_single_measurements_keep_their_keys(self):
        """Programs read these. A key may be added, none may go."""
        song, take = S.write(at("k1.wav"), S.tune(10)), S.write(at("k2.wav"), S.voice(10))
        with open(at("k.srt"), "w") as fh:
            fh.write("1\n00:00:00,200 --> 00:00:02,000\none\n\n2\n00:00:03,000 --> 00:00:05,000\ntwo\n\n3\n00:00:06,000 --> 00:00:08,000\nthree\n")
        for a, keys in ((("check", song), "file dur audio flags hear_at image"), (("ab", take, song), "a b b_minus_a flags"), (("captions", take, at("k.srt")), "cues speech_segments dur noise_floor_db silence_under_db last_cue_end cues_over_silence "
                        "speech_without_caption cue_lag_median_ms flags"), (("beats", song), "bpm pulse period first strength duration cuts soft_cuts")):
            r = cli(*a)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual([k for k in keys.split() if k not in json.loads(r.stdout)], [], a[0])

    def test_a_copy_inside_an_app_works_alone(self):
        d = at("app")
        os.makedirs(d)
        r = cli("bundle", d, "--no-names")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sorted(os.listdir(os.path.join(d, "earmark"))), sorted(["LICENSES.md", "__init__.py", "earmark.py", "listen.py", "needs.py", "view.html", "view.py", "voice.npz"] + [q for q in os.listdir(os.path.join(d, "earmark")) if q == "__pycache__"]))
        r = subprocess.run([sys.executable, "-c", "import earmark, sys; r = earmark.review(sys.argv[1]); print(r['voice'] is not None, earmark.__version__)", S.write(at("app.wav"), S.voice(8))],
                           capture_output=True, encoding="utf-8", cwd=d)
        self.assertEqual(r.stdout.split(), ["True", earmark.VERSION], r.stderr)
        r = subprocess.run([sys.executable, "-I", os.path.join(d, "earmark", "earmark.py"), at("app.wav"), "--fixes", "--view=" + at("app.html")], capture_output=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertGreater(os.path.getsize(at("app.html")), 60000)


class Repository(unittest.TestCase):
    def test_one_version_everywhere(self):
        with open(os.path.join(ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["version"], earmark.VERSION)
        with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as fh:
            self.assertIn("## " + earmark.VERSION, fh.read())

    def test_the_website_is_built_from_its_pages(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "site", "build.py"), "--check"], capture_output=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_links_inside_the_repository_lead_somewhere(self):
        import glob
        import re
        for page in [os.path.join(ROOT, q) for q in ("README.md", "CONTRIBUTING.md", "SECURITY.md")] + glob.glob(os.path.join(SKILL, "**", "*.md"), recursive=True):
            with open(page, encoding="utf-8") as fh:
                for to in re.findall(r"""(?:\]\(|src="|srcset=")(?!http|#|mailto)([^)#"]+)""", fh.read()):
                    self.assertTrue(os.path.exists(os.path.join(os.path.dirname(page), to)), (page, to))
        for page in glob.glob(os.path.join(ROOT, "docs", "**", "index.html"), recursive=True):                       # files of the website
            with open(page, encoding="utf-8") as fh:
                for to in re.findall(r"""(?:src|srcset|href|"media":|"src":)=?"(?!https?:|#|data:)([^"#{]+)""", fh.read()):
                    self.assertTrue(os.path.exists(os.path.join(os.path.dirname(page), to)), (page, to[:80]))

    def test_the_skill_page_is_short_and_points_at_real_files(self):
        import re
        with open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8") as fh:
            page = fh.read()
        self.assertLess(len(page), 8000)
        self.assertLessEqual(len(re.search(r'description: "(.*?)"\n', page).group(1)), 1024)
        for p in re.findall(r"`(references/[\w.]+)`", page):
            self.assertTrue(os.path.isfile(os.path.join(SKILL, p)), p)


if __name__ == "__main__":
    unittest.main()
