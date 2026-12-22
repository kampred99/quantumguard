// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {PQAccountTree} from "../contracts/PQAccountTree.sol";
import {WOTSHelper} from "./PQAccount.t.sol";

interface VmTree {
    function prank(address msgSender) external;
}

contract PQAccountTreeTest is WOTSHelper {
    VmTree constant vm = VmTree(address(uint160(uint256(keccak256("hevm cheat code")))));

    uint8 constant H = 2; // 4 leaves for the test; production uses 4..8
    PQAccountTree account;

    // batch 1 (4 keys)
    bytes32[4] seeds1;
    bytes[4] pubs1;
    bytes32[4] hashes1;
    // batch 2 first key
    bytes32 seed2;
    bytes pub2;
    bytes32 hash2;

    bytes32[4] leaves1;
    bytes32 root1;
    bytes32[4] leaves2;
    bytes32 root2;
    bytes32 root3;

    function setUp() public {
        for (uint256 i = 0; i < 4; i++) {
            seeds1[i] = keccak256(abi.encodePacked("tree key", i));
            (pubs1[i], hashes1[i]) = keygen(seeds1[i]);
            leaves1[i] = hashes1[i];
        }
        seed2 = keccak256("tree key batch 2");
        (pub2, hash2) = keygen(seed2);
        leaves2[0] = hash2;
        for (uint256 i = 1; i < 4; i++) leaves2[i] = keccak256(abi.encodePacked("dummy", i));

        root1 = _root(leaves1);
        root2 = _root(leaves2);
        root3 = keccak256("batch 3 root");
        account = new PQAccountTree(root1, root2, H, address(0xBEEF));
    }

    function _root(bytes32[4] memory l) internal pure returns (bytes32) {
        bytes32 a = keccak256(abi.encodePacked(l[0], l[1]));
        bytes32 b = keccak256(abi.encodePacked(l[2], l[3]));
        return keccak256(abi.encodePacked(a, b));
    }

    function _proof(bytes32[4] memory l, uint256 idx) internal pure returns (bytes32[] memory p) {
        p = new bytes32[](2);
        if (idx % 2 == 0) p[0] = l[idx + 1]; else p[0] = l[idx - 1];
        if (idx < 2) p[1] = keccak256(abi.encodePacked(l[2], l[3]));
        else p[1] = keccak256(abi.encodePacked(l[0], l[1]));
    }

    function _sig(bytes32 seed, address target, uint256 n, uint256 deadline, uint256 idx, bytes32 newRoot)
        internal
        view
        returns (bytes memory)
    {
        bytes32 d = account.actionDigest(target, 0, "", n, deadline, idx, newRoot);
        return sign(seed, d);
    }

    function testUsesAllLeavesAndRotatesRoot() public {
        uint256 deadline = block.timestamp + 1000;
        for (uint256 i = 0; i < 4; i++) {
            bytes32 newRoot = i == 3 ? root3 : bytes32(0);
            account.execute(
                address(0xdEaD), 0, "", i, deadline, i,
                _sig(seeds1[i], address(0xdEaD), i, deadline, i, newRoot),
                pubs1[i], _proof(leaves1, i), newRoot
            );
        }
        require(account.currentRoot() == root2, "root did not rotate");
        require(account.nextRoot() == root3, "next root not committed");
        require(account.leafIndex() == 0, "leaf index reset");
        require(account.nonce() == 4, "nonce");

        // first leaf of the next batch works
        bytes memory sig = _sig(seed2, address(0xdEaD), 4, deadline, 0, bytes32(0));
        account.execute(address(0xdEaD), 0, "", 4, deadline, 0, sig, pub2, _proof(leaves2, 0), bytes32(0));
        require(account.leafIndex() == 1, "next batch leaf");
    }

    function testWrongProofReverts() public {
        uint256 deadline = block.timestamp + 1000;
        bytes32[] memory bad = _proof(leaves1, 0);
        bad[0] = keccak256("wrong sibling");
        bytes memory sig = _sig(seeds1[0], address(0xdEaD), 0, deadline, 0, bytes32(0));
        try account.execute(address(0xdEaD), 0, "", 0, deadline, 0, sig, pubs1[0], bad, bytes32(0)) {
            revert("bad proof accepted");
        } catch (bytes memory reason) {
            require(bytes4(reason) == PQAccountTree.BadProof.selector, "wrong error");
        }
    }

    function testWrongIndexReverts() public {
        uint256 deadline = block.timestamp + 1000;
        bytes memory sig = _sig(seeds1[0], address(0xdEaD), 0, deadline, 0, bytes32(0));
        try account.execute(address(0xdEaD), 0, "", 0, deadline, 1, sig, pubs1[0], _proof(leaves1, 1), bytes32(0)) {
            revert("wrong index accepted");
        } catch (bytes memory reason) {
            require(bytes4(reason) == PQAccountTree.BadIndex.selector, "wrong error");
        }
    }

    function testNewNextRootRules() public {
        uint256 deadline = block.timestamp + 1000;
        bytes memory sig = _sig(seeds1[0], address(0xdEaD), 0, deadline, 0, root3);
        try account.execute(address(0xdEaD), 0, "", 0, deadline, 0, sig, pubs1[0], _proof(leaves1, 0), root3) {
            revert("early next root accepted");
        } catch (bytes memory reason) {
            require(bytes4(reason) == PQAccountTree.NextRootNotSet.selector, "wrong error");
        }
    }

    function testExpiredReverts() public {
        uint256 deadline = block.timestamp - 1;
        bytes memory sig = _sig(seeds1[0], address(0xdEaD), 0, deadline, 0, bytes32(0));
        try account.execute(address(0xdEaD), 0, "", 0, deadline, 0, sig, pubs1[0], _proof(leaves1, 0), bytes32(0)) {
            revert("expired accepted");
        } catch (bytes memory reason) {
            require(bytes4(reason) == PQAccountTree.Expired.selector, "wrong error");
        }
    }

    function testLockAndAdmin() public {
        vm.prank(address(0xBEEF));
        account.lock();
        require(account.locked(), "locked");
    }
}
