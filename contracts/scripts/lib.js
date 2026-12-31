// Shared helpers: salted Merkle snapshots of risk bands and EIP-712 engagement attestations.
const { ethers } = require("ethers");
const id = (s) => ethers.keccak256(ethers.toUtf8Bytes(s));
const coder = ethers.AbiCoder.defaultAbiCoder();
const BANDS = [7000, 6000, 0];                                   // published risk bands
const band = (riskBps) => BANDS.find((b) => riskBps >= b);
const leaf = (pid, b, salt) => ethers.keccak256(ethers.keccak256(coder.encode(["bytes32", "uint16", "bytes32"], [pid, b, salt])));
const pair = (a, b) => ethers.keccak256(BigInt(a) < BigInt(b) ? a + b.slice(2) : b + a.slice(2));
class Snapshot {                                                 // entries: [{pid, band}]
  constructor(entries, seed = "s") {
    this.e = new Map(); const l0 = entries.map((x, i) => { const salt = id(seed + "|" + x.pid); const l = leaf(x.pid, x.band, salt); this.e.set(x.pid, { ...x, salt, i }); return l; });
    this.levels = [l0]; while (this.levels.at(-1).length > 1) { const l = this.levels.at(-1), n = []; for (let i = 0; i < l.length; i += 2) n.push(i + 1 < l.length ? pair(l[i], l[i + 1]) : l[i]); this.levels.push(n); }
  }
  get root() { return this.levels.at(-1)[0]; }
  claim(pid, snapshotId = 0) { const x = this.e.get(pid); let i = x.i; const proof = []; for (const l of this.levels.slice(0, -1)) { const s = i ^ 1; if (s < l.length) proof.push(l[s]); i >>= 1; } return { snapshotId, riskBandBps: x.band, salt: x.salt, proof }; }
}
const TYPES = { Engagement: [{ name: "programmeId", type: "uint32" }, { name: "pseudoId", type: "bytes32" }, { name: "thresholdBps", type: "uint16" }, { name: "expiry", type: "uint64" }] };
async function attest(signer, vaultAddr, chainId, programmeId, pseudoId, thresholdBps, expiry) {
  const signature = await signer.signTypedData({ name: "STRIVE SupportFundVault", version: "2", chainId, verifyingContract: vaultAddr }, TYPES, { programmeId, pseudoId, thresholdBps, expiry });
  return { expiry, signature };
}
const NOENG = { expiry: 0, signature: "0x" };
module.exports = { id, Snapshot, attest, NOENG, band, leaf, BANDS };
