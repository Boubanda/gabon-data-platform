"""
Solution de repli : si l'API PortWatch est indisponible, on récupère dans le Data Lake
les CSV de la dernière ingestion réussie (raw/portwatch/ingestion_date=AAAA-MM-JJ/).
Le pipeline peut ainsi continuer avec les données les plus récentes disponibles.

Variable d'environnement : AZ_STORAGE_CONNECTION_STRING
"""
import os
import re
from pathlib import Path

from azure.storage.blob import BlobServiceClient

service = BlobServiceClient.from_connection_string(os.environ["AZ_STORAGE_CONNECTION_STRING"])
container = service.get_container_client("raw")

# Trouver la dernière date d'ingestion présente dans le Data Lake
dates = set()
for blob in container.list_blobs(name_starts_with="portwatch/ingestion_date="):
    m = re.search(r"ingestion_date=(\d{4}-\d{2}-\d{2})/", blob.name)
    if m:
        dates.add(m.group(1))
if not dates:
    raise SystemExit("Aucune ingestion précédente dans le Data Lake : impossible de continuer.")
last = max(dates)

Path("data").mkdir(exist_ok=True)
for name in ["portwatch_ports_gab.csv", "portwatch_daily_gab.csv"]:
    blob = f"portwatch/ingestion_date={last}/{name}"
    with open(f"data/{name}", "wb") as f:
        f.write(container.download_blob(blob).readall())
    print(f"Repli : {blob} récupéré depuis le Data Lake")
print(f"Données de la dernière ingestion réussie : {last}")
