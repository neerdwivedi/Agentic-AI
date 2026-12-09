"""
Data passed between functions in a chain.

Every function returns one JSON text (a "packet") and the next function takes that
text as its `data` argument. A packet always has:

    kind     what the packet holds (readings, screened, daily, aqi, profile, ...)
    station  station id and name
    log      one line per step so far, so the final output shows the full history
    ...      the payload for that kind

Using text keeps every Semantic Kernel function signature simple (str in, str out)
and lets each intermediate result be printed and saved as it is.
"""
import json


class ChainInputError(ValueError):
    """Bad input to a plugin function, explained in plain words."""


def pack(kind, station, log, **payload):
    return json.dumps({"kind": kind, "station": station, "log": log, **payload}, default=str)


def unpack(text, accepts, function):
    """Parse a packet and check it is the kind this function can use."""
    try:
        packet = json.loads(text)
    except (TypeError, json.JSONDecodeError):
        raise ChainInputError(f"{function}: input is not valid JSON from an earlier step.")
    if not isinstance(packet, dict) or packet.get("kind") not in accepts:
        got = packet.get("kind") if isinstance(packet, dict) else type(packet).__name__
        raise ChainInputError(f"{function}: expects {' or '.join(accepts)} data, got '{got}'. "
                              "Check the order of the chain.")
    return packet
