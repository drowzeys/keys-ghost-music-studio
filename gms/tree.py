"""The song multiverse: nodes are takes, the Ghost stands on one of them, the path from the root to the Ghost is the
active timeline. Ported from Ghost Machine Studio's gma/multiverse/tree.py (MIT, keys Ghost Machine Studio): the same
rules (rounds of lettered options ahead of the Ghost, choose / goto, every road not taken kept and dimmed, one JSON
file a project, atomic writes), with a film's clip replaced by a song take and its full state.

    <root>/<project>/tree.json
    <root>/<project>/chat.json                    the conversation with the Ghost
    <root>/<project>/nodes/<node>/take.mp3 | take.flac | score.abc | cover.png

The root is the brief (no audio): the person's idea. Its first round of options are the first takes. A node:
    id, parent, children, depth, letter, round, label (what changed, in a few words), change (the kind of change:
    first | seed | style | instruments | lyrics | score | tempo | key | ending | continue | cover | remix)
    spec: the take's full state, enough to make it again: caption, lyrics, instrumental, style {...},
          instruments {...}, score (ABC to follow, or ""), abc (write a score first), seed, duration, bpm, keyscale,
          timesignature, retake {node, seconds} (keep the first seconds of another take), inputs [upload ids]
    status: planned | queued | running | done | failed | stopped
    ace: the ACE Music song id; plan (ACE's plan: bpm, key, metre, duration, language); abc_final (its score)
    files, timings {first_audio_s, total_s, audio_s}, error, favourite, hidden, taken
"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

LETTERS = "ABCDEFGH"
STATUSES = ("planned", "queued", "running", "done", "failed", "stopped")
ID = re.compile(r"^[a-z0-9]{4,24}$")


class TreeError(ValueError):
    """A request that does not fit the tree (no such node, an option that is not ahead of the Ghost, ...)."""


def new_id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:10]


def node(parent: dict | None, plan: dict, **more) -> dict:
    return {"id": new_id("n"), "parent": parent["id"] if parent else None, "children": [],
            "depth": parent["depth"] + 1 if parent else 0, "letter": None, "round": 0,
            "label": str(plan.get("label") or "")[:120], "change": str(plan.get("change") or "")[:20],
            "why": str(plan.get("why") or "")[:300], "spec": copy.deepcopy(plan.get("spec") or {}),
            "status": "planned", "taken": False, "ace": None, "plan": None, "abc_final": None, "files": {},
            "timings": {}, "progress": None, "error": None, "favourite": False, "hidden": False,
            "created": time.time(), "updated": time.time(), **more}


class Tree:
    """One project's tree. Every change goes through a method here, so the rules live in one place."""

    def __init__(self, data: dict) -> None:
        self.data = data

    @classmethod
    def new(cls, idea: str, title: str | None = None) -> "Tree":
        idea = re.sub(r"\s+", " ", str(idea or "")).strip()
        if not idea:
            raise TreeError("a song needs an idea")
        root = node(None, {"label": "The brief", "change": "brief"}, taken=True)
        root["status"] = "done"
        now = time.time()
        return cls({"id": new_id("p"), "title": (title or idea)[:80], "idea": idea[:600], "created": now, "updated": now,
                    "root": root["id"], "ghost": root["id"], "nodes": {root["id"]: root},
                    "brief": {"style": {}, "instruments": {}, "lyrics": "", "lyrics_mode": None, "style_mode": None,
                              "instrumental": False, "inputs": [], "score": ""},
                    "history": [{"at": now, "action": "start", "node": root["id"]}]})

    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def ghost(self) -> str:
        return self.data["ghost"]

    def get(self, nid: str) -> dict:
        found = self.data["nodes"].get(nid)
        if found is None:
            raise TreeError(f"no take {nid!r} in this song")
        return found

    def parent(self, nid: str) -> dict | None:
        p = self.get(nid)["parent"]
        return self.get(p) if p else None

    def path_to(self, nid: str) -> list[str]:
        out, at = [], self.get(nid)
        while at is not None:
            out.append(at["id"])
            at = self.get(at["parent"]) if at["parent"] else None
        return out[::-1]

    def active_path(self) -> list[str]:
        return self.path_to(self.ghost)

    def round_of(self, nid: str) -> int:
        return max((self.get(c)["round"] for c in self.get(nid)["children"]), default=0)

    def options(self, nid: str | None = None, every_round: bool = False) -> list[dict]:
        at = self.get(nid or self.ghost)
        newest = self.round_of(at["id"])
        kids = [self.get(c) for c in at["children"]]
        return kids if every_round else [k for k in kids if k["round"] == newest]

    def states(self) -> dict[str, str]:
        active = set(self.active_path())
        ahead = {o["id"] for o in self.options()}
        return {nid: ("ghost" if nid == self.ghost else "active" if nid in active else "option" if nid in ahead else "dimmed")
                for nid in self.data["nodes"]}

    def takes(self) -> list[dict]:
        return [n for n in self.data["nodes"].values() if n["parent"]]

    def touch(self, action: str, nid: str, **more) -> None:
        now = time.time()
        self.data["updated"] = now
        self.data["history"].append({"at": now, "action": action, "node": nid, **more})
        del self.data["history"][:-500]

    def add_options(self, nid: str, plans: list[dict], same_round: bool = False) -> list[dict]:
        at = self.get(nid)
        newest = self.round_of(nid)
        rnd = newest if (same_round and newest) else newest + 1
        used = {self.get(c)["letter"] for c in at["children"] if self.get(c)["round"] == rnd}
        added = []
        for plan in plans:
            letter = next((x for x in LETTERS if x not in used), None)
            if letter is None:
                break
            used.add(letter)
            one = node(at, plan, letter=letter, round=rnd)
            self.data["nodes"][one["id"]] = one
            at["children"].append(one["id"])
            added.append(one)
        self.touch("options", nid, round=rnd, added=[a["id"] for a in added])
        return added

    def choose(self, nid: str) -> dict:
        one = self.get(nid)
        if one["parent"] is None:
            raise TreeError("the brief is not a take; go back to it instead")
        one["taken"] = True
        one["hidden"] = False
        self.data["ghost"] = nid
        self.touch("choose", nid)
        return one

    def goto(self, nid: str) -> dict:
        one = self.get(nid)
        if not one["taken"]:
            raise TreeError("that take was never picked; pick it instead")
        self.data["ghost"] = nid
        self.touch("goto", nid)
        return one

    def set(self, nid: str, **fields) -> dict:
        one = self.get(nid)
        if "status" in fields and fields["status"] not in STATUSES:
            raise TreeError(f"no status {fields['status']!r}")
        one.update(fields)
        one["updated"] = time.time()
        self.data["updated"] = one["updated"]
        return one

    def snapshot(self) -> dict:
        return {**self.data, "active": self.active_path(), "states": self.states(),
                "ahead": [o["id"] for o in self.options()]}


