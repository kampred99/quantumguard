// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {PQAccountFinal} from "../contracts/PQAccountFinal.sol";

interface VmFormal {
    function prank(address msgSender) external;
    function warp(uint256 newTimestamp) external;
}

/// @dev Halmos symbolic checks for the recovery state machine, lock guards and
///      action-digest field binding of PQAccountFinal. Properties use assert():
///      a failed require is only a revert in Halmos, while assert triggers
///      Panic(0x01) and is reported as a failed symbolic test.
///      The contract inherits PQAccountFinal so the harness itself is the
///      account under test, avoiding create() in the constructor.
contract PQAccountFinalFormal is PQAccountFinal {
    VmFormal constant vm = VmFormal(address(uint160(uint256(keccak256("hevm cheat code")))));

    address constant ADMIN = address(0xBEEF);
    address constant G1 = address(0xA11CE);
    address constant G2 = address(0xB0B);
    uint256 constant DELAY = 2 days;
    bytes32 constant ROOT_A = bytes32(uint256(0xA1));
    bytes32 constant ROOT_B = bytes32(uint256(0xB2));
    bytes32 constant ROOT_C = bytes32(uint256(0xC3));
    bytes32 constant ROOT_D = bytes32(uint256(0xD4));

    constructor() PQAccountFinal(ROOT_A, ROOT_B, 2, ADMIN, G1, G2, DELAY) {}

    function _sel(bytes memory ret) internal pure returns (bytes4 s) {
        if (ret.length >= 4) {
            assembly {
                s := mload(add(ret, 32))
            }
        }
    }

    function check_lock_only_admin(address actor) external {
        vm.prank(actor);
        (bool ok, bytes memory ret) = address(this).call(abi.encodeWithSelector(PQAccountFinal.lock.selector));
        if (actor == ADMIN) {
            assert(ok);
            assert(locked);
        } else {
            assert(!ok);
            assert(_sel(ret) == PQAccountFinal.NotAdmin.selector);
            assert(!locked);
        }
    }

    function check_locked_blocks_execute_and_recovery() external {
        vm.prank(G1);
        this.proposeRecovery(ROOT_C, ROOT_D);
        vm.prank(G2);
        this.approveRecovery();
        vm.warp(block.timestamp + DELAY);
        vm.prank(ADMIN);
        this.lock();

        (bool okExec, bytes memory retExec) = address(this).call(
            abi.encodeCall(PQAccountFinal.execute, (address(0xdEaD), 0, "", 0, type(uint256).max, 0, "", "", new bytes32[](0), bytes32(0)))
        );
        assert(!okExec);
        assert(_sel(retExec) == PQAccountFinal.AccountLocked.selector);

        (bool okRec, bytes memory retRec) = address(this).call(abi.encodeWithSelector(PQAccountFinal.executeRecovery.selector));
        assert(!okRec);
        assert(_sel(retRec) == PQAccountFinal.AccountLocked.selector);

        assert(currentRoot == ROOT_A && nextRoot == ROOT_B);
        assert(leafIndex == 0 && nonce == 0);
        assert(recoveryProposedAt != 0 && recoveryGuardian1 && recoveryGuardian2);
    }

    function check_propose_recovery_auth_and_validation(address actor, bytes32 rCur, bytes32 rNext) external {
        vm.prank(actor);
        (bool ok, bytes memory ret) = address(this).call(
            abi.encodeWithSelector(PQAccountFinal.proposeRecovery.selector, rCur, rNext)
        );
        if (actor != G1 && actor != G2) {
            assert(!ok);
            assert(_sel(ret) == PQAccountFinal.NotGuardian.selector);
            assert(recoveryProposedAt == 0);
        } else if (rCur == bytes32(0) || rNext == bytes32(0)) {
            assert(!ok);
            assert(_sel(ret) == PQAccountFinal.NextRootNotSet.selector);
            assert(recoveryProposedAt == 0);
        } else {
            assert(ok);
            assert(recoveryCurrentRoot == rCur && recoveryNextRoot == rNext);
            assert(recoveryProposedAt == block.timestamp);
            assert(recoveryGuardian1 == (actor == G1));
            assert(recoveryGuardian2 == (actor == G2));
            assert(currentRoot == ROOT_A && nextRoot == ROOT_B);
            assert(leafIndex == 0 && nonce == 0 && !locked);
        }
    }

    function check_approve_recovery(address actor, bytes32 rCur, bytes32 rNext) external {
        require(rCur != bytes32(0) && rNext != bytes32(0), "roots");

        vm.prank(actor);
        (bool okBefore, bytes memory retBefore) = address(this).call(
            abi.encodeWithSelector(PQAccountFinal.approveRecovery.selector)
        );
        assert(!okBefore);
        if (actor == G1 || actor == G2) {
            assert(_sel(retBefore) == PQAccountFinal.NoRecovery.selector);
        } else {
            assert(_sel(retBefore) == PQAccountFinal.NotGuardian.selector);
        }

        vm.prank(G1);
        this.proposeRecovery(rCur, rNext);
        uint256 proposed = block.timestamp;
        vm.prank(actor);
        (bool ok, bytes memory ret) = address(this).call(abi.encodeWithSelector(PQAccountFinal.approveRecovery.selector));
        if (actor == G1 || actor == G2) {
            assert(ok);
            assert(recoveryGuardian1);
            assert(recoveryGuardian2 == (actor == G2));
        } else {
            assert(!ok);
            assert(_sel(ret) == PQAccountFinal.NotGuardian.selector);
            assert(recoveryGuardian1 && !recoveryGuardian2);
        }
        assert(recoveryProposedAt == proposed);
        assert(recoveryCurrentRoot == rCur && recoveryNextRoot == rNext);
    }

    function check_execute_recovery_too_early(address caller, bytes32 rCur, bytes32 rNext) external {
        require(rCur != bytes32(0) && rNext != bytes32(0), "roots");
        vm.warp(1_000_000);
        vm.prank(G1);
        this.proposeRecovery(rCur, rNext);
        vm.prank(G2);
        this.approveRecovery();
        vm.warp(1_000_000 + DELAY - 1);

        vm.prank(caller);
        (bool ok, bytes memory ret) = address(this).call(abi.encodeWithSelector(PQAccountFinal.executeRecovery.selector));
        assert(!ok);
        assert(_sel(ret) == PQAccountFinal.TooEarly.selector);
        assert(currentRoot == ROOT_A && nextRoot == ROOT_B);
        assert(leafIndex == 0 && nonce == 0 && !locked);
        assert(recoveryProposedAt == 1_000_000);
        assert(recoveryGuardian1 && recoveryGuardian2);
    }

    function check_execute_recovery_at_delay(address caller, bytes32 rCur, bytes32 rNext) external {
        require(rCur != bytes32(0) && rNext != bytes32(0), "roots");
        vm.warp(1_000_000);
        vm.prank(G1);
        this.proposeRecovery(rCur, rNext);
        vm.prank(G2);
        this.approveRecovery();
        vm.warp(1_000_000 + DELAY);

        vm.prank(caller);
        (bool ok,) = address(this).call(abi.encodeWithSelector(PQAccountFinal.executeRecovery.selector));
        assert(ok);
        assert(currentRoot == rCur && nextRoot == rNext);
        assert(leafIndex == 0 && nonce == 0 && !locked);
        assert(recoveryProposedAt == 0);
        assert(recoveryCurrentRoot == bytes32(0) && recoveryNextRoot == bytes32(0));
        assert(!recoveryGuardian1 && !recoveryGuardian2);
    }

    function check_reproposal_clears_stale_approval(
        address actor, bytes32 r1, bytes32 r2, bytes32 r3, bytes32 r4
    ) external {
        require(r1 != 0 && r2 != 0 && r3 != 0 && r4 != 0, "roots");
        vm.warp(1_000_000);

        vm.prank(G1);
        this.proposeRecovery(r1, r2);
        vm.prank(G2);
        this.approveRecovery();
        assert(recoveryGuardian1 && recoveryGuardian2);
        vm.warp(1_000_005);

        vm.prank(actor);
        (bool ok, bytes memory ret) = address(this).call(
            abi.encodeWithSelector(PQAccountFinal.proposeRecovery.selector, r3, r4)
        );
        if (actor == G1 || actor == G2) {
            assert(ok);
            assert(recoveryCurrentRoot == r3 && recoveryNextRoot == r4);
            assert(recoveryProposedAt == 1_000_005);
            assert(recoveryGuardian1 == (actor == G1));
            assert(recoveryGuardian2 == (actor == G2));
        } else {
            assert(!ok);
            assert(_sel(ret) == PQAccountFinal.NotGuardian.selector);
            assert(recoveryCurrentRoot == r1 && recoveryNextRoot == r2);
            assert(recoveryProposedAt == 1_000_000);
            assert(recoveryGuardian1 && recoveryGuardian2);
        }
    }

    function check_action_digest_binds_target_value(
        address target1, uint256 value1, address target2, uint256 value2
    ) external view {
        bytes32 d1 = this.actionDigest(target1, value1, "", 0, 1, 0, bytes32(0));
        bytes32 d2 = this.actionDigest(target2, value2, "", 0, 1, 0, bytes32(0));
        if (target1 != target2 || value1 != value2) assert(d1 != d2);
        else assert(d1 == d2);
    }

    function check_action_digest_binds_nonce_deadline(
        uint256 n1, uint256 deadline1, uint256 n2, uint256 deadline2
    ) external view {
        bytes32 d1 = this.actionDigest(address(0xdEaD), 0, "", n1, deadline1, 0, bytes32(0));
        bytes32 d2 = this.actionDigest(address(0xdEaD), 0, "", n2, deadline2, 0, bytes32(0));
        if (n1 != n2 || deadline1 != deadline2) assert(d1 != d2);
        else assert(d1 == d2);
    }

    function check_action_digest_binds_index_next_root(
        uint256 idx1, bytes32 root1, uint256 idx2, bytes32 root2
    ) external view {
        bytes32 d1 = this.actionDigest(address(0xdEaD), 0, "", 0, 1, idx1, root1);
        bytes32 d2 = this.actionDigest(address(0xdEaD), 0, "", 0, 1, idx2, root2);
        if (idx1 != idx2 || root1 != root2) assert(d1 != d2);
        else assert(d1 == d2);
    }

    function check_action_digest_binds_current_root(bytes32 root1, bytes32 root2) external {
        currentRoot = root1;
        bytes32 d1 = this.actionDigest(address(0xdEaD), 0, "", 0, 1, 0, bytes32(0));
        currentRoot = root2;
        bytes32 d2 = this.actionDigest(address(0xdEaD), 0, "", 0, 1, 0, bytes32(0));
        if (root1 != root2) assert(d1 != d2);
        else assert(d1 == d2);
    }

    function check_action_digest_binds_data(bytes32 word1, bytes32 word2) external view {
        bytes32 d1 = this.actionDigest(address(0xdEaD), 0, abi.encode(word1), 0, 1, 0, bytes32(0));
        bytes32 d2 = this.actionDigest(address(0xdEaD), 0, abi.encode(word2), 0, 1, 0, bytes32(0));
        if (word1 != word2) assert(d1 != d2);
        else assert(d1 == d2);
    }
}
