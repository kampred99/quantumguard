// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

/**
 * @title WOTS16Verifier
 * @notice Draft w=16 WOTS verifier (64 message nibbles + 3 checksum digits).
 *         Same public chain step as WOTSVerifier; signature and public key are
 *         67 * 32 = 2144 bytes. Used by the live PQAccountFinal testnet draft; not audited.
 */
library WOTS16Verifier {
    uint256 internal constant N = 32;
    uint256 internal constant LEN1 = 64;
    uint256 internal constant LEN2 = 3;
    uint256 internal constant LEN = 67;
    uint256 internal constant MAX_DIGIT = 15;
    bytes10 internal constant DOMAIN = "QG-WOTS-v2";

    error BadLength();

    function packedLength() internal pure returns (uint256) {
        return LEN * N;
    }

    function digits(bytes32 digest) internal pure returns (uint8[LEN] memory d) {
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

    function step(uint8 index, bytes32 prev) internal pure returns (bytes32) {
        return keccak256(abi.encodePacked(DOMAIN, index, prev));
    }

    function verify(bytes32 digest, bytes memory signature, bytes memory publicKey)
        internal
        pure
        returns (bool)
    {
        if (signature.length != LEN * N || publicKey.length != LEN * N) revert BadLength();
        uint8[LEN] memory d = digits(digest);
        for (uint256 i = 0; i < LEN; i++) {
            bytes32 sigElem;
            bytes32 pkElem;
            assembly {
                sigElem := mload(add(add(signature, 32), mul(i, N)))
                pkElem := mload(add(add(publicKey, 32), mul(i, N)))
            }
            bytes32 v = sigElem;
            uint256 remaining = MAX_DIGIT - d[i];
            for (uint256 s = 0; s < remaining; s++) v = step(uint8(i), v);
            if (v != pkElem) return false;
        }
        return true;
    }
}
