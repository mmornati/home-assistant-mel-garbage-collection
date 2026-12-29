# Intégration Home Assistant – Collectes MEL

> Ce guide couvre l'installation manuelle, le calendrier et Trash Card. Les cartes livrées avec l'intégration, les déchèteries et les modèles d'automatisation sont décrits sur le [site de documentation](https://mmornati.github.io/home-assistant-mel-garbage-collection/).

Cette documentation explique comment installer et configurer le composant personnalisé `mel_collecte`, puis comment afficher les collectes dans l'interface Home Assistant (calendrier et carte Trash Card).

---

## 1. Pré-requis

- Home Assistant Core, OS ou Supervised (version ≥ 2024.7 recommandée).
- Accès au répertoire `config/` de votre instance (Samba, VS Code, SSH…).
- Connexion Internet pour interroger l'API Publidata de la Métropole Européenne de Lille.

---

## 2. Installation du composant

1. **Télécharger les sources**
   - Cloner le dépôt ou récupérer l'archive `mel_collecte.zip` générée via `make build`.

2. **Copier dans Home Assistant**
   - Extraire le dossier `custom_components/mel_collecte` dans votre répertoire Home Assistant :
     ```
     /config/custom_components/mel_collecte
     ```

3. **Redémarrer Home Assistant**
   - Depuis l'interface : `Paramètres → Système → Redémarrer`.
   - Ou via la CLI : `ha core restart`.

---

## 3. Ajout de l'intégration

1. Ouvrir `Paramètres → Appareils & services → Ajouter une intégration`.
2. Rechercher **"MEL Collecte des déchets"**.
3. Saisir l'adresse postale (ex. `19 rue Exemple, 59000 Lille`).
   L'intégration utilise l'API `https://api.publidata.io/v2/geocoder` pour récupérer automatiquement l'ID adresse, la latitude et la longitude.
   L'adresse est validée en temps réel : si elle est introuvable ou si elle ne se situe pas dans la zone desservie par la Métropole Européenne de Lille, un message d'erreur explicite est affiché avant la création de l'entrée.
4. Valider : les entités sont créées après le premier rafraîchissement (quelques secondes).

---

## 4. Configuration des options

L'intégration permet de personnaliser plusieurs paramètres après l'ajout initial :

1. Accéder à `Paramètres → Appareils & services → MEL Collecte des déchets`.
2. Cliquer sur **"Configurer"** à côté de l'intégration.
3. Les options disponibles sont :
   - **Intervalle de mise à jour** : fréquence de rafraîchissement des données en jours (1-30, défaut : 7).
   - **Fenêtre de prévision** : nombre de jours à avancer pour les événements de collecte (7-366, défaut : 90).
   - **Types de déchets visibles** : sélection des types de déchets à afficher. Si aucun type n'est sélectionné, tous les types sont affichés (comportement par défaut).
   - **Langue des libellés** : `Français` (défaut) ou `English`. S'applique aux noms des capteurs, aux types de déchets, aux alertes, aux événements du calendrier et aux unités, indépendamment de la langue de Home Assistant.

4. Valider pour enregistrer. L'intégration se recharge automatiquement pour appliquer les nouvelles options.

---

## 5. Entités disponibles

- `calendar.collectes_mel_collectes_des_dechets` : calendrier contenant toutes les collectes à venir (90 jours glissants).
- `sensor.collectes_mel_prochaine_collecte` : date/heure ISO de la prochaine collecte, avec attributs :
  - `types` (codes bruts `omr`, `dv`, `enc`, …),
  - `types_friendly` (libellés français : "Ordures ménagères résiduelles", "Déchets verts"…),
  - `mode` (ramassage, dépôt, RDV…),
  - `debut` / `fin`.
- `sensor.collectes_mel_jours_avant_prochaine_collecte` : indique le nombre entier de jours restants avant la prochaine collecte.
- `sensor.collectes_mel_collecte_<type>` : un capteur par type détecté (`sensor.collectes_mel_collecte_dechets_verts`, etc.).
- `sensor.collectes_mel_alertes_collecte` : nombre d'alertes actives du service de collecte, avec attributs :
  - `alerts` : liste complète des alertes avec détails (id, nom, type, message, dates),
  - `last_alert_name` : titre de la dernière alerte,
  - `last_alert_type` : type de la dernière alerte (`danger`, `warning`, `info`, `success`),
  - `last_alert_message` : contenu HTML de la dernière alerte,
  - `last_alert_text` : le même message, sans balises.

