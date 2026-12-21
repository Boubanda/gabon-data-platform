"""
Dépôt des CSV bruts dans le Data Lake Azure, rangés par date d'ingestion.
raw/portwatch/ingestion_date=AAAA-MM-JJ/portwatch_*.csv

Variable d'environnement : AZ_STORAGE_CONNECTION_STRING
"""
import os
from datetime import datetime, timezone
from pathlib import Path

from azure.storage.blob import BlobServiceClient

service = BlobServiceClient.from_connection_string(os.environ["AZ_STORAGE_CONNECTION_STRING"])
day = datetime.now(timezone.utc).strftime("%Y-%m-%d")

for path in sorted(Path("data").glob("portwatch_*.csv")):
    blob = f"portwatch/ingestion_date={day}/{path.name}"
    with path.open("rb") as f:
        service.get_blob_client("raw", blob).upload_blob(f, overwrite=True)
    print(f"Data Lake : raw/{blob} ({path.stat().st_size} octets)")
