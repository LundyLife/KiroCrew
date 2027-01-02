# SPDX-License-Identifier: Apache-2.0
"""The owner's ``owner_remote`` credential wakes the Bots it made and reads when that ends.

The real wake, event and revoke routes over a real data home and a real record of grants,
with tokens that record signed (``world`` of ``test_crew_api_owner_bot_wake.py``, where only
the hidden turn is recorded in place of a model). What its end stops in a woken Bot is in
``test_remote_woken.py``; which routes it reaches, in ``test_crew_api_owner_remote.py``.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest
import test_crew_api_app_credential as kit
import test_crew_api_owner_bot_wake as wake_tests
import test_crew_api_owner_remote_table as table
from aiohttp import web

from kiro_crew import crew_pause, session_ledger, work_ledger
from kiro_crew.dashboard import app_bot_wake, crew_api_entry_grants, crew_api_event_sse
from kiro_crew.dashboard import crew_api_instance_events as instance_events
from kiro_crew.dashboard import crew_api_owner_bot_wake as owner_wake
from kiro_crew.dashboard import crew_api_owner_remote
from kiro_crew.dashboard import local_authorization as la
from kiro_crew.dashboard import local_authorization_entry as entry
from kiro_crew.dashboard import mate_thread_wakes, remote_woken, wake_lineage
from kiro_crew.dashboard.crew_api_conversations import CONVERSATIONS_KEY
from kiro_crew.testing.wait import async_wait_until

audit, clock, store, world = kit.audit, kit.clock, kit.store, wake_tests.world
_hermetic_home = wake_tests._hermetic_home
AS_OWNER, BOT, OTHER = wake_tests.AS_OWNER, wake_tests.BOT, wake_tests.OTHER
SCOPES = ["bots:manage", "bots:wake"]
EVENTS = "/v1/crew/events"


@web.middleware
async def _identity(request: web.Request, handler: Any) -> web.StreamResponse:
    """Token auth for a remote credential, by the record; anyone else is the owner."""
    token = request.headers.get("Authorization", "").removeprefix("Bearer ")
    if not token:
        request["user"], request["app"] = request.headers.get("X-Test-User", ""), ""
        return await handler(request)
    found = la.gateway_local_authorization().verify(token)
    if found is None:
        return web.json_response({"error": {"code": "invalid_token"}}, status=401)
    request["user"] = request["app"] = crew_api_owner_remote.source_of(found)
    request["is_dashboard_user"] = False
    request[crew_api_owner_remote.REMOTE_KEY] = found
    return await handler(request)


class Credential:
    """One remote credential of the record, and the calls it makes."""

    def __init__(self, grants: la.LocalAuthorization, scopes: list[str]) -> None:
        self.grants = grants
        terms = entry.EntryTerms("Night runner", scopes, [], {}, days=30, kind=la.KIND_OWNER_REMOTE)
        view, self.client_id, self.secret = entry.create(grants, terms, caller="owner")
        self.id = str(view["grant_id"])
        self.sign_in()

    def sign_in(self) -> None:
        _id, token, _name = entry.access_token(
            self.grants, self.client_id, self.secret, "http://127.0.0.1"
        )
        self.headers = {"Authorization": f"Bearer {token['access_token']}"}

    def owns(self, *bots: str) -> None:
        source = crew_api_owner_remote.PREFIX + self.id
        wake_tests._edit_config(
            lambda agents: [agents[name].update(source=source) for name in bots]
        )

    def renew(self) -> None:
        renewed = entry.renew(self.grants, self.id, 30, caller="owner")
        assert renewed is not None
        self.secret = renewed[2]

    def end(self, how: str, clock: Any) -> None:
        """In the record alone, as a request still open meets it."""
        if how == "expired":
            clock.now += 31 * 24 * 3600
        elif how == "renewed":
            self.renew()
        elif how == "paused":
            self.grants.update(self.id, pause=True, bots=None, caller="owner")
        else:
            self.grants.revoke_grant(self.id, caller="owner")

    def ends(self) -> list[tuple[str, str]]:
        """What its own stream says of its wakes."""
        page = instance_events.gateway_instance_log().events_after(self.id, 0, 100)
        return [(e["data"]["wake_ref"], e["data"]["result"]) for e in page["events"]]


@pytest.fixture
def credential(store, monkeypatch):
    """A credential that made :data:`BOT`. Asked for before ``world``, whose app it joins."""
    monkeypatch.setattr(wake_tests, "_identity", _identity)
    return Credential(store, SCOPES)


@pytest.fixture
def own(credential, world, store):
    # As the gateway's own store: a revoke removes the stream.
    store._instance_events = instance_events.gateway_instance_log()
    credential.owns(BOT)
    return SimpleNamespace(credential=credential, world=world)


async def _wake(own: Any, ref: str = "a", slug: str = BOT, **headers: str) -> tuple[int, Any]:
    status, body, _ = await own.world.wake(ref, slug, {**own.credential.headers, **headers})
    return status, body


async def _revoke(own: Any) -> None:
    path = f"/v1/crew/owner/grants/{own.credential.id}"
    async with own.world.client.delete(path, headers=AS_OWNER) as resp:
        assert resp.status == 200, await resp.text()


def _stream_files(own: Any) -> list[str]:
    found = [p.name for p in instance_events.gateway_instance_log()._dir().iterdir()]
    return [name for name in found if name.startswith(own.credential.id)]


async def _read(own: Any, **query: Any) -> tuple[int, Any]:
    async with own.world.client.get(EVENTS, params=query, headers=own.credential.headers) as resp:
        return resp.status, await resp.json()


# ── the request ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(("route", "field", "value", "answer"), table.WAKE_ROWS)
async def test_its_wake_and_events_routes_answer_their_rows(
    own, route, field, value, answer
) -> None:
    sent = table._request(route, field, value, {"ref": "msg_1"})
    sent["headers"].update(own.credential.headers)
    path = route[1].format(slug=BOT)
    async with own.world.client.request(route[0], path, **sent) as resp:
        body = await resp.json()
    code = None if resp.status < 400 else body["error"]["code"]
    assert (resp.status, code) == answer, body


@pytest.mark.asyncio
async def test_it_wakes_its_bot_and_reads_the_end_on_its_own_stream(own) -> None:
    status, body = await _wake(own)
    assert (status, body["status"], body["waiting"]) == (202, "started", 0), body
    await own.world.started()
    # Under the credential before the turn ran, so its end stops what the turn starts.
    assert remote_woken.stands(own.world.key, own.credential.id)
    own.world.end()
    await own.world.over()
    status, page = await _read(own, since=0)
    assert status == 200
    (event,) = page["events"]
    assert event["type"] == "bot.turn.completed"
    assert event["data"] == {
        "bot": BOT,
        "wake_ref": "a",
        "result": "completed",
        "turn_refs": ["a"],
    }
    assert wake_tests._ends() == []  # nothing of it reaches the owner's stream


@pytest.mark.asyncio
async def test_a_bot_it_did_not_make_is_403_and_nothing_opens(own) -> None:
    status, body = await _wake(own, slug=OTHER)
    assert (status, body["error"]["code"]) == (403, "insufficient_scope")
    assert own.world.turns == [] and own.world.state._slots == {}


@pytest.mark.asyncio
async def test_a_bot_of_an_older_credential_is_403(own, store) -> None:
    newer = Credential(store, SCOPES)
    status, body, _ = await own.world.wake(headers=newer.headers)
    assert (status, body["error"]["code"]) == (403, "insufficient_scope")


@pytest.mark.asyncio
async def test_a_forwarded_request_of_the_owner_is_still_refused(own) -> None:
    """The credential is let in from elsewhere; the owner's own sign-in is not."""
    far = {"X-Forwarded-For": "203.0.113.7"}
    status, body, _ = await own.world.wake(headers=far)
    assert (status, body["error"]["code"]) == (403, "owner_only")
    assert (await _wake(own, **far))[0] == 202


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["revoked", "paused", "expired", "renewed"])
async def test_a_credential_that_ends_while_the_chat_opens_leaves_no_ref(
    own, clock, monkeypatch, how
) -> None:
    open_chat = owner_wake._open_chat

    async def _ended(*args: Any) -> Any:
        key = await open_chat(*args)
        own.credential.end(how, clock)
        return key

    monkeypatch.setattr(owner_wake, "_open_chat", _ended)
    status, body = await _wake(own)
    assert (status, body["error"]["code"]) == (401, "token_revoked")
    assert own.world.waiting == [] and own.world.turns == []
    if how == "revoked":
        assert _stream_files(own) == []  # not made again after the revoke removed them


