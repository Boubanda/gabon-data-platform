# Règles métier — Escales portuaires (`port_calls`)

Ce document décrit le **comportement normal attendu** d'une escale de navire.
Toute donnée qui ne respecte pas ces règles est une **anomalie**.
Ces règles servent de base aux contrôles qualité de la couche `staging`.

## 1. Définition

Une **escale** = un navire qui arrive dans un port, y reste un certain temps
(chargement, déchargement, ravitaillement), puis repart.

## 2. Règles par champ

| Champ | Règle attendue | Niveau |
|---|---|---|
| `port_name` | Obligatoire. Doit appartenir à la liste des ports de référence, écrit de façon standard (ex : `Owendo`, `Port-Gentil`). | Bloquant |
| `vessel_name` | Obligatoire. Écriture standard (sans espaces en trop). | Bloquant |
| `vessel_type` | Doit appartenir à la liste : `Cargo`, `Tanker`, `Container`. Peut être inconnu (`NULL`). | Alerte si absent |
| `arrival_date` | Obligatoire. Date valide. Pas dans le futur. | Bloquant |
| `departure_date` | Peut être vide **uniquement** si le navire est encore au port. Sinon : strictement **après** `arrival_date`. | Bloquant si incohérente |
| `cargo_tons` | Nombre **≥ 0** (0 possible : escale technique ou ravitaillement). Un texte comme `N/A` n'est pas un nombre. | Bloquant |

## 3. Règles entre les lignes

| Règle | Explication | Niveau |
|---|---|---|
| Pas de doublon | Une même escale (même navire, même port, même date d'arrivée) ne doit apparaître qu'une fois. | Bloquant (on garde une seule ligne) |
| Pas d'escales simultanées | Un navire ne peut pas être dans deux ports en même temps : ses escales ne doivent pas se chevaucher. | Alerte |
| Durée réaliste | Une escale dure en général de quelques heures à quelques jours. Au-delà de 30 jours : à vérifier. | Alerte |

## 4. Bloquant ou alerte ?

- **Bloquant** : la ligne n'est pas fiable, elle est écartée de `staging` et mise de côté pour analyse.
- **Alerte** : la ligne est conservée mais signalée pour vérification.

## 5. Limites connues des données (à améliorer plus tard)

- Dans la réalité, un navire est identifié par son **numéro IMO** (7 chiffres, unique et permanent),
  pas par son nom : plusieurs navires peuvent porter le même nom, et un navire peut être renommé.
- Les dates n'ont pas de fuseau horaire : on considère qu'elles sont en heure locale du Gabon (UTC+1).
