# Image dbt : versions figées (stables), reproductible sur n'importe quelle machine
FROM python:3.12-slim
# git : utilisé par dbt pour installer des paquets (dbt deps)
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "dbt-core==1.12.8" "dbt-postgres==1.11.0"
WORKDIR /usr/app
ENTRYPOINT ["dbt"]
