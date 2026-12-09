"""
Semantic Kernel version of AirWatch NCR.

- AirQualityPlugin: the native functions from airwatch_tools, registered with @kernel_function.
- writer.health_bulletin: a semantic (prompt-based) function that turns the numbers into
  a short bulletin. It runs on Groq through Semantic Kernel's OpenAI connector.
- build_bulletin(): native functions calculate, the semantic function interprets.
"""
from __future__ import annotations

import json
import logging
from typing import Annotated

from openai import AsyncOpenAI
from semantic_kernel import Kernel
from semantic_kernel.connectors.ai.open_ai import OpenAIChatCompletion, OpenAIChatPromptExecutionSettings
from semantic_kernel.functions import KernelArguments, kernel_function

import airwatch_tools as tools

logging.getLogger("semantic_kernel").setLevel(logging.CRITICAL)   # errors are reported by our code


def _numbers(text):
    """'142, 156, 170' -> ['142', '156', '170']; validation happens in the native function."""
    return [p.strip() for p in str(text).split(",") if p.strip()]


class AirQualityPlugin:
    """Native functions. Kernel arguments arrive as text, so lists are passed comma-separated."""

    @kernel_function(name="calculate_aqi", description="National AQI from 24-hour average PM2.5 and PM10")
    def calculate_aqi(self, pm25: Annotated[float, "PM2.5 in ug/m3"],
                      pm10: Annotated[float, "PM10 in ug/m3"]) -> str:
        return json.dumps(tools.calculate_aqi(pm25, pm10))

    @kernel_function(name="average_readings", description="Average of comma-separated hourly readings")
    def average_readings(self, values: Annotated[str, "comma-separated hourly readings"],
                         pollutant: Annotated[str, "PM2.5 or PM10"] = "PM2.5") -> str:
        return json.dumps(tools.average_readings(_numbers(values), pollutant))

    @kernel_function(name="activity_advice", description="Should an outdoor activity go ahead at this AQI?")
    def activity_advice(self, aqi: Annotated[int, "AQI 0 to 500"], activity: Annotated[str, "activity"],
                        sensitive: Annotated[bool, "sensitive group"] = False) -> str:
        return json.dumps(tools.activity_advice(aqi, activity, sensitive))


BULLETIN_PROMPT = """You are writing a short air quality notice for parents at a school in {{$place}}.
These results were calculated by code. Use the numbers exactly as given and do not recalculate anything:

Hourly PM2.5 summary: {{$pm25_summary}}
Hourly PM10 summary: {{$pm10_summary}}
AQI result: {{$aqi_result}}
Decision for {{$activity}}: {{$advice}}

Write 4 short sentences in plain English: the AQI and its category, what it means for children's health,
the decision about {{$activity}}, and one practical step parents can take today.
Do not use the word "safe" if the AQI is above 100."""


def build_kernel(api_key=None, model=None, base_url="https://api.groq.com/openai/v1"):
    """Kernel with the native plugin, plus the semantic function if an API key is given."""
    kernel = Kernel()
    kernel.add_plugin(AirQualityPlugin(), plugin_name="air")
    if api_key:
        kernel.add_service(OpenAIChatCompletion(
            service_id="groq", ai_model_id=model,
            async_client=AsyncOpenAI(api_key=api_key, base_url=base_url)))
        kernel.add_function(
            plugin_name="writer", function_name="health_bulletin",
            description="Turns calculated air quality results into a notice for parents",
            prompt=BULLETIN_PROMPT,
            prompt_execution_settings=OpenAIChatPromptExecutionSettings(
                service_id="groq", temperature=0.3, max_tokens=500))
    return kernel


def root_cause(err):
    while err.__cause__ is not None:
        err = err.__cause__
    return err


async def build_bulletin(kernel, place, pm25_hourly, pm10_hourly, activity="outdoor sports", sensitive=True):
    """Native -> native -> native -> native -> semantic. Returns (bulletin text, numbers used)."""
    avg25 = json.loads(str(await kernel.invoke(plugin_name="air", function_name="average_readings",
                                               arguments=KernelArguments(values=pm25_hourly, pollutant="PM2.5"))))
    avg10 = json.loads(str(await kernel.invoke(plugin_name="air", function_name="average_readings",
                                               arguments=KernelArguments(values=pm10_hourly, pollutant="PM10"))))
    aqi = json.loads(str(await kernel.invoke(plugin_name="air", function_name="calculate_aqi",
                                             arguments=KernelArguments(pm25=avg25["mean"], pm10=avg10["mean"]))))
    advice = json.loads(str(await kernel.invoke(plugin_name="air", function_name="activity_advice",
                                                arguments=KernelArguments(aqi=aqi["aqi"], activity=activity,
                                                                          sensitive=sensitive))))
    numbers = {"pm25": avg25, "pm10": avg10, "aqi": aqi, "advice": advice}
    text = await kernel.invoke(plugin_name="writer", function_name="health_bulletin", arguments=KernelArguments(
        place=place, pm25_summary=json.dumps(avg25), pm10_summary=json.dumps(avg10),
        aqi_result=json.dumps({k: aqi[k] for k in ("aqi", "category", "dominant_pollutant", "sub_indices")}),
        activity=activity, advice=json.dumps(advice)))
    return str(text).strip(), numbers
