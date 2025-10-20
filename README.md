# System Info (Python)

A small, dependency-free Python script to retrieve common system information.

It works across Linux, macOS, and Windows using only the Python standard library.

## Usage

- Print system information as JSON (default):

```bash
python3 system_info.py
```

- Pretty JSON output:

```bash
python3 system_info.py --pretty
```

- Human-readable text output:

```bash
python3 system_info.py --format text
```

- Disk usage for a specific path:

```bash
python3 system_info.py --disk-path /home
```

## Fields

- os: Basic OS details (system, release, machine, processor, architecture)
- python: Python interpreter details (version, implementation, executable)
- cpu: Logical core count
- memory: Total and available memory (best-effort, platform-dependent)
- disk: Disk usage for a given path (defaults to system root)
- network: Hostname, FQDN, and primary IP address
- uptime_seconds: System uptime in seconds (best-effort)

## Notes

- Memory and uptime are best-effort on some platforms and may return `null` if not available.
- No external packages (like `psutil`) are required.
