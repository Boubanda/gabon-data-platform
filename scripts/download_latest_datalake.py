"""
Solution de repli : si une API source est indisponible, on récupère dans le Data Lake
les CSV de sa dernière ingestion réussie (raw/<source>/ingestion_date=AAAA-MM-JJ/).
Le pipeline peut ainsi continuer avec les données les plus récentes disponibles.

Usage : python scripts/download_latest_datalake.py [portwatch|gfw]   (portwatch par défaut)
Variable d'environnement : AZ_STORAGE_CONNECTION_STRING
"""
import os
import re
import sys
from pathlib import Path

from azure.storage.blob import BlobServiceClient

source = sys.argv[1] if len(sys.argv) > 1 else "portwatch"
service = BlobServiceClient.from_connection_string(os.environ["AZ_STORAGE_CONNECTION_STRING"])
container = service.get_container_client("raw")

# Dernière date d'ingestion présente dans le Data Lake pour cette source
files_by_date = {}
for blob in container.list_blobs(name_starts_with=f"{source}/ingestion_date="):
    m = re.search(r"ingestion_date=(\d{4}-\d{2}-\d{2})/(.+\.csv)$", blob.name)
    if m:
        files_by_date.setdefault(m.group(1), []).append(blob.name)
if not files_by_date:
    raise SystemExit(f"Aucune ingestion {source} dans le Data Lake : impossible de continuer.")
last = max(files_by_date)

Path("data").mkdir(exist_ok=True)
for blob in sorted(files_by_date[last]):
    name = blob.rsplit("/", 1)[1]
    with open(f"data/{name}", "wb") as f:
        f.write(container.download_blob(blob).readall())
    print(f"Repli : {blob} récupéré depuis le Data Lake")
print(f"Données {source} de la dernière ingestion réussie : {last}")
