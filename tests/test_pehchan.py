"""Tests for Pehchan. Run: python -m unittest discover -s tests -v
Shared-mode tests use an in-memory FakeMeko implementing the same client
surface; the real local-Meko run is the committed results/ output.
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pehchan.data_gen import generate_stream
from pehchan.engine import Engine, local_score


def _tokens(text):
    return set(re.findall(r"[a-z0-9_=./-]+", text.lower()))


class FakeMeko:
    """Minimal in-memory stand-in with the MekoClient surface Engine uses."""

    def __init__(self, playbook_text=""):
        self.datapacks = {}
        self.memories = {}  # datapack_id -> list[dict]
        self.conversations = {}
        self.messages = []
        self.artifacts = []
        self.kb_chunks = [c.strip() for c in re.split(r"\n##\s+", playbook_text) if c.strip()]
        self.stats = {k: 0 for k in (
            "context_search", "memory_add", "knowledgebase_search",
            "knowledgebase_upload", "artifact_put", "conversation_create", "conversation_messages")}

    def ensure_datapack(self, name):
        if name not in self.datapacks:
            self.datapacks[name] = name
            self.memories[name] = []
        return {"datapack_id": name, "datapack_name": name}

    def create_conversation(self, datapack_id, agent_id):
        self.stats["conversation_create"] += 1
        cid = f"conv-{len(self.conversations)+1}-{agent_id}"
        self.conversations[cid] = (datapack_id, agent_id)
        return cid

    def add_conversation_message(self, conversation_id, agent_id, datapack_id, content, role="user"):
        self.stats["conversation_messages"] += 1
        self.messages.append((conversation_id, agent_id, content))
        return {}

    def memory_add(self, text, conversation_id, agent_id, datapack_id, metadata=None):
        self.stats["memory_add"] += 1
        mid = f"mem-{len(self.memories[datapack_id])+1}"
        self.memories[datapack_id].append({"id": mid, "text": text, "metadata": metadata or {}})
        return {"results": [{"id": mid}]}

    def _rank(self, items, query, text_key, limit):
        qt = _tokens(query)
        scored = []
        for it in items:
            toks = _tokens(it[text_key])
            inter = len(qt & toks)
            score = round(inter / max(1, len(qt | toks)), 3) if inter else 0.0
            if score > 0:
                scored.append({**it, "score": score})
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]

    def context_search(self, query, conversation_id, agent_id, datapack_id, limit=5):
        self.stats["context_search"] += 1
        mems = [{"id": m["id"], "score": 0, "text": m["text"]} for m in self.memories.get(datapack_id, [])]
        ranked = self._rank(mems, query, "text", limit)
        # Exact user= token in the query is a strong routing signal.
        m = re.search(r"user=(u\d+)", query)
        if m:
            ranked = [r for r in ranked if f"user={m.group(1)}" in r["text"]] or ranked
            for r in ranked:
                r["score"] = max(r["score"], 0.8)
        # Mimic real Meko hit shape: memory bucket items carry "memory".
        ranked = [{"id": r["id"], "score": r["score"], "memory": r["text"]} for r in ranked]
        return {"results": {"memory": ranked, "knowledge_base": [], "conversation": {"hits": [], "thread": []}}}

    def knowledgebase_search(self, query, conversation_id, agent_id, datapack_id, limit=3):
        self.stats["knowledgebase_search"] += 1
        chunks = [{"id": f"kb-{i}", "text": c} for i, c in enumerate(self.kb_chunks)]
        ranked = self._rank(chunks, query, "text", limit)
        ranked = [{"id": r["id"], "rerank_score": r["score"], "chunk_text": r["text"]} for r in ranked]
        return {"results": ranked}

    def knowledgebase_upload_file(self, path, conversation_id, agent_id, datapack_id):
        self.stats["knowledgebase_upload"] += 1
        text = Path(path).read_text()
        if text not in self.kb_chunks:
            self.kb_chunks.extend(c.strip() for c in re.split(r"\n##\s+", text) if c.strip())
        return {"already_uploaded": False}

    def artifact_put(self, filename, content, content_type, conversation_id, agent_id, datapack_id):
        self.stats["artifact_put"] += 1
        import hashlib
        h = hashlib.sha256(content).hexdigest()
        self.artifacts.append((filename, h))
        return {"content_hash": h, "filename": filename}


class GeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stream = generate_stream()

    def test_stream_size_and_takeovers(self):
        s = self.stream
        self.assertEqual(s["total_events"], 2000)
        self.assertEqual(len(s["takeovers"]), 12)
        for tk in s["takeovers"]:
            steps = [e for e in s["events"] if e.get("takeover_id") == tk["takeover_id"]]
            self.assertEqual(sorted(e["takeover_step"] for e in steps), [1, 2, 3, 4, 5])

    def test_events_sorted_and_ids_unique(self):
        ev = self.stream["events"]
        self.assertEqual([e["t_min"] for e in ev], sorted(e["t_min"] for e in ev))
        self.assertEqual(len({e["event_id"] for ev2 in [ev] for e in ev2}), 2000)

    def test_local_score_takeover_login_is_risky_but_not_block_alone(self):
        e = next(x for x in self.stream["events"] if x.get("takeover_step") == 1)
        score, rules = local_score(e)
        self.assertGreaterEqual(score, 55)
        self.assertLess(score, 85)  # one channel alone must not block


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stream = generate_stream()
        cls.playbook = Path(__file__).resolve().parents[1] / "docs" / "playbook.md"

    def test_baseline_catches_nothing(self):
        eng = Engine("baseline")
        rep = eng.run(self.stream["events"], self.stream["takeovers"])
        self.assertEqual(rep["metrics"]["takeovers_caught"], 0)
        self.assertEqual(rep["metrics"]["false_positive_blocks"], 0)

    def test_shared_beats_baseline_and_promotes_pattern(self):
        fake = FakeMeko()
        eng = Engine("shared", client=fake, playbook_path=str(self.playbook), run_suffix="test")
        rep = eng.run(self.stream["events"], self.stream["takeovers"])
        m = rep["metrics"]
        self.assertGreater(m["takeovers_caught"], 0)
        self.assertGreaterEqual(m["pattern_promotions"], 1)
        self.assertGreater(m["signals_saved"], 0)
        self.assertGreater(fake.stats["context_search"], 0)
        self.assertGreater(fake.stats["memory_add"], 0)
        # Agent decisions must not depend on ground-truth labels: traces carry
        # labels for scoring, but no trace rule may reference takeover fields.
        for t in rep["traces"]:
            blob = str(t["local_rules"]) + str(t["searches"])
            self.assertNotIn("takeover_id", blob)
            self.assertNotIn("'takeover_step'", blob)

    def test_shared_false_positives_stay_low(self):
        fake = FakeMeko()
        eng = Engine("shared", client=fake, playbook_path=str(self.playbook), run_suffix="test2")
        rep = eng.run(self.stream["events"], self.stream["takeovers"])
        self.assertLessEqual(rep["metrics"]["false_positive_blocks"], 5)


if __name__ == "__main__":
    unittest.main()
