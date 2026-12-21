# Image Airflow + dbt
# dbt est installé dans un environnement Python séparé (/opt/dbt_venv)
# pour ne pas entrer en conflit avec les dépendances d'Airflow.
FROM apache/airflow:3.4.1
USER root
RUN python -m venv /opt/dbt_venv \
    && /opt/dbt_venv/bin/pip install --no-cache-dir "dbt-core==1.12.8" "dbt-postgres==1.11.0" \
    && chown -R airflow: /opt/dbt_venv
USER airflow
