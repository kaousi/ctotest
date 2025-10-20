#!/usr/bin/env python3
import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
from typing import Any, Dict, Optional


def _safe_int(value: str) -> Optional[int]:
    try:
        return int(value)
    except Exception:
        return None


def _get_primary_ip() -> Optional[str]:
    # Best effort: use a UDP socket to discover the primary outbound IP.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        pass

    # Fallback to hostname-based resolution.
    try:
        return socket.gethostbyname(socket.gethostname())
    except Exception:
        return None


def _get_memory_info() -> Dict[str, Optional[int]]:
    system = platform.system()

    # Linux: parse /proc/meminfo for total and available in kB
    if system == "Linux":
        meminfo_path = "/proc/meminfo"
        total = available = None
        try:
            with open(meminfo_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        parts = line.split()
                        if len(parts) >= 2:
                            total = _safe_int(parts[1])
                            if total is not None:
                                total *= 1024
                    elif line.startswith("MemAvailable:"):
                        parts = line.split()
                        if len(parts) >= 2:
                            available = _safe_int(parts[1])
                            if available is not None:
                                available *= 1024
            return {"total": total, "available": available}
        except Exception:
            return {"total": None, "available": None}

    # macOS: use sysctl for total; available is non-trivial, so best-effort.
    if system == "Darwin":
        total = available = None
        try:
            out = subprocess.check_output(["sysctl", "-n", "hw.memsize"])  # bytes
            total = _safe_int(out.decode().strip())
        except Exception:
            total = None

        # Try to approximate available using vm_stat (free pages only)
        try:
            pagesize = subprocess.check_output(["sysctl", "-n", "hw.pagesize"])  # bytes
            pagesize = _safe_int(pagesize.decode().strip()) or 4096
            vm_out = subprocess.check_output(["vm_stat"]).decode()
            free_pages = 0
            for line in vm_out.splitlines():
                if line.strip().startswith("Pages free"):
                    # e.g. "Pages free:                               1234."
                    num = ''.join(c for c in line if c.isdigit())
                    free_pages = _safe_int(num) or 0
                    break
            available = free_pages * pagesize
        except Exception:
            available = None

        return {"total": total, "available": available}

    # Windows: use GlobalMemoryStatusEx via ctypes
    if system == "Windows":
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_uint),
                    ("dwMemoryLoad", ctypes.c_uint),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                raise OSError("GlobalMemoryStatusEx failed")
            return {
                "total": int(stat.ullTotalPhys),
                "available": int(stat.ullAvailPhys),
            }
        except Exception:
            return {"total": None, "available": None}

    # Unknown system
    return {"total": None, "available": None}


def _get_disk_usage(path: Optional[str] = None) -> Dict[str, Optional[int]]:
    try:
        if not path:
            if os.name == "nt":
                drive = os.environ.get("SystemDrive", "C:")
                path = drive + "\\"
            else:
                path = "/"
        usage = shutil.disk_usage(path)
        total = int(usage.total)
        used = int(usage.used)
        free = int(usage.free)
        percent = round((used / total) * 100, 2) if total else None
        return {"path": path, "total": total, "used": used, "free": free, "percent": percent}
    except Exception:
        return {"path": path or None, "total": None, "used": None, "free": None, "percent": None}


def _get_uptime_seconds() -> Optional[float]:
    system = platform.system()

    if system == "Linux":
        try:
            with open("/proc/uptime", "r", encoding="utf-8") as f:
                parts = f.read().split()
                return float(parts[0])
        except Exception:
            return None

    if system == "Darwin":
        try:
            out = subprocess.check_output(["sysctl", "-n", "kern.boottime"])  # e.g. { sec = 169..., usec = 0 } ...
            text = out.decode().strip()
            # Extract number after 'sec ='
            sec_index = text.find("sec =")
            if sec_index != -1:
                remainder = text[sec_index + len("sec ="):]
                sec_str = "".join(ch for ch in remainder if ch.isdigit())
                boot_sec = int(sec_str)
                return max(0.0, time.time() - boot_sec)
        except Exception:
            return None
        return None

    if system == "Windows":
        try:
            import ctypes
            GetTickCount64 = ctypes.windll.kernel32.GetTickCount64
            GetTickCount64.restype = ctypes.c_ulonglong
            ms = GetTickCount64()
            return float(ms) / 1000.0
        except Exception:
            return None

    return None


