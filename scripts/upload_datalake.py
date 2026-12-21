"""
Dépôt des CSV bruts dans le Data Lake Azure, rangés par source et par date d'ingestion.
raw/portwatch/ingestion_date=AAAA-MM-JJ/portwatch_*.csv
raw/gfw/ingestion_date=AAAA-MM-JJ/gfw_events.csv

Usage : python scripts/upload_datalake.py [portwatch|gfw ...]   (toutes les sources par défaut)

Variable d'environnement : AZ_STORAGE_CONNECTION_STRING
"""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from azure.storage.blob import BlobServiceClient

service = BlobServiceClient.from_connection_string(os.environ["AZ_STORAGE_CONNECTION_STRING"])
day = datetime.now(timezone.utc).strftime("%Y-%m-%d")

sources = sys.argv[1:] or ["portwatch", "gfw"]
for source in sources:
    for path in sorted(Path("data").glob(f"{source}_*.csv")):
        blob = f"{source}/ingestion_date={day}/{path.name}"
        with path.open("rb") as f:
            service.get_blob_client("raw", blob).upload_blob(f, overwrite=True)
        print(f"Data Lake : raw/{blob} ({path.stat().st_size} octets)")
