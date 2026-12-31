// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
import "@openzeppelin/contracts/access/AccessControl.sol";
import "@openzeppelin/contracts/utils/Pausable.sol";
import "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import "@openzeppelin/contracts/utils/cryptography/MerkleProof.sol";
import "@openzeppelin/contracts/utils/cryptography/EIP712.sol";
import "@openzeppelin/contracts/utils/cryptography/ECDSA.sol";

interface ISnapshotRegistry { function snapshotRoot(uint256 id) external view returns (bytes32 root, uint64 anchoredAt); }

/// @title STRIVE SupportFundVault
/// @notice Rule-based, auditable disbursement of scholarships, retention incentives and emergency aid.
///         Eligibility rules are encoded per programme; the AI agent can only *request* awards, and
///         every request is checked on-chain against the published rules. The risk band of a request must be
///         proven against a snapshot anchored by the Risk Analyst key, and the engagement rule must be attested
///         by a signature of the engagement system, so the requesting key alone cannot fabricate inputs. Awards above a threshold
///         require M-of-N human approvals (human-in-the-loop). All state changes emit events.
contract SupportFundVault is AccessControl, Pausable, ReentrancyGuard, EIP712 {
    using SafeERC20 for IERC20;
    bytes32 public constant POLICY_ADMIN_ROLE = keccak256("POLICY_ADMIN_ROLE"); // financial-aid office
    bytes32 public constant AGENT_ROLE        = keccak256("AGENT_ROLE");        // agent oracle account
    bytes32 public constant APPROVER_ROLE     = keccak256("APPROVER_ROLE");     // aid committee members

    bytes32 public constant ATTESTER_ROLE     = keccak256("ATTESTER_ROLE");     // LMS / tutoring system that attests engagement
    bytes32 public constant ENGAGEMENT_TYPEHASH = keccak256("Engagement(uint32 programmeId,bytes32 pseudoId,uint16 thresholdBps,uint64 expiry)");

    IERC20 public immutable token;
    ISnapshotRegistry public immutable registry;
    uint64 public immutable maxSnapshotAge;

    /// @dev riskBandBps is the highest published band reached by the student, not the exact score; salt blinds the leaf
    struct RiskClaim { uint32 snapshotId; uint16 riskBandBps; bytes32 salt; bytes32[] proof; }
    struct EngagementClaim { uint64 expiry; bytes signature; }

    struct Programme {
        uint16  minRiskBps;          // minimum risk score to qualify (needs-based early-warning aid)
        uint16  minEngagementBps;    // minimum engagement with the planned intervention (conditional incentive)
        uint8   approvalsRequired;   // M in M-of-N for awards above autoApproveLimit
        bool    active;
        uint32  cooldown;            // minimum seconds between two awards to the same student
        uint128 awardAmount;         // fixed award per request (token base units)
        uint128 autoApproveLimit;    // awards <= limit are released immediately
        uint128 perStudentCap;       // lifetime cap per student within the programme
        uint128 budget;              // total budget allocated to the programme
        uint128 committed;           // disbursed + pending
        bytes32 rulesHash;           // hash of the human-readable policy document
    }
    struct Student { address wallet; bool registered; }
    enum ReqState { None, Pending, Disbursed, Rejected }
    struct Request {
        uint32  programmeId; ReqState state; uint64 createdAt; uint64 previousAwardAt;
        address wallet;              // payee fixed at request time
        uint128 amount; bytes32 pseudoId; bytes32 evidenceHash;
    }

    mapping(uint32 => Programme) public programmes;
    uint32 public programmeCount;
    mapping(bytes32 => Student) public students;
    mapping(uint32 => mapping(bytes32 => uint128)) public receivedBy;   // programme => student => total
    mapping(uint32 => mapping(bytes32 => uint64))  public lastAwardAt;
    Request[] public requests;
    mapping(uint256 => mapping(address => bool)) public approvedBy;
    mapping(uint256 => address[]) private _approvers;

    event ProgrammeCreated(uint32 indexed id, bytes32 rulesHash, uint128 budget);
    event ProgrammeUpdated(uint32 indexed id, bool active, uint128 budget);
    event StudentRegistered(bytes32 indexed pseudoId, address wallet);
    event FundsDeposited(address indexed from, uint256 amount);
    event AwardRequested(uint256 indexed requestId, uint32 indexed programmeId, bytes32 indexed pseudoId,
                         uint128 amount, uint32 snapshotId, bytes32 evidenceHash, bool autoApproved);
    event AwardApproved(uint256 indexed requestId, address indexed approver, uint256 validApprovals);
    event AwardDisbursed(uint256 indexed requestId, bytes32 indexed pseudoId, address wallet, uint128 amount);
    event AwardRejected(uint256 indexed requestId, address indexed by, bytes32 reasonHash);
    event AppealFiled(bytes32 indexed pseudoId, uint256 indexed requestId, bytes32 reasonHash);

    error NotEligible(string reason);

    constructor(IERC20 token_, ISnapshotRegistry registry_, uint64 maxSnapshotAge_, address admin) EIP712("STRIVE SupportFundVault", "2") {
        token = token_; registry = registry_; maxSnapshotAge = maxSnapshotAge_;
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(POLICY_ADMIN_ROLE, admin);
    }

    // ------------------------------------------------------------------ administration
    function createProgramme(Programme calldata p) external onlyRole(POLICY_ADMIN_ROLE) returns (uint32 id) {
        require(p.awardAmount > 0 && p.perStudentCap >= p.awardAmount, "bad amounts");
        require(p.approvalsRequired > 0 && p.minRiskBps <= 10000 && p.minEngagementBps <= 10000, "bad params");
        id = ++programmeCount;
        Programme storage s = programmes[id];
        s.minRiskBps = p.minRiskBps; s.minEngagementBps = p.minEngagementBps; s.approvalsRequired = p.approvalsRequired;
        s.active = true; s.cooldown = p.cooldown; s.awardAmount = p.awardAmount; s.autoApproveLimit = p.autoApproveLimit;
        s.perStudentCap = p.perStudentCap; s.budget = p.budget; s.rulesHash = p.rulesHash;
        emit ProgrammeCreated(id, p.rulesHash, p.budget);
    }
    function setProgrammeStatus(uint32 id, bool active, uint128 budget) external onlyRole(POLICY_ADMIN_ROLE) {
        Programme storage s = programmes[id];
        require(budget >= s.committed, "budget below committed");
        s.active = active; s.budget = budget;
        emit ProgrammeUpdated(id, active, budget);
    }
    function registerStudent(bytes32 pseudoId, address wallet) external onlyRole(POLICY_ADMIN_ROLE) {
        require(wallet != address(0), "zero wallet");
        students[pseudoId] = Student(wallet, true);
        emit StudentRegistered(pseudoId, wallet);
    }
    function deposit(uint256 amount) external {
        token.safeTransferFrom(msg.sender, address(this), amount);
        emit FundsDeposited(msg.sender, amount);
    }

    // ------------------------------------------------------------------ agent entry point
    /// @notice Called by the agent oracle. Rules are re-checked on-chain; the agent cannot bypass them.
    function requestAward(uint32 programmeId, bytes32 pseudoId, RiskClaim calldata risk, EngagementClaim calldata engagement, bytes32 evidenceHash)
        external onlyRole(AGENT_ROLE) whenNotPaused nonReentrant returns (uint256 requestId)
    {
        Programme storage p = programmes[programmeId];
        if (!p.active) revert NotEligible("programme inactive");
        if (!students[pseudoId].registered) revert NotEligible("unregistered");
        if (risk.riskBandBps < p.minRiskBps) revert NotEligible("risk rule");
        _verifyRisk(pseudoId, risk);
        if (p.minEngagementBps > 0) _verifyEngagement(programmeId, pseudoId, p.minEngagementBps, engagement);
        uint64 last = lastAwardAt[programmeId][pseudoId];
        if (last != 0 && block.timestamp < last + p.cooldown) revert NotEligible("cooldown");
        uint128 amt = p.awardAmount;
        if (receivedBy[programmeId][pseudoId] + amt > p.perStudentCap) revert NotEligible("student cap");
        if (p.committed + amt > p.budget) revert NotEligible("budget");

        p.committed += amt;
        receivedBy[programmeId][pseudoId] += amt;     // reserved immediately to prevent double requests
        lastAwardAt[programmeId][pseudoId] = uint64(block.timestamp);
        requestId = requests.length;
        bool auto_ = amt <= p.autoApproveLimit;
        requests.push(Request(programmeId, ReqState.Pending, uint64(block.timestamp), last, students[pseudoId].wallet, amt, pseudoId, evidenceHash));
        emit AwardRequested(requestId, programmeId, pseudoId, amt, risk.snapshotId, evidenceHash, auto_);
        if (auto_) _disburse(requestId);
    }

    function _verifyRisk(bytes32 pseudoId, RiskClaim calldata c) internal view {
        (bytes32 root, uint64 anchoredAt) = registry.snapshotRoot(c.snapshotId);
        if (block.timestamp > anchoredAt + maxSnapshotAge) revert NotEligible("stale snapshot");
        bytes32 leaf = keccak256(bytes.concat(keccak256(abi.encode(pseudoId, c.riskBandBps, c.salt))));
        if (!MerkleProof.verifyCalldata(c.proof, root, leaf)) revert NotEligible("risk proof");
    }
    function _verifyEngagement(uint32 programmeId, bytes32 pseudoId, uint16 threshold, EngagementClaim calldata c) internal view {
        if (block.timestamp > c.expiry) revert NotEligible("engagement expired");
        bytes32 digest = _hashTypedDataV4(keccak256(abi.encode(ENGAGEMENT_TYPEHASH, programmeId, pseudoId, threshold, c.expiry)));
        (address signer, ECDSA.RecoverError err,) = ECDSA.tryRecoverCalldata(digest, c.signature);
        if (err != ECDSA.RecoverError.NoError || !hasRole(ATTESTER_ROLE, signer)) revert NotEligible("engagement rule");
    }

    // ------------------------------------------------------------------ human-in-the-loop
    function approve(uint256 requestId) external onlyRole(APPROVER_ROLE) whenNotPaused nonReentrant {
        Request storage r = requests[requestId];
        require(r.state == ReqState.Pending, "not pending");
        require(!approvedBy[requestId][msg.sender], "already approved");
        require(!hasRole(AGENT_ROLE, msg.sender), "agent cannot approve");
        approvedBy[requestId][msg.sender] = true;
        _approvers[requestId].push(msg.sender);
        uint256 n = validApprovals(requestId);
        emit AwardApproved(requestId, msg.sender, n);
        if (n >= programmes[r.programmeId].approvalsRequired) _disburse(requestId);
    }
    /// @notice Approvals count only while their author still holds the approver role.
    function validApprovals(uint256 requestId) public view returns (uint256 n) {
        address[] storage a = _approvers[requestId];
        for (uint256 i; i < a.length; ++i) if (hasRole(APPROVER_ROLE, a[i])) ++n;
    }
    function reject(uint256 requestId, bytes32 reasonHash) external onlyRole(APPROVER_ROLE) nonReentrant {
        Request storage r = requests[requestId];
        require(r.state == ReqState.Pending, "not pending");
        r.state = ReqState.Rejected;
        programmes[r.programmeId].committed -= r.amount;
        receivedBy[r.programmeId][r.pseudoId] -= r.amount;
        if (lastAwardAt[r.programmeId][r.pseudoId] == r.createdAt) lastAwardAt[r.programmeId][r.pseudoId] = r.previousAwardAt;
        emit AwardRejected(requestId, msg.sender, reasonHash);
    }
    /// @notice Contestability: the student's registered wallet can file an appeal referencing an off-chain statement.
    function fileAppeal(bytes32 pseudoId, uint256 requestId, bytes32 reasonHash) external {
        require(students[pseudoId].registered && students[pseudoId].wallet == msg.sender, "not student");
        emit AppealFiled(pseudoId, requestId, reasonHash);
    }

    function _disburse(uint256 requestId) internal {
        Request storage r = requests[requestId];
        r.state = ReqState.Disbursed;                       // effects before interaction
        token.safeTransfer(r.wallet, r.amount);
        emit AwardDisbursed(requestId, r.pseudoId, r.wallet, r.amount);
    }

    function totalRequests() external view returns (uint256) { return requests.length; }
    function pause() external onlyRole(DEFAULT_ADMIN_ROLE) { _pause(); }
    function unpause() external onlyRole(DEFAULT_ADMIN_ROLE) { _unpause(); }
}
