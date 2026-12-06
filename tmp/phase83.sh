
cd ~/Downloads/enterprise-dr-engineering-lab17

echo "===== CONTROLLER TESTS ====="
sed -n '1,320p' tests/test_phase7_controller.py

echo
echo "===== ORCHESTRATOR TESTS ====="
sed -n '1,360p' tests/test_phase7_orchestrator.py

echo
echo "===== KAFKA TOPICS ====="
cat deploy/kafka/app/topics.py

echo
echo "===== INTEGRATED CONSUMER ====="
sed -n '1,300p' scripts/phase7/consume-integrated.sh

echo
echo "===== KAFKA DIRECTION SWITCH ====="
sed -n '1,260p' scripts/phase7/set-kafka-direction.sh

