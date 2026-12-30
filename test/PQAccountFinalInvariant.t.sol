// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {PQAccountFinal} from "../contracts/PQAccountFinal.sol";
import {WOTS16Verifier} from "../contracts/WOTS16Verifier.sol";

interface VmInvF {
    function prank(address msgSender) external;
}

/// @dev Stateful sequence fuzz for PQAccountFinal: valid executes across a full
/// batch and root rotation, wrong-nonce rejects, guardian recovery proposals
/// (cancelled by the next valid execute), unauthorized lock attempts and junk
/// calls must preserve root/leaf/nonce invariants.
contract PQAccountFinalInvariantTest {
    VmInvF constant vm = VmInvF(address(uint160(uint256(keccak256("hevm cheat code")))));

    uint8 constant H = 2;
    address constant TARGET = address(0xdEaD);
    address constant ADMIN = address(0xBEEF);
    address constant G1 = address(0xA11CE);
    address constant G2 = address(0xB0B);

    PQAccountFinal account;

    bytes32[4] seeds0;
    bytes32[4] seeds1;
    bytes[4] pubs0;
    bytes[4] pubs1;
    bytes32[4] leaves0;
    bytes32[4] leaves1;
    bytes32 root0;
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
    function _sign(bytes32 seed, bytes32 d) internal pure returns (bytes memory sig) {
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
            seeds0[i] = keccak256(abi.encodePacked("final invariant key 0", i));
            (pubs0[i], leaves0[i]) = _pub(seeds0[i]);
            seeds1[i] = keccak256(abi.encodePacked("final invariant key 1", i));
            (pubs1[i], leaves1[i]) = _pub(seeds1[i]);
        }
        root0 = _root(leaves0);
        root1 = _root(leaves1);
        root2 = keccak256("final invariant batch 2");
        root3 = keccak256("final invariant batch 3");
        account = new PQAccountFinal(root0, root1, H, ADMIN, G1, G2, 2 days);
    }

    function _expectedRoots(uint256 cur) internal view returns (bytes32 curRoot, bytes32 nextRoot) {
        if (cur < 4) return (root0, root1);
        if (cur < 8) return (root1, root2);
        return (root2, root3);
    }

    function _newNext(uint256 cur) internal view returns (bytes32) {
        uint256 idx = cur % 4;
        if (idx < 3) return bytes32(0);
        return cur < 4 ? root2 : root3;
    }

    function _executeAt(uint256 cur) internal {
        uint256 batch = cur / 4;
        uint256 idx = cur % 4;
        bytes32[4] memory leaves = batch == 0 ? leaves0 : leaves1;
        uint256 deadline = block.timestamp + 1000;
        bytes32 newNext = _newNext(cur);
        bytes32 digest = account.actionDigest(TARGET, 0, "", cur, deadline, idx, newNext);
        bytes memory sig = batch == 0
            ? _sign(seeds0[idx], digest)
            : _sign(seeds1[idx], digest);
        bytes memory pub = batch == 0 ? pubs0[idx] : pubs1[idx];
        account.execute(TARGET, 0, "", cur, deadline, idx, sig, pub, _proof(leaves, idx), newNext);
    }

    function testFuzz_ActionSequencePreservesInvariants(uint8[10] calldata actions) public {
        uint256 cur = 0;
        for (uint256 i = 0; i < actions.length; i++) {
            uint256 action = actions[i] % 5;
            bool executed = false;
            if (action == 0 && cur < 8) {
                _executeAt(cur);
                cur += 1;
                executed = true;
            } else if (action == 1 && cur < 8) {
                uint256 idx = cur % 4;
                bytes32 newNext = _newNext(cur);
                (bool ok,) = address(account).call(
                    abi.encodeWithSelector(PQAccountFinal.execute.selector,
                        TARGET, 0, "", cur + 1, block.timestamp + 100, idx,
                        bytes(""), bytes(""), new bytes32[](H), newNext)
                );
                require(!ok, "wrong nonce accepted");
            } else if (action == 2) {
                vm.prank(address(0xCAFE));
                (bool ok,) = address(account).call(abi.encodeWithSelector(PQAccountFinal.lock.selector));
                require(!ok, "non-admin locked account");
            } else if (action == 3) {
                vm.prank(G1);
                account.proposeRecovery(root2, root3);
            } else if (action == 4) {
                (bool ok,) = address(account).call(abi.encodeWithSelector(PQAccountFinal.execute.selector));
                require(!ok, "junk call accepted");
            }

            (bytes32 expCur, bytes32 expNext) = _expectedRoots(cur);
            require(account.nonce() == cur, "nonce drifted");
            require(account.leafIndex() == cur % 4, "leaf index drifted");
            require(account.currentRoot() == expCur, "current root mismatch");
            require(account.nextRoot() == expNext, "next root mismatch");
            require(!account.locked(), "locked unexpectedly");
            require(account.currentRoot() != bytes32(0), "zero current root");
            require(account.nextRoot() != bytes32(0), "zero next root");
            if (executed) require(account.recoveryProposedAt() == 0, "recovery not cancelled by execute");
        }
    }
}
