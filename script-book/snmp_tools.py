"""
snmp_tools.py
SNMP-based data collection from network devices (switches, routers, firewalls).

Requires: pysnmp >= 7.0 (the modern, asyncio-based Lextudio release)
    pip install pysnmp --break-system-packages

Every public function here takes a `device` dict (as loaded from devices.yaml
via config.get_device()) and returns plain Python data (dict/list) so it can
be JSON-serialized and handed straight to an LLM as a tool result.

Note: pysnmp's API is asyncio-native as of v7. The public functions below are
synchronous wrappers (using asyncio.run) so the rest of the codebase — and any
LLM tool-calling layer — can call them like ordinary functions. Internally,
each high-level collector that needs several OIDs (get_system_info,
get_interfaces, etc.) fires them concurrently with asyncio.gather rather than
one after another -- with a 3s timeout per OID, a naive sequential
get_system_info against an unreachable device takes 5x longer than it needs
to; gathering them concurrently keeps the wait bounded to a single timeout.
"""

import asyncio

from pysnmp.hlapi.v3arch.asyncio import (
    SnmpEngine, CommunityData, UsmUserData, UdpTransportTarget, ContextData,
    ObjectType, ObjectIdentity, get_cmd, next_cmd,
    usmHMACSHAAuthProtocol, usmHMACMD5AuthProtocol,
    usmAesCfb128Protocol, usmDESPrivProtocol,
)

from config import OID

TIMEOUT = 3       # seconds per SNMP request
RETRIES = 1


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------

def _auth_data(device):
    """Build the pysnmp auth object (CommunityData or UsmUserData) for a device."""
    version = str(device.get("snmp_version", "2c"))

    if version == "3":
        v3 = device["snmp_v3"]
        auth_proto = usmHMACSHAAuthProtocol if v3.get("auth_protocol", "SHA").upper() == "SHA" \
            else usmHMACMD5AuthProtocol
        priv_proto = usmAesCfb128Protocol if v3.get("priv_protocol", "AES").upper() == "AES" \
            else usmDESPrivProtocol
        return UsmUserData(
            v3["user"],
            v3.get("auth_key"),
            v3.get("priv_key"),
            authProtocol=auth_proto,
            privProtocol=priv_proto,
        )

    # default: v2c
    return CommunityData(device.get("community", "public"), mpModel=1)


async def _target(device):
    return await UdpTransportTarget.create(
        (device["host"], 161), timeout=TIMEOUT, retries=RETRIES
    )


# ---------------------------------------------------------------------------
# Low-level GET / WALK (async core, sync wrappers exposed below)
# ---------------------------------------------------------------------------

async def _snmp_get_async(device, oid, engine=None, target=None):
    """Core async GET. Pass a shared engine/target to batch several GETs
    for the same device without renegotiating the transport each time."""
    engine = engine or SnmpEngine()
    target = target or await _target(device)
    error_indication, error_status, _, var_binds = await get_cmd(
        engine,
        _auth_data(device),
        target,
        ContextData(),
        ObjectType(ObjectIdentity(oid)),
    )
    if error_indication or error_status:
        return None
    return str(var_binds[0][1])


async def _snmp_walk_async(device, oid, engine=None, target=None):
    """Walk a table column. Returns {index: value} keyed by the trailing OID index."""
    results = {}
    engine = engine or SnmpEngine()
    auth = _auth_data(device)
    target = target or await _target(device)

    base_oid = ObjectIdentity(oid)
    var_bind = ObjectType(base_oid)

    while True:
        error_indication, error_status, _, var_binds = await next_cmd(
            engine, auth, target, ContextData(), var_bind, lexicographicMode=False
        )
        if error_indication or error_status or not var_binds:
            break

        returned_oid, value = var_binds[0]
        oid_str = str(returned_oid)
        if not oid_str.startswith(oid + "."):
            break  # walked past the end of this table column

        index = oid_str[len(oid) + 1:]
        results[index] = str(value)
        var_bind = ObjectType(ObjectIdentity(returned_oid))

    return results


def snmp_get(device, oid):
    """Single SNMP GET. Returns the value as a string, or None on error."""
    return asyncio.run(_snmp_get_async(device, oid))


def snmp_walk(device, oid):
    """
    SNMP WALK over a table column. Returns a dict of {index: value}
    where index is the trailing part of the OID (e.g. interface index,
    or full 'index.suffix' for tables keyed by more than one field).
    """
    return asyncio.run(_snmp_walk_async(device, oid))


async def _gather_gets(device, oids):
    """Run several GETs for one device concurrently. `oids` is a dict of
    {label: oid}; returns {label: value}."""
    engine = SnmpEngine()
    target = await _target(device)
    labels = list(oids.keys())
    coros = [_snmp_get_async(device, oids[label], engine, target) for label in labels]
    values = await asyncio.gather(*coros)
    return dict(zip(labels, values))


async def _gather_walks(device, oids):
    """Run several WALKs for one device concurrently. `oids` is a dict of
    {label: oid}; returns {label: {index: value}}."""
    engine = SnmpEngine()
    target = await _target(device)
    labels = list(oids.keys())
    coros = [_snmp_walk_async(device, oids[label], engine, target) for label in labels]
    values = await asyncio.gather(*coros)
    return dict(zip(labels, values))


# ---------------------------------------------------------------------------
# High-level collector functions (these are the "tools")
# ---------------------------------------------------------------------------

