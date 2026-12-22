// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;
import {WOTS16Verifier} from "../contracts/WOTS16Verifier.sol";
import {WOTSVerifier} from "../contracts/WOTSVerifier.sol";

contract WOTSDigitsFormal {
    function check_w16_digits_bounds_and_checksum(bytes32 digest) external pure {
        uint8[67] memory d = WOTS16Verifier.digits(digest);
        uint256 csum;
        for (uint256 i = 0; i < 32; i++) {
            uint8 b = uint8(digest[i]);
            require(d[2 * i] == b >> 4 && d[2 * i + 1] == (b & 0x0f), "nibble mismatch");
        }
        for (uint256 i = 0; i < 64; i++) {
            require(d[i] <= 15, "digit > 15");
            csum += 15 - d[i];
        }
        require(uint256(d[64]) * 256 + uint256(d[65]) * 16 + uint256(d[66]) == csum, "w16 checksum mismatch");
    }

    function check_w8_digits_checksum(bytes32 digest) external pure {
        uint8[34] memory d = WOTSVerifier.digits(digest);
        uint256 csum;
        for (uint256 i = 0; i < 32; i++) {
            require(d[i] == uint8(digest[i]), "byte mismatch");
            csum += 255 - d[i];
        }
        require(uint256(d[32]) * 256 + uint256(d[33]) == csum, "w8 checksum mismatch");
    }
}
