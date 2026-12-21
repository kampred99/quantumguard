// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

/**
 * @title WOTSVerifier
 * @notice On-chain verification of Winternitz one-time signatures (WOTS, w = 8)
 *         built only on keccak256.
 *
 * Why hash-based: QMS Testnet (v0.1) rejects type-3 blob transactions, so the
 * KZG point-evaluation precompile is inactive and lattice schemes that depend
 * on polynomial commitments cannot be verified on-chain. Hash-based signatures
 * need nothing beyond keccak256 and rest on preimage resistance, which Shor's
 * algorithm does not break.
 *
 * Canonical public hash chain (verification needs NO secret material):
 *
 *     step(i, v)   = keccak256("QG-WOTS-v2" ‖ uint8(i) ‖ v)
 *     chain_0(i)   = private base value (off-chain only)
 *     chain_k(i)   = step(i, chain_{k-1}(i))   for k >= 1
 *
 * The chain function only uses public constants and the chain index, so the
 * verifier never needs any part of the signing key. The private key is the 34
 * base values chain_0(i), derived off-chain from a secret seed that is never
 * stored or emitted on-chain.
 *
 * Parameter set: n = 32, w = 8, len_1 = 32, len_2 = 2, len = 34.
 * Public key = 34 chain endpoints (1088 bytes). Signature = 34 chain values.
 * Checksum = sum(255 - d_i) encoded in two base-256 bytes.
 *
 * One-time use: a WOTS key pair signs at most one digest. PQAccount rotates
 * keys after each use; nothing here can enforce that on its own.
 */
library WOTSVerifier {
    uint256 internal constant N = 32;
    uint256 internal constant LEN1 = 32;
    uint256 internal constant LEN2 = 2;
    uint256 internal constant LEN = 34;
    uint256 internal constant MAX_DIGIT = 255;

    bytes10 internal constant DOMAIN = "QG-WOTS-v2";

    error BadLength();

    /// @notice Serialized length of a public key or signature, in bytes.
    function packedLength() internal pure returns (uint256) {
        return LEN * N;
    }

    /**
     * @notice Decompose a digest into 32 base-256 digits plus a two-byte checksum.
     * @dev The checksum prevents an attacker from raising a digit (fewer hash
     *      steps are needed to reach the public key endpoint).
     */
    function digits(bytes32 digest) internal pure returns (uint8[LEN] memory d) {
        uint256 csum;
        for (uint256 i = 0; i < LEN1; i++) {
            uint8 v = uint8(digest[i]);
            d[i] = v;
            csum += MAX_DIGIT - v;
        }
        d[LEN1] = uint8(csum >> 8);
        d[LEN1 + 1] = uint8(csum);
    }

    /// @notice Public one-step hash chain for element `index`.
    function step(uint8 index, bytes32 prev) internal pure returns (bytes32) {
        return keccak256(abi.encodePacked(DOMAIN, index, prev));
    }

    /**
     * @notice Verify a WOTS signature over `digest` against a public key.
     * @param digest    32-byte digest produced by the calling account
     * @param signature 34 chained values, 32 bytes each
     * @param publicKey 34 chain endpoints, 32 bytes each
     */
    function verify(bytes32 digest, bytes calldata signature, bytes calldata publicKey)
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
                sigElem := calldataload(add(signature.offset, mul(i, N)))
                pkElem := calldataload(add(publicKey.offset, mul(i, N)))
            }
            bytes32 v = sigElem;
            uint256 remaining = MAX_DIGIT - d[i];
            for (uint256 s = 0; s < remaining; s++) {
                v = step(uint8(i), v);
            }
            if (v != pkElem) return false;
        }
        return true;
    }
}