Un capteur par type n'est créé que pour les déchets qui ont un passage à l'adresse. Les identifiants ci-dessus sont ceux d'une installation en français : les vôtres sont visibles sur la page de l'appareil **Collectes MEL**.

Tous les capteurs sont mis à jour automatiquement selon l'intervalle configuré + au démarrage.

---

## 6. Affichage dans Home Assistant

### 6.1 Agenda interne

1. Aller dans `Tableaux de bord → Ajouter une carte → Agenda`.
2. Sélectionner `calendar.collectes_mel_collectes_des_dechets`.
3. Le calendrier affiche toutes les collectes générées (jusqu'à la fenêtre de prévision configurée).

### 6.2 Carte Trash Card

Pour une présentation plus visuelle, vous pouvez utiliser la carte communautaire **Trash Card** ([idaho/hassio-trash-card](https://github.com/idaho/hassio-trash-card)). Cette carte lit vos calendriers et affiche les prochains passages, avec icônes et couleurs personnalisables.

#### Installation (rapide)

1. Installer Trash Card via HACS (ou en copiant les fichiers fournis dans le dépôt).
2. Redémarrer Home Assistant ou recharger Lovelace.

#### Configuration avec `mel_collecte`

Le calendrier `calendar.collectes_mel_collectes_des_dechets` est utilisé comme source. Les'événements sont créés avec des libellés français lisibles : "Ordures ménagères résiduelles", "Déchets verts", "Emballages recyclables", etc.

Exemple de configuration YAML :

```yaml
type: custom:trash-card
entities:
  - calendar.collectes_mel_collectes_des_dechets
next_days: 120
pattern:
  - label: Ordures ménagères
    icon: mdi:trash-can
    color: grey
    pattern: Ordures ménagères résiduelles
    type: waste
  - label: Emballages
    icon: mdi:recycle
    color: yellow
    pattern: Emballages recyclables
    type: recycle
  - label: Biodéchets
    icon: mdi:leaf
    color: brown
    pattern: Déchets verts
    type: organic
  - label: Biodéchets
    icon: mdi:food-apple
    color: brown
    pattern: Biodéchets
    type: organic
  - label: Verre
    icon: mdi:bottle-wine
    color: green
    pattern: Verre
    type: others
  - label: Encombrants
    icon: mdi:sofa
    color: purple
    pattern: Encombrants
    type: others
```

> **Couleurs** : elles reprennent celles des bacs de la MEL — couvercle **gris** pour les ordures ménagères, **jaune** pour les emballages, **marron** pour les biodéchets (la MEL publie sous le code `dv` la collecte des biodéchets en porte-à-porte, d'où le motif « Déchets verts »). Le verre, en point d'apport, est en **vert**. Sans `type` ou sans motif correspondant, Trash Card applique sa couleur par défaut (violet).


> **Important** : `pattern` (champ de détection) doit correspondre exactement au libellé d'événement du calendrier. Les capteurs fournissent la liste complète via l'attribut `types_friendly`; vous pouvez la consulter dans `Outils de développement → États`.

---

### 6.3 Carte des alertes

Pour afficher les alertes du service de collecte, utilisez une carte Markdown :

```yaml
type: markdown
title: 🚨 Alertes collecte
content: |
  {% set alerts = state_attr('sensor.collectes_mel_alertes_collecte', 'alerts') %}
  {% if alerts and alerts | length > 0 %}
    {% for alert in alerts %}
  ### {{ alert.type_friendly }} – {{ alert.name }}
  {{ alert.text | truncate(200) }}

  *Publié le {{ alert.published_at[:10] }}*

  ---
    {% endfor %}
  {% else %}
  Aucune alerte en cours.
  {% endif %}
```

Cette carte affiche toutes les alertes actives avec leur type (⚠️ Alerte, ℹ️ Information), titre, et message.

---

## 7. Automatisations possibles

### 7.1 Événements natifs (Nouveau)

L'intégration déclenche automatiquement un événement `mel_collecte.collection_upcoming` lorsqu'une collecte approche. Cela permet de créer des automatisations simples sans utiliser de modèles (templates).

**Configuration du délai :**
Par défaut, l'événement est déclenché 24 heures avant le début de la collecte. Vous pouvez modifier ce délai (de 1 à 168 heures) via le service `mel_collecte.set_collection_offset` ; le réglage est conservé après un redémarrage :
```yaml
service: mel_collecte.set_collection_offset
data:
  hours_before: 12
```

**Exemple d'automatisation :**
```yaml
automation:
  - trigger:
      - platform: event
        event_type: mel_collecte.collection_upcoming
    condition:
      - condition: template
        value_template: "{{ trigger.event.data.garbage_types | first == 'omr' }}"
    action:
      - service: notify.mobile_app
        data:
          message: "Pensez à sortir la poubelle grise dans {{ trigger.event.data.hours_until }} heures !"
```

### 7.2 Autres automatisations
- **Notification la veille** : déclencher à 20h si `sensor.collectes_mel_collecte_dechets_verts_dans` est à 1.
- **Rappel vocal** : utiliser `sensor.collectes_mel_prochaine_collecte` dans un script TTS.
- **Gestion des bacs** : combiner avec un `input_boolean` pour savoir quel bac est sorti.

---

## 8. Dépannage

- **Aucune collecte créée** : vérifier l'adresse (la MEL doit desservir cette rue). Le journal peut contenir des erreurs si l'API ne retourne rien.
- **Horaires incorrects** : les données Publidata font foi. Les événements sont générés à partir des créneaux `opening_hours`. Si un format inattendu apparaît, ouvrir une issue sur le dépôt.
- **Trash Card sans affichage** : vérifier que l'entité calendrier est bien configurée dans la carte et que les patterns correspondent aux libellés exacts.
- **Types de déchets non affichés** : vérifier dans les options que les types souhaités sont bien sélectionnés. Un type non sélectionné n'apparaît ni dans les capteurs ni dans le calendrier.
- **Rafraîchissement manuel** : Vous pouvez appeler le service `mel_collecte.force_refresh` via *Outils de développement → Services* pour forcer une mise à jour immédiate sans redémarrer Home Assistant.

### 8.1 Logique de réessai et gestion des erreurs

L'intégration distingue deux catégories d'erreurs lors des appels à l'API Publidata :

| Catégorie | Exemples | Comportement |
|-----------|----------|-------------|
| **Erreur transitoire** | Erreur réseau, timeout, HTTP 429 (trop de requêtes), HTTP 5xx | Réessai automatique jusqu'à 3 fois avec délai exponentiel (1 s, 2 s, 4 s) |
| **Erreur permanente** | HTTP 400, 401, 403, 404 (adresse invalide, clé API incorrecte) | Aucun réessai — erreur remontée immédiatement |

En cas de code HTTP **429 (Too Many Requests)**, l'en-tête `Retry-After` est respecté si présent ; sinon le backoff exponentiel s'applique avec un plafond de 30 secondes.

Après épuisement de toutes les tentatives, le coordinateur marque la mise à jour comme échouée mais ne plante pas Home Assistant. La prochaine mise à jour planifiée repartira du début.

**Suivi de la fraîcheur des données** : l'attribut `derniere_mise_a_jour` du calendrier (visible dans `Outils de développement → États`) indique l'horodatage ISO de la dernière lecture réussie. Si cette valeur est ancienne alors que l'intégration semble active, vérifier le journal pour des erreurs transitoires répétées.

**Consulter les journaux** : les erreurs transitoires sont consignées au niveau `WARNING` (pas `ERROR`), ce qui permet de les filtrer facilement dans `Paramètres → Système → Journaux`.

---

## 9. Mise à jour

- Copier le nouveau dossier `custom_components/mel_collecte` par-dessus l'ancien.
- Redémarrer Home Assistant.
- Les options enregistrées sont conservées lors de la mise à jour.

---

Bon usage ! N'hésitez pas à contribuer ou à signaler un dysfonctionnement via les issues du dépôt. Des améliorations (icônes dédiées, gestion des RDV, etc.) sont envisagées. 👍