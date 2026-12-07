"""Selector-based TCP server for a two-player Rock-Paper-Scissors Duel."""

import argparse
import json
import selectors
import socket
import sys
import time
from dataclasses import dataclass, field


MIN_PORT = 1024
MAX_PORT = 65535
WINNING_SCORE = 3
RECONNECT_GRACE_SECONDS = 60
VALID_MOVES = {"rock", "paper", "scissors"}
BEATS = {
    "rock": "scissors",
    "paper": "rock",
    "scissors": "paper",
}


def valid_port(value):
    port = int(value)

    if port < MIN_PORT or port > MAX_PORT:
        raise argparse.ArgumentTypeError(
            f"Port must be between {MIN_PORT} and {MAX_PORT}."
        )

    return port


# Encode one JSON message per newline-delimited TCP frame.
def make_message(msg_type, payload=None, player_id=None):
    message = {
        "msg_type": msg_type,
        "player_id": player_id,
        "payload": payload or {},
        "timestamp": time.time(),
    }

    return (json.dumps(message) + "\n").encode("utf-8")


@dataclass
class Client:
    sock: socket.socket
    address: tuple
    read_buffer: bytearray = field(default_factory=bytearray)
    write_buffer: bytearray = field(default_factory=bytearray)
    player_id: int = None
    name: str = ""
    connection_state: str = "CONNECTED"
    reconnect_deadline: float = None
    close_after_write: bool = False


