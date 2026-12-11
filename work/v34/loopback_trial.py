"""Run the v34 HTTP trial with non-loopback Python connections denied."""
from ipaddress import ip_address
import sys

from serve_candidate import main


def restrict_network(event, args):
    if event in ('socket.connect', 'socket.bind'):
        address = args[1]
        if not isinstance(address, tuple):
            return
        host = address[0]
    elif event in ('socket.getaddrinfo', 'socket.gethostbyname', 'socket.gethostbyname_ex'):
        host = args[0]
    else:
        return
    if host is None or host == 'localhost':
        return
    try:
        local = ip_address(host).is_loopback
    except ValueError:
        local = False
    if not local:
        raise PermissionError('This trial process only permits socket access on loopback')


if __name__ == '__main__':
    sys.addaudithook(restrict_network)
    try:
        sys.audit('socket.connect', None, ('192.0.2.1', 443))
    except PermissionError:
        print('Python external socket access denied. Starting the loopback trial.', flush=True)
    else:
        raise RuntimeError('The loopback restriction did not activate')
    main()
