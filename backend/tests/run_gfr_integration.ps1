# Runs the GFR suite (backend/tests/test_gfr_integration.py) on throwaway local databases.
# Run from any directory with PowerShell while Docker Desktop is running:
#   powershell -File backend/tests/run_gfr_integration.ps1 [-Roads] [-Demo]
# A uniquely named Compose project gets its own test-db (PostgreSQL), test-neo4j and Mailpit, all kept
# in memory; the seed db/seed/seed_synthetic.sql is loaded, the suite runs, and everything is removed.
# The online databases are never contacted: the settings come from .env.example, not .env.
# -Roads loads db/roads/hsinchu_roads.sql before the seed, so route planning (SD-003) and re-planning
#   (RT-003, RT-007) run on real roads. Build the file first: python db/roads/osm_to_pgrouting.py
# -Demo runs backend/scripts/demo_walkthrough.py (prints every database feature step by step) instead.
param([switch]$Demo, [switch]$Roads)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$project = 'adb-gfr-test-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
$compose = @('-p', $project, '--env-file', '.env.example', '-f', 'docker-compose.yml', '--profile', 'test', '--profile', 'mail')
# The tests container's settings (compose.yml's `tests` service adds TEST_POSTGRES_URI, the app role on test-db).
$run = @(
    '-e', 'RUN_GFR_INTEGRATION=1',
    '-e', 'TEST_NEO4J_URI=bolt://test-neo4j:7687',
    '-e', 'TEST_NEO4J_PASSWORD=test-only-neo4j',
    '-e', 'SMTP_HOST=mailpit'
)
$overrides = @{ MAILPIT_HOST_PORT = '127.0.0.1:0' }   # no clash with a Mailpit already on :8025
$previous = @{}
function Invoke-TestCompose {
    $ErrorActionPreference = 'Continue'   # Docker writes its progress to stderr; the exit code decides
    & docker compose @compose @args
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose $($args -join ' ') failed with exit code $LASTEXITCODE"
    }
}
Push-Location $root
try {
    foreach ($key in $overrides.Keys) {
        $previous[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
        [Environment]::SetEnvironmentVariable($key, $overrides[$key], 'Process')
    }
    if ($Roads -and -not (Test-Path 'db/roads/hsinchu_roads.sql')) {
        throw 'db/roads/hsinchu_roads.sql is missing; run python db/roads/osm_to_pgrouting.py first'
    }
    Invoke-TestCompose build backend
    Invoke-TestCompose up -d --wait test-db test-neo4j mailpit
    Invoke-TestCompose exec -T test-neo4j cypher-shell -u neo4j -p test-only-neo4j --fail-fast -f /init/graph_schema.cypher
    if ($Roads) {
        Invoke-TestCompose cp db/roads/hsinchu_roads.sql test-db:/tmp/gfr_roads.sql
        Invoke-TestCompose exec -T test-db psql -q -U healthcare -d healthcare -v ON_ERROR_STOP=1 -f /tmp/gfr_roads.sql
    }
    Invoke-TestCompose cp db/seed/seed_synthetic.sql test-db:/tmp/gfr_seed.sql
    Invoke-TestCompose exec -T test-db psql -q -U healthcare -d healthcare -v ON_ERROR_STOP=1 -f /tmp/gfr_seed.sql
    if ($Demo) {
        Invoke-TestCompose run --rm @run --entrypoint python `
            -e POSTGRES_URI=postgresql://healthcare_app:test-only-app@test-db:5432/healthcare?sslmode=disable `
            -e NEO4J_URI=bolt://test-neo4j:7687 -e NEO4J_PASSWORD=test-only-neo4j -e NEO4J_DATABASE=neo4j `
            -e JWT_SECRET=gfr-local-test-secret-this-is-not-used-elsewhere `
            tests scripts/demo_walkthrough.py
    } else {
        Invoke-TestCompose run --rm @run tests -p no:cacheprovider tests/test_gfr_integration.py
    }
}
finally {
    try {
        Invoke-TestCompose down --volumes --remove-orphans
    }
    finally {
        foreach ($key in $previous.Keys) {
            [Environment]::SetEnvironmentVariable($key, $previous[$key], 'Process')
        }
        Pop-Location
    }
}
