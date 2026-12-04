
cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== PYTHON VERSION ====="
python3 --version

echo
echo "===== PROJECT CONFIGURATION ====="
sed -n '1,240p' pyproject.toml

echo
echo "===== EXISTING PHASE8 HELPERS ====="
for f in phase8.sh phase81.sh; do
  if [ -f "$f" ]; then
    echo "===== $f ====="
    sed -n '1,260p' "$f"
  fi
done

echo
echo "===== TEST DIRECTORY STRUCTURE ====="
find tests -maxdepth 2 -type f -print | sort

echo
echo "===== EXISTING SOURCE STRUCTURE ====="
find scripts -maxdepth 2 -type d -print | sort

echo
echo "===== GITIGNORE ====="
if [ -f .gitignore ]; then
  cat .gitignore
fi

echo
echo "===== PHASE8 DIRECTORY ====="
if [ -d .dr-phase8 ]; then
  find .dr-phase8 -maxdepth 3 -type f -print | sort
else
  echo ".dr-phase8 does not exist"
fi

