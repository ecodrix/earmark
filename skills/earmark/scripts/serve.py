"""earmark as a tool server for programs that speak the Model Context Protocol: Codex, Gemini CLI, Cursor, Claude Code and others start `earmark mcp` and call its
tools. Lines of JSON on stdin and stdout, nothing else, no network. Both ways of opening are answered: the old handshake (`initialize`, protocol versions up to
2025-11-25) and the new one without a handshake, where every request says its version (2026-07-28). Loaded by earmark.py, which hands itself over as E."""
import json
import os
import sys
import traceback

NOW = "2026-07-28"                                    # the version that needs no handshake
BEFORE = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")                               # the versions that open with `initialize`
VERSION_KEY, SERVER_KEY = "io.modelcontextprotocol/protocolVersion", "io.modelcontextprotocol/serverInfo"
PURPOSES = ["short", "video", "podcast", "audiobook", "tv", "tv-us", "song", "take", "loop", "sound", "study"]
ABOUT = ("earmark hears and watches sound and video files on this computer and answers in text: what to repair and at which second. Nothing is uploaded. "
         "Start with `listen`. Times are seconds from the start of the file. It measures and does not judge taste: the lines under YOUR EAR are the few seconds a "
         "person still has to hear. `repair` and `mix` write a new file next to the old one and never change or write over a file.")

FILE = lambda what: {"type": "string", "description": what + " Full path on this computer."}
FOR = {"type": "string", "enum": PURPOSES, "description": "What the file is for. It sets the rules: loudness, pauses, length. Left out, earmark guesses from the file."}
MUSIC = FILE("The music of this film as a file of its own, when there is one. Then the level under every sentence is measured and not estimated.")
WORDS = FILE("Captions (.srt, .vtt) or a transcript with times (.json). Then every fault names the sentence it sits in.")


def tool(name, title, about, props, need, writes=False):
    return dict(name=name, title=title, description=about, inputSchema=dict(type="object", properties=props, required=need, additionalProperties=False),
                annotations=dict(readOnlyHint=not writes, destructiveHint=False, idempotentHint=True, openWorldHint=False))


TOOLS = [
    tool("listen", "Listen to a file", "Reviews one sound or video file: loudness, peaks, dead air, music against voice, hum, noise, black and frozen pictures, cuts against beats, and the music "
         "as a story (beat, drop, key, chords, mood). Returns what to repair, worst first, each with its second and what to do, and where a person should listen.",
         dict(file=FILE("The sound or video file."), purpose=FOR, music=MUSIC, words=WORDS, full={"type": "boolean", "description": "Also the music bar by bar. Long."}), ["file"]),
    tool("plan_repair", "Plan a repair", "What a repair of the file would do, with seconds and dB, and what it would leave and why. Nothing is written. For a program that repairs on its own tracks.",
         dict(file=FILE("The sound or video file."), purpose=FOR, music=MUSIC), ["file"]),
    tool("repair", "Repair a file", "Writes a repaired copy next to the file and reviews it: holes cut out of picture and sound together, loudness and peaks set, quiet lines raised, hum and steady "
         "noise taken out. The old file stays. Returns what was done, what was left with the reason, and the review of the new file.",
         dict(file=FILE("The sound or video file."), to=FILE("Where the repaired file goes: a new file name, or a folder ending in a slash. Left out: next to the old file."), purpose=FOR, music=MUSIC), ["file"], True),
    tool("mix", "Mix a voice with music", "Lays music under a voice by one rule and writes the finished sound, or the film with its new sound: the voice stands 17 dB over the music, the music dips "
         "where a sentence would drown, comes up where nobody speaks and leaves by a fade. Loudness is set for the purpose. With plan_only nothing is written and the gain of the music "
         "comes back as a line of seconds and dB.",
         dict(voice=FILE("The voice alone, or a film with only a voice."), music=FILE("The music to lay under it."), to=FILE("Where the mix goes. Left out: next to the voice."), purpose=FOR,
              under={"type": "number", "description": "dB the voice stands over the music while somebody speaks. 17 when left out."},
              up={"type": "number", "description": "dB the music comes up where nobody speaks. 8 when left out."},
              loop={"type": "boolean", "description": "Play the music again from the top when it is shorter than the voice."},
              plan_only={"type": "boolean", "description": "Only say what the mix would do."}), ["voice"], True),
    tool("shots", "Plan the shots", "Where the cuts of a film go that is not made yet, from its voice and its music: a shot for every sentence, on the beat when one is near, on the big moment "
         "of the music, none longer than a viewer stays with. Returns every shot with its seconds, the reason and what is said in it.",
         dict(voice=FILE("The voice, a finished sound, or the music alone."), music=FILE("The music, when it is a file of its own."), words=WORDS, purpose=FOR,
              longest={"type": "number", "description": "Seconds a shot may last. 3.5 for a short, 6 for a longer video when left out."},
              fps={"type": "number", "description": "Frames a second. Then every cut sits on a frame."}), ["voice"]),
    tool("check_script", "Compare a script with what was said", "Compares a script with the transcript a speech-to-text program made of the voice: words that are missing, added or other, each with its second. "
         "Spelling, capitals and the letters a word is written in do not count, so Telugu or Hindi typed in English letters can be compared with the same words in their own script. "
         "earmark has no speech-to-text inside: make the transcript first, with word times.",
         dict(voice=FILE("The voice."), script={"type": "string", "description": "The script as text, or the full path of a file that holds it."},
              transcript=FILE("What was heard: JSON with a start, an end and a word, captions (.srt, .vtt), or plain text.")), ["voice", "script", "transcript"]),
    tool("write_captions", "Time a script on the voice", "Writes captions, or a list of word times, from the script and the voice alone, in any language, with no speech-to-text: words are shared out by their "
         "syllables and pinned to the pauses. Starts of lines are good to about a tenth of a second when the voice says what the script says.",
         dict(voice=FILE("The voice, without music."), script={"type": "string", "description": "The script as text, or the full path of a file that holds it."},
              to=FILE("The new file: .srt or .vtt for captions, .json for word times. It must not be there yet.")), ["voice", "script", "to"], True),
    tool("check_captions", "Check captions against the voice", "Says whether captions are early or late as a whole, and which lines have nobody speaking, flash by too fast, lie on top of each other or are missing. "
         "With repair a new caption file is written, moved onto the voice; the old one stays.",
         dict(voice=FILE("The voice without music, or the film when it has no music."), captions=FILE("The captions, .srt or .vtt."),
              repair={"type": "boolean", "description": "Write the lines again, on the voice."}, to=FILE("Where the new captions go. Left out: next to the old ones.")), ["voice", "captions"], True),
    tool("view", "Show a file as a page", "Writes the review of a file as one page that works like video editing software: player, picture, voice and music on tracks, a flag on every fault. "
         "Returns the path of the page, to open in a browser.",
         dict(file=FILE("The sound or video file."), to=FILE("Where the page goes: a .html name, or a folder ending in a slash. Left out: among earmark's own results."), purpose=FOR), ["file"], True),
]


