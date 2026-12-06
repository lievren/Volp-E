"""Read-only Wi-Fi discovery and local certificate refresh, never a Wi-Fi edit."""
import ipaddress
import json
import logging
import ssl
import subprocess


def wifi_addresses():
    result = json.loads(subprocess.check_output(['ip','-j','-4','address','show','dev','wlan0'], timeout=3))
    values = []
    for interface in result:
        for address in interface.get('addr_info', []):
            value = ipaddress.ip_address(address['local'])
            if value.version == 4 and value.is_private and not value.is_loopback:
                values.append(str(value))
    return values


def refresh_if_needed(server, config_path, addresses):
    if not addresses or all(value+':9443' in server.allowed_hosts for value in addresses):
        return False
    from tools.pi_mobile_setup import setup
    setup(config_path.parent, addresses, add=True)
    data = json.loads(config_path.read_text())
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(data['certificate'], data['key'])
    server.allowed_hosts = set(data['allowed_hosts'])
    server.tls = context
    return True


def watch(server, config_path, stop):
    while not stop.is_set():
        try:
            refresh_if_needed(server, config_path, wifi_addresses())
        except Exception as exc:
            logging.getLogger(__name__).warning('mobile_certificate_refresh_failed reason=%s',type(exc).__name__)
        stop.wait(30)