# ── what its workers use ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_the_work_of_its_wake_keeps_its_name_beside_an_equal_ref_of_the_owner(own) -> None:
    """From the turn into the item and the worker's binding, whole at the longest ref."""
    world, ref = own.world, "r" * 64
    board = session_ledger.ledger_key(world.key)
    work_ledger.ensure_conductor(board)

    async def _bound(worker: str) -> tuple[str, str]:
        held = await wake_lineage.turn_wake(world.state, world.slot, board)
        made = work_ledger.apply_conductor_action(
            board, "create", title="t", acceptance={"kind": "human_approval"}, wake_ref=held
        )
        item = made["item"].item_id
        work_ledger.apply_conductor_action(board, "bind", item_id=item, worker_session_key=worker)
        (read,) = [row for row in work_ledger.list_work_items(board) if row.item_id == item]
        bound = work_ledger.read_bound_wake(worker, strict=True)
        assert bound is not None and bound[2] == held == read.wake_ref
        return owner_wake.caller_of(held)

    await _wake(own, ref)
    await world.started()
    assert await _bound("chat-w1") == (own.credential.id, ref)
    world.end()
    await world.over()
    await world.wake(ref)
    await world.started(2)
    assert await _bound("chat-w2") == ("", ref)


# ── waiting ──────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_its_refs_never_share_a_turn_with_the_owners(own) -> None:
    world = own.world
    await world.open()
    world.busy()
    assert (await world.wake("mine"))[1]["waiting"] == 1
    assert (await _wake(own, "its"))[1]["waiting"] == 1  # its own count
    world.end()
    mate_thread_wakes.schedule_flush(world.state, world.key)
    await world.started()
    assert not remote_woken._woken  # the owner's turn is not under the credential that waits
    world.end()
    mate_thread_wakes.schedule_flush(world.state, world.key)
    await world.started(2)
    world.end()
    await world.over()
    assert ["#mine" in t["prompt"] for t in world.turns] == [True, False]
    assert ["#its" in t["prompt"] for t in world.turns] == [False, True]
    assert wake_tests._ends() == [("mine", "completed")]
    assert own.credential.ends() == [("its", "completed")]


