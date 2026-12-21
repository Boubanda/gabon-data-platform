#!/usr/bin/env bash
# Affiche les journaux d'une exécution du job (sortie du pipeline + événements système)
# Lancement : docker compose run --rm --entrypoint bash az azure/diag_job_logs.sh <nom-execution>
# Note : les journaux arrivent dans Log Analytics avec 2 à 5 minutes de retard.
source azure/config.env
az config set extension.use_dynamic_install=yes_without_prompt --only-show-errors >/dev/null
EXEC="${1:?Donne le nom d une execution, ex. job-gabon-pipeline-mc2al2f}"

LAW=$(az monitor log-analytics workspace list -g "$AZ_RG" --query "[0].name" -o tsv)
WS=$(az monitor log-analytics workspace show -g "$AZ_RG" -n "$LAW" --query customerId -o tsv)

echo "=== Événements système (démarrage, téléchargement de l'image, arrêt) ==="
az monitor log-analytics query -w "$WS" -o table --analytics-query "
ContainerAppSystemLogs_CL
| where TimeGenerated > ago(1d)
| where tostring(column_ifexists('ExecutionName_s','')) == '$EXEC' or tostring(column_ifexists('ContainerGroupName_s','')) startswith '$EXEC'
| project TimeGenerated, Raison=tostring(column_ifexists('Reason_s','')), Message=tostring(column_ifexists('Log_s',''))
| order by TimeGenerated asc"

echo "=== Résumé : lignes clés, par replica (une replica = une tentative) ==="
az monitor log-analytics query -w "$WS" -o table --analytics-query "
ContainerAppConsoleLogs_CL
| where TimeGenerated > ago(1d)
| where tostring(column_ifexists('ContainerGroupName_s','')) startswith '$EXEC'
| extend Replica=tostring(column_ifexists('ContainerGroupName_s','')), Ligne=tostring(column_ifexists('Log_s',''))
| where Ligne has_any ('===', 'événements', 'lignes chargées', 'Done. PASS', 'Repli', '!!!', 'ÉCHEC', 'Error', 'Data Lake :')
| project TimeGenerated, Replica, Ligne
| order by TimeGenerated asc"

echo "=== Sortie du pipeline (40 dernières lignes) ==="
az monitor log-analytics query -w "$WS" -o tsv --analytics-query "
ContainerAppConsoleLogs_CL
| where TimeGenerated > ago(1d)
| where tostring(column_ifexists('ContainerGroupName_s','')) startswith '$EXEC'
| project TimeGenerated, Ligne=tostring(column_ifexists('Log_s',''))
| order by TimeGenerated desc | take 40 | order by TimeGenerated asc" --query "[].Ligne"
