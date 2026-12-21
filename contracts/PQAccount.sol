// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {WOTSVerifier} from "./WOTSVerifier.sol";

/**
 * @title PQAccount
 * @notice A post-quantum authorised account for QMS Testnet.
 *
 * Control of the account follows a hash-based (WOTS) one-time key instead of
 * an ECDSA private key. Because WOTS keys are single-use, the contract stores
 * the hash of the *current* public key and rotates to a pre-committed next key
 * on every successful action.
 *
 * Key rotation model:
 *   - owner registers `keccak256(current publicKey)` and
 *     `keccak256(next publicKey)` at deployment. No secret is stored on-chain:
 *     verification only needs the public chain endpoints.
 *   - to act, the owner submits (signature over the action, current pk).
 *   - on success the contract promotes `nextKeyHash` to current and commits
 *     `newNextHash`, which is part of the signed digest so a relayer cannot
 *     swap in a different next key.
 *
 * This is a preview of what QMS describes for v1 ("accounts can be upgraded to
 * PQ signatures"); it runs entirely inside the EVM of v0.1.
 */
contract PQAccount {
    using WOTSVerifier for bytes32;

    /// @notice Address allowed to freeze the account on a key leak (usually the deployer).
    /// @dev Stored in storage (not `immutable`) so deployed bytecode is identical
    ///      across deployments and can be verified against the shared source.
    address public deployer;

    bytes32 public currentKeyHash;
    bytes32 public nextKeyHash;
    uint256 public nonce;
    bool public locked;

    event ActionExecuted(address indexed target, uint256 value, bytes data, uint256 nonce);
    event KeyRotated(bytes32 newCurrentHash, bytes32 newNextHash);

    error NotDeployer();
    error AccountLocked();
    error BadSignature();
    error BadNonce();
    error TargetReverted();
    error NextKeyNotSet();

    constructor(bytes32 currentHash, bytes32 nextHash) {
        if (currentHash == bytes32(0) || nextHash == bytes32(0)) revert NextKeyNotSet();
        deployer = msg.sender;
        currentKeyHash = currentHash;
        nextKeyHash = nextHash;
    }

    /**
     * @notice Execute a call authorised by a WOTS signature.
     * @param target       contract or EOA to call
     * @param value        native QMS to forward
     * @param data         calldata
     * @param n            expected nonce (replay protection)
     * @param signature    1088-byte WOTS signature over the action digest
     * @param publicKey    1088-byte WOTS public key matching currentKeyHash
     * @param newNextHash  keccak256 of the public key for the action after next
     */
    function execute(
        address target,
        uint256 value,
        bytes calldata data,
        uint256 n,
        bytes calldata signature,
        bytes calldata publicKey,
        bytes32 newNextHash
    ) external {
        if (locked) revert AccountLocked();
        if (n != nonce) revert BadNonce();
        if (newNextHash == bytes32(0)) revert NextKeyNotSet();
        if (keccak256(publicKey) != currentKeyHash) revert BadSignature();

        bytes32 digest = actionDigest(target, value, data, n, newNextHash);
        if (!WOTSVerifier.verify(digest, signature, publicKey)) revert BadSignature();

        // One-time key is now burned: rotate before the call so a reentrant
        // target cannot replay the same signature.
        currentKeyHash = nextKeyHash;
        nextKeyHash = newNextHash;
        nonce = n + 1;

        emit KeyRotated(currentKeyHash, newNextHash);

        (bool ok,) = target.call{value: value}(data);
        if (!ok) revert TargetReverted();

        emit ActionExecuted(target, value, data, n);
    }

    /**
     * @notice Canonical digest signed by the WOTS key.
     * @dev Domain-separated by chain id and this account's address, and binds
     *      the next-key commitment so relayers cannot alter it.
     */
    function actionDigest(
        address target,
        uint256 value,
        bytes calldata data,
        uint256 n,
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
                newNextHash
            )
        );
    }

    /// @notice Deployer can freeze the account (e.g. if a one-time key leaked).
    function lock() external {
        if (msg.sender != deployer) revert NotDeployer();
        locked = true;
    }

    receive() external payable {}
}
