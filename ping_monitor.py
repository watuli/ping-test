#!/usr/bin/env python3

import argparse
import concurrent.futures
import datetime
import re
import subprocess
import time
import ipaddress
from collections import defaultdict


# ============================================================
# DEFAULT CONFIGURATION
# ============================================================

DEFAULT_TARGETS = [
    "8.8.8.8",
    "193.229.0.40"
]

DEFAULT_INTERVAL = 1.0
DEFAULT_TIMEOUT = 1.0

# InfluxDB 1.x configuration
INFLUX_HOST = "localhost"
INFLUX_PORT = 8086
INFLUX_DATABASE = "pingdatabase"
INFLUX_USERNAME = ""
INFLUX_PASSWORD = ""

# ============================================================
# DEFAULT GATEWAY
# ============================================================

def get_default_gateway():
    try:
        result = subprocess.run(
            ["ip", "-4", "route", "show", "default"],
            capture_output=True,
            text=True,
            timeout=5
        )

        if result.returncode != 0:
            return None

        for line in result.stdout.splitlines():
            match = re.search(
                r"\bdefault\s+via\s+(\d+\.\d+\.\d+\.\d+)",
                line
            )

            if match:
                return match.group(1)

    except Exception as error:
        print(f"Gateway detection error: {error}")

    return None


# ============================================================
# PING
# ============================================================

def ping_host(host, timeout):

    command = [
        "ping",
        "-n",
        "-c", "1",
        "-W", str(max(1, int(timeout + 0.999))),
        host
    ]

    start = time.monotonic()

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout + 2
        )

        elapsed = (time.monotonic() - start) * 1000

        match = re.search(
            r"time[=<]([\d.]+)\s*ms",
            result.stdout
        )

        if result.returncode == 0 and match:

            rtt = float(match.group(1))

            return {
                "host": host,
                "success": True,
                "rtt": rtt,
                "elapsed": elapsed
            }

        return {
            "host": host,
            "success": False,
            "rtt": None,
            "elapsed": elapsed
        }

    except subprocess.TimeoutExpired:

        return {
            "host": host,
            "success": False,
            "rtt": None,
            "elapsed": timeout * 1000
        }

    except Exception as error:

        print(f"Ping error {host}: {error}")

        return {
            "host": host,
            "success": False,
            "rtt": None,
            "elapsed": 0
        }


# ============================================================
# STATISTICS
# ============================================================

statistics = defaultdict(
    lambda: {
        "sent": 0,
        "received": 0,
        "lost": 0,
        "min_rtt": None,
        "max_rtt": None,
        "total_rtt": 0.0
    }
)


def update_statistics(result):

    host = result["host"]
    stats = statistics[host]

    stats["sent"] += 1

    if result["success"]:

        stats["received"] += 1

        rtt = result["rtt"]

        stats["total_rtt"] += rtt

        if stats["min_rtt"] is None:
            stats["min_rtt"] = rtt
        else:
            stats["min_rtt"] = min(
                stats["min_rtt"], rtt
            )

        if stats["max_rtt"] is None:
            stats["max_rtt"] = rtt
        else:
            stats["max_rtt"] = max(
                stats["max_rtt"], rtt
            )

    else:
        stats["lost"] += 1


def get_packet_loss(host):

    stats = statistics[host]

    if stats["sent"] == 0:
        return 0.0

    return (
        stats["lost"] /
        stats["sent"]
    ) * 100


def print_statistics():

    print("\n")
    print("=" * 75)
    print("PING MONITOR STATISTICS")
    print("=" * 75)

    for host, stats in statistics.items():

        sent = stats["sent"]
        received = stats["received"]
        lost = stats["lost"]

        loss = get_packet_loss(host)

        if received > 0:

            avg = (
                stats["total_rtt"] /
                received
            )

            min_rtt = stats["min_rtt"]
            max_rtt = stats["max_rtt"]

        else:

            avg = 0
            min_rtt = 0
            max_rtt = 0

        print(f"\nHost: {host}")

        print(f"  Sent:       {sent}")
        print(f"  Received:   {received}")
        print(f"  Lost:       {lost}")
        print(f"  Loss:       {loss:.2f} %")

        print(f"  Min RTT:    {min_rtt:.2f} ms")
        print(f"  Avg RTT:    {avg:.2f} ms")
        print(f"  Max RTT:    {max_rtt:.2f} ms")

    print("=" * 75)


# ============================================================
# INFLUXDB
# ============================================================

