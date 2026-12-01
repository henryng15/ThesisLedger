#!/usr/bin/env python3
"""Run a batch job on a rented RunPod GPU over SSH, fetch its outputs, terminate.

    export RUNPOD_API_KEY=...
    python scripts/runpod_job.py \\
        --upload ml/verifier ml/data/verifier \\
        --setup "pip install -q --break-system-packages -c /tmp/torch.txt transformers datasets" \\
        --cmd "python ml/verifier/train.py" \\
        --fetch ml/artifacts/verifier

The listed paths are tarred from the repo root and unpacked under /workspace/job
on the pod, so commands run with the same relative paths as locally. --fetch
paths come back into the repo after the command, and also after a failure so
logs are not lost. The pod is terminated in a finally block, and a pod billed
above --max-price is terminated before any work starts (see runpod_ollama.py).

A throwaway SSH key (~/.ssh/runpod_thesisledger) is generated on first use and
injected through RunPod's PUBLIC_KEY variable; nothing is registered on the
account. SSH needs a publicly mapped port 22, which secure cloud provides.
"""

from __future__ import annotations

import argparse
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from runpod_ollama import ROOT, deploy, gql, terminate  # noqa: E402

IMAGE = "runpod/pytorch:1.1.0-cu1290-torch291-ubuntu2404"
SSH_KEY = Path.home() / ".ssh" / "runpod_thesisledger"
REMOTE = "/workspace/job"
GPU_PREFERENCE = ("NVIDIA A40", "NVIDIA RTX 4000 Ada Generation", "NVIDIA L4", "NVIDIA RTX A5000",
                  "NVIDIA GeForce RTX 4090")
# Installs must not pull a newer torch: the CUDA 13 wheels it brings do not
# match the host driver and the pod then reports no GPU.
PIN_TORCH = ("python -c \"import torch; print('torch==' + torch.__version__.split('+')[0])\" "
             "> /tmp/torch.txt")


def ensure_ssh_key() -> str:
    if not SSH_KEY.exists():
        SSH_KEY.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-q", "-C", "runpod-thesisledger",
                        "-f", str(SSH_KEY)], check=True)
    return SSH_KEY.with_suffix(".pub").read_text().strip()


def ssh_cmd(host: str, port: int) -> list[str]:
    return ["ssh", "-i", str(SSH_KEY), "-p", str(port), "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=15",
            "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=240", f"root@{host}"]


def wait_for_ssh(pod_id: str, timeout: int) -> tuple[str, int]:
    query = """query ($input: PodFilter!) { pod(input: $input) {
        runtime { uptimeInSeconds ports { ip publicPort privatePort isIpPublic } } } }"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        runtime = gql(query, {"input": {"podId": pod_id}})["pod"].get("runtime") or {}
        for p in runtime.get("ports") or []:
            if p["privatePort"] == 22 and p["isIpPublic"]:
                host, port = p["ip"], p["publicPort"]
                for _ in range(30):  # the port is published before sshd listens
                    if subprocess.run(ssh_cmd(host, port) + ["true"], capture_output=True).returncode == 0:
                        print(f"ssh up at {host}:{port}", flush=True)
                        return host, port
                    time.sleep(5)
        print(f"  waiting for ssh (uptime {runtime.get('uptimeInSeconds')})", flush=True)
        time.sleep(15)
    raise RuntimeError(f"no public ssh within {timeout}s")


def remote(host: str, port: int, script: str, check: bool = True) -> int:
    rc = subprocess.run(ssh_cmd(host, port) + ["bash -s"], input=f"set -e\ncd {REMOTE}\n{script}\n",
                        text=True).returncode
    if check and rc != 0:
        raise RuntimeError(f"remote command failed (exit {rc})")
    return rc


def upload(host: str, port: int, paths: list[str]) -> None:
    tar = subprocess.Popen(["tar", "czf", "-", "-C", str(ROOT), *paths], stdout=subprocess.PIPE)
    subprocess.run(ssh_cmd(host, port) + [f"mkdir -p {REMOTE} && tar xzf - -C {REMOTE}"],
                   stdin=tar.stdout, check=True)
    tar.wait()
    print(f"uploaded {', '.join(paths)}", flush=True)


def fetch(host: str, port: int, paths: list[str]) -> None:
    quoted = " ".join(shlex.quote(p) for p in paths)
    ssh = subprocess.Popen(ssh_cmd(host, port) + [f"cd {REMOTE} && tar czf - --ignore-failed-read {quoted}"],
                           stdout=subprocess.PIPE)
    subprocess.run(["tar", "xzf", "-", "-C", str(ROOT)], stdin=ssh.stdout, check=False)
    ssh.wait()
    print(f"fetched {', '.join(paths)}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--upload", nargs="+", required=True)
    parser.add_argument("--setup", default="", help="shell run once before --cmd")
    parser.add_argument("--cmd", required=True)
    parser.add_argument("--fetch", nargs="+", default=[])
    parser.add_argument("--gpu")
    parser.add_argument("--max-price", type=float, default=0.6)
    parser.add_argument("--disk-gb", type=int, default=40)
    parser.add_argument("--max-minutes", type=float, default=120)
    parser.add_argument("--boot-timeout", type=int, default=600)
    parser.add_argument("--attempts", type=int, default=3)
    args = parser.parse_args()

    def on_signal(signum, _frame):
        raise KeyboardInterrupt(f"signal {signum}")

    signal.signal(signal.SIGTERM, on_signal)
    pubkey = ensure_ssh_key()
    started = time.time()
    pod_id, cost, host, port = None, 0.0, None, None
    try:
        for attempt in range(1, args.attempts + 1):
            pod_id, cost = deploy(args.gpu, args.max_price, "SECURE", image=IMAGE, ports="22/tcp",
                                  env=[{"key": "PUBLIC_KEY", "value": pubkey}], disk_gb=args.disk_gb,
                                  name="thesisledger-job", preference=GPU_PREFERENCE)
            try:
                host, port = wait_for_ssh(pod_id, args.boot_timeout)
                break
            except RuntimeError as e:
                # A host stuck pulling the image bills for nothing; move on.
                print(f"attempt {attempt}/{args.attempts}: {e}; terminating this host", flush=True)
                terminate(pod_id)
                pod_id = None
        if host is None:
            raise RuntimeError(f"no pod reachable over ssh in {args.attempts} attempts")
        upload(host, port, args.upload)
        remote(host, port, "nvidia-smi --query-gpu=name,memory.total --format=csv,noheader\n"
               + PIN_TORCH + "\n" + args.setup)
        # timeout must wrap the whole command line, not just its first word
        wrapped = f"timeout {int(args.max_minutes * 60)} bash -o pipefail -c {shlex.quote(args.cmd)}"
        rc = remote(host, port, wrapped, check=False)
        print(f"command exited {rc}", flush=True)
        return rc
    finally:
        if pod_id:
            try:
                if host and args.fetch:
                    fetch(host, port, args.fetch)
            finally:
                terminate(pod_id)
                hours = (time.time() - started) / 3600
                print(f"pod lifetime {hours * 60:.1f} min, about ${hours * cost:.2f}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
