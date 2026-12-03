# Konfid — autorisation du sceau de création

Konfid produit une preuve d’autorisation, liée à une opération et à une révision précises. Katalyst présente les éléments couverts, recueille la confirmation puis émet le sceau. Stockage confirme la prise en charge dans un reçu distinct.

## Activation du pilote

Configurer ensemble `KONFID_SEAL_ISSUER`, `KONFID_SEAL_KEY_ID` et `KONFID_SEAL_KEY_FILE` avec une clé Ed25519 dédiée. Distribuer la clé publique par un canal approuvé. Attribuer un nouvel identifiant à chaque rotation et conserver les clés publiques et états de confiance utiles à la vérification historique. La durée par défaut de la preuve est de 30 secondes (`KONFID_SEAL_TTL_SECONDS`), bornée par la politique et l’expiration des identités.

Enregistrer la classe `kristal-revision` du propriétaire `katalyst` et l’action `katalyst.seal`. Autoriser la portée de service `access:seal` et fournir les droits du projet à la politique. Le moteur local sert aux fixtures. La production requiert la qualification du pont décrit dans [BRANCH08_POLICY_BRIDGE.md](BRANCH08_POLICY_BRIDGE.md).

## Identité et révocation

Fournir le jeton du service dans `Authorization` et l’assertion humaine dans `X-Konfid-Actor-Token`. L’autorité d’assertion signe le principal Konfid dans `sub` ainsi que `identity_issuer` et `identity_subject` pour le compte fédéré. Konfid vérifie l’organisation, la liaison active, le principal humain, le service désigné par `azp` ou `client_id`, puis `auth_time`, `assurance` et `jti`.

`PUT /v1/principals/{id}/status` suspend ou réactive un principal du tenant avec `directory:write` et, en production, une décision de contrôle `directory.principal.status`. Une suspension ou une révocation de liaison empêche une nouvelle preuve. Une preuve déjà émise peut rester utilisable jusqu’à son échéance. Une révocation immédiate exigerait un contrôle en ligne au point d’effet.

## Contrat pour Katalyst

`POST /v1/access/seal-authorizations` reçoit le corps fermé décrit dans [OpenAPI](../openapi.json). Voir [l’exemple de requête](../examples/seal-authorization.json). La politique reçoit l’organisation et le projet, l’artefact, la révision, l’engagement et le manifeste. Une autorisation avec obligations non prises en charge est bloquée.

Pour une autorisation, le JWT EdDSA porte le type et le profil `konfid.seal-authorization/1`. Vérifier la clé approuvée pour le `kid`, l’émetteur, l’audience (le service Katalyst), l’expiration, le principal, l’action, l’environnement, le tenant et l’opération. Recalculer `request_digest` sur le corps normalisé, avec `manifest_digest: null` si le champ est omis. Utiliser un JSON compact UTF-8, aux clés triées, sans échappement ASCII des caractères Unicode. Préfixer le SHA-256 hexadécimal par `sha256:`. Les champs `decision_id` et `policy` lient la décision et sa politique.

Katalyst conserve l’identifiant d’opération et applique l’effet une seule fois. Konfid revalide l’identité et la politique avant de récupérer une preuve existante. Une demande modifiée pour une opération ayant reçu une preuve provoque un conflit. Après expiration, vérifier l’issue locale avant de demander une nouvelle confirmation. Les refus ne contiennent aucune preuve.

L’audit enregistre la décision et l’empreinte de la demande. La table d’idempotence conserve les preuves, y compris après échéance pour détecter la réutilisation d’un identifiant. Restreindre l’accès à cette table et à ses sauvegardes. Définir sa rétention avant généralisation.

## Qualification

Le premier pilote externe reste à exécuter avec l’IdP, kOA, les clés et le consommateur retenus. Il doit exercer un vrai retrait de droit projet, une séparation des tenants, un changement de clé et une réponse perdue. La capture Stockage et le profil IK restent distincts.
