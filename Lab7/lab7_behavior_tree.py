"""
Lab 7: Behavior tree for a campus delivery robot (py_trees)

The robot carries a parcel from the campus office to a staff room and returns to
its charging dock. The behaviour tree decides what it does on every tick:

    Robot (Selector, no memory: re-checks priorities every tick)
    ├── Recharge if battery low (Sequence, memory)
    │   ├── Battery low?  = Inverter(BatteryOK)
    │   └── GoToDock      (moves to the dock, then charges to 100%)
    ├── Deliver parcel (Sequence, memory)
    │   ├── ParcelAvailable
    │   ├── Pick up once  = OneShot(PickParcel)
    │   ├── Try routes    = Retry(Follow a route, 3 attempts)
    │   │   └── Follow a route (Sequence, no memory)
    │   │       ├── PlanRoute
    │   │       ├── PathClear
    │   │       └── MoveToDestination
    │   ├── DeliverParcel
    │   └── ReturnToDock
    └── Idle at dock

All shared state (battery, parcel status, obstacle flag, position, route) lives on
the py_trees blackboard. No behaviour uses global variables for state.

Run:
    python lab7_behavior_tree.py                       # all three scenarios
    python lab7_behavior_tree.py --scenario obstacle   # one scenario
    python lab7_behavior_tree.py --delay 0 --save      # fast, and save outputs/
"""
import argparse
import sys
import time
from pathlib import Path

import py_trees
from py_trees.common import Access, OneShotPolicy, Status

HERE = Path(__file__).resolve().parent

# ----------------------------------------------------------------- settings
LOW_BATTERY = 20     # below this (in %) the robot must recharge
MOVE_COST = 5        # battery used per tick while moving (%)
CHARGE_RATE = 30     # battery gained per tick on the dock (%)
TRIP_TICKS = 3       # ticks to drive from the office to the staff room (and back)
ROUTES = ["route A", "route B"]          # route A = main corridor, route B = side corridor

SCENARIOS = {
    "normal": {
        "title": "a) Normal delivery",
        "battery": 80, "blocked_routes": [],
    },
    "low_battery": {
        "title": "b) Low battery at the start",
        "battery": 15, "blocked_routes": [],
    },
    "obstacle": {
        "title": "c) Obstacle on the path",
        "battery": 80, "blocked_routes": ["route A"],
    },
    # Not required by the lab: shows the recharge branch interrupting a running
    # delivery, and OneShot keeping the parcel from being picked up twice.
    "low_mid_route": {
        "title": "Extra) Battery runs low during the trip",
        "battery": 25, "blocked_routes": [],
    },
}


# ----------------------------------------------------------------- base class
class RobotBehaviour(py_trees.behaviour.Behaviour):
    """A behaviour with its own blackboard client.

    Each subclass lists the keys it only reads (READS) and the keys it changes
    (WRITES). py_trees then enforces this: writing a READ key raises an error,
    which keeps the data flow of the tree explicit.
    """
    READS: tuple = ()
    WRITES: tuple = ()

    def __init__(self, name: str):
        super().__init__(name)
        self.bb = self.attach_blackboard_client(name=name)
        for key in self.READS:
            self.bb.register_key(key=key, access=Access.READ)
        for key in self.WRITES:
            self.bb.register_key(key=key, access=Access.WRITE)


# ----------------------------------------------------------------- conditions
# Conditions only check the world: SUCCESS = true, FAILURE = false. Never RUNNING.

class BatteryOK(RobotBehaviour):
    READS = ("battery",)

    def update(self):
        ok = self.bb.battery >= LOW_BATTERY
        self.feedback_message = f"battery {self.bb.battery}%"
        return Status.SUCCESS if ok else Status.FAILURE


class ParcelAvailable(RobotBehaviour):
    """True while there is a parcel to deliver (waiting at the office or carried)."""
    READS = ("parcel",)

    def update(self):
        self.feedback_message = f"parcel {self.bb.parcel}"
        return Status.SUCCESS if self.bb.parcel in ("waiting", "carried") else Status.FAILURE


class PathClear(RobotBehaviour):
    """Checks the chosen route with the robot's sensor.

    It writes what it sensed to the blackboard: the obstacle flag, and the route
    into known_blocked so that PlanRoute picks a different route next time.
    """
    READS = ("route", "blocked_routes")
    WRITES = ("obstacle", "known_blocked")

    def update(self):
        self.bb.obstacle = self.bb.route in self.bb.blocked_routes
        if self.bb.obstacle:
            if self.bb.route not in self.bb.known_blocked:
                self.bb.known_blocked = self.bb.known_blocked + [self.bb.route]
            self.feedback_message = f"obstacle on {self.bb.route}"
            return Status.FAILURE
        self.feedback_message = f"{self.bb.route} clear"
        return Status.SUCCESS


# ----------------------------------------------------------------- actions
# Actions change the world. They may take several ticks (RUNNING).

