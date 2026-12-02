from horizonte.network_addresses import rank_lan_addresses


def interface(name, address, kind='other', up=True, running=True):
    return dict(name=name, addresses=[address], kind=kind, up=up, running=running)


def test_wifi_has_priority_and_hyper_v_is_not_offered():
    result=rank_lan_addresses([
        interface('vEthernet (Default Switch)','172.18.144.1'),
        interface('Ethernet','10.1.1.3'),
        interface('Wi-Fi','192.168.50.10','wifi'),
    ])
    assert [r.address for r in result]==['192.168.50.10','10.1.1.3']
    assert result[0].label=='Wi-Fi · 192.168.50.10'


def test_real_172_network_is_allowed_while_virtual_vpn_and_invalid_are_removed():
    result=rank_lan_addresses([
        interface('Wi-Fi','172.18.1.12','wifi'),
        interface('VirtualBox Host-Only','172.18.144.1'),
        interface('Work VPN','10.20.30.4'),
        interface('Loopback','127.0.0.1','loopback'),
        interface('Ethernet','169.254.1.2'),
        interface('Wi-Fi Direct','192.168.137.1','virtual'),
        interface('Ethernet desconectada','192.168.1.30',up=False),
        interface('Outra rede','192.168.1.40',running=False),
        interface('IPv6','fe80::1234'),
    ])
    assert [r.address for r in result]==['172.18.1.12']


def test_duplicate_addresses_are_not_repeated():
    result=rank_lan_addresses([interface('Ethernet','192.168.50.10'),interface('Wi-Fi','192.168.50.10','wifi')])
    assert len(result)==1 and result[0].wireless
