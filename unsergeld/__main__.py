"""python3 -m unsergeld ORDNER [--port N]"""

import argparse
import errno
import sys
from pathlib import Path
from typing import NoReturn

from unsergeld.app import Household
from unsergeld.store import Store
from unsergeld.web.server import create_server

_USAGE = "Aufruf: python3 -m unsergeld ORDNER [--port N]"


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse words its messages in English.
        print(_USAGE, file=sys.stderr)
        sys.exit(2)


def _port(text: str) -> int:
    port = int(text)
    if not 0 <= port <= 65535:
        raise ValueError(text)
    return port


def main() -> None:
    parser = _Parser(add_help=False, allow_abbrev=False)
    parser.add_argument("folder")
    parser.add_argument("--port", type=_port, default=8765)
    arguments = parser.parse_args()
    unreadable = f"Ordner kann nicht gelesen werden: {arguments.folder}"
    # Path("") is the current directory, which nobody named.
    if not arguments.folder:
        sys.exit(unreadable)
    folder = Path(arguments.folder)
    household = Household(folder, Store(folder / "unser-geld.json"))
    try:
        household.view()
    except OSError:
        sys.exit(unreadable)
    try:
        server = create_server(household, arguments.port)
    except OSError as error:
        if error.errno == errno.EADDRINUSE:
            sys.exit(f"Port {arguments.port} ist bereits belegt.")
        sys.exit(f"Der Server kann nicht auf Port {arguments.port} starten.")
    with server:
        # Flushed at once: whoever starts this through a pipe waits for the address.
        print(f"http://127.0.0.1:{server.server_address[1]}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
