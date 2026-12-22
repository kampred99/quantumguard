// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {PQAccountV3} from "../contracts/PQAccountV3.sol";
import {WOTSVerifier} from "../contracts/WOTSVerifier.sol";
import {WOTSHelper} from "./PQAccount.t.sol";

interface VmV3 {
    function prank(address msgSender) external;
}

contract PQAccountV3Test is WOTSHelper {
    VmV3 constant vm = VmV3(address(uint160(uint256(keccak256("hevm cheat code")))));

    PQAccountV3 account;

    bytes32 seedA = keccak256("v3 test key A");
    bytes32 seedB = keccak256("v3 test key B");
    bytes32 seedC = keccak256("v3 test key C");
    bytes32 seedD = keccak256("v3 test key D");

    bytes pubA;
    bytes pubB;
    bytes pubC;
    bytes pubD;
    bytes32 hashA;
    bytes32 hashB;
    bytes32 hashC;
    bytes32 hashD;

    function setUp() public {
        (pubA, hashA) = keygen(seedA);
        (pubB, hashB) = keygen(seedB);
        (pubC, hashC) = keygen(seedC);
        (pubD, hashD) = keygen(seedD);
        account = new PQAccountV3(hashA, hashB, address(0xBEEF));
    }

    function _sig(uint256 deadline, bytes32 newNext) internal view returns (bytes memory) {
        bytes32 digest = account.actionDigest(address(0xdEaD), 0, "", 0, deadline, newNext);
        return sign(seedA, digest);
    }

    function testValidExecuteBeforeDeadline() public {
        uint256 deadline = block.timestamp + 3600;
        account.execute(address(0xdEaD), 0, "", 0, deadline, _sig(deadline, hashC), pubA, hashC);
        require(account.nonce() == 1, "nonce");
        require(account.currentKeyHash() == hashB, "current");
        require(account.nextKeyHash() == hashC, "next");
    }

    function testExpiredReverts() public {
        uint256 deadline = block.timestamp - 1;
        bytes memory sig = _sig(deadline, hashC);
        try account.execute(address(0xdEaD), 0, "", 0, deadline, sig, pubA, hashC) {
            revert("expired call accepted");
        } catch (bytes memory reason) {
            require(bytes4(reason) == PQAccountV3.Expired.selector, "wrong error");
        }
    }

    function testDeadlineBoundInDigest() public {
        uint256 deadline = block.timestamp + 3600;
        bytes memory sig = _sig(deadline, hashC);
        // Same call with a different deadline must not verify.
        try account.execute(address(0xdEaD), 0, "", 0, deadline + 1, sig, pubA, hashC) {
            revert("deadline not bound");
        } catch (bytes memory reason) {
            require(bytes4(reason) == PQAccountV3.BadSignature.selector, "wrong error");
        }
    }

    function testAdminIsExplicitAndOnlyAdminCanLock() public {
        require(account.admin() == address(0xBEEF), "admin");
        (bool ok,) = address(account).call(abi.encodeWithSelector(PQAccountV3.lock.selector));
        require(!ok, "deployer could lock without being admin");
        vm.prank(address(0xBEEF));
        account.lock();
        require(account.locked(), "admin lock failed");
    }

    function testZeroAdminDeploysAndCannotLock() public {
        PQAccountV3 noAdmin = new PQAccountV3(hashA, hashB, address(0));
        require(noAdmin.admin() == address(0), "admin");
        (bool ok,) = address(noAdmin).call(abi.encodeWithSelector(PQAccountV3.lock.selector));
        require(!ok, "zero admin lock succeeded");
    }

    function testZeroKeysRejected() public {
        try new PQAccountV3(bytes32(0), hashB, address(0xBEEF)) {
            revert("zero current accepted");
        } catch (bytes memory reason) {
            require(bytes4(reason) == PQAccountV3.NextKeyNotSet.selector, "current error");
        }
        try new PQAccountV3(hashA, bytes32(0), address(0xBEEF)) {
            revert("zero next accepted");
        } catch (bytes memory reason) {
            require(bytes4(reason) == PQAccountV3.NextKeyNotSet.selector, "next error");
        }
    }

    function testBadSignatureLengthReverts() public {
        uint256 deadline = block.timestamp + 3600;
        bytes memory sig = new bytes(1087);
        try account.execute(address(0xdEaD), 0, "", 0, deadline, sig, pubA, hashC) {
            revert("bad length accepted");
        } catch (bytes memory reason) {
            require(bytes4(reason) == WOTSVerifier.BadLength.selector, "wrong error");
        }
    }
}