def path(a, key, must=True):
    p = a.get(key)
    if not p:
        if must:
            raise ValueError("%s is missing" % key)
        return None
    return os.path.abspath(os.path.expanduser(p))


def call(E, name, a):
    """One tool: the text a person would read in a terminal, and the same as data."""
    own = lambda f: E.part("needs").settings(f, None, **{"for": a.get("purpose")})
    to = os.path.expanduser(a["to"]) if a.get("to") else None                                  # a folder keeps its slash at the end
    if name in ("listen", "plan_repair", "repair", "view"):
        f = path(a, "file")
        R = E.review(f, own(f), words=path(a, "words", False), music=path(a, "music", False))
        if name == "listen":
            return E.report(R, bool(a.get("full"))), {k: R[k] for k in ("file", "dur", "fix", "your_ear") if k in R}
        if name == "plan_repair":
            R["plan"] = E.plan(f, R, path(a, "music", False))
            return E.told(R), {k: v for k, v in R["plan"].items() if k[0] != "_"}
        if name == "repair":
            R["repair"] = q = E.repair(f, R, to, path(a, "music", False))
            return E.told(R), dict(file=q["file"], done=q["done"], left=q["left"], captions=q["captions"])
        page = E.view(f, R, to or True)
        return "VIEW " + page, dict(page=page)
    f = path(a, "voice")
    if name in ("check_script", "write_captions"):
        text = os.path.expanduser(a["script"])
        text = text if len(text) < 1000 and os.path.isfile(text) else a["script"]
        q = E.words(f, text, path(a, "transcript", False), to if name == "write_captions" else None)
        if name == "check_script":
            return E.part("words").told(E, q, ("the script", os.path.basename(a["transcript"]))), q
        return "\n".join(["WRITTEN %s, %d lines, %d words" % (q["written"], len(q["lines"]), len(q["words"]))] + (["NOTE " + q["note"]] if "note" in q else [])), {k: q[k] for k in ("written", "lines", "pace", "note") if k in q}
    if name == "check_captions":
        q = E.captions(f, path(a, "captions"), (to or True) if a.get("repair") else None)[0]
        rows = ["CAPTIONS %s  %d lines" % (os.path.basename(a["captions"]), q["cues"]), "FIX" if q["fix"] else "FIX nothing found"] + ["%d %s. %s." % (k + 1, x["what"], x["do"]) for k, x in enumerate(q["fix"])]
        rows += ["REPAIRED %s%s" % (q["repaired"], ", left: " + ", ".join(q["now"]) if q["now"] else "")] if q.get("repaired") else []
        return "\n".join(rows), {k: q[k] for k in ("cues", "fix", "offset_ms", "repaired", "now") if k in q}
    if name == "mix":
        how = {k: a[k] for k in ("under", "up") if a.get(k) is not None}
        q = E.mix(f, path(a, "music", False), (), to, own(f), not a.get("plan_only"), loop=bool(a.get("loop")), **how)
        return E.part("build").report(E, q), {k: q[k] for k in ("file", "done", "curve", "over", "length", "for") if k in q}
    if name == "shots":
        q = E.shots(f, path(a, "music", False), path(a, "words", False), own(f), longest=a.get("longest"), fps=a.get("fps"))
        return E.part("build").shot_list(E, q), q
    raise KeyError(name)


