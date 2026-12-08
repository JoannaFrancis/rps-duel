# Rock-Paper-Scissors Duel

Two-player command-line Rock-Paper-Scissors over TCP using newline-delimited
JSON.

## Run locally

Start the server in one terminal:

```bash
python3 server.py -p 8080
```

Start one client in each of two other terminals:

```bash
python3 client.py -i 127.0.0.1 -p 8080
```

Each client prompts for a player name/alias. Use distinct names; names are
trimmed, case-sensitive, and limited to 24 characters. The first player
waits in the lobby. During a round, type `rock`, `paper`, or `scissors`.
Type `quit` to explicitly leave; this sends `DISCONNECT` and forfeits an
active match.

## Disconnect recovery

Ctrl+C or an unexpected connection loss closes the socket without sending
`DISCONNECT`. The server retains the player ID, seat, score, current round,
and any accepted move for 60 seconds. Re-run the client and enter the same
alias within that window to restore the game. A reserved seat cannot be
claimed by another alias. If the player does not return within 60 seconds,
an active match ends by forfeit; a lobby seat is released. If both players
are disconnected, the server retains the game until both grace periods
expire. State is in memory only and does not survive a server restart.

## Reconnect test

1. Start the server and two clients as shown above. Use aliases `Alice`
   and `Bob`; wait until both clients see round 1.
2. Play round 1: Alice types `rock`; Bob types `scissors`. Confirm Alice
   wins and the score is Alice 1, Bob 0.
3. In round 2, Alice types `paper` and waits for the move acknowledgement.
   Then press Ctrl+C in Alice's terminal. Bob should see a
   temporary-disconnect notice, not a forfeit.
4. Before 60 seconds pass, rerun the client:

   ```bash
   python3 client.py -i 127.0.0.1 -p 8080
   ```

   Enter `Alice`. The restored snapshot should show the same player ID,
   round 2, and scores (Alice 1, Bob 0), and report that Alice's move is
   already recorded. It must not reveal Bob's pending move.
5. In Bob's terminal, type `scissors`. The server should resolve round 2
   using Alice's retained `paper`; Bob wins, and both clients display the
   updated score (Alice 1, Bob 1).
6. To verify the reserved seat, repeat the disconnect and start a client
   with alias `Carol` before Alice reconnects. The server must reject
   Carol's `CONNECT`; Alice can still reclaim her seat within the window.
7. In a fresh active match, type `quit` in one player's terminal. The
   other player should receive `GAME_OVER` with a forfeit result.
   
## Final Project Video Walkthrough

[Watch the RPS Duel Final Project Video Walkthrough](https://youtu.be/icba1bH4CnQ)
   
