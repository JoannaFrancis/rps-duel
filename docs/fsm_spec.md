# Rock-Paper-Scissors Duel Finite State Machine

**Sprint:** Sprint 1 - Finite State Machine Design

```mermaid
stateDiagram-v2
    [*] --> WAITING_FOR_PLAYERS
    WAITING_FOR_PLAYERS --> LOBBY_WAIT: first CONNECT
    LOBBY_WAIT --> LOBBY_WAIT: temporary disconnect / reserve name for 60s
    LOBBY_WAIT --> WAITING_FOR_PLAYERS: lobby reconnect window expires
    LOBBY_WAIT --> WAITING_FOR_MOVES: second player connects
    WAITING_FOR_MOVES --> WAITING_FOR_MOVES: one valid MOVE stored
    WAITING_FOR_MOVES --> WAITING_FOR_MOVES: invalid request / ERROR
    WAITING_FOR_MOVES --> WAITING_FOR_MOVES: temporary disconnect / preserve match
    WAITING_FOR_MOVES --> WAITING_FOR_MOVES: same-name reconnect / restore snapshot
    WAITING_FOR_MOVES --> WAITING_FOR_MOVES: both moves / resolve round, send ROUND_RESULT, advance
    WAITING_FOR_MOVES --> CLEANUP: resolved round reaches 3 wins / send ROUND_RESULT and GAME_OVER
    WAITING_FOR_MOVES --> CLEANUP: explicit DISCONNECT / forfeit
    WAITING_FOR_MOVES --> CLEANUP: reconnect window expires / forfeit
    CLEANUP --> WAITING_FOR_PLAYERS: no clients and no unexpired seats
    CLEANUP --> CLEANUP: same-name reconnect during a live reservation
```

The implementation has a match state (`WAITING_FOR_PLAYERS`, `LOBBY_WAIT`,
`WAITING_FOR_MOVES`, or `CLEANUP`) and a per-player connection status:
`CONNECTED`, `TEMPORARILY_DISCONNECTED`, `EXPIRED`, or `DISCONNECTED`.
Unexpected transport loss does not change scores, round number, or stored
moves. The disconnected player's exact trimmed, case-sensitive name
reserves their ID and seat for 60 seconds. `CONNECT` with that name within
the window restores the same seat and receives a `STATE_UPDATE` snapshot.
The snapshot reports the reconnecting player's own submitted-move status
but never exposes the opponent's pending move.

Typed `quit` sends `DISCONNECT` and immediately forfeits during an active
match. Unexpected EOF, reset, socket errors, malformed JSON frames, and
Ctrl+C are temporary disconnects. At grace expiry, an active match ends
with the connected opponent as winner when one exists. Lobby reservations
expire without a forfeit. When both players are disconnected, in-memory
state is not reset until both reservations have expired. Restarting the
server is outside this FSM and loses in-memory state.
