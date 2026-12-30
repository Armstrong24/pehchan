"""Meko client for Pehchan (local open-source Meko, MCP over HTTP).

Verified surface (Meko 1.20261215.0, local server on port 7777):
- MCP endpoint http://127.0.0.1:7777/mcp, Bearer token from `meko token`
  (or $MEKO_TOKEN).
- Tools used: datapack_create/list, conversation_create/add_message,
  memory_add, context_search, knowledgebase_upload_file, knowledgebase_search,
  artifact_put.
- `meko-cli` is used only as a fallback for datapack creation/listing.

No secret is ever written to disk by this client beyond what `meko token`
prints; the token is held in memory and used in the Authorization header.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
import uuid

DEFAULT_URL = "http://127.0.0.1:7777/mcp"
UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")


class MekoUnavailable(RuntimeError):
    pass


def _parse_result(payload: dict):
    """Meko MCP replies carry structuredContent.result (often a JSON string)."""
    result = payload.get("result", {})
    sc = result.get("structuredContent", {}) if isinstance(result, dict) else {}
    res = sc.get("result", sc) if isinstance(sc, dict) else sc
    if isinstance(res, str):
        try:
            return json.loads(res)
        except json.JSONDecodeError:
            return res
    return res


class MekoClient:
    def __init__(self, url: str | None = None, token: str | None = None, timeout: int = 30):
        self.url = url or os.environ.get("MEKO_URL", DEFAULT_URL)
        self.token = token or os.environ.get("MEKO_TOKEN") or self._token_via_cli()
        self.timeout = timeout
        self._id = 0
        self.stats = {
            "context_search": 0,
            "memory_add": 0,
            "memory_search": 0,
            "knowledgebase_search": 0,
            "knowledgebase_upload": 0,
            "artifact_put": 0,
            "conversation_create": 0,
            "conversation_messages": 0,
        }
        self.server_info = {}
        self._init()

    # -- transport ---------------------------------------------------------
    def _token_via_cli(self) -> str:
        exe = shutil.which("meko") or os.path.expanduser("~/.local/bin/meko")
        if not exe or not os.path.exists(exe):
            raise MekoUnavailable(
                "Meko token unavailable: `meko` not found. Install local Meko "
                "(curl -fsSL https://mekodata.ai/install.sh | sh -s -- --no-service) "
                "and run `meko start`, or set MEKO_TOKEN."
            )
        try:
            out = subprocess.run([exe, "token"], capture_output=True, text=True, timeout=20)
        except Exception as e:  # pragma: no cover
            raise MekoUnavailable(f"could not run `meko token`: {e}") from e
        tok = out.stdout.strip().splitlines()[-1].strip() if out.stdout.strip() else ""
        if not tok:
            raise MekoUnavailable("`meko token` returned nothing; is Meko running (`meko status`)?")
        return tok

    def _rpc(self, method: str, params: dict | None = None, expect_id: bool = True) -> dict:
        self._id += 1
        body: dict = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if expect_id:
            body["id"] = self._id
        data = json.dumps(body).encode()
        req = urllib.request.Request(
            self.url,
            data=data,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                txt = r.read().decode()
        except urllib.error.HTTPError as e:
            raise MekoUnavailable(f"MCP HTTP {e.code} on {method}: {e.read().decode()[:300]}") from e
        except Exception as e:
            raise MekoUnavailable(f"MCP unreachable at {self.url} on {method}: {e}") from e
        for line in txt.splitlines():
            if line.startswith("data:"):
                txt = line[5:].strip()
        return json.loads(txt) if txt.strip() else {}

    def _init(self):
        self.server_info = self._rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "pehchan", "version": "1.0.0"},
            },
        ).get("result", {}).get("serverInfo", {})
        self._rpc("notifications/initialized", {}, expect_id=False)

    def call(self, tool: str, arguments: dict):
        payload = self._rpc("tools/call", {"name": tool, "arguments": arguments})
        if "error" in payload:
            raise MekoUnavailable(f"MCP error calling {tool}: {json.dumps(payload['error'])[:300]}")
        return _parse_result(payload)

    # -- datapacks ---------------------------------------------------------
    def list_datapacks(self) -> list[dict]:
        res = self.call("datapack_list", {"conversation_id": "pehchan-setup"})
        return res if isinstance(res, list) else []

    def _cli(self, *args: str) -> str:
        exe = shutil.which("meko-cli") or os.path.expanduser("~/.local/bin/meko-cli")
        out = subprocess.run([exe, *args], capture_output=True, text=True, timeout=60)
        return (out.stdout or "") + (out.stderr or "")

    def ensure_datapack(self, name: str) -> dict:
        for dp in self.list_datapacks():
            if dp.get("datapack_name") == name:
                return dp
        # Primary: MCP datapack_create. Fallback: meko-cli (same server).
        try:
            res = self.call(
                "datapack_create",
                {"name": name, "conversation_id": "pehchan-setup"},
            )
            dp_id = None
            if isinstance(res, dict):
                dp_id = res.get("datapack_id") or res.get("id")
            if not dp_id:
                m = UUID_RE.search(json.dumps(res))
                dp_id = m.group(0) if m else None
            if dp_id:
                return {"datapack_id": dp_id, "datapack_name": name, "created_via": "mcp:datapack_create"}
        except Exception:
            pass
        out = self._cli("create_datapack", name)
        for dp in self.list_datapacks():
            if dp.get("datapack_name") == name:
                dp = dict(dp)
                dp["created_via"] = "meko-cli create_datapack"
                return dp
        m = UUID_RE.search(out)
        if m:
            return {"datapack_id": m.group(0), "datapack_name": name, "created_via": "meko-cli create_datapack"}
        raise MekoUnavailable(f"could not create datapack {name!r}: {out[:300]}")

    # -- conversations -----------------------------------------------------
    def create_conversation(self, datapack_id: str, agent_id: str) -> str:
        res = self.call(
            "conversation_create",
            {"datapack_id": datapack_id, "agent_id": agent_id},
        )
        self.stats["conversation_create"] += 1
        cid = res.get("id") if isinstance(res, dict) else None
        if not cid:
            raise MekoUnavailable(f"conversation_create returned no id: {res!r}")
        return cid

    def add_conversation_message(self, conversation_id: str, agent_id: str, datapack_id: str, content: str, role: str = "user"):
        # Meko requires agent_id to match the conversation's creator.
        res = self.call(
            "conversation_add_message",
            {
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "datapack_id": datapack_id,
                "role": role,
                "content": content,
            },
        )
        if isinstance(res, dict) and res.get("error"):
            raise MekoUnavailable(f"conversation_add_message failed: {res.get('detail')}")
        self.stats["conversation_messages"] += 1
        return res

    # -- memory / search ---------------------------------------------------
    def memory_add(self, text: str, conversation_id: str, agent_id: str, datapack_id: str, metadata: dict | None = None) -> dict:
        res = self.call(
            "memory_add",
            {
                "text": text,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "datapack_id": datapack_id,
                "metadata": metadata or {},
            },
        )
        self.stats["memory_add"] += 1
        return res if isinstance(res, dict) else {"raw": res}

    def context_search(self, query: str, conversation_id: str, agent_id: str, datapack_id: str, limit: int = 5) -> dict:
        res = self.call(
            "context_search",
            {
                "query": query,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "datapack_id": datapack_id,
                "limit": limit,
                "force_source": "auto",
            },
        )
        self.stats["context_search"] += 1
        return res if isinstance(res, dict) else {"raw": res}

    def knowledgebase_search(self, query: str, conversation_id: str, agent_id: str, datapack_id: str, limit: int = 3) -> dict:
        res = self.call(
            "knowledgebase_search",
            {
                "query": query,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "datapack_id": datapack_id,
                "limit": limit,
            },
        )
        self.stats["knowledgebase_search"] += 1
        return res if isinstance(res, dict) else {"raw": res}

    def knowledgebase_upload_file(self, path: str, conversation_id: str, agent_id: str, datapack_id: str) -> dict:
        res = self.call(
            "knowledgebase_upload_file",
            {
                "path": os.path.abspath(path),
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "datapack_id": datapack_id,
            },
        )
        self.stats["knowledgebase_upload"] += 1
        return res if isinstance(res, dict) else {"raw": res}

    def artifact_put(self, filename: str, content: bytes, content_type: str, conversation_id: str, agent_id: str, datapack_id: str) -> dict:
        import base64

        res = self.call(
            "artifact_put",
            {
                "filename": filename,
                "content_base64": base64.b64encode(content).decode(),
                "content_type": content_type,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "datapack_id": datapack_id,
            },
        )
        self.stats["artifact_put"] += 1
        return res if isinstance(res, dict) else {"raw": res}


def new_run_suffix() -> str:
    return uuid.uuid4().hex[:8]
