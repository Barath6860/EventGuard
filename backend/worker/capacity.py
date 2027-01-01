"""Sample CPU and memory without adding a platform dependency."""
import os
from pathlib import Path
from time import monotonic

CGROUP = Path("/sys/fs/cgroup")


def fields(path):
    return {line.split()[0].rstrip(":"): int(line.split()[1])
            for line in path.read_text().splitlines() if len(line.split()) >= 2}


def linux_sample():
    ticks = [int(n) for n in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
    total = sum(ticks)
    busy = total - ticks[3] - ticks[4]
    mem = fields(Path("/proc/meminfo"))
    capacity = mem["MemTotal"] * 1024
    available = mem["MemAvailable"] * 1024
    memory = 1 - available / capacity
    # Docker with cgroup v2 may have a much smaller budget than the host.
    if (CGROUP / "memory.max").exists():
        limit = (CGROUP / "memory.max").read_text().strip()
        if limit != "max":
            used = int((CGROUP / "memory.current").read_text())
            memory = max(memory, used / int(limit))
            available = min(available, int(limit) - used)
    counters = [(busy, total)]
    if (CGROUP / "cpu.max").exists():
        quota, period = (CGROUP / "cpu.max").read_text().split()
        if quota != "max":
            counters.append((fields(CGROUP / "cpu.stat")["usage_usec"],
                             monotonic() * 1_000_000 * int(quota) / int(period)))
    return counters, memory, available


def windows_sample():
    import ctypes as c

    class Memory(c.Structure):
        _fields_ = [("length", c.c_uint32), ("load", c.c_uint32),
                    ("total", c.c_uint64), ("available", c.c_uint64),
                    ("other", c.c_uint64 * 5)]

    mem = Memory()
    mem.length = c.sizeof(mem)
    idle, kernel, user = c.c_uint64(), c.c_uint64(), c.c_uint64()
    api = c.windll.kernel32
    if not api.GlobalMemoryStatusEx(c.byref(mem)) or not api.GetSystemTimes(
            c.byref(idle), c.byref(kernel), c.byref(user)):
        raise OSError("Missing system statistics")
    total = kernel.value + user.value
    return [(total - idle.value, total)], mem.load / 100, mem.available


class Capacity:
    def __init__(self):
        self.previous = None

    def pressure(self):
        try:
            counters, memory, available = windows_sample() if os.name == "nt" else linux_sample()
            previous, self.previous = self.previous, counters
            if memory >= .85 or available < 256 * 1024**2:
                return "memory"
            if previous is None or len(previous) != len(counters):
                return "warming"
            for (busy, total), (old_busy, old_total) in zip(counters, previous):
                if total <= old_total or busy < old_busy:
                    return "unknown"
                if (busy - old_busy) / (total - old_total) >= .80:
                    return "cpu"
        except (OSError, KeyError, IndexError, ValueError, ZeroDivisionError):
            return "unknown"
        return None
