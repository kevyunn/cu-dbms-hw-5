import csv
import io
import os
import re
from datetime import datetime, timezone
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader

from storage import BUCKET, ENDPOINT, head, objects, original_filename, original_key, s3_client, upload_options


app = FastAPI(title="DocVault")
s3 = s3_client()
signer = s3_client(os.getenv("S3_PUBLIC_ENDPOINT", ENDPOINT))
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def current_owner(key: Annotated[str | None, Depends(api_key_header)]):
    if not key or not re.fullmatch(r"[A-Za-z0-9_-]+", key):
        raise HTTPException(401, "Invalid or missing X-API-Key")
    return key


Owner = Annotated[str, Depends(current_owner)]


@app.post("/api/v1/documents", status_code=201)
def upload(file: UploadFile, owner: Owner):
    filename = file.filename or ""
    if file.content_type != "application/pdf" or not filename.lower().endswith(".pdf"):
        return JSONResponse({"error": "UNSUPPORTED_FORMAT"}, status_code=415)
    doc_id = str(uuid4())
    s3.upload_fileobj(file.file, BUCKET, original_key(owner, doc_id),
                      ExtraArgs=upload_options(owner, filename))
    return {"doc_id": doc_id, "filename": filename}


@app.get("/api/v1/documents")
def documents(owner: Owner):
    prefix = f"docs/{owner}/originals/"
    result = []
    for obj in objects(s3, prefix):
        name = obj["Key"][len(prefix):]
        if "/" in name or not name.endswith(".pdf"):
            continue
        info = head(s3, obj["Key"])
        if info is not None:
            result.append({
                "doc_id": name.removesuffix(".pdf"),
                "filename": original_filename(info["Metadata"], name),
                "size": info["ContentLength"],
                "uploaded_at": info["LastModified"],
            })
    return {"documents": result}


@app.get("/api/v1/documents/{doc_id}/url")
def download_url(doc_id: str, owner: Owner):
    key = original_key(owner, doc_id)
    info = head(s3, key)
    if info is None:
        raise HTTPException(404, "Document not found")
    if info["Metadata"].get("owner") != owner:
        raise HTTPException(403, "Owner mismatch")
    ttl = 3600
    url = signer.generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": key},
                                        ExpiresIn=ttl)
    return {"url": url, "expires_in": ttl}


@app.post("/api/v1/analytics/rebuild")
def rebuild(owner: Owner):
    report = io.StringIO(newline="")
    writer = csv.writer(report, lineterminator="\n")
    writer.writerow(["owner", "type", "size_bytes"])
    for obj in objects(s3):
        key = obj["Key"]
        info = head(s3, key)
        if info is None:
            continue
        version = {"VersionId": info["VersionId"]} if "VersionId" in info else {}
        tag_set = s3.get_object_tagging(Bucket=BUCKET, Key=key, **version)["TagSet"]
        tags = {tag["Key"]: tag["Value"] for tag in tag_set}
        parts = key.split("/")
        prefix_owner = parts[1] if len(parts) >= 3 and parts[0] == "docs" else ""
        writer.writerow([info["Metadata"].get("owner", prefix_owner), tags.get("type", ""),
                         info["ContentLength"]])
    date = datetime.now(timezone.utc).date().isoformat()
    key = f"analytics/{date}/audit_report.csv"
    s3.put_object(Bucket=BUCKET, Key=key, Body=report.getvalue().encode(),
                  ContentType="text/csv; charset=utf-8")
    return {"status": "ok", "key": key}
