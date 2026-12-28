"""Checks whether a web link opens. It cannot tell who made the page.

The app opens addresses that people type in, so it refuses anything on a private
or local network, and connects only to the exact address it checked.
"""

import ipaddress
import socket

import httpx

MAX_REDIRECTS = 5


class LinkError(Exception):
    """Why a link could not be opened, in words the user can act on."""


def _public_address(host: str, port: int) -> str:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise LinkError("That website was not found.") from error
    addresses = [entry[4][0] for entry in found]
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global or ip.is_multicast:
            raise LinkError("Only public websites can be checked.")
    return addresses[0]


def _open(url: httpx.URL) -> tuple[int, str]:
    """Return the status code and any redirect target, without downloading the page."""
    if url.scheme not in ("http", "https") or not url.host:
        raise LinkError("Links must start with https:// or http://.")
    if url.userinfo or url.port not in (None, 80, 443):
        raise LinkError("Use a normal web link, without a password or port number.")
    port = url.port or (443 if url.scheme == "https" else 80)
    address = _public_address(url.host, port)
    try:
        with (
            httpx.Client(timeout=10, trust_env=False) as client,
            client.stream(
                "GET",
                url.copy_with(host=address),
                headers={
                    "Host": url.netloc.decode("ascii"),
                    "User-Agent": "Mozilla/5.0 (compatible; LinkCheck/1.0)",
                },
                # Check the security certificate against the real site name.
                extensions={"sni_hostname": url.raw_host.decode("ascii")},
            ) as response,
        ):
            return response.status_code, response.headers.get("location", "")
    except httpx.HTTPError as error:
        raise LinkError("The website did not respond.") from error


def check_link(link: str) -> None:
    """Return quietly if the link opens. Raise LinkError if it does not."""
    try:
        url = httpx.URL(link)
        for _ in range(MAX_REDIRECTS + 1):
            status, location = _open(url)
            if 200 <= status < 300:
                return
            if status not in (301, 302, 303, 307, 308) or not location:
                raise LinkError(f"The website did not show the page. (code {status})")
            url = url.join(location)
    except httpx.InvalidURL as error:
        raise LinkError("That is not a complete web link.") from error
    raise LinkError("The link redirects too many times.")
