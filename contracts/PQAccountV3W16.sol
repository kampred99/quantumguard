// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {WOTS16Verifier} from "./WOTS16Verifier.sol";

/**
 * @title PQAccountV3W16
 * @notice Draft w=16 variant of PQAccountV3 (deadline, admin, guardian recovery).
 *         Signature and public key are 2144 bytes. Not deployed or audited.
 *
 * Changes over v2:
 *  - every signature carries a deadline, bound into actionDigest
 *  - admin (freeze-only) is an explicit constructor argument and may be zero
 *    (no freeze role), so deployment does not tie admin to msg.sender forever
 *  - clear error Expired()
 *  - guardian recovery: two guardians propose/approve new key hashes, which
 *    take effect after recoveryDelay unless the current key executes first
 */
contract PQAccountV3W16 {
    using WOTS16Verifier for bytes32;

    address public immutable admin;
    address public immutable guardian1;
    address public immutable guardian2;
    uint256 public immutable recoveryDelay;
    bytes32 public currentKeyHash;
    bytes32 public nextKeyHash;
    uint256 public nonce;
    bool public locked;
    bytes32 public recoveryCurrentHash;
    bytes32 public recoveryNextHash;
    uint256 public recoveryProposedAt;
    bool public recoveryGuardian1;
    bool public recoveryGuardian2;

    event ActionExecuted(address indexed target, uint256 value, bytes data, uint256 nonce);
    event KeyRotated(bytes32 newCurrentHash, bytes32 newNextHash);
    event RecoveryProposed(bytes32 currentHash, bytes32 nextHash, address indexed guardian);
    event RecoveryApproved(address indexed guardian);
    event RecoveryExecuted(bytes32 currentHash, bytes32 nextHash);
    event RecoveryCancelled();

    error NotAdmin();
    error AccountLocked();
    error BadSignature();
    error BadNonce();
    error TargetReverted();
    error NextKeyNotSet();
    error Expired();
    error NotGuardian();
    error BadGuardians();
    error NoRecovery();
    error TooEarly();

    constructor(
        bytes32 currentHash,
        bytes32 nextHash,
        address admin_,
        address guardian1_,
        address guardian2_,
        uint256 recoveryDelay_
    ) {
        if (currentHash == bytes32(0) || nextHash == bytes32(0)) revert NextKeyNotSet();
        if (guardian1_ == address(0) || guardian2_ == address(0) || guardian1_ == guardian2_) revert BadGuardians();
        if (recoveryDelay_ == 0) revert TooEarly();
        admin = admin_;
        guardian1 = guardian1_;
        guardian2 = guardian2_;
        recoveryDelay = recoveryDelay_;
        currentKeyHash = currentHash;
        nextKeyHash = nextHash;
    }

    function execute(
        address target,
        uint256 value,
        bytes calldata data,
        uint256 n,
        uint256 deadline,
        bytes calldata signature,
        bytes calldata publicKey,
        bytes32 newNextHash
    ) external {
        if (locked) revert AccountLocked();
        if (block.timestamp > deadline) revert Expired();
        if (n != nonce) revert BadNonce();
        if (newNextHash == bytes32(0)) revert NextKeyNotSet();
        if (keccak256(publicKey) != currentKeyHash) revert BadSignature();

        bytes32 digest = actionDigest(target, value, data, n, deadline, newNextHash);
        if (!WOTS16Verifier.verify(digest, signature, publicKey)) revert BadSignature();

        currentKeyHash = nextKeyHash;
        nextKeyHash = newNextHash;
        nonce = n + 1;
        if (recoveryProposedAt != 0) {
            _clearRecovery();
            emit RecoveryCancelled();
        }

        emit KeyRotated(currentKeyHash, newNextHash);

        (bool ok,) = target.call{value: value}(data);
        if (!ok) revert TargetReverted();

        emit ActionExecuted(target, value, data, n);
    }

    function actionDigest(
        address target,
        uint256 value,
        bytes calldata data,
        uint256 n,
        uint256 deadline,
        bytes32 newNextHash
    ) public view returns (bytes32) {
        return keccak256(
            abi.encode(
                block.chainid,
                address(this),
                target,
                value,
                keccak256(data),
                n,
                deadline,
                newNextHash
            )
        );
    }

    function proposeRecovery(bytes32 newCurrentHash, bytes32 newNextHash) external {
        if (msg.sender != guardian1 && msg.sender != guardian2) revert NotGuardian();
        if (newCurrentHash == bytes32(0) || newNextHash == bytes32(0)) revert NextKeyNotSet();
        recoveryCurrentHash = newCurrentHash;
        recoveryNextHash = newNextHash;
        recoveryProposedAt = block.timestamp;
        if (msg.sender == guardian1) recoveryGuardian1 = true; else recoveryGuardian2 = true;
        emit RecoveryProposed(newCurrentHash, newNextHash, msg.sender);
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
        currentKeyHash = recoveryCurrentHash;
        nextKeyHash = recoveryNextHash;
        emit RecoveryExecuted(recoveryCurrentHash, recoveryNextHash);
        _clearRecovery();
    }

    function _clearRecovery() internal {
        recoveryCurrentHash = bytes32(0);
        recoveryNextHash = bytes32(0);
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
