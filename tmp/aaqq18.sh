echo "===== RESEED B FROM A ====="
sed -n '1,220p' scripts/postgres/reseed-b.sh

echo
echo "===== KAFKA DIRECTION SWITCH ====="
sed -n '1,220p' scripts/phase7/set-kafka-direction.sh

echo
echo "===== INTEGRATED CONSUMER ====="
sed -n '1,260p' scripts/phase7/consume-integrated.sh

echo
echo "===== PHASE 7 MAKE TARGETS ====="
sed -n '370,410p' Makefile
