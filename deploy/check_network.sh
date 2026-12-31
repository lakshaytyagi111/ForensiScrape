#!/bin/bash
# Fails if one of the named services can connect to the internet:  bash deploy/check_network.sh backend db
# The stack must be running. Contacts only github.com, and only with a connection that sends nothing.
#
# With OWN_TTL=64 the test also raises the reach of its own packets, as an attacker inside the container could.
set -euo pipefail

connect='
import socket, sys
s = socket.socket()
s.settimeout(8)
if int(sys.argv[2]):
    s.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, int(sys.argv[2]))
s.connect((sys.argv[1], 443))'

address=$(docker run --rm forensiscrape-backend python -c 'import socket; print(socket.gethostbyname("github.com"))')
docker run --rm forensiscrape-backend python -c "$connect" "$address" 0  # else the refusals below would prove nothing
for service in "$@"; do
    container=$(docker compose ps -q "$service")
    test -n "$container"
    for target in "$address" github.com; do
        if answer=$(docker run --rm --network "container:$container" forensiscrape-backend \
                python -c "$connect" "$target" "${OWN_TTL:-0}" 2>&1); then
            echo "FAIL $service reached $target"
            exit 1
        fi
        # Only a refused connection counts, not a test that could not run
        grep -E '^(OSError|TimeoutError|socket\.gaierror|ConnectionRefusedError)' <<< "$answer" > /dev/null || { echo "$answer"; exit 1; }
        echo "ok   $service cannot reach $target: $(tail -n 1 <<< "$answer")"
    done
done
