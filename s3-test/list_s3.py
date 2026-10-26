#!/usr/bin/env python3
"""List S3 buckets or objects from a custom S3-compatible endpoint."""

import sys

import boto3
from botocore.client import Config
from botocore.exceptions import BotoCoreError, ClientError


def prompt(label: str, default: str) -> str:
    value = input(f"{label} [{default}]: ").strip()
    return value or default


def get_client(access_key: str, secret_key: str, region: str, endpoint: str):
    return boto3.client(
        "s3",
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name=region,
        endpoint_url=endpoint,
        config=Config(signature_version="s3v4"),
    )


def list_buckets(client) -> None:
    response = client.list_buckets()
    buckets = response.get("Buckets", [])
    if not buckets:
        print("No buckets found.")
        return
    print(f"\nFound {len(buckets)} bucket(s):")
    for bucket in buckets:
        name = bucket["Name"]
        created = bucket.get("CreationDate", "")
        print(f"  {name}\t{created}")


def list_objects(client, bucket: str) -> None:
    paginator = client.get_paginator("list_objects_v2")
    count = 0
    print(f"\nContents of bucket '{bucket}':")
    for page in paginator.paginate(Bucket=bucket):
        for obj in page.get("Contents", []):
            size = obj.get("Size", 0)
            modified = obj.get("LastModified", "")
            key = obj["Key"]
            print(f"  {key}\t{size}\t{modified}")
            count += 1
    if count == 0:
        print("  (empty)")
    else:
        print(f"\n{count} object(s).")


def main() -> int:
    print("S3 bucket / object lister\n")

    access_key = prompt("Access key", "s4admin")
    secret_key = prompt("Secret key", "s4secret")
    region = prompt("Region", "us-east-1")
    endpoint = prompt(
        "Endpoint",
        "https://s4-mcp-s3-<ns>.apps.<cluster-domain>",
    )
    bucket = input("Bucket name (leave empty to list buckets): ").strip()

    try:
        client = get_client(access_key, secret_key, region, endpoint)
        if bucket:
            list_objects(client, bucket)
        else:
            list_buckets(client)
    except (BotoCoreError, ClientError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
