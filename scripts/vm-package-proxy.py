#!/usr/bin/env python3
"""Serve the official package and image endpoints to named Multipass guests."""
import argparse
import ipaddress
import select
import shutil
import socket
import ssl
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from urllib.request import urlopen

UBUNTU = {"archive.ubuntu.com", "security.ubuntu.com", "ports.ubuntu.com"}
HOSTS = UBUNTU | {
    "pkgs.k8s.io", "prod-cdn.packages.k8s.io", "registry.k8s.io", "cdn.registry.k8s.io",
    "github.com", "ghcr.io", "pkg-containers.githubusercontent.com",
    "release-assets.githubusercontent.com", "objects.githubusercontent.com",
    "storage.googleapis.com",
}
SUFFIXES = (".pkg.dev", ".packages.k8s.io")


class PackageProxy(ThreadingHTTPServer):
    def __init__(self, bind, port, guests, ca_file):
        self.guests = guests
        self.tls_context = ssl.create_default_context(cafile=ca_file)
        super().__init__((bind, port), ProxyHandler)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(30)
        return connection, address


class ProxyHandler(BaseHTTPRequestHandler):
    def do_CONNECT(self):
        host, _, port = self.path.rpartition(":")
        if (self.client_address[0] not in self.server.guests or port != "443"
                or not (host in HOSTS or host.endswith(SUFFIXES))):
            self.send_error(403)
            return
        try:
            upstream = socket.create_connection((host, 443), timeout=20)
        except OSError:
            self.send_error(502)
            return
        with upstream:
            self.send_response(200, "Connection established")
            self.end_headers()
            peers = {self.connection: upstream, upstream: self.connection}
            try:
                while readable := select.select(list(peers), [], [], 60)[0]:
                    for peer in readable:
                        data = peer.recv(65536)
                        if not data:
                            return
                        peers[peer].sendall(data)
            except OSError:
                return

    def do_GET(self):
        url = urlsplit(self.path)
        if (self.client_address[0] not in self.server.guests or url.scheme != "http"
                or url.netloc not in UBUNTU or not url.path.startswith(("/ubuntu/", "/ubuntu-ports/"))):
            self.send_error(403)
            return
        try:
            response = urlopen(url._replace(scheme="https").geturl(), timeout=30,
                               context=self.server.tls_context)
        except OSError as error:
            self.send_error(getattr(error, "code", 502))
            return
        with response:
            self.send_response(response.status)
            for header in ("Content-Length", "Content-Type", "Last-Modified"):
                if header in response.headers:
                    self.send_header(header, response.headers[header])
            self.end_headers()
            try:
                shutil.copyfileobj(response, self.wfile)
            except OSError:
                return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--guest", type=ipaddress.IPv4Address, required=True, action="append")
    parser.add_argument("--port", type=int, default=18767)
    parser.add_argument("--ca-file")
    args = parser.parse_args()
    if args.bind.is_unspecified or not args.bind.is_private:
        parser.error("--bind must be the private Multipass bridge address")
    with PackageProxy(str(args.bind), args.port, {str(guest) for guest in args.guest}, args.ca_file) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
