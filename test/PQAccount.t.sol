// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {PQAccount} from "../contracts/PQAccount.sol";
import {WOTSVerifier} from "../contracts/WOTSVerifier.sol";

interface Vm {
    function deal(address who, uint256 newBalance) external;
    function prank(address msgSender) external;
}

contract Recorder {
    uint256 public calls;
    address public lastCaller;
    uint256 public lastValue;
    bytes public lastData;

    function ping(uint256 x) external payable {
        calls++;
        lastCaller = msg.sender;
        lastValue = msg.value;
        lastData = abi.encodePacked(x);
    }

    function boom() external pure {
        revert("boom");
    }
}

/// @dev Reference WOTS implementation in Solidity, mirrors WOTSVerifier.sol.
contract WOTSHelper {
    bytes10 internal constant DOMAIN = "QG-WOTS-v2";

    function step(uint8 index, bytes32 prev) internal pure returns (bytes32) {
        return keccak256(abi.encodePacked(DOMAIN, index, prev));
    }

    function chain(bytes32 base, uint8 index, uint256 steps) internal pure returns (bytes32 v) {
        v = base;
        for (uint256 s = 0; s < steps; s++) v = step(index, v);
    }

    function digits(bytes32 digest) internal pure returns (uint8[34] memory d) {
        uint256 csum;
        for (uint256 i = 0; i < 32; i++) {
            uint8 v = uint8(digest[i]);
            d[i] = v;
            csum += 255 - v;
        }
        d[32] = uint8(csum >> 8);
        d[33] = uint8(csum);
    }

    function privateBase(bytes32 secretSeed, uint8 i) internal pure returns (bytes32) {
        return keccak256(abi.encodePacked(secretSeed, i));
    }

    function keygen(bytes32 secretSeed) internal pure returns (bytes memory pub, bytes32 pubHash) {
        pub = new bytes(1088);
        for (uint256 i = 0; i < 34; i++) {
            bytes32 v = chain(privateBase(secretSeed, uint8(i)), uint8(i), 255);
            assembly {
                mstore(add(add(pub, 32), mul(i, 32)), v)
            }
        }
        pubHash = keccak256(pub);
    }

    function sign(bytes32 secretSeed, bytes32 digest) internal pure returns (bytes memory sig) {
        sig = new bytes(1088);
        uint8[34] memory d = digits(digest);
        for (uint256 i = 0; i < 34; i++) {
            bytes32 v = chain(privateBase(secretSeed, uint8(i)), uint8(i), d[i]);
            assembly {
                mstore(add(add(sig, 32), mul(i, 32)), v)
            }
        }
    }
}