class GoToDock(RobotBehaviour):
    """Drive to the dock (1 tick), then charge until the battery is full."""
    WRITES = ("battery", "position", "progress")

    def update(self):
        if self.bb.position != "dock":
            self.bb.position = "dock"
            self.bb.progress = 0        # a trip that was cut short starts again from the office
            self.bb.battery = max(0, self.bb.battery - MOVE_COST)
            self.feedback_message = "driving to the dock"
            return Status.RUNNING
        self.bb.battery = min(100, self.bb.battery + CHARGE_RATE)
        if self.bb.battery < 100:
            self.feedback_message = f"charging, {self.bb.battery}%"
            return Status.RUNNING
        self.feedback_message = "fully charged"
        return Status.SUCCESS


class PickParcel(RobotBehaviour):
    WRITES = ("parcel", "position")

    def update(self):
        self.bb.position = "office"
        self.bb.parcel = "carried"
        self.feedback_message = "parcel picked up at the office"
        return Status.SUCCESS


class PlanRoute(RobotBehaviour):
    """Choose the first route not known to be blocked."""
    READS = ("known_blocked",)
    WRITES = ("route",)

    def update(self):
        free = [r for r in ROUTES if r not in self.bb.known_blocked]
        if not free:
            self.feedback_message = "every route is blocked"
            return Status.FAILURE
        self.bb.route = free[0]
        self.feedback_message = f"using {self.bb.route}"
        return Status.SUCCESS


class MoveToDestination(RobotBehaviour):
    """Drive along the route: RUNNING for TRIP_TICKS ticks, using battery each tick."""
    READS = ("route",)
    WRITES = ("battery", "position", "progress")

    def update(self):
        self.bb.progress += 1
        self.bb.battery = max(0, self.bb.battery - MOVE_COST)
        if self.bb.progress < TRIP_TICKS:
            self.bb.position = f"{self.bb.route}, step {self.bb.progress}/{TRIP_TICKS}"
            self.feedback_message = f"moving, step {self.bb.progress}/{TRIP_TICKS}"
            return Status.RUNNING
        self.bb.position = "staff room"
        self.feedback_message = "arrived at the staff room"
        return Status.SUCCESS


class DeliverParcel(RobotBehaviour):
    READS = ("position",)
    WRITES = ("parcel",)

    def update(self):
        if self.bb.position != "staff room":
            self.feedback_message = "not at the staff room"
            return Status.FAILURE
        self.bb.parcel = "delivered"
        self.feedback_message = "parcel handed over"
        return Status.SUCCESS


class ReturnToDock(RobotBehaviour):
    WRITES = ("battery", "position")

    def initialise(self):
        self.steps = 0          # reset every time the action starts again

    def update(self):
        self.steps += 1
        self.bb.battery = max(0, self.bb.battery - MOVE_COST)
        if self.steps < TRIP_TICKS:
            self.bb.position = f"returning, step {self.steps}/{TRIP_TICKS}"
            self.feedback_message = f"returning, step {self.steps}/{TRIP_TICKS}"
            return Status.RUNNING
        self.bb.position = "dock"
        self.feedback_message = "back at the dock"
        return Status.SUCCESS


class IdleAtDock(RobotBehaviour):
    """Lowest priority: nothing to deliver, so wait."""
    READS = ("position",)

    def update(self):
        self.feedback_message = f"no job, waiting at the {self.bb.position}"
        return Status.SUCCESS


# ----------------------------------------------------------------- the tree
def build_tree() -> py_trees.behaviour.Behaviour:
    # Decorator 1, Inverter: the recharge branch must run when the battery is NOT
    # OK. Inverting BatteryOK reuses the same condition instead of writing a
    # second "BatteryLow" condition that could disagree with it.
    battery_low = py_trees.decorators.Inverter(name="Battery low?", child=BatteryOK("BatteryOK"))

    # memory=True: once GoToDock is RUNNING the sequence goes straight back to
    # it, so charging continues to 100% instead of stopping as soon as the
    # battery is just above 20%.
    recharge = py_trees.composites.Sequence(
        name="Recharge if battery low", memory=True,
        children=[battery_low, GoToDock("GoToDock")])

    # Decorator 2, OneShot: pick up the parcel only once. If a recharge
    # interrupts the delivery, the sequence starts again from the top, and
    # OneShot returns its earlier SUCCESS instead of picking the parcel twice.
    pick_once = py_trees.decorators.OneShot(
        name="Pick up once", child=PickParcel("PickParcel"),
        policy=OneShotPolicy.ON_SUCCESSFUL_COMPLETION)

    # memory=False: PathClear is checked again on every tick while moving, so
    # an obstacle is noticed at once.
    follow_route = py_trees.composites.Sequence(
        name="Follow a route", memory=False,
        children=[PlanRoute("PlanRoute"), PathClear("PathClear"), MoveToDestination("MoveToDestination")])

    # Decorator 3, Retry: if the route is blocked, PathClear fails, the route is
    # remembered as blocked and Retry runs "Follow a route" again, so PlanRoute
    # picks another route. After 3 failed attempts the delivery fails.
    try_routes = py_trees.decorators.Retry(name="Try another route", child=follow_route, num_failures=3)

    deliver = py_trees.composites.Sequence(
        name="Deliver parcel", memory=True,
        children=[ParcelAvailable("ParcelAvailable"), pick_once, try_routes,
                  DeliverParcel("DeliverParcel"), ReturnToDock("ReturnToDock")])

    # Root Selector without memory: every tick it starts from the first child,
    # so "recharge" always has priority and can interrupt a delivery.
    return py_trees.composites.Selector(
        name="Robot", memory=False,
        children=[recharge, deliver, IdleAtDock("Idle at dock")])


