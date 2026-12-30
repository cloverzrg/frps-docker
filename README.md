# frps-docker
<a href="https://hub.docker.com/r/cloverzrg/frps-docker/tags?page=1&ordering=last_updated"><img src="https://img.shields.io/github/v/tag/cloverzrg/frps-docker?label=version&style=flat-square" alt="Latest Version"></a>
  <a href="https://hub.docker.com/r/cloverzrg/frps-docker/"><img src="https://img.shields.io/docker/stars/cloverzrg/frps-docker.svg?style=flat-square&logo=docker" alt="Docker Stars"></a>
  <a href="https://hub.docker.com/r/cloverzrg/frps-docker/"><img src="https://img.shields.io/docker/pulls/cloverzrg/frps-docker.svg?style=flat-square&logo=docker" alt="Docker Pulls"></a>
 
 ## Build Status: 
  [![Build Status](https://drone.jeongen.com/api/badges/cloverzrg/frps-docker/status.svg)](https://drone.jeongen.com/cloverzrg/frps-docker)


## Dockerfile. 
https://github.com/cloverzrg/frps-docker


## USAGE
#### 1. use host network
`docker run -d --name frp-server --net=host -v /var/docker/frps/conf/frps.ini:/conf/frps.ini --restart=always cloverzrg/frps-docker`

#### 2. expose port
`docker run -d --name frp-server -p <HOST_PORT>:<CONTAINER_PORT> -v <ABSOLUTE_PATH>/conf:/conf --restart=always cloverzrg/frps-docker`

## EXAMPLE
```
# vi /root/conf/frps.ini
[common]
bind_port = 7700
token = aNolEYwREgOD
vhost_http_port = 8080
vhost_https_port = 8443

dashboard_port = 7500
dashboard_user = admin
dashboard_pwd = aNolEYwREgOF1


tcp_mux = true
max_pool_count = 10
```

```
docker run -d --name frp-server -p 7700:7700 -p 8080:8080 -p 7500:7500 -v /root/conf:/conf --restart=always cloverzrg/frps-docker
```

```
# frpc.ini
[common]
server_addr = xxx.xxx.xxx.xxx
server_port = 7700
token = aNolEYwREgOD

[xx-admin-web]
type = http
local_port = 80
use_encryption = true
use_compression = true
custom_domains = xx.example.com
http_user = admin
http_pwd = bauJUnGEhuRn
```

## Automatic release sync (Drone Cron)

The `sync-frp-release` pipeline checks the latest **stable** upstream GitHub
release. For example, upstream `v0.73.0` becomes downstream tag `0.73.0`.
If the same or a higher numeric version already exists, it does nothing. It
never force-pushes a tag, backfills old releases, or publishes Docker images
itself. A new tag on the checked-out master commit triggers the existing Drone
tag build for both frps and frpc on all three architectures.

Master branch builds publish the `:master` image instead of overwriting
`:latest`. The tag build still publishes the version and `:latest` aliases.

### One-time setup

1. Merge the release-sync changes into `master`. To preview before enabling
   the schedule, run `python3 scripts/sync_release.py` (Git and Python 3.11+
   are required; this is read-only and needs no token).
2. Create a [fine-grained GitHub personal access token](https://github.com/settings/personal-access-tokens/new)
   owned by `cloverzrg`, with repository access restricted to `frps-docker`
   and repository permission **Contents: Read and write**. Set an expiration
   and rotate it before expiry. No other write permissions are needed.
3. In the Drone repository's **Settings → Secrets**, add
   `release-sync-token` with the token value. Do not enable it for pull
   requests; never commit or print the token.
4. In **Settings → Cron Jobs**, create a job named `sync-release`, set branch
   to `master` and schedule to `@hourly` (or `0 0 * * * *`). Alternatively,
   using the configured Drone CLI:

   ```sh
   drone cron add --branch master cloverzrg/frps-docker sync-release @hourly
   ```

   The scheduler runs in hourly batches; it is not an immediate release hook.
   The first run can publish the current upstream release if it is newer.
5. Confirm the cron log reports a new Git tag (or skips an existing version).
   For a new tag, verify that Drone starts the separate tag build and that
   both versioned Docker images and their `:latest` aliases are published.
   If the build fails after the tag was created, restart that tag build in
   Drone; the cron intentionally does not delete or recreate existing tags.

Delete/disable the cron job to stop synchronization; revoke the token when
no longer needed. The manual tag-push workflow continues to work.

Run offline tests with `python3 -m unittest discover -s scripts -v`.
See [Drone Cron](https://docs.drone.io/cron/) for scheduler details.
