"""Per-asset Monitor device + auth token for the heat demo.

File heat-devices.env (gitignored, secret): one line per track asset, <asset>=<deviceId>:<device auth token>
Written by attach_track_to_monitor.py, read by trigger_heat.sh and reset_demo.py.
"""
from pathlib import Path

FILE = Path(__file__).parent / "heat-devices.env"


def load():
    out = {}
    if FILE.exists():
        for line in FILE.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                asset, rest = line.split("=", 1)
                device, _, token = rest.partition(":")
                out[asset.strip()] = (device, token)
    return out


def save(asset, device, token):
    d = load()
    d[asset] = (device, token)
    FILE.write_text("# <asset>=<Monitor deviceId>:<device auth token>. Secret. Written by attach_track_to_monitor.py\n"
                    + "".join(f"{a}={dv}:{t}\n" for a, (dv, t) in d.items()))
    FILE.chmod(0o600)
