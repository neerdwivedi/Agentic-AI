# Lab 7: Behavior Tree for a Campus Delivery Robot

Neer Dwivedi (24215217) · 6BDA · BDA403-6N Agentic AI

## Objective

Design and implement a behavior tree (BT) in Python with `py_trees` that controls an autonomous campus delivery robot, using sequences, a selector (fallback), decorators and a shared blackboard, and test how the robot reacts when conditions change.

## Scenario

A robot delivers a parcel from the campus office to a staff room. It must:

- go to the charging dock if the battery is below 20%
- pick up the parcel, move to the destination and deliver it
- take another route if an obstacle blocks the path
- return to the dock when the job is done

## Files

| File | Contents |
|---|---|
| `lab7_behavior_tree.py` | Behaviours, tree, blackboard, tick loop and the scenarios |
| `outputs/scenario_*.txt` | Full output of every run: the tree after each tick and a summary table |
| `docs/tree.txt` | Tree diagram (Unicode printout from `py_trees.display.unicode_tree`) |
| `docs/tree.dot` | The same tree in Graphviz format (render with Graphviz for an image) |
| `screenshots/` | Screenshots of the scenario runs |
| `requirements.txt` | `py_trees` and `pydot` |

## Installation and execution

Python 3.10 or later. No API key needed.

```bash
cd Lab7
pip install -r requirements.txt
python lab7_behavior_tree.py                            # all scenarios, 0.5 s between ticks
python lab7_behavior_tree.py --scenario obstacle        # one scenario: normal, low_battery, obstacle, low_mid_route
python lab7_behavior_tree.py --delay 0 --save           # fast; saves outputs/ and docs/tree.txt
```

Each run ticks the tree up to 20 times (`--ticks`), 0.5 s apart (`--delay`), prints the tree with `py_trees.display.unicode_tree(root, show_status=True)` after every tick, and stops early once the parcel is delivered and the robot is back at the dock.

## Tree design

```mermaid
flowchart TD
    R["? Robot<br/>Selector, no memory"] --> RC["→ Recharge if battery low<br/>Sequence, memory"]
    R --> D["→ Deliver parcel<br/>Sequence, memory"]
    R --> I["Idle at dock"]
    RC --> INV["Inverter: Battery low?"] --> B["BatteryOK"]
    RC --> G["GoToDock"]
    D --> PA["ParcelAvailable"]
    D --> OS["OneShot: Pick up once"] --> PP["PickParcel"]
    D --> RT["Retry ×3: Try another route"] --> FR["→ Follow a route<br/>Sequence, no memory"]
    FR --> PR["PlanRoute"]
    FR --> PC["PathClear"]
    FR --> M["MoveToDestination"]
    D --> DP["DeliverParcel"]
    D --> RD["ReturnToDock"]
```

Printout of the same tree (`docs/tree.txt`): `[o]` = selector, `{-}` and `[-]` = sequence with and without memory, `-^-` = decorator, `-->` = behaviour.

```
[o] Robot
    {-} Recharge if battery low
        -^- Battery low?
            --> BatteryOK
        --> GoToDock
    {-} Deliver parcel
        --> ParcelAvailable
        -^- Pick up once
            --> PickParcel
        -^- Try another route
            [-] Follow a route
                --> PlanRoute
                --> PathClear
                --> MoveToDestination
        --> DeliverParcel
        --> ReturnToDock
    --> Idle at dock
```

### Why this structure

- **Root Selector without memory:** every tick starts again from the first child, so the recharge branch is always checked first and can interrupt a delivery. This is what gives "recharge" priority.
- **Recharge Sequence with memory:** once `GoToDock` is RUNNING, the sequence returns straight to it, so the robot charges to 100% instead of leaving the dock as soon as the battery is just above 20%.
- **Deliver Sequence with memory:** the steps run in order and a finished step is not repeated while a later step is RUNNING.
- **Follow a route without memory:** `PathClear` is checked again on every tick while the robot moves, so an obstacle is noticed at once.