@pytest.mark.asyncio
async def test_its_wakes_are_counted_apart_from_the_owners(own) -> None:
    world = own.world
    await world.open()
    world.busy()
    limit = app_bot_wake.create_rate_limit.MAX_APP_BOT_WAKES_PER_WINDOW
    for _ in range(limit):
        assert (await _wake(own, "same"))[0] == 202
    status, body = await _wake(own, "same")
    assert (status, body["error"]["limit"]) == (429, "bot_wakes")
    assert (await world.wake("mine"))[0] == 202


@pytest.mark.asyncio
async def test_ten_of_its_refs_may_wait(own) -> None:
    world = own.world
    await world.open()
    world.busy()
    for n in range(app_bot_wake.MAX_PENDING_REFS):
        assert (await _wake(own, f"r{n}"))[0] == 202
    status, body = await _wake(own, "more")
    assert (status, body["error"]["code"]) == (429, "wake_queue_full")
    assert (await world.wake("mine"))[1]["waiting"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["source", "scope"])
async def test_a_ref_it_may_no_longer_send_ends_cancelled(own, store, monkeypatch, how) -> None:
    world = own.world
    await world.open()
    world.busy()
    assert (await _wake(own))[1]["status"] == "queued"
    if how == "source":
        wake_tests._edit_config(lambda agents: agents[BOT].update(source="other"))
    else:
        monkeypatch.setattr(store, "holds_scope", lambda *_a: False)
    world.end()
    mate_thread_wakes.schedule_flush(world.state, world.key)
    await world.over()
    assert world.turns == [] and own.credential.ends() == [("a", "cancelled")]


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", ["the record of grants", "the mark"])
async def test_what_cannot_be_read_or_stored_runs_nothing_and_drops_nothing(
    own, store, monkeypatch, fails
) -> None:
    def _fail(*_a: Any) -> Any:
        raise OSError("disk")

    world = own.world
    await world.open()
    world.busy()
    await _wake(own)
    with monkeypatch.context() as broken:
        target = store if fails == "the record of grants" else remote_woken
        broken.setattr(target, "active_now" if target is store else "_add", _fail)
        if target is remote_woken:
            broken.setattr(remote_woken, "_woken", {})
        world.end()
        world.looks_before = world.looks
        mate_thread_wakes.schedule_flush(world.state, world.key)
        await world.held_back()
        assert world.turns == [] and world.waiting == ["a"]
    owner_wake.recheck(world.state)
    await world.started()