def initialize_influx():

    try:
        from influxdb import InfluxDBClient

        client = InfluxDBClient(
            host=INFLUX_HOST,
            port=INFLUX_PORT,
            username=INFLUX_USERNAME,
            password=INFLUX_PASSWORD,
            database=INFLUX_DATABASE,
            timeout=5
        )

        client.create_database(
            INFLUX_DATABASE
        )

        client.switch_database(
            INFLUX_DATABASE
        )

        print(
            f"InfluxDB connected: "
            f"{INFLUX_HOST}:{INFLUX_PORT}"
        )

        print(
            f"Database: {INFLUX_DATABASE}"
        )

        return client

    except Exception as error:

        print(
            f"InfluxDB connection failed: {error}"
        )

        return None


def write_influx(client, result):

    if client is None:
        return

    host = result["host"]

    stats = statistics[host]

    loss = get_packet_loss(host)

    fields = {
        "success": int(result["success"]),
        "packet_loss": float(loss),
        "sent": stats["sent"],
        "received": stats["received"],
        "lost": stats["lost"]
    }

    if result["rtt"] is not None:
        fields["rtt_ms"] = float(
            result["rtt"]
        )

    json_body = [
        {
            "measurement": "ping",
            "tags": {
                "host": host
            },
            "time": datetime.datetime.now(
                datetime.timezone.utc
            ).isoformat(),
            "fields": fields
        }
    ]

    try:
        client.write_points(json_body)

    except Exception as error:

        print(
            f"InfluxDB write error: {error}"
        )


# ============================================================
# MAIN
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description="Multi-host ping monitor"
    )

    parser.add_argument(
        "--interval",
        type=float,
        default=DEFAULT_INTERVAL,
        help="Ping interval in seconds"
    )

    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="Ping timeout in seconds"
    )

    parser.add_argument(
        "--targets",
        nargs="+",
        default=DEFAULT_TARGETS,
        help="Additional ping targets"
    )

    parser.add_argument(
        "--influx",
        action="store_true",
        help="Enable InfluxDB logging"
    )

    args = parser.parse_args()

    if args.interval <= 0:
        parser.error("--interval must be greater than zero")

    if args.timeout <= 0:
        parser.error("--timeout must be greater than zero")

    for target in args.targets:
        try:
            ipaddress.ip_address(target)
        except ValueError:
            parser.error(
                f"Invalid IP address: {target}"
            )

    gateway = get_default_gateway()

    if gateway is None:
        print("ERROR: Default gateway not found")
        return

    targets = [gateway] + args.targets

    # Remove duplicate targets while preserving order
    targets = list(dict.fromkeys(targets))

    influx_client = None

    if args.influx:
        influx_client = initialize_influx()

    print("\n")
    print("=" * 75)
    print("MULTI HOST PING MONITOR")
    print("=" * 75)

    print(f"Default gateway : {gateway}")
    print(f"Targets         : {targets}")
    print(f"Interval        : {args.interval} s")
    print(f"Timeout         : {args.timeout} s")
    print(f"InfluxDB        : {args.influx}")

    print("=" * 75)
    print("Press CTRL+C to stop")
    print("=" * 75)

    executor = concurrent.futures.ThreadPoolExecutor(
        max_workers=len(targets)
    )

    next_run = time.monotonic()

    try:

        while True:

            futures = {
                executor.submit(
                    ping_host,
                    host,
                    args.timeout
                ): host
                for host in targets
            }

            results = []

            for future in concurrent.futures.as_completed(
                futures
            ):

                result = future.result()

                results.append(result)

            timestamp = datetime.datetime.now().strftime(
                "%Y-%m-%d %H:%M:%S"
            )

            for result in sorted(
                results,
                key=lambda x: targets.index(x["host"])
            ):

                update_statistics(result)

                host = result["host"]

                loss = get_packet_loss(host)

                if result["success"]:

                    status = "OK"

                    rtt_text = (
                        f"{result['rtt']:.2f} ms"
                    )

                else:

                    status = "TIMEOUT"
                    rtt_text = "-"

                print(
                    f"{timestamp} | "
                    f"{host:<15} | "
                    f"{status:<7} | "
                    f"RTT: {rtt_text:<10} | "
                    f"Loss: {loss:6.2f}%"
                )

                if influx_client is not None:

                    write_influx(
                        influx_client,
                        result
                    )

            print("-" * 75, flush=True)

            next_run += args.interval

            sleep_time = (
                next_run - time.monotonic()
            )

            if sleep_time > 0:
                time.sleep(sleep_time)
            else:
                next_run = time.monotonic()

    except KeyboardInterrupt:

        print("\nStopping ping monitor...")

        print_statistics()

    finally:

        executor.shutdown(wait=True)

        if influx_client is not None:
            influx_client.close()


if __name__ == "__main__":
    main()
