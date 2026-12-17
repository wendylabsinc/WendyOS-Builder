#!/usr/bin/env python3
"""Load wendy-nan.nft into a throwaway network namespace and check that only
the mesh's marked UDP sockets can use wnanndi0, in either direction."""
from pathlib import Path
import json
import os
import subprocess
import sys
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / 'recipes-core/wendyos-mesh-policy/files/wendy-nan.nft'
MARK = '0x10000000'
DEVICE, PEER = '10.89.1.1', '10.89.1.2'
DEVICE6, PEER6 = 'fe80::1', 'fe80::2'
OUTSIDE_DEVICE, OUTSIDE_PEER = '192.0.2.1', '192.0.2.2'

ADDRESS = textwrap.dedent('''
    import socket, sys

    def address(text, port):
        # A 2-tuple drops the %scope of a link-local address; pass its index.
        host, _, scope = text.partition('%')
        if ':' not in host:
            return host, port
        return host, port, 0, socket.if_nametoindex(scope) if scope else 0
''')

# argv: address port bind-interface|- mark. Prints the size of each datagram.
RECEIVER = ADDRESS + textwrap.dedent('''
    family = socket.AF_INET6 if ':' in sys.argv[1] else socket.AF_INET
    s = socket.socket(family, socket.SOCK_DGRAM)
    if sys.argv[3] != '-':
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, sys.argv[3].encode())
    s.setsockopt(socket.SOL_SOCKET, socket.SO_MARK, int(sys.argv[4], 0))
    s.bind(address(sys.argv[1], int(sys.argv[2])))
    s.settimeout(1)
    print('ready', flush=True)
    while True:
        try:
            print(len(s.recv(65535)), flush=True)
        except TimeoutError:
            break
''')

# argv: address port bind-interface|- mark source|- size...
# Prints EPERM per refused send.
SENDER = ADDRESS + textwrap.dedent('''
    family = socket.AF_INET6 if ':' in sys.argv[1] else socket.AF_INET
    s = socket.socket(family, socket.SOCK_DGRAM)
    if sys.argv[3] != '-':
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, sys.argv[3].encode())
    s.setsockopt(socket.SOL_SOCKET, socket.SO_MARK, int(sys.argv[4], 0))
    if sys.argv[5] != '-':
        s.bind(address(sys.argv[5], 0))
    for size in sys.argv[6:]:
        try:
            s.sendto(bytes(int(size)), address(sys.argv[1], int(sys.argv[2])))
        except PermissionError:
            print('EPERM', flush=True)
''')

# argv: address port mark. A listener on the device, open for three seconds.
LISTENER = textwrap.dedent('''
    import socket, sys, time
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_MARK, int(sys.argv[3], 0))
    s.bind((sys.argv[1], int(sys.argv[2])))
    s.listen()
    print('ready', flush=True)
    time.sleep(3)
''')

CONNECT = textwrap.dedent('''
    import socket, sys
    s = socket.socket()
    s.settimeout(1)
    try:
        s.connect((sys.argv[1], int(sys.argv[2])))
        print('connected')
    except OSError as error:
        print(type(error).__name__)
''')


@unittest.skipUnless(os.getenv('WENDY_TEST_NAN_FIREWALL') == '1',
                     'needs root (or a user namespace), nft, iproute2 and nsenter')