@pytest.mark.asyncio
async def test_a_ref_waits_while_an_end_is_still_applied(own, monkeypatch) -> None:
    world = own.world
    await world.open()
    world.busy()
    await _wake(own)
    row = {"grant": own.credential.id, "stage": remote_woken.PAUSED_BOT, "was": []}
    monkeypatch.setattr(remote_woken, "_woken", {world.key: row})
    world.end()
    world.looks_before = world.looks
    mate_thread_wakes.schedule_flush(world.state, world.key)
    await world.held_back()
    assert world.turns == [] and world.waiting == ["a"]


@pytest.mark.asyncio
async def test_no_turn_starts_when_its_end_is_told_right_before(own) -> None:
    """The last look and the start are one step: no await, and it reads no file."""
    world = own.world
    await world.open()
    world.busy()
    await _wake(own)
    assert await owner_wake.settle(world.state, world.key) == {
        owner_wake._waiting(world.state, world.key)[0]
    }
    entry_name = owner_wake._waiting(world.state, world.key)[0]
    row = {"grant": own.credential.id, "stage": remote_woken.ENDED, "was": []}
    remote_woken._woken = {world.key: row}
    assert owner_wake.start_turn(world.state, world.slot, entry_name) is False
    assert world.turns == [] and world.waiting == ["a"]


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["expired", "paused", "revoked", None])
async def test_no_turn_starts_when_it_ends_between_the_last_look_and_the_start(
    own, clock, how
) -> None:
    """The record of its Bot does not say so yet: the watch has not looked."""
    world = own.world
    await world.open()
    world.busy()
    await _wake(own)
    (entry_name,) = await owner_wake.settle(world.state, world.key)
    row = {"grant": own.credential.id, "stage": remote_woken.WOKEN, "was": []}
    remote_woken._woken = {world.key: row}
    if how:
        own.credential.end(how, clock)
    world.end()
    assert owner_wake.start_turn(world.state, world.slot, entry_name) is (how is None)
    assert world.waiting == ([] if how is None else ["a"])


