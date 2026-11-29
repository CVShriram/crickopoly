# Crickopoly: Ludo Cricket Monopoly (ruleset 9)

A Ludo board race where every manager moves **4 cricket keys** — **2 bowlers and 2 batsmen** — around a Ludo cross, buying blocks like Monopoly. Bowler blocks take wickets; batsman blocks take money and runs. First manager to bring all four keys home **without going broke** wins.

## The 30-second explanation

> Roll a die, pick one of your four keys and race it around the Ludo track. Land on an empty block and you can buy it. Bowler blocks are expensive; when a rival lands there they **lose a wicket**. Batsman blocks are cheap; when a rival lands there they **pay FC and runs to you**. Own all four blocks around a home lane to unlock a bonus. Get all 4 keys into your home column before anyone else — and never go broke — to win.

## Board

A classic **15 × 15 Ludo cross**:

- 4 corner bases, 4 coloured home columns, a centre trophy square.
- **52 track squares** in a clockwise loop; each is a buyable **block** or a **special** square.
- Track coordinates (row, col), index 0–51:
  `[(6,1),(6,2),(6,3),(6,4),(6,5),(5,6),(4,6),(3,6),(2,6),(1,6),(0,6),(0,7),(0,8),(1,8),(2,8),(3,8),(4,8),(5,8),(6,9),(6,10),(6,11),(6,12),(6,13),(6,14),(7,14),(8,14),(8,13),(8,12),(8,11),(8,10),(8,9),(9,8),(10,8),(11,8),(12,8),(13,8),(14,8),(14,7),(14,6),(13,6),(12,6),(11,6),(10,6),(9,6),(8,5),(8,4),(8,3),(8,2),(8,1),(8,0),(7,0),(6,0)]`
- Home columns (entry → final), colour order:
  - 0 red (top): `[(6,7),(5,7),(4,7),(3,7),(2,7),(1,7)]`
  - 1 green (right): `[(7,8),(7,9),(7,10),(7,11),(7,12),(7,13)]`
  - 2 yellow (bottom): `[(8,7),(9,7),(10,7),(11,7),(12,7),(13,7)]`
  - 3 blue (left): `[(7,6),(7,5),(7,4),(7,3),(7,2),(7,1)]`
  - Seats 4–5 reuse lanes 0 and 2 with their own colours and token badges.
- Gate (start) indices by seat: `[0, 13, 26, 39, 6, 32]`.

## Your four keys

Each manager gets exactly **2 bowlers + 2 batsmen**, named from real cricketers active 2015–2023 in `data52` (role and overall rating only — no photos, logos or league branding).

A key's `distance`:

| value | meaning |
|---|---|
| `-1` | in the base, waiting to enter |
| `0 … 51` | track square `(gate + distance) % 52` |
| `52 … 57` | home column square `distance - 52` |
| `58` | home — key finished |

- A key in the base needs a **6** to enter the track (it moves onto its gate and stops; a 6 grants another roll).
- A key already out moves `1–6`; overshooting home is allowed, capped at `58`.
- Landing on a rival key's track square sends that rival key back to its base (**Ludo capture**).
- Passing your own gate again pays **+100 FC and +50 runs**.

## Blocks and charges

Every track square except the specials is a block. Its type is fixed: even indices are **bowler blocks**, odd indices are **batsman blocks**.

| Block | Price | Rival landing pays |
|---|---|---|
| Bowler | **300 FC** | **1 wicket** and 40 runs to the owner |
| Batsman | **120 FC** | **min(60, visitor FC)** FC and the same amount as runs to the owner |

- If a batsman-block visitor has **0 FC**, they cannot pay: they lose **1 wicket** instead and are marked **broke**.
- FC is never negative. Bankrupt managers may keep racing but **cannot win**.
- Owning a block pays you nothing until a rival lands on it.

## Special squares

| Square | Effect |
|---|---|
| `cash` | +150 FC |
| `runs` | +50 runs |
| `free_hit` | roll again |
| `shortcut` | move 5 more squares (charges apply again) |
| `wicket_trap` | lose 1 wicket |
| `recovery` | gain 1 wicket (max 3) |
| `tax` | pay 50 FC to the bank (broke if you cannot) |
| `ghost` | bring one key from your base onto its gate |

Specials sit at indices `4, 7, 17, 20, 30, 33, 43, 46` and are not buyable. Gates `0, 6, 13, 26, 32, 39` never collide with them.

## Wickets and finishing

- Every manager starts with **3 wickets**. Reaching 0 means **out**: keys return to base and turns are skipped until the game ends.
- A manager wins by getting **all 4 keys to distance 58** with `broke = false` and `fc >= 0`.
- If only one manager is not out, they win if not broke; otherwise the winner is the manager with the most keys home, then most runs, then most FC.

## Rooms and safety

- 2–6 managers, human or bot, in persistent rooms with 5-character codes. Invites share the **code only** (`?code=XXXX&join=1`) — never a token or a URL with credentials.
- Sockets push state; saves survive refresh; the host can edit/re-rate real-player data without changing the board.
- Old ruleset saves (anything but 9) are hidden from the saved-room list.
- **Virtual FC and runs only.** No deposits, withdrawals, wagering, gambling or real-money prizes. Real player names are factual data only.