def get_system_info(disk_path: Optional[str] = None) -> Dict[str, Any]:
    uname = platform.uname()

    info: Dict[str, Any] = {
        "os": {
            "system": uname.system,
            "node": uname.node,
            "release": uname.release,
            "version": uname.version,
            "machine": uname.machine,
            "processor": uname.processor,
            "architecture": list(platform.architecture()),
        },
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": sys.executable,
            "compiler": platform.python_compiler(),
            "build": list(platform.python_build()),
        },
        "cpu": {
            "logical_cores": os.cpu_count(),
        },
        "memory": _get_memory_info(),
        "disk": _get_disk_usage(disk_path),
        "network": {
            "hostname": socket.gethostname(),
            "fqdn": socket.getfqdn(),
            "ip_address": _get_primary_ip(),
        },
        "uptime_seconds": _get_uptime_seconds(),
    }

    return info


def _format_bytes(num: Optional[int]) -> str:
    if num is None:
        return "unknown"
    step = 1024.0
    for unit in ["B", "KB", "MB", "GB", "TB", "PB"]:
        if num < step:
            return f"{num:.0f} {unit}"
        num /= step
    return f"{num:.2f} EB"


def _print_text(info: Dict[str, Any]) -> None:
    os_info = info.get("os", {})
    py_info = info.get("python", {})
    cpu_info = info.get("cpu", {})
    mem_info = info.get("memory", {})
    disk_info = info.get("disk", {})
    net_info = info.get("network", {})

    print("System")
    print(f"  OS: {os_info.get('system')} {os_info.get('release')} ({os_info.get('machine')})")
    print(f"  Version: {os_info.get('version')}")
    print(f"  Processor: {os_info.get('processor')}")

    print("Python")
    print(f"  Version: {py_info.get('version')} ({py_info.get('implementation')})")
    print(f"  Executable: {py_info.get('executable')}")

    print("CPU")
    print(f"  Logical cores: {cpu_info.get('logical_cores')}")

    print("Memory")
    print(f"  Total: {_format_bytes(mem_info.get('total'))}")
    print(f"  Available: {_format_bytes(mem_info.get('available'))}")

    print("Disk")
    print(f"  Path: {disk_info.get('path')}")
    print(f"  Total: {_format_bytes(disk_info.get('total'))}")
    print(f"  Used: {_format_bytes(disk_info.get('used'))}")
    print(f"  Free: {_format_bytes(disk_info.get('free'))}")
    percent = disk_info.get("percent")
    print(f"  Usage: {percent}%" if percent is not None else "  Usage: unknown")

    print("Network")
    print(f"  Hostname: {net_info.get('hostname')}")
    print(f"  FQDN: {net_info.get('fqdn')}")
    print(f"  IP address: {net_info.get('ip_address')}")

    print("Uptime")
    uptime = info.get("uptime_seconds")
    if isinstance(uptime, (int, float)):
        print(f"  {uptime:.0f} seconds")
    else:
        print("  unknown")


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="Get system information (获取电脑信息)")
    parser.add_argument("--format", choices=["json", "text"], default="json", help="Output format")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output")
    parser.add_argument("--disk-path", default=None, help="Path to compute disk usage for (defaults to system root)")

    args = parser.parse_args(argv)

    info = get_system_info(disk_path=args.disk_path)

    if args.format == "json":
        if args.pretty:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        else:
            print(json.dumps(info, ensure_ascii=False))
    else:
        _print_text(info)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
