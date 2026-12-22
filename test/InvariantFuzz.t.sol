// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {PQAccount} from "../contracts/PQAccount.sol";
import {WOTSHelper} from "./PQAccount.t.sol";

interface VmInv {
    function prank(address msgSender) external;
}

/// @dev Stateful sequence fuzz test: arbitrary mixes of valid steps, junk
/// calls, unauthorized lock attempts and replayed signatures must preserve
/// the rotation and authorization invariants.
contract PQAccountInvariantFuzzTest is WOTSHelper {
    VmInv constant vm = VmInv(address(uint160(uint256(keccak256("hevm cheat code")))));

    PQAccount account;

    bytes32[5] seeds;
    bytes[5] pubs;
    bytes32[5] hashes;
    bytes[3] sigs;

    address constant TARGET = address(0xdEaD);

    function setUp() public {
        for (uint256 i = 0; i < 5; i++) {
            seeds[i] = keccak256(abi.encodePacked("invariant key", i));
            (pubs[i], hashes[i]) = keygen(seeds[i]);
        }
        account = new PQAccount(hashes[0], hashes[1]);
        for (uint256 n = 0; n < 3; n++) {
            bytes32 digest = account.actionDigest(TARGET, 0, "", n, hashes[n + 2]);
            sigs[n] = sign(seeds[n], digest);
        }
    }

    function _step(uint256 cur, uint256 action) internal returns (uint256) {
        if (action % 4 == 0 && cur < 3) {
            // valid call with the current one-time key
            account.execute(TARGET, 0, "", cur, sigs[cur], pubs[cur], hashes[cur + 2]);
            return cur + 1;
        }
        if (action % 4 == 1) {
            // junk calldata must revert and change nothing
            (bool ok,) = address(account).call(abi.encodeWithSignature("execute(address,uint256,bytes,uint256,bytes,bytes,bytes32)", TARGET, 0, "", cur, "", "", bytes32(0)));
            require(!ok, "junk call accepted");
        } else if (action % 4 == 2) {
            // non-deployer lock must revert
            vm.prank(address(0xBEEF));
            (bool ok,) = address(account).call(abi.encodeWithSelector(PQAccount.lock.selector));
            require(!ok, "non-deployer locked account");
        } else if (action % 4 == 3 && cur > 0) {
            // replay of an old step must revert
            (bool ok,) = address(account).call(
                abi.encodeCall(PQAccount.execute, (TARGET, 0, "", cur - 1, sigs[cur - 1], pubs[cur - 1], hashes[cur + 1]))
            );
            require(!ok, "replay accepted");
        }
        return cur;
    }

    function testFuzz_ActionSequencePreservesInvariants(uint8[8] calldata actions) public {
        uint256 cur = 0;
        for (uint256 i = 0; i < actions.length; i++) {
            cur = _step(cur, actions[i]);
            require(account.nonce() == cur, "nonce drifted");
            require(account.currentKeyHash() == hashes[cur], "current key mismatch");
            require(account.nextKeyHash() == hashes[cur + 1], "next key mismatch");
            require(account.currentKeyHash() != bytes32(0), "zero current");
            require(account.nextKeyHash() != bytes32(0), "zero next");
            require(!account.locked(), "locked unexpectedly");
        }
    }
}
