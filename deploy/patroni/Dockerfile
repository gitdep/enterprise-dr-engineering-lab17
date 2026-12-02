FROM postgres:18.7-bookworm

ARG PATRONI_VERSION=4.1.5
ENV VIRTUAL_ENV=/opt/patroni-venv
ENV PATH="/opt/patroni-venv/bin:/usr/lib/postgresql/18/bin:${PATH}"
ENV MALLOC_ARENA_MAX=1
ENV PG_MALLOC_ARENA_MAX=

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv gettext-base curl ca-certificates \
    && python3 -m venv "${VIRTUAL_ENV}" \
    && "${VIRTUAL_ENV}/bin/pip" install --no-cache-dir --upgrade pip \
    && "${VIRTUAL_ENV}/bin/pip" install --no-cache-dir "patroni[etcd3,psycopg3]==${PATRONI_VERSION}" \
    && rm -rf /var/lib/apt/lists/*

COPY deploy/patroni/config/patroni.yml.tmpl /etc/patroni/patroni.yml.tmpl
COPY deploy/patroni/config/pg_hba.conf /etc/patroni/pg_hba.conf
COPY deploy/patroni/sql/post-bootstrap.sh /usr/local/bin/dr-post-bootstrap.sh
COPY deploy/patroni/sql/post-bootstrap.sql /opt/dr-lab/post-bootstrap.sql
COPY deploy/postgres/init/02-ledger-schema.sql /opt/dr-lab/02-ledger-schema.sql
COPY deploy/postgres/sql/ /opt/dr-lab/sql/
COPY deploy/patroni/entrypoint.sh /usr/local/bin/dr-patroni-entrypoint.sh
RUN chmod 0755 /usr/local/bin/dr-post-bootstrap.sh /usr/local/bin/dr-patroni-entrypoint.sh \
    && mkdir -p /var/lib/postgresql/18/docker /run/patroni \
    && chown -R postgres:postgres /var/lib/postgresql /run/patroni /etc/patroni

USER postgres
ENTRYPOINT ["/usr/local/bin/dr-patroni-entrypoint.sh"]
CMD ["patroni", "/run/patroni/patroni.yml"]
