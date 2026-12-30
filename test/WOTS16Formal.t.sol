// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;
import {WOTS16Verifier} from "../contracts/WOTS16Verifier.sol";
import {WOTSVerifier} from "../contracts/WOTSVerifier.sol";

/// @dev Halmos symbolic checks. Use assert (not require): Halmos treats a
///      failed require as a normal revert, while assert triggers Panic(0x01)
///      and is reported as a failing property. Digit extraction and checksum
///      packing are split so each SMT query stays small enough for CI.
contract WOTSDigitsFormal {
    function check_w16_digits(bytes32 digest) external pure {
        uint8[67] memory d = WOTS16Verifier.digits(digest);
        for (uint256 i = 0; i < 32; i++) {
            uint8 b = uint8(digest[i]);
            assert(d[2 * i] == b >> 4);
            assert(d[2 * i + 1] == (b & 0x0f));
        }
        for (uint256 i = 0; i < 64; i++) assert(d[i] <= 15);
    }

    function check_w16_checksum(bytes32 digest) external pure {
        uint8[67] memory d = WOTS16Verifier.digits(digest);
        uint256 csum = 64 * 15;
        for (uint256 i = 0; i < 32; i++) {
            uint8 b = uint8(digest[i]);
            csum -= (b >> 4) + (b & 0x0f);
        }
        assert(csum <= 960);
        assert(uint256(d[64]) == (csum >> 8));
        assert(uint256(d[65]) == ((csum >> 4) & 0x0f));
        assert(uint256(d[66]) == (csum & 0x0f));
        assert(uint256(d[64]) * 256 + uint256(d[65]) * 16 + uint256(d[66]) == csum);
    }

    function check_w8_digits(bytes32 digest) external pure {
        uint8[34] memory d = WOTSVerifier.digits(digest);
        for (uint256 i = 0; i < 32; i++) assert(d[i] == uint8(digest[i]));
    }

    function check_w8_checksum(bytes32 digest) external pure {
        uint8[34] memory d = WOTSVerifier.digits(digest);
        uint256 csum = 32 * 255;
        for (uint256 i = 0; i < 32; i++) csum -= uint8(digest[i]);
        assert(csum <= 8160);
        assert(uint256(d[32]) == (csum >> 8));
        assert(uint256(d[33]) == (csum & 0xff));
        assert(uint256(d[32]) * 256 + uint256(d[33]) == csum);
    }
}
