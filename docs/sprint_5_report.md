# Sprint 5 – Network Degradation and Final Testing

**CS 457 – Computer Networks and the Internet**  
**Project:** RPS Duel  
**Author:** Joanna Welch  
**Repository:** [RPS Duel](https://github.com/JoannaFrancis/rps-duel)
## Final Project Video Walkthrough

[Watch the RPS Duel Final Project Video Walkthrough]([https://youtu.be/gAH0zE1n4Js?si=1ljx2TT27LDz6pHz])

## Part A: Impairment & Stateful Reconnection Testing

### 1. Objective

The objective of Sprint 5 was to evaluate the resilience of RPS Duel under degraded network conditions in Cisco Modeling Labs (CML). Testing focused on TCP retransmissions, continued gameplay under latency and packet loss, and application-level recovery following a client disconnection without losing game state.

### 2. Network Degradation Configuration

The link between JW-R1 and JW-Server was configured with the following impairments. Applying the impairments to the server-facing link allowed traffic from both client subnets to experience the degraded network conditions.

| Parameter | Configuration |
| --- | --- |
| Affected link | JW-R1 GigabitEthernet0/2 to JW-Server eth0 |
| Latency | 100 ms |
| Jitter | 20 ms |
| Packet loss | 5% |
| Bandwidth limit | None (0 kbps setting) |

![Network impairment configuration](images/01_network_impairment_settings.png)

*Figure 1. CML link impairment configuration on the server-facing link.*

The tested topology consisted of one router and three endpoint nodes on separate IPv4 subnets:

| Node | IPv4 address | Role |
| --- | --- | --- |
| JW-Client1 | 192.168.10.3 | Player 1 (Bob) |
| JW-Client2 | 192.168.11.2 | Player 2 (Alice) |
| JW-Server | 192.168.20.100 | Authoritative game server |

A packet capture was started on the impaired server-facing link before connecting the clients and was maintained through the successful reconnection and game completion test.

### 3. Gameplay Under Degraded Network Conditions

The server was started using:

```bash
python3 server.py -p 8080
```

Both clients connected using the server hostname:

```bash
python3 client.py -i server.welch.edu -p 8080
```

The server listened on `0.0.0.0:8080` and accepted TCP connections from both client subnets despite the configured network impairments.

![Client connections under network degradation](images/02_degraded_network_connections.png)

*Figure 2. Initial server startup and successful client connections during degradation testing. This screenshot was collected during an earlier test run; the connection ports in the subsequent packet analysis correspond to the successful reconnection run.*

The players completed two rounds to establish a game state before deliberately disconnecting one client.

| Round | Bob | Alice | Winner | Score (Bob–Alice) |
| --- | --- | --- | --- | --- |
| 1 | Rock | Scissors | Bob | 1–0 |
| 2 | Scissors | Paper | Bob | 2–0 |

![Game state before disconnection](images/03_game_state_before_disconnect.png)

*Figure 3. Gameplay before disconnection, with Bob leading Alice 2–0 after two completed rounds.*

### 4. Stateful Disconnection and Reconnection

#### 4.1 Test procedure

After completing Round 2, Bob's client application was interrupted using `Ctrl+C` before submitting a move for Round 3. The client displayed a message explaining that the connection had been interrupted without forfeiting and that the player could reconnect using the same name within 60 seconds.

The server remained running while Bob restarted the client and entered the same player name. The reconnection was completed within the allowed window.

#### 4.2 Game-state preservation

![Successful stateful reconnection](images/06_successful_reconnection.png)

*Figure 4. Bob reconnects using the same player name. The server restores Player ID 1, Round 3, and the original score of 2–0. Gameplay resumes successfully.*

| State variable | Before disconnection | After reconnection | Result |
| --- | --- | --- | --- |
| Player name | Bob | Bob | Preserved |
| Player ID | 1 | 1 | Preserved |
| Current round | 3 | 3 | Preserved |
| Bob's score | 2 | 2 | Preserved |
| Alice's score | 0 | 0 | Preserved |

The client was able to submit a move for Round 3 after reconnecting. This demonstrates that the game state is maintained independently of the original TCP connection. The new socket provides transport for the returning player rather than requiring the match to restart.

#### 4.3 Server-side evidence

![Server disconnect and reconnection log](images/07_server_reconnection_log.png)

*Figure 5. Server log showing the original client connections, detection of Client 1's disconnection, and acceptance of a new TCP connection from Client 1.*

| Connection | Client IP address | Source port | Server port |
| --- | --- | --- | --- |
| Bob – original | 192.168.10.3 | 51906 | 8080 |
| Alice | 192.168.11.2 | 55478 | 8080 |
| Bob – reconnected | 192.168.10.3 | 53888 | 8080 |

The change in Bob's source port confirms that a separate TCP connection was established. Together with the client output, this demonstrates application-level state preservation across different transport-layer connections.

#### 4.4 Game completion

After reconnecting, both players continued through the remaining rounds.

| Round | Bob | Alice | Winner | Score (Bob–Alice) |
| --- | --- | --- | --- | --- |
| 3 | Paper | Scissors | Alice | 2–1 |
| 4 | Rock | Paper | Alice | 2–2 |
| 5 | Rock | Paper | Alice | 2–3 |

![Game completion following reconnection](images/08_game_completion_after_reconnection.png)

*Figure 6. Alice wins the match 3–2 after Bob successfully reconnects and gameplay resumes.*

The match reached its normal victory condition without requiring a server restart or resetting the scores. This verifies that the application remained functional through game completion under the tested network conditions.

#### 5. Wireshark Packet Capture Analysis

The packet capture was collected on the impaired link between JW-R1 and JW-Server. The capture includes the initial client connections, application traffic, Bob's disconnection and reconnection, and continued gameplay.

**Capture filename:** `sprint_5_degraded_network.pcap`

#### 5.1 TCP retransmissions

Wireshark display filter:

```text
tcp.port == 8080 && tcp.analysis.retransmission
```

![TCP retransmissions](images/09_tcp_retransmissions.png)

*Figure 7. TCP retransmissions during connection establishment and application data transfer under degraded network conditions.*

| Packet | Source | Destination | TCP flags | Observation |
| --- | --- | --- | --- | --- |
| 3 | 192.168.10.3:51906 | 192.168.20.100:8080 | SYN | Retransmission of the original connection request |
| 84 | 192.168.10.3:53888 | 192.168.20.100:8080 | PSH, ACK | Retransmission of 111 bytes of application data |

Packet 3 demonstrates recovery during connection establishment. Packet 84 demonstrates recovery during data transfer on the connection established after Bob rejoined the match. TCP retransmits data when it determines that acknowledgment or delivery has not occurred as expected. These retransmissions are consistent with the simulated network degradation.

#### 5.2 Duplicate acknowledgments

Wireshark display filter:

```text
tcp.port == 8080 && tcp.analysis.duplicate_ack
```

![TCP duplicate acknowledgment](images/10_tcp_duplicate_ack.png)

*Figure 8. Packet 86 shows a duplicate acknowledgment from the server to Client 1 on the reestablished TCP connection.*

Packet 86 originates from `192.168.20.100:8080` and is destined for `192.168.10.3:53888`. It repeats acknowledgment number 327, previously observed in packet 85. A duplicate acknowledgment indicates that the receiver's cumulative acknowledgment has not advanced. The surrounding traffic is consistent with acknowledgment of retransmitted data.

#### 5.3 TCP retransmission and recovery sequence

Wireshark display filter:

```text
frame.number >= 80 && frame.number <= 88
```

![TCP retransmission and recovery sequence](images/11_tcp_retransmission_sequence.png)

*Figure 9. Original application data transmission, retransmission, acknowledgment, and continued communication.*

| Packet | Event | Analysis |
| --- | --- | --- |
| 81 | Original transmission | Client 1 sends 111 bytes beginning at sequence number 216. |
| 84 | Retransmission | Client 1 retransmits the same data approximately 634 ms later. |
| 85 | Server response | Server acknowledges byte 327 and sends 677 bytes of application data. |
| 86 | Duplicate ACK | Server repeats acknowledgment number 327. |
| 87 | Client ACK | Client acknowledges the server's response. |
| 88 | Continued data transfer | Client sends another 111 bytes starting at sequence number 327. |

The server's cumulative acknowledgment is consistent with receipt of all 111 bytes: `216 + 111 = 327`. The subsequent exchange demonstrates that TCP communication continued following retransmission. The trace does not establish whether the original segment or its acknowledgment was lost, delayed, or otherwise not received in time; therefore, a specific cause cannot be conclusively assigned.

#### 5.4 TCP reconnection

Wireshark display filter:

```text
tcp.port == 8080 && tcp.flags.syn == 1
```

![TCP connection establishment packets](images/12_tcp_reconnection.png)

*Figure 10. Initial connections from both clients and a new connection from Client 1 following disconnection.*

| Packets | Client | Source port | Observation |
| --- | --- | --- | --- |
| 2–4 | Client 1 | 51906 | Initial SYN, SYN retransmission, and SYN-ACK |
| 13–14 | Client 2 | 55478 | Initial SYN and SYN-ACK |
| 49–50 | Client 1 | 53888 | New SYN and SYN-ACK after disconnection |

The different source ports correlate directly with the server-side connection log in Figure 5. The SYN filter excludes the final ACK, so the complete reconnection handshake is examined separately below.

#### 5.5 Complete TCP three-way handshake

Wireshark display filter:

```text
frame.number >= 49 && frame.number <= 51
```

![TCP reconnection three-way handshake](images/13_tcp_reconnection_handshake.png)

*Figure 11. Complete TCP three-way handshake establishing Bob's new connection.*

| Packet | Direction | TCP flags | Relative sequence | Relative acknowledgment |
| --- | --- | --- | --- | --- |
| 49 | Client 1 → Server | SYN | 0 | — |
| 50 | Server → Client 1 | SYN, ACK | 0 | 1 |
| 51 | Client 1 → Server | ACK | 1 | 1 |

The elapsed time between packets 49 and 51 was approximately 227 ms at the capture point. The completed handshake establishes a new TCP connection, not a continuation of the original socket. Game-state restoration occurs at the application layer after this connection is established.

#### 5.6 TCP timeouts, RTT and out-of-order delivery

Wireshark display filter:

```text
tcp.port == 8080 && tcp.analysis.ack_rtt >= 0.1
```

![TCP acknowledgment RTT analysis](images/14_tcp_rtt_delay_analysis.png)

*Figure 12. Frame 83 acknowledges frame 82; the expanded SEQ/ACK analysis reports an RTT of 100.280 ms and an initial RTT (iRTT) of 182.833 ms for this connection.*

| Event | Frames | Elapsed time | Interpretation |
| --- | --- | ---: | --- |
| Initial SYN retransmission | 2 → 3 | 1,005.829 ms | Consistent with a connection-establishment retransmission timeout |
| Application data retransmission | 81 → 84 | 633.901 ms | Consistent with timeout-driven recovery during gameplay |
| Gameplay data acknowledgment | 82 → 83 | 100.280 ms | Measured TCP acknowledgment RTT for data sent to Client 2 |
| Reconnection SYN to SYN-ACK | 49 → 50 | 106.141 ms | Observed interval between connection request and response |
| Complete reconnection handshake | 49 → 51 | 226.809 ms | Observed elapsed time for the three-way handshake |

The retransmission intervals were calculated from packet timestamps. They are consistent with timeout-driven retransmissions, but the capture does not expose the sender's internal retransmission timer or prove the precise cause of either retransmission. The acknowledgment RTT is a capture-point measurement, not a measurement of total application response time. The handshake duration is distinct from a single acknowledgment RTT.

A separate check using `tcp.port == 8080 && tcp.analysis.out_of_order` returned no matching packets. No out-of-order TCP segments were identified by Wireshark in this test. The duplicate acknowledgment in frame 86 is evidence of a repeated cumulative ACK, not by itself proof of out-of-order delivery. These results are consistent with TCP recovering from impairments while presenting an ordered byte stream to the application.

#### 5.7 Application-layer state resumption

Wireshark Follow TCP Stream (`tcp.stream eq 2`) reconstructs the newline-delimited JSON exchange over Bob's new connection.

![Application protocol state restoration payload](images/15_state_resume_payload.png)

*Figure 13. The returning client sends CONNECT with the alias Bob; the server replies with STATE_UPDATE containing restored: true, Player ID 1, Round 3, both original scores and move eligibility. Subsequent MOVE, MOVE_ACK and ROUND_RESULT messages confirm continued gameplay.*

| Message or field | Captured value | Purpose |
| --- | --- | --- |
| Client message type | `CONNECT` | Requests admission using the original alias |
| Client `payload.name` | `Bob` | Identifies the returning logical player |
| Server message type | `STATE_UPDATE` | Delivers the authoritative restored state |
| `player_id` | `1` | Preserves the original player identity |
| `round` | `3` | Resumes the unfinished round |
| `scores` | Bob: 2, Alice: 0 | Preserves both scores |
| `can_move` | `true` | Allows Bob to submit his next move |
| `has_submitted_move` | `false` | Indicates no move was previously submitted by Bob for this round |
| `restored` | `true` | Explicitly distinguishes restoration from an ordinary state update |

The implementation reuses the existing `STATE_UPDATE` message with a restoration flag rather than defining a separate message named `STATE_RESUME` as described in the assignment. It provides the functional state-resumption payload required by the rubric. The trace confirms the actual message name and fields; it does not establish that the instructor will accept the naming difference without qualification.

The next `MOVE` message submits paper for Round 3. The server replies with `MOVE_ACK`, then sends a `ROUND_RESULT` and the next `STATE_UPDATE`. This demonstrates that the new TCP connection is attached to the existing application session rather than starting a new game.

### 6. Testing Results and Limitations

| Test | Expected result | Observed result | Status |
| --- | --- | --- | --- |
| Connection under network degradation | Both clients connect to the server | Both clients connected successfully | Pass |
| Gameplay under network degradation | Players submit moves and receive results | Rounds completed and scores updated | Pass |
| TCP recovery | Communication continues following retransmission | SYN and data retransmissions observed; communication continued | Pass |
| Client disconnection | Server detects loss of client connection | Disconnect recorded in server log | Pass |
| Reconnection within 60 seconds | Returning player rejoins existing match | Bob successfully reconnected | Pass |
| State preservation | Player identity, round, and scores remain unchanged | Player ID 1, Round 3, score 2–0 restored | Pass |
| Game completion after reconnection | Match reaches normal victory condition | Alice won 3–2 | Pass |

The results demonstrate that RPS Duel remained operational under the tested conditions of 100 ms latency, 20 ms jitter, and 5% packet loss. TCP provided reliable data transfer through retransmission and acknowledgment, while the application provided stateful recovery when a TCP connection was interrupted entirely. The distinction between transport-layer reliability and application-layer state management was demonstrated by Bob establishing a new TCP connection while retaining his original game state.

The test verifies successful reconnection within the configured 60-second window. Expiration of that window was not independently documented in the successful test capture, so no verified timeout-expiration result is claimed here.

The server console shows the disconnect and new TCP connection, but does not explicitly print the retained state or a named socket exception in the captured output. The preserved state is instead corroborated by the returning client's console and the decoded server response. Client 2's immediate disconnect notification was not captured separately; its continued participation is demonstrated by the subsequent round results. Preservation of a previously submitted move was not exercised in this particular CML capture because Bob disconnected before submitting his Round 3 move. These are limits of the recorded evidence rather than claims of additional successful tests.

## Part B: Architectural Choices & Project Retrospective

### 7. Architectural Model Selection: Threads vs. Selectors

#### 7.1 Selected architecture

I chose a selector-based event loop for the game server rather than a separate worker thread for each connected player. RPS Duel uses a central server that maintains authoritative player identities, round progress, submitted moves and scores. The server multiplexes socket readiness events and processes incoming messages while keeping game-state transitions under a single control flow. The game is round-based: each player may submit one move for the active round, and the server determines the result after both moves are received.

TCP provides a reliable, ordered byte stream, but does not preserve message boundaries. The custom protocol therefore uses newline-delimited UTF-8 JSON messages. A receiver must accommodate partial messages and multiple messages arriving in the same read. The protocol fields, including `msg_type`, `player_id`, `payload` and `timestamp`, separate message interpretation from transport handling.

The logical player session is distinct from its current socket. During a temporary disconnect, the player seat remains reserved for the 60-second grace period, and the server retains the match rather than immediately discarding its progress. The reconnecting player uses the same alias to reclaim the reserved seat. The event-loop design also permits checking grace-period expiration without creating a separate timer thread for each player. Explicit forfeiture through `quit` is distinguished from a temporary interruption using `Ctrl+C`.

#### 7.2 Concurrency trade-offs

| Consideration | Thread-per-client architecture | Selector-based architecture |
| --- | --- | --- |
| Resource overhead | Each client thread requires stack memory and scheduling resources. | One event loop monitors multiple sockets, with per-connection buffers and session records. |
| Context switching | Operating-system scheduling may switch among client threads even for a small workload. | Readiness events are dispatched within one loop, reducing the need for thread scheduling. |
| Synchronization | Shared scores, moves and round transitions may require mutexes or locks; queues can serialize events or outgoing work. | Game-state mutations can be serialized in the event loop, reducing the need for locks around shared match state. |
| State isolation | Per-client local state is straightforward, but shared match state must be protected against races. | Connection-specific buffers and logical session records isolate client data while authoritative match state remains centralized. |
| Scalability | Straightforward for a few blocking connections; thread overhead increases as the number of clients grows. | Efficient for many mostly idle I/O-bound connections, subject to OS selector support and event-loop throughput. |
| Complexity | Blocking socket code can be easier to follow, but synchronization and lifecycle management become more complex. | Requires explicit readiness handling, buffering, disconnect cleanup and careful management of nonblocking writes. |
| Failure and latency | A blocked client thread need not block other clients, unless it holds shared locks. | A blocking operation or expensive handler can delay every client; handlers should return promptly. |

For a two-player game, either model could be adequate. I selected selectors primarily for deterministic management of shared game state, not because two connections demand high scalability. Serializing transitions simplifies enforcement of one move per player per round, score updates, and seat reservations during reconnection. If the game were expanded to multiple rooms or CPU-intensive game logic, additional isolation or worker processes could be useful. Outbound message queues and write-readiness handling would be important if slow receivers became a bottleneck.

### 8. Python Standard Library Choices and Rationale

The following table documents the standard-library components established by the project design and observed implementation behavior. The complete final import blocks could not be independently inspected for this report, so the table is not asserted to be an exhaustive inventory of literal imports.

| Library | Role in RPS Duel | Rationale |
| --- | --- | --- |
| `socket` | TCP client/server transport, hostname resolution, listening and accepted connections | Provides direct access to TCP sockets and connection errors without introducing a high-level networking framework. |
| `argparse` | Client `-i` and `-p`, server `-p`, and help flags | Provides consistent command-line parsing and generated help documentation, supporting deployment on separate CML endpoints. |
| `selectors` | Server socket readiness multiplexing | Supports an event-driven concurrency model and centralized game-state management without requiring one server thread per client. |
| `json` | Serialization and parsing of custom protocol messages | Provides structured, portable messages with explicit message types and payload fields. Newline framing separates messages in the TCP stream. |

Timekeeping is also necessary for message timestamps and the 60-second reservation deadline; the exact timing-library import and clock implementation should be verified against the final source. A monotonic clock is preferable for elapsed-time deadlines because wall-clock adjustments should not change a player's grace period. Threading is discussed as an alternative server concurrency model, not represented as a verified import.

### 9. Project Retrospective

#### 9.1 What went right

- **Design-first protocol:** Defining message types and payload structures before implementing the socket code made the JSON exchanges interpretable in Wireshark and made the distinction between transport and application state explicit.
- **Centralized game state:** The server controls round resolution and scores, allowing both players to remain synchronized and allowing a returning player to recover the authoritative state.
- **Network deployment:** The one-router topology connects three distinct IPv4 subnets. Both clients reached the server using its DNS hostname rather than a hardcoded destination IP address. Applying impairments to the server-facing link subjected both clients' game traffic to the test conditions.
- **Resilience:** The observed TCP retransmissions and duplicate acknowledgment did not prevent continued gameplay. When Bob's original socket was interrupted, the application recovered his identity, round and scores over a new TCP connection, and the match completed normally.
- **Layered evidence:** Console output, server connection logs and packet captures provide complementary evidence. Source ports correlate the transport connections with the server logs, and the decoded JSON stream independently confirms the state-restoration fields.

#### 9.2 What could be improved

- **Deployment reproducibility:** An earlier deployment issue involved a missing IP address on a router interface and failed DHCP acquisition. Verifying interface addressing, DHCP leases, DNS resolution and connectivity before testing would reduce troubleshooting time.
- **Reconnection testing and observability:** An initial reconnection attempt did not succeed before the expected reservation window expired. More explicit server logs showing the reserved player, retained state, remaining grace period, socket reattachment and opponent notification would make failures easier to diagnose and would strengthen the evidence. Automated tests should cover both expiry and successful restoration, including a disconnect after a move has already been submitted.
- **Session authentication:** Reconnection by player alias is convenient for a classroom demonstration, but an alias alone is not proof of identity. A securely generated reconnect token associated with each logical player session, protected in transit by TLS, would reduce the risk of another client claiming a reserved seat. The observed test does not establish resistance to alias impersonation.
- **Protocol refinement:** Reusing `STATE_UPDATE` avoids adding another message shape, but an explicit `STATE_RESUME` type could make the transition more apparent and match the assignment terminology exactly. Any change should be reflected in the protocol specification, FSM, client and server together.
- **Performance and robustness:** Additional testing across varied latency, jitter and loss values, slow receivers, fragmented JSON messages and repeated reconnect attempts would provide a broader resilience assessment. For larger workloads, bounded per-client buffers, outgoing queues and nonblocking write handling should be evaluated to prevent one slow client from delaying the event loop.
- **Future features:** Multiple independent game rooms, session authentication, persistent match recovery across server restarts and a richer terminal interface could extend the project beyond the current two-player scope. These are proposed improvements rather than implemented capabilities.

### 10. Final Conclusion

RPS Duel demonstrates the relationship between transport-layer reliability and application-layer resilience. TCP recovered from retransmissions during impaired communication, but establishing a new TCP connection alone could not restore game progress. The server's logical session management enabled Bob to reconnect as Player 1 in Round 3 with the original 2–0 score, and both players completed the match. The selector-based design supports centralized state transitions while serving concurrent clients. The recorded test demonstrates successful recovery under the specified impairment settings; it does not establish resilience under every possible network failure or authenticate a returning player's identity.
