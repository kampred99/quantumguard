// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

import {PQAccount4337} from "../contracts/PQAccount4337.sol";
import {WOTS16Verifier} from "../contracts/WOTS16Verifier.sol";

interface VmE {
    function prank(address msgSender) external;
}

contract MockEntryPoint {
    function validate(PQAccount4337 acct, PQAccount4337.PackedUserOperation calldata op, bytes32 hash)
        external
        returns (uint256)
    {
        return acct.validateUserOp(op, hash, 0);
    }
    function exec(PQAccount4337 acct, bytes calldata callData) external {
        (bool ok,) = address(acct).call(callData);
        require(ok, "entrypoint exec failed");
    }
}

contract Target {
    uint256 public calls;
    function ping() external { calls++; }
}

contract PQAccount4337Test {
    VmE constant vm = VmE(address(uint160(uint256(keccak256("hevm cheat code")))));
    PQAccount4337 account;
    MockEntryPoint ep;
    Target target;

    bytes32[] leaves;
    bytes32 root;
    bytes32 nextRoot;
    bytes32 seed;
    bytes pub;

    function _chain(bytes32 v, uint8 i, uint256 k) internal pure returns (bytes32) {
        for (uint256 s = 0; s < k; s++) v = WOTS16Verifier.step(i, v);
        return v;
    }
    function _keygen(bytes32 sd) internal view returns (bytes memory out, bytes32 h) {
        out = new bytes(67 * 32);
        for (uint256 i = 0; i < 67; i++) {
            bytes32 p = _chain(keccak256(abi.encodePacked(sd, uint8(i))), uint8(i), 15);
            assembly { mstore(add(add(out, 32), mul(i, 32)), p) }
        }
        h = keccak256(out);
    }
    function _sign(bytes32 sd, bytes32 dg) internal view returns (bytes memory sig) {
        uint8[67] memory d = WOTS16Verifier.digits(dg);
        sig = new bytes(67 * 32);
        for (uint256 i = 0; i < 67; i++) {
            bytes32 sv = _chain(keccak256(abi.encodePacked(sd, uint8(i))), uint8(i), d[i]);
            assembly { mstore(add(add(sig, 32), mul(i, 32)), sv) }
        }
    }
    function _root(bytes32[] memory l) internal pure returns (bytes32) {
        bytes32 a = keccak256(abi.encodePacked(l[0], l[1]));
        bytes32 b = keccak256(abi.encodePacked(l[2], l[3]));
        return keccak256(abi.encodePacked(a, b));
    }
    function _proof(bytes32[] memory l, uint256 idx) internal pure returns (bytes32[] memory p) {
        p = new bytes32[](2);
        if (idx % 2 == 0) p[0] = l[idx + 1]; else p[0] = l[idx - 1];
        if (idx < 2) p[1] = keccak256(abi.encodePacked(l[2], l[3]));
        else p[1] = keccak256(abi.encodePacked(l[0], l[1]));
    }

    function _op(bytes32 hash, bytes memory callData) internal pure returns (PQAccount4337.PackedUserOperation memory op) {
        op.sender = address(1);
        op.callData = callData;
        op.initCode = "";
        op.paymasterAndData = "";
        op.signature = "";
        // fields unused in this draft except callData
        hash;
    }

    function setUp() public {
        seed = keccak256("4337 key");
        (pub, ) = _keygen(seed);
        leaves.push(keccak256(pub));
        for (uint256 i = 1; i < 4; i++) leaves.push(keccak256(abi.encodePacked("dummy", i)));
        root = _root(leaves);
        nextRoot = keccak256("next root");
        ep = new MockEntryPoint();
        account = new PQAccount4337(root, nextRoot, 2, address(ep), address(0xBEEF));
        target = new Target();
    }

    function _buildOp(bytes32 userOpHash, uint256 deadline, uint256 idx, bytes32 newRoot)
        internal
        view
        returns (PQAccount4337.PackedUserOperation memory op, bytes32 digest)
    {
        digest = account.userOpDigest(userOpHash, deadline, idx, newRoot);
        bytes32[] memory proof = _proof(leaves, idx);
        bytes memory callData = abi.encodeWithSelector(
            PQAccount4337.execute4337.selector, address(target), uint256(0), abi.encodeWithSelector(Target.ping.selector)
        );
        op = _op(userOpHash, callData);
        op.sender = address(account);
        op.signature = abi.encode(deadline, idx, newRoot, _sign(seed, digest), pub, proof);
    }

    function testValidateAndExecute() public {
        bytes32 h = keccak256("userop-1");
        uint256 deadline = block.timestamp + 100;
        (PQAccount4337.PackedUserOperation memory op, ) = _buildOp(h, deadline, 0, bytes32(0));
        ep.validate(account, op, h);
        require(account.leafIndex() == 1, "leaf");
        require(account.approvedHash() == h, "approved");
        ep.exec(account, op.callData);
        require(target.calls() == 1, "target");
        require(account.approvedHash() == bytes32(0), "approval consumed");
    }

    function testReplayAndWrongEntryPointRevert() public {
        bytes32 h = keccak256("userop-2");
        uint256 deadline = block.timestamp + 100;
        (PQAccount4337.PackedUserOperation memory op, ) = _buildOp(h, deadline, 0, bytes32(0));
        // non-entrypoint cannot validate
        try account.validateUserOp(op, h, 0) { revert("non-entrypoint"); } catch {}
        ep.validate(account, op, h);
        try ep.validate(account, op, h) { revert("replay accepted"); } catch {}
    }

    function testExecuteWithoutValidationReverts() public {
        bytes32 h = keccak256("userop-3");
        try ep.exec(account, abi.encodeWithSelector(Target.ping.selector)) {
            revert("exec without validation");
        } catch {}
    }

    function testAdminLockBlocksValidation() public {
        vm.prank(address(0xBEEF));
        account.lock();
        bytes32 h = keccak256("userop-4");
        (PQAccount4337.PackedUserOperation memory op, ) = _buildOp(h, block.timestamp + 100, 1, bytes32(0));
        try ep.validate(account, op, h) { revert("locked validation"); } catch {}
    }
}
