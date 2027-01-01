"""Does earmark say the right thing about files with a known answer? Run: python -m unittest discover tests

Needs numpy and ffmpeg. Every sound is made from formulas in sounds.py. Takes about three minutes."""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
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


class Repair(unittest.TestCase):
    """A repaired copy: what was wrong is gone, the rest is as it was, and picture, sound and captions are still together."""

    def sound(self, path):
        m = earmark.part("listen")
        m.FFMPEG = earmark.ffmpeg()
        return m.decode(path, S.SR, 2)

    def go(self, name, x, right=None, music=None, **own):
        f = S.write(at(name), x, right)
        R = earmark.review(f, own, music=music)
        return R, earmark.repair(f, R, music=music)

    def test_holes_go_and_everything_stays_together(self):
        said, click = S.voice(14, seed=3), .8 * np.sin(2 * np.pi * 3000 * np.arange(int(.02 * S.SR)) / S.SR)
        x = np.r_[S.still(1.4), said[:int(5.2 * S.SR)], S.still(2.6), said[int(5.2 * S.SR):]]
        for t in (4, 12, 14):                         # a click on every cut of the picture
            x[int(t * S.SR):int(t * S.SR) + len(click)] = click
        f = S.film(earmark.tool("ffmpeg"), at("holes.mp4"), S.write(at("holes.wav"), x), [4, 12, 14], 18, black=(6.8, 8.6))
        with open(at("holes.srt"), "w", encoding="utf-8") as fh:
            fh.write("1\n00:00:02,000 --> 00:00:04,000\none\n\n2\n00:00:07,000 --> 00:00:08,500\nin the hole\n\n3\n00:00:12,000 --> 00:00:14,000\ntwo\n")
        with open(f, "rb") as fh:
            before = fh.read()
        R = earmark.review(f, {"for": "short"})
        self.assertTrue({"dead_air", "late_start", "black"} <= set(ids(R)), ids(R))
        q = earmark.repair(f, R)
        N = q["now"]
        self.assertEqual(q["file"], at("holes-repaired.mp4"))
        self.assertFalse({"dead_air", "late_start", "black", "loudness", "peak"} & set(ids(N)), ids(N))
        self.assertEqual(N["since"]["new"], [])
        gone = [[e["from"], e["to"]] for e in q["done"] if e["do"] == "cut"]
        new = lambda t: earmark.part("repair").moved(t, gone)
        self.assertAlmostEqual(N["dur"], new(R["dur"]), delta=.06)
        for old, now in zip((4, 12, 14), N["picture"]["at"]):
            self.assertAlmostEqual(now, new(old), delta=.05)
            i, k = int((new(old) - .2) * S.SR), np.arange(len(click)) / S.SR
            y = np.abs(np.convolve(self.sound(q["file"])[i:i + int(.5 * S.SR), 0], np.exp(2j * np.pi * 3000 * k), "valid"))
            self.assertAlmostEqual((i + int(np.argmax(y))) / S.SR, new(old), delta=.015)
        with open(at("holes-repaired.srt"), encoding="utf-8") as fh:
            cues = earmark.cues_of(fh.read())
        self.assertEqual([c[2] for c in cues], ["one", "two"])
        self.assertAlmostEqual(cues[1][0], new(12), delta=.002)
        with open(f, "rb") as fh:
            self.assertEqual(fh.read(), before, "the old file was touched")
        self.assertIn("a cut is here now", json.dumps(N["your_ear"]))

    def test_a_clean_file_is_left_alone(self):
        x = S.gain(S.voice(14), 4)
        f = S.write(at("clean.wav"), x)
        R = earmark.review(f, {"for": "take"})
        self.assertEqual(ids(R), [])
        q = earmark.repair(f, R)
        self.assertEqual((q["file"], q["done"], q["left"]), (None, [], []))
        self.assertFalse(os.path.exists(at("clean-repaired.wav")))

    def test_two_levels_and_the_loudness(self):
        v = S.voice(40, pause=.5)
        R, q = self.go("levels.wav", v * 10 ** (-7 * (np.arange(len(v)) > 20 * S.SR) / 20), **{"for": "podcast", "end": None})
        self.assertEqual(ids(R), ["two_levels", "loudness"])
        self.assertEqual(ids(q["now"]), [])
        self.assertAlmostEqual(q["now"]["sound"]["lufs"], -16, delta=.5)
        self.assertLess(q["now"]["sound"]["true_peak_db"], -1)
        raised = [e for e in q["done"] if e["do"] == "gain"]
        self.assertTrue(raised and all(e["from"] > 19 and 5 < e["db"] < 9 for e in raised), raised)

    def test_a_cut_in_the_music_stays_in_step(self):
        """Voice and music stop for 2.4 s. What goes is a whole number of beats, so the beat runs on as if nothing had been there."""
        x = S.gain(S.tune(24, 100), -16) + S.voice(24, seed=5)
        x[int(9.6 * S.SR):int(12 * S.SR)] = 0
        R, q = self.go("step.wav", x, **{"for": "short", "loudness": None, "end": None})
        self.assertIn("dead_air", ids(R))
        gone = sum(e["to"] - e["from"] for e in q["done"] if e["do"] == "cut")
        self.assertAlmostEqual(gone / .6, round(gone / .6), delta=.02)                              # a beat lasts 0.6 s
        y, n = self.sound(q["file"])[:, 0], int(1.2 * S.SR)
        y = np.fft.irfft(np.fft.rfft(y) * (np.fft.rfftfreq(len(y), 1 / S.SR) < 90), len(y))        # under the voice: the kick, on every second beat

        def kick(first):
            """In which eighth of two beats the kick falls, counted from this sample."""
            two = np.abs(y[first:first + 7 * n].reshape(7, n)).mean(0)
            return int(np.argmax([two[i * n // 8:i * n // 8 + n // 16].mean() for i in range(8)]))
        self.assertEqual(kick(0), 0)
        self.assertIn(kick(int(round((12 - gone) * S.SR))), (0, 4))                                # where the music comes back: on a beat, not between two
        self.assertNotIn("dead_air", ids(q["now"]))
        self.assertTrue(q["now"]["pulse"]["steady"])
        self.assertAlmostEqual(q["now"]["pulse"]["bpm"], 100, delta=.5)

    def test_a_knock_is_pressed_and_many_peaks_keep_the_file_quiet(self):
        v = S.gain(S.voice(16), -18)
        knock = v.copy()
        knock[int(8.05 * S.SR):int(8.05 * S.SR) + 40] = .95                                        # once, on the microphone
        R, q = self.go("knock.wav", knock, **{"for": "podcast", "end": None, "line": None})
        self.assertEqual(ids(R), ["peak", "loudness"])
        self.assertEqual(ids(q["now"]), [])
        self.assertAlmostEqual(q["now"]["sound"]["lufs"], -16, delta=.6)
        ticks = v.copy()
        for t in np.arange(.3, 15.5, .5):                                                          # all the way, as from a metronome
            ticks[int(t * S.SR):int(t * S.SR) + 40] = .95
        R, q = self.go("ticks.wav", ticks, **{"for": "podcast", "end": None, "line": None})
        level = next(e for e in q["done"] if e["do"] == "level")
        self.assertGreater(level["short_db"], 3)
        self.assertIn("the peaks stand too high", level["say"])
        self.assertIn("its peaks stand so far over the rest", next(x["why"] for x in q["left"] if x["id"] == "loudness"))
        self.assertLess(q["now"]["sound"]["true_peak_db"], -1)
        y, between = self.sound(q["file"])[:, 0], slice(int(4.4 * S.SR), int(4.75 * S.SR))         # the voice came up as far as the ticks allow
        self.assertAlmostEqual(20 * np.log10(np.abs(y[between]).mean() / np.abs(ticks[between]).mean()), 7, delta=1.5)

    def test_hum_and_noise(self):
        v, tall = S.voice(20), lambda y: np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(y, 1024)[::512] * np.hanning(1024), axis=1))
        for name, more, kind, least in (("rep-hum.wav", S.hum(20, -46, 49.9), "hum", .002), ("rep-noise.wav", S.noise(20, -40), "noise", .01)):
            R, q = self.go(name, v + more, **{"for": "take", "end": None})
            self.assertEqual(ids(R), [kind])
            self.assertEqual(ids(q["now"]), [], name)
            y = self.sound(q["file"])[:len(v), 0]
            V, Y, calm = tall(v[:len(y)]), tall(y), np.abs(np.lib.stride_tricks.sliding_window_view(v[:len(y)], 1024)[::512]).max(1) < 1e-4
            self.assertLess((Y[calm] ** 2).sum(), .15 * (tall((v + more)[:len(y)])[calm] ** 2).sum(), "between the words " + name)
            self.assertLess(((Y - V)[~calm] ** 2).sum(), least * (V[~calm] ** 2).sum(), "the voice is not what it was " + name)

    def test_the_echo_of_a_room_is_left_to_a_person(self):
        v, r = S.voice(20), np.random.default_rng(4)
        tail = r.standard_normal(int(.5 * S.SR)) * 10 ** (-3 * np.arange(int(.5 * S.SR)) / (.5 * S.SR))
        x = v + S.level(np.convolve(v, tail)[:len(v)], -30)
        m = dict(E=types.SimpleNamespace(**vars(earmark)), f=S.write(at("echo.wav"), x), sr=24000)
        earmark.part("listen").FFMPEG = earmark.ffmpeg()
        R = earmark.review(m["f"], {"for": "take"})
        R["fix"], R["voice"]["under"] = [dict(id="noise", at=None, what="NOISE", do="")], dict(kind="noise", under_db=14)
        plan = earmark.plan(m["f"], R)
        self.assertEqual([q["id"] for q in plan["left"]], ["noise"])
        self.assertIn("echo of a room", plan["left"][0]["why"])

    def test_sides(self):
        v = S.voice(10)
        R, q = self.go("rep-left.wav", v, v * 0, **{"for": "take"})
        self.assertIn("one_side", ids(R))
        y = self.sound(q["file"])
        self.assertLess(np.abs(y[:, 0] - y[:, 1]).max(), .001)
        self.assertNotIn("one_side", ids(q["now"]))
        R, q = self.go("rep-phase.wav", v, -v, **{"for": "take"})
        self.assertIn("cancels", ids(R))
        self.assertNotIn("cancels", ids(q["now"]))

    def test_a_loop(self):
        R, q = self.go("rep-loop.wav", S.tune(4 * 2.4 + .7), **{"for": "loop"})
        self.assertEqual(ids(R), ["join"])
        self.assertAlmostEqual(q["now"]["dur"], 9.6, delta=.02)
        self.assertEqual(ids(q["now"]), [])

    def test_the_music_as_a_file_of_its_own(self):
        """One sentence drowns. The music file is louder than in the film, starts somewhere else and has less bass there."""
        talk, song = S.voice(40, pause=.6), S.tune(60)
        bed = S.gain(song[int(7.3 * S.SR):][:len(talk)], -14)
        bed = bed - .4 * np.convolve(bed, np.ones(60) / 60, "same")
        a, b = earmark.review(S.write(at("rep-even.wav"), talk + bed), {"for": "short", "loudness": None})["voice"]["phrases"][3]
        t = np.arange(len(bed)) / S.SR
        up = bed * 10 ** (14 * np.clip(np.minimum(t - a + .3, b + .3 - t) / .2, 0, 1) / 20)
        f, music = S.write(at("rep-swell.wav"), talk + up), S.write(at("rep-song.wav"), S.gain(song, 6))
        own = {"for": "short", "loudness": None, "line": None}
        R = earmark.review(f, own, music=music)
        over = {q[0]: q[2] for q in R["voice"]["over"]}
        self.assertGreater(len(over), 12)
        high = lambda z: np.fft.irfft(np.fft.rfft(z) * (np.fft.rfftfreq(len(z), 1 / S.SR) > 120), len(z))                 # without the lowest notes, as it is measured
        for p, q, db in R["voice"]["over"]:           # as it is: both are known here
            v, m = high(talk[int(p * S.SR):int(q * S.SR)]), high(up[int(p * S.SR):int(q * S.SR)])
            v = np.array([(z ** 2).mean() for z in np.array_split(v, max(1, len(v) // 441))])
            self.assertAlmostEqual(db, 10 * np.log10(v[v > v.max() * .01].mean() / (m ** 2).mean()), delta=3, msg=(p, q))
        fault = [q for q in R["fix"] if q["id"] == "music_loud"]
        self.assertEqual(len(fault), 1, over)
        self.assertEqual(len(fault[0]["spots"]), 1, over)
        self.assertTrue(fault[0]["spots"][0][0] < a + .1 and fault[0]["spots"][0][1] > b - .2, (fault, a, b))
        self.assertGreater(np.median(list(over.values())) - min(over.values()), 9)
        q = earmark.repair(f, R, music=music)
        self.assertEqual(ids(q["now"]), [])
        y, i, j = self.sound(q["file"])[:, 0], int(a * S.SR), int(b * S.SR)
        low = lambda z: np.fft.irfft(np.fft.rfft(z) * (np.abs(np.fft.rfftfreq(len(z), 1 / S.SR) - 310) < 190), len(z))[i:j]                       # where both are strong
        voice, left = np.linalg.lstsq(np.stack([low(talk), low(up)], 1), low(y[:len(talk)]), rcond=None)[0]
        self.assertAlmostEqual(20 * np.log10(voice), 0, delta=.5)                                  # the voice is as loud as it was
        self.assertAlmostEqual(20 * np.log10(abs(left)), q["done"][0]["db"], delta=2)
        i = int((q["done"][0]["from"] - .5) * S.SR)
        self.assertLess(np.abs(y[:i] - (talk + up)[:i]).max(), .002, "something changed where nothing was wrong")

    def test_another_song_is_refused(self):
        f = S.write(at("rep-over.wav"), S.voice(20) + S.gain(S.tune(20), -16))
        with self.assertRaises(earmark.Stop) as e:
            earmark.review(f, {"for": "short"}, music=S.write(at("rep-other.wav"), S.tune(30, 127, minor=False, seed=9)))
        self.assertIn("is not the music in this film", str(e.exception))

    def test_nothing_is_written_over(self):
        x = S.put((3, S.voice(8)), (14, S.voice(8, seed=2)), (26, S.still(1)))
        f = S.write(at("keep.wav"), x)
        with open(at("keep-repaired.wav"), "w") as fh:
            fh.write("mine")
        first = cli(f, "--repair", "--fixes")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("REPAIRED " + at("keep-repaired-2.wav"), first.stdout)
        with open(at("keep-repaired.wav")) as fh:
            self.assertEqual(fh.read(), "mine")
        r = cli(f, "--repair=" + at("keep-repaired.wav"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("is there already", r.stderr)
        for _ in (1, 2):                              # its own earlier copy is replaced
            self.assertEqual(cli(f, "--repair=" + at("keep-own.wav")).returncode, 0)
        r = cli(f, "--repair=" + at("keep.txt"))
        self.assertIn("can be written as .mp3", r.stderr)

    def test_what_it_leaves_has_a_reason(self):
        f = S.film(earmark.tool("ffmpeg"), at("rep-still.mp4"), S.write(at("rep-still.wav"), S.gain(S.voice(16), 3)), [3], 16, still_from=8)
        own = {"for": "short", "still": 3, "loudness": None, "start": None, "end": None, "ignore": ["cut_off"]}
        r = cli(f, "--config", json.dumps(own), "--repair")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("REPAIRED nothing, no file is written", r.stdout)
        self.assertIn("1 PICTURE STANDS STILL", r.stdout)
        self.assertIn("  Not repaired: it needs another picture or movement.", r.stdout)
        self.assertFalse(os.path.exists(at("rep-still-repaired.mp4")))

    def test_a_plan_for_an_editing_program(self):
        x = S.put((3, S.voice(8)), (14, S.voice(8, seed=2)), (26, S.still(1)))
        f = S.write(at("plan.wav"), x)
        r = cli(f, "--plan", "--json", "--for", "podcast")
        plan = json.loads(r.stdout)["plan"]
        cuts = [e for e in plan["edits"] if e["do"] == "cut"]
        self.assertEqual(sorted(q for e in cuts for q in e["for"]), ["dead_air", "late_start"])
        self.assertTrue(all(0 <= e["from"] < e["to"] <= 27 and e["say"] for e in cuts))
        self.assertEqual([p for p in os.listdir(WORK) if p.startswith("plan-repaired")], [])
        self.assertIn("nothing is written", cli(f, "--plan").stdout)

    def test_a_folder(self):
        d = at("rep-folder")
        os.makedirs(d)
        for i in range(3):
            S.write(os.path.join(d, "part%d.wav" % i), S.gain(S.voice(10, seed=20 + i), -9 * (i == 1)))
        S.write(os.path.join(d, "part3.wav"), S.put((3, S.voice(8)), (14, S.voice(8, seed=2)), (26, S.still(1))))
        r = cli(d, "--repair", "--for", "take", "--json", "--strict")
        rows = {q["file"]: q for q in map(json.loads, r.stdout.splitlines())}
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sorted(p for p in os.listdir(d) if "repaired" in p), ["part1-repaired.wav", "part3-repaired.wav"])
        self.assertEqual(rows["part1.wav"]["fix"][-1]["id"], "odd_one")
        self.assertAlmostEqual(rows["part1.wav"]["repair"]["now"]["sound"]["lufs"], rows["part0.wav"]["sound"]["lufs"], delta=1.5)
        self.assertFalse([k for q in rows.values() for k in list(q) + list((q.get("repair") or {}).get("now", {})) if k[0] == "_"])
        r = cli(d, "--repair=" + at("rep-out") + "/", "--for", "take")
        self.assertIn("4 files, 2 repaired, nothing left to do", r.stdout)                         # the repaired copies in there are not taken for new files
        self.assertEqual(len(os.listdir(at("rep-out"))), 2)

    def test_the_view_after_a_repair_holds_both(self):
        f = S.write(at("both.wav"), S.put((3, S.voice(8)), (14, S.voice(8, seed=2)), (26, S.still(1))))
        r = cli(f, "--repair", "--json", "--view=" + at("both.html"))
        self.assertEqual(r.returncode, 0, r.stderr)
        R = json.loads(r.stdout)
        with open(at("both.html"), encoding="utf-8") as fh:
            takes = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', fh.read(), re.S).group(1))["takes"]
        self.assertEqual([t["name"] for t in takes], ["before", "now"])
        self.assertEqual([len(t["faults"]) for t in takes], [len(R["fix"]), len(R["repair"]["now"]["fix"])])
        self.assertLess(takes[1]["dur"], takes[0]["dur"] - 3)
        hidden = lambda q: [k for k, v in q.items() if k[0] == "_"] + [x for v in q.values() if isinstance(v, dict) for x in hidden(v)]
        self.assertEqual(hidden(R), [])

    def test_captions_move_along(self):
        m, cuts = earmark.part("repair"), [[2, 5]]
        for name, old, new in (("c.srt", "7\r\n00:00:01,000 --> 00:00:03,000\r\nHi\r\n\r\n8\r\n00:00:03,000 --> 00:00:04,500\r\ngone\r\n\r\n9\r\n01:00:06,500 --> 01:00:07,000\r\nBye\r\n",
                                "1\r\n00:00:01,000 --> 00:00:02,000\r\nHi\r\n\r\n2\r\n01:00:03,500 --> 01:00:04,000\r\nBye\r\n"),
                               ("c.vtt", "WEBVTT\n\nNOTE hi\n\n00:06.000 --> 00:07.250 align:start\nBye\n", "WEBVTT\n\nNOTE hi\n\n00:03.000 --> 00:04.250 align:start\nBye\n")):
            with open(at(name), "w", encoding="utf-8", newline="") as fh:
                fh.write(old)
            with open(m.captions(at(name), at("moved-" + name), cuts), encoding="utf-8", newline="") as fh:
                self.assertEqual(fh.read(), new)

    def test_frames_a_second_as_they_are_meant(self):
        m = earmark.part("repair")
        whole = m.streams
        try:
            for says, clock, means in ((29.87, 30, 30), (29.97, 29.97, 30000 / 1001), (20.6, 30, 30), (30, 120, 30), (25, 50, 25), (27.3, 1000, 30), (15, 15, 15), (23.98, 23.98, 24000 / 1001), (0, 0, 30)):
                m.streams = lambda E, f: dict(clock=clock)
                self.assertAlmostEqual(m.rate_of(None, None, {"fps": says}), means, places=3, msg=(says, clock))
        finally:
            m.streams = whole


class Make(unittest.TestCase):
    """A mix from its parts, and the shots that go with it."""

    @classmethod
    def setUpClass(cls):
        cls.talk, cls.song = S.voice(30, pause=.6), S.tune(45)
        cls.voice, cls.music = S.write(at("mk-voice.wav"), cls.talk, channels=1), S.write(at("mk-song.wav"), cls.song)
        cls.said = earmark.review(cls.voice, {"for": "take"})["voice"]["phrases"]

    def heard(self, f, sr=S.SR):
        return np.frombuffer(subprocess.run([earmark.ffmpeg(), "-v", "error", "-i", f, "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"], capture_output=True).stdout, np.float32)

    def test_the_voice_stands_over_the_music_as_asked(self):
        before = open(self.voice, "rb").read()
        q = earmark.mix(self.voice, self.music, settings={"for": "short"})
        self.assertTrue(q["file"].endswith("mk-voice-mixed.wav") and os.path.isfile(q["file"]), q["file"])
        self.assertEqual(open(self.voice, "rb").read(), before)
        N = q["now"]
        over = [d for *_, d in N["voice"]["over"]]    # measured afterwards, with the music file laid under the finished mix
        self.assertGreater(len(over), 5)
        self.assertAlmostEqual(float(np.median(over)), 17, delta=1.5, msg=over)
        self.assertTrue(all(14 <= d <= 21 for d in over), over)
        self.assertAlmostEqual(N["sound"]["lufs"], -14, delta=.6)
        self.assertLessEqual(N["sound"]["true_peak_db"], -1)
        self.assertEqual(ids(N), [], earmark.report(N))
        self.assertEqual([e["do"] for e in q["done"]][0], "bed")
        again = earmark.mix(self.voice, self.music, settings={"for": "short"}, under=22)           # its own file from before may go, nobody else's
        self.assertEqual(again["file"], q["file"])
        self.assertAlmostEqual(float(np.median([d for *_, d in again["now"]["voice"]["over"]])), 22, delta=1.5)
        with open(q["file"], "wb") as fh:
            fh.write(b"somebody else wrote this")
        self.assertTrue(earmark.mix(self.voice, self.music, settings={"for": "short"})["file"].endswith("mk-voice-mixed-2.wav"))

    def test_a_sentence_that_would_drown_gets_a_dip(self):
        a, b = self.said[3]
        t = np.arange(len(self.song)) / S.SR
        swell = self.song * 10 ** (12 * np.clip(np.minimum(t - a + .3, b + .3 - t) / .2, 0, 1) / 20)
        q = earmark.mix(self.voice, S.write(at("mk-swell.wav"), swell), to=at("mk-dip.wav"), settings={"for": "short"})
        dips = [e for e in q["done"] if e["do"] == "dip"]
        self.assertEqual([[e["from"], e["to"]] for e in dips], [[a, b]], q["done"])
        self.assertAlmostEqual(dips[0]["db"], -12, delta=3)
        self.assertGreaterEqual(min(d for *_, d in q["now"]["voice"]["over"]), 14, q["now"]["voice"]["over"])
        self.assertNotIn("music_loud", ids(q["now"]))

    def test_the_music_comes_up_in_a_pause_and_leaves_by_a_fade(self):
        talk = S.put((0, S.voice(12)), (16, S.voice(12, seed=2)))
        v = S.write(at("mk-pause.wav"), talk, channels=1)
        q = earmark.mix(v, self.music, settings={"for": "short"}, up=9)
        said = earmark.review(v, {"for": "take"})["voice"]["phrases"]
        gap = max(zip(said, said[1:]), key=lambda z: z[1][0] - z[0][1])
        lift = next(e for e in q["done"] if e["do"] == "lift")
        self.assertEqual(lift["db"], 9)
        self.assertTrue(any(a > gap[0][1] and b < gap[1][0] for a, b in lift["where"]), (lift, gap))
        line = lambda t: float(np.interp(t, [p[0] for p in q["curve"]], [p[1] for p in q["curve"]]))
        low = line(said[1][0] + .2)
        self.assertAlmostEqual(line((gap[0][1] + gap[1][0]) / 2) - low, 9, delta=.2)
        self.assertAlmostEqual(line(gap[1][0] - .04), line(gap[1][0] + 1), delta=.2)               # down again before the next word, not on it
        fade = next(e for e in q["done"] if e["do"] == "fade")
        self.assertAlmostEqual(fade["to"], q["length"], delta=.05)
        self.assertGreater(fade["from"], said[-1][1])
        x = self.heard(q["file"])
        rms = lambda z: 10 * np.log10((z ** 2).mean() + 1e-12)
        self.assertLess(rms(x[-S.SR // 20:]), rms(x[int((fade["from"] - .5) * S.SR):int(fade["from"] * S.SR)]) - 25)

    def test_a_loop_goes_round_on_the_beat(self):
        bar = 4 * 60 / 100
        loop = S.write(at("mk-loop.wav"), S.tune(4 * bar + .3)[:int((4 * bar + .3) * S.SR)])         # four bars and a little more: the join is at the bar, not at the end of the file
        q = earmark.mix(self.voice, loop, to=at("mk-looped.wav"), settings={"for": "short"}, loop=True)
        self.assertGreaterEqual(next(e for e in q["done"] if e["do"] == "loop")["times"], 3)
        pulse = q["now"]["pulse"]
        self.assertTrue(pulse and pulse["steady"], pulse)
        self.assertAlmostEqual(pulse["bpm"], 100, delta=1.5)
        short = earmark.mix(self.voice, loop, write=False, settings={"for": "short"})
        self.assertIn("--loop", short["note"])
        self.assertLess(short["done"][0]["to"], 11)
        B = earmark.part("build")
        E = types.SimpleNamespace(**vars(earmark))
        for f in (loop, S.write(at("mk-pad.wav"), S.noise(5, -30))):                                # with a beat, and without one: the end melts into the start
            T = B.Tape(E, f, 22050, 2, 21, 1.5, True)
            whole = T.cut(0, len(T))
            self.assertEqual(len(whole), 21 * 22050)
            self.assertTrue(np.allclose(np.concatenate([T.cut(i, i + 7001) for i in range(0, len(T), 7001)]), whole, atol=1e-6))
            if f == loop:                             # it comes round after four bars exactly
                self.assertAlmostEqual(T.step / 22050, 4 * bar, delta=.03)
            else:
                level = [10 * np.log10((z ** 2).mean() + 1e-12) for z in np.array_split(whole[:, 0], 84)]
                self.assertTrue(T.melt and max(level) - min(level) < 3, level)

    def test_a_film_keeps_its_picture(self):
        f = S.film(earmark.ffmpeg(), at("mk-film.mp4"), self.voice, [4, 9.5, 15], 20)
        q = earmark.mix(f, self.music, settings={"for": "short"})
        self.assertTrue(q["file"].endswith("mk-film-mixed.mp4"))
        old, new = earmark.probe(f), earmark.probe(q["file"])
        self.assertEqual((new["w"], new["h"], new["fps"], new["codec"]), (old["w"], old["h"], old["fps"], old["codec"]))
        self.assertAlmostEqual(new["dur"], old["dur"], delta=.1)
        self.assertEqual(q["now"]["picture"]["at"], earmark.review(f, {"for": "short"})["picture"]["at"])
        self.assertTrue(q["now"]["music"] and q["now"]["voice"])
        silent = S.film(earmark.ffmpeg(), at("mk-silent.mp4"), None, [3], 8)
        q = earmark.mix(silent, self.music, settings={"for": "short"})
        self.assertAlmostEqual(q["now"]["sound"]["lufs"], -14, delta=.6)
        self.assertFalse(q["now"]["voice"])

    def test_an_effect_sits_at_its_second(self):
        t = np.arange(int(.3 * S.SR)) / S.SR
        ding = S.write(at("mk-ding.wav"), np.sin(2 * np.pi * 3000 * t) * np.exp(-t * 12) * .5)
        q = earmark.mix(self.voice, None, [(ding, 5.0, None), (ding, 12.25, -20)], to=at("mk-fx.wav"), settings={"for": "short"})
        self.assertEqual([e["at"] for e in q["done"] if e["do"] == "effect"], [5.0, 12.25])
        x, plain = self.heard(q["file"], 48000), self.heard(self.voice, 48000)

        def tone(z, at_s):                            # how much of the sound around 3000 Hz is there, in a tenth of a second
            z = z[int(at_s * 48000):int(at_s * 48000) + 4800]
            f = np.abs(np.fft.rfft(z * np.hanning(len(z)))) ** 2
            return 10 * np.log10(f[295:306].sum() / (f.sum() + 1e-12) + 1e-9)
        self.assertGreater(tone(x, 5.0), tone(plain, 5.0) + 10)
        self.assertGreater(tone(x, 12.25), tone(plain, 12.25) + 3)
        self.assertAlmostEqual(tone(x, 4.8), tone(plain, 4.8), delta=2)
        self.assertAlmostEqual(tone(x, 5.5), tone(plain, 5.5), delta=2)

    def test_a_plan_writes_nothing(self):
        here = set(os.listdir(WORK))
        q = earmark.mix(self.voice, self.music, write=False, settings={"for": "podcast"})
        self.assertIsNone(q["file"])
        self.assertEqual(set(os.listdir(WORK)), here)
        self.assertEqual((q["for"], q["done"][-1]["lufs"]), ("podcast", -16))
        self.assertTrue(len(q["curve"]) >= 2 and all(a <= b for (a, _), (b, _) in zip(q["curve"], q["curve"][1:])), q["curve"])
        r = cli("mix", self.voice, self.music, "--plan", "--json", "--for", "short")
        self.assertEqual(r.returncode, 0, r.stderr)
        j = json.loads(r.stdout)
        self.assertEqual(sorted(j), ["curve", "done", "file", "for", "length", "need", "over"])
        self.assertEqual(set(os.listdir(WORK)), here)
        self.assertIn("MIX PLAN", cli("mix", self.voice, self.music, "--plan").stdout)

    def test_what_cannot_be_mixed_is_said(self):
        both = S.write(at("mk-both.wav"), self.talk + S.gain(self.song[:len(self.talk)], -12))
        for a, word in ((("mix", both, self.music), "music in it already"), (("mix", self.voice, self.music, "--under", "3"), "6 to 40"), (("mix", self.voice, "--sfx", self.music + "@99"), "after the end"),
                        (("mix", self.voice, self.music, "--to", at("x.txt")), "not as .txt"), (("mix", self.voice, at("nothing.wav")), "not found"), (("mix", self.voice, self.music, "--music-from", "80"), "cannot start")):
            r = cli(*a)
            self.assertEqual(r.returncode, 1, a)
            self.assertIn(word, r.stderr)
            self.assertNotIn("Traceback", r.stderr)

    def test_a_shot_for_every_sentence_and_on_the_beat(self):
        q = earmark.shots(self.voice, self.music, settings={"for": "short"})
        cuts = [s["from"] for s in q["shots"][1:]]
        self.assertAlmostEqual(q["bpm"], 100, delta=1.5)
        for a, _ in self.said:                        # a cut shortly before every sentence, or on the beat just before it
            if a > 1:
                self.assertTrue(any(-.62 <= c - a <= .06 for c in cuts), (a, cuts))
        beats = np.arange(0, 60, .6)
        for s in q["shots"][1:]:
            if s.get("on_beat"):
                self.assertLess(np.abs(beats - s["from"]).min(), .06, s)
        self.assertGreater(q["on_beat"][0], q["on_beat"][1] // 2)
        self.assertTrue(all(.55 <= s["s"] <= 3.5 + .5 for s in q["shots"]), [s["s"] for s in q["shots"]])
        self.assertEqual([s["from"] for s in q["shots"]][1:], [s["to"] for s in q["shots"]][:-1])
        self.assertEqual((q["shots"][0]["from"], q["shots"][-1]["to"]), (0, q["dur"]))

    def test_shots_without_music_go_by_the_sentences(self):
        with open(at("mk-voice.srt"), "w", encoding="utf-8") as fh:
            for i, (a, b) in enumerate(self.said):
                fh.write("%d\n00:00:%06.3f --> 00:00:%06.3f\nline %d here\n\n" % (i + 1, a, b, i + 1))
        q = earmark.shots(self.voice, settings={"for": "short"}, longest=2.5, fps=30)
        self.assertIsNone(q["bpm"])
        self.assertNotIn("on_beat", q["shots"][1])
        starts = [s["from"] for s in q["shots"] if s["why"].startswith("sentence")]
        self.assertGreater(len(starts), len(self.said) - 3)
        for c in starts:
            self.assertAlmostEqual(min(abs(a - .1 - c) for a, _ in self.said), 0, delta=.02)
        self.assertTrue(all(s["s"] <= 2.55 for s in q["shots"]), [s["s"] for s in q["shots"]])
        self.assertTrue(all(abs(s["from"] * 30 - round(s["from"] * 30)) < 1e-3 and s["frames"][0] == round(s["from"] * 30) for s in q["shots"]))
        self.assertIn("line 2 here", " ".join(s.get("says", "") for s in q["shots"]))
        os.remove(at("mk-voice.srt"))
        r = cli("shots", self.voice, self.music)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"SHOTS mk-voice.wav \+ mk-song.wav  0:3\d\.\d  \d+ shots, \d\.\d s on average, \d+ of \d+ cuts on a beat \(100 BPM\)")
        self.assertEqual(json.loads(cli("shots", self.voice, self.music, "--json").stdout)["shots"], earmark.shots(self.voice, self.music)["shots"])


class Serve(unittest.TestCase):
    """earmark as a tool server for programs that speak the Model Context Protocol."""

    META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"}, "io.modelcontextprotocol/clientCapabilities": {}}

    @classmethod
    def setUpClass(cls):
        cls.voice = S.write(at("sv-voice.wav"), S.voice(14), channels=1)

    def talk(self, *lines):
        sent = "".join((q if isinstance(q, str) else json.dumps(q)) + "\n" for q in lines)
        r = subprocess.run([sys.executable, "-I", SCRIPT, "mcp"], input=sent.encode(), capture_output=True, env=os.environ)
        self.assertEqual(r.returncode, 0, r.stderr.decode())
        return [json.loads(q) for q in r.stdout.decode("utf-8").splitlines()]         # every line it writes is a message, or this fails

    def ask(self, id, method, new=False, **p):
        return dict(jsonrpc="2.0", id=id, method=method, params=dict(p, **({"_meta": self.META} if new else {})))

    def test_the_old_way_with_a_handshake(self):
        out = self.talk(self.ask(1, "initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "test", "version": "1"}), dict(jsonrpc="2.0", method="notifications/initialized"),
                        self.ask(2, "tools/list"), self.ask(3, "ping"), self.ask(4, "tools/call", name="listen", arguments={"file": self.voice, "purpose": "podcast"}),
                        self.ask(5, "initialize", protocolVersion="1999-01-01", capabilities={}, clientInfo={"name": "test", "version": "1"}))
        self.assertEqual([q["id"] for q in out], [1, 2, 3, 4, 5])                      # the notification gets no answer
        self.assertEqual((out[0]["result"]["protocolVersion"], out[0]["result"]["serverInfo"]["name"], out[0]["result"]["serverInfo"]["version"]), ("2025-06-18", "earmark", earmark.VERSION))
        self.assertIn("tools", out[0]["result"]["capabilities"])
        names = [t["name"] for t in out[1]["result"]["tools"]]
        self.assertTrue({"listen", "plan_repair", "repair", "mix", "shots", "check_script", "write_captions", "check_captions", "view"} <= set(names), names)
        for t in out[1]["result"]["tools"]:
            self.assertRegex(t["name"], r"^[A-Za-z0-9_.-]{1,64}$")
            self.assertEqual(t["inputSchema"]["type"], "object")
            self.assertTrue(set(t["inputSchema"]["required"]) <= set(t["inputSchema"]["properties"]) and len(t["description"]) > 60, t["name"])
        self.assertNotIn("resultType", out[1]["result"])                               # a client of the old kind gets what it knows
        self.assertEqual(out[2]["result"], {})
        heard = out[3]["result"]
        self.assertFalse(heard["isError"])
        self.assertTrue(heard["content"][0]["text"].startswith("EARMARK sv-voice.wav") and "Checked as podcast" in heard["content"][0]["text"], heard["content"][0]["text"][:200])
        self.assertEqual(heard["structuredContent"]["file"], "sv-voice.wav")
        self.assertIn("loudness", [q["id"] for q in heard["structuredContent"]["fix"]])
        self.assertEqual(out[4]["result"]["protocolVersion"], "2025-11-25")             # a version it does not know: its newest of the old kind

    def test_the_new_way_without_one(self):
        old = dict(self.META, **{"io.modelcontextprotocol/protocolVersion": "2031-01-01"})
        out = self.talk(self.ask("a", "server/discover", True), self.ask("b", "tools/list", True), self.ask("c", "tools/call", True, name="shots", arguments={"voice": self.voice, "fps": 25}),
                        dict(jsonrpc="2.0", id="d", method="tools/list", params={"_meta": old}), self.ask("e", "tools/call", True, name="mix", arguments={"voice": self.voice, "plan_only": True}))
        found = out[0]["result"]
        self.assertEqual((found["resultType"], found["supportedVersions"][0], found["cacheScope"]), ("complete", "2026-07-28", "public"))
        self.assertEqual(found["_meta"]["io.modelcontextprotocol/serverInfo"]["name"], "earmark")
        self.assertTrue("tools" in found["capabilities"] and found["ttlMs"] > 0 and "2025-11-25" in found["supportedVersions"])
        self.assertEqual((out[1]["result"]["resultType"], out[1]["result"]["cacheScope"]), ("complete", "public"))
        shots = out[2]["result"]
        self.assertEqual((shots["resultType"], shots["isError"]), ("complete", False))
        self.assertTrue(shots["content"][0]["text"].startswith("SHOTS sv-voice.wav") and shots["structuredContent"]["shots"][0]["frames"][0] == 0)
        self.assertNotIn("ttlMs", shots)
        self.assertEqual((out[3]["error"]["code"], out[3]["error"]["data"]["requested"]), (-32022, "2031-01-01"))
        self.assertIn("2026-07-28", out[3]["error"]["data"]["supported"])
        self.assertIn("MIX PLAN", out[4]["result"]["content"][0]["text"])
        self.assertIsNone(out[4]["result"]["structuredContent"]["file"])

    def test_what_a_tool_cannot_do_is_an_answer(self):
        out = self.talk(self.ask(1, "tools/call", name="listen", arguments={"file": at("nothing.wav")}), self.ask(2, "tools/call", name="listen", arguments={"path": self.voice}),
                        self.ask(3, "tools/call", name="erase_everything", arguments={}), self.ask(4, "resources/list"), "this is no JSON", dict(jsonrpc="2.0", id=6),
                        self.ask(7, "tools/call", name="mix", arguments={"voice": self.voice, "under": 2}), self.ask(8, "ping"))
        self.assertEqual(len(out), 8)
        self.assertTrue(out[0]["result"]["isError"] and "not found" in out[0]["result"]["content"][0]["text"])
        self.assertTrue(out[1]["result"]["isError"] and "needs file" in out[1]["result"]["content"][0]["text"])
        self.assertEqual([q["error"]["code"] for q in (out[2], out[3], out[4], out[5])], [-32602, -32601, -32700, -32600])
        self.assertTrue(out[6]["result"]["isError"] and "6 to 40" in out[6]["result"]["content"][0]["text"])
        self.assertEqual(out[7]["result"], {})                                          # and it goes on after every one of them


class Words(unittest.TestCase):
    """A script against what was heard, words laid onto a voice, and captions moved onto it."""

    @classmethod
    def setUpClass(cls):
        cls.voice = S.write(at("wd-voice.wav"), S.voice(30, pause=.7), channels=1)
        cls.talk = earmark.review(cls.voice, {"for": "take"})["voice"]["phrases"]
        cls.m, cls.E = earmark.part("words"), types.SimpleNamespace(**vars(earmark))

    def parts(self, script, heard):
        rows = [[i * .4, i * .4 + .3, w] for i, w in enumerate(self.m.words_of(heard))]
        q = self.m.compare(self.E, script, rows)
        return [(x["id"], x["script"], x["heard"]) for x in q["fix"]], q

    def test_the_same_words_in_other_letters(self):
        for a, b in (("Ee reel lo manam oka chinna tip chuddam. Mee clinic lo missed calls enni?", "\u0c08 \u0c30\u0c40\u0c32\u0c4d \u0c32\u0c4b \u0c2e\u0c28\u0c02 \u0c12\u0c15 \u0c1a\u0c3f\u0c28\u0c4d\u0c28 \u0c1f\u0c3f\u0c2a\u0c4d \u0c1a\u0c42\u0c26\u0c4d\u0c26\u0c3e\u0c02. \u0c2e\u0c40 \u0c15\u0c4d\u0c32\u0c3f\u0c28\u0c3f\u0c15\u0c4d \u0c32\u0c4b \u0c2e\u0c3f\u0c38\u0c4d\u0c21\u0c4d \u0c15\u0c3e\u0c32\u0c4d\u0c38\u0c4d \u0c0e\u0c28\u0c4d\u0c28\u0c3f?"),
                     ("Aaj hum ek asaan tareeka dekhenge, har dukaan ke liye.", "\u0906\u091c \u0939\u092e \u090f\u0915 \u0906\u0938\u093e\u0928 \u0924\u0930\u0940\u0915\u093e \u0926\u0947\u0916\u0947\u0902\u0917\u0947, \u0939\u0930 \u0926\u0941\u0915\u093e\u0928 \u0915\u0947 \u0932\u093f\u090f\u0964"),
                     ("We open at NINE, every day!", "we open at nine every day")):
            fix, q = self.parts(a, b)
            self.assertEqual((fix, q["share"]), ([], 1.0), (a, b))

    def test_missing_added_and_other_words(self):
        fix, q = self.parts("We open at nine. We close at six. Come by.", "We open at nine. Come by.")
        self.assertEqual(fix, [("word_missing", "We close at six", "")])
        self.assertAlmostEqual(q["fix"][0]["at"], 1.5, delta=.3)
        self.assertEqual(self.parts("Call us today and get a free demo.", "Call us today and get a really free demo")[0], [("word_added", "", "really")])
        self.assertEqual(self.parts("He sat in the car.", "He sat on the car")[0], [("word_other", "in", "on")])
        self.assertEqual(self.parts("Bring your own lunch tomorrow.", "Bring your own dinner tomorrow.")[0], [("word_other", "lunch", "dinner")])
        fix, q = self.parts("It costs four hundred ninety nine rupees a month.", "It costs 499 rupees a month.")
        self.assertEqual(fix, [])                     # digits and words for a number cannot be told apart: left out, and said so
        self.assertIn("numbers written in digits", self.m.told(self.E, q))

    def test_every_word_lands_on_its_sentence(self):
        """As many sentences in the script as the voice says: every one begins where the voice begins it."""
        script = " ".join(("one two three four five six seven eight nine ten eleven twelve".split() * 9)[k] + ("." if k % 6 == 5 else "") for k in range(6 * len(self.talk)))
        q = earmark.words(self.voice, script)
        self.assertEqual(len(q["words"]), 6 * len(self.talk))
        for k, (a, b) in enumerate(self.talk):
            self.assertAlmostEqual(q["words"][6 * k][0], a, delta=.08)
            self.assertAlmostEqual(q["words"][6 * k + 5][1], b, delta=.08)
        self.assertTrue(all(a < b for a, b, _ in q["words"]) and all(p[1] <= n[0] + 1e-6 for p, n in zip(q["words"], q["words"][1:])))
        self.assertTrue(all(any(c - .01 <= a and b <= d + .01 for c, d in self.talk) for a, b, _ in q["words"]), q["words"])       # no word across a pause
        long = earmark.words(self.voice, script * 5)
        self.assertIn("more than anybody says", long["note"])

    def test_captions_from_a_script(self):
        script = at("wd-script.txt")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("This is a line. " * len(self.talk))
        srt = at("wd-made.srt")
        self.assertEqual(earmark.words(self.voice, script, write=srt)["written"], srt)
        cues = earmark.cues_of(open(srt, encoding="utf-8").read())
        self.assertEqual(len(cues), len(self.talk))
        for (a, b, text), (c, d) in zip(cues, self.talk):
            self.assertEqual(text, "This is a line")
            self.assertTrue(abs(a - c) < .08 and abs(b - d) < .08, (a, b, c, d))
        self.assertEqual([q["id"] for q in earmark.captions(self.voice, srt)[0]["fix"]], [])
        r = cli("words", self.voice, "--script", script, "--write", srt)
        self.assertEqual(r.returncode, 1)             # nothing is written over
        self.assertIn("nothing is written over", r.stderr)
        made = at("wd-made.json")
        self.assertEqual(cli("words", self.voice, "--script", script, "--write", made).returncode, 0)
        rows = json.load(open(made, encoding="utf-8"))
        self.assertEqual((len(rows), sorted(rows[0])), (4 * len(self.talk), ["end", "start", "word"]))
        self.assertEqual(len(earmark.transcript(self.voice, 30, made)), len(rows))      # and it is read again as a transcript

    def test_late_captions_are_moved_back(self):
        lines = [[a, b, "a short line of text"] for a, b in self.talk]
        for late in (.62, -.5):
            f = self.m.written(at("wd-late%g.srt" % late), [[max(0, a + late), b + late, t] for a, b, t in lines])
            q = earmark.captions(self.voice, f, True)[0]
            self.assertIn("captions_off", [x["id"] for x in q["fix"]])
            self.assertAlmostEqual(q["offset_ms"], 1000 * late, delta=40)
            self.assertTrue(q["repaired"].endswith("-retimed.srt") and os.path.isfile(f))
            self.assertEqual(q["now"], [])
            new = earmark.cues_of(open(q["repaired"], encoding="utf-8").read())
            self.assertEqual([t for *_, t in new], [t for *_, t in lines])
            for (a, b, _), (c, d, _) in zip(new, lines):
                self.assertAlmostEqual(a, c, delta=.06)
            again = earmark.captions(self.voice, f, True)[0]["repaired"]
            self.assertEqual(again, q["repaired"])    # its own file from before is written again, under the same name

    def test_lines_with_a_fault_of_their_own(self):
        lines = [[a, b, "a short line of text"] for a, b in self.talk]
        gap = max(zip(self.talk, self.talk[1:]), key=lambda z: z[1][0] - z[0][1])
        lines[2][1] = lines[2][0] + .15               # it flashes by
        gone = lines.pop(4)                           # a sentence without a line
        lines = sorted(lines + [[29.0, 31.5, "Follow for more"]])
        f = self.m.written(at("wd-odd.vtt"), lines)
        q = earmark.captions(self.voice, f, at("wd-odd-new.vtt"))[0]
        found = {x["id"]: x for x in q["fix"]}
        self.assertTrue({"caption_fast", "speech_bare", "caption_late_end"} <= set(found), (q["fix"], gap))
        self.assertNotIn("captions_off", found)
        self.assertTrue(any(abs(a - gone[0]) < .2 for a, _ in found["speech_bare"]["spots"]), (gone, found["speech_bare"]))
        self.assertNotIn("caption_fast", q["now"])
        self.assertTrue(open(q["repaired"], encoding="utf-8").read().startswith("WEBVTT\n\n"))
        r = cli("captions", self.voice, f, "--repair=" + at("wd-odd.vtt"))
        self.assertIn("nothing is written over", r.stderr)

    def test_what_cannot_be_read_is_said(self):
        for a, word in ((("words", self.voice, "--script", at("none.txt")), ""), (("words", self.voice, "--script", "a b c", "--heard", at("none.json")), "not found"),
                        (("words", self.voice, "--script", "hello there", "--write", at("x.doc")), ".srt, .vtt or .json"), (("words", S.write(at("wd-tune.wav"), S.tune(12)), "--script", "hello there"), "no voice found")):
            r = cli(*a)
            self.assertNotIn("Traceback", r.stderr)
            if word:
                self.assertEqual(r.returncode, 1, a)
                self.assertIn(word, r.stderr)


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

    def test_every_fault_of_words_and_captions_is_in_the_handbook(self):
        with open(os.path.join(SKILL, "scripts", "words.py"), encoding="utf-8") as fh:
            known = set(re.findall(r'"((?:word|captions?|speech)_[a-z_]+)"', fh.read()))
        with open(os.path.join(SKILL, "references", "make.md"), encoding="utf-8") as fh:
            page = fh.read()
        self.assertGreater(len(known), 8, known)
        self.assertEqual([q for q in known if "`%s`" % q not in page], [])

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
        self.assertEqual(sorted(os.listdir(os.path.join(d, "earmark"))), sorted(["LICENSES.md", "__init__.py", "build.py", "earmark.py", "listen.py", "needs.py", "repair.py", "serve.py", "view.html", "view.py", "voice.npz", "words.py"] + [q for q in os.listdir(os.path.join(d, "earmark")) if q == "__pycache__"]))
        code = "import earmark, sys; r = earmark.review(sys.argv[1]); print(r['voice'] is not None, earmark.__version__, len(earmark.plan(sys.argv[1], r)['edits']), callable(earmark.repair) and callable(earmark.view))"
        r = subprocess.run([sys.executable, "-c", code, S.write(at("app.wav"), S.put((3, S.voice(8))))], capture_output=True, encoding="utf-8", cwd=d)
        self.assertEqual(r.stdout.split(), ["True", earmark.VERSION, "1", "True"], r.stderr)
        code = "import earmark, sys; f = sys.argv[1]; print(earmark.mix(f, write=False)['file'], len(earmark.shots(f)['shots']) > 1, len(earmark.words(f, 'one two three')['words']))"
        r = subprocess.run([sys.executable, "-c", code, at("app.wav")], capture_output=True, encoding="utf-8", cwd=d)
        self.assertEqual(r.stdout.split(), ["None", "True", "3"], r.stderr)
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
