#!/usr/bin/env python3
"""
Build domain-list-community data/category-ip-check by merging:
  - v2fly category-ip-geo-detect (include:)
  - local sources/ip-check-extras.txt
  - skullvek/Mihomo-RouteKit rules/ip-check.list
  - DigneZzZ/routing release/ip-check.list (IP-probe hosts only)
  - chubin/awesome-console-services structured.yaml (ip category)
  - mthcht/awesome-lists GeoIP ip_location_sites_list.csv
  - Elastic detection-rules public-IP lookup domains
  - asweigart/whatismyip README hosts (via static fallback + optional fetch)

Output is domain-list-community syntax (include / full: / bare domain).
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

UA = "geosite-geoip-compact/ip-check-builder (+https://github.com/raaad1on/geosite-geoip-compact)"

# DigneZzZ ip-check mixes VPN/push probes — drop those from our checker list.
DIGNEZZZ_EXCLUDE = {
    "calls.okcdn.ru",
    "gosuslugi.ru",
    "gstatic.com",
    "mtalk.google.com",
    "pushtrs.push.hicloud.com",
    "pushtrs1.push.hicloud.com",
    "token-drcn.push.dbankcloud.com",
}

# From Elastic detection-rules windows discovery_host_public_ip_address_lookup.toml
ELASTIC_HOSTS = [
    "ip-api.com",
    "checkip.dyndns.org",
    "api.ipify.org",
    "api.ipify.com",
    "whatismyip.akamai.com",
    "bot.whatismyipaddress.com",
    "ifcfg.me",
    "ident.me",
    "ipof.in",
    "ip.tyk.nu",
    "icanhazip.com",
    "curlmyip.com",
    "wgetip.com",
    "eth0.me",
    "ipecho.net",
    "ip.appspot.com",
    "api.myip.com",
    "geoiptool.com",
    "api.2ip.ua",
    "api.ip.sb",
    "ipinfo.io",
    "checkip.amazonaws.com",
    "wtfismyip.com",
    "freegeoip.net",
    "freegeoip.app",
    "geoplugin.net",
    "myip.dnsomatic.com",
    "www.geoplugin.net",
    "api64.ipify.org",
    "ip4.seeip.org",
    "api.db-ip.com",
    "geolocation-db.com",
    "httpbin.org",
    "myip.opendns.com",
]

ASWEIGART_HOSTS = [
    "api.ipify.org",
    "checkip.amazonaws.com",
    "icanhazip.com",
    "ipinfo.io",
    "ipecho.net",
    "ifconfig.me",
    "v4.ident.me",
    "v6.ident.me",
    "v4.tnedi.me",
    "v6.tnedi.me",
    "tnedi.me",
    "curlmyip.net",
    "wtfismyip.com",
]

HOST_RE = re.compile(
    r"^(?=.{1,253}$)(?!-)[a-z0-9-]+(?:\.[a-z0-9-]+)+$"
)


def fetch_urllib(url: str, timeout: float = 60.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_curl(url: str, timeout: float = 60.0) -> str:
    proc = subprocess.run(
        [
            "curl",
            "-fsSL",
            "--max-time",
            str(int(timeout)),
            "-A",
            UA,
            url,
        ],
        check=True,
        capture_output=True,
    )
    return proc.stdout.decode("utf-8", errors="replace")


def try_fetch(url: str) -> str | None:
    try:
        return fetch_urllib(url)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"WARN: urllib failed {url}: {exc}; trying curl", file=sys.stderr)
    try:
        return fetch_curl(url)
    except (subprocess.CalledProcessError, FileNotFoundError, OSError) as exc:
        print(f"WARN: fetch failed {url}: {exc}", file=sys.stderr)
        return None


def normalize_host(raw: str) -> str | None:
    h = raw.strip().lower().rstrip(".")
    if not h or h.startswith("#"):
        return None
    # DigneZzZ / clash DOMAIN-SUFFIX marker
    if h.startswith("+."):
        h = h[2:]
    if h.startswith("*."):
        h = h[2:]
    if "*" in h or "/" in h or " " in h or h.startswith("."):
        return None
    if not HOST_RE.match(h):
        return None
    return h


def parse_dlc_lines(text: str) -> tuple[set[str], set[str], list[str]]:
    """Return (domain_suffixes, full_hosts, includes)."""
    domains: set[str] = set()
    fulls: set[str] = set()
    includes: list[str] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("include:"):
            includes.append(line.split(":", 1)[1].split()[0].strip())
            continue
        if line.startswith("keyword:") or line.startswith("regexp:"):
            continue
        if line.startswith("full:"):
            host = normalize_host(line[5:].split()[0])
            if host:
                fulls.add(host)
            continue
        if line.startswith("domain:"):
            host = normalize_host(line[7:].split()[0])
        else:
            host = normalize_host(line.split()[0])
        if host:
            domains.add(host)
    return domains, fulls, includes


def covered(host: str, domains: set[str], fulls: set[str]) -> bool:
    if host in fulls or host in domains:
        return True
    parts = host.split(".")
    for i in range(1, len(parts)):
        if ".".join(parts[i:]) in domains:
            return True
    return False


def load_extras_file(path: Path) -> tuple[set[str], set[str]]:
    domains: set[str] = set()
    fulls: set[str] = set()
    if not path.is_file():
        raise SystemExit(f"missing extras: {path}")
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("full:"):
            host = normalize_host(line[5:])
            if host:
                fulls.add(host)
            continue
        if line.startswith("domain:"):
            host = normalize_host(line[7:])
        else:
            host = normalize_host(line)
        if host:
            domains.add(host)
    return domains, fulls


def parse_plain_hosts(text: str, *, as_full: bool = True) -> tuple[set[str], set[str]]:
    domains: set[str] = set()
    fulls: set[str] = set()
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        # clash payload style
        if line.startswith("- "):
            line = line[2:].strip()
        for prefix in (
            "DOMAIN-SUFFIX,",
            "DOMAIN,",
            "domain-suffix,",
            "domain,",
            "+.",
        ):
            if line.upper().startswith(prefix.upper()) or line.startswith(prefix):
                # handle DOMAIN-SUFFIX,host
                if "," in line:
                    line = line.split(",", 1)[1].strip()
                elif line.startswith("+."):
                    line = line[2:]
                break
        host = normalize_host(line)
        if not host:
            continue
        if as_full:
            fulls.add(host)
        else:
            domains.add(host)
    return domains, fulls


def parse_dignezzz(text: str) -> tuple[set[str], set[str]]:
    domains: set[str] = set()
    fulls: set[str] = set()
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        as_suffix = line.startswith("+.")
        host = normalize_host(line)
        if not host or host in DIGNEZZZ_EXCLUDE:
            continue
        # also exclude if any exclude is a parent
        if any(host == e or host.endswith("." + e) for e in DIGNEZZZ_EXCLUDE):
            continue
        if as_suffix:
            domains.add(host)
        else:
            fulls.add(host)
    return domains, fulls


def parse_awesome_console_yaml(text: str) -> set[str]:
    """Minimal YAML scrape for by_category → ip keys (no PyYAML dependency)."""
    hosts: set[str] = set()
    in_ip = False
    for raw in text.splitlines():
        if re.match(r"^\s*-?\s*ip\s*:\s*$", raw):
            in_ip = True
            continue
        if in_ip:
            if re.match(r"^\s*-\s+\w", raw) and not re.match(r"^\s+-", raw):
                # next top-level category under by_category
                if re.match(r"^\s*-\s+\w[\w-]*\s*:", raw):
                    break
            m = re.match(r"^(\s+)([A-Za-z0-9._-]+)\s*:\s*$", raw)
            if m and len(m.group(1)) >= 2:
                host = normalize_host(m.group(2))
                if host:
                    hosts.add(host)
                continue
            # end of ip block when indentation returns to category list
            if re.match(r"^\s*-\s+\w", raw):
                break
    return hosts


# Threat-intel CSV mixes legit checkers with malware C2 / VPN vendors.
MTHCHT_POPULARITY_OK = {"high", "medium", "info"}
MTHCHT_EXCLUDE = {
    "nordvpn.com",
    "surfshark.com",
    "expressvpn.com",
    "protonvpn.com",
    "mullvad.net",
}
MTHCHT_IPISH = re.compile(
    r"(^|\.)(ip|myip|whatismy|ifconfig|icanhaz|checkip|ipecho|ident|whoer|"
    r"wtfis|geoip|geolocation|iplocation|ipify|ipinfo|ip-api|seeip|hostip)",
    re.I,
)


def parse_mthcht_csv(text: str) -> set[str]:
    hosts: set[str] = set()
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return hosts
    field = next(
        (c for c in ("dest_nt_domain", "domain", "host") if c in reader.fieldnames),
        None,
    )
    if not field:
        return hosts
    pop_field = next(
        (
            c
            for c in reader.fieldnames
            if "popularity" in c.lower() or c.lower().endswith("legit_usage_popularity")
        ),
        None,
    )
    for row in reader:
        raw = (row.get(field) or "").strip()
        if not raw or "*" in raw:
            continue
        host = normalize_host(raw)
        if not host or host in MTHCHT_EXCLUDE:
            continue
        if any(host == e or host.endswith("." + e) for e in MTHCHT_EXCLUDE):
            continue
        if pop_field:
            pop = (row.get(pop_field) or "").strip().lower()
            if pop and pop not in MTHCHT_POPULARITY_OK:
                # keep low-popularity only when the name itself looks like an IP checker
                if not MTHCHT_IPISH.search(host):
                    continue
        elif not MTHCHT_IPISH.search(host):
            continue
        hosts.add(host)
    return hosts


def expand_includes(
    dlc_data: Path, includes: list[str], domains: set[str], fulls: set[str], seen: set[str]
) -> None:
    for name in includes:
        if name in seen:
            continue
        seen.add(name)
        path = dlc_data / name
        if not path.is_file():
            print(f"WARN: include missing: {path}", file=sys.stderr)
            continue
        d, f, nested = parse_dlc_lines(path.read_text(encoding="utf-8", errors="replace"))
        domains |= d
        fulls |= f
        expand_includes(dlc_data, nested, domains, fulls, seen)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--dlc-data",
        type=Path,
        default=Path("domain-list-community/data"),
        help="path to domain-list-community/data",
    )
    ap.add_argument(
        "--extras",
        type=Path,
        default=Path("sources/ip-check-extras.txt"),
        help="local extras file",
    )
    ap.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("domain-list-community/data/category-ip-check"),
        help="output category file",
    )
    ap.add_argument(
        "--hosts-out",
        type=Path,
        default=Path("work/ip-check-merged-hosts.txt"),
        help="flat sorted host dump for audit",
    )
    ap.add_argument(
        "--offline",
        action="store_true",
        help="do not fetch remotes; only include + local extras",
    )
    args = ap.parse_args()

    base_path = args.dlc_data / "category-ip-geo-detect"
    if not base_path.is_file():
        raise SystemExit(f"missing base list: {base_path}")

    base_domains, base_fulls, base_includes = parse_dlc_lines(
        base_path.read_text(encoding="utf-8", errors="replace")
    )
    expand_includes(args.dlc_data, base_includes, base_domains, base_fulls, set())

    extra_domains: set[str] = set()
    extra_fulls: set[str] = set()

    def add_domain(host: str) -> None:
        if not covered(host, base_domains, base_fulls) and host not in extra_domains:
            # if already queued as full, upgrade to domain (wider)
            extra_fulls.discard(host)
            extra_domains.add(host)

    def add_full(host: str) -> None:
        if covered(host, base_domains | extra_domains, base_fulls | extra_fulls):
            return
        extra_fulls.add(host)

    # local extras
    d, f = load_extras_file(args.extras)
    for h in d:
        add_domain(h)
    for h in f:
        add_full(h)

    # static small sources (always)
    for h in ELASTIC_HOSTS + ASWEIGART_HOSTS:
        hh = normalize_host(h)
        if hh:
            add_full(hh)

    if not args.offline:
        remotes = [
            (
                "skullvek",
                "https://raw.githubusercontent.com/skullvek/Mihomo-RouteKit/main/rules/ip-check.list",
                "skullvek",
            ),
            (
                "dignezzz",
                "https://raw.githubusercontent.com/DigneZzZ/routing/main/release/ip-check.list",
                "dignezzz",
            ),
            (
                "awesome-console",
                "https://raw.githubusercontent.com/chubin/awesome-console-services/master/structured.yaml",
                "awesome",
            ),
            (
                "mthcht",
                "https://raw.githubusercontent.com/mthcht/awesome-lists/main/Lists/GeoIP/ip_location_sites_list.csv",
                "mthcht",
            ),
        ]
        for name, url, kind in remotes:
            body = try_fetch(url)
            if body is None:
                continue
            if kind == "skullvek":
                _, fulls = parse_plain_hosts(body, as_full=True)
                for h in fulls:
                    add_full(h)
                print(f"source {name}: +{len(fulls)} hosts (exact)")
            elif kind == "dignezzz":
                doms, fulls = parse_dignezzz(body)
                for h in doms:
                    add_domain(h)
                for h in fulls:
                    add_full(h)
                print(f"source {name}: +{len(doms)} domain / +{len(fulls)} full")
            elif kind == "awesome":
                hosts = parse_awesome_console_yaml(body)
                for h in hosts:
                    add_full(h)
                print(f"source {name}: +{len(hosts)} hosts")
            elif kind == "mthcht":
                hosts = parse_mthcht_csv(body)
                for h in hosts:
                    add_full(h)
                print(f"source {name}: +{len(hosts)} hosts")

    lines = [
        "# category-ip-check — merged IP / geo detection services",
        "# Built by scripts/build_category_ip_check.py (geosite-geoip-compact).",
        "# Base: v2fly category-ip-geo-detect (+ its includes).",
        "# Extras: local sources/ip-check-extras.txt + remote lists (see script).",
        "",
        "include:category-ip-geo-detect",
        "",
    ]
    if extra_domains:
        lines.append("# --- extra domain: (suffix) ---")
        for h in sorted(extra_domains):
            lines.append(h)
        lines.append("")
    if extra_fulls:
        lines.append("# --- extra full: (exact host) ---")
        for h in sorted(extra_fulls):
            lines.append(f"full:{h}")
        lines.append("")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # flat audit dump: everything we know about (base + extras)
    all_hosts = sorted(base_domains | base_fulls | extra_domains | extra_fulls)
    args.hosts_out.parent.mkdir(parents=True, exist_ok=True)
    args.hosts_out.write_text("\n".join(all_hosts) + "\n", encoding="utf-8")

    print(
        f"wrote {args.output}: include base + "
        f"{len(extra_domains)} domain + {len(extra_fulls)} full extras"
    )
    print(f"audit hosts: {len(all_hosts)} → {args.hosts_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
