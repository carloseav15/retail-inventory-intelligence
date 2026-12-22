"""USD scenario estimates, us-east-1, Linux x86 on demand. No account access."""

from argparse import ArgumentParser

MONTH = 730


def estimate(hours, task_hours, public=False):
    fraction = hours / MONTH
    # RDS managed secret, standard alarm, 1 GB each for S3 and ECR.
    costs = {
        "RDS instance": hours * 0.016,
        "RDS gp3": 20 * 0.115 * fraction,
        "Fargate": task_hours * (0.5 * 0.04048 + 0.004445),
        "Public IPv4": (task_hours + (2 * hours if public else 0)) * 0.005,
        "ALB (0.1 average LCU)": hours * (0.0225 + 0.1 * 0.008) if public else 0,
        "Secret, alarm, S3, ECR": (0.40 + 0.10 + 0.023 + 0.10) * fraction,
        "Log ingestion (0.1 GB)": 0.1 * 0.50,
    }
    return costs


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=float, default=4)
    args = parser.parse_args()
    if not 1 <= args.hours <= MONTH:
        parser.error("Choose 1 to 730 hours.")
    for name, values in [
        ("Pilot", estimate(args.hours, 1)),
        ("Monthly batch", estimate(MONTH, 1)),
        ("Monthly public web", estimate(MONTH, MONTH, True)),
    ]:
        print(f"{name}  ${sum(values.values()):.2f}")
        for label, amount in values.items():
            print(f"  {label:<26} {amount:7.4f}")
