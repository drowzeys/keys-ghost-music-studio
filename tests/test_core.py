"""Unit tests without models: the tree rules, spec -> ACE request mapping, branches, MIDI -> ABC, uploads."""

import asyncio
from pathlib import Path

import pytest

from gms import catalog
from gms.inputs import InputError, Inputs, midi_to_abc
from gms.service import Studio, abc_with_tempo, chorus_replaced, retag, song_request
from gms.tree import Store, Tree, TreeError

FIX = Path(__file__).parent / "fixtures"


def test_tree_rounds_choose_goto(tmp_path):
    t = Tree.new("a song about rain")
    a, b = t.add_options(t.ghost, [{"label": "one"}, {"label": "two"}])
    assert [a["letter"], b["letter"]] == ["A", "B"]
    t.choose(b["id"])
    assert t.ghost == b["id"] and t.states()[a["id"]] == "dimmed"
    with pytest.raises(TreeError):
        t.goto(a["id"])  # never picked
    t.goto(t.data["root"])
    assert t.active_path() == [t.data["root"]]
    c = t.add_options(t.data["root"], [{"label": "three"}], same_round=True)[0]
    assert c["letter"] == "C"
    s = Store(tmp_path)
    s.save(t)
    s.cache.clear()
    assert s.load(t.id).data["nodes"][c["id"]]["label"] == "three"


def test_song_request_hard_and_hint():
    spec = {"style": {"genre": "synthwave", "mood": "euphoric", "bpm": 118, "keyscale": "A minor", "timesignature": 4,
                      "duration": 90, "vocal": "female vocal", "language": "English"},
            "instruments": {"picked": ["analog synth lead"], "exclude": ["drums & percussion"]},
            "lyrics": "[Verse]\nla", "seed": 5}
    r = song_request(spec)
    assert r["bpm"] == 118 and r["keyscale"] == "A minor" and r["timesignature"] == 4 and r["duration"] == 90
    assert "no drums or percussion" in r["caption"] and "Synthwave" in r["caption"] and "sung in English" in r["caption"]
    assert r["lyrics"].startswith("[Verse]")
    r = song_request({**spec, "instrumental": True})
    assert "[Intro - Analog Synth Lead, No Drums]" in r["lyrics"]  # an arranged structure with no sung lines
    r = song_request({**spec, "score": "X:1\nK:C\nC|"})
    assert r["score"] and r["abc"] is True


def test_lyrics_helpers():
    lyr = "[Verse 1 - Synths]\na\nb\n\n[Chorus - Full Band]\nold\nold2\n\n[Bridge]\nc"
    new = chorus_replaced(lyr, "new one\nnew two")
    assert "old" not in new and "new one" in new and "[Bridge]" in new
    assert retag(lyr, "String Quartet").count("- String Quartet]") == 3
    assert "Q:1/4=140" in abc_with_tempo("X:1\nQ:1/4=100\nK:C\nC|", 140)


def test_midi_to_abc():
    r = midi_to_abc(FIX / "original-melody.mid")
    assert r["bpm"] == 96 and r["key"] == "Am" and r["bars"] == 16 and r["timesignature"] == 4
    assert r["abc"].splitlines()[5] == "K:Am" and '"Am"A4 c4 e6 d2' in r["abc"]


def test_uploads_are_checked(tmp_path):
    ins = Inputs(tmp_path)
    with pytest.raises(InputError):
        ins.save("evil.exe", b"MZ")
    with pytest.raises(InputError):
        ins.save("empty.mp3", b"")
    info = ins.save("../../etc/x.mid", (FIX / "original-melody.mid").read_bytes())
    assert info["kind"] == "midi" and (tmp_path / info["id"] / "score.abc").is_file()
    assert info["name"] == "x.mid"
    info = ins.save("clip.mp4", (FIX / "original-melody.mp4").read_bytes())
    assert info["extracted_from_video"] and 39 < info["seconds"] < 43 and info["key_estimate"] == "A minor"


