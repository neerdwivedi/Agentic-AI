"""
AirWatchPipeline: a service wrapper around a Semantic Kernel instance.

- Creates the Kernel and registers the four plugins (ingest, quality, aqi, bulletin).
- Reads the function chains from pipelines.json, so a chain can be changed or added
  without touching Python code.
- Runs a single function, or a whole chain where each function's output becomes the
  `data` input of the next function.
- Times, prints and saves every intermediate result to outputs/<run name>/.
- Stops a chain at the first failure and reports which step failed and why.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

from semantic_kernel import Kernel
from semantic_kernel.functions import KernelArguments

from plugins import AQIPlugin, BulletinPlugin, IngestPlugin, QualityPlugin

HERE = Path(__file__).resolve().parent
logging.getLogger("semantic_kernel").setLevel(logging.CRITICAL)   # the wrapper reports errors itself


class PipelineError(Exception):
    """A chain or function could not run; the message says where and why."""


def root_message(err: BaseException) -> str:
    """Semantic Kernel wraps plugin errors; the first cause holds the useful message."""
    while err.__cause__ is not None:
        err = err.__cause__
    return str(err)


@dataclass
class StepRecord:
    function: str
    seconds: float
    output_kind: str
    saved_to: str | None
    summary: str


@dataclass
class RunRecord:
    pipeline: str
    params: dict
    status: str = "running"            # completed / failed
    steps: list = field(default_factory=list)
    output: str | None = None          # final JSON packet
    failed_step: str | None = None
    error: str | None = None


class AirWatchPipeline:
    PLUGINS = {"ingest": IngestPlugin, "quality": QualityPlugin, "aqi": AQIPlugin, "bulletin": BulletinPlugin}

    def __init__(self, pipeline_file=HERE / "pipelines.json", output_dir=HERE / "outputs", verbose=True):
        self.kernel = Kernel()
        for name, cls in self.PLUGINS.items():
            self.kernel.add_plugin(cls(), plugin_name=name)
        self.pipelines = json.loads(Path(pipeline_file).read_text())
        self.output_dir = Path(output_dir)
        self.verbose = verbose

    # ------------------------------------------------------------ helpers
    def say(self, text=""):
        if self.verbose:
            print(text)

    def functions(self) -> list[tuple[str, str]]:
        """Every registered kernel function as (plugin.function, description)."""
        return [(f"{p}.{f}", fn.description)
                for p, plugin in self.kernel.plugins.items() for f, fn in plugin.functions.items()]

    # ------------------------------------------------------------ one function
    async def call(self, function: str, **args) -> str:
        """Run one kernel function, e.g. await service.call("aqi.daily_aqi", data=...)."""
        try:
            plugin, name = function.split(".")
        except ValueError:
            raise PipelineError(f"'{function}' should look like plugin.function")
        if plugin not in self.kernel.plugins or name not in self.kernel.plugins[plugin].functions:
            raise PipelineError(f"Unknown function '{function}'. Available: "
                                f"{', '.join(f for f, _ in self.functions())}")
        try:
            result = await self.kernel.invoke(plugin_name=plugin, function_name=name,
                                              arguments=KernelArguments(**args))
        except Exception as err:
            raise PipelineError(root_message(err)) from err
        return str(result.value)

    # ------------------------------------------------------------ chains
    @staticmethod
    def _fill(args: dict, params: dict) -> dict:
        out = {}
        for k, v in args.items():
            if isinstance(v, str) and v.startswith("{") and v.endswith("}"):
                key = v[1:-1]
                if key not in params:
                    raise PipelineError(f"Parameter '{key}' is needed by this pipeline.")
                v = params[key]
            out[k] = v
        return out

    async def run(self, pipeline: str, run_name: str | None = None, save=True, stop_after=None, **params) -> RunRecord:
        """Run a chain from pipelines.json. The output of step n is passed as `data` to step n+1."""
        if pipeline not in self.pipelines or "steps" not in self.pipelines[pipeline]:
            raise PipelineError(f"No step chain called '{pipeline}'.")
        steps = self.pipelines[pipeline]["steps"]
        record = RunRecord(pipeline, params)
        folder = self.output_dir / (run_name or f"{pipeline}_{params.get('station', 'run')}".lower())
        self.say(f"\n>>> {pipeline} {params}")
        data = None
        for n, step in enumerate(steps, 1):
            fn = step["function"]
            args = self._fill(step.get("args", {}), params)
            if n > 1:
                args["data"] = data                      # the chain: previous output in
            start = time.perf_counter()
            try:
                data = await self.call(fn, **args)
            except PipelineError as err:
                record.status, record.failed_step, record.error = "failed", fn, str(err)
                self.say(f"  step {n} {fn}: FAILED -> {err}")
                return record
            packet = json.loads(data)
            saved = None
            if save:
                folder.mkdir(parents=True, exist_ok=True)
                saved = folder / f"step{n}_{fn.split('.')[1]}.json"
                saved.write_text(json.dumps(packet, indent=2))
            summary = packet["log"][-1]
            record.steps.append(StepRecord(fn, round(time.perf_counter() - start, 3), packet["kind"],
                                           str(saved.relative_to(HERE)) if saved and saved.is_relative_to(HERE) else (str(saved) if saved else None),
                                           summary))
            self.say(f"  step {n} {fn:<28} -> {packet['kind']:<9} | {summary}")
            if stop_after == fn:
                break
        record.status, record.output = "completed", data
        if save and "markdown" in json.loads(data):
            (folder / "bulletin.md").write_text(json.loads(data)["markdown"])
        return record

    async def run_network(self, file: str, stations: list[str], save=True) -> RunRecord:
        """network_ranking: the first chain for every station, then one ranking step on all results."""
        spec = self.pipelines["network_ranking"]
        packets, record = [], RunRecord("network_ranking", {"file": file, "stations": stations})
        for sid in stations:
            r = await self.run(spec["for_each_station"], run_name=f"network/{sid.lower()}", save=save,
                               stop_after=spec["stop_after"], file=file, station=sid)
            if r.status != "completed":
                self.say(f"  {sid} skipped: {r.error}")
                record.steps.append(StepRecord(f"{sid}: {r.failed_step}", 0, "failed", None, r.error))
                continue
            packets.append(r.output)
            record.steps.append(StepRecord(f"{sid}: {spec['for_each_station']}", sum(s.seconds for s in r.steps),
                                           "aqi", None, r.steps[-1].summary))
        try:
            data = await self.call(spec["final_step"], data=json.dumps(packets))
        except PipelineError as err:
            record.status, record.failed_step, record.error = "failed", spec["final_step"], str(err)
            return record
        record.status, record.output = "completed", data
        if save:
            folder = self.output_dir / "network"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "ranking.md").write_text(json.loads(data)["markdown"])
            (folder / "ranking.json").write_text(json.dumps(json.loads(data), indent=2))
        self.say("\n" + json.loads(data)["markdown"])
        return record
