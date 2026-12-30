// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {WOTS16Verifier} from "./WOTS16Verifier.sol";

/**
 * @title PQAccount4337
 * @notice Draft ERC-4337 adapter for PQAccountFinal. validateUserOp verifies
 *         a w=16 WOTS signature over userOpHash + action digest fields, checks
 *         the Merkle leaf proof and rotates the key; EntryPoint then calls
 *         execute4337 in the same userOp. Not deployed or audited.
 */
contract PQAccount4337 {
    using WOTS16Verifier for bytes32;

    struct PackedUserOperation {
        address sender;
        uint256 nonce;
        bytes initCode;
        bytes callData;
        bytes32 accountGasLimits;
        uint256 preVerificationGas;
        bytes32 gasFees;
        bytes paymasterAndData;
        bytes signature;
    }

    uint8 public immutable height;
    uint256 public immutable leaves;
    address public immutable entryPoint;
    address public immutable admin;
    bytes32 public currentRoot;
    bytes32 public nextRoot;
    uint256 public leafIndex;
    uint256 public nonce;
    bytes32 public approvedHash;
    address public approvedTarget;
    uint256 public approvedValue;
    bytes32 public approvedDataHash;

    event UserOpValidated(bytes32 indexed userOpHash, uint256 leafIndex, uint256 nonce);
    event RootRotated(bytes32 newCurrentRoot, bytes32 newNextRoot);
    event ActionExecuted(address indexed target, uint256 value, bytes data, bytes32 indexed userOpHash);

    error NotEntryPoint();
    error NotAdmin();
    error Expired();
    error BadIndex();
    error BadProof();
    error BadSignature();
    error BadNonce();
    error BadSender();
    error NextRootNotSet();
    error BadHeight();
    error NoApproval();
    error TargetReverted();
    error FundingFailed();

    constructor(bytes32 root, bytes32 nextRoot_, uint8 height_, address entryPoint_, address admin_) {
        if (root == bytes32(0) || nextRoot_ == bytes32(0)) revert NextRootNotSet();
        if (height_ == 0 || height_ > 8) revert BadHeight();
        currentRoot = root;
        nextRoot = nextRoot_;
        height = height_;
        leaves = uint256(1) << height_;
        entryPoint = entryPoint_;
        admin = admin_;
    }

    function validateUserOp(PackedUserOperation calldata op, bytes32 userOpHash, uint256 missingAccountFunds)
        external
        returns (uint256 validationData)
    {
        if (msg.sender != entryPoint) revert NotEntryPoint();
        if (op.sender != address(this)) revert BadSender();
        if (op.nonce != nonce) revert BadNonce();
        if (op.callData.length < 4 || bytes4(op.callData[:4]) != this.execute4337.selector) revert BadProof();
        (address target, uint256 value, bytes memory data) =
            abi.decode(op.callData[4:], (address, uint256, bytes));
        (uint256 deadline, uint256 idx, bytes32 newNextRoot, bytes memory sig, bytes memory pub, bytes32[] memory proof) =
            abi.decode(op.signature, (uint256, uint256, bytes32, bytes, bytes, bytes32[]));

        if (block.timestamp > deadline) revert Expired();
        if (idx != leafIndex || idx >= leaves) revert BadIndex();
        if (proof.length != height) revert BadProof();
        if (idx == leaves - 1) {
            if (newNextRoot == bytes32(0)) revert NextRootNotSet();
        } else if (newNextRoot != bytes32(0)) revert NextRootNotSet();

        bytes32 node = keccak256(pub);
        for (uint256 h = 0; h < height; h++) {
            node = ((idx >> h) & 1 == 0)
                ? keccak256(abi.encodePacked(node, proof[h]))
                : keccak256(abi.encodePacked(proof[h], node));
        }
        if (node != currentRoot) revert BadProof();

        bytes32 digest = userOpDigest(userOpHash, deadline, idx, newNextRoot);
        if (!WOTS16Verifier.verify(digest, sig, pub)) revert BadSignature();

        nonce += 1;
        if (idx == leaves - 1) {
            currentRoot = nextRoot;
            nextRoot = newNextRoot;
            leafIndex = 0;
            emit RootRotated(currentRoot, nextRoot);
        } else {
            leafIndex = idx + 1;
        }
        approvedHash = userOpHash;
        approvedTarget = target;
        approvedValue = value;
        approvedDataHash = keccak256(data);
        emit UserOpValidated(userOpHash, idx, nonce);

        if (missingAccountFunds > 0 && address(this).balance >= missingAccountFunds) {
            (bool ok,) = entryPoint.call{value: missingAccountFunds}("");
            if (!ok) revert FundingFailed();
        }
        return 0;
    }

    function execute4337(address target, uint256 value, bytes calldata data) external {
        if (msg.sender != entryPoint) revert NotEntryPoint();
        if (approvedHash == bytes32(0)) revert NoApproval();
        if (target != approvedTarget || value != approvedValue || keccak256(data) != approvedDataHash) revert NoApproval();
        bytes32 h = approvedHash;
        approvedHash = bytes32(0);
        approvedTarget = address(0);
        approvedValue = 0;
        approvedDataHash = bytes32(0);
        (bool ok,) = target.call{value: value}(data);
        if (!ok) revert TargetReverted();
        emit ActionExecuted(target, value, data, h);
    }

    function userOpDigest(bytes32 userOpHash, uint256 deadline, uint256 idx, bytes32 newNextRoot)
        public
        view
        returns (bytes32)
    {
        return keccak256(
            abi.encode(block.chainid, address(this), userOpHash, deadline, idx, currentRoot, newNextRoot)
        );
    }

    function lock() external {
        if (msg.sender != admin) revert NotAdmin();
        // freeze: set leafIndex past leaves so no further validation passes
        leafIndex = leaves;
        approvedHash = bytes32(0);
        approvedTarget = address(0);
        approvedValue = 0;
        approvedDataHash = bytes32(0);
    }

    receive() external payable {}
}
