"""Reads live champ-select state from the League client's local (unofficial) LCU API.

The client writes a lockfile (`name:pid:port:password:protocol`) on launch; we connect to
https://127.0.0.1:<port> with Basic Auth. TLS verify is off: the cert is self-signed per launch
and the connection is loopback-only.

Enemy laner is matched by list index because theirTeam's assignedPosition is often empty in
solo/duo. Usually right, not guaranteed. Untested against a live client.
"""
import asyncio
import pathlib
import sys
from typing import AsyncIterator, TypedDict

import httpx

from app.data_pipeline.data_dragon import fetch_champion_data, get_current_patch

CHAMP_SELECT_SESSION_PATH = "/lol-champ-select/v1/session"
RANKED_STATS_PATH = "/lol-ranked/v1/current-ranked-stats"
SOLO_DUO_QUEUE_TYPE = "RANKED_SOLO_5x5"

# Riot only ships Windows and macOS clients.
_DEFAULT_LOCKFILE_PATHS = {
    "win32": pathlib.Path("C:/Riot Games/League of Legends/lockfile"),
    "darwin": pathlib.Path("/Applications/League of Legends.app/Contents/LoL/lockfile"),
}


def default_lockfile_path() -> pathlib.Path | None:
    """None where there's no known default (e.g. Linux); pass lockfile_path explicitly."""
    return _DEFAULT_LOCKFILE_PATHS.get(sys.platform)


class LockfileInfo(TypedDict):
    name: str
    pid: int
    port: int
    password: str
    protocol: str


def parse_lockfile(content: str) -> LockfileInfo:
    """Parse `name:pid:port:password:protocol`; ValueError if malformed."""
    parts = content.strip().split(":")
    if len(parts) != 5:
        raise ValueError(f"malformed lockfile content: expected 5 colon-separated fields, got {len(parts)}")
    name, pid, port, password, protocol = parts
    return LockfileInfo(name=name, pid=int(pid), port=int(port), password=password, protocol=protocol)


class ChampSelectState(TypedDict):
    champ_a: str
    champ_b: str | None
    role: str
    rank: str


class LCUListener:
    def __init__(self, lockfile_path: pathlib.Path | None = None, poll_interval_s: float = 1.5):
        self.lockfile_path = lockfile_path or default_lockfile_path()
        self.poll_interval_s = poll_interval_s
        self._champion_by_id: dict[int, str] | None = None

    def read_lockfile(self) -> LockfileInfo | None:
        """None if the client isn't running. Not cached: port/password change every launch."""
        if self.lockfile_path is None or not self.lockfile_path.exists():
            return None
        return parse_lockfile(self.lockfile_path.read_text(encoding="utf-8"))

    async def _champion_name(self, champion_id: int) -> str | None:
        """LCU championId -> Data Dragon key (266 -> "Aatrox"), cached per listener."""
        if champion_id == 0:  # not picked yet
            return None
        if self._champion_by_id is None:
            patch = get_current_patch()
            champs = fetch_champion_data(patch)
            self._champion_by_id = {int(data["key"]): key for key, data in champs.items()}
        return self._champion_by_id.get(champion_id)

    async def _fetch_rank(self, client: httpx.AsyncClient) -> str:
        """Solo/duo tier, or "unranked" on any error (new accounts may have no rank)."""
        try:
            resp = await client.get(RANKED_STATS_PATH)
            resp.raise_for_status()
            queues = resp.json().get("queues", [])
            solo_duo = next((q for q in queues if q.get("queueType") == SOLO_DUO_QUEUE_TYPE), None)
            tier = solo_duo.get("tier") if solo_duo else None
            return tier.lower() if tier else "unranked"
        except (httpx.HTTPError, ValueError, KeyError):
            return "unranked"

    async def _read_session_state(self, client: httpx.AsyncClient) -> ChampSelectState | None:
        resp = await client.get(CHAMP_SELECT_SESSION_PATH)
        if resp.status_code == 404:  # no active champ select
            return None
        resp.raise_for_status()
        session = resp.json()

        my_team = session.get("myTeam", [])
        their_team = session.get("theirTeam", [])
        my_pick = next((p for p in my_team if p.get("championId")), None)
        if my_pick is None:
            return None  # nothing hovered or locked yet

        champ_a = await self._champion_name(my_pick["championId"])
        if champ_a is None:
            return None

        # Enemy laner by index; see module docstring.
        my_index = my_team.index(my_pick)
        champ_b = None
        if my_index < len(their_team):
            enemy_champion_id = their_team[my_index].get("championId", 0)
            champ_b = await self._champion_name(enemy_champion_id)

        role = my_pick.get("assignedPosition") or "unknown"
        rank = await self._fetch_rank(client)
        return ChampSelectState(champ_a=champ_a, champ_b=champ_b, role=role, rank=rank)

    async def poll_session(self) -> AsyncIterator[ChampSelectState | None]:
        """Yield the current state every poll_interval_s until cancelled; None when there's nothing to show."""
        while True:
            lock = self.read_lockfile()
            if lock is None:
                yield None
            else:
                async with httpx.AsyncClient(
                    base_url=f"https://127.0.0.1:{lock['port']}",
                    auth=("riot", lock["password"]),
                    verify=False,  # self-signed loopback cert
                    timeout=5.0,
                ) as client:
                    try:
                        yield await self._read_session_state(client)
                    except httpx.HTTPError:
                        yield None  # client restarting or transient error
            await asyncio.sleep(self.poll_interval_s)
