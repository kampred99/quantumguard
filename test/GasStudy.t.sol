// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {WOTSVerifier} from "../contracts/WOTSVerifier.sol";
import {WOTSHelper} from "./PQAccount.t.sol";

/// @dev Reference w=16 verifier used only for the gas study. Not used on-chain.
library WOTS16Ref {
    uint256 internal constant N = 32;
    uint256 internal constant LEN1 = 64;
    uint256 internal constant LEN2 = 3;
    uint256 internal constant LEN = 67;
    uint256 internal constant MAX_DIGIT = 15;
    bytes10 internal constant DOMAIN = "QG-WOTS-v2";

    function step(uint8 index, bytes32 prev) internal pure returns (bytes32) {
        return keccak256(abi.encodePacked(DOMAIN, index, prev));
    }

    function chain(bytes32 base, uint8 index, uint256 k) internal pure returns (bytes32 v) {
        v = base;
        for (uint256 s = 0; s < k; s++) v = step(index, v);
    }

    function digits(bytes32 digest) internal pure returns (uint8[67] memory d) {
        uint256 csum;
        for (uint256 i = 0; i < 32; i++) {
            uint8 b = uint8(digest[i]);
            d[2 * i] = b >> 4;
            d[2 * i + 1] = b & 0x0f;
            csum += (15 - (b >> 4)) + (15 - (b & 0x0f));
        }
        d[64] = uint8(csum >> 8);
        d[65] = uint8((csum >> 4) & 0x0f);
        d[66] = uint8(csum & 0x0f);
    }

    function keygen(bytes32 seed) internal pure returns (bytes memory pub) {
        pub = new bytes(LEN * N);
        for (uint256 i = 0; i < LEN; i++) {
            bytes32 base = keccak256(abi.encodePacked(seed, uint8(i)));
            bytes32 v = chain(base, uint8(i), MAX_DIGIT);
            assembly { mstore(add(add(pub, 32), mul(i, N)), v) }
        }
    }

    function sign(bytes32 seed, bytes32 digest) internal pure returns (bytes memory sig) {
        uint8[67] memory d = digits(digest);
        sig = new bytes(LEN * N);
        for (uint256 i = 0; i < LEN; i++) {
            bytes32 base = keccak256(abi.encodePacked(seed, uint8(i)));
            bytes32 v = chain(base, uint8(i), d[i]);
            assembly { mstore(add(add(sig, 32), mul(i, N)), v) }
        }
    }

    function verify(bytes32 digest, bytes memory sig, bytes memory pub) internal pure returns (bool) {
        uint8[67] memory d = digits(digest);
        for (uint256 i = 0; i < LEN; i++) {
            bytes32 s;
            bytes32 p;
            assembly {
                s := mload(add(add(sig, 32), mul(i, N)))
                p := mload(add(add(pub, 32), mul(i, N)))
            }
            bytes32 v = chain(s, uint8(i), MAX_DIGIT - d[i]);
            if (v != p) return false;
        }
        return true;
    }
}

contract GasStudyTest is WOTSHelper {
    event log_named_uint(string key, uint256 val);

    bytes32 seed8 = keccak256("gas study w8");
    bytes32 seed16 = keccak256("gas study w16");
    bytes pub8;
    bytes sig8;
    bytes pub16;
    bytes sig16;
    bytes32 digest;

    function setUp() public {
        digest = keccak256("quantumguard gas study digest");
        (pub8,) = _keygen8(seed8);
        sig8 = _sign8(seed8, digest);
        pub16 = WOTS16Ref.keygen(seed16);
        sig16 = WOTS16Ref.sign(seed16, digest);
    }

    function _keygen8(bytes32 seed) internal pure returns (bytes memory pub, bytes32 h) {
        pub = new bytes(34 * 32);
        for (uint256 i = 0; i < 34; i++) {
            bytes32 v = chain(keccak256(abi.encodePacked(seed, uint8(i))), uint8(i), 255);
            assembly { mstore(add(add(pub, 32), mul(i, 32)), v) }
        }
        h = keccak256(pub);
    }

    function _sign8(bytes32 seed, bytes32 d) internal pure returns (bytes memory sig) {
        uint8[34] memory dg = digits(d);
        sig = new bytes(34 * 32);
        for (uint256 i = 0; i < 34; i++) {
            bytes32 v = chain(keccak256(abi.encodePacked(seed, uint8(i))), uint8(i), dg[i]);
            assembly { mstore(add(add(sig, 32), mul(i, 32)), v) }
        }
    }

    function _verify8(bytes32 d, bytes calldata s, bytes calldata p) external pure returns (bool) {
        return WOTSVerifier.verify(d, s, p);
    }

    function testGasReport() public {
        uint256 g0 = gasleft();
        require(this._verify8(digest, sig8, pub8), "w8 verify failed");
        uint256 used8 = g0 - gasleft();

        uint256 g1 = gasleft();
        require(WOTS16Ref.verify(digest, sig16, pub16), "w16 verify failed");
        uint256 used16 = g1 - gasleft();

        emit log_named_uint("w8 verify gas", used8);
        emit log_named_uint("w16 verify gas", used16);
        emit log_named_uint("w8 signature bytes", sig8.length);
        emit log_named_uint("w16 signature bytes", sig16.length);

        require(used16 < used8 / 3, "expected w16 to be at least 3x cheaper");
    }
}