class NanFirewallTest(unittest.TestCase):
    def setUp(self):
        self.device = self.namespace()
        self.peer = self.namespace()
        self.ns(self.device, 'ip', 'link', 'set', 'lo', 'up')
        self.ns(self.peer, 'ip', 'link', 'set', 'lo', 'up')
        self.ns(self.device, 'ip', 'link', 'add', 'wnanndi0', 'type', 'veth', 'peer', 'name', 'peer0')
        self.ns(self.device, 'ip', 'link', 'set', 'peer0', 'netns', str(self.peer.pid))
        for pid, iface, address, address6 in ((self.device, 'wnanndi0', DEVICE, DEVICE6),
                                              (self.peer, 'peer0', PEER, PEER6)):
            self.ns(pid, 'ip', 'addr', 'add', address + '/16', 'dev', iface)
            self.ns(pid, 'ip', '-6', 'addr', 'add', address6 + '/64', 'dev', iface, 'nodad')
            self.ns(pid, 'ip', 'link', 'set', iface, 'up')
        # The input chain drops neighbour discovery, which would hide every
        # IPv6 verdict. Pin the neighbours as the agent does for its peers.
        for pid, iface, other, other_iface, address6 in ((self.device, 'wnanndi0', self.peer, 'peer0', PEER6),
                                                         (self.peer, 'peer0', self.device, 'wnanndi0', DEVICE6)):
            mac = json.loads(self.ns(other, 'ip', '-j', 'link', 'show', other_iface))[0]['address']
            self.ns(pid, 'ip', '-6', 'neigh', 'replace', address6, 'lladdr', mac, 'dev', iface, 'nud', 'permanent')
        self.ns(self.device, 'nft', '-f', str(RULES))
        loaded = self.ns(self.device, 'nft', 'list', 'ruleset')
        # A reload must replace the table, not append a copy of each rule.
        self.ns(self.device, 'nft', '-f', str(RULES))
        self.assertEqual(self.ns(self.device, 'nft', 'list', 'ruleset'), loaded)

    def namespace(self):
        process = subprocess.Popen(['unshare', '--net', 'sh', '-c', 'echo ready; exec sleep 600'],
                                   stdout=subprocess.PIPE, text=True)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.assertEqual(process.stdout.readline().strip(), 'ready')
        return process

    def command(self, process, *args):
        return ['nsenter', f'--net=/proc/{process.pid}/ns/net', *args]

    def ns(self, process, *args):
        return subprocess.run(self.command(process, *args), check=True, text=True,
                              capture_output=True).stdout

    def exchange(self, receiver, address, iface, mark, sender, destination, sender_iface, sender_mark,
                 sender_source='-'):
        """Send 100 B and a fragmented 6000 B datagram; return what arrived and the send errors."""
        port = '4433'
        listening = subprocess.Popen(self.command(receiver, sys.executable, '-I', '-c', RECEIVER,
                                                  address, port, iface, mark),
                                     stdout=subprocess.PIPE, text=True)
        self.addCleanup(listening.kill)
        self.assertEqual(listening.stdout.readline().strip(), 'ready')
        errors = self.ns(sender, sys.executable, '-I', '-c', SENDER, destination, port,
                         sender_iface, sender_mark, sender_source, '100', '6000').split()
        received = [int(size) for size in listening.communicate(timeout=10)[0].split()]
        return received, errors

    def test_mesh_socket_receives_marked_udp(self):
        received, _ = self.exchange(self.device, DEVICE, 'wnanndi0', MARK, self.peer, DEVICE, '-', '0')
        self.assertEqual(received, [100, 6000])

    def test_unmarked_socket_receives_nothing(self):
        received, _ = self.exchange(self.device, DEVICE, 'wnanndi0', '0', self.peer, DEVICE, '-', '0')
        self.assertEqual(received, [])

    def test_ipv6_is_dropped_even_for_the_mesh_socket(self):
        received, _ = self.exchange(self.device, DEVICE6 + '%wnanndi0', 'wnanndi0', MARK,
                                    self.peer, DEVICE6 + '%peer0', '-', '0')
        self.assertEqual(received, [])

    def test_tcp_to_a_device_service_is_dropped(self):
        listener = subprocess.Popen(self.command(self.device, sys.executable, '-I', '-c', LISTENER,
                                                 '0.0.0.0', '50052', MARK),
                                    stdout=subprocess.PIPE, text=True)
        self.addCleanup(listener.stdout.close)
        self.addCleanup(listener.wait)
        self.addCleanup(listener.kill)
        self.assertEqual(listener.stdout.readline().strip(), 'ready')
        result = self.ns(self.peer, sys.executable, '-I', '-c', CONNECT, DEVICE, '50052').strip()
        self.assertEqual(result, 'TimeoutError')
        # The output chain drops a SYN-ACK too; only this proves the SYN never got in.
        self.assertEqual(self.ns(self.device, 'ss', '-Htn', 'state', 'syn-recv'), '')

    def test_mesh_socket_traffic_stays_inside_the_mesh_range(self):
        for process, iface, address in ((self.device, 'wnanndi0', OUTSIDE_DEVICE),
                                         (self.peer, 'peer0', OUTSIDE_PEER)):
            self.ns(process, 'ip', 'addr', 'add', address + '/24', 'dev', iface)
        cases = {
            'in from outside': (self.device, DEVICE, 'wnanndi0', MARK, self.peer, DEVICE, '-', '0', OUTSIDE_PEER),
            'in to outside': (self.device, OUTSIDE_DEVICE, 'wnanndi0', MARK, self.peer, OUTSIDE_DEVICE, '-', '0', PEER),
            'out from outside': (self.peer, PEER, '-', '0', self.device, PEER, 'wnanndi0', MARK, OUTSIDE_DEVICE),
            'out to outside': (self.peer, OUTSIDE_PEER, '-', '0', self.device, OUTSIDE_PEER, 'wnanndi0', MARK, DEVICE),
        }
        for name, args in cases.items():
            with self.subTest(name):
                received, _ = self.exchange(*args)
                self.assertEqual(received, [])

    def test_mesh_socket_sends_marked_udp(self):
        received, errors = self.exchange(self.peer, PEER, '-', '0', self.device, PEER, 'wnanndi0', MARK)
        self.assertEqual((received, errors), ([100, 6000], []))

    def test_unmarked_traffic_cannot_leave(self):
        received, errors = self.exchange(self.peer, PEER, '-', '0', self.device, PEER, 'wnanndi0', '0')
        self.assertEqual((received, errors), ([], ['EPERM', 'EPERM']))

    def test_ipv6_cannot_leave_even_from_the_mesh_socket(self):
        received, errors = self.exchange(self.peer, PEER6 + '%peer0', '-', '0',
                                         self.device, PEER6 + '%wnanndi0', 'wnanndi0', MARK)
        self.assertEqual((received, errors), ([], ['EPERM', 'EPERM']))


if __name__ == '__main__':
    unittest.main()
