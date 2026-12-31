// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
import "@openzeppelin/contracts/access/AccessControl.sol";
import "@openzeppelin/contracts/utils/Pausable.sol";

/// @title STRIVE InterventionRegistry
/// @notice Tamper-evident log of agent-planned interventions and of hashed risk-score snapshots.
///         No personal data and no individual risk score is stored or emitted: students are referenced by salted
///         pseudonymous identifiers, plans (type, rationale, score) and outcomes by salted hashes of off-chain records.
///         Snapshots are anchored by the Risk Analyst key, which is separate from the key that requests awards.
contract InterventionRegistry is AccessControl, Pausable {
    bytes32 public constant AGENT_ROLE   = keccak256("AGENT_ROLE");
    bytes32 public constant ANALYST_ROLE = keccak256("ANALYST_ROLE");
    bytes32 public constant ADVISOR_ROLE = keccak256("ADVISOR_ROLE");

    enum Status { Planned, Acknowledged, InProgress, Completed, Declined, Escalated }

    struct Intervention {
        bytes32 pseudoId;      // salted hash of student identifier
        bytes32 planHash;      // salted hash of the off-chain plan (type, risk score, rationale, evidence)
        bytes32 outcomeHash;   // hash of the off-chain outcome note
        uint32  snapshotId;    // risk snapshot (and therefore model version) the plan is based on
        Status  status;
        uint64  createdAt;
        uint64  updatedAt;
    }
    struct Snapshot { bytes32 merkleRoot; bytes32 modelVersion; uint32 count; uint64 timestamp; }

    Intervention[] private _items;
    Snapshot[] public snapshots;

    event InterventionLogged(uint256 indexed id, bytes32 indexed pseudoId, bytes32 planHash, uint32 indexed snapshotId);
    event InterventionStatus(uint256 indexed id, Status status, bytes32 outcomeHash, address indexed by);
    event RiskSnapshotAnchored(uint256 indexed id, bytes32 merkleRoot, bytes32 modelVersion, uint32 count);

    constructor(address admin) { _grantRole(DEFAULT_ADMIN_ROLE, admin); }

    function logIntervention(bytes32 pseudoId, bytes32 planHash, uint32 snapshotId)
        external onlyRole(AGENT_ROLE) whenNotPaused returns (uint256 id)
    {
        id = _log(pseudoId, planHash, snapshotId);
    }

    function logBatch(bytes32[] calldata pseudoIds, bytes32[] calldata planHashes, uint32 snapshotId)
        external onlyRole(AGENT_ROLE) whenNotPaused returns (uint256 firstId)
    {
        uint256 n = pseudoIds.length;
        require(n > 0 && planHashes.length == n, "length mismatch");
        firstId = _items.length;
        for (uint256 i; i < n; ++i) _log(pseudoIds[i], planHashes[i], snapshotId);
    }

    function _log(bytes32 pseudoId, bytes32 planHash, uint32 snapshotId) internal returns (uint256 id) {
        require(snapshotId < snapshots.length, "unknown snapshot");
        id = _items.length;
        _items.push(Intervention(pseudoId, planHash, bytes32(0), snapshotId, Status.Planned,
                                 uint64(block.timestamp), uint64(block.timestamp)));
        emit InterventionLogged(id, pseudoId, planHash, snapshotId);
    }

    /// @notice Human advisors (or the agent, for escalation) record status transitions.
    function updateStatus(uint256 id, Status status, bytes32 outcomeHash) external whenNotPaused {
        require(hasRole(ADVISOR_ROLE, msg.sender) || (hasRole(AGENT_ROLE, msg.sender) && status == Status.Escalated), "not authorised");
        Intervention storage it = _items[id];
        require(it.status != Status.Completed && it.status != Status.Declined, "closed");
        // forward-only: Planned < Acknowledged < InProgress < Completed; Declined and Escalated reachable from any open state
        require(status > it.status || (it.status == Status.Escalated && status != Status.Planned && status != Status.Escalated), "invalid transition");
        it.status = status; it.outcomeHash = outcomeHash; it.updatedAt = uint64(block.timestamp);
        emit InterventionStatus(id, status, outcomeHash, msg.sender);
    }

    function anchorRiskSnapshot(bytes32 merkleRoot, bytes32 modelVersion, uint32 count)
        external onlyRole(ANALYST_ROLE) whenNotPaused returns (uint256 id)
    {
        id = snapshots.length;
        snapshots.push(Snapshot(merkleRoot, modelVersion, count, uint64(block.timestamp)));
        emit RiskSnapshotAnchored(id, merkleRoot, modelVersion, count);
    }

    function getIntervention(uint256 id) external view returns (Intervention memory) { return _items[id]; }
    function snapshotRoot(uint256 id) external view returns (bytes32 root, uint64 anchoredAt) {
        Snapshot storage s = snapshots[id]; return (s.merkleRoot, s.timestamp);
    }
    function totalInterventions() external view returns (uint256) { return _items.length; }
    function pause() external onlyRole(DEFAULT_ADMIN_ROLE) { _pause(); }
    function unpause() external onlyRole(DEFAULT_ADMIN_ROLE) { _unpause(); }
}
