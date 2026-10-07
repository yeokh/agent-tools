#!/usr/bin/env python3
"""S3 smoke test: list buckets, create bucket, upload, delete object, delete bucket.

Prompts for any missing env values (defaults match the S4 container):
  AWS_ENDPOINT_URL (http://localhost:7480), AWS_ACCESS_KEY_ID (s4admin),
  AWS_SECRET_ACCESS_KEY (s4secret), AWS_DEFAULT_REGION (us-east-1)

Requires: pip install boto3
"""
import os
import sys
import time

import boto3
from botocore.config import Config

DEFAULTS = {
    "AWS_ENDPOINT_URL": "http://localhost:7480",
    "AWS_ACCESS_KEY_ID": "s4admin",
    "AWS_SECRET_ACCESS_KEY": "s4secret",
    "AWS_DEFAULT_REGION": "us-east-1",
}


def ensure_env() -> None:
    for name, default in DEFAULTS.items():
        if os.environ.get(name):
            continue
        os.environ[name] = input(f"{name} [{default}]: ").strip() or default


def step(msg: str) -> None:
    print(f"==> {msg}")


def main() -> int:
    ensure_env()
    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["AWS_ENDPOINT_URL"],
        region_name=os.environ["AWS_DEFAULT_REGION"],
        config=Config(s3={"addressing_style": "path"}),
    )
    bucket = f"smoke-test-{int(time.time())}"
    key, body = "hello.txt", b"hello from s3_smoke_test\n"
    created = uploaded = False

    try:
        step("list buckets")
        names = [b["Name"] for b in s3.list_buckets()["Buckets"]]
        print("   ", names or "(none)")

        step(f"create bucket {bucket}")
        s3.create_bucket(Bucket=bucket)
        created = True
        assert bucket in [b["Name"] for b in s3.list_buckets()["Buckets"]], "bucket not listed"

        step(f"upload {key}")
        s3.put_object(Bucket=bucket, Key=key, Body=body)
        uploaded = True
        keys = [o["Key"] for o in s3.list_objects_v2(Bucket=bucket).get("Contents", [])]
        assert keys == [key], f"unexpected objects: {keys}"
        assert s3.get_object(Bucket=bucket, Key=key)["Body"].read() == body, "content mismatch"

        step(f"delete {key}")
        s3.delete_object(Bucket=bucket, Key=key)
        uploaded = False
        assert not s3.list_objects_v2(Bucket=bucket).get("Contents"), "object still present"

        step(f"delete bucket {bucket}")
        s3.delete_bucket(Bucket=bucket)
        created = False
        assert bucket not in [b["Name"] for b in s3.list_buckets()["Buckets"]], "bucket still listed"
    except Exception as exc:
        print(f"FAIL: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:  # best-effort cleanup if a step failed
        if uploaded:
            s3.delete_object(Bucket=bucket, Key=key)
        if created:
            s3.delete_bucket(Bucket=bucket)

    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
