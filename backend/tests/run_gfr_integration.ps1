# Run from any directory using PowerShell while Docker Desktop is running.
# A fresh, uniquely named Compose project is removed at the end of the run.
# -Demo runs backend/scripts/demo_walkthrough.py (prints every database feature step by step) instead of the tests.
# -Roads loads db/roads/hsinchu_roads.sql before the seed, so route planning (SD-003) and re-planning
#   (RT-003, RT-007) run on real roads. Build the file first: python db/roads/osm_to_pgrouting.py
param([switch]$Demo, [switch]$Roads)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$project = 'adb-gfr-test-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
$compose = @('-p', $project, '--env-file', '.env.example', '-f', 'docker-compose.yml')
$overrides = @{
    APP_ENV = 'development'
    APP_TIMEZONE = 'Asia/Taipei'
    APP_DB_HOST = 'postgres'
    APP_DB_PORT = '5432'
    APP_DB_USER = 'healthcare'
    APP_DB_NAME = 'healthcare_gfr_test'
    APP_DB_PASSWORD = 'gfr-local-postgres-only'
    APP_DB_SSLMODE = 'disable'
    POSTGRES_DB = 'healthcare_gfr_test'
    POSTGRES_USER = 'healthcare'
    POSTGRES_PASSWORD = 'gfr-local-postgres-only'
    NEO4J_PASSWORD = 'gfr-local-neo4j-only'
    NEO4J_QUERY_API_URL = 'http://neo4j:7474'
    JWT_SECRET = 'gfr-local-test-secret-this-is-not-used-elsewhere'
    POSTGRES_HOST_PORT = '127.0.0.1:0'
    NEO4J_HTTP_HOST_PORT = '127.0.0.1:0'
    NEO4J_BOLT_HOST_PORT = '127.0.0.1:0'
    BACKEND_HOST_PORT = '127.0.0.1:0'
    MAILPIT_HOST_PORT = '127.0.0.1:0'
    SMTP_HOST = 'mailpit'
}
$previous = @{}
function Invoke-TestCompose {
    & docker compose @compose @args
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed with exit code $LASTEXITCODE"
    }
}
Push-Location $root
try {
    foreach ($key in $overrides.Keys) {
        $previous[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
        [Environment]::SetEnvironmentVariable($key, $overrides[$key], 'Process')
    }
    Invoke-TestCompose up -d --build backend mailpit
    if ($Roads) {
        if (-not (Test-Path 'db/roads/hsinchu_roads.sql')) { throw 'db/roads/hsinchu_roads.sql is missing; run db/roads/osm_to_pgrouting.py first' }
        Invoke-TestCompose cp db/roads/hsinchu_roads.sql postgres:/tmp/gfr_roads.sql
        Invoke-TestCompose exec -T postgres psql -q -U healthcare -d healthcare_gfr_test -v ON_ERROR_STOP=1 -f /tmp/gfr_roads.sql
    }
    Invoke-TestCompose cp db/seed/seed_synthetic.sql postgres:/tmp/gfr_seed.sql
    Invoke-TestCompose exec -T postgres psql -q -U healthcare -d healthcare_gfr_test -v ON_ERROR_STOP=1 -f /tmp/gfr_seed.sql
    if ($Demo) {
        Invoke-TestCompose exec -T backend python scripts/demo_walkthrough.py
    } else {
        Invoke-TestCompose exec -T -e RUN_GFR_INTEGRATION=1 backend python -m pytest -p no:cacheprovider
    }
}
finally {
    try {
        Invoke-TestCompose down --volumes
    }
    finally {
        foreach ($key in $previous.Keys) {
            [Environment]::SetEnvironmentVariable($key, $previous[$key], 'Process')
        }
        Pop-Location
    }
}