def test_branch_specs(tmp_path):
    st = Studio(tmp_path)
    tree = st.create("a test")
    parent = tree.add_options(tree.ghost, [{"label": "A", "spec": {"style": {"genre": "pop", "bpm": 100}, "lyrics": "[Chorus - Band]\nhey",
                                                                   "instruments": {}, "seed": 1}}])[0]
    parent.update(status="done", abc_final="X:1\nQ:1/4=100\nK:C\nC|", ace="x" * 32, timings={"audio_s": 60})
    s = st.direction_spec(tree, parent["id"], {"kind": "instruments", "instruments": ["string quartet"]}, 9)
    assert s["score"].startswith("X:1") and "[Chorus - String Quartet]" in s["lyrics"] and s["seed"] == 9
    s = st.direction_spec(tree, parent["id"], {"kind": "tempo", "bpm": 130}, 9)
    assert s["bpm"] == 130 and "Q:1/4=130" in s["score"]
    s = st.direction_spec(tree, parent["id"], {"kind": "key", "keyscale": "E major"}, 9)
    assert s["keyscale"] == "E major" and not s["score"]
    s = st.direction_spec(tree, parent["id"], {"kind": "ending"}, 9)
    assert s["retake"]["seconds"] == 36.0


@pytest.mark.parametrize("seconds", [60, 240, 600])
def test_shared_mp3_under_5mb(tmp_path, seconds):
    """Every shared song file stays under 5 MB, cover and tags included (a 60 s, a 4 min and a 10 min song)."""
    import subprocess
    from gms.covers import embed
    wav = tmp_path / "song.flac"
    # broadband stereo noise with a tone: the hardest kind of audio for the encoder's size
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"anoisesrc=d={seconds}:c=pink:r=48000:a=0.3",
                    "-f", "lavfi", "-i", f"sine=f=440:d={seconds}:r=48000", "-filter_complex", "[0][1]amix=2,aformat=channel_layouts=stereo",
                    str(wav)], check=True)
    cover = tmp_path / "cover.png"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1024x1024", "-frames:v", "1", str(cover)], check=True)
    info = embed(wav, cover, tmp_path / "out.mp3", "Test")
    assert info["bytes"] < 5_000_000, info
    assert (tmp_path / "out.mp3").stat().st_size < 5_000_000
    if seconds <= 240:
        assert info["channels"] == 2 and info["kbps"] >= 128


def test_magenta_gate_refuses_instead_of_oom(tmp_path, monkeypatch):
    """12-12 incident: Live and a jam started together beside ACE and the brain. The gate admits one Magenta process at
    a time, and only with room for its measured peak; otherwise it says why (and never starts into an OOM)."""
    from gms import live as L

    class FakeAce:
        def __init__(self, busy):
            self.busy = busy

        async def info(self):
            return {"readiness": "ready", "busy": self.busy, "queued": []}

    class FakeStudio:
        def __init__(self, busy):
            self.ace = FakeAce(busy)

    class FakeCovers:
        state = {"busy": False}

    monkeypatch.setattr(L.subprocess, "run", lambda *a, **k: None)  # no eviction, no ace.sh in the test
    real_sleep = asyncio.sleep
    monkeypatch.setattr(L.asyncio, "sleep", lambda *_a, **_k: real_sleep(0))

    class NoHttp:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **k): return None
    monkeypatch.setattr(L.httpx, "AsyncClient", NoHttp)

    # plenty of room: admitted, and a second Magenta job is refused while the first holds the gate
    monkeypatch.setattr(L, "meminfo", lambda: {"MemFree": 60.0, "MemAvailable": 80.0})
    gate = L.MRTGate(FakeStudio(False), FakeCovers())
    asyncio.run(gate.acquire("a jam"))
    with pytest.raises(TreeError, match="busy"):
        asyncio.run(gate.acquire("Live mode"))
    asyncio.run(gate.release())
    # short of memory while ACE is making a song: refused with the reason, gate free again
    monkeypatch.setattr(L, "meminfo", lambda: {"MemFree": 10.0, "MemAvailable": 30.0})
    gate = L.MRTGate(FakeStudio(True), FakeCovers())
    with pytest.raises(TreeError, match="not enough memory"):
        asyncio.run(gate.acquire("Live mode"))
    assert gate.owner is None
    # Ming drawing: refused
    busy = FakeCovers(); busy.state = {"busy": True}
    gate = L.MRTGate(FakeStudio(False), busy)
    with pytest.raises(TreeError, match="Ming"):
        asyncio.run(gate.acquire("a jam"))
