// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {PQAccountFinal} from "../contracts/PQAccountFinal.sol";
import {WOTS16Verifier} from "../contracts/WOTS16Verifier.sol";

interface VmF {
    function prank(address msgSender) external;
    function warp(uint256 newTimestamp) external;
}

contract PQAccountFinalTest {
    event log_named_uint(string key, uint256 val);
    VmF constant vm = VmF(address(uint160(uint256(keccak256("hevm cheat code")))));

    uint8 constant H = 2;
    PQAccountFinal account;

    bytes32[4] seeds1;
    bytes[4] pubs1;
    bytes32[4] hashes1;
    bytes32 seed2;
    bytes pub2;
    bytes32 hash2;
    bytes32[4] leaves1;
    bytes32[4] leaves2;
    bytes32 root1;
    bytes32 root2;
    bytes32 root3;

    function _base(bytes32 seed, uint8 i) internal pure returns (bytes32) {
        return keccak256(abi.encodePacked(seed, i));
    }
    function _chain(bytes32 v, uint8 i, uint256 k) internal pure returns (bytes32) {
        for (uint256 s = 0; s < k; s++) v = WOTS16Verifier.step(i, v);
        return v;
    }
    function _pub(bytes32 seed) internal view returns (bytes memory out, bytes32 h) {
        out = new bytes(67 * 32);
        for (uint256 i = 0; i < 67; i++) {
            bytes32 p = _chain(_base(seed, uint8(i)), uint8(i), 15);
            assembly { mstore(add(add(out, 32), mul(i, 32)), p) }
        }
        h = keccak256(out);
    }
    function _sign(bytes32 seed, bytes32 d) internal view returns (bytes memory sig) {
        uint8[67] memory dg = WOTS16Verifier.digits(d);
        sig = new bytes(67 * 32);
        for (uint256 i = 0; i < 67; i++) {
            bytes32 sv = _chain(_base(seed, uint8(i)), uint8(i), dg[i]);
            assembly { mstore(add(add(sig, 32), mul(i, 32)), sv) }
        }
    }
    function _root(bytes32[4] memory l) internal pure returns (bytes32) {
        return keccak256(abi.encodePacked(
            keccak256(abi.encodePacked(l[0], l[1])),
            keccak256(abi.encodePacked(l[2], l[3]))
        ));
    }
    function _proof(bytes32[4] memory l, uint256 idx) internal pure returns (bytes32[] memory p) {
        p = new bytes32[](2);
        if (idx % 2 == 0) p[0] = l[idx + 1]; else p[0] = l[idx - 1];
        if (idx < 2) p[1] = keccak256(abi.encodePacked(l[2], l[3]));
        else p[1] = keccak256(abi.encodePacked(l[0], l[1]));
    }

    function setUp() public {
        for (uint256 i = 0; i < 4; i++) {
            seeds1[i] = keccak256(abi.encodePacked("final key", i));
            (pubs1[i], hashes1[i]) = _pub(seeds1[i]);
            leaves1[i] = hashes1[i];
        }
        seed2 = keccak256("final key batch2");
        (pub2, hash2) = _pub(seed2);
        leaves2[0] = hash2;
        for (uint256 i = 1; i < 4; i++) leaves2[i] = keccak256(abi.encodePacked("dummy2", i));
        root1 = _root(leaves1);
        root2 = _root(leaves2);
        root3 = keccak256("batch3 root");
        account = new PQAccountFinal(root1, root2, H, address(0xBEEF), address(0xA11CE), address(0xB0B), 2 days);
    }

    function _safeExec(
        uint256 n, uint256 idx, bytes32 seed, bytes memory pub, bytes memory proofData,
        uint256 deadline, bytes32 newRoot
    ) internal {
        bytes32[] memory proof = abi.decode(proofData, (bytes32[]));
        bytes32 d = account.actionDigest(address(0xdEaD), 0, "", n, deadline, idx, newRoot);
        account.execute(address(0xdEaD), 0, "", n, deadline, idx, _sign(seed, d), pub, proof, newRoot);
    }

    function testFullBatchAndRootRotation() public {
        uint256 deadline = block.timestamp + 1000;
        for (uint256 i = 0; i < 4; i++) {
            bytes32 nr = i == 3 ? root3 : bytes32(0);
            _safeExec(i, i, seeds1[i], pubs1[i], abi.encode(_proof(leaves1, i)), deadline, nr);
        }
        require(account.currentRoot() == root2, "root rotate");
        require(account.nextRoot() == root3, "next root");
        require(account.leafIndex() == 0, "leaf reset");
        require(account.nonce() == 4, "nonce");
        _safeExec(4, 0, seed2, pub2, abi.encode(_proof(leaves2, 0)), deadline, bytes32(0));
        require(account.leafIndex() == 1, "next batch");
    }

    function testExecuteGasUnderBudget() public {
        uint256 deadline = block.timestamp + 1000;
        bytes32[] memory proof = _proof(leaves1, 0);
        bytes32 d = account.actionDigest(address(0xdEaD), 0, "", 0, deadline, 0, bytes32(0));
        bytes memory sig = _sign(seeds1[0], d);
        uint256 g = gasleft();
        account.execute(address(0xdEaD), 0, "", 0, deadline, 0, sig, pubs1[0], proof, bytes32(0));
        uint256 used = g - gasleft();
        emit log_named_uint("full execute gas (w16 + tree h2)", used);
        require(used < 1_000_000, "exceeds 1M gas budget");
    }

    function testWrongProofAndIndex() public {
        uint256 deadline = block.timestamp + 1000;
        bytes32[] memory bad = _proof(leaves1, 0);
        bad[0] = keccak256("wrong");
        bytes32 d = account.actionDigest(address(0xdEaD), 0, "", 0, deadline, 0, bytes32(0));
        bytes memory sig = _sign(seeds1[0], d);
        try account.execute(address(0xdEaD), 0, "", 0, deadline, 0, sig, pubs1[0], bad, bytes32(0)) {
            revert("bad proof accepted");
        } catch (bytes memory r) {
            require(bytes4(r) == PQAccountFinal.BadProof.selector, "proof error");
        }
        try account.execute(address(0xdEaD), 0, "", 0, deadline, 1, sig, pubs1[0], _proof(leaves1, 1), bytes32(0)) {
            revert("bad index accepted");
        } catch (bytes memory r) {
            require(bytes4(r) == PQAccountFinal.BadIndex.selector, "index error");
        }
    }

    function testDeadlineAndEarlyNextRoot() public {
        uint256 deadline = block.timestamp - 1;
        bytes32 d = account.actionDigest(address(0xdEaD), 0, "", 0, deadline, 0, bytes32(0));
        bytes memory sig = _sign(seeds1[0], d);
        try account.execute(address(0xdEaD), 0, "", 0, deadline, 0, sig, pubs1[0], _proof(leaves1, 0), bytes32(0)) {
            revert("expired accepted");
        } catch (bytes memory r) {
            require(bytes4(r) == PQAccountFinal.Expired.selector, "expired error");
        }
        uint256 dl = block.timestamp + 100;
        bytes32 d2 = account.actionDigest(address(0xdEaD), 0, "", 0, dl, 0, root3);
        try account.execute(address(0xdEaD), 0, "", 0, dl, 0, _sign(seeds1[0], d2), pubs1[0], _proof(leaves1, 0), root3) {
            revert("early root accepted");
        } catch (bytes memory r) {
            require(bytes4(r) == PQAccountFinal.NextRootNotSet.selector, "root error");
        }
    }

    function testRecoveryRotatesRootsAndResetsLeaf() public {
        vm.prank(address(0xA11CE));
        account.proposeRecovery(root2, root3);
        vm.prank(address(0xB0B));
        account.approveRecovery();
        try account.executeRecovery() {
            revert("early recovery");
        } catch (bytes memory r) {
            require(bytes4(r) == PQAccountFinal.TooEarly.selector, "too early error");
        }
        vm.warp(block.timestamp + 2 days);
        account.executeRecovery();
        require(account.currentRoot() == root2, "recovery current");
        require(account.nextRoot() == root3, "recovery next");
        require(account.leafIndex() == 0, "leaf reset");
    }

    function testOwnerExecuteCancelsRecovery() public {
        vm.prank(address(0xA11CE));
        account.proposeRecovery(root2, root3);
        vm.prank(address(0xB0B));
        account.approveRecovery();
        _safeExec(0, 0, seeds1[0], pubs1[0], abi.encode(_proof(leaves1, 0)), block.timestamp + 100, bytes32(0));
        require(account.recoveryProposedAt() == 0, "recovery not cancelled");
    }

    function testAdminLockAndBadGuards() public {
        vm.prank(address(0xBEEF));
        account.lock();
        require(account.locked(), "locked");
        try new PQAccountFinal(root1, root2, H, address(0), address(0xA11CE), address(0xA11CE), 2 days) {
            revert("duplicate guard accepted");
        } catch (bytes memory r) {
            require(bytes4(r) == PQAccountFinal.BadGuardians.selector, "guard error");
        }
    }

    function testStaleApprovalDoesNotCarryOver() public {
        vm.prank(address(0xA11CE));
        account.proposeRecovery(root2, root3);
        vm.prank(address(0xB0B));
        account.approveRecovery();
        vm.prank(address(0xA11CE));
        account.proposeRecovery(root3, root2);
        require(!account.recoveryGuardian2(), "stale approval carried over");
        vm.warp(block.timestamp + 2 days);
        try account.executeRecovery() { revert("recovery executed with stale approval"); } catch (bytes memory r) {
            require(bytes4(r) == PQAccountFinal.NoRecovery.selector, "wrong error");
        }
    }
}
