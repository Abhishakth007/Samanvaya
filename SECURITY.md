# Security

## Reporting

Use the repository's private vulnerability-reporting channel if enabled, or contact its maintainers privately. Do not disclose credentials, private supplier records or an unpatched vulnerability in a public issue. No response-time or production security certification is implied.

## Current scope

Application access requires verified email through Identity Platform. Each account owns an isolated workspace and can grant buyer or supplier access to a specific user ID. Firestore browser access is denied by the supplied rules. Supplier documents are private. Keep local preview mode restricted to loopback. Validate project policies, quotas, data residency, recovery procedures and retention before handling sensitive business records.

## Implementation requirements

- Verify identity tokens and check workspace membership and supplier permissions on every business operation.
- Keep uploaded files private. Validate file type and size, scope each file to its workspace, and treat extracted content as untrusted input.
- Use workload identities or local Application Default Credentials. Do not commit keys, tokens, credentials or environment files.
- Validate tool arguments in application code. Models cannot change authorization context or perform approval writes.
- Bind approvals to the exact proposed action, expiry and current source versions. Apply transactional checks and idempotency before a consequential action.
- Log operational identifiers and timings without tokens, private document content, raw audio or private model reasoning.
- Bound model sessions, retries, concurrency and request sizes. Budget alerts alone do not cap consumption.
- Review changes to deployment configuration and dependencies. Required status checks and branch protection must be configured in the repository host; workflow files do not enable those protections themselves.

Internal handbooks, local operational notes and archived material are excluded through `.gitignore`. Ignore rules do not remove previously published Git history. Any discovered credential exposure requires rotation in addition to repository cleanup.