# ── the end of the credential ────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("renewed", [True, False])
async def test_a_late_look_at_an_expiry_ends_nothing_sent_after_the_renewal(
    own, clock, monkeypatch, renewed
) -> None:
    """The watch read that it ran out; the renewal tells of that end before the watch does."""
    world = own.world
    await world.open()
    world.busy()
    grant = own.credential.id
    row = {**remote_woken._BLANK, "grant": grant, "name": "n", "stage": remote_woken.WOKEN}
    remote_woken._woken = {"another-bot": row}
    monkeypatch.setattr(remote_woken, "time", SimpleNamespace(time=lambda: clock.now))
    real, loop = remote_woken._view, asyncio.get_running_loop()

    async def _renewed_and_woken() -> None:
        own.credential.renew()
        own.credential.sign_in()
        assert (await _wake(own, "new"))[1]["status"] == "queued"

    def _view(asked: str) -> Any:
        seen = real(asked)
        if renewed:
            remote_woken.keep_end(grant)
            asyncio.run_coroutine_threadsafe(_renewed_and_woken(), loop).result(30)
        return seen

    if not renewed:
        await _wake(own, "old")
    clock.now += 31 * 24 * 3600
    monkeypatch.setattr(remote_woken, "_view", _view)
    await remote_woken._look(world.state, remote_woken._watch(world.state))
    assert remote_woken._woken["another-bot"]["stage"] == remote_woken.ENDED
    assert world.waiting == (["new"] if renewed else [])


@pytest.mark.asyncio
async def test_a_revoke_cancels_what_waits_and_its_stream_is_gone(own) -> None:
    world = own.world
    await world.open()
    world.busy()
    await world.wake("mine")
    await _wake(own)
    await _revoke(own)
    assert world.waiting == ["mine"]
    await async_wait_until(lambda: not owner_wake.wakes_of(world.state).ending)
    # Not written again after the revoke removed it.
    assert _stream_files(own) == []
    assert not remote_woken._woken  # it only waited there, so the Bot is not paused


@pytest.mark.asyncio
async def test_an_end_while_its_bot_is_put_under_it_runs_nothing(own, monkeypatch) -> None:
    world = own.world
    await world.open()
    world.busy()
    await _wake(own)
    real, asked = owner_wake._grant_may, []

    def _ended_after(grant: str, bot: str) -> bool | None:
        may = real(grant, bot)
        asked.append(may)
        if len(asked) == 2:  # the look right before the mark
            own.credential.grants.revoke_grant(grant, caller="owner")
            world.loop.call_soon_threadsafe(remote_woken.grant_ended, world.state, grant)
        return may

    world.loop = asyncio.get_running_loop()
    monkeypatch.setattr(owner_wake, "_grant_may", _ended_after)
    world.end()
    mate_thread_wakes.schedule_flush(world.state, world.key)
    await async_wait_until(lambda: world.waiting == [])
    await world.over()
    assert asked == [True, True] and world.turns == [] and not remote_woken._woken


@pytest.mark.asyncio
async def test_a_pause_cancels_what_waits_and_says_so(own) -> None:
    world = own.world
    await world.open()
    world.busy()
    await _wake(own)
    path = f"/v1/crew/owner/grants/{own.credential.id}"
    async with world.client.patch(path, json={"status": "paused"}, headers=AS_OWNER) as resp:
        assert resp.status == 200, await resp.text()
    await async_wait_until(lambda: not owner_wake.wakes_of(world.state).ending)
    assert world.waiting == [] and own.credential.ends() == [("a", "cancelled")]


@pytest.mark.asyncio
@pytest.mark.parametrize("expired", [True, False])
async def test_what_waited_when_it_expired_does_not_run_once_renewed(
    own, clock, monkeypatch, expired
) -> None:
    """Nobody looked at the ref in between: only the renewal itself can tell of that end."""
    world = own.world
    await world.open()
    world.busy()
    assert (await _wake(own))[1]["status"] == "queued"

    async def _here(*_args: Any) -> None:
        return None

    monkeypatch.setattr(crew_api_entry_grants, "_elsewhere_refusal", _here)
    monkeypatch.setattr(remote_woken, "time", SimpleNamespace(time=lambda: clock.now))
    clock.now += (31 if expired else 1) * 24 * 3600
    path = f"/v1/crew/owner/grants/{own.credential.id}/renew"
    async with world.client.post(path, json={}, headers=AS_OWNER) as resp:
        assert resp.status == 200, await resp.text()
    assert world.waiting == ([] if expired else ["a"])
    await async_wait_until(lambda: not owner_wake.wakes_of(world.state).ending)
    assert own.credential.ends() == ([("a", "cancelled")] if expired else [])