def get_system_info(device):
    """Basic identity: hostname, description, uptime, contact, location."""
    r = asyncio.run(_gather_gets(device, {
        "sysName": OID["sysName"],
        "sysDescr": OID["sysDescr"],
        "sysUpTime_ticks": OID["sysUpTime"],
        "sysContact": OID["sysContact"],
        "sysLocation": OID["sysLocation"],
    }))
    return {"device": device["name"], **r}


def get_cpu(device):
    """
    CPU utilization (%). Tries Cisco-specific OID first, falls back to
    the generic Host Resources MIB (averaged across all processors).
    """
    cisco_val = snmp_get(device, OID["cpmCPUTotal5minRev"])
    if cisco_val is not None:
        return {"device": device["name"], "cpu_percent": int(cisco_val), "source": "cisco"}

    loads = snmp_walk(device, OID["hrProcessorLoad"])
    if loads:
        values = [int(v) for v in loads.values()]
        return {
            "device": device["name"],
            "cpu_percent": round(sum(values) / len(values), 1),
            "source": "host-resources-mib",
        }

    return {"device": device["name"], "cpu_percent": None, "error": "no CPU OID responded"}


def get_memory(device):
    """
    Memory utilization. Tries Cisco memory pool OIDs first, falls back to
    Host Resources storage table (RAM entry).
    """
    cisco = asyncio.run(_gather_walks(device, {
        "used": OID["ciscoMemoryPoolUsed"],
        "free": OID["ciscoMemoryPoolFree"],
    }))
    used, free = cisco["used"], cisco["free"]
    if used and free:
        pools = []
        for idx in used:
            u = int(used[idx])
            f = int(free.get(idx, 0))
            total = u + f
            pct = round((u / total) * 100, 1) if total else None
            pools.append({"pool_index": idx, "used_bytes": u, "free_bytes": f, "percent_used": pct})
        return {"device": device["name"], "memory_pools": pools, "source": "cisco"}

    hr = asyncio.run(_gather_walks(device, {
        "descrs": OID["hrStorageDescr"],
        "used": OID["hrStorageUsed"],
        "size": OID["hrStorageSize"],
    }))
    descrs, used_hr, size_hr = hr["descrs"], hr["used"], hr["size"]
    for idx, descr in descrs.items():
        if "ram" in descr.lower() or "physical memory" in descr.lower():
            u = int(used_hr.get(idx, 0))
            s = int(size_hr.get(idx, 0))
            pct = round((u / s) * 100, 1) if s else None
            return {
                "device": device["name"],
                "memory_percent": pct,
                "used_units": u,
                "total_units": s,
                "source": "host-resources-mib",
            }

    return {"device": device["name"], "error": "no memory OID responded"}


def get_interfaces(device, only_down=False):
    """
    List all interfaces with name, admin/oper status, speed, and error counters.
    Set only_down=True to return only interfaces that are administratively up
    but operationally down (the classic "port is down" alert).
    """
    r = asyncio.run(_gather_walks(device, {
        "names": OID["ifName"],
        "descr": OID["ifDescr"],
        "admin": OID["ifAdminStatus"],
        "oper": OID["ifOperStatus"],
        "speed": OID["ifSpeed"],
        "in_err": OID["ifInErrors"],
        "out_err": OID["ifOutErrors"],
    }))
    names = r["names"] or r["descr"]
    admin, oper, speed, in_err, out_err = r["admin"], r["oper"], r["speed"], r["in_err"], r["out_err"]

    status_map = {"1": "up", "2": "down", "3": "testing"}
    interfaces = []

    for idx, name in names.items():
        entry = {
            "index": idx,
            "name": name,
            "admin_status": status_map.get(admin.get(idx), "unknown"),
            "oper_status": status_map.get(oper.get(idx), "unknown"),
            "speed_bps": speed.get(idx),
            "in_errors": in_err.get(idx),
            "out_errors": out_err.get(idx),
        }
        if only_down:
            if entry["admin_status"] == "up" and entry["oper_status"] == "down":
                interfaces.append(entry)
        else:
            interfaces.append(entry)

    return {"device": device["name"], "interfaces": interfaces}


def get_mac_table(device):
    """Bridge-MIB MAC address table: which MAC is learned on which port index."""
    r = asyncio.run(_gather_walks(device, {
        "addrs": OID["dot1dTpFdbAddress"],
        "ports": OID["dot1dTpFdbPort"],
    }))
    addrs, ports = r["addrs"], r["ports"]

    entries = []
    for idx, mac_raw in addrs.items():
        entries.append({
            "mac": mac_raw,
            "bridge_port": ports.get(idx),
        })
    return {"device": device["name"], "mac_table": entries}


def get_arp_table(device):
    """IP-MIB ARP table: IP-to-MAC mappings known by this device."""
    entries = snmp_walk(device, OID["ipNetToMediaPhysAddress"])
    return {"device": device["name"], "arp_table": [
        {"index": idx, "mac": mac} for idx, mac in entries.items()
    ]}


def get_hardware_inventory(device):
    """Entity-MIB inventory: model names and serial numbers of hardware modules."""
    r = asyncio.run(_gather_walks(device, {
        "descr": OID["entPhysicalDescr"],
        "model": OID["entPhysicalModelName"],
        "serial": OID["entPhysicalSerialNum"],
    }))
    descr, model, serial = r["descr"], r["model"], r["serial"]

    modules = []
    for idx in descr:
        modules.append({
            "index": idx,
            "description": descr.get(idx),
            "model": model.get(idx),
            "serial": serial.get(idx),
        })
    return {"device": device["name"], "hardware": modules}
