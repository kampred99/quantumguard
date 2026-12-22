// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {WOTSVerifier} from "./WOTSVerifier.sol";

/**
 * @title PQAccountTree
 * @notice Draft multi-key extension: each batch commits a Merkle root of
 *         2^height WOTS public keys and uses one leaf per action. After the
 *         last leaf the pre-committed nextRoot becomes current and newNextRoot
 *         is committed. Not deployed or audited.
 */
contract PQAccountTree {
    using WOTSVerifier for bytes32;

    uint8 public immutable height;
    uint256 public immutable leaves;
    address public immutable admin;
    bytes32 public currentRoot;
    bytes32 public nextRoot;
    uint256 public nonce;
    uint256 public leafIndex;
    bool public locked;

    event ActionExecuted(address indexed target, uint256 value, bytes data, uint256 nonce, uint256 leafIndex);
    event RootRotated(bytes32 newCurrentRoot, bytes32 newNextRoot);

    error NotAdmin();
    error AccountLocked();
    error BadSignature();
    error BadNonce();
    error BadIndex();
    error BadProof();
    error BadHeight();
    error NextRootNotSet();
    error TargetReverted();
    error Expired();

    constructor(bytes32 root, bytes32 nextRoot_, uint8 height_, address admin_) {
        if (root == bytes32(0) || nextRoot_ == bytes32(0)) revert NextRootNotSet();
        if (height_ == 0 || height_ > 8) revert BadHeight();
        currentRoot = root;
        nextRoot = nextRoot_;
        height = height_;
        leaves = uint256(1) << height_;
        admin = admin_;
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
        } else if (newNextRoot != bytes32(0)) {
            revert NextRootNotSet();
        }

        bytes32 node = keccak256(publicKey);
        for (uint256 h = 0; h < height; h++) {
            if ((idx >> h) & 1 == 0) {
                node = keccak256(abi.encodePacked(node, proof[h]));
            } else {
                node = keccak256(abi.encodePacked(proof[h], node));
            }
        }
        if (node != currentRoot) revert BadProof();

        bytes32 digest = actionDigest(target, value, data, n, deadline, idx, newNextRoot);
        if (!WOTSVerifier.verify(digest, signature, publicKey)) revert BadSignature();

        nonce = n + 1;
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
                block.chainid,
                address(this),
                target,
                value,
                keccak256(data),
                n,
                deadline,
                idx,
                currentRoot,
                newNextRoot
            )
        );
    }

    function lock() external {
        if (msg.sender != admin) revert NotAdmin();
        locked = true;
    }

    receive() external payable {}
}
