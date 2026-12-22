// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {PQAccountV3W16} from "../contracts/PQAccountV3W16.sol";
import {WOTS16Verifier} from "../contracts/WOTS16Verifier.sol";

contract PQAccountV3W16Test {
    bytes32 seed = keccak256("v3w16 test key");
    bytes pub;
    bytes32 pubHash;
    PQAccountV3W16 account;

    function _base(uint8 i) internal view returns (bytes32) {
        return keccak256(abi.encodePacked(seed, i));
    }
    function _chain(bytes32 v, uint8 i, uint256 k) internal pure returns (bytes32) {
        for (uint256 s = 0; s < k; s++) v = WOTS16Verifier.step(i, v);
        return v;
    }
    function _pub() internal view returns (bytes memory out) {
        out = new bytes(67 * 32);
        for (uint256 i = 0; i < 67; i++) {
            bytes32 p = _chain(_base(uint8(i)), uint8(i), 15);
            assembly { mstore(add(add(out, 32), mul(i, 32)), p) }
        }
    }
    function _sign(bytes32 d) internal view returns (bytes memory sig) {
        uint8[67] memory dg = WOTS16Verifier.digits(d);
        sig = new bytes(67 * 32);
        for (uint256 i = 0; i < 67; i++) {
            bytes32 sv = _chain(_base(uint8(i)), uint8(i), dg[i]);
            assembly { mstore(add(add(sig, 32), mul(i, 32)), sv) }
        }
    }

    function setUp() public {
        pub = _pub();
        pubHash = keccak256(pub);
        account = new PQAccountV3W16(pubHash, keccak256("next key"), address(0xBEEF), address(0xA11CE), address(0xB0B), 2 days);
    }

    function testW16Execute() public {
        uint256 deadline = block.timestamp + 100;
        bytes32 d = account.actionDigest(address(0xdEaD), 0, "", 0, deadline, keccak256("next key"));
        account.execute(address(0xdEaD), 0, "", 0, deadline, _sign(d), pub, keccak256("next key"));
        require(account.nonce() == 1, "nonce");
    }

    function testW16Expired() public {
        uint256 deadline = block.timestamp - 1;
        bytes32 d = account.actionDigest(address(0xdEaD), 0, "", 0, deadline, keccak256("next key"));
        try account.execute(address(0xdEaD), 0, "", 0, deadline, _sign(d), pub, keccak256("next key")) {
            revert("expired");
        } catch (bytes memory r) {
            require(bytes4(r) == PQAccountV3W16.Expired.selector, "wrong error");
        }
    }
}
