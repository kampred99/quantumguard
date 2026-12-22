// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {WOTS16Verifier} from "../contracts/WOTS16Verifier.sol";

contract WOTS16VerifierTest {
    bytes32 seed = keccak256("w16 verifier test");
    bytes pub;
    bytes sig;
    bytes32 digest;

    function _base(uint8 i) internal view returns (bytes32) {
        return keccak256(abi.encodePacked(seed, i));
    }

    function _chain(bytes32 v, uint8 i, uint256 k) internal pure returns (bytes32) {
        for (uint256 s = 0; s < k; s++) v = WOTS16Verifier.step(i, v);
        return v;
    }

    function setUp() public {
        digest = keccak256("w16 digest");
        uint8[67] memory d = WOTS16Verifier.digits(digest);
        bytes memory pubM = new bytes(67 * 32);
        bytes memory sigM = new bytes(67 * 32);
        for (uint256 i = 0; i < 67; i++) {
            bytes32 p = _chain(_base(uint8(i)), uint8(i), 15);
            bytes32 sv = _chain(_base(uint8(i)), uint8(i), d[i]);
            assembly {
                mstore(add(add(pubM, 32), mul(i, 32)), p)
                mstore(add(add(sigM, 32), mul(i, 32)), sv)
            }
        }
        pub = pubM;
        sig = sigM;
    }

    function _v(bytes32 dg, bytes calldata s, bytes calldata p) external pure returns (bool) {
        return WOTS16Verifier.verify(dg, s, p);
    }

    function testValidSignatureVerifies() public view {
        require(this._v(digest, sig, pub), "valid sig failed");
    }

    function testTamperedSignatureRejected() public {
        bytes memory bad = bytes(sig);
        bad[33] = bytes1(uint8(bad[33]) ^ 0x01);
        require(!this._v(digest, bad, pub), "tampered sig accepted");
    }

    function testBadLengthReverts() public {
        bytes memory short = new bytes(67 * 32 - 1);
        try this._v(digest, short, pub) {
            revert("bad length accepted");
        } catch (bytes memory reason) {
            require(bytes4(reason) == WOTS16Verifier.BadLength.selector, "wrong error");
        }
    }
}
