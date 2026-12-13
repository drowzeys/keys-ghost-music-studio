"""Runs a command and measures its real memory peak on a DGX Spark: the process tree's RSS, its GPU memory (nvidia-smi,
per pid) and how far MemAvailable / MemFree fell, sampled every 0.25 s. Optional stdin lines are fed after a delay
(to drive a long-running engine), and the run is ended after --seconds.

    python scripts/measure_peak.py --seconds 90 -- <command ...>
"""
import argparse, json, os, signal, subprocess, sys, time

def meminfo():
    d = {}
    for line in open("/proc/meminfo"):
        k, v = line.split(":", 1)
        d[k] = int(v.split()[0]) / 1048576
    return d

def tree(root):
    kids = {}
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                ppid = int(open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()[1])
                kids.setdefault(ppid, []).append(int(p))
            except (OSError, IndexError, ValueError):
                pass
    out, todo = [], [root]
    while todo:
        p = todo.pop(); out.append(p); todo += kids.get(p, [])
    return out

def rss_gib(pids):
    t = 0
    for p in pids:
        try:
            for line in open(f"/proc/{p}/status"):
                if line.startswith("VmRSS:"):
                    t += int(line.split()[1])
        except OSError:
            pass
    return t / 1048576

def gpu_gib(pids):
    out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout
    s = set(pids); t = 0
    for line in out.splitlines():
        try:
            pid, mb = [x.strip() for x in line.split(",")]
            if int(pid) in s: t += int(mb)
        except ValueError:
            pass
    return t / 1024

ap = argparse.ArgumentParser()
ap.add_argument("--seconds", type=float, default=60)
ap.add_argument("--stdin", default="", help="JSON list of [delay_s, line] fed to the process")
ap.add_argument("cmd", nargs=argparse.REMAINDER)
a = ap.parse_args()
cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
base = meminfo()
p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=open("/tmp/claude-1000/measure-peak.log", "w"))
feed = json.loads(a.stdin) if a.stdin else []
t0 = time.time(); peak = {"rss": 0, "gpu": 0, "used_avail": 0, "used_free": 0}
while time.time() - t0 < a.seconds and p.poll() is None:
    pids = tree(p.pid); m = meminfo()
    peak["rss"] = max(peak["rss"], rss_gib(pids)); peak["gpu"] = max(peak["gpu"], gpu_gib(pids))
    peak["used_avail"] = max(peak["used_avail"], base["MemAvailable"] - m["MemAvailable"])
    peak["used_free"] = max(peak["used_free"], base["MemFree"] - m["MemFree"])
    while feed and time.time() - t0 >= feed[0][0]:
        p.stdin.write((feed.pop(0)[1] + "\n").encode()); p.stdin.flush()
    time.sleep(0.25)
if p.poll() is None:
    p.send_signal(signal.SIGTERM)
    try: p.wait(10)
    except subprocess.TimeoutExpired: p.kill()
print(json.dumps({"seconds": round(time.time() - t0, 1), "exit": p.returncode, "peak_tree_rss_gib": round(peak["rss"], 1),
                  "peak_gpu_gib": round(peak["gpu"], 1), "peak_memavailable_drop_gib": round(peak["used_avail"], 1),
                  "peak_memfree_drop_gib": round(peak["used_free"], 1), "base_memavailable_gib": round(base["MemAvailable"], 1)}))