class Store:
    """The projects on disk, one folder each; writes are atomic (a temp file renamed over tree.json)."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.cache: dict[str, Tree] = {}

    def folder(self, pid: str) -> Path:
        if not ID.match(pid or ""):
            raise TreeError("no such song")
        return self.root / pid

    def node_folder(self, pid: str, nid: str) -> Path:
        if not ID.match(nid or ""):
            raise TreeError("no such take")
        path = self.folder(pid) / "nodes" / nid
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save(self, tree: Tree) -> None:
        with self.lock:
            folder = self.folder(tree.id)
            folder.mkdir(parents=True, exist_ok=True)
            tmp = folder / f".tree.{os.getpid()}.{threading.get_ident()}.tmp"
            tmp.write_text(json.dumps(tree.data, indent=1))
            os.replace(tmp, folder / "tree.json")
            self.cache[tree.id] = tree

    def load(self, pid: str) -> Tree:
        with self.lock:
            if pid in self.cache:
                return self.cache[pid]
            path = self.folder(pid) / "tree.json"
            if not path.is_file():
                raise TreeError("no such song")
            tree = Tree(json.loads(path.read_text()))
            self.cache[pid] = tree
            return tree

    def chat(self, pid: str) -> list[dict]:
        path = self.folder(pid) / "chat.json"
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            return []

    def save_chat(self, pid: str, lines: list[dict]) -> None:
        with self.lock:
            folder = self.folder(pid)
            folder.mkdir(parents=True, exist_ok=True)
            tmp = folder / f".chat.{os.getpid()}.{threading.get_ident()}.tmp"
            tmp.write_text(json.dumps(lines[-400:], indent=1))
            os.replace(tmp, folder / "chat.json")

    def list(self) -> list[dict]:
        out = []
        for path in self.root.glob("*/tree.json"):
            try:
                tree = self.load(path.parent.name)
            except (TreeError, ValueError, OSError):
                continue
            out.append({"id": tree.id, "title": tree.data["title"], "idea": tree.data["idea"], "updated": tree.data["updated"],
                        "takes": len(tree.takes()), "depth": tree.get(tree.ghost)["depth"]})
        return sorted(out, key=lambda p: -p["updated"])
