# Sign in to RunVerge with Keycloak

Use a Keycloak realm that already has the employee accounts you want to enroll.
The realm's HTTPS issuer is the URL returned in the `issuer` field of its
OpenID configuration. For a server at `https://login.example.test` and a
realm named `engineering`, it is `https://login.example.test/realms/engineering`.
Both the Workspace browser and the RunVerge API container must be able to
reach the issuer and verify its certificate.
[Keycloak hostname configuration](https://www.keycloak.org/server/hostname)

The local Linux arm64 rehearsal used RunVerge `0.14.0-dev.keycloak.1`,
Keycloak `26.8.2` and a private CA. The owner and two employees signed in,
and an employee completed a built-in test task.

## Register the Workspace client

In Keycloak, open the realm and create an OpenID Connect client with these
settings. Use the actual Workspace origin when setting the redirect URI.

| Keycloak setting | Value |
| --- | --- |
| Client ID | `runverge-workspace` |
| Client authentication | On |
| Standard flow | On |
| Direct access grants, implicit flow and service accounts | Off |
| Valid redirect URIs | One exact HTTPS callback, such as `https://workspace.example.test:8443/auth/oidc/callback` |
| PKCE method | `S256` |
| Client authenticator | Client ID and Secret |

The [client template](../deploy/keycloak/runverge-client.json) carries these
settings without a secret. To create the client with an authenticated Keycloak
Admin CLI, copy the template, replace its callback and run the command below.

```sh
kcadm.sh create clients -r "$KEYCLOAK_REALM" -f "$CLIENT_FILE"
```

Copy the generated secret from **Credentials** into the private `client-secret`
file. Follow [the organization setup guide](ORGANIZATION-COMPOSE.md#set-up-the-provider-and-private-files)
to set `issuer`, `client_id`, `public_origin` and `redirect_uri` in
`oidc.json`. Use `client_secret_basic`. For a private CA, install its
certificate as `idp-ca.pem` and reference it in `root_ca_file`.
[Keycloak Server Administration Guide](https://www.keycloak.org/docs/26.8.2/server_admin/)

## Enroll the owner and employees

Get each person's stable OIDC `sub` for this client. With Keycloak's default
subject mapping, use the user ID from the realm. For a customized subject
mapper, use the exact subject it issues to RunVerge. An authenticated Admin CLI
can look up the default user ID by an exact username.

```sh
kcadm.sh get users -r "$KEYCLOAK_REALM" -q "username=$OWNER_USERNAME" -q exact=true --fields id,username
```

Follow [Enroll the first owner](ORGANIZATION-COMPOSE.md#enroll-the-first-owner)
and pass the owner's ID as `--subject` to `link-identity`. Verify that the
owner can sign in before requiring the issuer under **Security**.

For a new employee, sign in as that owner and open **Members → Add member**.
Choose **Corporate account**, enter the employee's exact Keycloak user ID and
select their role. With a custom subject mapper, enter the exact subject
issued to RunVerge instead. After saving, give the employee the Workspace
address so they can sign in with Keycloak. The member list and access history
show the name and role you assigned. The trusted-host command remains available
for connecting an existing local member.

## Let Keycloak end Workspace sessions

1. In the private RunVerge `oidc.json`, set `"backchannel_logout": true`.
2. In the Keycloak client, turn **Front channel logout** off. Set **Backchannel
   logout URL** to your exact Workspace HTTPS origin followed by
   `/auth/oidc/backchannel-logout`. Keep **Backchannel logout session
   required** on. Keycloak must be able to reach the URL and verify its TLS
   certificate. For a private CA, add that CA to Keycloak's truststore.
3. Apply the database migrations and restart the RunVerge API using your
   Compose deployment settings. Employees with an older unbound session sign
   in again once. Verify delivery by signing a test user out in Keycloak and
   checking that the user's open Workspace session needs sign-in again.

RunVerge verifies the signature, issuer, audience and session ID of the
notification before closing the corresponding browser session. A single
Keycloak session can cover multiple Workspace tabs. The configured issuer
must advertise back-channel logout with a session ID.

On Linux arm64, RunVerge `0.14.0-dev.keycloak.2` and Keycloak `26.8.2`
closed two existing sessions for one employee, including a rotated browser
session. Another employee and the owner kept access. The same result held
after restarting the RunVerge API.

[Keycloak logout settings](https://www.keycloak.org/docs/26.8.2/server_admin/#_oidc-logout)
[OpenID Connect Back-Channel Logout](https://openid.net/specs/openid-connect-backchannel-1_0.html)

## Offboard an employee

In Keycloak, disable the user to prevent new corporate sign-ins and sign out
all of that user's sessions from the **Sessions** tab. An authenticated
Keycloak administrator can perform the sign-out using the Admin CLI.

```sh
kcadm.sh create "users/$KEYCLOAK_USER_ID/logout" -r "$KEYCLOAK_REALM"
```

To remove the employee's membership, open **Members** in RunVerge and turn
off **Allow access to this organization**. This also blocks subsequent
organization requests from all of the employee's browser sessions if
notification delivery is unavailable. Use the same RunVerge action for
deployments with back-channel logout turned off.
[Keycloak Admin API](https://www.keycloak.org/docs-api/26.8.2/rest-api/index.html)
