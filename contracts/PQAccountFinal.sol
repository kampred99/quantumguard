// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {WOTS16Verifier} from "./WOTS16Verifier.sol";

/**
 * @title PQAccountFinal
 * @notice Consolidated v3 draft: w=16 WOTS, Merkle tree of one-time keys,
 *         deadline-bound digest, explicit admin and 2-guardian timelocked
 *         recovery. Deployed on QMS Testnet 2 as a draft; not audited.
 */
contract PQAccountFinal {
    using WOTS16Verifier for bytes32;

    uint8 public immutable height;
    uint256 public immutable leaves;
    address public immutable admin;
    address public immutable guardian1;
    address public immutable guardian2;
    uint256 public immutable recoveryDelay;

    bytes32 public currentRoot;
    bytes32 public nextRoot;
    uint256 public nonce;
    uint256 public leafIndex;
    bool public locked;

    bytes32 public recoveryCurrentRoot;
    bytes32 public recoveryNextRoot;
    uint256 public recoveryProposedAt;
    bool public recoveryGuardian1;
    bool public recoveryGuardian2;

    event ActionExecuted(address indexed target, uint256 value, bytes data, uint256 nonce, uint256 leafIndex);
    event RootRotated(bytes32 newCurrentRoot, bytes32 newNextRoot);
    event RecoveryProposed(bytes32 currentRoot, bytes32 nextRoot, address indexed guardian);
    event RecoveryApproved(address indexed guardian);
    event RecoveryExecuted(bytes32 currentRoot, bytes32 nextRoot);
    event RecoveryCancelled();

    error NotAdmin();
    error NotGuardian();
    error BadGuardians();
    error BadHeight();
    error AccountLocked();
    error Expired();
    error BadNonce();
    error BadIndex();
    error BadProof();
    error BadSignature();
    error NextRootNotSet();
    error NoRecovery();
    error TooEarly();
    error TargetReverted();

    constructor(
        bytes32 root,
        bytes32 nextRoot_,
        uint8 height_,
        address admin_,
        address guardian1_,
        address guardian2_,
        uint256 recoveryDelay_
    ) {
        if (root == bytes32(0) || nextRoot_ == bytes32(0)) revert NextRootNotSet();
        if (height_ == 0 || height_ > 8) revert BadHeight();
        if (guardian1_ == address(0) || guardian2_ == address(0) || guardian1_ == guardian2_) revert BadGuardians();
        if (recoveryDelay_ == 0) revert TooEarly();
        currentRoot = root;
        nextRoot = nextRoot_;
        height = height_;
        leaves = uint256(1) << height_;
        admin = admin_;
        guardian1 = guardian1_;
        guardian2 = guardian2_;
        recoveryDelay = recoveryDelay_;
    }

    function execute(
        address target,
        uint256 value,
        bytes calldata data,
        uint256 n,
        uint256 deadline,
        uint256 idx,
        bytes calldata signature,
        bytes calldata publicKey,
        bytes32[] calldata proof,
        bytes32 newNextRoot
    ) external {
        if (locked) revert AccountLocked();
        if (block.timestamp > deadline) revert Expired();
        if (n != nonce) revert BadNonce();
        if (idx != leafIndex || idx >= leaves) revert BadIndex();
        if (proof.length != height) revert BadProof();
        if (idx == leaves - 1) {
            if (newNextRoot == bytes32(0)) revert NextRootNotSet();
        } else if (newNextRoot != bytes32(0)) revert NextRootNotSet();

        bytes32 node = _rootFor(idx, keccak256(publicKey), proof);
        if (node != currentRoot) revert BadProof();

        bytes32 digest = actionDigest(target, value, data, n, deadline, idx, newNextRoot);
        if (!WOTS16Verifier.verify(digest, signature, publicKey)) revert BadSignature();

        nonce = n + 1;
        if (recoveryProposedAt != 0) {
            _clearRecovery();
            emit RecoveryCancelled();
        }
        if (idx == leaves - 1) {
            currentRoot = nextRoot;
            nextRoot = newNextRoot;
            leafIndex = 0;
            emit RootRotated(currentRoot, nextRoot);
        } else {
            leafIndex = idx + 1;
        }

        (bool ok,) = target.call{value: value}(data);
        if (!ok) revert TargetReverted();
        emit ActionExecuted(target, value, data, n, idx);
    }

    function _rootFor(uint256 idx, bytes32 leaf, bytes32[] calldata proof) internal view returns (bytes32 node) {
        node = leaf;
        for (uint256 h = 0; h < height; h++) {
            if ((idx >> h) & 1 == 0) node = keccak256(abi.encodePacked(node, proof[h]));
            else node = keccak256(abi.encodePacked(proof[h], node));
        }
    }

    function actionDigest(
        address target,
        uint256 value,
        bytes calldata data,
        uint256 n,
        uint256 deadline,
        uint256 idx,
        bytes32 newNextRoot
    ) public view returns (bytes32) {
        return keccak256(
            abi.encode(
                block.chainid, address(this), target, value, keccak256(data),
                n, deadline, idx, currentRoot, newNextRoot
            )
        );
    }

    function proposeRecovery(bytes32 newCurrentRoot, bytes32 newNextRoot) external {
        if (msg.sender != guardian1 && msg.sender != guardian2) revert NotGuardian();
        if (newCurrentRoot == bytes32(0) || newNextRoot == bytes32(0)) revert NextRootNotSet();
        recoveryCurrentRoot = newCurrentRoot;
        recoveryNextRoot = newNextRoot;
        recoveryProposedAt = block.timestamp;
        recoveryGuardian1 = (msg.sender == guardian1);
        recoveryGuardian2 = (msg.sender == guardian2);
        emit RecoveryProposed(newCurrentRoot, newNextRoot, msg.sender);
    }

    function approveRecovery() external {
        if (msg.sender != guardian1 && msg.sender != guardian2) revert NotGuardian();
        if (recoveryProposedAt == 0) revert NoRecovery();
        if (msg.sender == guardian1) recoveryGuardian1 = true; else recoveryGuardian2 = true;
        emit RecoveryApproved(msg.sender);
    }

    function executeRecovery() external {
        if (recoveryProposedAt == 0 || !recoveryGuardian1 || !recoveryGuardian2) revert NoRecovery();
        if (block.timestamp < recoveryProposedAt + recoveryDelay) revert TooEarly();
        if (locked) revert AccountLocked();
        currentRoot = recoveryCurrentRoot;
        nextRoot = recoveryNextRoot;
        leafIndex = 0;
        emit RecoveryExecuted(currentRoot, nextRoot);
        _clearRecovery();
    }

    function _clearRecovery() internal {
        recoveryCurrentRoot = bytes32(0);
        recoveryNextRoot = bytes32(0);
        recoveryProposedAt = 0;
        recoveryGuardian1 = false;
        recoveryGuardian2 = false;
    }

    function lock() external {
        if (msg.sender != admin) revert NotAdmin();
        locked = true;
    }

    receive() external payable {}
}
