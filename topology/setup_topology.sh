#!/bin/bash
set -e		# immediate exit flag	

echo "Cleaning up any old topology:-"
for ns in client1 client2 r1 r2 relay observer; do
    ip netns del "$ns" 2>/dev/null || true		# delete previous config - suppressing error msgs if doesn't exisst - prevents set -e from aborting
done

echo "Creating 6 namespaces:-"
for ns in client1 client2 r1 r2 relay observer; do
    ip netns add "$ns"		# allocating a new namespace
    ip netns exec "$ns" ip link set lo up	#runs command inside namespace - turns localhost on 
done

echo "Creating 5 veth pairs:-"		# virtual ethernet
ip link add veth-c1 type veth peer name veth-r1a1	# c1 -> r1 port a1
ip link add veth-c2 type veth peer name veth-r1a2
ip link add veth-r1b type veth peer name veth-r2b
ip link add veth-relay type veth peer name veth-r2r
ip link add veth-obs type veth peer name veth-r2c

echo "Moving interfaces into namespaces:-"	# to put it inside respective vm/namespace
ip link set veth-c1 netns client1	# plug in
ip link set veth-c2 netns client2
ip link set veth-r1a1 netns r1
ip link set veth-r1a2 netns r1
ip link set veth-r1b netns r1
ip link set veth-r2b netns r2
ip link set veth-relay netns relay
ip link set veth-r2r netns r2
ip link set veth-obs netns observer
ip link set veth-r2c netns r2

echo "Building bridge in r1 for client subnet:-"
ip netns exec r1 ip link add br0 type bridge		# creating switch
ip netns exec r1 ip link set veth-r1a1 master br0	# plug c1 cable into switch
ip netns exec r1 ip link set veth-r1a2 master br0
ip netns exec r1 ip link set br0 up			# switch on
ip netns exec r1 ip link set veth-r1a1 up		# client ports on
ip netns exec r1 ip link set veth-r1a2 up
ip netns exec r1 ip addr add 10.0.1.1/24 dev br0	# gateway

echo "Assigning IP addresses:-"
ip netns exec client1 ip addr add 10.0.1.2/24 dev veth-c1
ip netns exec client2 ip addr add 10.0.1.3/24 dev veth-c2
ip netns exec r1 ip addr add 10.0.2.1/30 dev veth-r1b		# only 2 hosts 
ip netns exec r2 ip addr add 10.0.2.2/30 dev veth-r2b
ip netns exec r2 ip addr add 10.0.3.1/24 dev veth-r2r		# relay ka gateway
ip netns exec relay ip addr add 10.0.3.2/24 dev veth-relay
ip netns exec r2 ip addr add 10.0.4.1/24 dev veth-r2c		# observer ka gateway
ip netns exec observer ip addr add 10.0.4.2/24 dev veth-obs

echo "Bringing all interfaces up:-"
ip netns exec client1 ip link set veth-c1 up
ip netns exec client2 ip link set veth-c2 up
ip netns exec r1 ip link set veth-r1b up
ip netns exec r2 ip link set veth-r2b up
ip netns exec r2 ip link set veth-r2r up
ip netns exec r2 ip link set veth-r2c up
ip netns exec relay ip link set veth-relay up
ip netns exec observer ip link set veth-obs up

echo "Enabling IP forwarding on routers:-"
ip netns exec r1 sysctl -w net.ipv4.ip_forward=1	# modifying kernel param to enable forwarding
ip netns exec r2 sysctl -w net.ipv4.ip_forward=1

echo "Configuring routes:-"	# adding in routing tables
ip netns exec client1 ip route add default via 10.0.1.1		# bridge
ip netns exec client2 ip route add default via 10.0.1.1
ip netns exec r1 ip route add 10.0.3.0/24 via 10.0.2.2		# r2
ip netns exec r1 ip route add 10.0.4.0/24 via 10.0.2.2
ip netns exec r2 ip route add 10.0.1.0/24 via 10.0.2.1		# r1
ip netns exec relay ip route add default via 10.0.3.1		# r2 (gateway)
ip netns exec observer ip route add default via 10.0.4.1

echo ""
echo "  Complete Topology Setup:-"
echo "  Clients:  10.0.1.0/24  (client1=.2 client2=.3 r1=.1)"
echo "  Backbone: 10.0.2.0/30  (r1=.1 r2=.2)"
echo "  Relay:    10.0.3.0/24  (relay=.2 r2=.1)"
echo "  Observer: 10.0.4.0/24  (observer=.2 r2=.1)"

