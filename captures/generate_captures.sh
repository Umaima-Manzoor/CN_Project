#!/bin/bash
set -e

SUDO_USER=${SUDO_USER:-$USER}
PROJECT_DIR="/home/${SUDO_USER}/CN_Project"
CAPTURES_DIR="${PROJECT_DIR}/captures"
mkdir -p "$CAPTURES_DIR"
rm -f /tmp/*_capture.pcapng "$CAPTURES_DIR"/*.pcap "$CAPTURES_DIR"/*.pcapng

echo "Initializing Network Topology for Captures:-"
bash "${PROJECT_DIR}/topology/setup_topology.sh"
bash "${PROJECT_DIR}/topology/set_delay.sh" 20ms

echo "Capturing Plaintext Traffic (Port 9999):-"
ip netns exec relay python3 "${PROJECT_DIR}/src/exp_server.py" plaintext &	# in bg
SERVER_PID=$!
sleep 1.5

ip netns exec relay tshark -i veth-relay -f "tcp port 9999" -w /tmp/plaintext_capture.pcapng -q &
TSHARK_PID=$!
sleep 1.5

ip netns exec client1 python3 "${PROJECT_DIR}/src/exp_client.py" plaintext 64 5
sleep 1
kill $TSHARK_PID 2>/dev/null || true
kill $SERVER_PID 2>/dev/null || true
sleep 1

echo "Capturing TLS 1.3 Traffic (Port 9998):-"
ip netns exec relay python3 "${PROJECT_DIR}/src/exp_server.py" tls &
SERVER_PID=$!
sleep 1.5

ip netns exec relay tshark -i veth-relay -f "tcp port 9998" -w /tmp/tls_capture.pcapng -q &
TSHARK_PID=$!
sleep 1.5

ip netns exec client1 python3 "${PROJECT_DIR}/src/exp_client.py" tls 64 5
sleep 1
kill $TSHARK_PID 2>/dev/null || true
kill $SERVER_PID 2>/dev/null || true
sleep 1

echo "Capturing E2E Traffic (Port 9997):-"
ip netns exec relay python3 "${PROJECT_DIR}/src/exp_server.py" e2e &
SERVER_PID=$!
sleep 1.5

ip netns exec client2 python3 "${PROJECT_DIR}/src/exp_client.py" e2e 64 5 recipient &
sleep 1.5

ip netns exec relay tshark -i veth-relay -f "tcp port 9997" -w /tmp/e2e_capture.pcapng -q &
TSHARK_PID=$!
sleep 1.5

ip netns exec client1 python3 "${PROJECT_DIR}/src/exp_client.py" e2e 64 5
sleep 1
kill $TSHARK_PID 2>/dev/null || true
kill $SERVER_PID 2>/dev/null || true
sleep 1

# move from /tmp to captures/ and set ownership :-
mv /tmp/plaintext_capture.pcapng "$CAPTURES_DIR/"
mv /tmp/tls_capture.pcapng "$CAPTURES_DIR/"
mv /tmp/e2e_capture.pcapng "$CAPTURES_DIR/"

chown -R "${SUDO_USER}:${SUDO_USER}" "$CAPTURES_DIR"
chmod 666 "$CAPTURES_DIR"/*.pcapng

echo ""
echo "ALL CAPTURES GENERATED SUCCESSFULLY AS .pcapng!"
echo "Files saved in: ${CAPTURES_DIR}"
ls -lh "$CAPTURES_DIR"/*.pcapng

echo ""
echo "Verifying packet counts inside captures:-"
for f in "$CAPTURES_DIR"/*.pcapng; do
    count=$(tshark -r "$f" | wc -l)
    echo "  $(basename "$f"): $count packets captured"
done
