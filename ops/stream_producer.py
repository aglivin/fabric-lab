import argparse
import json
import os
import random
import sys
import time
import uuid
from datetime import UTC, datetime

CONNECTION_STRING_ENV = "FABRIC_ES_CONNECTION_STRING"
SALES_UNITS = (
    ("AT01", "AT10", "AT101"),
    ("AT01", "AT10", "AT102"),
    ("DE01", "DE10", "DE101"),
    ("DE02", "DE20", "DE201"),
    ("CH01", "CH10", "CH101"),
    ("PL01", "PL10", "PL101"),
    ("US01", "US10", "US101"),
)
ORDER_FIELDS = (
    "event_type",
    "order_id",
    "event_time",
    "company_code",
    "sales_org",
    "sales_office",
    "customer_id",
    "material_id",
    "quantity_kg",
    "net_sales_eur",
)


class MissingConnectionString(RuntimeError):
    pass


def connection_string_from_env(environ=os.environ):
    value = environ.get(CONNECTION_STRING_ENV, "").strip()
    if not value:
        raise MissingConnectionString(
            f"Set {CONNECTION_STRING_ENV} to the Eventstream custom endpoint connection string"
        )
    return value


def build_order(rng, now, spike=False):
    company_code, sales_org, sales_office = rng.choice(SALES_UNITS)
    quantity_kg = round(rng.uniform(50, 2000) * (10 if spike else 1), 1)
    price_eur_per_kg = rng.uniform(4.5, 12.0)
    return {
        "event_type": "order",
        "order_id": f"RT{uuid.UUID(int=rng.getrandbits(128)).hex[:12].upper()}",
        "event_time": now.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "company_code": company_code,
        "sales_org": sales_org,
        "sales_office": sales_office,
        "customer_id": f"C{rng.randint(1, 500):05d}",
        "material_id": f"M{rng.randint(1, 150):05d}",
        "quantity_kg": quantity_kg,
        "net_sales_eur": round(quantity_kg * price_eur_per_kg, 2),
    }


def generate_orders(count, seed=None, spike_every=0, clock=lambda: datetime.now(UTC)):
    rng = random.Random(seed)
    for index in range(1, count + 1):
        yield build_order(rng, clock(), spike=bool(spike_every) and index % spike_every == 0)


def positive_float(value):
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return number


def positive_int(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return number


def build_parser():
    parser = argparse.ArgumentParser(
        description=f"Send synthetic order events to the es_orders_rt custom endpoint. "
        f"The connection string is read only from the {CONNECTION_STRING_ENV} environment variable."
    )
    parser.add_argument("--rate", type=positive_float, default=5.0, help="events per second")
    parser.add_argument("--count", type=positive_int, default=100, help="number of events to send")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--spike-every", type=int, default=0, help="every Nth event is 10x larger, 0 = never")
    parser.add_argument("--dry-run", action="store_true", help="print events as JSON lines, send nothing")
    return parser


def parse_args(argv=None):
    return build_parser().parse_args(argv)


def send_events(connection_string, events, rate, sleep=time.sleep):
    from azure.eventhub import EventData, EventHubProducerClient

    interval = 1.0 / rate
    sent = 0
    with EventHubProducerClient.from_connection_string(connection_string) as producer:
        for event in events:
            batch = producer.create_batch()
            batch.add(EventData(json.dumps(event)))
            producer.send_batch(batch)
            sent += 1
            sleep(interval)
    return sent


def main(argv=None, environ=os.environ):
    args = parse_args(argv)
    events = generate_orders(args.count, args.seed, args.spike_every)
    if args.dry_run:
        for event in events:
            print(json.dumps(event))
        return 0
    try:
        connection_string = connection_string_from_env(environ)
    except MissingConnectionString as error:
        print(error, file=sys.stderr)
        return 2
    sent = send_events(connection_string, events, args.rate)
    print(f"sent {sent} events at {args.rate}/s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