@pytest.mark.asyncio
async def test_an_end_after_the_expiry_is_read_once_renewed(own, clock) -> None:
    """The owner may renew an expired credential: what ended meanwhile is not lost."""
    world = own.world
    await _wake(own)
    await world.started()
    clock.now += 31 * 24 * 3600
    world.end()
    await world.over()
    log = instance_events.gateway_instance_log()
    log.remove_ended(own.credential.grants.live_grants)  # the gateway's startup sweep
    own.credential.renew()
    own.credential.sign_in()
    status, page = await _read(own, since=0)
    assert status == 200, page
    assert [e["data"]["result"] for e in page["events"]] == ["completed"]


@pytest.mark.asyncio
async def test_a_stop_of_the_gateway_marks_the_streams_that_wait_alone(own, store) -> None:
    world = own.world
    idle = Credential(store, SCOPES)
    log = instance_events.gateway_instance_log()
    log.prepare_if_open((idle.id, instance_events.OWNER_STREAM))
    await world.open()
    world.busy()
    await _wake(own)
    await owner_wake.lose_owner_wakes({"state": world.state})  # type: ignore[arg-type]
    status, body = await _read(own, since=0)
    assert (status, body["error"]["code"]) == (410, "resync_required")
    for whole in (idle.id, instance_events.OWNER_STREAM):
        log.events_after(whole, 0, 1)  # raises Resync when it is marked lost


# ── its events ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query", [{"chat": "chat_x"}, {"conversation": "conv_x"}, {"chat": "x", "conversation": "y"}]
)
async def test_it_reads_no_chat_and_no_conversation(own, query) -> None:
    status, body = await _read(own, **query)
    assert (status, body["error"]["code"]) == (403, "owner_only")


@pytest.mark.asyncio
async def test_it_is_sent_the_ends_of_its_wakes_alone(own) -> None:
    log = instance_events.gateway_instance_log()
    log.announce(
        instance_events.RESPONSE_COMPLETED,
        None,
        keys=(own.credential.id,),
        response="resp_" + "1" * 32,
        status="completed",
    )
    status, page = await _read(own, since=0)
    assert status == 200 and page["events"] == [] and page["latest_seq"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("how", "code"),
    [
        ("revoked", "token_revoked"),
        ("paused", "grant_paused"),
        ("expired", "invalid_token"),
        ("renewed", "invalid_token"),
    ],
)
@pytest.mark.parametrize("stream", [True, False], ids=["sse", "long poll"])
async def test_an_open_read_ends_with_the_credential(
    own, clock, monkeypatch, how, code, stream
) -> None:
    """Whatever was written meanwhile is not sent."""
    monkeypatch.setattr(
        crew_api_event_sse, "HEARTBEAT_SECS", 0.05
    )  # flake-ok: a pace, not a deadline
    accept = {"Accept": "text/event-stream"} if stream else {}
    log = instance_events.gateway_instance_log()
    opened = asyncio.ensure_future(
        own.world.client.get(
            EVENTS, params={"wait": 30}, headers={**own.credential.headers, **accept}
        )
    )
    waits = own.world.client.app[CONVERSATIONS_KEY].events.waits
    await async_wait_until(lambda: waits.get(own.credential.id) == 1)
    own.credential.end(how, clock)
    log.announce(
        instance_events.BOT_TURN_COMPLETED,
        None,
        keys=(own.credential.id,),
        bot=BOT,
        wake_ref="late",
        result="completed",
    )
    resp = await opened
    text = await resp.text()
    assert "late" not in text
    if not stream:
        assert json.loads(text)["error"]["code"] == code


@pytest.mark.asyncio
async def test_a_paused_bot_keeps_its_ref_until_it_is_resumed(own, monkeypatch) -> None:
    world = own.world
    await world.open()
    monkeypatch.setattr(crew_pause, "holds_slot", lambda _slot: True)
    status, body = await _wake(own)
    assert (status, body["status"]) == (202, "queued")
    await world.held_back()
    assert world.turns == [] and world.waiting == ["a"]