### Behaviours (Task 1)

All extend `py_trees.behaviour.Behaviour`, and every `update()` returns SUCCESS, FAILURE or RUNNING.

| Behaviour | Type | Returns |
|---|---|---|
| `BatteryOK` | Condition | SUCCESS if battery ≥ 20%, else FAILURE |
| `ParcelAvailable` | Condition | SUCCESS while the parcel is waiting or carried |
| `PathClear` | Condition | FAILURE if the chosen route is blocked (and records it), else SUCCESS |
| `GoToDock` | Action | RUNNING while driving to the dock and charging (+30% a tick), SUCCESS at 100% |
| `PickParcel` | Action | SUCCESS after picking up the parcel at the office |
| `PlanRoute` | Action | SUCCESS after choosing the first route not known to be blocked; FAILURE if all are blocked |
| `MoveToDestination` | Action | RUNNING for 2 ticks, SUCCESS on the 3rd; uses 5% battery each tick |
| `DeliverParcel` | Action | SUCCESS at the staff room, FAILURE anywhere else |
| `ReturnToDock` | Action | RUNNING for 2 ticks, SUCCESS on the 3rd; uses 5% battery each tick |
| `Idle at dock` | Action | SUCCESS (nothing to do) |

### Blackboard (Task 2)

| Key | Meaning | Written by | Read by |
|---|---|---|---|
| `battery` | Battery level, % | GoToDock, MoveToDestination, ReturnToDock | BatteryOK |
| `parcel` | `waiting`, `carried` or `delivered` | PickParcel, DeliverParcel | ParcelAvailable |
| `obstacle` | Obstacle flag for the current route | PathClear | (printed every tick) |
| `position` | Where the robot is | GoToDock, PickParcel, MoveToDestination, ReturnToDock | DeliverParcel, Idle |
| `route` | Route in use | PlanRoute | PathClear, MoveToDestination |
| `known_blocked` | Routes the robot found blocked | PathClear | PlanRoute |
| `progress` | Steps done on the current trip | MoveToDestination, GoToDock (resets it) | MoveToDestination |
| `blocked_routes` | The real obstacles (set by the scenario, the "world") | scenario setup | PathClear |

Each behaviour gets its own blackboard client and registers its keys as READ or WRITE, so py_trees refuses a write to a key the behaviour only declared for reading. No global variables hold state.

### Decorators (Task 3)

| Decorator | Wraps | Why |
|---|---|---|
| `Inverter` | `BatteryOK` | The recharge branch must run when the battery is **not** OK. Inverting the existing condition avoids writing a second "BatteryLow" condition that could disagree with it. |
| `Retry` (3 failures) | `Follow a route` | When `PathClear` fails, the blocked route is remembered and the route sequence is run again, so `PlanRoute` picks another route. After 3 failed attempts the delivery fails. |
| `OneShot` (on success) | `PickParcel` | If a recharge interrupts the delivery, the delivery sequence starts again from the top; OneShot returns its earlier SUCCESS instead of picking up the parcel a second time. |

## Scenario results (Task 5)

Full outputs, with the tree after every tick, are in `outputs/`. One tick runs the tree until a behaviour returns RUNNING, so several quick steps can happen in the same tick (for example: arrive, deliver and start returning).

### a) Normal delivery: start with 80% battery, all routes clear

| Tick | Running behaviour | Battery | Position | Parcel |
|---|---|---|---|---|
| 1 | MoveToDestination | 75% | route A, step 1/3 | carried |
| 2 | MoveToDestination | 70% | route A, step 2/3 | carried |
| 3 | ReturnToDock | 60% | returning, step 1/3 | delivered |
| 4 | ReturnToDock | 55% | returning, step 2/3 | delivered |
| 5 | ReturnToDock | 50% | dock | delivered |

Job complete in 5 ticks, 50% battery left.

