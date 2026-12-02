# Pin to a maintained minor release for reproducibility in this lab.
# Update both Region A and B together after validating the minor upgrade.
FROM postgres:18.7-bookworm

COPY deploy/postgres/node-entrypoint.sh /usr/local/bin/dr-node-entrypoint.sh
COPY deploy/postgres/reseed-entrypoint.sh /usr/local/bin/dr-reseed-entrypoint.sh
COPY deploy/postgres/rewind-entrypoint.sh /usr/local/bin/dr-rewind-entrypoint.sh
RUN mkdir -p /etc/postgresql && chmod 0755 /usr/local/bin/dr-node-entrypoint.sh /usr/local/bin/dr-reseed-entrypoint.sh /usr/local/bin/dr-rewind-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/dr-node-entrypoint.sh"]