contract PQAccountTest is WOTSHelper {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));

    PQAccount account;
    Recorder recorder;

    bytes32 seedA = keccak256("quantumguard test key A");
    bytes32 seedB = keccak256("quantumguard test key B");
    bytes32 seedC = keccak256("quantumguard test key C");
    bytes32 seedD = keccak256("quantumguard test key D");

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
        account = new PQAccount(hashA, hashB);
        recorder = new Recorder();
    }

    function _revertSelector(bytes memory data) internal pure returns (bytes4) {
        require(data.length >= 4, "no revert data");
        bytes4 sel;
        assembly {
            sel := mload(add(data, 32))
        }
        return sel;
    }

    function _digest(address target, uint256 value, bytes memory data, uint256 n, bytes32 newNext)
        internal
        view
        returns (bytes32)
    {
        return account.actionDigest(target, value, data, n, newNext);
    }

    function _executeCalldata(
        address target,
        uint256 value,
        bytes memory data,
        uint256 n,
        bytes memory sig,
        bytes memory pub,
        bytes32 newNext
    ) internal pure returns (bytes memory) {
        return abi.encodeCall(PQAccount.execute, (target, value, data, n, sig, pub, newNext));
    }

    function _expectExecuteReverts(
        address target,
        uint256 value,
        bytes memory data,
        uint256 n,
        bytes memory sig,
        bytes memory pub,
        bytes32 newNext,
        bytes4 expected
    ) internal {
        (bool ok, bytes memory ret) = address(account).call(
            _executeCalldata(target, value, data, n, sig, pub, newNext)
        );
        require(!ok, "call did not revert");
        require(_revertSelector(ret) == expected, "wrong revert selector");
    }

    // ------------------------------------------------------------- deploy
    function testDeploymentState() public view {
        require(account.deployer() == address(this), "deployer");
        require(account.currentKeyHash() == hashA, "current");
        require(account.nextKeyHash() == hashB, "next");
        require(account.nonce() == 0, "nonce");
        require(!account.locked(), "locked");
    }

    function testConstructorRejectsZeroCurrent() public {
        try new PQAccount(bytes32(0), hashB) {
            revert("deployed with zero current");
        } catch (bytes memory reason) {
            require(_revertSelector(reason) == PQAccount.NextKeyNotSet.selector, "wrong error");
        }
    }

    function testConstructorRejectsZeroNext() public {
        try new PQAccount(hashA, bytes32(0)) {
            revert("deployed with zero next");
        } catch (bytes memory reason) {
            require(_revertSelector(reason) == PQAccount.NextKeyNotSet.selector, "wrong error");
        }
    }

    // ------------------------------------------------------------ execute
    function testValidExecuteRotatesKeyAndEmits() public {
        bytes memory data = abi.encodeWithSelector(Recorder.ping.selector, 42);
        bytes32 digest = _digest(address(recorder), 0, data, 0, hashC);
        bytes memory sig = sign(seedA, digest);

        account.execute(address(recorder), 0, data, 0, sig, pubA, hashC);

        require(account.nonce() == 1, "nonce advanced");
        require(account.currentKeyHash() == hashB, "current rotated to next");
        require(account.nextKeyHash() == hashC, "next committed");
        require(recorder.calls() == 1, "recorder not called");
    }

    function testExecuteCallsTargetWithValue() public {
        vm.deal(address(account), 1 ether);
        bytes memory data = abi.encodeWithSelector(Recorder.ping.selector, 7);
        bytes32 digest = _digest(address(recorder), 123, data, 0, hashC);
        bytes memory sig = sign(seedA, digest);

        account.execute(address(recorder), 123, data, 0, sig, pubA, hashC);

        require(recorder.calls() == 1, "calls");
        require(recorder.lastCaller() == address(account), "caller");
        require(recorder.lastValue() == 123, "value");
        require(keccak256(recorder.lastData()) == keccak256(abi.encodePacked(uint256(7))), "data");
        require(address(recorder).balance == 123, "balance");
        require(account.nonce() == 1, "nonce");
    }

    function testReceiveAcceptsQMS() public {
        vm.deal(address(this), 1 ether);
        (bool ok,) = address(account).call{value: 1 ether}("");
        require(ok, "receive failed");
        require(address(account).balance == 1 ether, "balance");
    }

    function testGasValidExecuteUnderBudget() public {
        bytes32 digest = _digest(address(0xdEaD), 0, "", 0, hashC);
        bytes memory sig = sign(seedA, digest);
        uint256 before = gasleft();
        account.execute(address(0xdEaD), 0, "", 0, sig, pubA, hashC);
        uint256 used = before - gasleft();
        require(used < 2_000_000, "execute exceeded 2M gas budget");
    }

    function testTwoSequentialRotations() public {
        bytes32 d1 = _digest(address(0xdEaD), 0, "", 0, hashC);
        account.execute(address(0xdEaD), 0, "", 0, sign(seedA, d1), pubA, hashC);

        bytes32 d2 = _digest(address(0xdEaD), 0, "", 1, hashD);
        account.execute(address(0xdEaD), 0, "", 1, sign(seedB, d2), pubB, hashD);

        require(account.nonce() == 2, "nonce 2");
        require(account.currentKeyHash() == hashC, "current C");
        require(account.nextKeyHash() == hashD, "next D");
    }

    function testReplaySameSignatureRevertsBadNonce() public {
        bytes32 digest = _digest(address(0xdEaD), 0, "", 0, hashC);
        bytes memory sig = sign(seedA, digest);

        account.execute(address(0xdEaD), 0, "", 0, sig, pubA, hashC);

        (bool ok, bytes memory ret) = address(account).call(
            _executeCalldata(address(0xdEaD), 0, "", 0, sig, pubA, hashC)
        );
        require(!ok, "replay succeeded");
        require(_revertSelector(ret) == PQAccount.BadNonce.selector, "expected BadNonce");
    }

    function testWrongNonceReverts() public {
        bytes32 digest = _digest(address(0xdEaD), 0, "", 1, hashC);
        bytes memory sig = sign(seedA, digest);
        _expectExecuteReverts(
            address(0xdEaD), 0, "", 1, sig, pubA, hashC, PQAccount.BadNonce.selector
        );
    }

    function testBadSignatureReverts() public {
        bytes32 digest = _digest(address(0xdEaD), 0, "", 0, hashC);
        bytes memory sig = sign(seedB, digest); // wrong signer
        _expectExecuteReverts(
            address(0xdEaD), 0, "", 0, sig, pubA, hashC, PQAccount.BadSignature.selector
        );
    }

    function testWrongPublicKeyReverts() public {
        bytes32 digest = _digest(address(0xdEaD), 0, "", 0, hashC);
        bytes memory sig = sign(seedA, digest);
        _expectExecuteReverts(
            address(0xdEaD), 0, "", 0, sig, pubB, hashC, PQAccount.BadSignature.selector
        );
    }

    function testTamperedSignatureReverts() public {
        bytes32 digest = _digest(address(0xdEaD), 0, "", 0, hashC);
        bytes memory sig = sign(seedA, digest);
        sig[0] = bytes1(uint8(sig[0]) ^ 0x01);
        _expectExecuteReverts(
            address(0xdEaD), 0, "", 0, sig, pubA, hashC, PQAccount.BadSignature.selector
        );
    }

    function testSwappedNextHashReverts() public {
        // Owner signs with newNextHash = hashC, relayer substitutes hashD.
        bytes32 digest = _digest(address(0xdEaD), 0, "", 0, hashC);
        bytes memory sig = sign(seedA, digest);
        _expectExecuteReverts(
            address(0xdEaD), 0, "", 0, sig, pubA, hashD, PQAccount.BadSignature.selector
        );
    }

    function testZeroNewNextHashReverts() public {
        bytes32 digest = _digest(address(0xdEaD), 0, "", 0, bytes32(0));
        bytes memory sig = sign(seedA, digest);
        _expectExecuteReverts(
            address(0xdEaD), 0, "", 0, sig, pubA, bytes32(0), PQAccount.NextKeyNotSet.selector
        );
    }

    function testBadSignatureLengthReverts() public {
        bytes memory sig = new bytes(1087);
        // WOTSVerifier.BadLength selector reaches the caller unchanged.
        _expectExecuteReverts(
            address(0xdEaD), 0, "", 0, sig, pubA, hashC, WOTSVerifier.BadLength.selector
        );
    }

    function testRevertingTargetRollsBackState() public {
        bytes memory data = abi.encodeWithSelector(Recorder.boom.selector);
        bytes32 digest = _digest(address(recorder), 0, data, 0, hashC);
        bytes memory sig = sign(seedA, digest);
        _expectExecuteReverts(
            address(recorder), 0, data, 0, sig, pubA, hashC, PQAccount.TargetReverted.selector
        );
        require(account.nonce() == 0, "nonce rolled back");
        require(account.currentKeyHash() == hashA, "current rolled back");
        require(account.nextKeyHash() == hashB, "next rolled back");
    }

    function testLockByDeployerFreezesAccount() public {
        bytes32 digest = _digest(address(0xdEaD), 0, "", 0, hashC);
        bytes memory sig = sign(seedA, digest);

        vm.prank(address(0xBEEF));
        (bool okLock, bytes memory lockRet) = address(account).call(
            abi.encodeCall(PQAccount.lock, ())
        );
        require(!okLock, "non-deployer lock succeeded");
        require(_revertSelector(lockRet) == PQAccount.NotDeployer.selector, "NotDeployer");

        account.lock();
        require(account.locked(), "locked flag");
        _expectExecuteReverts(
            address(0xdEaD), 0, "", 0, sig, pubA, hashC, PQAccount.AccountLocked.selector
        );
    }

    function testRejectsReentrantExecute() public {
        // A malicious target that tries to call execute again with the same
        // signature must fail: the key is rotated before the external call.
        Reentrant attacker = new Reentrant(account);
        bytes memory data = abi.encodeWithSelector(
            Reentrant.attack.selector,
            address(0xdEaD),
            uint256(0),
            bytes(""),
            uint256(0),
            bytes(""),
            bytes(""),
            hashD
        );
        bytes32 digest = _digest(address(attacker), 0, data, 0, hashC);
        bytes memory sig = sign(seedA, digest);
        // We only check that the whole execute completes or reverts safely;
        // the inner call is attempted with empty signature and cannot pass.
        account.execute(address(attacker), 0, data, 0, sig, pubA, hashC);
        require(account.nonce() == 1, "nonce");
        require(!attacker.innerSucceeded(), "reentrant execute succeeded");
    }

    // ------------------------------------------------------------ digest
    function testActionDigestLayout() public view {
        bytes32 dataHash = keccak256(hex"1234");
        bytes32 expected = keccak256(
            abi.encode(
                block.chainid,
                address(account),
                address(0xdEaD),
                uint256(99),
                dataHash,
                uint256(7),
                hashC
            )
        );
        require(
            account.actionDigest(address(0xdEaD), 99, hex"1234", 7, hashC) == expected,
            "digest layout"
        );
    }

    function testFuzz_ActionDigestBindsEveryField(
        address target,
        uint96 value,
        uint256 n,
        bytes32 newNext,
        bytes32 digestSalt
    ) public view {
        bytes memory data = abi.encodePacked(digestSalt);
        bytes32 base = account.actionDigest(target, value, data, n, newNext);
        require(
            base != account.actionDigest(address(uint160(target) ^ 1), value, data, n, newNext),
            "target not bound"
        );
        require(
            base != account.actionDigest(target, uint256(value) ^ 1, data, n, newNext),
            "value not bound"
        );
        require(
            base != account.actionDigest(target, value, data, n ^ 1, newNext),
            "nonce not bound"
        );
        require(
            base != account.actionDigest(target, value, data, n, newNext ^ bytes32(uint256(1))),
            "newNextHash not bound"
        );
        require(
            base != account.actionDigest(target, value, abi.encodePacked(digestSalt, uint8(1)), n, newNext),
            "data not bound"
        );
    }

    function testFuzz_DigitsChecksum(bytes32 digest) public pure {
        uint8[34] memory d = digits(digest);
        uint256 sum;
        for (uint256 i = 0; i < 32; i++) {
            require(d[i] == uint8(digest[i]), "message digit");
            sum += 255 - d[i];
        }
        require(d[32] == uint8(sum >> 8), "checksum high");
        require(d[33] == uint8(sum), "checksum low");
    }
}

contract Reentrant {
    PQAccount public target;
    bool public innerSucceeded;

    constructor(PQAccount target_) {
        target = target_;
    }

    function attack(
        address t,
        uint256 v,
        bytes calldata d,
        uint256 n,
        bytes calldata sig,
        bytes calldata pub,
        bytes32 newNext
    ) external {
        try target.execute(t, v, d, n, sig, pub, newNext) {
            innerSucceeded = true;
        } catch {}
    }
}
