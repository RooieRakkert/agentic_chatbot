# Refresh the corpus and roll back a corpus release

A corpus release fixes which document versions a domain answers from (blueprint §20.3). Until
a domain has a published release, every ingested version answers; after that, only the
versions in the published release do.

## New document version
1. Add the version to `domains/<id>/domain.yaml` (`sources`, with `valid_from`/`valid_until`
   and the `sha256` you checked).
2. `docker compose exec api kp ingest --domain <id>`, read the QA report it names.
3. `docker compose exec api kp embed --domain <id>`.
4. Evaluate: `kp eval --domain <id> --split validation --mode agent --judge`.
5. `kp release create --domain <id> --label <yyyy-mm-dd> --notes "eval <run id>, reviewed by <name>"`
6. `kp release publish --domain <id> --label <yyyy-mm-dd>`.

## Roll back
`kp release rollback --domain <id>` re-publishes the previously published release and retires
the current one. Effective for the next question; no restart needed. `kp release list --domain <id>`
shows what is published.
