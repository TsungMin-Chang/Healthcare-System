"""Entry point: `python -m app.workers {outbox|email|scheduler|slot-scheduler|traffic|gps}`."""

import argparse
import logging


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="python -m app.workers")
    parser.add_argument("worker", choices=["outbox", "email", "scheduler", "slot-scheduler", "traffic", "gps"], help="which background process to run")
    args = parser.parse_args()
    if args.worker == "outbox":
        from app.workers.outbox_sync import main as run

        run()
    elif args.worker == "gps":
        from app.workers.gps_simulator import main as run

        run()
    elif args.worker == "email":
        from app.workers.email_sender import main as run

        run()
    else:
        from app.workers.scheduler import main as run

        run(slots_only=args.worker == "slot-scheduler", traffic_only=args.worker == "traffic")


if __name__ == "__main__":
    main()
