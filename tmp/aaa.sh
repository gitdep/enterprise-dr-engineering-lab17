cd ~/Downloads/enterprise-dr-engineering-lab17

mkdir -p /tmp/p7x-v081

unzip -oq \
  ~/Downloads/enterprise-dr-engineering-lab-phase7-v0.8.1-cross-layer.zip \
  -d /tmp/p7x-v081

SRC=/tmp/p7x-v081/enterprise-dr-engineering-lab

cp "$SRC/scripts/phase7/consume-integrated.sh" scripts/phase7/
cp "$SRC/tests/test_phase7_orchestrator.py" tests/
cp "$SRC/pyproject.toml" .
cp "$SRC/CHANGELOG.md" .
cp "$SRC/README.md" .
cp "$SRC/docs/phase7/README.md" docs/phase7/
