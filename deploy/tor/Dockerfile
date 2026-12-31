FROM debian:trixie-20261218-slim@sha256:faa19aad47c2bab02ff384beff2e98af8a452d6a089015a639b502e123d48979

# The user first, with a fixed number: the package would pick one, and after an update the saved data could belong to another
RUN groupadd --system --gid 10002 debian-tor \
    && useradd --system --uid 10002 --gid debian-tor --home-dir /var/lib/tor --shell /usr/sbin/nologin debian-tor \
    && apt-get update \
    && apt-get install -y --no-install-recommends tor \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -o debian-tor -g debian-tor -m 0700 /var/lib/tor

COPY torrc /etc/tor/torrc
USER debian-tor
CMD ["tor", "-f", "/etc/tor/torrc"]
