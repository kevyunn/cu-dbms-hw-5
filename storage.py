import os
from urllib.parse import quote, unquote

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


BUCKET = "docvault"
ENDPOINT = os.getenv("S3_ENDPOINT", "http://localhost:9000")


def s3_client(endpoint=ENDPOINT):
    return boto3.client(
        "s3", endpoint_url=endpoint, region_name="us-east-1",
        aws_access_key_id=os.getenv("S3_ACCESS_KEY", "minioadmin"),
        aws_secret_access_key=os.getenv("S3_SECRET_KEY", "minioadmin"),
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def objects(s3, prefix=""):
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=prefix):
        yield from page.get("Contents", [])


def original_key(owner, doc_id):
    return f"docs/{owner}/originals/{doc_id}.pdf"


def upload_options(owner, filename):
    metadata = {"owner": owner, "filename": filename}
    if not filename.isascii() or not filename.isprintable():
        metadata.update(filename=quote(filename, safe=""), filename_encoding="percent")
    return {
        "Metadata": metadata,
        "ContentType": "application/pdf",
        "Tagging": "type=original&visibility=private",
    }


def original_filename(metadata, fallback):
    value = metadata.get("filename", fallback)
    return unquote(value) if metadata.get("filename_encoding") == "percent" else value


def head(s3, key):
    try:
        return s3.head_object(Bucket=BUCKET, Key=key)
    except ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
            return None
        raise
