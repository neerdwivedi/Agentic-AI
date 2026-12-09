"""Offline tests: native functions, schemas, the agent loop with a fake client, and the kernel's native path."""
import asyncio
import inspect
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from openai import AuthenticationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import airwatch_agent as agent_mod  # noqa: E402
import airwatch_kernel as ak  # noqa: E402
import airwatch_tools as t  # noqa: E402


# ---------------------------------------------------------------- native functions
@pytest.mark.parametrize("pm25,pm10,aqi,cat,dom", [
    (142, 260, 317, "Very Poor", "PM2.5"), (268, 455, 431, "Severe", "PM10"),
    (58, 112, 108, "Moderate", "PM10"), (25, 40, 42, "Good", "PM2.5"), (600, 800, 500, "Severe", "PM2.5"),
])
def test_calculate_aqi(pm25, pm10, aqi, cat, dom):
    r = t.calculate_aqi(pm25, pm10)
    assert (r["aqi"], r["category"], r["dominant_pollutant"]) == (aqi, cat, dom)


@pytest.mark.parametrize("bad", [-40, "abc", True, float("nan"), 5000])
def test_calculate_aqi_rejects_invalid_numbers(bad):
    with pytest.raises(ValueError):
        t.calculate_aqi(pm25=bad, pm10=100)


def test_average_readings_and_coverage():
    r = t.average_readings([88, 95, 110, 132, 140, 128], "PM2.5")
    assert r["mean"] == 115.5 and r["max_reading_number"] == 5 and "indicative" in r["coverage"]
    assert "enough" in t.average_readings([100] * 16)["coverage"]


def test_compare_locations():
    r = t.compare_locations([{"name": "Noida", "aqi": 180}, {"name": "Anand Vihar", "aqi": 431}])
    assert r["worst"] == "Anand Vihar" and r["difference"] == 251


@pytest.mark.parametrize("aqi,activity,sensitive,decision", [
    (80, "run", False, "go ahead"), (150, "run", False, "limit"), (150, "run", True, "avoid"),
    (250, "walk", False, "limit"), (250, "walk", True, "move indoors"), (350, "commute", False, "limit"),
    (350, "school assembly", False, "avoid"), (450, "walk", False, "avoid"),
])
def test_activity_advice(aqi, activity, sensitive, decision):
    assert t.activity_advice(aqi, activity, sensitive)["decision"] == decision


def test_schemas_match_function_signatures():
    for tool in t.TOOLS:
        fn = t.FUNCTIONS[tool["function"]["name"]]
        params = set(inspect.signature(fn).parameters)
        assert set(tool["function"]["parameters"]["properties"]) == params


def test_execute_tool_never_raises():
    assert "no function" in t.execute_tool("forecast_aqi", "{}")["error"]
    assert "valid JSON" in t.execute_tool("calculate_aqi", "{not json")["error"]
    assert "Wrong arguments" in t.execute_tool("calculate_aqi", '{"pm2_5": 100}')["error"]
    assert "outside" in t.execute_tool("calculate_aqi", '{"pm25": -40}')["error"]


# ---------------------------------------------------------------- agent loop with a fake client
def tool_call(i, name, args):
    return SimpleNamespace(id=f"call_{i}", type="function",
                           function=SimpleNamespace(name=name, arguments=json.dumps(args)))


def reply(content=None, calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=calls))])


class FakeClient:
    def __init__(self, replies):
        self.replies, self.requests = list(replies), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.requests.append(json.loads(json.dumps(kw["messages"], default=str)))
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_agent_runs_tools_and_sends_real_results_back():
    client = FakeClient([
        reply(calls=[tool_call(1, "average_readings", {"values": [100, 120, 140], "pollutant": "PM2.5"})]),
        reply(calls=[tool_call(2, "calculate_aqi", {"pm25": 120, "pm10": 200})]),
        reply("AQI 300, Poor."),
    ])
    r = agent_mod.AirWatchAgent(client, "m").run("hourly 100, 120, 140; PM10 200")
    assert [c.name for c in r.tool_calls] == ["average_readings", "calculate_aqi"]
    assert r.tool_calls[1].result["aqi"] == 300 and r.answer == "AQI 300, Poor." and r.rounds == 3
    last = client.requests[-1]
    assert last[-1]["role"] == "tool" and '"aqi": 300' in last[-1]["content"]


def test_agent_passes_tool_errors_back_to_the_model():
    client = FakeClient([reply(calls=[tool_call(1, "calculate_aqi", {"pm25": -40})]),
                         reply("PM2.5 cannot be negative.")])
    r = agent_mod.AirWatchAgent(client, "m").run("PM2.5 is -40")
    assert "error" in r.tool_calls[0].result and r.answer == "PM2.5 cannot be negative."


def test_agent_answers_without_tools_when_information_is_missing():
    r = agent_mod.AirWatchAgent(FakeClient([reply("Please share the PM2.5 and PM10 readings.")]), "m").run("AQI in Noida?")
    assert r.tool_calls == [] and r.rounds == 1


def test_agent_stops_after_max_rounds():
    loop = [reply(calls=[tool_call(i, "calculate_aqi", {"pm25": 50})]) for i in range(3)]
    r = agent_mod.AirWatchAgent(FakeClient(loop), "m", max_rounds=3).run("loop")
    assert "Stopped after 3 rounds" in r.error


def test_agent_reports_invalid_key():
    request = httpx.Request("POST", "https://x.test")
    err = AuthenticationError("bad", response=httpx.Response(401, request=request), body=None)
    r = agent_mod.AirWatchAgent(FakeClient([err]), "m").run("hi")
    assert "rejected the API key" in r.error


def test_agent_rejects_empty_question():
    assert agent_mod.AirWatchAgent(FakeClient([]), "m").run("  ").error == "Please type a question."


# ---------------------------------------------------------------- Semantic Kernel (native functions only)
def test_kernel_native_functions():
    kernel = ak.build_kernel()
    from semantic_kernel.functions import KernelArguments

    async def go():
        r = await kernel.invoke(plugin_name="air", function_name="calculate_aqi",
                                arguments=KernelArguments(pm25=142, pm10=260))
        return json.loads(str(r))
    assert asyncio.run(go())["aqi"] == 317


def test_kernel_registers_semantic_function_with_a_key():
    kernel = ak.build_kernel("gsk_not_a_real_key", "llama-3.3-70b-versatile")
    assert "health_bulletin" in kernel.plugins["writer"].functions
