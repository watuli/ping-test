#!/usr/bin/env python3

import argparse
import concurrent.futures
import datetime
import ipaddress
import math
import re
import subprocess
import time

from collections import defaultdict, deque


# ============================================================
# DEFAULT CONFIGURATION
# ============================================================

DEFAULT_TARGETS = [
    "8.8.8.8",
    "193.229.0.40"
]

DEFAULT_INTERVAL = 1.0
DEFAULT_TIMEOUT = 1.0
DEFAULT_WINDOW = 60.0

# InfluxDB 1.x configuration
INFLUX_HOST = "localhost"
INFLUX_PORT = 8086
INFLUX_DATABASE = "pingdatabase"
INFLUX_USERNAME = ""
INFLUX_PASSWORD = ""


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

# Each entry contains:
# (monotonic_timestamp, success)

rolling_history = defaultdict(deque)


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
        "-W", str(max(1, math.ceil(timeout))),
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

        elapsed = (time.monotonic() - start) * 1000.0

        # Supported examples:
        # time=12.5 ms
        # time=0.123 ms
        # time<1 ms

        match = re.search(
            r"\btime\s*[=<]\s*(\d+(?:\.\d+)?)\s*ms\b",
            result.stdout,
            re.IGNORECASE
        )

        if result.returncode == 0 and match:

            rtt = float(match.group(1))

            return {
                "host": host,
                "success": True,
                "rtt": rtt,
                "elapsed": elapsed,
                "timestamp": time.monotonic()
            }

        return {
            "host": host,
            "success": False,
            "rtt": None,
            "elapsed": elapsed,
            "timestamp": time.monotonic()
        }

    except subprocess.TimeoutExpired:

        # Measure actual elapsed time, including process overhead.
        elapsed = (time.monotonic() - start) * 1000.0

        return {
            "host": host,
            "success": False,
            "rtt": None,
            "elapsed": elapsed,
            "timestamp": time.monotonic()
        }

    except Exception as error:

        elapsed = (time.monotonic() - start) * 1000.0

        print(f"Ping error {host}: {error}")

        return {
            "host": host,
            "success": False,
            "rtt": None,
            "elapsed": elapsed,
            "timestamp": time.monotonic()
        }


# ============================================================
# ROLLING PACKET LOSS
# ============================================================

def prune_rolling_history(host, window, now=None):

    if now is None:
        now = time.monotonic()

    history = rolling_history[host]

    cutoff = now - window

    while history and history[0][0] <= cutoff:
        history.popleft()


def get_rolling_statistics(host, window, now=None):

    if now is None:
        now = time.monotonic()


    prune_rolling_history(host, window, now)

    history = rolling_history[host]

    sent = len(history)

    received = sum(
        1 for _, success in history if success
    )

    lost = sent - received

    if sent > 0:
        loss = (lost / sent) * 100.0
    else:
        loss = 0.0

    return {
        "sent": sent,
        "received": received,
        "lost": lost,
        "loss": loss
    }


# ============================================================
# UPDATE STATISTICS
# ============================================================

def update_statistics(result, window):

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
                stats["min_rtt"],
                rtt
            )

        if stats["max_rtt"] is None:
            stats["max_rtt"] = rtt
        else:
            stats["max_rtt"] = max(
                stats["max_rtt"],
                rtt
            )

    else:
        stats["lost"] += 1

    rolling_history[host].append(
        (
            result["timestamp"],
            result["success"]
        )
    )

    prune_rolling_history(
        host,
        window,
        result["timestamp"]
    )


# ============================================================
# CUMULATIVE PACKET LOSS
# ============================================================

def get_packet_loss(host):

    stats = statistics[host]

    if stats["sent"] == 0:
        return 0.0

    return (
        stats["lost"] / stats["sent"]
    ) * 100.0


# ============================================================
# PRINT STATISTICS
# ============================================================

def print_statistics(window):

    print("\n")
    print("=" * 80)
    print("PING MONITOR STATISTICS")
    print("=" * 80)

    for host, stats in statistics.items():

        sent = stats["sent"]
        received = stats["received"]
        lost = stats["lost"]

        loss = get_packet_loss(host)

        rolling = get_rolling_statistics(
            host,
            window
        )

        if received > 0:

            avg = stats["total_rtt"] / received
            min_rtt = stats["min_rtt"]
            max_rtt = stats["max_rtt"]

        else:


            avg = 0.0
            min_rtt = 0.0
            max_rtt = 0.0

        print(f"\nHost: {host}")

        print("\nCumulative statistics:")
        print(f" Sent       : {sent}")
        print(f" Received   : {received}")
        print(f" Lost       : {lost}")
        print(f" Loss       : {loss:.2f} %")

        print(f" Min RTT    : {min_rtt:.2f} ms")
        print(f" Avg RTT    : {avg:.2f} ms")
        print(f" Max RTT    : {max_rtt:.2f} ms")

        print(f"\nRolling {window:g}-second statistics:")
        print(f" Sent       : {rolling['sent']}")
        print(f" Received   : {rolling['received']}")
        print(f" Lost       : {rolling['lost']}")
        print(f" Loss       : {rolling['loss']:.2f} %")

    print("=" * 80)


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

        client.create_database(INFLUX_DATABASE)
        client.switch_database(INFLUX_DATABASE)

        print(
            f"InfluxDB connected: "
            f"{INFLUX_HOST}:{INFLUX_PORT}"
        )

        print(f"Database: {INFLUX_DATABASE}")

        return client

    except Exception as error:

        print(f"InfluxDB connection failed: {error}")

        return None


