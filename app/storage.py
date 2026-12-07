import os
import boto3
from botocore.exceptions import ClientError

BUCKET_ORIGINALS = os.environ.get("BUCKET_ORIGINALS", "originals")
BUCKET_BACKUPS = os.environ.get("BUCKET_BACKUPS", "backups")


def get_client():
    return boto3.client(
        "s3",
        endpoint_url="http://" + os.environ["MINIO_ENDPOINT"],
        aws_access_key_id=os.environ["MINIO_ROOT_USER"],
        aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
        region_name="us-east-1",
    )


def make_buckets():
    s3 = get_client()
    for name in [BUCKET_ORIGINALS, BUCKET_BACKUPS]:
        try:
            s3.head_bucket(Bucket=name)
        except ClientError:
            s3.create_bucket(Bucket=name)
