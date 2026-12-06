"""
Rail Nexus - Optional AWS Cloud Integration
Asynchronously exports audit trails and solver telemetry to Amazon S3.
Fail-safe design: Operates ONLY when AWS environment variables are configured.
In local hackathon/demo mode without credentials, it silently no-ops and logs:
  "AWS export skipped (no credentials)"
guaranteeing zero latency penalty and zero network failure risk.
"""

import os
import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional

from audit_log import get_recent_audit_logs

logger = logging.getLogger("rail_nexus.cloud")


def export_audit_logs_to_s3(limit: int = 50) -> Dict[str, Any]:
    """
    Exports recent audit logs as a JSON artifact to an Amazon S3 bucket.
    If AWS credentials or bucket name are absent, silently no-ops.
    """
    aws_access_key = os.getenv("AWS_ACCESS_KEY_ID")
    aws_secret_key = os.getenv("AWS_SECRET_ACCESS_KEY")
    bucket_name = os.getenv("AWS_S3_BUCKET_NAME")
    region_name = os.getenv("AWS_DEFAULT_REGION", "ap-south-1")

    # Offline / Hackathon mode: silent fallback without credentials
    if not (aws_access_key and aws_secret_key and bucket_name):
        logger.info("AWS export skipped (no credentials)")
        return {
            "status": "skipped",
            "reason": "AWS export skipped (no credentials)",
            "timestamp": datetime.now().isoformat(),
        }

    try:
        import boto3
        from botocore.config import Config

        logs = get_recent_audit_logs(limit=limit)
        payload = {
            "source": "Rail Nexus AI Corridor Decision Support",
            "exported_at": datetime.now().isoformat(),
            "region": region_name,
            "record_count": len(logs),
            "logs": logs,
        }
        json_data = json.dumps(payload, indent=2)

        s3_key = f"audit_trails/{datetime.now().strftime('%Y/%m/%d')}/rail_nexus_audit_{int(datetime.now().timestamp())}.json"

        s3 = boto3.client(
            "s3",
            aws_access_key_id=aws_access_key,
            aws_secret_access_key=aws_secret_key,
            region_name=region_name,
            config=Config(connect_timeout=3, retries={"max_attempts": 1}),
        )

        s3.put_object(
            Bucket=bucket_name,
            Key=s3_key,
            Body=json_data.encode("utf-8"),
            ContentType="application/json",
        )

        logger.info(f"Audit log successfully exported to s3://{bucket_name}/{s3_key}")
        return {
            "status": "success",
            "bucket": bucket_name,
            "key": s3_key,
            "record_count": len(logs),
        }

    except Exception as e:
        logger.warning(f"AWS S3 upload attempt encountered error ({e}); skipping without error.")
        return {
            "status": "failed",
            "reason": str(e),
            "timestamp": datetime.now().isoformat(),
        }
