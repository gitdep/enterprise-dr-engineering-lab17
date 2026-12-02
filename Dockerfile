FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
ENV DR_LAB_HOME=/var/lib/dr-lab
VOLUME ["/var/lib/dr-lab"]
ENTRYPOINT ["dr-lab"]
CMD ["status"]
