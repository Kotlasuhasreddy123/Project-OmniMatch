# Network boundary for the production template

This is an unvalidated deployment template for synthetic data, not approval for real patient information or a claim of production readiness. Before use, verify the TLS certificate, encrypted storage and backups, access control, security settings, dependencies and recovery plan independently.

The template publishes only the TLS proxy on network interfaces. Backend port 8000, frontend port 3000 and Qdrant port 6333 are bound to the host's loopback interface, while the proxy reaches the services over Docker's internal network. Local processes on the host can still reach loopback ports; secure the host and its Docker socket. Configure the host firewall and external infrastructure separately.

The frontend is built with an empty `NEXT_PUBLIC_API_URL`, so browser API requests use the same HTTPS origin and pass through the proxy. Run Compose with `--env-file backend/.env`: `WORKOS_CLIENT_ID` and `WORKOS_ORGANIZATION_ID` are public identifiers embedded into the frontend at build time. Changing them requires rebuilding the frontend. Never put a WorkOS API key or other secret in a `NEXT_PUBLIC_` variable. Configure the application's permitted HTTPS origin, host, WorkOS redirects and verified storage separately before starting the template.

The backend does not trust forwarded client headers and disables routine access logs; Nginx also disables routine access logs. Error logs and other operational systems can still contain request metadata, so review their configuration and retention. Since the backend sees the proxy as its client, its per-IP rate limiter is shared by users behind that proxy. Nginx applies its own per-client limit, but a shared and independently tested rate-limiting design is still required for a public multi-user deployment. Do not enable wildcard trusted proxies to work around this.

Verification of the template's configuration does not test external reachability, browser sign-in, certificate validity, storage encryption, rate-limiter fairness or resistance to attacks. Perform those checks in the actual deployment environment before allowing external access.

On December 1, 2026, the Compose configuration checks passed, and the Nginx configuration passed `nginx -t` using a temporary test certificate. A loopback-only local rehearsal using that certificate returned HTTP 200 for the site and health endpoint and HTTP 401 for an unauthenticated inbox request. This did not deploy the production template or validate an externally trusted certificate; it used the existing synthetic-data local services.