def write_influx(client, result, rolling):

    if client is None:
        return

    host = result["host"]
    stats = statistics[host]

    cumulative_loss = get_packet_loss(host)

    fields = {
        "success": int(result["success"]),

        # Actual elapsed time for every ping attempt
        "elapsed_ms": float(result["elapsed"]),

        # Cumulative statistics
        "packet_loss": float(cumulative_loss),
        "sent": int(stats["sent"]),
        "received": int(stats["received"]),
        "lost": int(stats["lost"]),

        # Rolling-window statistics
        "rolling_packet_loss": float(rolling["loss"]),
        "rolling_sent": int(rolling["sent"]),
        "rolling_received": int(rolling["received"]),
        "rolling_lost": int(rolling["lost"])
    }

    # Only store real ICMP RTT values.
    if result["rtt"] is not None:
        fields["rtt_ms"] = float(result["rtt"])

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

        print(f"InfluxDB write error: {error}")


# ============================================================
# MAIN
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description=(
            "Multi-host ping monitor with "
            "rolling packet-loss statistics"
        )
    )

    parser.add_argument(
        "--interval",
        type=float,
        default=DEFAULT_INTERVAL,
        help="Ping interval in seconds (default: 1)"
    )

    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="Ping timeout in seconds (default: 1)"
    )

    parser.add_argument(
        "--window",
        type=float,
        default=DEFAULT_WINDOW,
        help="Rolling packet-loss window in seconds (default: 60)"
    )

    parser.add_argument(
        "--targets",
        nargs="+",
        default=DEFAULT_TARGETS,
        help="Additional IPv4 ping targets"
    )

    parser.add_argument(
        "--influx",
        action="store_true",
        help="Enable InfluxDB 1.x logging"
    )

    args = parser.parse_args()

    for name in ("interval", "timeout", "window"):

        value = getattr(args, name)

        if not math.isfinite(value) or value <= 0:

            parser.error(
                f"--{name} must be a finite number greater than zero"
            )

    for target in args.targets:

        try:
            ipaddress.IPv4Address(target)

        except ValueError:
            parser.error(
                f"Invalid IPv4 address: {target}"
            )

    gateway = get_default_gateway()

    if gateway is None:

        print("ERROR: Default gateway not found")
        return

    targets = [gateway] + args.targets
    targets = list(dict.fromkeys(targets))

    influx_client = None

    if args.influx:
        influx_client = initialize_influx()

    print("\n")
    print("=" * 100)
    print("MULTI HOST PING MONITOR")
    print("=" * 100)

    print(f"Default gateway : {gateway}")
    print(f"Targets         : {targets}")
    print(f"Interval        : {args.interval} s")
    print(f"Timeout         : {args.timeout} s")
    print(f"Rolling window  : {args.window} s")
    print(f"InfluxDB        : {args.influx}")

    print("=" * 100)
    print("Press CTRL+C to stop")
    print("=" * 100)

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

            for future in concurrent.futures.as_completed(futures):
                results.append(future.result())

            timestamp = datetime.datetime.now().strftime(
                "%Y-%m-%d %H:%M:%S"
            )

            results_by_host = {
                result["host"]: result
                for result in results
            }

            for host in targets:

                result = results_by_host[host]

                update_statistics(
                    result,
                    args.window
                )

                cumulative_loss = get_packet_loss(host)

                rolling = get_rolling_statistics(
                    host,
                    args.window
                )

                if result["success"]:

                    status = "OK"

                    rtt_text = (
                        f"{result['rtt']:.2f} ms"
                    )

                else:

                    status = "TIMEOUT"

                    # Display actual elapsed time on failure.
                    rtt_text = (
                        f"{result['elapsed']:.2f} ms"
                    )

                print(
                    f"{timestamp} | "
                    f"{host:<15} | "
                    f"{status:<7} | "
                    f"RTT: {rtt_text:<10} | "
                    f"Loss total: {cumulative_loss:6.2f}% | "
                    f"Loss {args.window:g}s: {rolling['loss']:6.2f}% "
                    f"({rolling['lost']}/{rolling['sent']})"
                )

                if influx_client is not None:

                    write_influx(
                        influx_client,
                        result,
                        rolling
                    )

            print("-" * 100, flush=True)

            next_run += args.interval

            sleep_time = next_run - time.monotonic()

            if sleep_time > 0:
                time.sleep(sleep_time)
            else:
                next_run = time.monotonic()

    except KeyboardInterrupt:

        print("\nStopping ping monitor...")
        print_statistics(args.window)

    finally:

        executor.shutdown(wait=True)

        if influx_client is not None:
            influx_client.close()


if __name__ == "__main__":
    main()
