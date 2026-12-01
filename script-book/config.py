"""
config.py
Loads devices.yaml and holds well-known SNMP OIDs used across the toolkit.
"""

import yaml
from pathlib import Path

DEVICES_FILE = Path(__file__).parent / "devices.yaml"


def load_devices():
    """Return the list of device dicts from devices.yaml."""
    with open(DEVICES_FILE, "r") as f:
        data = yaml.safe_load(f)
    return data.get("devices", [])


def get_device(name):
    """Look up a single device dict by its 'name' field. Raises KeyError if not found."""
    for d in load_devices():
        if d["name"].lower() == name.lower():
            return d
    raise KeyError(f"Device '{name}' not found in devices.yaml")


# ---------------------------------------------------------------------------
# Standard MIB-II OIDs (vendor-agnostic, work almost everywhere)
# ---------------------------------------------------------------------------
OID = {
    "sysDescr": "1.3.6.1.2.1.1.1.0",
    "sysUpTime": "1.3.6.1.2.1.1.3.0",
    "sysContact": "1.3.6.1.2.1.1.4.0",
    "sysName": "1.3.6.1.2.1.1.5.0",
    "sysLocation": "1.3.6.1.2.1.1.6.0",

    # Interfaces (IF-MIB) - these are TABLES, walked per-interface index
    "ifDescr": "1.3.6.1.2.1.2.2.1.2",
    "ifType": "1.3.6.1.2.1.2.2.1.3",
    "ifMtu": "1.3.6.1.2.1.2.2.1.4",
    "ifSpeed": "1.3.6.1.2.1.2.2.1.5",
    "ifPhysAddress": "1.3.6.1.2.1.2.2.1.6",
    "ifAdminStatus": "1.3.6.1.2.1.2.2.1.7",   # 1=up, 2=down, 3=testing
    "ifOperStatus": "1.3.6.1.2.1.2.2.1.8",    # 1=up, 2=down, 3=testing
    "ifInOctets": "1.3.6.1.2.1.2.2.1.10",
    "ifOutOctets": "1.3.6.1.2.1.2.2.1.16",
    "ifInErrors": "1.3.6.1.2.1.2.2.1.14",
    "ifOutErrors": "1.3.6.1.2.1.2.2.1.20",

    # ifXTable (higher capacity 64-bit counters + human-readable names)
    "ifName": "1.3.6.1.2.1.31.1.1.1.1",
    "ifHCInOctets": "1.3.6.1.2.1.31.1.1.1.6",
    "ifHCOutOctets": "1.3.6.1.2.1.31.1.1.1.10",
    "ifAlias": "1.3.6.1.2.1.31.1.1.1.18",

    # ARP table (IP-MIB, ipNetToMedia / ipNetToPhysical)
    "ipNetToMediaPhysAddress": "1.3.6.1.2.1.4.22.1.2",

    # Bridge MIB - MAC address table (dot1dTpFdbTable)
    "dot1dTpFdbAddress": "1.3.6.1.2.1.17.4.3.1.1",
    "dot1dTpFdbPort": "1.3.6.1.2.1.17.4.3.1.2",

    # Entity MIB - hardware inventory (serials, model names)
    "entPhysicalDescr": "1.3.6.1.2.1.47.1.1.1.1.2",
    "entPhysicalName": "1.3.6.1.2.1.47.1.1.1.1.7",
    "entPhysicalSerialNum": "1.3.6.1.2.1.47.1.1.1.1.11",
    "entPhysicalModelName": "1.3.6.1.2.1.47.1.1.1.1.13",

    # Cisco-specific CPU/Memory (widely supported on IOS/IOS-XE)
    "cpmCPUTotal5minRev": "1.3.6.1.4.1.9.9.109.1.1.1.1.8",
    "ciscoMemoryPoolUsed": "1.3.6.1.4.1.9.9.48.1.1.1.5",
    "ciscoMemoryPoolFree": "1.3.6.1.4.1.9.9.48.1.1.1.6",

    # Host Resources MIB (generic CPU/memory, works on many non-Cisco platforms too)
    "hrProcessorLoad": "1.3.6.1.2.1.25.3.3.1.2",
    "hrStorageDescr": "1.3.6.1.2.1.25.2.3.1.3",
    "hrStorageUsed": "1.3.6.1.2.1.25.2.3.1.6",
    "hrStorageSize": "1.3.6.1.2.1.25.2.3.1.5",
}
