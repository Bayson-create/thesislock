# Threat model

ThesisLock is a local, single-user program. It holds unpublished work and perhaps an API key in its environment.

| Threat | Defence | Test |
|---|---|---|
| Another website sends requests to the local server | Changing requests need an own header that forces a CORS preflight, and `Origin` must match `Host`. No CORS headers are sent | `test_foreign_origin_is_refused` |
| DNS rebinding | `Host` must be a loopback name or one given with `--allow-host` | `test_foreign_host_is_refused` |
| Script injected through thesis text | React escapes all text, the editor shows plain text, and the content security policy allows scripts only from the server itself | `test_security_headers` |
| Zip that writes outside the project | Files are never unpacked to disk. Absolute paths, drive letters, `..` and control characters refuse the whole archive | `test_zip_slip_refuses_the_whole_archive` |
| Zip bomb | Limits on archive size, number of files, bytes read per file and in total, whatever the header claims | `test_archive_limits` |
| Client that skips the lock | The server runs the lock again on accept | `test_changed_facts_can_never_be_accepted` |
| Instructions hidden in the thesis or in a model answer | The model can only propose text. It has no tools, and its proposal passes the lock and needs a click | `test_model_edit_goes_through_the_lock` |
| Leaked key | Read from the environment only, left out of `repr`, never stored. Error answers of the provider are reduced to their status | `test_model_errors_do_not_leak` |

## Network

Nothing leaves the machine unless you ask for it:

- **Crossref**, when you press the DOI button: titles of cited entries without a DOI.
- **Your model endpoint**, when you ask for a rewrite or a review: the passage with context, or the open file.

There is no telemetry and no update check.

## Out of scope

- **Several users.** There is no login. Do not expose the port. With Docker, publish it on `127.0.0.1` only.
- **Other programs of the same user.** They can read the database file. It is not encrypted.
- **The model endpoint.** `THESISLOCK_BASE_URL` is trusted because only the person who starts the program can set it.
- Styles need `'unsafe-inline'` in the policy because the editor creates its styles at run time.