# The server is authoritative for all round and score state.
class RpsServer:
    def __init__(self, port):
        self.port = port
        self.selector = selectors.DefaultSelector()
        self.listener = None
        self.clients = {}
        self.players = []
        self.state = "WAITING_FOR_PLAYERS"
        self.round_number = 1
        self.moves = {}
        self.scores = {1: 0, 2: 0}
        self.match_finished = False
        self.match_result = None

    def run(self):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("0.0.0.0", self.port))
        self.listener.listen()
        self.listener.setblocking(False)

        self.selector.register(
            self.listener,
            selectors.EVENT_READ,
            data=None,
        )

        print(f"Server listening on 0.0.0.0:{self.port}")
        print("Waiting for two players. Press Ctrl+C to stop.")

        try:
            while True:
                # A selector lets one event loop serve both clients
                # without blocking.
                events = self.selector.select(timeout=1)

                for key, mask in events:
                    if key.data is None:
                        self.accept_client()
                    else:
                        self.service_client(key.data, mask)

                self.expire_disconnected_players()

        except KeyboardInterrupt:
            print("\nServer stopped.")

        finally:
            self.close()

    def accept_client(self):
        client_sock, address = self.listener.accept()
        client_sock.setblocking(False)

        client = Client(client_sock, address)
        self.clients[client_sock] = client

        self.selector.register(
            client_sock,
            selectors.EVENT_READ,
            data=client,
        )

        print(f"TCP connection from {address[0]}:{address[1]}")

    def service_client(self, client, mask):
        if mask & selectors.EVENT_READ:
            self.read_client(client)

        if client.sock not in self.clients:
            return

        if mask & selectors.EVENT_WRITE:
            self.write_client(client)

    def read_client(self, client):
        try:
            chunk = client.sock.recv(4096)
        except BlockingIOError:
            return
        except (ConnectionResetError, OSError) as error:
            self.remove_client(
                client,
                f"Read error: {error}",
                temporary=True,
            )
            return

        # An empty recv means the client closed its TCP connection.
        if not chunk:
            self.remove_client(
                client,
                "Client disconnected",
                temporary=True,
            )
            return

        # TCP is a byte stream, so buffer chunks until a full JSON frame arrives.
        client.read_buffer.extend(chunk)

        while True:
            newline = client.read_buffer.find(b"\n")

            if newline < 0:
                return

            raw_message = bytes(client.read_buffer[:newline])
            del client.read_buffer[:newline + 1]

            if not raw_message:
                continue

            try:
                message = json.loads(raw_message.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self.remove_client(
                    client,
                    "Malformed or incomplete JSON message",
                    temporary=True,
                )
                return

            if not isinstance(message, dict):
                self.remove_client(
                    client,
                    "Malformed JSON message",
                    temporary=True,
                )
                return

            self.expire_disconnected_players()
            self.handle_message(client, message)

            if client.sock not in self.clients or client.close_after_write:
                return

    def write_client(self, client):
        try:
            sent = client.sock.send(client.write_buffer)
        except BlockingIOError:
            return
        except (BrokenPipeError, ConnectionResetError, OSError) as error:
            self.remove_client(
                client,
                f"Write error: {error}",
                temporary=True,
            )
            return

        del client.write_buffer[:sent]
        if not client.write_buffer and client.close_after_write:
            self.remove_client(client, "Rejected connection")
            return
        self.update_selector_events(client)

    def handle_message(self, client, message):
        msg_type = message.get("msg_type")
        payload = message.get("payload", {})

        if msg_type == "CONNECT":
            self.connect_player(client, payload)

        elif msg_type == "MOVE":
            self.record_move(client, payload)

        elif msg_type == "DISCONNECT":
            self.remove_client(client, "Client quit")

        else:
            self.send_error(client, "Unknown message type.")

    def connect_player(self, client, payload):
        if client.player_id is not None:
            self.send_error(client, "You already joined the game.")
            return

        if not isinstance(payload, dict):
            self.send_error(client, "CONNECT payload must be an object.")
            return

        name = payload.get("name", "")

        if not isinstance(name, str):
            self.send_error(client, "Player name must be text.")
            return

        name = name.strip()[:24]
        if not name:
            existing_names = {player.name for player in self.players}
            fallback_number = 1
            name = f"Player {fallback_number}"
            while name in existing_names:
                fallback_number += 1
                name = f"Player {fallback_number}"

        self.expire_disconnected_players()

        existing = next(
            (player for player in self.players if player.name == name),
            None,
        )

        if existing is not None:
            if (
                existing.connection_state != "TEMPORARILY_DISCONNECTED"
                or existing.reconnect_deadline is None
                or time.monotonic() >= existing.reconnect_deadline
            ):
                self.reject_client(
                    client,
                    "That player name is already in use.",
                )
                return

            existing_index = self.players.index(existing)
            client.player_id = existing.player_id
            client.name = existing.name
            client.connection_state = "CONNECTED"
            self.players[existing_index] = client

            self.send_state_snapshot(client)
            for opponent in self.players:
                if opponent is not client:
                    self.queue_message(
                        opponent,
                        "STATE_UPDATE",
                        {
                            "message": f"{client.name} reconnected.",
                            "round": self.round_number,
                            "scores": self.score_summary(),
                        },
                    )

            if self.match_finished and self.match_result is not None:
                self.queue_message(
                    client,
                    "GAME_OVER",
                    {
                        **self.match_result,
                        "scores": self.score_summary(),
                    },
                )
            elif self.state == "LOBBY_WAIT":
                self.queue_message(
                    client,
                    "LOBBY_WAIT",
                    {"message": "Waiting for Player 2..."},
                )
            return

        if self.match_finished or len(self.players) >= 2:
            self.reject_client(client, "This two-player game is full.")
            return

        if any(
            player.connection_state == "TEMPORARILY_DISCONNECTED"
            for player in self.players
        ):
            self.reject_client(
                client,
                "A disconnected player's seat is reserved.",
            )
            return

        occupied_ids = {player.player_id for player in self.players}
        client.player_id = next(
            player_id
            for player_id in (1, 2)
            if player_id not in occupied_ids
        )
        client.name = name or f"Player {client.player_id}"
        self.players.append(client)

        self.queue_message(
            client,
            "STATE_UPDATE",
            {
                "message": f"Joined as {client.name}.",
                "player_id": client.player_id,
                "round": self.round_number,
                "can_move": False,
            },
        )

        if (
            len(self.players) < 2
            or any(player.sock is None for player in self.players)
        ):
            self.state = "LOBBY_WAIT"

            self.queue_message(
                client,
                "LOBBY_WAIT",
                {"message": "Waiting for Player 2..."},
            )
            return

        self.start_game()

    def reject_client(self, client, message):
        client.close_after_write = True
        self.send_error(client, message)

    def send_state_snapshot(self, client):
        has_submitted_move = client.player_id in self.moves
        can_move = (
            self.state == "WAITING_FOR_MOVES"
            and not self.match_finished
            and not has_submitted_move
        )
        self.queue_message(
            client,
            "STATE_UPDATE",
            {
                "message": f"Reconnected as {client.name}; game state restored.",
                "player_id": client.player_id,
                "round": self.round_number,
                "scores": self.score_summary(),
                "can_move": can_move,
                "has_submitted_move": has_submitted_move,
                "restored": True,
            },
        )

    def start_game(self):
        self.state = "WAITING_FOR_MOVES"
        self.round_number = 1
        self.moves.clear()
        self.scores = {1: 0, 2: 0}
        self.match_result = None

        self.broadcast(
            "GAME_START",
            {
                "message": "Both players joined. First to 3 wins.",
                "round": self.round_number,
                "scores": self.score_summary(),
            },
        )

        self.broadcast(
            "STATE_UPDATE",
            {
                "message": "Round 1: choose rock, paper, or scissors.",
                "round": self.round_number,
                "can_move": True,
                "scores": self.score_summary(),
            },
        )

    def record_move(self, client, payload):
        if client.player_id is None:
            self.send_error(client, "Send CONNECT before MOVE.")
            return

        if self.state != "WAITING_FOR_MOVES":
            self.send_error(client, "Moves are not allowed right now.")
            return

        if not isinstance(payload, dict):
            self.send_error(client, "MOVE payload must be an object.")
            return

        move = payload.get("move", "")

        if not isinstance(move, str) or move.lower() not in VALID_MOVES:
            self.send_error(
                client,
                "Your move must be rock, paper, or scissors.",
            )
            return

        if payload.get("round") not in (None, self.round_number):
            self.send_error(client, "That move belongs to another round.")
            return

        if client.player_id in self.moves:
            self.send_error(client, "Only one move is allowed per round.")
            return

        self.moves[client.player_id] = move.lower()

        self.queue_message(
            client,
            "MOVE_ACK",
            {
                "message": "Move received. Waiting for the other player."
            },
        )

        # Keep moves hidden until both players have submitted one.
        if len(self.moves) < 2:
            self.queue_message(
                client,
                "STATE_UPDATE",
                {
                    "message": "Waiting for the other player's move...",
                    "round": self.round_number,
                    "can_move": False,
                    "scores": self.score_summary(),
                },
            )
            return

        # Both moves are present, so the server resolves the round.
        self.evaluate_round()

    def evaluate_round(self):
        player_one, player_two = self.players

        move_one = self.moves[player_one.player_id]
        move_two = self.moves[player_two.player_id]
        winner_id = None

        if move_one != move_two:
            if BEATS[move_one] == move_two:
                winner_id = player_one.player_id
            else:
                winner_id = player_two.player_id

            self.scores[winner_id] += 1

        if winner_id is None:
            result = f"Round {self.round_number} is a tie."
        else:
            winner = self.player_for_id(winner_id)
            result = f"{winner.name} wins round {self.round_number}."

        self.broadcast(
            "ROUND_RESULT",
            {
                "round": self.round_number,
                "moves": {
                    str(player_one.player_id): move_one,
                    str(player_two.player_id): move_two,
                },
                "winner_id": winner_id,
                "message": result,
                "scores": self.score_summary(),
            },
        )

        if winner_id and self.scores[winner_id] == WINNING_SCORE:
            winner = self.player_for_id(winner_id)

            self.match_finished = True
            self.state = "CLEANUP"
            self.match_result = {
                "message": f"{winner.name} wins the match!",
                "winner_id": winner_id,
            }

            self.broadcast(
                "GAME_OVER",
                {
                    **self.match_result,
                    "scores": self.score_summary(),
                },
            )
            return

        self.moves.clear()
        self.round_number += 1

        self.broadcast(
            "STATE_UPDATE",
            {
                "message": (
                    f"Round {self.round_number}: "
                    "choose rock, paper, or scissors."
                ),
                "round": self.round_number,
                "can_move": True,
                "scores": self.score_summary(),
            },
        )

    def remove_client(self, client, reason, temporary=False):
        if client.sock not in self.clients:
            return

        opponents = [
            player for player in self.players
            if player is not client
        ]

        game_active = (
            self.state == "WAITING_FOR_MOVES"
            and not self.match_finished
        )

        if (
            not temporary
            and client.player_id is not None
            and opponents
            and game_active
        ):
            winner = opponents[0]

            self.match_finished = True
            self.state = "CLEANUP"
            self.match_result = {
                "message": f"{client.name} quit. You win by forfeit.",
                "winner_id": winner.player_id,
            }

            self.queue_message(
                winner,
                "GAME_OVER",
                {
                    **self.match_result,
                    "scores": self.score_summary(),
                },
            )

        try:
            self.selector.unregister(client.sock)
        except (KeyError, ValueError):
            pass

        self.clients.pop(client.sock, None)

        try:
            client.sock.close()
        except OSError:
            pass

        if temporary and client.player_id is not None:
            client.sock = None
            client.read_buffer.clear()
            client.write_buffer.clear()
            client.reconnect_deadline = (
                time.monotonic() + RECONNECT_GRACE_SECONDS
            )
            client.connection_state = "TEMPORARILY_DISCONNECTED"
            for opponent in opponents:
                self.queue_message(
                    opponent,
                    "STATE_UPDATE",
                    {
                        "message": (
                            f"{client.name} disconnected unexpectedly. "
                            "Reconnect within 60 seconds to resume."
                        ),
                        "round": self.round_number,
                        "scores": self.score_summary(),
                    },
                )
        elif client in self.players:
            client.connection_state = "DISCONNECTED"
            self.players.remove(client)
            client.sock = None

        print(f"Client {client.address} disconnected: {reason}")

        self.reset_if_all_reservations_expired()

    def expire_disconnected_players(self):
        now = time.monotonic()
        for player in list(self.players):
            if (
                player.connection_state != "TEMPORARILY_DISCONNECTED"
                or player.reconnect_deadline is None
                or now < player.reconnect_deadline
            ):
                continue

            player.reconnect_deadline = None
            player.connection_state = "EXPIRED"
            print(f"Reconnect window expired for {player.name}.")

            if self.state == "LOBBY_WAIT":
                self.players.remove(player)
                if not self.players:
                    self.reset_game()
                continue

            if self.state == "WAITING_FOR_MOVES" and not self.match_finished:
                winner = next(
                    (other for other in self.players if other is not player),
                    None,
                )
                self.match_finished = True
                self.state = "CLEANUP"
                if winner is not None:
                    self.match_result = {
                        "message": (
                            f"{player.name} did not reconnect in time. "
                            f"{winner.name} wins by forfeit."
                        ),
                        "winner_id": winner.player_id,
                    }
                    self.queue_message(
                        winner,
                        "GAME_OVER",
                        {
                            **self.match_result,
                            "scores": self.score_summary(),
                        },
                    )
                else:
                    self.match_result = {
                        "message": (
                            f"{player.name} did not reconnect in time. "
                            "The match is over."
                        ),
                        "winner_id": None,
                    }

        self.reset_if_all_reservations_expired()

    def reset_if_all_reservations_expired(self):
        if (
            not self.clients
            and all(
                player.connection_state == "EXPIRED"
                for player in self.players
            )
        ):
            self.reset_game()

    def reset_game(self):
        self.players.clear()
        self.moves.clear()
        self.scores = {1: 0, 2: 0}
        self.round_number = 1
        self.match_finished = False
        self.match_result = None
        self.state = "WAITING_FOR_PLAYERS"

        print("Ready for two new players.")

    def queue_message(self, client, msg_type, payload=None):
        if client.sock is None or client.sock not in self.clients:
            return

        client.write_buffer.extend(
            make_message(msg_type, payload, client.player_id)
        )

        self.update_selector_events(client)

    def broadcast(self, msg_type, payload):
        for client in list(self.players):
            self.queue_message(client, msg_type, payload)

    def send_error(self, client, message):
        self.queue_message(
            client,
            "ERROR",
            {"message": message},
        )

    def update_selector_events(self, client):
        if client.sock is None or client.sock not in self.clients:
            return

        events = selectors.EVENT_READ

        if client.write_buffer:
            events |= selectors.EVENT_WRITE

        self.selector.modify(
            client.sock,
            events,
            data=client,
        )

    def player_for_id(self, player_id):
        for player in self.players:
            if player.player_id == player_id:
                return player

        return None

    def score_summary(self):
        return {
            str(player.player_id): {
                "name": player.name,
                "score": self.scores.get(player.player_id, 0),
            }
            for player in self.players
        }

    def close(self):
        for client in list(self.clients.values()):
            self.remove_client(
                client,
                "Server shutdown",
                temporary=True,
            )

        if self.listener is not None:
            try:
                self.selector.unregister(self.listener)
            except (KeyError, ValueError):
                pass

            self.listener.close()

        self.selector.close()


def main():
    parser = argparse.ArgumentParser(
        description="Rock-Paper-Scissors Duel server"
    )
    parser.add_argument(
        "-p",
        required=True,
        type=valid_port,
        metavar="PORT",
        help="Listening TCP port (1024-65535).",
    )
    args = parser.parse_args()

    try:
        server = RpsServer(args.p)
        server.run()
    except OSError as error:
        print(f"[ERROR] Could not start server: {error}")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())