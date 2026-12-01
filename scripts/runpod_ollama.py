#!/usr/bin/env python3
"""Rent a RunPod GPU to serve Ollama for a slow job, and always give it back.

The eval's LLM stages take ~3 minutes per claim on CPU. Ollama on a rented GPU
does the same work in seconds; Postgres, the runner and the corpus stay local
and only OLLAMA_URL points at the pod.

    export RUNPOD_API_KEY=...                       # or RUNPOD_API
    python scripts/runpod_ollama.py gpus            # prices (listed, not billed)
    python scripts/runpod_ollama.py run -- python eval/runner.py --stage e2e --split test
    python scripts/runpod_ollama.py up | status | down

`run` deploys, waits for Ollama, pulls the models, runs the command with
EVAL_OLLAMA_URL set, and terminates the pod in a `finally` - also on Ctrl-C,
SIGTERM or when --max-minutes is exceeded. The pod id is written to
.runpod_state.json the moment it exists, so `down` (or the dashboard) can kill
it if this process dies.

Money traps this guards against:
- The listed price can be the community rate while the deploy lands on secure
  cloud at a higher one. The billed rate is read back after deploy and the pod
  is terminated if it exceeds --max-price.
- podStop keeps billing the container disk; only podTerminate is used.
- Network volumes outlive pods; volumeInGb is 0.

The Ollama endpoint is RunPod's HTTPS proxy, https://<pod-id>-11434.proxy.runpod.net,
which has no authentication. It lives only for the job, the pod id is not
guessable, and it only ever sees public SEC filing text and test claims.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.runpod.io/graphql"
STATE = ROOT / ".runpod_state.json"
IMAGE = "ollama/ollama:latest"
DEFAULT_MODELS = ("llama3.2:3b", "nomic-embed-text")
# Cheapest first among cards with ample VRAM for a 3B model plus embeddings.
GPU_PREFERENCE = (
    "NVIDIA GeForce RTX 4090",
    "NVIDIA RTX 4000 Ada Generation",
    "NVIDIA L4",
    "NVIDIA A40",
    "NVIDIA RTX A5000",
)


def api_key() -> str:
    for name in ("RUNPOD_API_KEY", "RUNPOD_API"):
        if os.environ.get(name):
            return os.environ[name]
    sys.exit("no API key: set RUNPOD_API_KEY")


def gql(query: str, variables: dict | None = None) -> dict:
    # The key travels in the query string, and requests puts the URL in its
    # exception text, so errors are re-raised without it.
    try:
        r = requests.post(API, params={"api_key": api_key()},
                          json={"query": query, "variables": variables or {}}, timeout=60)
    except requests.RequestException as e:
        raise RuntimeError(f"RunPod connection failed ({type(e).__name__})") from None
    if r.status_code >= 400:
        raise RuntimeError(f"RunPod HTTP {r.status_code}: {r.text[:300]}")
    body = r.json()
    if body.get("errors"):
        raise RuntimeError("RunPod API error: " + "; ".join(e.get("message", "") for e in body["errors"]))
    return body["data"]


def list_gpus() -> list[dict]:
    return gql("""query { gpuTypes { id memoryInGb secureCloud communityCloud
        lowestPrice(input: {gpuCount: 1}) { uninterruptablePrice } } }""")["gpuTypes"]


def pod_info(pod_id: str) -> dict | None:
    pods = gql("query { myself { pods { id costPerHr desiredStatus } } }")["myself"]["pods"] or []
    return next((p for p in pods if p["id"] == pod_id), None)


def proxy_url(pod_id: str) -> str:
    return f"https://{pod_id}-11434.proxy.runpod.net"


def terminate(pod_id: str) -> None:
    gql("mutation ($input: PodTerminateInput!) { podTerminate(input: $input) }", {"input": {"podId": pod_id}})
    for _ in range(10):
        if pod_info(pod_id) is None:
            print(f"pod {pod_id} terminated")
            break
        time.sleep(3)
    else:
        print(f"WARNING: pod {pod_id} still listed after terminate; check the RunPod dashboard")
    if STATE.exists() and json.loads(STATE.read_text()).get("pod_id") == pod_id:
        STATE.unlink()


def deploy(gpu: str | None, max_price: float, cloud: str, *, image: str = IMAGE,
           ports: str = "11434/http", env: list[dict] | None = None, disk_gb: int = 20,
           name: str = "thesisledger-ollama", preference=GPU_PREFERENCE) -> tuple[str, float]:
    available = {g["id"] for g in list_gpus()}
    order = [gpu] if gpu else [g for g in preference if g in available]
    if env is None:
        env = [{"key": "OLLAMA_HOST", "value": "0.0.0.0:11434"}, {"key": "OLLAMA_KEEP_ALIVE", "value": "-1"}]
    mutation = """mutation ($input: PodFindAndDeployOnDemandInput!) {
        podFindAndDeployOnDemand(input: $input) { id } }"""
    for gid in order:
        print(f"trying {gid} ...", flush=True)
        try:
            pod = gql(mutation, {"input": {
                "cloudType": cloud, "gpuCount": 1, "gpuTypeId": gid,
                "name": name, "imageName": image,
                "containerDiskInGb": disk_gb, "volumeInGb": 0,
                "ports": ports, "env": env,
            }})["podFindAndDeployOnDemand"]
        except RuntimeError as e:
            print(f"  unavailable: {str(e)[:120]}")
            continue
        if not pod:
            continue
        STATE.write_text(json.dumps({"pod_id": pod["id"], "gpu": gid, "started": time.time()}))
        info = pod_info(pod["id"]) or {}
        cost = float(info.get("costPerHr") or 0)
        print(f"pod {pod['id']} on {gid}, billed ${cost}/hr (id saved to {STATE.name})", flush=True)
        if cost > max_price:
            print(f"  above --max-price ${max_price}; terminating and trying the next GPU")
            terminate(pod["id"])
            continue
        return pod["id"], cost
    raise RuntimeError("no GPU with capacity under --max-price; try --cloud ALL or --gpu")


def wait_for_ollama(url: str, timeout: int = 900) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if requests.get(f"{url}/api/tags", timeout=10).status_code == 200:
                print("ollama is up", flush=True)
                return
        except requests.RequestException:
            pass
        print("  waiting for ollama ...", flush=True)
        time.sleep(10)
    raise RuntimeError(f"ollama did not come up within {timeout}s")


def pull_models(url: str, models: list[str]) -> None:
    """Pull each model, streaming progress so the proxy connection stays busy.

    A non-streamed pull is one silent request lasting minutes, which the
    HTTPS proxy in front of the pod is free to cut. The proxy can also answer
    404 for a short while after Ollama first responds, so retry that.
    """
    for model in models:
        started = time.time()
        for attempt in range(1, 7):
            with requests.post(f"{url}/api/pull", json={"model": model, "stream": True},
                               stream=True, timeout=(30, 600)) as r:
                if r.status_code == 404 and attempt < 6:
                    print(f"  pull {model}: proxy 404 ({r.text[:120]!r}); retrying", flush=True)
                    time.sleep(15)
                    continue
                if r.status_code != 200:
                    raise RuntimeError(f"pull {model}: HTTP {r.status_code} {r.text[:300]}")
                last: dict = {}
                for line in r.iter_lines():
                    if line:
                        last = json.loads(line)
                        if "error" in last:
                            raise RuntimeError(f"pull {model}: {last['error']}")
                if last.get("status") != "success":
                    raise RuntimeError(f"pull {model}: stream ended with {last}")
                break
        print(f"pulled {model} in {time.time() - started:.0f}s", flush=True)
    warm_up(url, models[0])


def warm_up(url: str, model: str) -> None:
    """Load the weights now so the first timed request does not pay for it.

    Which endpoint does that depends on the model: an embedding model answers
    400 "does not support chat". Try both and accept whichever loads it.
    """
    attempts = (
        ("/api/embed", {"model": model, "input": "ok"}),
        ("/api/chat", {"model": model, "stream": False,
                       "messages": [{"role": "user", "content": "ok"}]}),
    )
    errors = []
    for path, payload in attempts:
        r = requests.post(f"{url}{path}", json=payload, timeout=600)
        if r.status_code == 200:
            print(f"warmed up {model} via {path}", flush=True)
            return
        errors.append(f"{path} -> {r.status_code} {r.text[:120]}")
    raise RuntimeError("warm-up failed: " + "; ".join(errors))


def up(args) -> tuple[str, str, float]:
    """Deploy until a pod actually serves Ollama.

    Some hosts sit at `runtime: null` indefinitely while "pulling" the image;
    waiting longer on such a host only adds to the bill. After --boot-timeout
    the pod is terminated and a fresh deploy lands on another machine.
    """
    if STATE.exists():
        sys.exit(f"{STATE.name} exists: a pod may still be running. Run `down` first.")
    for attempt in range(1, args.attempts + 1):
        pod_id, cost = deploy(args.gpu, args.max_price, args.cloud)
        url = proxy_url(pod_id)
        try:
            wait_for_ollama(url, timeout=args.boot_timeout)
        except RuntimeError as e:
            print(f"attempt {attempt}/{args.attempts}: {e}; terminating this host", flush=True)
            terminate(pod_id)
            continue
        except BaseException:
            terminate(pod_id)
            raise
        try:
            pull_models(url, args.models.split(","))
        except BaseException:
            terminate(pod_id)
            raise
        print(f"ready: {url}", flush=True)
        return pod_id, url, cost
    raise RuntimeError(f"no pod served Ollama in {args.attempts} attempts")


def cmd_gpus(_args) -> None:
    rows = sorted(
        ((g["lowestPrice"] or {}).get("uninterruptablePrice") or 99, g["id"], g["memoryInGb"],
         g["secureCloud"], g["communityCloud"])
        for g in list_gpus() if (g.get("memoryInGb") or 0) >= 16
    )
    print("listed $/hr (the billed rate is checked after deploy)")
    for price, gid, mem, secure, community in rows[:15]:
        print(f"  {price:<6} {gid:<40} {mem:>3}GB secure={secure} community={community}")


def cmd_up(args) -> None:
    up(args)


def cmd_status(_args) -> None:
    me = gql("query { myself { clientBalance currentSpendPerHr pods { id name costPerHr desiredStatus } } }")["myself"]
    print(f"balance ${me['clientBalance']:.2f}, spending ${me['currentSpendPerHr']}/hr")
    for p in me["pods"] or []:
        print(f"  {p['id']} {p['name']} {p['desiredStatus']} ${p['costPerHr']}/hr")
    if not me["pods"]:
        print("  no pods")


def cmd_down(_args) -> None:
    if not STATE.exists():
        print("no state file; nothing to terminate (check `status`)")
        return
    terminate(json.loads(STATE.read_text())["pod_id"])


def cmd_run(args) -> int:
    if not args.command:
        sys.exit("usage: runpod_ollama.py run [options] -- <command ...>")

    def on_signal(signum, _frame):
        raise KeyboardInterrupt(f"signal {signum}")

    signal.signal(signal.SIGTERM, on_signal)
    started = time.time()
    pod_id = None
    try:
        pod_id, url, cost = up(args)
        env = {**os.environ, "EVAL_OLLAMA_URL": url}
        try:
            return subprocess.run(args.command, env=env, timeout=args.max_minutes * 60).returncode
        except subprocess.TimeoutExpired:
            print(f"command exceeded --max-minutes {args.max_minutes}; stopping")
            return 124
    finally:
        if pod_id:
            terminate(pod_id)
            hours = (time.time() - started) / 3600
            print(f"pod lifetime {hours * 60:.1f} min, about ${hours * cost:.2f}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("up", "run"):
        p = sub.add_parser(name)
        p.add_argument("--gpu", help="RunPod gpuTypeId; default tries a cheap preference list")
        p.add_argument("--max-price", type=float, default=0.6, help="refuse pods billed above this $/hr")
        p.add_argument("--cloud", default="SECURE", choices=["SECURE", "COMMUNITY", "ALL"])
        p.add_argument("--models", default=",".join(DEFAULT_MODELS), help="chat model first")
        p.add_argument("--boot-timeout", type=int, default=480, help="seconds to wait for Ollama per pod")
        p.add_argument("--attempts", type=int, default=3, help="pods to try before giving up")
        if name == "run":
            p.add_argument("--max-minutes", type=float, default=90)
            p.add_argument("command", nargs=argparse.REMAINDER)
    for name in ("gpus", "status", "down"):
        sub.add_parser(name)
    args = parser.parse_args()
    if getattr(args, "command", None) and args.command[:1] == ["--"]:
        args.command = args.command[1:]
    handler = {"gpus": cmd_gpus, "up": cmd_up, "status": cmd_status, "down": cmd_down, "run": cmd_run}[args.cmd]
    return handler(args) or 0


if __name__ == "__main__":
    sys.exit(main())
