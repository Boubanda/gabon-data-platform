# Image unique du pipeline : ingestion + chargement + dbt
# Utilisée en local (docker compose run pipeline) et dans Azure (Container Apps Job)
FROM python:3.12-slim
RUN pip install --no-cache-dir \
      "dbt-core==1.12.8" "dbt-postgres==1.11.0" "azure-storage-blob==12.*"
WORKDIR /app
COPY scripts/ scripts/
COPY dbt_gabon/ dbt_gabon/
COPY pipeline/ pipeline/
ENTRYPOINT ["bash", "pipeline/run_pipeline.sh"]
