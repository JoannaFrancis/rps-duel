# Rock-Paper-Scissors Duel Protocol

**Sprint:** Sprint 1 - Application Protocol Design

## Transport and framing

The server and clients use TCP and UTF-8 JSON. Each message is one JSON
object terminated by `\n`. TCP reads may contain partial or multiple
messages, so each connection buffers data until complete frames arrive.

Every implementation message uses this envelope:

```json
{
  "msg_type": "CONNECT",
  "player_id": null,
  "payload": {"name": "Alice"},
  "timestamp": 1727000000
}
```

`player_id` is a server-assigned integer (1 or 2) included in outbound
messages. The client identifies a returning player by the exact trimmed
name sent in `CONNECT` (case-sensitive, limited to 24 characters). Empty
names use the server's `Player N` fallback. No token, account, or
authentication field is used. A name reserved by a disconnected player
may reclaim the same seat only during its 60-second reconnect window.

## Message types

| Type | Direction | Payload and behavior |
|---|---|---|
| `CONNECT` | Client to server | `{"name": "Alice"}`. A new name joins an available seat; a reserved name resumes its seat. |
| `LOBBY_WAIT` | Server to client | `{"message": "..."}` while waiting for the other player. |
| `GAME_START` | Server to both clients | `message`, `round`, and `scores` initialize a match. |
| `MOVE` | Client to server | `{"move": "rock", "round": 1}`. Only one valid move per player per round is accepted. |
| `MOVE_ACK` | Server to client | Acknowledges an accepted move; does not reveal it to the opponent. |
| `STATE_UPDATE` | Server to client(s) | Lobby/turn notifications and reconnect snapshots. A restored snapshot includes `player_id`, `round`, `scores`, `can_move`, `has_submitted_move`, and `restored: true`. It never includes an opponent's pending move. |
| `ROUND_RESULT` | Server to both clients | Completed `round`, both `moves`, `winner_id`, `message`, and updated `scores`. Moves are revealed only after both submissions. |
| `GAME_OVER` | Server to client(s) | `message`, `winner_id`, and `scores` for a normal win, explicit quit/forfeit, or expired reconnect window. |
| `ERROR` | Server to client | `{"message": "..."}` for invalid or out-of-state requests, duplicate names, or unavailable seats. |
| `DISCONNECT` | Client to server | Sent by the typed `quit` command. It remains an explicit forfeit during an active match. |

The top-level `player_id` is authoritative only in server-to-client
messages; the server associates inbound moves with the accepted socket.
The client sends its current ID when known, but reconnect identity is the
name in `CONNECT`.

## Disconnect and reconnect

An EOF, reset, socket read/write failure, malformed JSON frame (including
a JSON value that is not an object), or client Ctrl+C closes the transport
temporarily. The server keeps the player's
seat, score, current round, and any accepted move in memory, then starts a
60-second grace period and notifies the connected opponent with
`STATE_UPDATE`. The reserved name and seat cannot be claimed by another
client.

Reconnect by sending `CONNECT` with the same name within 60 seconds. The
server returns a safe `STATE_UPDATE` snapshot: it reports whether this
player has already submitted a move but never reveals the opponent's
pending move. The opponent may submit while the player is away; accepted
moves and completed rounds remain authoritative server state.

If the grace period expires during a match, the remaining player wins by
forfeit and receives `GAME_OVER` when connected. In a lobby, the expired
seat is released. If both players are disconnected, the game is retained
until both reconnect windows expire. A server restart loses all game
state. An explicit `DISCONNECT`/typed `quit` is still an immediate
forfeit, not a reconnect request.
