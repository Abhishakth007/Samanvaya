# Private upload scanner

Deploy this folder separately from the web API. Use an authenticated Cloud Run service
named `sam-scan`, with a dedicated runtime identity that has no storage or project roles.
Allow the API runtime to invoke this service. Keep the invoker IAM check enabled.

1. Submit this folder with its own `cloudbuild.yaml` as the build configuration.
   The build identity needs read access to the staged source and write access to the
   scanner image repository. The build refreshes signatures and starts ClamAV offline
   to test them before pushing the image.
2. Deploy the successful build's immutable image to the private service. Use port 8080,
   one CPU, 4 GiB of memory, concurrency one and minimum instances zero.
   Configure the startup probe to check `/health` every five seconds for up to four minutes.
3. Set `SCANNER_URL` on the web API to the scanner's Cloud Run status URL.
   Verify an anonymous POST to `/scan` is denied. An authorized test with harmless
   bytes should return a clean verdict and the SHA-256 digest of the same bytes.
4. Rebuild and redeploy daily. Check the loaded signature timestamp in startup logs.
   If a refresh fails, investigate the build before the loaded signatures reach seven
   days old. At that age the scanner blocks uploads until a fresh revision is deployed.

The API authenticates with an audience-bound ID token. Files are sent as raw bytes
and scanned in memory before structural parsing, document analysis or persistent upload.
A missing endpoint, expired database, timeout or inconsistent digest blocks the upload.
A clean result is only one layer of screening. Certificate format checks and supplier
review are separate steps. Neither establishes issuer authentication.
