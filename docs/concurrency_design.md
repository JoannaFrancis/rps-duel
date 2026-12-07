# Rock-Paper-Scissors Duel Concurrency Design

**Sprint:** Sprint 2 - Concurrency Design and Event Loop Strategy

## Architecture

The server uses one `selectors.DefaultSelector()` event loop. It owns the
listener, active client sockets, player seats, round state, scores, and
reconnect deadlines; no worker threads or locks modify game state.
Accepted sockets are nonblocking. Each active connection has its own
newline-delimited JSON read buffer and outgoing write buffer. Partial
writes remain queued until a later writable event.

Player seats remain in the server's in-memory registry when their socket
closes unexpectedly. Each seat is marked `TEMPORARILY_DISCONNECTED`; the
registry retains the assigned player ID, exact trimmed name, score (stored
by ID), current round, and accepted move. Active socket records are
detached separately, allowing the same name to reclaim its seat within
60 seconds without resetting the match. A seat becomes `EXPIRED` at the
deadline and an explicitly removed player becomes `DISCONNECTED`.

## Event loop and reconnect handling

The event loop accepts connections, reads complete JSON frames, processes
messages, writes queued output, and checks reconnect deadlines. Deadline
checks use a monotonic clock and run on each loop iteration; a reconnect
is also checked against its deadline when `CONNECT` is processed.

An unexpected EOF, reset, other fatal socket read/write error, or
malformed JSON frame (including a non-object JSON value) detaches that
socket, preserves the player seat, and starts a 60-second deadline.
`STATE_UPDATE` notifies any connected
opponent. A third, unrelated name cannot claim the reserved seat. An
explicit `DISCONNECT` remains a forfeit; client Ctrl+C closes the socket
without sending that message.

Reconnect uses the name in `CONNECT` as the identity (trimmed, limited to
24 characters, case-sensitive). A successful reconnect receives a
personal `STATE_UPDATE` containing current round, scores, `can_move`, and
whether that player already submitted. It does not disclose the
opponent's pending move. The server's existing `ROUND_RESULT` is the only
message that reveals both moves, and it is sent after both moves are
accepted.

If a reconnect deadline expires during an active match, the server ends
the match and sends `GAME_OVER` to a connected opponent. In a lobby, the
expired seat is released. When both players are disconnected, the game is
kept until both reservations expire. State is in memory only and is lost
when the server stops.

## Message and state ownership

All game state mutations occur serially in the selector loop. The server
validates that moves are legal, belong to the current round, and are not
duplicates. A first move remains private; a second valid move resolves
the round once, updates scores, and either advances the round or ends the
match. Reconnect and timeout handling use the same event loop, so neither
can race a move evaluation.