def answer(E, m, state):
    """The reply to one message, or None when it wants none."""
    if not isinstance(m, dict) or m.get("jsonrpc") != "2.0" or not isinstance(m.get("method"), str):
        return dict(jsonrpc="2.0", id=m.get("id") if isinstance(m, dict) else None, error=dict(code=-32600, message="Invalid request"))
    method, p, id = m["method"], m.get("params") or {}, m.get("id")
    if "id" not in m:                                 # a notification: nothing to say
        return None
    asked = (p.get("_meta") or {}).get(VERSION_KEY) if isinstance(p, dict) else None
    new = asked == NOW or method == "server/discover" and asked is None                         # the client opened without a handshake
    err = lambda code, text, data=None: dict(jsonrpc="2.0", id=id, error=dict(code=code, message=text, **({"data": data} if data else {})))
    ok = lambda r, kept=False: dict(jsonrpc="2.0", id=id, result=dict(dict(resultType="complete") if new else {}, **r, **(dict(ttlMs=3600000, cacheScope="public") if new and kept else {})))
    if asked is not None and asked != NOW and method != "initialize":
        return err(-32022, "Unsupported protocol version", dict(supported=[NOW, *BEFORE], requested=asked))
    me = dict(name="earmark", title="earmark", version=E.VERSION)
    if method == "server/discover":
        return ok(dict(supportedVersions=[NOW, *BEFORE], capabilities=dict(tools={}), instructions=ABOUT, _meta={SERVER_KEY: me}), True)
    if method == "initialize":
        state["version"] = p.get("protocolVersion") if p.get("protocolVersion") in BEFORE else BEFORE[0]
        return ok(dict(protocolVersion=state["version"], capabilities=dict(tools={}), serverInfo=me, instructions=ABOUT))
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok(dict(tools=TOOLS), True)
    if method == "tools/call":
        name, a = p.get("name"), p.get("arguments") or {}
        known = next((t for t in TOOLS if t["name"] == name), None)
        if not known:
            return err(-32602, "Unknown tool: %s" % name)
        if not isinstance(a, dict):
            return err(-32602, "arguments of %s must be an object" % name)
        bad = [k for k in a if k not in known["inputSchema"]["properties"]] or [k for k in known["inputSchema"]["required"] if not a.get(k)]
        try:                                          # what a tool cannot do is an answer, not a failure of the server: the program that asked can read it and try again
            if bad:
                raise ValueError("%s takes %s, and needs %s. Got: %s" % (name, ", ".join(known["inputSchema"]["properties"]), ", ".join(known["inputSchema"]["required"]), ", ".join(bad)))
            text, data = call(E, name, a)
            return ok(dict(content=[dict(type="text", text=text)], structuredContent=json.loads(json.dumps(data, default=float)), isError=False))
        except (E.Stop, ValueError, OSError) as e:
            return ok(dict(content=[dict(type="text", text="earmark: %s" % e)], isError=True))
        except Exception as e:                        # a fault of earmark itself: said in a sentence here, in full on stderr
            traceback.print_exc(file=sys.stderr)
            return ok(dict(content=[dict(type="text", text="earmark failed on this file (%s: %s). Run `earmark selftest` in a terminal to check the installation." % (type(e).__name__, e))], isError=True))
    return err(-32601, "Method not found: %s" % method)


def serve(E):
    """Reads requests line by line until the input closes."""
    inp, out, state = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb"), {}
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)      # no program started from here reads the requests away,
    os.dup2(2, 1)                                     # and whatever prints by mistake does not land between the answers
    sys.stdout = sys.stderr
    E.part("listen").FFMPEG = E.ffmpeg()
    for raw in inp:
        if not raw.strip():
            continue
        try:
            m = json.loads(raw.decode("utf-8"))
        except ValueError:
            reply = dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="Parse error"))
        else:
            reply = [q for q in (answer(E, one, state) for one in m) if q] if isinstance(m, list) and m else answer(E, m, state)
        if reply:
            out.write(json.dumps(reply, separators=(",", ":"), ensure_ascii=False).encode("utf-8") + b"\n")
            out.flush()
    return 0
