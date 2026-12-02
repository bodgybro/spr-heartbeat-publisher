# Protected SPR updater monitoring

`GET /monitor/status` requires `Authorization: Bearer <SPR_MONITOR_READ_KEY>`.
Configure this as a new Cloudflare Worker secret of at least 32 characters, different from SPR_COMMAND_KEY. Do not commit either key or place them in URLs, browser-side code or automation prompts. The existing status and command endpoints are unchanged.

The authenticated Railway heartbeat accepts a new optional `monitor` object:

- sharepoint_auth: authenticated | sign_in_required | unknown
- auth_checked_at: Unix seconds from the last actual SharePoint authentication check
- last_authenticated_at: Unix seconds from last successful actual check
- last_successful_automatic_update: Unix seconds of the last completely successful scheduled update (not manual)
- failed_download_count: nonnegative count for the last update, or null if not measured
- indexing_error_count: nonnegative count for the last update, or null if not measured

The Railway status module must populate and persist these values using real outcomes; do not infer auth from idle, heartbeat, or a cached download. Send monitor on every heartbeat. Missing fields remain unknown/null. A heartbeat older than 15 minutes or auth check older than 12 hours cannot establish current authentication. Last reported status remains available for historical context, not current status. Scheduled times are calculated from the currently established Sydney timetable, not a live read of scheduler configuration.

## Deployment gates

1. Wire the above payload into the live Railway v1 status module (currently installed on the private /data volume); preserve existing scheduler, startup and browser profile. Inspect the module source before modifying it.
2. Run module syntax checks and tests. Check signed-in and sign-in-required states, missing/invalid timestamps, restart persistence, and update/indexing failures. Do not force SharePoint sign-out for a test.
3. Configure a separate read-only Worker secret. Deploy the branch after review. Verify that the private endpoint returns 401 without/with invalid credentials and 200 with the read-only key. Verify that that key cannot authorize command actions. Verify the existing public status endpoint and control functions are unchanged.
4. Provide the hourly monitoring job with an approved secure credential mechanism and an HTTP execution path; verify it can read the protected endpoint. Notify on actual sign-in-required state, and distinguish stale/unavailable data from auth failure. Do not replace the existing alert until this is proven.
5. Record live version and check normal scheduled updates. Roll back the Worker and Railway module changes if regression occurs.

No credentials, roster data, raw messages or paths are exposed by this new endpoint. This branch is prepared only; not a live deployment.
