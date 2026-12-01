"""
tools.py
The "tool layer" — clean, flat functions that take simple arguments
(device name, MAC, IP, etc.) and return JSON-serializable results.

This is the layer you'd expose to an LLM as function-calling tools.
Each function here fans out to snmp_tools.py / ssh_tools.py under the hood,
so the LLM never needs to know about SNMP OIDs or CLI syntax.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed

import config
import snmp_tools
import ssh_tools


def _run_across_devices(fn, device_names=None, max_workers=10):
    """
    Run a single-device function (snmp_tools.X or ssh_tools.X) across
    multiple devices concurrently. If device_names is None, uses all devices.
    """
    devices = config.load_devices()
    if device_names:
        wanted = {d.lower() for d in device_names}
        devices = [d for d in devices if d["name"].lower() in wanted]

    results = []
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(fn, d): d["name"] for d in devices}
        for future in as_completed(futures):
            name = futures[future]
            try:
                results.append(future.result())
            except Exception as e:
                results.append({"device": name, "error": str(e)})
    return results


# ---------------------------------------------------------------------------
# Inventory / identity
# ---------------------------------------------------------------------------

def get_switch_inventory():
    """List every device known to this system, with basic identity info."""
    return _run_across_devices(snmp_tools.get_system_info)


def get_hardware_inventory(hostname=None):
    """Model + serial number info, for one device or all devices."""
    names = [hostname] if hostname else None
    return _run_across_devices(snmp_tools.get_hardware_inventory, names)


# ---------------------------------------------------------------------------
# Health metrics
# ---------------------------------------------------------------------------

def get_cpu(hostname=None):
    """CPU utilization for one device, or all devices if hostname is omitted."""
    names = [hostname] if hostname else None
    return _run_across_devices(snmp_tools.get_cpu, names)


def get_memory(hostname=None):
    """Memory utilization for one device, or all devices if hostname is omitted."""
    names = [hostname] if hostname else None
    return _run_across_devices(snmp_tools.get_memory, names)


def get_high_cpu_switches(threshold=80):
    """Return only the devices whose CPU utilization is above `threshold` percent."""
    results = get_cpu()
    flagged = []
    for r in results:
        pct = r.get("cpu_percent")
        if pct is not None and pct >= threshold:
            flagged.append(r)
    return flagged


# ---------------------------------------------------------------------------
# Interfaces
# ---------------------------------------------------------------------------

def get_interface_status(hostname):
    """Full interface table (name, admin/oper status, speed, errors) for one device."""
    device = config.get_device(hostname)
    return snmp_tools.get_interfaces(device)


def get_down_interfaces(hostname=None):
    """
    Interfaces that are administratively up but operationally down,
    across one device or the whole inventory.
    """
    devices = [config.get_device(hostname)] if hostname else config.load_devices()
    results = []
    for d in devices:
        r = snmp_tools.get_interfaces(d, only_down=True)
        if r["interfaces"]:
            results.append(r)
    return results


def get_port_errors(hostname, min_errors=1):
    """Interfaces on a device with nonzero in/out error counters."""
    data = snmp_tools.get_interfaces(config.get_device(hostname))
    flagged = [
        i for i in data["interfaces"]
        if (i.get("in_errors") and int(i["in_errors"]) >= min_errors)
        or (i.get("out_errors") and int(i["out_errors"]) >= min_errors)
    ]
    return {"device": hostname, "interfaces_with_errors": flagged}


# ---------------------------------------------------------------------------
# MAC / ARP / IP lookups
# ---------------------------------------------------------------------------

def find_mac(mac_address):
    """
    Search every device's MAC address table for a given MAC.
    Returns a list of {device, bridge_port} matches.
    """
    mac_address = mac_address.lower().replace("-", ":")
    matches = []
    for result in _run_across_devices(snmp_tools.get_mac_table):
        for entry in result.get("mac_table", []):
            if mac_address in entry["mac"].lower():
                matches.append({"device": result["device"], "bridge_port": entry["bridge_port"]})
    return matches


def find_ip(ip_address):
    """
    Search every device's ARP table for a given IP address, returning the MAC
    it resolves to and which device reported it.
    """
    matches = []
    for result in _run_across_devices(snmp_tools.get_arp_table):
        for entry in result.get("arp_table", []):
            if ip_address in entry["index"]:
                matches.append({"device": result["device"], "mac": entry["mac"]})
    return matches


# ---------------------------------------------------------------------------
# CLI escape hatch (SSH)
# ---------------------------------------------------------------------------

def run_show_command(hostname, command):
    """Run an arbitrary read-only CLI command on a device and return the raw output."""
    device = config.get_device(hostname)
    return ssh_tools.run_show_command(device, command)


def get_version(hostname):
    """Vendor-appropriate 'show version' for a device."""
    device = config.get_device(hostname)
    return ssh_tools.get_version(device)
