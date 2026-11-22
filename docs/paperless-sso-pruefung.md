# Gemeinsame Anmeldung: Prüfung vom 19.10.2026

## Ergebnis

Die lokal installierte Paperless-Version 3.3.0 unterstützt OpenID Connect über
Django-allauth. Die Optionen sind in der installierten Datei
`paperless/settings/__init__.py` vorhanden. Eine gemeinsame Anmeldung ist möglich,
aber aktuell nicht eingerichtet. Paperless ist dabei selbst ein Client eines
Anmeldedienstes, kein OpenID-Provider für LDI.

Relevante Optionen:

- `PAPERLESS_APPS`: `allauth.socialaccount.providers.openid_connect` ergänzen.
- `PAPERLESS_SOCIALACCOUNT_PROVIDERS`: Provider, Client-ID, Secret und Discovery-URL.
- `PAPERLESS_REDIRECT_LOGIN_TO_SSO`: optional spätere direkte Weiterleitung.
- `PAPERLESS_DISABLE_REGULAR_LOGIN`: zunächst nicht aktivieren; Rückfallzugang behalten.
- Gruppen-/Superuser-Synchronisation: nicht automatisch einschalten, Rechte erhalten.

Im Container sind keine SSO-Provider-/Remote-User-Umgebungsvariablen gesetzt.
Die bisherige Dienstkonto-API-Verbindung benötigt keine Änderung.

## Empfohlener nächster Ausbauschritt

Ein gemeinsamer lokaler OIDC-Anmeldedienst mit zwei getrennten Clients: Paperless
und LDI. LDI benötigt dafür Authorization Code Flow mit PKCE, State, Nonce,
Signatur-, Issuer- und Audience-Prüfung sowie eine explizite Zuordnung der
Provider-Identität zu lokalen Rollen. Niemals allein anhand einer vom Browser
übermittelten E-Mail-Adresse administrative Rechte vergeben.

Das bestehende Paperless-Konto nach Anmeldung ausdrücklich mit dem Provider
verknüpfen; kein zweites leeres Konto anlegen. Die LDI-Review-/Operator-Zuordnung
und Paperless-Dokumentrechte bleiben getrennt. Das Synchronisationskonto bleibt
unverändert. Gemeinsames Anmelden bedeutet nicht automatisch gemeinsames Abmelden;
Logout und Sitzungswiderruf müssen für beide Clients geprüft werden.

Für Container und Browser muss derselbe Issuer erreichbar sein. Loopback im
Container ist nicht der Mac; ein erreichbarer lokaler Hostname samt TLS und
korrekten Callback-Adressen gehört zur Einrichtung. Daher hier noch keine
halbfertige Provider-Konfiguration aktiviert.

Header-Login wird ebenfalls unterstützt, verlangt aber einen vertrauenswürdigen
Proxy, der Identitätsheader entfernt und selbst setzt, sowie einen nicht direkt
umgehbaren Backend-Zugang. Für die aktuelle direkte Portfreigabe ist das keine
geeignete Abkürzung. Paperless-Cookies oder Benutzerpasswörter werden nicht in LDI
kopiert. Bestehende Authentifizierung blieb bei dieser Prüfung unverändert.

Quellen: installierte Paperless-Einstellungen und
https://docs.paperless-ngx.com/configuration/#PAPERLESS_SOCIALACCOUNT_PROVIDERS
