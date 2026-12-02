"""Endereços utilizáveis pelo celular, com a interface física identificada."""
from dataclasses import dataclass

from horizonte.local_network import private_address

VIRTUAL_NAMES = ('vethernet', 'hyper-v', 'virtualbox', 'vmware', 'docker', 'wsl',
                 'loopback', 'vpn', 'tap-', 'tailscale', 'zerotier', 'wireguard')


@dataclass(frozen=True)
class LanAddress:
    address: str
    name: str
    wireless: bool

    @property
    def label(self):
        return f'{self.name} · {self.address}'


def rank_lan_addresses(interfaces):
    """Entrada simples para testar redes virtuais sem consultar a rede real."""
    found = {}
    for interface in interfaces:
        if not interface['up'] or not interface['running'] or interface['kind'] in ('loopback', 'virtual'):
            continue
        name = interface['name']
        if any(token in name.casefold() for token in VIRTUAL_NAMES):
            continue
        for address in interface['addresses']:
            if not private_address(address) or address.startswith(('127.', '169.254.')):
                continue
            candidate = LanAddress(address, name, interface['kind'] == 'wifi')
            previous = found.get(address)
            if previous is None or candidate.wireless:
                found[address] = candidate
    return sorted(found.values(), key=lambda item: (not item.wireless, item.name.casefold(), item.address))


def local_lan_addresses():
    from PySide6.QtNetwork import QNetworkInterface
    records = []
    kinds = {QNetworkInterface.InterfaceType.Wifi: 'wifi',
             QNetworkInterface.InterfaceType.Loopback: 'loopback',
             QNetworkInterface.InterfaceType.Virtual: 'virtual'}
    for interface in QNetworkInterface.allInterfaces():
        flags = interface.flags()
        records.append(dict(name=interface.humanReadableName() or interface.name(),
                            kind=kinds.get(interface.type(), 'other'),
                            up=bool(flags & QNetworkInterface.InterfaceFlag.IsUp),
                            running=bool(flags & QNetworkInterface.InterfaceFlag.IsRunning),
                            addresses=[entry.ip().toString() for entry in interface.addressEntries()]))
    return rank_lan_addresses(records)