# ----------------------------------------------------------------- running it
def reset_blackboard(battery: int, blocked_routes: list) -> py_trees.blackboard.Client:
    py_trees.blackboard.Blackboard.clear()
    world = py_trees.blackboard.Client(name="World")
    start = {"battery": battery, "parcel": "waiting", "obstacle": False, "position": "office",
             "route": ROUTES[0], "known_blocked": [], "progress": 0,
             "blocked_routes": list(blocked_routes)}
    for key, value in start.items():
        world.register_key(key=key, access=Access.WRITE)
        world.set(key, value)
    return world


def state_line(world) -> str:
    return (f"battery={world.battery}%  position={world.position}  parcel={world.parcel}  "
            f"route={world.route}  obstacle={world.obstacle}")


def run_scenario(key: str, max_ticks: int, delay: float, save: bool) -> list:
    cfg = SCENARIOS[key]
    world = reset_blackboard(cfg["battery"], cfg["blocked_routes"])
    root = build_tree()
    tree = py_trees.trees.BehaviourTree(root)
    tree.setup(timeout=5)

    lines, trace = [], []

    def out(text=""):
        print(text)
        lines.append(text)

    out("=" * 78)
    out(f"Scenario {cfg['title']}")
    out(f"Start: {state_line(world)}  blocked routes={cfg['blocked_routes'] or 'none'}")
    out("=" * 78)

    for tick in range(1, max_ticks + 1):
        tree.tick()
        active = root.tip()
        out(f"\n--- Tick {tick} " + "-" * 60)
        out(py_trees.display.unicode_tree(root=root, show_status=True))
        out(f"Blackboard: {state_line(world)}")
        trace.append({"tick": tick, "active": active.name if active else "-",
                      "feedback": active.feedback_message if active else "",
                      "root": root.status.value, "battery": world.battery,
                      "position": world.position, "parcel": world.parcel})
        if world.parcel == "delivered" and world.position == "dock":
            out(f"\nJob complete after {tick} ticks: parcel delivered, robot back at the dock "
                f"with {world.battery}% battery.")
            break
        time.sleep(delay)
    else:
        out(f"\nStopped after {max_ticks} ticks without finishing the job.")

    out("\nSummary (one line per tick):")
    out(f"{'tick':>4}  {'running behaviour':<20} {'battery':>7}  {'position':<24} {'parcel':<10} feedback")
    for t in trace:
        out(f"{t['tick']:>4}  {t['active']:<20} {t['battery']:>6}%  {t['position']:<24} "
            f"{t['parcel']:<10} {t['feedback']}")

    if save:
        folder = HERE / "outputs"
        folder.mkdir(exist_ok=True)
        (folder / f"scenario_{key}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return trace


def save_tree_diagram():
    """ASCII printout of the tree; a PNG as well if Graphviz is installed."""
    root = build_tree()
    folder = HERE / "docs"
    folder.mkdir(exist_ok=True)
    (folder / "tree.txt").write_text(py_trees.display.unicode_tree(root=root) + "\n", encoding="utf-8")
    try:
        py_trees.display.render_dot_tree(root, target_directory=str(folder), name="tree")
        print("Saved docs/tree.txt and docs/tree.png")
    except Exception as err:   # Graphviz (the 'dot' program) is optional
        print(f"Saved docs/tree.txt (no PNG: {type(err).__name__}, install Graphviz for an image)")


def main():
    parser = argparse.ArgumentParser(description="Campus delivery robot behaviour tree")
    parser.add_argument("--scenario", choices=[*SCENARIOS, "all"], default="all")
    parser.add_argument("--ticks", type=int, default=20, help="maximum ticks per scenario")
    parser.add_argument("--delay", type=float, default=0.5, help="seconds between ticks")
    parser.add_argument("--save", action="store_true", help="save outputs/ and docs/tree.txt")
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")    # the tree uses Unicode symbols on Windows
    if args.save:
        save_tree_diagram()

    keys = list(SCENARIOS) if args.scenario == "all" else [args.scenario]
    for key in keys:
        run_scenario(key, args.ticks, args.delay, args.save)
        print()


if __name__ == "__main__":
    main()
