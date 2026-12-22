// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {WOTSVerifier} from "./WOTSVerifier.sol";

/**
 * @title PQAccountV3
 * @notice Draft successor to PQAccount. Not deployed or audited.
 *
 * Changes over v2:
 *  - every signature carries a deadline, bound into actionDigest
 *  - admin (freeze-only) is an explicit constructor argument and may be zero
 *    (no freeze role), so deployment does not tie admin to msg.sender forever
 *  - clear error Expired()
 */
contract PQAccountV3 {
    using WOTSVerifier for bytes32;

    address public immutable admin;
    bytes32 public currentKeyHash;
    bytes32 public nextKeyHash;
    uint256 public nonce;
    bool public locked;

    event ActionExecuted(address indexed target, uint256 value, bytes data, uint256 nonce);
    event KeyRotated(bytes32 newCurrentHash, bytes32 newNextHash);

    error NotAdmin();
    error AccountLocked();
    error BadSignature();
    error BadNonce();
    error TargetReverted();
    error NextKeyNotSet();
    error Expired();

    constructor(bytes32 currentHash, bytes32 nextHash, address admin_) {
        if (currentHash == bytes32(0) || nextHash == bytes32(0)) revert NextKeyNotSet();
        admin = admin_;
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
        if (!WOTSVerifier.verify(digest, signature, publicKey)) revert BadSignature();

        currentKeyHash = nextKeyHash;
        nextKeyHash = newNextHash;
        nonce = n + 1;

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

    function lock() external {
        if (msg.sender != admin) revert NotAdmin();
        locked = true;
    }

    receive() external payable {}
}
