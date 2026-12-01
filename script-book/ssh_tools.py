"""
ssh_tools.py
SSH-based data collection from network devices via Netmiko.

Use this when the information you need isn't cleanly exposed over SNMP
(e.g. full "show version", routing tables, config diffs) or when a device
doesn't support SNMP at all.

Requires: netmiko
    pip install netmiko --break-system-packages
"""

from netmiko import ConnectHandler, NetmikoTimeoutException, NetmikoAuthenticationException

# Per-vendor "show version" command (most are the same, a few differ)
VERSION_COMMAND = {
    "cisco_ios": "show version",
    "cisco_nxos": "show version",
    "cisco_xr": "show version",
    "arista_eos": "show version",
    "juniper_junos": "show version",
    "huawei": "display version",
    "fortinet": "get system status",
    "mikrotik_routeros": "/system resource print",
    "hp_comware": "display version",
}

INTERFACE_STATUS_COMMAND = {
    "cisco_ios": "show ip interface brief",
    "cisco_nxos": "show interface brief",
    "arista_eos": "show interfaces status",
    "juniper_junos": "show interfaces terse",
    "huawei": "display interface brief",
    "fortinet": "get system interface",
    "mikrotik_routeros": "/interface print",
    "hp_comware": "display interface brief",
}


def _connect(device):
    """Open a Netmiko SSH connection for a device dict from devices.yaml."""
    params = {
        "device_type": device["device_type"],
        "host": device["host"],
        "username": device["ssh_username"],
        "password": device["ssh_password"],
    }
    return ConnectHandler(**params)


def run_show_command(device, command):
    """
    Run an arbitrary read-only 'show'/'display' style command and return raw text.
    This is the general escape hatch for anything not covered by a dedicated function.
    """
    try:
        with _connect(device) as conn:
            output = conn.send_command(command)
        return {"device": device["name"], "command": command, "output": output}
    except (NetmikoTimeoutException, NetmikoAuthenticationException) as e:
        return {"device": device["name"], "command": command, "error": str(e)}


def get_version(device):
    """Run the vendor-appropriate 'show version' equivalent."""
    cmd = VERSION_COMMAND.get(device["device_type"], "show version")
    return run_show_command(device, cmd)


def get_interface_status_cli(device):
    """
    Run the vendor-appropriate interface brief/status command.
    Complements snmp_tools.get_interfaces() with a raw CLI view (useful when
    the LLM wants to see the output a human operator would see).
    """
    cmd = INTERFACE_STATUS_COMMAND.get(device["device_type"], "show interfaces status")
    return run_show_command(device, cmd)


def get_running_config(device):
    """Fetch the running configuration (Cisco-style 'show run' equivalent)."""
    cmd_map = {
        "cisco_ios": "show running-config",
        "cisco_nxos": "show running-config",
        "arista_eos": "show running-config",
        "juniper_junos": "show configuration",
        "huawei": "display current-configuration",
        "fortinet": "show full-configuration",
        "mikrotik_routeros": "/export",
        "hp_comware": "display current-configuration",
    }
    cmd = cmd_map.get(device["device_type"], "show running-config")
    return run_show_command(device, cmd)


def find_mac_on_switch(device, mac_address):
    """
    Ask a switch's CLI directly which port a MAC address is on
    (useful as a live cross-check against the SNMP MAC table).
    """
    cmd_map = {
        "cisco_ios": f"show mac address-table address {mac_address}",
        "cisco_nxos": f"show mac address-table address {mac_address}",
        "arista_eos": f"show mac address-table address {mac_address}",
        "huawei": f"display mac-address {mac_address}",
        "hp_comware": f"display mac-address {mac_address}",
    }
    cmd = cmd_map.get(device["device_type"])
    if not cmd:
        return {"device": device["name"], "error": f"no MAC lookup command defined for {device['device_type']}"}
    return run_show_command(device, cmd)
