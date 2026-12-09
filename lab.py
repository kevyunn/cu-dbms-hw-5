import argparse
import json
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryFile

from boto3.s3.transfer import TransferConfig
from botocore.exceptions import ClientError
from pypdf import PdfWriter

from storage import BUCKET, head, original_key, s3_client, upload_options


ROOT = Path(__file__).resolve().parent
OWNER = "user-12345"
CONTRACT = original_key(OWNER, "contract")
PART = 5 * 1024**2


def prepare(s3):
    s3.head_bucket(Bucket=BUCKET)
    s3.put_bucket_notification_configuration(
        Bucket=BUCKET,
        NotificationConfiguration={"QueueConfigurations": [{
            "Id": "ConvertPDF", "QueueArn": "arn:minio:sqs::primary:webhook",
            "Events": ["s3:ObjectCreated:*"],
            "Filter": {"Key": {"FilterRules": [{"Name": "prefix", "Value": "docs/"},
                                                {"Name": "suffix", "Value": ".pdf"}]}},
        }]},
    )
    s3.put_bucket_policy(Bucket=BUCKET, Policy=(ROOT / "config/policy.json").read_text())
    s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
    policy = json.loads((ROOT / "config/lifecycle.json").read_text())
    s3.put_bucket_lifecycle_configuration(Bucket=BUCKET, LifecycleConfiguration=policy)
    s3.put_object(Bucket=BUCKET, Key="public/example.txt", Body=b"Public DocVault example\n",
                  ContentType="text/plain")
    history = s3.list_object_versions(Bucket=BUCKET, Prefix=CONTRACT)
    versions = [v for v in history.get("Versions", []) if v["Key"] == CONTRACT]
    for revision in range(len(versions) + 1, 4):
        writer = PdfWriter(clone_from=ROOT / "examples/contract.pdf")
        writer.add_metadata({"/Subject": f"Contract revision {revision}"})
        with TemporaryFile() as document:
            writer.write(document)
            document.seek(0)
            response = s3.put_object(Bucket=BUCKET, Key=CONTRACT, Body=document,
                                     **upload_options(OWNER, "contract.pdf"))
        print(f"contract.pdf v{revision}  {response['VersionId']}")

    big_key = original_key(OWNER, "big")
    if head(s3, big_key) is None:
        writer = PdfWriter(clone_from=ROOT / "examples/contract.pdf")
        writer.add_attachment("example.bin", bytes(10 * PART - 8192))
        with TemporaryFile() as document:
            writer.write(document)
            document.seek(0)
            s3.upload_fileobj(document, BUCKET, big_key, ExtraArgs=upload_options(OWNER, "big.pdf"),
                              Config=TransferConfig(multipart_threshold=PART, multipart_chunksize=PART))
    big = s3.head_object(Bucket=BUCKET, Key=big_key)
    print(f"big.pdf  {big['ContentLength']} bytes  ETag={big['ETag']}")


def marker(s3):
    if head(s3, CONTRACT) is not None:
        response = s3.delete_object(Bucket=BUCKET, Key=CONTRACT)
        print(f"Delete marker  {response['VersionId']}")
    else:
        print("contract.pdf уже скрыт или ещё не загружен")


def lifecycle(s3):
    rules = s3.get_bucket_lifecycle_configuration(Bucket=BUCKET)["Rules"]
    expected = json.loads((ROOT / "config/lifecycle.json").read_text())["Rules"]
    actual = {rule["ID"]: rule for rule in rules}
    for rule in expected:
        stored = actual.get(rule["ID"])
        print(json.dumps(stored, ensure_ascii=False))
        if stored != rule:
            raise SystemExit(f"Правило {rule['ID']} отличается от задания")
    print(f"Проверено правил: {len(expected)}")


def query(s3, key, sql):
    response = s3.select_object_content(
        Bucket=BUCKET, Key=key, ExpressionType="SQL", Expression=sql,
        InputSerialization={"CSV": {"FileHeaderInfo": "USE"}},
        OutputSerialization={"JSON": {"RecordDelimiter": "\n"}},
    )
    with closing(response["Payload"]) as stream:
        data = b"".join(event["Records"]["Payload"] for event in stream if "Records" in event)
    return [json.loads(line) for line in data.splitlines() if line.strip()]


def select(s3):
    key = f"analytics/{datetime.now(timezone.utc).date()}/audit_report.csv"
    print(key)
    for field, aggregate, alias in [("owner", "COUNT(*)", "total_files"),
                                    ("type", "SUM(CAST(size_bytes AS INT))", "total_size")]:
        sql = f"SELECT {field}, {aggregate} AS {alias} FROM S3Object GROUP BY {field}"
        print(sql)
        try:
            rows = query(s3, key, sql)
        except ClientError as error:
            detail = error.response["Error"]
            if detail["Code"] != "ParseSelectFailure" or "GROUP" not in detail["Message"]:
                raise
            print(f"MinIO: {detail}")
            print("Эквивалент через S3 Select: агрегат с WHERE для каждой группы")
            values = {row[field] for row in query(s3, key, f'SELECT s."{field}" FROM S3Object s')}
            rows = []
            for value in sorted(values):
                literal = value.replace("'", "''")
                filtered = f"""SELECT {aggregate} AS {alias} FROM S3Object s WHERE s."{field}" = '{literal}'"""
                result, = query(s3, key, filtered)
                rows.append({field: value, alias: result[alias]})
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    commands = {"prepare": prepare, "marker": marker, "lifecycle": lifecycle, "select": select}
    parser = argparse.ArgumentParser(description='Подготовка и проверка DocVault')
    parser.add_argument("step", choices=commands)
    commands[parser.parse_args().step](s3_client())
