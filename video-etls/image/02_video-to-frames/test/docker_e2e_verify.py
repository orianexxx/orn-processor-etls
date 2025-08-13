#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import boto3  # type: ignore
from dotenv import load_dotenv  # type: ignore


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: docker_e2e_verify.py <messages_json_path>", file=sys.stderr)
        sys.exit(2)

    messages_path = Path(sys.argv[1])
    if not messages_path.exists():
        print(f"Messages file not found: {messages_path}", file=sys.stderr)
        sys.exit(2)

    load_dotenv("config/.env")

    region = os.getenv("S3_REGION") or os.getenv("AWS_REGION") or "us-east-1"
    endpoint = (
        os.getenv("S3_ENDPOINT_URL")
        or os.getenv("AWS_ENDPOINT_URL_S3")
        or os.getenv("AWS_S3_ENDPOINT_URL")
        or os.getenv("AWS_S3_ENDPOINT")
    )
    output_bucket = os.getenv("S3_OUTPUT_BUCKET", "oriane-frames")

    client_kwargs = {"region_name": region}
    if endpoint:
        client_kwargs["endpoint_url"] = endpoint

    s3 = boto3.client("s3", **client_kwargs)

    items = json.loads(messages_path.read_text())
    ok = 0
    max_retries = int(os.getenv("VERIFY_RETRIES", "5"))
    retry_delay = float(os.getenv("VERIFY_RETRY_DELAY_SECS", "2"))
    for it in items:
        platform = str(it["platform"]).strip().lower()
        code = str(it["code"]).strip()
        # At least one frame should exist; check prefix list
        prefix = f"{platform}/{code}/"
        for attempt in range(1, max_retries + 1):
            try:
                resp = s3.list_objects_v2(Bucket=output_bucket, Prefix=prefix, MaxKeys=1)
                if resp.get("KeyCount", 0) > 0:
                    ok += 1
                    break
            except Exception as e:  # noqa: BLE001
                if attempt == max_retries:
                    print(f"MISSING any frames under {output_bucket}/{prefix}: {e}", file=sys.stderr)
                else:
                    time.sleep(retry_delay)
        else:
            # exhausted loop without break
            pass
    print(ok)


if __name__ == "__main__":
    main()


