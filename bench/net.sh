#!/usr/bin/env bash
# usage: net.sh start BLOCKSECONDS | stop   4-validator QBFT network on localhost, gas price 0
set -e; B=/home/claude/besu/besu-24.12.2/bin/besu; W=/home/claude/besu/net
export BESU_OPTS="-Xmx1200m"
if [ "$1" = stop ]; then kill $(cat $W/proxy.pid 2>/dev/null) 2>/dev/null || true; for i in 1 2 3 4; do [ -f $W/n$i.pid ] && kill $(cat $W/n$i.pid) 2>/dev/null || true; done; sleep 5; exit 0; fi
rm -rf $W; mkdir -p $W; 
node -e '
const {ethers}=require("/home/claude/strive/contracts/node_modules/ethers");const m="test test test test test test test test test test test junk";const alloc={};
for(let i=0;i<220;i++)alloc[ethers.HDNodeWallet.fromPhrase(m,undefined,`m/44\x27/60\x27/0\x27/0/${i}`).address]={balance:"0x200000000000000000000000000"};
require("fs").writeFileSync(process.argv[2],JSON.stringify({genesis:{config:{chainId:1337,berlinBlock:0,londonBlock:0,shanghaiTime:0,cancunTime:0,zeroBaseFee:true,qbft:{blockperiodseconds:+process.argv[1],epochlength:30000,requesttimeoutseconds:+process.argv[1]*2+2}},nonce:"0x0",timestamp:"0x58ee40ba",gasLimit:"0xee6b280",difficulty:"0x1",mixHash:"0x63746963616c2062797a616e74696e65206661756c7420746f6c6572616e6365",coinbase:"0x0000000000000000000000000000000000000000",alloc},blockchain:{nodes:{generate:true,count:4}}}));' $2 $W/cfg.json
$B operator generate-blockchain-config --config-file=$W/cfg.json --to=$W/out --private-key-file-name=key >/dev/null 2>&1
# full mesh over static peers; every directed link passes a TCP proxy that adds a one-way delay of $3 ms
i=0; for d in $W/out/keys/*; do i=$((i+1)); mkdir -p $W/n$i/data; cp $d/key $d/key.pub $W/n$i/data/; done
node /home/claude/besu/delay.js ${3:-0} > $W/proxy.log 2>&1 & echo $! > $W/proxy.pid
for i in 1 2 3 4; do L=""; for j in 1 2 3 4; do [ $i != $j ] && L="$L,\"enode://$(sed s/^0x// $W/n$j/data/key.pub)@127.0.0.1:$((31000+i*10+j))\""; done; echo "[${L:1}]" > $W/n$i/data/static-nodes.json
nohup $B --data-path=$W/n$i/data --genesis-file=$W/out/genesis.json --discovery-enabled=false --p2p-host=127.0.0.1 --p2p-port=$((30302+i)) --rpc-http-enabled --rpc-http-port=$((8600+i)) --rpc-http-api=ETH,NET,QBFT,WEB3,ADMIN,TXPOOL --host-allowlist="*" --min-gas-price=0 --profile=ENTERPRISE --tx-pool=sequenced --tx-pool-max-size=60000 --tx-pool-limit-by-account-percentage=1 --tx-pool-retention-hours=2 --rpc-http-max-active-connections=400 > $W/n$i.log 2>&1 & echo $! > $W/n$i.pid; done
for t in $(seq 60); do sleep 2; n=$(curl -s --noproxy 127.0.0.1 -X POST -H 'content-type: application/json' --data '{"jsonrpc":"2.0","method":"eth_blockNumber","params":[],"id":1}' http://127.0.0.1:8601 | grep -o '0x[0-9a-f]*' || true); [ -n "$n" ] && [ $((n)) -gt 2 ] && echo "up block $((n))" && exit 0; done; tail -5 $W/n1.log; exit 1