### b) Low battery at the start: 15% battery

| Tick | Running behaviour | Battery | Position | Parcel |
|---|---|---|---|---|
| 1 | GoToDock | 10% | dock | waiting |
| 2 | GoToDock | 40% | dock | waiting |
| 3 | GoToDock | 70% | dock | waiting |
| 4 | GoToDock | 100% | dock | waiting |
| 5 | MoveToDestination | 95% | route A, step 1/3 | carried |
| 6 | MoveToDestination | 90% | route A, step 2/3 | carried |
| 7 | ReturnToDock | 80% | returning, step 1/3 | delivered |
| 8 | ReturnToDock | 75% | returning, step 2/3 | delivered |
| 9 | ReturnToDock | 70% | dock | delivered |

The recharge branch ran first. Job complete in 9 ticks, 70% battery left.

### c) Obstacle on the path: route A blocked, 80% battery

| Tick | Running behaviour | Battery | Position | Parcel | What happened |
|---|---|---|---|---|---|
| 1 | PathClear | 80% | office | carried | Obstacle on route A; Retry: 1 failure of 3 |
| 2 | MoveToDestination | 75% | route B, step 1/3 | carried | PlanRoute chose route B |
| 3 | MoveToDestination | 70% | route B, step 2/3 | carried | |
| 4 | ReturnToDock | 60% | returning, step 1/3 | delivered | |
| 5 | ReturnToDock | 55% | returning, step 2/3 | delivered | |
| 6 | ReturnToDock | 50% | dock | delivered | |

Job complete in 6 ticks, one more than the normal case.

### Extra: battery runs low during the trip, 25% battery

| Tick | Running behaviour | Battery | Position | Parcel |
|---|---|---|---|---|
| 1 | MoveToDestination | 20% | route A, step 1/3 | carried |
| 2 | MoveToDestination | 15% | route A, step 2/3 | carried |
| 3 | GoToDock | 10% | dock | carried |
| 4–6 | GoToDock | 40%, 70%, 100% | dock | carried |
| 7–8 | MoveToDestination | 95%, 90% | route A, steps 1–2 | carried |
| 9–11 | ReturnToDock | 80%, 75%, 70% | returning, then dock | delivered |

At tick 3 the root Selector found the battery below 20% and interrupted the running delivery. After charging, the delivery restarted; OneShot did not pick up the parcel again, and the trip started from the beginning.

## Observations and comparison with a finite state machine

In the normal case the root Selector skipped the recharge branch, because BatteryOK succeeded and the Inverter turned that into a failure. The delivery Sequence then picked up the parcel, drove route A, delivered it and returned to the dock in 5 ticks. With 15% battery at the start, the Inverter succeeded, so the recharge branch took priority: the robot drove to the dock and charged to 100% before the delivery began, finishing in 9 ticks. With route A blocked, PathClear failed and recorded the obstacle; the Retry decorator ran the route sequence again, PlanRoute chose route B, and the delivery took only one extra tick.

A behavior tree is easier to extend than a finite state machine because each behaviour is a self-contained node and priority comes from the tree's structure. In an FSM every state needs its own transitions, so adding "recharge" means drawing a low-battery arrow from every state, plus an arrow back to the right place afterwards. Here it was one branch placed first under the Selector. A new feature, such as using a lift, becomes a new subtree, and the existing nodes stay unchanged and reusable.

## Learning outcomes

- A Selector gives priorities (first child that does not fail wins); a Sequence gives steps in order (stops at the first that does not succeed).
- Memory on a composite decides whether a RUNNING child is resumed or the checks before it are run again; choosing it per composite changed how charging and obstacle checks behave.
- Decorators change a behaviour's result without changing its code: invert it, retry it, or run it once.
- A blackboard with READ/WRITE keys makes the data flow between behaviours explicit.

## Screenshots

> Add terminal screenshots of the three scenario runs (a, b, c) and the tree diagram to `screenshots/`.
